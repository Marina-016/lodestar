import json,unittest,tempfile
from unittest.mock import Mock,patch
from lodestar.memory import papers,repo
from lodestar.web import paper_hub
from lodestar.web.tools import assistant_tools
from lodestar.agent.dialogue import _validate,gather
from lodestar.agent import continuity
from lodestar.providers.tool_markup import ToolMarkupGuard
from tests import test_web,test_dialogue

class PaperToolFailureTests(unittest.TestCase):
    setUp=test_web.WebTest.setUp
    tearDown=test_web.WebTest.tearDown
    def seed(self):
        with self.app.workspace() as ws,ws.conn:
            self.item=self.app.item(ws,'main')
            repo.add_message(ws.conn,self.item['conversation_id'],'user','只更新这篇论文的关键词，不改变掌握情况。')
            p=papers.save(ws.conn,{'title':'Test Paper','url':'https://arxiv.org/abs/2601.00001','keywords':['old']})['paper']
            paper_hub.ensure_state(ws.conn,p['id'])
            paper_hub.update(ws,{'id':p['id'],'revision':1,'status':'later'})
            paper_hub.update(ws,{'id':p['id'],'revision':2,'status':'reading'})
            return paper_hub.detail(ws,p['id'])
    def tool(self):return assistant_tools(self.app,self.item,'tool-failure-test','只更新关键词',lambda:None)['manage_paper']['handler']
    def test_keyword_update_uses_metadata_revision_and_really_persists(self):
        before=self.seed();p=before['paper']
        value=self.tool()({'action':'update','id':p['id'],'revision':p['revision'],'keywords':['GTS','verification']})
        with self.app.workspace() as ws:
            saved=paper_hub.detail(ws,p['id'])['paper']
            self.assertEqual(saved['recorded_keywords'],['GTS','verification'])
            self.assertEqual(saved['study'],p['study'])
        self.assertTrue(value['applied'])
    def test_replayed_keyword_call_remains_successful_after_version_has_advanced(self):
        p=self.seed()['paper']
        payload={'action':'update','id':p['id'],'revision':p['revision'],'keywords':['GTS','contracts']}
        tool=self.tool()
        first=tool(payload)
        again=tool(payload)
        self.assertTrue(again['unchanged'])
        self.assertEqual(first['paper']['paper_revision'],again['paper']['paper_revision'])
        self.assertEqual(again['paper']['recorded_keywords'],['GTS','contracts'])
        self.assertEqual(again['paper']['study_revision'],p['study']['revision'])

    def test_list_exposes_separate_revision_names(self):
        p=self.seed()['paper'];listed=self.tool()({'action':'list'})['papers'][0]
        self.assertEqual(listed['paper_revision'],p['revision'])
        self.assertEqual(listed['study_revision'],p['study']['revision'])
    def test_conflict_returns_current_values_and_does_not_overwrite(self):
        p=self.seed()['paper']
        with self.app.workspace() as ws,ws.conn:
            papers.save(ws.conn,{'id':p['id'],'revision':p['revision'],'title':'Human edited','url':p['canonical_url'],'keywords':['human']})
        value=self.tool()({'action':'update','id':p['id'],'paper_revision':p['revision'],'keywords':['model']})
        self.assertEqual(value['error'],'paper_conflict');self.assertFalse(value['applied'])
        self.assertEqual(value['current']['paper']['recorded_keywords'],['human'])
    def test_mixed_update_is_atomic_when_study_revision_is_stale(self):
        p=self.seed()['paper']
        value=self.tool()({'action':'update','id':p['id'],'paper_revision':p['revision'],'study_revision':1,'keywords':['new'],'status':'read'})
        self.assertEqual(value['error'],'paper_conflict')
        with self.app.workspace() as ws:
            current=paper_hub.detail(ws,p['id'])['paper']
            self.assertEqual(current['recorded_keywords'],['old']);self.assertEqual(current['study']['status'],'reading')
    def test_repeated_success_is_a_noop_and_does_not_bump_versions(self):
        p=self.seed()['paper'];payload={'action':'update','id':p['id'],'paper_revision':p['revision'],'keywords':['new']}
        first=self.tool()(payload);second=self.tool()(payload)
        self.assertTrue(second['unchanged']);self.assertEqual(second['paper']['paper_revision'],first['paper']['paper_revision'])
        self.assertEqual(second['paper']['study_revision'],p['study']['revision'])

class ValidationFailureTests(unittest.TestCase):
    def test_working_state_object_array_reaches_its_handler(self):
        with tempfile.TemporaryDirectory() as root:
            from pathlib import Path
            from lodestar.context import Workspace
            from lodestar.config import Config
            ws=Workspace(Config(llm_mode='mock',db_path=Path(root)/'db',workspace_dir=Path(root)))
            try:
                cid='fixture';repo.create_conversation(ws.conn,cid)
                message=repo.add_message(ws.conn,cid,'user','Use standard library only.')
                tools=continuity.tool(ws.conn,cid,message['id'],0)
                args={'entries':[{'key':'constraint','kind':'constraint','content':'standard library only','source_messages':[message['id']],'status':'active'}]}
                self.assertIsNone(_validate('update_conversation',args,None,tools))
                self.assertEqual(tools['update_conversation']['handler'](args)['saved'],['constraint'])
                args['entries'][0]['source_messages']=[True]
                self.assertIsNotNone(_validate('update_conversation',args,None,tools))
            finally:ws.close()
    def test_standalone_protocol_marker_reserves_the_entire_call_block(self):
        text='<dots_function_call>\n>\n<invoke name="search_papers">\n<parameter name="query">query</parameter>'
        guard=ToolMarkupGuard();out=''.join(guard.feed(c) for c in text)+guard.feed(final=True)
        self.assertEqual(out,'');self.assertTrue(guard.invalid)

class ProviderFailureTests(unittest.TestCase):
    setUp=test_dialogue.DialogueTests.setUp
    tearDown=test_dialogue.DialogueTests.tearDown
    def test_two_provider_failures_keep_capabilities_distinct_and_reset_next_turn(self):
        count=[0]
        def step(system,messages,tools,on_text):
            i=count[0];count[0]+=1
            if i==0:return test_dialogue.calls({'action':'search_web','query':'formal verification'})
            if i==1:
                status=json.loads(messages[-1]['content'][0]['content'])['tool_status']
                self.assertTrue(status['tool_was_available'])
                self.assertFalse(status['other_tools_affected'])
                self.assertNotIn('search_web',{t['name'] for t in tools})
                self.assertIn('search_papers',{t['name'] for t in tools})
                return test_dialogue.calls({'action':'search_papers','query':'formal verification survey'})
            self.assertIn('"tool": "search_web"',system)
            self.assertIn('"tool": "search_papers"',system)
            return test_dialogue.answer('网页入口要求验证码，论文接口这次超时；工具仍存在。')
        self.llm.dialogue_step.side_effect=step
        with patch('lodestar.tools.registry.call_tool',side_effect=[
            {'sources':[],'error':'verification required','failure_kind':'provider_unavailable','error_type':'human_verification'},
            {'sources':[],'error':'arXiv timeout','failure_kind':'provider_unavailable','retry_after':10}]) as call:
            result=gather(self.ws,self.llm,{'message':'什么是形式化验证？','papers':[]},max_calls=4)
        self.assertEqual(call.call_count,2)
        runtime=result['assistant_runtime']
        self.assertEqual(runtime['temporarily_suppressed_tools'],['search_web'])
        self.assertIn('search_papers',runtime['available_tools'])
        self.assertIn('read_webpage',runtime['available_tools'])
        self.assertIn('search_web',runtime['tools_offered_this_response'])
        from lodestar.agent.evidence import answer_context
        packet=answer_context(result)
        self.assertTrue(packet['operations'][0]['tool_status']['tool_was_available'])
        def fresh(system,messages,tools,on_text):
            self.assertIn('search_web',{t['name'] for t in tools})
            self.assertNotIn('verification required',system)
            return test_dialogue.answer('继续解释概念。')
        self.llm.dialogue_step.side_effect=fresh
        next_result=gather(self.ws,self.llm,{**result,'message':'继续解释这个概念。'},max_calls=4)
        self.assertEqual(next_result['assistant_runtime']['provider_failures'],[])
        self.assertEqual(next_result['assistant_runtime']['temporarily_suppressed_tools'],[])

    def test_web_failure_does_not_block_an_independent_paper_search(self):
        self.llm.dialogue_step.side_effect=[
            test_dialogue.calls({'action':'search_web','query':'formal verification'}),
            test_dialogue.calls({'action':'search_papers','query':'formal verification survey'}),
            test_dialogue.answer('网页入口受限，论文检索成功，已有可核对来源。')]
        paper={'url':'https://arxiv.org/abs/1807.00048v3','title':'Formal Verification Survey','source_type':'paper','abstract':'Survey evidence.'}
        with patch('lodestar.tools.registry.call_tool',side_effect=[
            {'sources':[],'error':'captcha','failure_kind':'provider_unavailable'},
            {'sources':[paper]}]) as call:
            result=gather(self.ws,self.llm,{'message':'什么是形式化验证？','papers':[]},max_calls=4)
        self.assertEqual(call.call_count,2)
        self.assertEqual(result['grounding']['tool_dispatches'],2)
        self.assertEqual(result['candidates'][0]['url'],paper['url'])
        self.assertEqual(len(result['assistant_runtime']['provider_failures']),1)

    def test_unavailable_web_provider_is_not_retried_with_new_queries_in_same_turn(self):
        self.llm.dialogue_step.side_effect=[test_dialogue.calls({'action':'search_web','query':'first query'},{'action':'search_web','query':'different query'}),test_dialogue.answer('网页入口当前不可用，无法核实。')]
        with patch('lodestar.tools.registry.call_tool',return_value={'sources':[],'error':'captcha','failure_kind':'provider_unavailable'}) as call:
            result=gather(self.ws,self.llm,{'message':'网页研究','papers':[]},max_calls=4)
        self.assertEqual(call.call_count,1)
        self.assertFalse(result['dialogue_events'][1]['executed'])
        self.assertIn('unavailable',result['dialogue_events'][1]['result']['error'])
