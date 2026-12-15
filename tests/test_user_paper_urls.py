"""User-provided arXiv links authorize reads, never arbitrary model-invented URLs."""
from unittest.mock import patch
from tests import test_dialogue
from tests.test_dialogue import calls, answer
import unittest


class UserPaperURLTests(unittest.TestCase):
    setUp=test_dialogue.DialogueTests.setUp
    tearDown=test_dialogue.DialogueTests.tearDown
    run_dialogue=test_dialogue.DialogueTests.run_dialogue

    def read(self, message, requested, *, policy=None, history=None):
        self.ws.config.enrich_venues=False
        self.llm.dialogue_step.side_effect=[calls({'action':'read_paper','url':requested,'full_text':True}),answer()]
        with patch('lodestar.tools.registry.call_tool',return_value={'text':'Observed method evidence','read_depth':'full'}) as tool:
            result=self.run_dialogue(context={'message':message,'papers':[],'history':history or []},execution_policy=policy)
        return result,tool

    def test_explicit_versioned_user_link_is_read_without_forced_search(self):
        url='https://arxiv.org/abs/2310.08560v2'
        result,tool=self.read('阅读这篇的方法和实验：'+url+'。',url)
        self.assertEqual(tool.call_count,1)
        self.assertEqual(tool.call_args.args[1],'read_paper')
        self.assertEqual(result['papers'][0]['read_depth'],'full')
        self.assertEqual(result['candidates'][0]['read_depth'],'metadata')

    def test_chinese_parentheses_preserve_the_complete_user_url(self):
        url='https://arxiv.org/abs/2310.08560v2'
        _,tool=self.read('读这篇论文（'+url+'）并讲讲方法。',url)
        self.assertEqual(tool.call_args.args[2]['url'],url)

    def test_continue_learning_block_is_a_reference_without_an_assistant_echo(self):
        from lodestar.agent.paper_recommendations import user_papers
        url='https://arxiv.org/abs/2310.08560'
        reference='论文资料（用户明确引用；以下是元数据，不代表已经阅读全文）\n标题：样本论文\n链接：'+url
        self.assertEqual(user_papers('这篇我刚开始学',reference)[0]['url'],url)
        self.assertEqual(user_papers('这篇我刚开始学','粘贴的对话：\n'+reference),[])

    def test_official_pdf_link_normalizes_to_versioned_abstract_url(self):
        canonical='https://arxiv.org/abs/2310.08560v2'
        result,tool=self.read('读 https://arxiv.org/pdf/2310.08560v2.pdf',canonical)
        self.assertEqual(tool.call_count,1)
        self.assertEqual(tool.call_args.args[2]['url'],canonical)

    def test_model_invented_or_history_only_urls_are_not_authorized(self):
        url='https://arxiv.org/abs/2310.08560v2'
        for message,history in [('解释机制',[]),('继续',[{'role':'assistant','content':url}])]:
            with self.subTest(message=message):
                result,tool=self.read(message,url,history=history)
                tool.assert_not_called()
                self.assertIn('error',result['dialogue_events'][0]['result'])

    def test_confusable_hosts_and_extra_path_are_not_user_sources(self):
        for value in ['https://arxiv.org.evil.test/abs/2310.08560v2',
                      'https://evil.test/arxiv.org/abs/2310.08560v2',
                      'https://arxiv.org/abs/2310.08560v2/other',
                      'http://127.0.0.1/abs/2310.08560v2']:
            with self.subTest(value=value):
                _,tool=self.read(value,value)
                tool.assert_not_called()

    def test_background_network_prohibition_still_wins_over_explicit_url(self):
        url='https://arxiv.org/abs/2310.08560v2'
        result,tool=self.read('读 '+url,url,policy={'external_retrieval':'blocked'})
        tool.assert_not_called()
        self.assertFalse(result['dialogue_events'][0]['executed'])

    def test_study_command_reads_before_first_model_call_and_respects_policy(self):
        self.ws.config.enrich_venues = False
        url = 'https://arxiv.org/abs/1706.03762v7'
        context = {'message':'精读 '+url, 'papers':[]}
        with patch('lodestar.tools.registry.call_tool', return_value={
                'text':'Body evidence', 'read_depth':'full', 'coverage':'raw_body_excerpt'}) as tool:
            result = self.run_dialogue(context=context)
            tool.assert_called_once()
            self.assertEqual(tool.call_args.args[1], 'read_paper')
            self.assertTrue(tool.call_args.args[2]['full_text'])
            self.assertEqual(result['papers'][0]['url'], url)
            self.assertEqual(result['papers'][0]['coverage'],'raw_body_excerpt')
            self.assertIn('Body evidence', str(self.llm.dialogue_step.call_args_list[0]))
            self.assertTrue(result['dialogue_events'][0]['host_initiated'])
            tool.reset_mock()
            self.run_dialogue(context=context, execution_policy={'external_retrieval':'blocked'})
            self.run_dialogue(context={**context, 'message':'先不要精读 '+url})
            self.run_dialogue(context={**context, 'message':'仅讨论', 'reference_text':context['message']})
            tool.assert_not_called()

    def test_selected_paper_does_not_fall_back_to_web_or_other_papers(self):
        self.ws.config.enrich_venues = False
        self.llm.dialogue_step.side_effect = [calls(
            {'action':'search_web','query':'alternate'},
            {'action':'read_paper','url':'https://arxiv.org/abs/1901.00001'}),answer()]
        with patch('lodestar.tools.registry.call_tool',return_value={'error':'unavailable'}) as tool:
            self.run_dialogue(context={'message':'精读 https://arxiv.org/abs/1706.03762', 'papers':[]})
            tool.assert_called_once()
            self.assertEqual(tool.call_args.args[1],'read_paper')
            self.assertNotIn('search_web', [d['name'] for d in self.llm.dialogue_step.call_args_list[0].args[2]])
