from dataclasses import replace
import unittest
from unittest.mock import patch, Mock

from lodestar.web import study_reader as reader, arxiv_picker
from tests import test_web


class StudyReaderTest(unittest.TestCase):
    tearDown = test_web.WebTest.tearDown
    url = 'https://arxiv.org/abs/2601.00001'

    def setUp(self):
        test_web.WebTest.setUp(self)
        self.app.config = replace(self.config, search_mode='live', pdf_cache_dir=self.config.workspace_dir/'pdfs')
        self.meta = dict(arxiv_id='2601.00001v1', title='First', abstract='Abstract text')
        self.lookup = patch.object(reader.paper_read, '_fetch_abstract', return_value=self.meta)
        self.lookup.start()
        self.addCleanup(self.lookup.stop)
        self.raw = b'<article><h2>Method</h2><p>'+b'We use a linear projection. '*30+b'</p><math alttext="x=2"/><figcaption>Training</figcaption></article>'
        self.net = patch.object(reader,'download',side_effect=lambda kind,*a:self.raw if kind=='html' else None)
        self.download = self.net.start()
        self.addCleanup(self.net.stop)

    def fetch(self):
        return reader.handle(self.app,dict(action='fetch',url=self.url))

    def test_versions_and_cache(self):
        v = self.fetch()
        self.assertEqual(v['packet']['source'],'HTML')
        self.assertEqual([c['kind'] for c in v['packet']['chunks']],['text','math','caption'])
        self.assertTrue(self.fetch()['reused'])
        self.assertEqual(self.download.call_count,2)
        self.meta.update(arxiv_id='2601.00001v2')
        new = self.fetch()
        self.assertTrue(new['updated'])
        self.assertEqual(new['versions'],[2,1])
        self.assertEqual(reader.handle(self.app,dict(action='open',paper_id=v['paper_id'],version=1))['packet'],v['packet'])
        self.assertEqual(len(reader.handle(self.app,dict(action='shelf'))['items']),1)

    def test_bad_link_or_returned_id(self):
        with self.assertRaises(ValueError):
            reader.handle(self.app,dict(action='fetch',url='https://example.com/abs/2601.00001'))
        self.meta.update(arxiv_id='2601.00002v1')
        with self.assertRaises(ValueError):
            self.fetch()
        self.download.assert_not_called()

    def test_abstract_only_retries_without_model(self):
        self.raw = b'<html>no paper</html>'
        v = self.fetch()
        self.assertEqual(v['packet']['source'],'摘要')
        with self.assertRaisesRegex(ValueError,'摘要'):
            reader.generate(self.app,v,v['paper_id'])
        self.fetch()
        self.assertEqual(self.download.call_count,4)

    def test_dossier_verifies_quotes_version_and_model(self):
        v = self.fetch()
        args = dict(action='generate',paper_id=v['paper_id'],digest=v['digest'],version=1)
        with self.assertRaisesRegex(ValueError,'模型'):
            reader.handle(self.app,args)
        self.app.config = replace(self.app.config,llm_mode='live',model_calls_disabled=False)
        llm = Mock()
        self.app.llm_factory = lambda cfg: llm
        verified = dict(id=1,quote='We use a linear projection.',summary='使用线性投影')
        llm.complete_json.return_value = {'方法':verified,'局限':dict(verified,id=3),
                                          '实验与数据':dict(verified,summary='提升 30%')}
        with patch.object(reader.model_health,'view',return_value={'current_blocked':False}):
            with self.assertRaises(ValueError):
                reader.handle(self.app,dict(args,digest='obsolete'))
            result = reader.handle(self.app,args)
            self.assertEqual(result['report']['findings'],{'方法':verified})
            self.assertEqual(reader.handle(self.app,args),result)
            llm.complete_json.assert_called_once()

    def test_snapshot_stays_bound_to_original(self):
        v = self.fetch()
        with self.app.workspace() as ws, ws.conn:
            with self.assertRaisesRegex(ValueError,'精读快照'):
                reader.papers.save(ws.conn,dict(id=v['paper_id'],url='https://arxiv.org/abs/2601.00003',title='Other'))

    def test_deduplicate(self):
        with patch.object(arxiv_picker.arxiv_search,'_search_arxiv',return_value=[
                dict(url=self.url+'v1',title='Old'),dict(url=self.url+'v3',title='New')]):
            result = arxiv_picker.lookup(self.app.config,'New')
            self.assertEqual([p['title'] for p in result['papers']],['New'])
