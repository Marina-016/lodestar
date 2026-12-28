"""Regression coverage for choosing an arXiv paper without starting a chat."""
import unittest
from unittest.mock import patch

from lodestar.config import Config
from lodestar.tools.arxiv_client import ArxivUnavailable
from lodestar.web.arxiv_picker import lookup


class ArxivSelectionTest(unittest.TestCase):
    @patch('lodestar.tools.arxiv_search._search_arxiv')
    def test_title_phrase_and_terms_share_one_call(self, search):
        url = 'https://arxiv.org/abs/1706.03762v7'
        search.return_value = [
            {'title':'An overview','url':'https://arxiv.org/abs/2301.12345'},
            {'title':'Attention Is All You Need','url':url,'abstract':'a'*6100},
            {'title':'Outside','url':'https://example.com/abs/2301.12345'}]
        result = lookup(Config(), 'attention is all you need')
        search.assert_called_once()
        self.assertIn('ti:"attention is all you need" OR (all:attention AND', search.call_args.args[0])
        self.assertEqual(len(result['papers']), 2)
        self.assertEqual(result['papers'][0]['url'],url)
        self.assertEqual(len(result['papers'][0]['abstract']),6000)

    @patch('lodestar.tools.paper_read._fetch_abstract')
    def test_identifier_and_pdf_lookup_preserve_version(self, read):
        read.return_value = {'title':'Target'}
        for query in ['1706.03762v7', 'arXiv: 1706.03762v7','https://arxiv.org/pdf/1706.03762v7.pdf']:
            papers = lookup(Config(), query)['papers']
            self.assertEqual(read.call_args.args[0], '1706.03762v7')
            self.assertEqual(papers[0]['url'], 'https://arxiv.org/abs/1706.03762v7')

    @patch('lodestar.tools.arxiv_client.query')
    def test_offline_selection_and_rejected_inputs_do_not_query(self, client):
        self.assertTrue(lookup(Config(search_mode='mock'), 'agent')['mock'])
        for value in ['  ', [], 'a'*241,'https://arxiv.org.example/abs/1706.03762',
                      'https://arxiv.org/abs/1706.03762/other','file:///test']:
            with self.assertRaises(ValueError):
                lookup(Config(), value)
        client.assert_not_called()

    @patch('lodestar.tools.arxiv_search._search_arxiv')
    def test_cooldown_is_distinct_from_empty_results(self, search):
        search.side_effect = ArxivUnavailable('busy', 8.2, 'rate_limited')
        import requests
        with patch('lodestar.tools.arxiv_search._search_huggingface',side_effect=requests.Timeout()):
            self.assertEqual(lookup(Config(), 'agents')['retry_after'],9)

    def test_picker_keeps_canonical_arxiv_links_in_fallback(self):
        sources=[{'url':'https://arxiv.org/abs/1706.03762','title':'Attention Is All You Need'}]
        with patch('lodestar.tools.arxiv_search._search_arxiv',return_value=[]), patch(
                'lodestar.tools.arxiv_search._search_huggingface',return_value=sources) as alternate:
            self.assertEqual(lookup(Config(),'Attention Is All You Need')['papers'],[])
            alternate.assert_not_called()
            result=lookup(Config(),'Attention Is All You Need',allow_fallback=True)
        self.assertEqual(alternate.call_args.args[0],'Attention Is All You Need')
        self.assertEqual(result['fallback']['provider'],'huggingface')
        self.assertEqual(result['papers'][0]['url'],sources[0]['url'])
