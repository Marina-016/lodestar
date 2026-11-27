"""工程核对的漂移检测、路径边界和旧文档保护。"""
from pathlib import Path
import json
import tempfile
import unittest

from lodestar.web.engineering import EngineeringStore
from lodestar.web.engineering_audit import check_repository, load_index, safe_file, verification
from lodestar.web.memory import MemoryBusy


class EngineeringAuditTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        for folder in ('docs', 'lodestar', 'tests'):
            (self.root / folder).mkdir()
        (self.root/'docs/current.md').write_text('# 当前设计\n\n[关联](other.md)\n',encoding='utf-8')
        (self.root/'docs/other.md').write_text('# 关联设计\n',encoding='utf-8')
        (self.root/'lodestar/current.py').write_text('VALUE = 1\n',encoding='utf-8')
        (self.root/'tests/test_current.py').write_text('assert True\n',encoding='utf-8')
        spec={'code':['lodestar/current.py'],'tests':['tests/test_current.py']}
        self.index={'documents':{'current.md':dict(spec),'other.md':dict(spec)},'aliases':{'old.md':'current.md'}}
        self.write_index(self.index)
        self.store=EngineeringStore(self.root/'workspace',self.root/'docs')

    def tearDown(self):
        self.temp.cleanup()

    def write_index(self,index):
        (self.root/'docs/engineering-index.json').write_text(json.dumps(index),encoding='utf-8')

    def test_document_and_source_drift_are_detected_without_database_or_model(self):
        self.assertTrue(check_repository(self.root))
        self.assertEqual(check_repository(self.root,record=True),[])
        self.assertEqual(check_repository(self.root),[])
        (self.root/'lodestar/current.py').write_text('VALUE = 2\n',encoding='utf-8')
        state=self.store.detail('current.md')['code_verification']
        self.assertEqual(state['status'],'changed')
        self.assertEqual(state['changed'],['lodestar/current.py'])
        (self.root/'docs/current.md').write_text('# 当前设计\n\n正文变化\n',encoding='utf-8')
        self.assertIn('docs/current.md',self.store.detail('current.md')['code_verification']['changed'])
        self.assertFalse(self.store.history_db.exists())

    def test_recording_baseline_and_navigation_do_not_stale_editor_draft(self):
        before=self.store.detail('current.md')['revision']
        self.assertEqual(check_repository(self.root,record=True),[])
        self.assertEqual(self.store.detail('current.md')['revision'],before)
        index=load_index(self.root);index['documents']['current.md']['nav_title']='新标签';self.write_index(index)
        self.assertEqual(self.store.detail('current.md')['revision'],before)

    def test_old_read_links_resolve_but_writes_and_old_history_stay_separate(self):
        self.assertEqual(self.store.detail('old.md')['path'],'current.md')
        proposal={**self.store.detail('current.md'),'path':'old.md','content':'# 原草稿'}
        with self.assertRaisesRegex(MemoryBusy,'current.md'):
            self.store.save(proposal)
        self.assertFalse((self.root/'docs/old.md').exists())
        self.assertEqual(self.store.history('old.md')['revisions'],[])

    def test_broken_links_alias_cycles_and_unsafe_paths_are_rejected(self):
        (self.root/'docs/other.md').unlink()
        self.index['aliases']={'old.md':'older.md','older.md':'old.md'};self.write_index(self.index)
        errors=check_repository(self.root,record=True)
        self.assertTrue(any('循环' in e for e in errors))
        self.assertTrue(any('链接不存在' in e for e in errors))
        self.assertNotIn('verification',load_index(self.root)['documents']['current.md'])
        for name in ('.env','workspace/web.db','lodestar/../.env','../outside.py','C:/private.py'):
            with self.subTest(name=name),self.assertRaises(ValueError):safe_file(self.root,name)

    def test_line_endings_do_not_invalidate_review(self):
        self.assertEqual(check_repository(self.root,record=True),[])
        (self.root/'lodestar/current.py').write_bytes(b'VALUE = 1\r\n')
        self.assertEqual(check_repository(self.root),[])


if __name__=='__main__':unittest.main()
