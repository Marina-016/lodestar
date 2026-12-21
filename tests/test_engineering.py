"""Repository document boundaries, concurrent edits and recoverable revisions."""
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import requests

from lodestar.config import Config
from lodestar.web import engineering_source
from lodestar.web.engineering import EngineeringStore, replace_file
from lodestar.web.engineering_audit import check_repository
from lodestar.web.memory import MemoryBusy
from lodestar.web.server import WebApp, make_server


class EngineeringTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        # Match EngineeringStore's canonical paths even when TEMP uses an 8.3 alias.
        self.base = Path(self.temp.name).resolve(strict=True)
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

    def test_code_preview_reads_only_the_document_mapping(self):
        index=self.root/'engineering-index.json'
        index.write_text(json.dumps({'documents':{'harness.md':{'code':['agent.py'],'tests':['test_agent.py']}}}),encoding='utf-8')
        (self.root.parent/'agent.py').write_bytes(b'value = 1\n')
        (self.root.parent/'test_agent.py').write_bytes(b'assert True\n')
        (self.root.parent/'private.py').write_text('unmapped\n',encoding='utf-8')
        self.assertEqual(self.store.read_source('harness.md','agent.py')['text'],'value = 1\n')
        self.assertEqual(self.store.read_source('harness.md','test_agent.py')['text'],'assert True\n')
        with self.assertRaises(LookupError):
            self.store.read_source('harness.md','private.py')
        with self.assertRaises(LookupError):
            self.store.read_source('harness.md','../agent.py')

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

    def generated_fixture(self):
        file = 'lodestar/logic.py'
        self.spec = {'code': [file], 'generated': [file], 'tests': ['tests/test_logic.py']}
        (self.root / 'engineering-index.json').write_text(json.dumps({'documents': {'harness.md': self.spec}}), encoding='utf-8')
        self.source = self.root.parent / file
        self.source.parent.mkdir()
        self.source.write_bytes(b'def limit():\n    return 1\n')
        test = self.root.parent / self.spec['tests'][0]
        test.parent.mkdir()
        test.write_bytes(b'')
        self.doc = self.root / 'harness.md'
        self.content = ('# 工程规格\n\n## 上限\n\n'
                        '```python source=lodestar/logic.py#limit\n'
                        'def limit():\n    return 1\n```\n')
        self.doc.write_bytes(self.content.encode('utf-8'))
        self.draft = self.proposal(content=self.content.replace('return 1', 'return 2'))

    def test_source_preview_save_and_rebuild_without_original(self):
        self.generated_fixture()
        self.assertEqual(self.store.detail('harness.md')['generation']['status'], 'matched')
        self.assertEqual(self.store.read_source('harness.md', 'lodestar/logic.py')['sections'], {'limit': [1, 2]})
        preview = self.store.preview(self.draft)
        self.assertIn('return 1', preview['diff'])
        self.assertIn('+    return 2', preview['generation']['diff'])
        self.assertEqual(self.source.read_bytes(), b'def limit():\n    return 1\n')
        with self.assertRaises(MemoryBusy):
            self.store.save(self.draft)
        saved = self.store.save({**self.draft, 'source_review': preview['generation']['review']})
        self.assertEqual(saved['updated_source_count'], 1)
        self.assertEqual(saved['generation']['status'], 'matched')
        self.assertEqual(self.source.read_bytes(), b'def limit():\n    return 2\n')
        self.assertEqual(check_repository(self.root.parent, record=True), [])
        self.source.unlink()
        output = self.base / 'rebuilt'
        self.assertEqual(engineering_source.rebuild(self.root, output, {'harness.md': self.spec}), ['lodestar/logic.py'])
        self.assertEqual((output / 'lodestar' / 'logic.py').read_bytes(), b'def limit():\n    return 2\n')

    def test_source_drift_blocks_changes_and_baseline_registration(self):
        self.generated_fixture()
        preview = self.store.preview(self.draft)
        self.source.write_bytes(b'def limit():\n    return 3\n')
        with self.assertRaises(MemoryBusy):
            self.store.save({**self.draft, 'source_review': preview['generation']['review']})
        self.assertIn('return 1', self.doc.read_text(encoding='utf-8'))
        self.assertIn(b'return 3', self.source.read_bytes())
        self.assertTrue(any('生成源码与文档不一致' in error for error in check_repository(self.root.parent, record=True)))

    def test_invalid_source_never_writes_and_partial_save_rolls_back(self):
        self.generated_fixture()
        with self.assertRaisesRegex(ValueError, '无法编译'):
            self.store.preview({**self.draft, 'content': self.content.replace('return 1', 'return )')})
        with self.assertRaisesRegex(ValueError, '路径或名称无效'):
            self.store.preview({**self.draft, 'content': self.content.replace('lodestar/logic.py', 'lodestar/other.py')})
        preview = self.store.preview(self.draft)

        def fail_document(path, payload):
            if path == self.doc:
                raise OSError('document write failed')
            replace_file(path, payload)

        with patch('lodestar.web.engineering.replace_file', side_effect=fail_document), self.assertRaises(OSError):
            self.store.save({**self.draft, 'source_review': preview['generation']['review']})
        self.assertIn(b'return 1', self.source.read_bytes())
        self.assertEqual(self.doc.read_bytes(), self.content.encode('utf-8'))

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
                    page = requests.get(base + '/engineering?doc=data-design.md', timeout=5)
                    self.assertIn('id="engineering-schema"', page.text)
                    self.assertIn('aria-controls="engineering-catalog"', page.text)
                    self.assertIn('id="nav-backdrop"', page.text)
                    self.assertIn('id="engineering-catalog" class="engineering-catalog"', page.text)
                    self.assertIn('id="sidebar-reopen"', page.text)
                    self.assertEqual(requests.get(base + '/database-schema.mjs', timeout=5).status_code, 200)
                    self.assertEqual(requests.get(base + '/api/engineering-data', timeout=5).status_code, 404)
                    databases = requests.get(base + '/api/engineering-schema', timeout=5).json()['databases']
                    self.assertIn('web_items', {entry['name'] for entry in databases[0]['objects']})
                    self.assertEqual(databases[1]['status'], 'missing')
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
                    history = requests.get(base + '/api/engineering-schema', timeout=5).json()['databases'][1]
                    self.assertEqual([item['name'] for item in history['objects']], ['engineering_revisions'])
                    stale = requests.post(base + '/api/engineering-document', json=proposal, headers=headers, timeout=5)
                    self.assertEqual(stale.status_code, 409)
                    bad = requests.get(base + '/api/engineering-document', params={'path':'../private.md'}, timeout=5)
                    self.assertEqual(bad.status_code, 400)
            finally:
                server.shutdown()
                thread.join(5)
                server.server_close()
                app.close()


class EngineeringPackageTest(unittest.TestCase):
    def test_standalone_document_package_covers_and_rebuilds_repository(self):
        repo = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'design'
            shutil.copytree(repo / 'docs', source)
            rebuilt = root / 'empty'
            rebuilt.mkdir()
            result = subprocess.run([sys.executable, '-I', '-S', '-B', str(source / 'rebuild.py'),
                                     '--out', str(rebuilt)], cwd=root, capture_output=True, encoding='utf-8')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('已重建', result.stdout)
            inventory = engineering_source.source_inventory(repo)
            assets = engineering_source.load_build_index(source)['build_assets']
            data = rebuilt / 'lodestar/data'
            data.mkdir(exist_ok=True)
            (data / 'runtime.db').write_bytes(b'fixture database')
            self.assertEqual(engineering_source.source_inventory(rebuilt), inventory)
            for name in assets:
                with self.subTest(path=name):
                    original = (repo / name).read_bytes()
                    copy = (rebuilt / name).read_bytes()
                    self.assertEqual(copy, original)
            for name in ('agent-prd.md', 'context-design.md', 'agenda-recurrence-design.md'):
                self.assertIn('## 行为验收', (rebuilt / 'docs' / name).read_text(encoding='utf-8'))

            # Changing a design-owned policy must change behavior after a
            # documentation-only rebuild, independent of the implementation seed.
            spec = source / 'agenda-recurrence-design.md'
            original_limit = json.loads((repo / engineering_source.AGENDA_RULES).read_text(encoding='utf-8'))['max_interval']
            test_limit = 11 if original_limit == 10 else 10
            draft = spec.read_text(encoding='utf-8').replace(f'"max_interval": {original_limit}', f'"max_interval": {test_limit}')
            spec.write_text(draft, encoding='utf-8')
            changed = root / 'changed'
            # Reproduce Windows CI's redirected output even on UTF-8 hosts.
            legacy_pipe = (
                "import runpy, sys; sys.stdout.reconfigure(encoding='cp1252'); "
                "sys.stderr.reconfigure(encoding='cp1252'); sys.argv = sys.argv[1:]; "
                "runpy.run_path(sys.argv[0], run_name='__main__')"
            )
            result = subprocess.run([sys.executable, '-I', '-S', '-B', '-c', legacy_pipe,
                                     str(source / 'rebuild.py'), '--out', str(changed)],
                                    cwd=root, capture_output=True, encoding='utf-8')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('已重建', result.stdout)
            runner = (
                'import sys; sys.path.insert(0, sys.argv[1]); '
                'from lodestar.web.agenda_recurrence import normalize, MAX_INTERVAL; '
                f'assert MAX_INTERVAL == {test_limit}; '
                f'assert normalize({{"frequency":"daily","interval":{test_limit}}},"2026-12-11")["interval"] == {test_limit}'
            )
            subprocess.run([sys.executable, '-I', '-S', '-B', '-c', runner, str(changed)],
                           cwd=root, check=True, capture_output=True)
