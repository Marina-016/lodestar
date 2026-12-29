import unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch

from lodestar.config import Config
from lodestar.tools.arxiv_search import tool_search_papers
from lodestar.tools.arxiv_client import ArxivUnavailable


class SearchRecoveryTests(unittest.TestCase):
    def test_redundant_recency_tokens_are_removed_without_relaxing_date(self):
        from datetime import datetime,timezone
        from lodestar.tools.arxiv_search import normalize_recent_query
        now=datetime(2026,12,28,tzinfo=timezone.utc)
        for original,expected in [('AI agent 2026 new direction','AI agent'),
                                  ('latest LLM quantization 2026','LLM quantization'),
                                  ('large language model latest breakthrough 2026','large language model'),
                                  ('agent memory long-horizon 2026','agent memory long-horizon')]:
            actual,note=normalize_recent_query(original,30,'submittedDate',now)
            self.assertEqual(actual,expected)
            self.assertEqual(note['original_query'],original)
        for original,days,sort,date in [('abs:agent AND abs:2026',30,'submittedDate',now),
                              ('"agent memory 2026"',30,'submittedDate',now),
                              ('agent memory 2026',0,'submittedDate',now),
                              ('agent memory 2026',30,'relevance',now),
                              ('agent memory 2026',90,'submittedDate',datetime(2026,1,20,tzinfo=timezone.utc)),
                              ('electric current direction',30,'submittedDate',now)]:
            self.assertEqual(normalize_recent_query(original,days,sort,date),(original,None))
        ws=SimpleNamespace(config=Config(search_mode='live'))
        with patch('lodestar.tools.arxiv_search.datetime') as clock, patch(
                'lodestar.tools.arxiv_search._search_arxiv',return_value=[{'url':'https://arxiv.org/abs/2601.00001'}]) as search, patch(
                'lodestar.tools.arxiv_search._search_huggingface') as alternate:
            clock.now.return_value=now
            result=tool_search_papers(ws,'AI agent 2026 new direction',sort_by='submittedDate',days=30)
            self.assertEqual(search.call_args.args[0],'AI agent')
            self.assertEqual((search.call_args.kwargs['until']-search.call_args.kwargs['since']).days,30)
            self.assertEqual(result['effective_query'],'abs:AI AND abs:agent')
            self.assertEqual(result['normalization']['original_query'],'AI agent 2026 new direction')
            alternate.assert_not_called()

    def test_independent_queries_interleave_deduplicate_and_keep_provenance(self):
        ws = SimpleNamespace(config=Config(search_mode='live'))
        first = [{'url': 'https://paper/a', 'dedup_key': 'a'}, {'url': 'https://paper/b', 'dedup_key': 'b'}]
        second = [{'url': 'https://paper/c', 'dedup_key': 'c'}, {'url': 'https://paper/a', 'dedup_key': 'a'}]
        with patch('lodestar.tools.arxiv_search._search_arxiv', side_effect=[first, second]) as search:
            result = tool_search_papers(ws, queries=['agent memory', 'agent evaluation'], days=7)
        self.assertEqual([s['dedup_key'] for s in result['sources']], ['a', 'c', 'b'])
        self.assertEqual(result['sources'][0]['matched_queries'], ['agent memory', 'agent evaluation'])
        self.assertEqual([c.args[0] for c in search.call_args_list], ['agent memory', 'agent evaluation'])
        self.assertTrue(all(c.kwargs['since'] is not None for c in search.call_args_list))
        self.assertNotIn('matched_queries', first[0])

    def test_partial_failure_keeps_other_query_evidence(self):
        ws = SimpleNamespace(config=Config(search_mode='live'))
        with patch('lodestar.tools.arxiv_search._search_arxiv', side_effect=[
                RuntimeError('offline'), [{'url': 'https://paper', 'abstract': 'Evidence'}]]):
            result = tool_search_papers(ws, queries=['a', 'b'])
        self.assertTrue(result['partial'])
        self.assertNotIn('error', result)
        self.assertEqual(len(result['sources']), 1)
        self.assertIn('error', result['query_results'][0])

    def test_invalid_batches_do_not_contact_provider(self):
        ws = SimpleNamespace(config=Config(search_mode='live'))
        for queries in ([], ['a'] * 4, ['a', 5], [' ']):
            with patch('lodestar.tools.arxiv_search._search_arxiv') as search:
                self.assertIn('error', tool_search_papers(ws, queries=queries))
            search.assert_not_called()

    def test_empty_result_reports_actual_query_and_recovery(self):
        ws = SimpleNamespace(config=Config(search_mode='live'))
        with patch('lodestar.tools.arxiv_search._search_arxiv', return_value=[]), patch(
                'lodestar.tools.arxiv_search._search_huggingface', return_value=[]):
            result = tool_search_papers(ws, 'AI for AI automated machine learning')
        self.assertEqual(result['sources'], [])
        self.assertIsNone(result['days'])
        self.assertIn('abs:AI AND abs:for', result['effective_query'])
        self.assertIn('ANDed', result['recovery'])
        self.assertNotIn('error', result)

    def test_provider_failure_remains_distinct_from_empty_search(self):
        ws = SimpleNamespace(config=Config(search_mode='live'))
        with patch('lodestar.tools.arxiv_search._search_arxiv', side_effect=RuntimeError('offline')):
            result = tool_search_papers(ws, 'AI4AI')
        self.assertEqual(result['failure_kind'], 'provider_unavailable')
        self.assertIn('error', result)
        self.assertNotIn('effective_query', result)

    def test_keyword_search_recovers_from_arxiv_cooldown_using_real_record_ids(self):
        ws = SimpleNamespace(config=Config(search_mode='live'))
        response = Mock()
        response.json.return_value = [
            {'paper':{'id':'2304.00001','title':'Agent memory','summary':'Indexed abstract'}},
            {'paper':{'id':'https://invalid.example/paper','title':'Unverified identifier'}},
        ]
        with patch('lodestar.tools.arxiv_search._search_arxiv',
                   side_effect=ArxivUnavailable('busy',60,'rate_limited')) as primary, patch(
                   'lodestar.tools.arxiv_search.requests.get',return_value=response) as alternate:
            result = tool_search_papers(ws,'agent memory')
        primary.assert_called_once()
        alternate.assert_called_once()
        self.assertEqual(result['fallback'],{'provider':'huggingface','status':'ok','primary':'rate_limited'})
        self.assertEqual([p['url'] for p in result['sources']],['https://arxiv.org/abs/2304.00001'])
        self.assertNotIn('date',result['sources'][0])

    def test_strict_recent_window_does_not_search_an_undated_index(self):
        ws = SimpleNamespace(config=Config(search_mode='live'))
        with patch('lodestar.tools.arxiv_search._search_arxiv',
                   side_effect=ArxivUnavailable('busy',60,'rate_limited')), patch(
                   'lodestar.tools.arxiv_search._search_huggingface') as alternate:
            result = tool_search_papers(ws,'agent memory',days=15,sort_by='submittedDate')
        self.assertEqual(result['failure_kind'],'rate_limited')
        self.assertEqual(result['time_window']['days'],15)
        alternate.assert_not_called()
