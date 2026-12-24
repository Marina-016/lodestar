"""论文讨论笔记的来源、范围、异步写入与自评保护。"""
from dataclasses import replace
import json
import sqlite3
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import requests

from lodestar.config import Config
from lodestar.memory import repo
from lodestar.web import paper_hub,paper_notes
from lodestar.web.server import WebApp
from lodestar.web.server import make_server
from lodestar.web.tools import assistant_tools
from lodestar.agent.exposure import record_exposure,discussion_blocks
from lodestar.agent.note_format import formatted_note

PAPER={'url':'https://arxiv.org/abs/2611.12345','title':'OCR 学习论文','source_type':'paper'}
QUESTION='CTC 和自回归识别有什么区别？这个机制我还没听懂。'
ANSWER='## OCR 方法比较\n\n| 方法 | 机制 |\n| --- | --- |\n| CTC | 序列对齐 |\n| Attention | 逐步生成 |'
NOTE={'paper_url':PAPER['url'],'topic':'OCR 识别方法对比','topics':['CTC','自回归识别'],
      'block_ids':[0,1],'value_kind':'comparison','information_gain':'new_information','value_delta':'第一次记录 CTC 对齐与 Attention 逐步生成的技术比较。','value_quote':'| CTC | 序列对齐 |',
      'user_state':'questioned','state_quote':'这个机制我还没听懂','user_quote':'这个机制我还没听懂','answer_quote':'CTC 用序列对齐识别'}
PAPER_REFERENCE = '论文资料（用户明确引用；以下是元数据，不代表已经阅读全文）\n标题：OCR 学习论文\n链接：'+PAPER['url']


class PaperNotesTests(unittest.TestCase):
    def test_structured_note_builds_editable_table_and_branching_diagram(self):
        data={'summary':'按置信度选择路径。','table':[['路线','特点'],['甲','快 | 并行'],['乙','慢']],
              'flowchart':[['输入','','判断'],['判断','>=阈值','甲'],['判断','<阈值','乙']]}
        text=formatted_note(data)
        self.assertIn('| 路线 | 特点 |\n| --- | --- |\n| 甲 | 快 \\| 并行 |',text)
        self.assertIn('```mermaid\nflowchart TD',text)
        self.assertEqual(text.count('N1{"判断"}'),1)
        self.assertIn('N1 -->|"≥阈值"| N2',text)
        self.assertIn('N1 -->|"＜阈值"| N3',text)
        self.assertEqual(formatted_note({**data,'summary':text}),text)
        self.assertEqual(formatted_note({**data,'note':data['summary']},'note',6000),text)
        self.assertEqual(formatted_note(data,limit=10),data['summary'])
        self.assertEqual(formatted_note({**data,'table':[['A','B'],['C']],'flowchart':[['A','',None]]}),data['summary'])
        self.assertNotIn('```mermaid',formatted_note({**data,'flowchart':[['A','','B'],['C','','D']]}))

    def test_ordered_flow_connects_all_steps_and_shares_conditions_with_text_and_table(self):
        answer='先编码，再快速解码。置信度达到阈值时直接返回，低于阈值时先复核再返回。'
        data={**NOTE,'block_ids':[0],'value_quote':'置信度达到阈值时直接返回',
              'summary':'置信度高于阈值时直接返回，低于阈值时先复核。',
              'table':[['条件','操作'],['>阈值','返回'],['低于阈值','复核']],
              'flowchart':{'steps':['编码','快速解码','判断置信度是否达到阈值'],
                           'decision':'整行置信度是否达到阈值',
                           'branches':[['置信度 ≥ 阈值','返回'],['置信度 < 阈值','复核','返回']]}}
        with self.app.workspace() as ws,ws.conn:
            _,_,_,packet=self.pair(ws,answer=answer+'\n\n另一方法高于阈值时通过。')
            saved=self.save(ws,packet,[data])[0]
            note=paper_notes.topic(ws,saved['paper_id'],saved['topic_id'])
            text=note['note']
            self.assertEqual(text,formatted_note({**data,'note':data['summary']},'note',6000,source=answer))
            self.assertIn('置信度不低于阈值时直接返回',text)
            self.assertIn('| ≥阈值 | 返回 |',text)
            self.assertNotIn('高于阈值',text)
            self.assertNotIn('- **',text)
            self.assertIn('N2{"整行置信度是否达到阈值"}',text)
            self.assertIn('N0 --> N1\n  N1 --> N2',text)
            self.assertIn('N2 -->|"置信度 ≥ 阈值"| N3',text)
            self.assertIn('N2 -->|"置信度 ＜ 阈值"| N4\n  N4 --> N5',text)
            self.assertEqual(text.count('["返回"]'),2)
            self.assertEqual(note['value_quote'],data['value_quote'])

    def test_flow_conditions_preserve_strict_bounds_and_never_infer_an_ambiguous_equality(self):
        data={'summary':'按分数判断。','flowchart':{'decision':'分数','branches':[
            ['≥0.8','通过'],['<0.8','复核']]}}
        text=formatted_note(data,source='分数大于0.8通过，不超过0.8复核。')
        self.assertIn('- **>0.8**，通过',text)
        self.assertIn('- **≤0.8**，复核',text)
        self.assertIn('N0 -->|"＞0.8"| N1',text)
        self.assertIn('N0 -->|"≤0.8"| N2',text)
        self.assertIn('**≥0.8**',formatted_note(data,source='甲大于0.8，乙不低于0.8。'))
        for flow in ({'steps':['A',None]}, {'decision':'判断','branches':[['甲','A'],['甲','B']]},
                     [['A','','B'],['C','','D'],['D','','C']],{'steps':['A']*17}):
            self.assertEqual(formatted_note({**data,'flowchart':flow}),data['summary'])
        linear=formatted_note({'summary':'循环两次。','flowchart':{'steps':['执行','复核','执行']}})
        self.assertIn('N0 --> N1\n  N1 --> N2',linear)

    def test_ordinary_followup_persists_a_summary_without_reselecting_the_paper(self):
        from unittest.mock import Mock
        calls=[]
        client=Mock()
        def audit(role,system,payload,**kwargs):
            self.assertIn('Markdown 表格',system)
            self.assertIn('"flowchart":{"steps":[',system)
            calls.append(json.loads(payload))
            return {'items':[],'notes':[dict(NOTE,summary='CTC 使用序列对齐，Attention 逐步生成。')]}
        client.complete_json.side_effect=audit
        self.app.llm_factory=lambda cfg:client
        with self.app.workspace() as ws, ws.conn:
            cid=self.app.item(ws,'main')['conversation_id']
            repo.add_message(ws.conn,cid,'assistant','这篇介绍 CTC 和自回归识别。',
                             metadata={'paper_focus':PAPER,'referenced_papers':[PAPER]})
        def gather(ws,llm,context,project_id,**kwargs):
            return {**context,'papers':[],'answer':ANSWER,'grounding':{},'dialogue_events':[]}
        with patch('lodestar.agent.dialogue.gather',side_effect=gather):
            run=self.app.submit('main',QUESTION,'implicit-study')
            deadline=time.monotonic()+8
            while time.monotonic()<deadline:
                with self.app.workspace() as ws:
                    result=json.loads(ws.conn.execute('SELECT result FROM web_runs WHERE id=?',(run,)).fetchone()[0] or '{}')
                if result.get('paper_notes_status')=='recorded':break
                time.sleep(.03)
            self.assertEqual(result.get('paper_notes_status'),'recorded')
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0]['discussion_papers'][0]['url'],PAPER['url'])
        with self.app.workspace() as ws:
            self.assertEqual(ws.conn.execute('SELECT summary FROM paper_discussion_notes').fetchone()[0],
                             'CTC 使用序列对齐，Attention 逐步生成。')

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.app=WebApp(Config(llm_mode='mock',search_mode='mock',db_path=self.root/'web.db',workspace_dir=self.root))
    def tearDown(self):self.app.close();self.temp.cleanup()
    def pair(self,ws,item='main',answer=ANSWER,question=QUESTION):
        current=self.app.item(ws,item)
        user=repo.add_message(ws.conn,current['conversation_id'],'user',question)
        reply=repo.add_message(ws.conn,current['conversation_id'],'assistant',answer)
        packet=paper_notes.prepare(ws,current,{'paper_focus':PAPER},reply['id'])
        return current,user,reply,packet
    def save(self,ws,packet,notes=None):
        return paper_notes.save(ws,packet,[dict(NOTE)] if notes is None else notes)
    def test_automatic_note_retains_table_question_and_source_without_mastery_inference(self):
        with self.app.workspace() as ws,ws.conn:
            item,user,answer,packet=self.pair(ws)
            saved=self.save(ws,packet);paper_id=saved[0]['paper_id']
            value=paper_hub.detail(ws,paper_id)
            self.assertEqual(value['paper']['study']['status'],'reading')
            self.assertEqual(value['paper']['study']['mastery'],'unknown')
            self.assertEqual(value['paper']['study']['note'],'')
            note=value['discussions']['notes'][0]
            self.assertIn('| CTC |',note['note'])
            self.assertEqual(note['user_message_id'],user['id'])
            self.assertEqual(note['assistant_message_id'],answer['id'])
            self.assertEqual(note['user_state'],'questioned')
            self.assertEqual(ws.conn.execute('SELECT COUNT(*) FROM learning_events').fetchone()[0],0)
            self.assertEqual(ws.conn.execute('SELECT COUNT(*) FROM assistant_memories').fetchone()[0],0)
    def test_a_turn_explicitly_without_paper_references_does_not_reuse_an_old_focus(self):
        with self.app.workspace() as ws,ws.conn:
            item,_,reply,_=self.pair(ws,question='换个话题，元组可以增添元素吗？')
            packet=paper_notes.prepare(ws,item,{'paper_focus':PAPER,'referenced_papers':[]},reply['id'])
            self.assertIsNone(packet)

    def test_paper_evidence_uses_a_real_same_paper_quote_and_hides_on_manual_replacement(self):
        part="CTC sums the probabilities over all valid alignments."
        source={**PAPER,'content':'Section 2. Alignment. '+part,'read_depth':'full'}
        claim='CTC 聚合有效对齐路径的概率。'
        entries=[
            {'source_ref':0,'claim':claim,'quote':part,'location':'Section 2'},
            {'source_ref':0,'claim':claim,'quote':'The input was always empty.','location':'Section 100'},
            {'source_ref':1,'claim':claim,'quote':part,'location':'Section 2'},
        ]
        with self.app.workspace() as ws,ws.conn:
            _,_,_,packet=self.pair(ws)
            other={**source,'url':'https://arxiv.org/abs/2611.99999'}
            saved=paper_notes.save(ws,packet,[{**NOTE,'summary':claim,'paper_evidence':entries}],
                                   sources=[source,other])[0]
            note=paper_notes.topic(ws,saved['paper_id'],saved['topic_id'])
            self.assertEqual(note['paper_evidence'],[
                {'claim':claim,'quote':part,'url':PAPER['url'],'location':'Section 2','read_depth':'full'}])
            self.assertEqual(paper_notes.edit(ws,{'paper_id':saved['paper_id'],'topic_id':saved['topic_id'],
                'version':note['edit_version'],'body':'我重写了笔记。'})['paper_evidence'],[])

    def test_question_filter_only_returns_current_questioned_topics(self):
        with self.app.workspace() as ws,ws.conn:
            _,_,answer,packet=self.pair(ws)
            saved=self.save(ws,packet)[0]
            other={**PAPER,'url':'https://arxiv.org/abs/2611.54321','title':'第二篇论文'}
            item,_,other_answer,_=self.pair(ws)
            other_packet=paper_notes.prepare(ws,item,{'paper_focus':other},other_answer['id'])
            self.save(ws,other_packet,[{**NOTE,'paper_url':other['url'],'user_state':'discussed'}])
            self.assertEqual(paper_hub.catalog(ws,learned_only=True)['total'],2)
            self.assertEqual(paper_hub.catalog(ws,view='notes')['total'],2)
            found=paper_hub.catalog(ws,learned_only=True,questioned=True)['papers']
            self.assertEqual([paper['questioned_topic']['id'] for paper in found],[saved['topic_id']])
            ws.conn.execute("UPDATE messages SET kind='superseded' WHERE id=?",(answer['id'],))
            self.assertEqual(paper_hub.catalog(ws,learned_only=True,questioned=True)['total'],0)
            self.assertEqual(paper_hub.catalog(ws,view='notes')['total'],1)

    def test_retry_notebook_keeps_the_answer_and_newer_reading_revision(self):
        from lodestar.web.chat_runs import retry_notebook, notebook_status
        calls=[]
        class Audit:
            def __init__(self,config):self.config=config
            def close(self):pass
            def complete_json(self,role,system,payload,**kwargs):
                calls.append(role)
                if len(calls)==1:raise RuntimeError('unavailable')
                return {'items':[],'notes':[NOTE],
                        'study_updates':[{'paper_ref':0,'status':'later','user_quote':QUESTION}]}
        self.app.llm_factory=Audit
        with self.app.workspace() as ws,ws.conn:
            paper=paper_hub.remember(ws,PAPER,kind='manual',ref='trial')
        def gather(ws,llm,context,project_id,**callbacks):
            text=ANSWER+'\n\n[OCR 学习论文]('+PAPER['url']+')'
            callbacks['on_text'](text)
            return {**context,'papers':[PAPER],'answer':text,'grounding':{},'dialogue_events':[]}
        with patch('lodestar.agent.dialogue.gather',side_effect=gather) as foreground:
            run=self.app.submit('main',QUESTION,'failed-audit',reference_text=PAPER_REFERENCE)
            with self.app.lock:
                first=self.app.workers.get(run)
            if first:first.join(3)
            with self.app.workspace() as ws,ws.conn:
                item=self.app.item(ws,'main')
                message=ws.conn.execute("SELECT id,content FROM messages WHERE role='assistant'").fetchone()
                self.assertEqual(notebook_status(self.app,ws,item,[message['id']])[str(message['id'])]['paper_notes_status'],'error')
                self.assertEqual(ws.conn.execute('SELECT count(*) FROM paper_notebook_audits').fetchone()[0],1)
                paper_hub.update(ws,{'id':paper,'revision':1,'status':'read','note':'我自己的笔记'})
            self.assertEqual(retry_notebook(self.app,'main',message['id'])['paper_notes_status'],'pending')
            with self.app.lock:
                worker=self.app.workers.get('notebook:'+run)
            if worker:worker.join(3)
            self.assertEqual(retry_notebook(self.app,'main',message['id'])['paper_notes_status'],'recorded')
            foreground.assert_called_once()
        with self.app.workspace() as ws:
            self.assertEqual(ws.conn.execute("SELECT content FROM messages WHERE id=?",(message['id'],)).fetchone()[0],message['content'])
            current=paper_hub.detail(ws,paper)
            self.assertEqual(current['paper']['study']['status'],'read')
            self.assertEqual(current['paper']['study']['note'],'我自己的笔记')
            self.assertEqual(current['discussions']['total'],1)
            self.assertEqual(ws.conn.execute('SELECT count(*) FROM paper_notebook_audits').fetchone()[0],0)
        self.assertEqual(calls,['learning_exposure','learning_exposure'])

    def test_visible_bold_quote_maps_back_to_the_original_answer(self):
        answer='合并后只做**一次矩阵乘法**，推理路径与原模型一致。'
        quote='合并后只做一次矩阵乘法，推理路径与原模型一致。'
        with self.app.workspace() as ws,ws.conn:
            _,_,reply,packet=self.pair(ws,answer=answer)
            candidate={**NOTE,'block_ids':[0], 'value_quote':quote}
            self.assertEqual(self.save(ws,packet,[{**candidate,'value_quote':quote.replace('一次','两次')}]),[])
            saved=self.save(ws,packet,[candidate])[0]
            note=paper_notes.topic(ws,saved['paper_id'],saved['topic_id'])
            self.assertEqual(note['value_quote'],answer)
            self.assertEqual(note['note'],answer)
            self.assertEqual(note['source_messages'][0]['message_id'],reply['id'])
            _,_,_,repeat=self.pair(ws,answer=quote+' 继续保持冻结。')
            self.assertEqual(self.save(ws,repeat,[{**candidate,'topic':'同一结论','value_quote':quote}]),[])
        self.assertIsNone(paper_notes._quote_anchor('计算 `a**b**c` 的值。','计算 `abc` 的值。'))
        self.assertEqual(paper_notes._quote_anchor('实验前先==核对数据口径==再比较。','先核对数据口径再比较'),
                         '先==核对数据口径==再比较')
        self.assertIsNone(paper_notes._quote_anchor('保留 `==x==` 的值。','保留 `x` 的值。'))

    def test_rerun_is_idempotent_and_does_not_overwrite_prior_note(self):
        with self.app.workspace() as ws,ws.conn:
            _,_,_,packet=self.pair(ws);first=self.save(ws,packet)[0]
            revision=paper_hub.detail(ws,first['paper_id'])['paper']['study_revision']
            self.assertEqual(self.save(ws,packet,[{**NOTE,'note':'第二个摘要'}]),[])
            value=paper_hub.detail(ws,first['paper_id'])
            self.assertEqual(value['discussions']['total'],1)
            self.assertEqual(value['paper']['study_revision'],revision)
            self.assertNotEqual(value['discussions']['notes'][0]['note'],'第二个摘要')

    def test_study_summary_keeps_source_blocks_for_deduplication_and_source_invalidation(self):
        with self.app.workspace() as ws,ws.conn:
            _,_,reply,packet=self.pair(ws)
            prose='CTC 聚合对齐路径，自回归解码器逐步生成输出。'
            pid=self.save(ws,packet,[{**NOTE,'summary':prose}])[0]['paper_id']
            self.assertEqual(paper_notes.catalog(ws,pid)['notes'][0]['note'],prose+'\n\n'+ANSWER.split('\n\n')[1])
            _,_,_,repeat=self.pair(ws)
            self.assertEqual(self.save(ws,repeat),[])
            ws.conn.execute('UPDATE messages SET content=? WHERE id=?',('回答已修订',reply['id']))
            self.assertEqual(paper_notes.catalog(ws,pid)['total'],0)

    def test_summary_retains_missing_visuals_once_and_never_restores_omitted_sources(self):
        table=ANSWER.split('\n\n')[1]
        diagram='```mermaid\nflowchart LR\n A[特征] --> B[序列]\n```'
        summary='**两条路线**\n\n'+table
        with self.app.workspace() as ws,ws.conn:
            _,_,_,packet=self.pair(ws,answer=table+'\n\n'+diagram)
            saved=self.save(ws,packet,[{**NOTE,'summary':summary}])[0]
            note=paper_notes.topic(ws,saved['paper_id'],saved['topic_id'],truncate=False)
            self.assertEqual(note['note'],summary+'\n\n'+diagram)
            ref=note['blocks'][0]['ref'].split(':')[0]
            self.assertEqual(paper_notes._study_text(note['blocks'][:1],{ref:(summary,2)}),table)
            self.assertEqual(paper_notes._study_text(note['blocks'],{ref:(note['note'],2)}),note['note'])
        self.assertFalse(list(paper_notes._visuals('```text\n'+table+'\n```')))
        self.assertFalse(list(paper_notes._visuals(diagram[:-3])))

    def test_explicit_review_can_replace_old_blocks_with_a_sourced_flowchart(self):
        with self.app.workspace() as ws,ws.conn:
            _,_,_,first=self.pair(ws)
            saved=self.save(ws,first)[0]
            request='把已学的识别流程整理成流程图。'
            diagram='```mermaid\nflowchart LR\n A[特征] --> B[序列]\n```'
            _,_,_,packet=self.pair(ws,answer=diagram,question=request)
            old=packet['papers'][0]['notebook'][0]
            change={**NOTE,'existing_topic':saved['topic_id'],'information_gain':'structured_review',
                    'review_request_quote':request,'value_delta':'根据用户要求把原说明换成流程图。',
                    'block_ids':[0],'value_quote':'A[特征] --> B[序列]','drop_blocks':[b['ref'] for b in old['blocks']]}
            self.assertEqual(self.save(ws,packet,[{**change,'review_request_quote':''}]),[])
            self.assertTrue(self.save(ws,packet,[change]))
            self.assertEqual(paper_notes.topic(ws,saved['paper_id'],saved['topic_id'])['note'],diagram)

    def test_manual_note_survives_followups_and_source_removal(self):
        with self.app.workspace() as ws,ws.conn:
            item,_,reply,packet=self.pair(ws)
            saved=self.save(ws,packet)[0]
            paper_id,topic_id=saved['paper_id'],saved['topic_id']
            current=paper_notes.topic(ws,paper_id,topic_id)
            manual='复习时先对齐概念。\n\n| 路线 | 用途 |\n| --- | --- |\n| CTC | 文本行 |'
            patch={'paper_id':paper_id,'topic_id':topic_id,'version':current['edit_version'],'body':manual}
            edited=paper_notes.edit(ws,patch)
            self.assertEqual(edited['note'],manual)
            self.assertEqual(edited['source_messages'],current['source_messages'])
            with self.assertRaises(paper_notes.NoteConflict):
                paper_notes.edit(ws,{**patch,'body':'旧版本不能覆盖笔记'})
            addition='逐字生成的解码器需要按输出顺序执行。'
            _,_,follow,packet=self.pair(ws,answer=addition)
            merge={**NOTE,'existing_topic':topic_id,'value_quote':addition,'block_ids':[0],
                   'value_kind':'boundary','user_state':'discussed'}
            self.assertEqual(len(self.save(ws,packet,[merge])),1)
            current=paper_notes.topic(ws,paper_id,topic_id)
            self.assertEqual(current['note'],manual+'\n\n### 后续讨论\n\n'+addition)
            ws.conn.execute("UPDATE messages SET kind='superseded' WHERE id IN (?,?)",(reply['id'],follow['id']))
            self.assertEqual(paper_notes.topic(ws,paper_id,topic_id)['note'],manual)
            self.assertEqual(paper_notes.topic(ws,paper_id,topic_id)['source_count'],0)
            self.assertEqual(paper_notes.catalog(ws,paper_id,item=item)['total'],0)

    def test_http_edit_retains_sources_and_rejects_stale_versions(self):
        with self.app.workspace() as ws,ws.conn:
            _,_,_,packet=self.pair(ws)
            saved=self.save(ws,packet)[0]
        server=make_server(self.app,0)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        endpoint=f'http://127.0.0.1:{server.server_port}/api/paper-discussions'
        paper_id,topic_id=saved['paper_id'],saved['topic_id']
        try:
            note=requests.get(endpoint,params={'paper':paper_id,'topic':topic_id},timeout=5).json()
            payload={'paper_id':paper_id,'topic_id':topic_id,'body':'一条改过的学习笔记','version':note['edit_version']}
            self.assertEqual(requests.post(endpoint,json=payload,timeout=5).status_code,403)
            headers={'X-Lodestar-Token':self.app.token}
            updated=requests.post(endpoint,json=payload,headers=headers,timeout=5)
            self.assertEqual(updated.status_code,200)
            self.assertEqual(updated.json()['note'],payload['body'])
            self.assertEqual(updated.json()['source_messages'],note['source_messages'])
            self.assertEqual(requests.post(endpoint,json=payload,headers=headers,timeout=5).status_code,409)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
    def test_missing_value_unselected_quotes_and_repeated_rounds_do_not_become_notes(self):
        with self.app.workspace() as ws,ws.conn:
            _,_,_,packet=self.pair(ws)
            for changes in ({'value_kind':'chat'},{'value_delta':''},{'information_gain':'rewording'},{'information_gain':'repeat'},{'value_quote':'模型编造的新增知识'},{'block_ids':[0]}):
                self.assertEqual(self.save(ws,packet,[{**NOTE,**changes}]),[])
            pid=self.save(ws,packet)[0]['paper_id']
            _,_,_,repeat=self.pair(ws,question='再说一遍刚才的比较。')
            self.assertEqual(self.save(ws,repeat),[])
            _,_,_,new_heading=self.pair(ws,answer=ANSWER+'\n\n换个新标题再讲一次。')
            self.assertEqual(self.save(ws,new_heading,[{**NOTE,'block_ids':[0,1,2]}]),[])
            self.assertEqual(paper_notes.catalog(ws,pid)['total'],1)
    def test_over_selected_valid_blocks_keep_only_the_source_anchor_instead_of_copying_the_whole_answer(self):
        with self.app.workspace() as ws,ws.conn:
            table='| 路线 | 机制 |\n| --- | --- |\n'+'\n'.join(f'| 路线{i} | 不同机制的具体解释与必要前提{i} |' for i in range(20))
            paragraphs=['普通补充说明'+str(i) for i in range(12)];paragraphs.insert(3,table)
            _,_,_,packet=self.pair(ws,answer='\n\n'.join(paragraphs))
            saved=self.save(ws,packet,[{**NOTE,'block_ids':list(range(13)),'value_quote':table}])
            self.assertEqual(len(saved),1)
            note=paper_notes.catalog(ws,saved[0]['paper_id'])['notes'][0]
            self.assertEqual(note['note'],table)
            self.assertNotIn('普通补充说明',note['note'])
            self.assertEqual(len(note['value_quote']),500)
    def test_a_supplement_updates_one_topic_with_sources_instead_of_making_a_chat_card(self):
        with self.app.workspace() as ws,ws.conn:
            _,_,_,first=self.pair(ws);saved=self.save(ws,first)[0];pid=saved['paper_id']
            point='CTC 的条件独立假设限制了直接表达输出字符之间的依赖。'
            _,_,_,packet=self.pair(ws,answer='## 补充\n\n'+point,question='再解释一下 CTC 的条件独立假设。')
            update={**NOTE,'existing_topic':saved['topic_id'],'block_ids':[1],
                'value_kind':'boundary','value_quote':point,'user_state':'discussed','state_quote':''}
            result=self.save(ws,packet,[update])
            self.assertEqual(result[0]['action'],'updated')
            value=paper_notes.catalog(ws,pid)
            self.assertEqual(value['total'],1);note=value['notes'][0]
            self.assertIn('| CTC |',note['note']);self.assertIn(point,note['note'])
            self.assertEqual(note['source_count'],2)
            self.assertEqual(note['user_state'],'questioned')
            self.assertEqual(note['user_quote'],NOTE['state_quote'])
            self.assertNotIn('再解释一下',note['user_quote'])
    def test_correction_replaces_only_selected_old_blocks_and_deleted_sources_are_not_read(self):
        with self.app.workspace() as ws,ws.conn:
            wrong='旧的讨论认为 CTC 必须依靠逐字切分。'
            _,_,old_reply,first=self.pair(ws,answer='## CTC\n\n'+wrong)
            saved=self.save(ws,first,[{**NOTE,'value_kind':'mechanism','value_quote':wrong}])[0]
            correct='CTC 不需要逐字切分，而是通过空白符及折叠规则对齐文字序列。'
            _,_,_,packet=self.pair(ws,answer='## 纠正\n\n'+correct)
            existing=packet['papers'][0]['notebook'][0]
            remove=[b['ref'] for b in existing['blocks'] if wrong in b['text']]
            update={**NOTE,'existing_topic':saved['topic_id'],'block_ids':[1],'drop_blocks':remove,
                'value_kind':'correction','value_quote':correct,'user_state':'discussed','state_quote':''}
            self.assertEqual(len(self.save(ws,packet,[update])),1)
            note=paper_notes.catalog(ws,saved['paper_id'])['notes'][0]
            self.assertNotIn(wrong,note['note']);self.assertIn(correct,note['note'])
            ws.conn.execute('UPDATE messages SET content=? WHERE id=?',('原回答已被纠正',old_reply['id']))
            note=paper_notes.catalog(ws,saved['paper_id'])['notes'][0]
            self.assertIn(correct,note['note']);self.assertEqual(note['source_count'],1)
            self.assertNotIn(NOTE['state_quote'],note['user_quote'])
            self.assertEqual(note['user_state'],'discussed')
    def test_topic_updates_require_a_visible_frozen_revision_and_valid_removal_references(self):
        with self.app.workspace() as ws,ws.conn:
            _,_,_,first=self.pair(ws);saved=self.save(ws,first)[0]
            a='新的比较补充说明序列对齐的计算开销。'
            _,_,_,old_packet=self.pair(ws,answer='## 补充\n\n'+a)
            update={**NOTE,'existing_topic':saved['topic_id'],'block_ids':[1],'value_quote':a}
            self.assertEqual(self.save(ws,old_packet,[{**update,'existing_topic':999}]),[])
            self.assertEqual(self.save(ws,old_packet,[{**update,'drop_blocks':['999:0']}]),[])
            b='另一个新的比较补充了生成式识别的串行开销。'
            _,_,_,new_packet=self.pair(ws,answer='## 补充\n\n'+b)
            self.assertEqual(len(self.save(ws,new_packet,[{**update,'value_quote':b}])),1)
            self.assertEqual(self.save(ws,old_packet,[update]),[])
            self.assertIn(b,paper_notes.catalog(ws,saved['paper_id'])['notes'][0]['note'])
    def test_learning_state_can_change_without_copying_an_acknowledgment_or_creating_a_topic(self):
        with self.app.workspace() as ws,ws.conn:
            _,_,_,first=self.pair(ws);saved=self.save(ws,first)[0]
            question='这个机制现在我理解了。'
            _,_,_,packet=self.pair(ws,answer='好，之后继续学。',question=question)
            update={**NOTE,'existing_topic':saved['topic_id'],'value_kind':'learning_gap',
                'value_quote':question,'information_gain':'learning_state','user_state':'self_reported','state_quote':question,'block_ids':[]}
            self.assertEqual(self.save(ws,packet,[{**update,'existing_topic':None}]),[])
            self.assertEqual(len(self.save(ws,packet,[update])),1)
            value=paper_hub.detail(ws,saved['paper_id'])
            self.assertEqual(value['discussions']['total'],1)
            self.assertEqual(value['discussions']['notes'][0]['user_state'],'self_reported')
            self.assertNotIn('好，之后继续学',value['discussions']['notes'][0]['note'])
            self.assertEqual(value['paper']['study']['mastery'],'unknown')
            _,_,_,again=self.pair(ws,answer='好，之后继续学。',question=question)
            self.assertEqual(self.save(ws,again,[update]),[])
    def test_schema_upgrade_preserves_original_note_and_is_idempotent(self):
        conn=sqlite3.connect(':memory:')
        try:
            conn.executescript('''CREATE TABLE paper_discussion_notes (
                id INTEGER PRIMARY KEY,paper_id INTEGER,assistant_message_id INTEGER,note TEXT);
                INSERT INTO paper_discussion_notes VALUES(7,84,539,'原有笔记');''')
            paper_notes.initialize(conn);paper_notes.initialize(conn)
            self.assertEqual(conn.execute('SELECT id,note,topic_root,omit_blocks,value_kind FROM paper_discussion_notes').fetchone(),
                (7,'原有笔记',None,'[]','legacy'))
        finally:conn.close()
    def test_restructuring_requires_an_explicit_request_a_table_and_replacement_of_old_blocks(self):
        with self.app.workspace() as ws,ws.conn:
            _,_,_,first=self.pair(ws);saved=self.save(ws,first)[0]
            table='| 识别法 | 顺序 |\n| --- | --- |\n| CTC | 特征对齐 |\n| Attention | 逐字生成 |'
            request='把现有比较整理成复习表，替换重复的说明。'
            _,_,_,packet=self.pair(ws,answer='## 复习表\n\n'+table,question=request)
            old=packet['papers'][0]['notebook'][0]
            change={**NOTE,'existing_topic':saved['topic_id'],'information_gain':'structured_review',
                'review_request_quote':request,'value_delta':'按用户要求统一整理为复习表，替换先前的分散说明。',
                'block_ids':[1],'value_quote':'| CTC | 特征对齐 |','drop_blocks':[b['ref'] for b in old['blocks']]}
            self.assertEqual(self.save(ws,packet,[{**change,'drop_blocks':[]}]),[])
            self.assertEqual(self.save(ws,packet,[{**change,'review_request_quote':'用户没说过的话'}]),[])
            plain='只是用另一种说法重新讲解同样的识别机制。'
            _,_,_,plain_packet=self.pair(ws,answer=plain,question=request)
            self.assertEqual(self.save(ws,plain_packet,[{**change,'block_ids':[0],'value_quote':plain}]),[])
            self.assertEqual(len(self.save(ws,packet,[change])),1)
            note=paper_notes.catalog(ws,saved['paper_id'])['notes'][0]
            self.assertEqual(note['note'],table)
            self.assertEqual(note['source_count'],2)
    def test_a_short_continue_request_can_still_have_substantive_new_findings(self):
        with self.app.workspace() as ws,ws.conn:
            finding='实验比较补充了不同文档长度下的生成效率趋势，并给出了可回溯的评测记录。'
            _,_,_,packet=self.pair(ws,answer=finding,question='继续。')
            saved=self.save(ws,packet,[{**NOTE,'block_ids':[0],'value_kind':'finding','value_quote':finding,
                'value_delta':'首次保留文档长度与生成效率的实验比较这一知识增量。','user_state':'discussed','state_quote':''}])
            self.assertEqual(len(saved),1)
            note=paper_notes.catalog(ws,saved[0]['paper_id'])['notes'][0]
            self.assertEqual(note['note'],finding);self.assertEqual(note['user_quote'],'')
    def test_an_assistant_guess_is_not_a_user_learning_state(self):
        with self.app.workspace() as ws,ws.conn:
            _,_,_,first=self.pair(ws);saved=self.save(ws,first)[0]
            _,_,_,packet=self.pair(ws,answer='你已经理解了这个机制。',question='我现在掌握得怎么样？')
            guess={**NOTE,'existing_topic':saved['topic_id'],'value_kind':'learning_gap',
                'information_gain':'learning_state','value_quote':'你已经理解了这个机制',
                'value_delta':'助手判断用户已经理解了这个机制，尝试改变学习状态。',
                'user_state':'self_reported','state_quote':'你已经理解了这个机制','block_ids':[]}
            self.assertEqual(self.save(ws,packet,[guess]),[])
            value=paper_hub.detail(ws,saved['paper_id'])
            self.assertEqual(value['discussions']['notes'][0]['user_state'],'questioned')
            self.assertEqual(value['paper']['study']['mastery'],'unknown')
    def test_invalid_paper_quotes_state_and_oversized_fields_cannot_write(self):
        with self.app.workspace() as ws,ws.conn:
            _,_,_,packet=self.pair(ws)
            for changes in ({'paper_url':'https://arxiv.org/abs/2611.99999'}, {'user_state':'mastered'}, {'block_ids':[999]},
                            {'topics':['x'*81]}):
                self.assertEqual(self.save(ws,packet,[{**NOTE,**changes}]),[],changes)
            self.assertEqual(ws.conn.execute('SELECT COUNT(*) FROM paper_discussion_notes').fetchone()[0],0)
    def test_model_cannot_fabricate_user_quotes_or_replace_host_bound_sources(self):
        with self.app.workspace() as ws,ws.conn:
            _,user,answer,packet=self.pair(ws)
            pid=self.save(ws,packet,[{**NOTE,'user_quote':'从未说过的自评','answer_quote':'捏造的结论'}])[0]['paper_id']
            note=paper_notes.catalog(ws,pid)['notes'][0]
            self.assertEqual(note['user_quote'],NOTE['state_quote'])
            self.assertEqual(note['answer_quote'],ANSWER)
            self.assertNotIn('从未说过的自评',str(note))
    def test_note_body_is_always_extracted_and_extra_valid_topics_are_bounded(self):
        with self.app.workspace() as ws,ws.conn:
            _,_,_,packet=self.pair(ws)
            pid=self.save(ws,packet,[{**NOTE,'topics':['知识点'+str(i) for i in range(10)],'note':'虚构结论，不应被保存'}])[0]['paper_id']
            value=paper_notes.catalog(ws,pid)['notes'][0]
            self.assertEqual(value['note'],ANSWER)
            self.assertEqual(len(value['topics']),6)
            self.assertNotIn('虚构结论',str(value))
    def test_state_without_actual_user_support_stays_discussed(self):
        with self.app.workspace() as ws,ws.conn:
            _,_,_,packet=self.pair(ws)
            pid=self.save(ws,packet,[{**NOTE,'state_quote':'我已完全掌握'}])[0]['paper_id']
            self.assertEqual(paper_notes.catalog(ws,pid)['notes'][0]['user_state'],'discussed')
    def test_code_blocks_keep_blank_lines_and_model_reads_disclose_truncation(self):
        blocks=discussion_blocks('## 示例\n\n```python\nprint(1)\n\nprint(2)\n```\n\n说明')
        self.assertEqual(len(blocks),3)
        self.assertIn('print(1)\n\nprint(2)',blocks[1]['text'])
        with self.app.workspace() as ws,ws.conn:
            item,_,_,packet=self.pair(ws,answer='## 长段落\n\n'+'机制说明。'*700)
            pid=self.save(ws,packet,[{**NOTE,'value_kind':'mechanism','value_quote':'机制说明。'*3}])[0]['paper_id']
            self.assertGreater(len(paper_notes.catalog(ws,pid)['notes'][0]['note']),2400)
            model=paper_notes.catalog(ws,pid,item=item)['notes'][0]
            self.assertEqual(len(model['note']),2400)
            self.assertTrue(model['note_truncated'])

    def test_concurrent_manual_edits_keep_note_self_assessment_and_status(self):
        with self.app.workspace() as ws,ws.conn:
            paper_id=paper_hub.remember(ws,PAPER,kind='manual',ref='fixture')
            _,_,_,packet=self.pair(ws)
            paper_hub.update(ws,{'id':paper_id,'revision':1,'status':'later','mastery':'understand','note':'用户手写笔记'})
            self.save(ws,packet)
            state=paper_hub.detail(ws,paper_id)['paper']['study']
            self.assertEqual((state['status'],state['mastery'],state['note']),('later','understand','用户手写笔记'))
    def test_reading_completion_uses_user_source_preserves_self_assessment_and_is_idempotent(self):
        with self.app.workspace() as ws,ws.conn:
            pid=paper_hub.remember(ws,PAPER,kind='manual',ref='fixture')
            paper_hub.update(ws,{'id':pid,'revision':1,'status':'reading','mastery':'aware','note':'我的笔记'})
            _,user,reply,packet=self.pair(ws,question='这篇论文我已经读完了，先结束这篇。')
            update={'paper_ref':0,'status':'read','user_quote':'这篇论文我已经读完了'}
            result=paper_notes.save_study(ws,packet,[update])
            self.assertTrue(result[0]['applied'])
            state=paper_hub.detail(ws,pid)['paper']['study']
            self.assertEqual((state['status'],state['mastery'],state['note']),('read','aware','我的笔记'))
            self.assertEqual(ws.conn.execute('SELECT source FROM paper_study_changes ORDER BY id DESC LIMIT 1').fetchone()[0],'discussion:'+str(reply['id']))
            self.assertEqual(paper_notes.save_study(ws,packet,[update]),[])
            self.assertEqual(paper_hub.detail(ws,pid)['paper']['study_revision'],state['revision'])
    def test_reading_update_rejects_unsupported_quotes_stale_versions_and_changed_sources(self):
        with self.app.workspace() as ws,ws.conn:
            _,_,answer,packet=self.pair(ws)
            update={'paper_ref':0,'status':'read','user_quote':'我已经读完了'}
            self.assertEqual(paper_notes.save_study(ws,packet,[update]),[])
            update['user_quote']='这个机制我还没听懂'
            self.assertEqual(paper_notes.save_study(ws,packet,[{**update,'status':'mastered'}]),[])
            for ref in (True,-1,99,'0'):
                self.assertEqual(paper_notes.save_study(ws,packet,[{**update,'paper_ref':ref}]),[])
            pid=paper_hub.remember(ws,PAPER,kind='manual',ref='fixture')
            paper_hub.update(ws,{'id':pid,'revision':1,'status':'later'})
            self.assertEqual(paper_notes.save_study(ws,packet,[update]),[])
            _,_,answer,packet=self.pair(ws)
            ws.conn.execute("UPDATE messages SET kind='superseded' WHERE id=?",(answer['id'],))
            self.assertEqual(paper_notes.save_study(ws,packet,[update]),[])
            self.assertEqual(paper_hub.detail(ws,pid)['paper']['study']['status'],'later')
    def test_explicit_defer_is_not_undone_by_a_discussion_note_in_the_same_turn(self):
        with self.app.workspace() as ws,ws.conn:
            pid=paper_hub.remember(ws,PAPER,kind='manual',ref='fixture')
            paper_hub.update(ws,{'id':pid,'revision':1,'status':'later'})
            _,_,_,packet=self.pair(ws,question='这个 CTC 对比先记着，这篇以后再学。')
            updates=paper_notes.save_study(ws,packet,[{'paper_ref':0,'status':'later','user_quote':'这篇以后再学'}])
            self.assertFalse(updates[0]['applied'])
            paper_notes.save(ws,packet,[NOTE],preserve_reading={r['paper_id'] for r in updates})
            self.assertEqual(paper_hub.detail(ws,pid)['paper']['study']['status'],'later')
    def test_changed_deleted_or_retired_source_does_not_write(self):
        for mode in ('edited','superseded','retired','foreign'):
            with self.subTest(mode=mode),self.app.workspace() as ws,ws.conn:
                _,user,answer,packet=self.pair(ws)
                if mode=='edited':ws.conn.execute('UPDATE messages SET content=? WHERE id=?',('修改后的回答',answer['id']))
                if mode=='superseded':ws.conn.execute("UPDATE messages SET kind='superseded' WHERE id=?",(answer['id'],))
                if mode=='retired':ws.conn.execute("UPDATE web_items SET context_after=? WHERE id='main'",(answer['id'],))
                if mode=='foreign':ws.conn.execute("UPDATE web_items SET owner='foreign' WHERE id='main'")
                self.assertEqual(self.save(ws,packet),[])
                ws.conn.execute("UPDATE web_items SET owner='local',context_after=0 WHERE id='main'")
    def test_saved_source_edits_hide_note_and_history_boundary_blocks_model_read(self):
        with self.app.workspace() as ws,ws.conn:
            item,user,answer,packet=self.pair(ws);pid=self.save(ws,packet)[0]['paper_id']
            ws.conn.execute("UPDATE web_items SET context_after=? WHERE id='main'",(answer['id'],))
            self.assertEqual(paper_notes.catalog(ws,pid)['total'],1)
            self.assertEqual(paper_notes.catalog(ws,pid,item=item)['total'],0)
            ws.conn.execute('UPDATE messages SET content=? WHERE id=?',('已经纠正的内容',answer['id']))
            self.assertEqual(paper_notes.catalog(ws,pid)['total'],0)
    def test_project_notes_are_not_returned_to_unrelated_model_scope(self):
        task=self.app.create('项目阅读')
        with self.app.workspace() as ws,ws.conn:
            project=ws.conn.execute("INSERT INTO projects(name,description,created_at,updated_at) VALUES('项目甲','',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)").lastrowid
            ws.conn.execute('UPDATE web_items SET project_id=? WHERE id=?',(project,task))
            _,_,_,packet=self.pair(ws,task);pid=self.save(ws,packet)[0]['paper_id']
            main=self.app.item(ws,'main')
            self.assertEqual(paper_notes.catalog(ws,pid)['total'],1)
            self.assertEqual(paper_notes.catalog(ws,pid,item=main)['total'],0)
            ws.conn.execute("UPDATE web_items SET project_id=? WHERE id='main'",(project,))
            self.assertEqual(paper_notes.catalog(ws,pid,item=self.app.item(ws,'main'))['total'],1)
    def test_tool_reads_scoped_notes_and_pagination_keeps_distinct_topics(self):
        with self.app.workspace() as ws,ws.conn:
            for i in range(4):
                point=f'第{i}种识别机制有自己独立的对齐与解码行为。'
                _,_,_,packet=self.pair(ws,answer=f'## 主题{i}\n\n'+point)
                pid=self.save(ws,packet,[{**NOTE,'topic':f'识别机制{i}','value_quote':point}])[0]['paper_id']
            first=paper_notes.catalog(ws,pid,limit=2)
            second=paper_notes.catalog(ws,pid,limit=2,before=first['next_before'])
            self.assertEqual(len({n['id'] for n in first['notes']+second['notes']}),4)
            self.assertIsNone(second['next_before'])
            current=self.app.item(ws,'main')
        tool=assistant_tools(self.app,current,'lookup','继续论文',lambda:None)['manage_paper']['handler']
        value=tool({'action':'list','id':pid})
        self.assertEqual(value['discussions']['total'],4)
        self.assertEqual(len(value['discussions']['notes']),3)
    def test_single_existing_audit_handles_discussion_without_paper_body(self):
        class Audit:
            calls=0
            def complete_json(self,role,system,payload,**kwargs):
                self.calls+=1;data=json.loads(payload)
                self.assertions=(role,data)
                return {'items':[],'notes':[NOTE]}
        with self.app.workspace() as ws,ws.conn:
            _,_,_,packet=self.pair(ws);audit=Audit();saved=[]
            result=record_exposure(ws,audit,None,self.app.user(),ANSWER,[],goal=QUESTION,
                discussion_papers=packet['papers'],on_discussion=lambda notes:saved.extend(self.save(ws,packet,notes)))
            self.assertEqual(result,[]);self.assertEqual(audit.calls,1);self.assertEqual(len(saved),1)
            self.assertEqual(audit.assertions[1]['discussion_papers'][0]['url'],PAPER['url'])
            self.assertEqual(audit.assertions[1]['explanation_blocks'][1]['text'],ANSWER.split('\n\n')[1])

    def test_same_audit_updates_reading_even_without_a_new_knowledge_note(self):
        class Audit:
            calls=0
            def complete_json(self,role,system,payload,**kwargs):
                self.calls+=1
                return {'items':[],'notes':[],'study_updates':[{'paper_ref':0,
                    'status':'read','user_quote':'这篇我读完了'}]}
        with self.app.workspace() as ws,ws.conn:
            _,_,_,packet=self.pair(ws,question='这篇我读完了，下次看另一篇。')
            audit=Audit();saved=[]
            record_exposure(ws,audit,None,self.app.user(),ANSWER,[],goal='这篇我读完了，下次看另一篇。',
                discussion_papers=packet['papers'],on_notebook=lambda value:saved.extend(paper_notes.save_study(ws,packet,value['study_updates'])))
            self.assertEqual(audit.calls,1);self.assertEqual(saved[0]['status'],'read')
            self.assertEqual(paper_hub.detail(ws,saved[0]['paper_id'])['discussions']['total'],0)

    def test_foreground_reply_automatically_records_notes_without_a_remember_request(self):
        calls=[]
        class Audit:
            def __init__(self,config):self.config=config
            def close(self):pass
            def complete_json(self,role,system,payload,**kwargs):
                calls.append(role);return {'items':[],'notes':[NOTE]}
        self.app.llm_factory=Audit
        def gather(ws,llm,context,project_id,**callbacks):
            answer=ANSWER+'\n\n[OCR 学习论文]('+PAPER['url']+')'
            callbacks['on_text'](answer)
            return {**context,'papers':[PAPER], 'answer':answer,'grounding':{},'dialogue_events':[]}
        with patch('lodestar.agent.dialogue.gather',side_effect=gather):
            run=self.app.submit('main',QUESTION,'automatic-study-note',reference_text=PAPER_REFERENCE)
            deadline=time.monotonic()+5
            while time.monotonic()<deadline:
                value=self.app.events(run,0)
                if value['run']['status']=='completed':break
                time.sleep(.01)
            self.assertEqual(value['run']['status'],'completed')
            self.app.close()
        with self.app.workspace() as ws:
            row=ws.conn.execute('SELECT paper_id FROM paper_discussion_notes').fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(paper_hub.detail(ws,row[0])['discussions']['total'],1)
            result=json.loads(ws.conn.execute('SELECT result FROM web_runs WHERE id=?',(run,)).fetchone()[0])
            self.assertEqual(result['paper_notes_status'],'recorded')
            self.assertEqual(calls,['learning_exposure'])


if __name__=='__main__':unittest.main()
