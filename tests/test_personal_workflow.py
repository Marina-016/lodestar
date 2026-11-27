"""Behavioral acceptance for user plans, retry effects and task continuity."""
import json
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch
import requests

from lodestar.config import Config
from lodestar.llm import LLMError
from lodestar.memory import repo
from lodestar.agent import continuity
from lodestar.web import agenda, local_artifacts
from lodestar.web.server import WebApp, Conflict, make_server


def answer(text='已处理。'):
    return {'role':'assistant','content':[{'type':'text','text':text}]}


def call(tool, **args):
    return {'role':'assistant','content':[{'type':'tool_use','id':'fixture','name':tool,'input':args}]}


class PersonalWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name)
        self.llm=Mock();self.llm.model='offline-workflow';self.llm.dialogue_step.return_value=answer()
        self.llm.last_dialogue_observation={};self.llm.complete_json.return_value={'items':[]}
        self.app=WebApp(Config(llm_mode='mock',search_mode='mock',model='offline-workflow',workspace_dir=root,db_path=root/'web.db'),llm_factory=lambda cfg:self.llm)
        self.addCleanup(self.app.close)

    def wait(self, run):
        until=time.monotonic()+12
        while time.monotonic()<until:
            value=self.app.events(run,0)
            if value['run']['status'] not in ('queued','running','cancelling'):
                return value['run']
            time.sleep(.02)
        self.fail('worker did not finish')

    def test_plans_revisions_and_idempotent_capture(self):
        with self.app.workspace() as ws,ws.conn:
            first=agenda.save(ws,{'title':'读论文','starts_at':'2026-11-21'})
            same=agenda.save(ws,{'title':'读论文','starts_at':'2026-11-21'})
            self.assertEqual(first['id'],same['id']);self.assertTrue(same['unchanged'])
            updated=agenda.save(ws,{'id':first['id'],'revision':1,'starts_at':'2026-11-22','kind':'event'})
            self.assertEqual(updated['revision'],2)
            with self.assertRaises(Conflict):agenda.save(ws,{'id':first['id'],'revision':1,'status':'cancelled'})
            done=agenda.save(ws,{'id':first['id'],'revision':2,'status':'cancelled'})
            self.assertEqual(done['starts_at'],'2026-11-22')
            self.assertEqual(agenda.catalog(ws)['items'],[])
            self.assertEqual(len(agenda.catalog(ws,status='cancelled')['items']),1)

    def test_time_precision_validation_and_bounded_context(self):
        with self.app.workspace() as ws,ws.conn:
            with self.assertRaises(ValueError):agenda.save(ws,{'title':'会','kind':'event'})
            with self.assertRaises(ValueError):agenda.save(ws,{'title':'会','starts_at':'2026-11-20','ends_at':'2026-11-20T10:00'})
            with self.assertRaises(ValueError):agenda.save(ws,{'title':'会','starts_at':'2026-11-20T15:00','ends_at':'2026-11-20T14:00'})
            utc=agenda.save(ws,{'title':'组会','kind':'event','starts_at':'2026-11-20T07:00:00Z'})
            self.assertEqual(utc['starts_at'],'2026-11-20T15:00+08:00')
            agenda.save(ws,{'title':'很远的安排','starts_at':'2027-03-01'})
            for n in range(16):agenda.save(ws,{'title':f'日程 {n}','starts_at':'2026-11-21'})
            packet=agenda.context(ws,now=datetime(2026,11,20,tzinfo=agenda.TZ))
            self.assertEqual(len(packet['items']),12);self.assertTrue(packet['truncated'])
            self.assertNotIn('很远的安排',json.dumps(packet,ensure_ascii=False))
            self.assertEqual(packet['items'][0]['title'],'组会')

    def test_native_schedule_capture_reaches_same_ui_and_next_turn(self):
        with self.app.workspace() as ws:
            next_thursday=agenda.context(ws)['date_reference']['next_week']['thursday']
        self.llm.dialogue_step.side_effect=[call('manage_schedule',action='create',title='答辩',kind='event',starts_at=next_thursday,note='最近给 lolo 发的论文用于准备答辩'),answer('已记录。'),answer('安排在下周四。')]
        run=self.app.submit('main','下周四要答辩，最近给你论文是为了准备这个','capture')
        self.assertEqual(self.wait(run)['status'],'completed')
        state=self.app.state();entry=state['agenda']['items'][0]
        self.assertEqual(entry['title'],'答辩')
        self.assertTrue(entry['time_unspecified'])
        self.assertIn('准备答辩',entry['note'])
        receipts=state['messages'][-1]['metadata']['action_receipts']
        self.assertEqual(receipts[0]['action'],'manage_schedule')
        self.assertEqual(receipts[0]['id'],entry['id'])
        with self.app.workspace() as ws:
            self.assertEqual(agenda.get(ws,entry['id'])['source_message'],state['messages'][0]['id'])
            self.assertEqual(ws.conn.execute('SELECT COUNT(*) FROM assistant_memories').fetchone()[0],0)
        self.wait(self.app.submit('main','我的安排呢','recall'))
        self.assertIn('user_agenda',self.llm.dialogue_step.call_args.args[1][0]['content'])

    def test_failed_answer_retry_keeps_artifact_and_receipt_without_second_write(self):
        artifact={'format':'md','name':'笔记.md','content':'# 已保存的正文\n\n关键说明。'}
        self.llm.dialogue_step.side_effect=[call('create_artifact',**artifact),LLMError('temporary',code='connection',role='conversation')]
        first=self.app.submit('main','生成一份笔记','first')
        self.assertEqual(self.wait(first)['status'],'error')
        state=self.app.state();failed=state['messages'][-1]
        self.assertEqual(len(failed['metadata']['action_receipts']),1)
        self.llm.dialogue_step.side_effect=[call('create_artifact',**artifact),answer('已保存 笔记.md')]
        second=self.app.retry('main',failed['id'],'retry')
        self.assertEqual(self.wait(second)['status'],'completed')
        with self.app.workspace() as ws:
            self.assertEqual(ws.conn.execute('SELECT COUNT(*) FROM local_artifacts').fetchone()[0],1)
        receipts=self.app.state()['messages'][-1]['metadata']['action_receipts']
        self.assertEqual(len(receipts),1);self.assertEqual(receipts[0]['action'],'local_artifact')
        # A new user message is a new boundary and may intentionally create again.
        self.llm.dialogue_step.side_effect=[call('create_artifact',**artifact),answer('又生成了一份。')]
        self.wait(self.app.submit('main','再生成一份','new-user-turn'))
        with self.app.workspace() as ws:self.assertEqual(ws.conn.execute('SELECT COUNT(*) FROM local_artifacts').fetchone()[0],2)

    def test_retry_reuses_successful_search_instead_of_repairing_it_again(self):
        source={'title':'Fixture paper','url':'https://arxiv.org/abs/2611.00001','abstract':'Bounded test evidence','source_type':'paper'}
        self.llm.dialogue_step.side_effect=[call('search_papers',query='fixture topic'),LLMError('temporary',code='connection',role='conversation')]
        with patch('lodestar.tools.registry.call_tool',return_value={'sources':[source]}) as search:
            self.assertEqual(self.wait(self.app.submit('main','查找 fixture topic 的论文','search'))['status'],'error')
            failed=self.app.state()['messages'][-1]
            self.llm.dialogue_step.side_effect=[answer('已找到候选资料，发表状态仍待核验。')]
            self.assertEqual(self.wait(self.app.retry('main',failed['id'],'search-retry'))['status'],'completed')
            self.assertEqual(search.call_count,1)
            self.assertEqual(self.app.state()['messages'][-1]['metadata']['grounding']['tool_dispatches'],0)
        packet=self.llm.dialogue_step.call_args.args[1][0]['content']
        self.assertIn('Fixture paper',packet);self.assertIn('search_papers',packet)

    def test_retry_preserves_external_retrieval_policy(self):
        self.llm.dialogue_step.side_effect=[LLMError('temporary',code='connection',role='conversation')]
        self.wait(self.app.submit('main','只使用本地资料','blocked',policy={'external_retrieval':'blocked'}))
        failed=self.app.state()['messages'][-1]
        self.llm.dialogue_step.side_effect=[answer()]
        run=self.wait(self.app.retry('main',failed['id'],'blocked-retry'))
        self.assertEqual(json.loads(run['policy'])['external_retrieval'],'blocked')
        names=[tool['name'] for tool in self.llm.dialogue_step.call_args.args[2]]
        self.assertNotIn('search_papers',names)

    def test_resolved_state_and_superseded_receipts_survive_without_reviving_old_prose(self):
        with self.app.workspace() as ws,ws.conn:
            cid=self.app.item(ws,'main')['conversation_id']
            user=repo.add_message(ws.conn,cid,'user','完成待解决问题')
            update=continuity.tool(ws.conn,cid,user['id'],0)['update_conversation']['handler']
            update({'entries':[{'key':'question','kind':'open_question','content':'待解决问题','source_messages':[user['id']],'status':'resolved'}]})
            receipt={'action':'local_artifact','id':'fixture','name':'result.md'}
            repo.add_message(ws.conn,cid,'assistant','',kind='superseded',metadata={'action_receipts':[receipt]})
            packet=continuity.packet(ws.conn,cid,2**63-1,0,'继续')
            self.assertEqual(packet['working_state'],[])
            self.assertEqual(packet['recently_closed'][0]['key'],'question')
            self.assertEqual(packet['committed_actions'][0]['receipts'],[receipt])
            row=repo.add_message(ws.conn,cid,'assistant','建议学另一个方向')
            with self.assertRaises(ValueError):
                continuity.tool(ws.conn,cid,row['id'],0)['update_conversation']['handler']({'entries':[{'key':'guess','kind':'goal','content':'学习另一个方向','source_messages':[row['id']],'status':'active'}]})

    def test_saved_file_review_checks_real_bytes_and_does_not_claim_visual_acceptance(self):
        from lodestar.web import artifact_review
        with self.app.workspace() as ws:
            value=local_artifacts.generate(ws,'main',{'name':'page','format':'html','content':'<html><body><img src="https://example.test/image.png"><button></button><h1 id="x">Title</h1><div id="x"></div></body></html>'})
            row,raw=local_artifacts.get(ws,value['id'])
            review=artifact_review.inspect(row,raw)
            codes={warning['code'] for warning in review['warnings']}
            self.assertTrue({'blocked_resources','unnamed_button','duplicate_ids','missing_viewport'}<=codes)
            self.assertEqual(review['status'],'attention');self.assertIn('视觉排版',review['unverified'])
            with self.assertRaises(ValueError):local_artifacts.generate(ws,'main',{'name':'empty','format':'md','content':'  '})

    def test_next_step_presentation_is_metadata_and_does_not_execute_the_proposed_prompt(self):
        self.llm.dialogue_step.side_effect=[answer('先明确业务键，再决定去重依据。\n\n下一步按钮：\n1. 比较两种去重依据\n2. 用示例说明缺失字段的处理')]
        self.assertEqual(self.wait(self.app.submit('main','解释 CSV 去重方案','next-steps'))['status'],'completed')
        last=self.app.state()['messages'][-1]
        self.assertEqual(last['metadata']['suggested_prompts'][0]['label'],'比较两种去重依据')
        self.assertNotIn('比较两种去重依据',last['content'])
        self.assertEqual(len([m for m in self.app.state()['messages'] if m['role']=='user']),1)
        self.assertEqual(self.llm.dialogue_step.call_count,1)
        from lodestar.agent.dialogue import _answer_and_suggested_prompts
        actual='比较到这里。\n\n下一步按钮：\n1. "讲讲去重时保留哪一行" — 探讨 first / last 策略\n2. "用 pandas 代码演示" — 给出代码示例'
        body,items=_answer_and_suggested_prompts(actual)
        self.assertEqual(body,'比较到这里。');self.assertEqual(len(items),2)
        code='示例：\n```text\n下一步按钮：\n1. 这是代码示例\n2. 不应变成按钮'
        self.assertEqual(_answer_and_suggested_prompts(code),(code,[]))
        plain='正常步骤：\n1. 读取文件\n2. 关闭文件'
        self.assertEqual(_answer_and_suggested_prompts(plain),(plain,[]))

    def test_schedule_receipt_corrects_an_unavailable_reminder_promise_without_replaying_actions(self):
        self.llm.dialogue_step.side_effect=[call('manage_schedule',action='create',title='组会',kind='event',starts_at='2026-11-21T15:00'),answer('记好了，到时间系统会提醒你。')]
        self.assertEqual(self.wait(self.app.submit('main','记下明天下午三点组会','reminder-boundary'))['status'],'completed')
        last=self.app.state()['messages'][-1]
        self.assertNotIn('系统会提醒你',last['content'])
        self.assertIn('不会主动发送提醒',last['content'])
        self.assertEqual(self.llm.dialogue_step.call_count,2)
        self.assertEqual(last['metadata']['grounding']['host_corrections'],['agenda_notifications_unavailable'])
        self.assertEqual(agenda.reconcile_answer('我不会提醒你。'),'我不会提醒你。')

    def test_http_agenda_conflicts_origin_and_artifact_ownership(self):
        server=make_server(self.app,0)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(lambda:(server.shutdown(),thread.join(3),server.server_close()))
        base=f'http://127.0.0.1:{server.server_port}'
        headers={'Origin':base,'X-Lodestar-Token':self.app.token}
        denied=requests.post(base+'/api/agenda',json={'title':'未经页面授权的安排'},timeout=4)
        self.assertEqual(denied.status_code,403)
        saved=requests.post(base+'/api/agenda',json={'title':'手工安排','starts_at':'2026-11-22'},headers=headers,timeout=4)
        self.assertEqual(saved.status_code,200,saved.text)
        value=saved.json()
        changed=requests.post(base+'/api/agenda',json={'id':value['id'],'revision':1,'status':'cancelled'},headers=headers,timeout=4)
        self.assertEqual(changed.status_code,200)
        stale=requests.post(base+'/api/agenda',json={'id':value['id'],'revision':1,'title':'覆盖新值'},headers=headers,timeout=4)
        self.assertEqual(stale.status_code,409)
        self.assertEqual(requests.get(base+'/api/agenda?status=cancelled',timeout=4).json()['items'][0]['title'],'手工安排')
        other=self.app.create('另一个任务')
        with self.app.workspace() as ws:
            artifact=local_artifacts.generate(ws,'main',{'name':'note','format':'md','content':'# 正文'})
        own=requests.get(base+'/api/artifact-review',params={'item':'main','id':artifact['id']},timeout=4)
        self.assertEqual(own.status_code,200)
        foreign=requests.get(base+'/api/artifact-review',params={'item':other,'id':artifact['id']},timeout=4)
        self.assertEqual(foreign.status_code,404)

    def test_uncertain_effect_after_interruption_is_inspected_instead_of_replayed(self):
        from lodestar.web import tool_effects
        with self.app.workspace() as ws:
            item=self.app.item(ws,'main')
            repo.add_message(ws.conn,item['conversation_id'],'user','生成文件')
        invoked=[]
        def interrupted(args):
            invoked.append(args)
            raise OSError('interrupted after a possible filesystem effect')
        tools=tool_effects.guard(self.app,item,{'create_artifact':{'handler':interrupted}})
        with self.assertRaises(OSError):tools['create_artifact']['handler']({'name':'note.md'})
        second=tools['create_artifact']['handler']({'name':'note.md'})
        self.assertEqual(second['error_type'],'effect_uncertain')
        self.assertEqual(len(invoked),1)


if __name__=='__main__':unittest.main()
