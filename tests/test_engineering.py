"""Repository document boundaries, concurrent edits and recoverable revisions."""
from pathlib import Path
import json
import tempfile
import threading
import unittest
from unittest.mock import patch

import requests

from lodestar.config import Config
from lodestar.web.engineering import EngineeringStore
from lodestar.web.memory import MemoryBusy
from lodestar.web.server import WebApp, make_server


class EngineeringTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.root = self.base / 'repo' / 'docs'
        self.root.mkdir(parents=True)
        (self.root / 'harness.md').write_text('# Harness\n\n原生工具循环\n', encoding='utf-8')
        self.store = EngineeringStore(self.base / 'workspace', self.root)

    def tearDown(self):
        self.temp.cleanup()

    def proposal(self, **changes):
        return {**self.store.detail('harness.md'), **changes}

    def test_catalog_searches_body_and_defaults_to_unverified(self):
        self.assertEqual(self.store.catalog('原生')['documents'][0]['path'], 'harness.md')
        self.assertFalse(self.store.catalog('不存在')['documents'])
        doc = self.store.detail('harness.md')
        self.assertEqual((doc['design_status'], doc['implementation_status']), ('review', 'unchecked'))
        self.assertFalse(self.store.history_db.exists(), 'reading must not create state')

    def test_directory_aliases_are_searchable_without_renaming_source_documents(self):
        (self.root / 'engineering-index.json').write_text(json.dumps({'documents':{'harness.md':
            {'nav_title':'对话执行框架','nav_section':'core','nav_order':20,'category':'Harness 与工具'}}},ensure_ascii=False),encoding='utf-8')
        found=self.store.catalog('执行框架')['documents']
        self.assertEqual([d['path'] for d in found],['harness.md'])
        self.assertEqual(found[0]['title'],'Harness')
        self.assertEqual(found[0]['nav_title'],'对话执行框架')
        self.assertIn('# Harness',self.store.detail('harness.md')['content'])
        revision=self.store.detail('harness.md')['revision']
        index=json.loads((self.root/'engineering-index.json').read_text(encoding='utf-8'))
        index['documents']['harness.md'].update(nav_title='新的导航名',nav_order=1)
        (self.root/'engineering-index.json').write_text(json.dumps(index,ensure_ascii=False),encoding='utf-8')
        self.assertEqual(self.store.detail('harness.md')['revision'],revision)

    def test_preview_does_not_write_and_save_preserves_both_versions(self):
        proposal = self.proposal(content='# Harness\n\n新预算\n', design_status='accepted', implementation_status='implemented')
        preview = self.store.preview(proposal)
        self.assertIn('-原生工具循环', preview['diff'])
        self.assertIn('原生工具循环', self.store.detail('harness.md')['content'])
        self.assertFalse(self.store.history_db.exists())
        saved = self.store.save(proposal)
        self.assertEqual(saved['implementation_status'], 'unchecked')
        self.assertEqual(saved['design_status'], 'accepted')
        revisions = self.store.history('harness.md')['revisions']
        self.assertEqual([r['kind'] for r in revisions], ['saved', 'before'])
        before = self.store.history('harness.md', revisions[1]['id'])
        self.assertIn('原生工具循环', before['content'])
        self.assertEqual(before['metadata']['design_status'], 'review')

    def test_external_edits_and_stale_metadata_never_overwrite(self):
        draft = self.proposal(content='# Harness\n\n旧网页草稿')
        (self.root / 'harness.md').write_text('# Harness\n\n编辑器新内容', encoding='utf-8')
        with self.assertRaises(MemoryBusy):
            self.store.save(draft)
        self.assertIn('编辑器新内容', self.store.detail('harness.md')['content'])
        current = self.proposal()
        self.store.save({**current, 'design_status': 'accepted'})
        with self.assertRaises(MemoryBusy):
            self.store.save({**current, 'design_status': 'historical'})

    def test_external_text_change_invalidates_old_verification(self):
        self.store.save(self.proposal(design_status='accepted', implementation_status='implemented'))
        self.assertEqual(self.store.detail('harness.md')['implementation_status'], 'implemented')
        (self.root / 'harness.md').write_text('# Harness\n\n外部变化', encoding='utf-8')
        doc = self.store.detail('harness.md')
        self.assertEqual((doc['design_status'], doc['implementation_status']), ('review', 'unchecked'))

    def test_create_conflict_and_metadata_survive_a_new_store(self):
        self.store.save({'path': 'decisions/memory.md', 'content': '# 记忆决策', 'create': True,
                         'category': '记忆与上下文', 'design_status': 'draft'})
        reopened = EngineeringStore(self.base / 'workspace', self.root)
        self.assertEqual(reopened.detail('decisions/memory.md')['category'], '记忆与上下文')
        with self.assertRaises(MemoryBusy):
            self.store.save({'path': 'decisions/memory.md', 'content': 'overwrite', 'create': True})
        with self.assertRaises(LookupError):
            self.store.history('harness.md', reopened.history('decisions/memory.md')['revisions'][0]['id'])

    def test_traversal_hidden_nonmarkdown_and_oversized_files_are_rejected(self):
        for path in ['../private.md', '/private.md', 'C:/private.md', 'a\\b.md', '.secret.md', 'a/../harness.md', 'harness.py', 'CON.md']:
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.store.detail(path)
        with self.assertRaises(ValueError):
            self.store.save({'path':'large.md','content':'中'*100000,'create':True})
        outside = self.base / 'private.md'
        outside.write_text('PRIVATE', encoding='utf-8')
        try:
            (self.root / 'link.md').symlink_to(outside)
        except OSError:
            return  # Windows can deny symlink creation without developer mode.
        with self.assertRaises(ValueError):
            self.store.detail('link.md')


class EngineeringHTTPTest(unittest.TestCase):
    def test_page_assets_authenticated_mutations_and_read_boundaries(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            docs = root / 'docs'
            docs.mkdir()
            (docs / 'example.md').write_text('# Example\n\noriginal', encoding='utf-8')
            config = Config(llm_mode='mock', search_mode='mock', db_path=root / 'web.db', workspace_dir=root)
            app = WebApp(config)
            server = make_server(app, 0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f'http://127.0.0.1:{server.server_port}'
            try:
                with patch('lodestar.web.engineering.ROOT', docs):
                    for path in ['/engineering', '/engineering.mjs', '/engineering.css', '/engineering-view.mjs', '/engineering-handoff.mjs']:
                        response = requests.get(base + path, timeout=5)
                        self.assertEqual(response.status_code, 200, path)
                    original = requests.get(base + '/api/engineering-document', params={'path':'example.md'}, timeout=5).json()
                    proposal = {**original, 'content':'# Example\n\nchanged'}
                    denied = requests.post(base + '/api/engineering-document', json=proposal, timeout=5)
                    self.assertEqual(denied.status_code, 403)
                    headers = {'X-Lodestar-Token':app.token}
                    preview = requests.post(base + '/api/engineering-preview', json=proposal, headers=headers, timeout=5)
                    self.assertEqual(preview.status_code, 200)
                    self.assertIn('original', (docs / 'example.md').read_text(encoding='utf-8'))
                    saved = requests.post(base + '/api/engineering-document', json=proposal, headers=headers, timeout=5)
                    self.assertEqual(saved.status_code, 200)
                    stale = requests.post(base + '/api/engineering-document', json=proposal, headers=headers, timeout=5)
                    self.assertEqual(stale.status_code, 409)
                    bad = requests.get(base + '/api/engineering-document', params={'path':'../private.md'}, timeout=5)
                    self.assertEqual(bad.status_code, 400)
            finally:
                server.shutdown()
                thread.join(5)
                server.server_close()
                app.close()
