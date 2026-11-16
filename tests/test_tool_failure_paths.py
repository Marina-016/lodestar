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
    def test_unavailable_web_provider_is_not_retried_with_new_queries_in_same_turn(self):
        self.llm.dialogue_step.side_effect=[test_dialogue.calls({'action':'search_web','query':'first query'},{'action':'search_web','query':'different query'}),test_dialogue.answer('网页入口当前不可用，无法核实。')]
        with patch('lodestar.tools.registry.call_tool',return_value={'sources':[],'error':'captcha','failure_kind':'provider_unavailable'}) as call:
            result=gather(self.ws,self.llm,{'message':'网页研究','papers':[]},max_calls=4)
        self.assertEqual(call.call_count,1)
        self.assertFalse(result['dialogue_events'][1]['executed'])
        self.assertIn('unavailable',result['dialogue_events'][1]['result']['error'])
