import json,unittest
from types import SimpleNamespace
from unittest.mock import Mock,MagicMock
from lodestar.config import Config
from lodestar.llm import LLMClient,LLMError
from lodestar.providers.tool_markup import ToolMarkupGuard
from tests import test_dialogue as fixtures
from tests.test_dialogue import answer,calls

RAW='<dots_function_call>\n{"tool":"discover_papers","params":{"kind":"trending","days":7,"limit":8}}\n<dots_function_call>\n{"tool":"search_papers","params":"multi-agent collaboration","max_results":5}'

class MarkupTests(unittest.TestCase):
    def test_xml_invoke_variant_is_held_even_when_payload_prefix_is_split(self):
        for payload in ['invoke name="search_papers">\n<parameter name="query">KV cache</parameter>','invoke="search_papers">','<invoke name="search_papers">']:
            text='<dots_function_call>\n'+payload
            guard=ToolMarkupGuard();output=''.join(guard.feed(c) for c in text)+guard.feed(final=True)
            self.assertEqual(output,'');self.assertTrue(guard.invalid)

    def test_legacy_generic_xml_and_empty_call_marker_are_not_answers(self):
        for text in ['<dots_function_call>\n<read_webpage">\n<url>https://example.test</url>', '<dots_function_call>', '<dots_function_call>\n<', '<dots_function_call>\n[1,2]']:
            guard=ToolMarkupGuard();out=''.join(guard.feed(c) for c in text)+guard.feed(final=True)
            self.assertEqual(out,'');self.assertTrue(guard.invalid)

    def test_partial_stream_never_exposes_or_executes_raw_tool_json(self):
        for width in (1,2,9,len(RAW)):
            guard=ToolMarkupGuard();parts=[]
            text='我来查找。\n'+RAW
            for i in range(0,len(text),width):parts.append(guard.feed(text[i:i+width]))
            parts.append(guard.feed(final=True))
            self.assertEqual(''.join(parts),'我来查找。\n')
            self.assertTrue(guard.invalid)

    def test_code_examples_and_ordinary_text_remain_visible(self):
        for text in ['解释 `<dots_function_call>` 的含义。','```json\n'+RAW+'\n```','~~~text\n'+RAW+'\n~~~','<dots_function_call> 是标签名，不是命令。','普通文字<dots_function_call>']:
            guard=ToolMarkupGuard();out=''.join(guard.feed(c) for c in text)+guard.feed(final=True)
            self.assertEqual(out,text);self.assertFalse(guard.invalid)

    def test_old_bad_assistant_text_is_quarantined_only_in_prompt_view(self):
        from lodestar.agent.conversation import _history_context
        original={'id':7,'role':'assistant','content':RAW,'kind':'text'}
        view=_history_context([original])
        self.assertNotIn('<dots_function_call>',view[0]['content'])
        self.assertIn('not an execution receipt',view[0]['content'])
        self.assertEqual(original['content'],RAW)
        example={'id':8,'role':'assistant','content':'```json\n'+RAW+'\n```','kind':'text'}
        self.assertEqual(_history_context([example])[0]['content'],example['content'])

    def test_legacy_view_hides_bad_text_without_changing_storage_or_receipts(self):
        from lodestar.web.server import WebApp
        app=WebApp.__new__(WebApp)
        row={'id':9,'role':'assistant','kind':'text','content':RAW,'metadata':json.dumps({'action_receipts':[{'action':'manage_paper','id':7}]})}
        view=app._message_view(row,compact=True)
        self.assertEqual(view['kind'],'error');self.assertNotIn('<dots_function_call>',view['content'])
        self.assertEqual(view['metadata']['model_error']['code'],'tool_protocol')
        self.assertEqual(view['metadata']['action_receipts'],[{'action':'manage_paper','id':7}])
        self.assertEqual(row['content'],RAW);self.assertEqual(row['kind'],'text')

    def test_native_provider_marks_text_protocol_without_streaming_json(self):
        response=MagicMock(ok=True);response.status_code=200
        response.__enter__.return_value=response
        events=[{'choices':[{'delta':{'content':RAW[i:i+3]},'finish_reason':None}]} for i in range(0,len(RAW),3)]
        events.append({'choices':[{'delta':{},'finish_reason':'stop'}]})
        response.iter_lines.return_value=[*[(('data: '+json.dumps(e)).encode()) for e in events],b'data: [DONE]']
        transport=Mock();transport.post.return_value=response
        cfg=Config(llm_mode='mock',llm_provider='diandian',model='dots3-note-prev')
        client=LLMClient(cfg);client.mode='live';client._diandian=SimpleNamespace(base_url='https://example.test/v1',headers={},http=transport,usage=[],openai_options=lambda:{})
        emitted=[]
        result=client.dialogue_step('system',[{'role':'user','content':'lookup'}],[],on_text=emitted.append)
        self.assertEqual(emitted,[])
        self.assertEqual(result['content'],[{'type':'protocol_error','code':'text_tool_call'}])
        self.assertIn('No tools are available',transport.post.call_args.kwargs['json']['messages'][0]['content'])
        self.assertTrue(client.last_dialogue_observation['text_protocol_error'])
        self.assertEqual(client.last_dialogue_observation['wire_tool_calls'],0)

class ProtocolLoopTests(unittest.TestCase):
    setUp=fixtures.DialogueTests.setUp
    tearDown=fixtures.DialogueTests.tearDown
    run_dialogue=fixtures.DialogueTests.run_dialogue

    def host_tool(self):
        handler=Mock(return_value={'saved':True})
        return handler,{'host_note':{'description':'Test host action','input_schema':{'type':'object','properties':{'content':{'type':'string'}},'required':['content']},'handler':handler}}

    def test_repair_uses_real_tool_once_instead_of_executing_text(self):
        handler,tools=self.host_tool()
        self.llm.dialogue_step.side_effect=[{'role':'assistant','content':[{'type':'protocol_error','code':'text_tool_call'}]},calls({'action':'host_note','content':'confirmed'}),answer('已保存。')]
        result=self.run_dialogue(context={'message':'请保存此项','papers':[]},extra_tools=tools,max_calls=3)
        handler.assert_called_once_with({'content':'confirmed'})
        self.assertEqual(len(result['dialogue_events']),1)
        self.assertEqual(self.llm.dialogue_step.call_count,3)

    def test_reserved_final_repair_keeps_completed_action_and_disables_tools(self):
        handler,tools=self.host_tool();bad={'role':'assistant','content':[{'type':'protocol_error','code':'text_tool_call'}]}
        self.llm.dialogue_step.side_effect=[calls({'action':'host_note','content':'confirmed'}),bad,answer('已保存，以实际回执为准。')]
        result=self.run_dialogue(context={'message':'请保存此项','papers':[]},extra_tools=tools,max_calls=1)
        handler.assert_called_once_with({'content':'confirmed'})
        self.assertEqual(self.llm.dialogue_step.call_args_list[-1].args[2],[])
        self.assertEqual(result['answer'],'已保存，以实际回执为准。')
        self.assertEqual(self.llm.dialogue_step.call_count,3)

    def test_second_protocol_failure_stops_and_never_replays_prior_action(self):
        handler,tools=self.host_tool();bad={'role':'assistant','content':[{'type':'protocol_error','code':'text_tool_call'}]}
        self.llm.dialogue_step.side_effect=[calls({'action':'host_note','content':'confirmed'}),bad,bad]
        with self.assertRaises(LLMError) as caught:self.run_dialogue(context={'message':'请保存此项','papers':[]},extra_tools=tools,max_calls=4)
        self.assertEqual(caught.exception.code,'tool_protocol')
        handler.assert_called_once_with({'content':'confirmed'})
        self.assertEqual(self.llm.dialogue_step.call_count,3)

    def test_eight_operations_then_broken_final_preserves_sources_and_stops_tool_execution(self):
        bad={'role':'assistant','content':[{'type':'protocol_error','code':'text_tool_call'}]}
        self.llm.dialogue_step.side_effect=[
            calls({'action':'search_papers','queries':['one','two','three']}),
            calls({'action':'search_papers','queries':['four','five','six']}),
            calls({'action':'search_web','query':'authority check'}),
            calls({'action':'search_papers','query':'seventh paper search'}),bad,bad]
        source={'url':'https://arxiv.org/abs/2611.00001','title':'Candidate','source_type':'paper'}
        def lookup(ws,name,args):
            if name=='search_web':return {'sources':[],'error':'Requires verification','failure_kind':'provider_unavailable',
                                         'error_type':'human_verification','attempts':1}
            return {'sources':[source]}
        with fixtures.patch('lodestar.tools.registry.call_tool',side_effect=lookup) as tool:
            result=self.run_dialogue(max_calls=8)
        self.assertEqual(tool.call_count,4)
        self.assertEqual(result['grounding']['search_operations'],8)
        self.assertEqual(result['grounding']['completion_mode'],'evidence_fallback')
        self.assertIn('[Candidate]',result['answer'])
        self.assertNotIn('<dots_function_call>',result['answer'])
        self.assertTrue(result['assistant_runtime']['available_tools'])
        for final in self.llm.dialogue_step.call_args_list[-2:]:
            self.assertEqual(final.args[2],[])
            packet=final.args[1][0]['content']
            self.assertIn('"available_tools": []',packet)
            self.assertIn('"error_type": "human_verification"',packet)
            self.assertNotIn('Proactively maintain useful memory',final.args[0])

    def test_mid_loop_protocol_failure_finishes_with_evidence_instead_of_research_replay(self):
        bad={'role':'assistant','content':[{'type':'protocol_error','code':'text_tool_call'}]}
        self.llm.dialogue_step.side_effect=[calls({'action':'search_papers','query':'one'}),bad,bad,answer('根据已有候选，还不能确认权威性。')]
        with fixtures.patch('lodestar.tools.registry.call_tool',return_value={'sources':[{'url':'https://example.test/paper','title':'Candidate'}]}) as tool:
            result=self.run_dialogue(max_calls=5)
        self.assertEqual(tool.call_count,1)
        self.assertEqual(self.llm.dialogue_step.call_count,4)
        self.assertEqual(self.llm.dialogue_step.call_args.args[2],[])
        self.assertEqual(result['grounding']['completion_mode'],'reserved_answer')

    def test_protocol_fallback_never_replays_a_completed_mutation(self):
        handler,tools=self.host_tool()
        bad={'role':'assistant','content':[{'type':'protocol_error','code':'text_tool_call'}]}
        self.llm.dialogue_step.side_effect=[calls({'action':'host_note','content':'confirmed'}),
            calls({'action':'search_papers','query':'one'}),bad,bad]
        with fixtures.patch('lodestar.tools.registry.call_tool',return_value={'sources':[{'url':'https://example.test/paper','title':'Candidate'}]}) as lookup:
            result=self.run_dialogue(max_calls=2,extra_tools=tools)
        handler.assert_called_once_with({'content':'confirmed'})
        lookup.assert_called_once()
        self.assertEqual(result['grounding']['completion_mode'],'evidence_fallback')
