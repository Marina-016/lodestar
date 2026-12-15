"""Saved prose drives a staged patch and only validated changes are published."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import json
import unittest
from unittest.mock import Mock, patch

from lodestar.config import Config
from lodestar.web import engineering_alignment, engineering_source, http_routes
from lodestar.web.engineering_audit import check_repository
from lodestar.web.server import WebApp


class AutomaticAlignmentTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo = self.root / 'repo'
        self.docs = self.repo / 'docs'
        self.docs.mkdir(parents=True)
        self.original = '# 工程设计\n\n排序规则是从小到大。\n\n## 行为验收\n\n输入 2 和 1。\n'
        (self.docs / 'ordering.md').write_bytes(self.original.encode())
        (self.docs / 'rebuild.py').write_bytes(b'# test fixture\n')
        (self.docs / 'rebuild-assets.zip').write_bytes(b'')
        self.code = 'lodestar/ordering.py'
        self.test = 'tests/test_ordering.py'
        self.seed = {
            'lodestar/__init__.py': b'',
            'tests/__init__.py': b'',
            self.code: b'def order(values):\n    return sorted(values)\n',
            self.test: (b'import unittest\nfrom lodestar.ordering import order\n'
                        b'class OrderTest(unittest.TestCase):\n'
                        b'    def test_order(self):\n'
                        b'        self.assertEqual(order([2, 1]), [1, 2])\n'),
        }
        for name, raw in self.seed.items():
            path = self.repo / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(raw)
        index = {'documents': {'ordering.md': {'code': [self.code], 'tests': [self.test]}}, 'build_assets': {}}
        engineering_source.write_implementation_seed(self.docs, index, self.seed)
        self.assertEqual(check_repository(self.repo, record=True), [])
        self.llm = Mock()
        config = Config(llm_mode='live', llm_provider='diandian', model='dots3-note-prev',
                        workspace_dir=self.root / 'data', db_path=self.root / 'data' / 'web.db')
        self.app = WebApp(config, llm_factory=Mock(return_value=self.llm))
        self.addCleanup(self.app.close)
        self.handler = Mock()
        self.handler.server.app = self.app
        self.handler.respond.side_effect = lambda value, *args: value
        self.root_patch = patch('lodestar.web.engineering.ROOT', self.docs)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)

    def finish(self, edits):
        def answer(role, *args, **kwargs):
            if role == 'engineering_alignment_plan':
                return {'files': [self.code, self.test]}
            return {'edits': edits}
        self.llm.complete_json.side_effect = answer
        current = http_routes.get(self.handler, '/api/engineering-document', {'path': ['ordering.md']})
        updated = {**current, 'content': self.original.replace('从小到大', '从大到小')}
        saved = http_routes.post(self.handler, '/api/engineering-document', updated)
        self.assertEqual(saved['alignment']['status'], 'queued')
        started = monotonic()
        while monotonic() - started < 35:
            state = http_routes.get(self.handler, '/api/engineering-alignment', {'path': ['ordering.md']})
            if state['status'] not in engineering_alignment.ACTIVE:
                return state
            sleep(.04)
        self.fail('alignment did not finish')

    def test_save_publishes_passing_code_tests_and_rebuild_package(self):
        state = self.finish([
            {'path': self.code, 'old': 'return sorted(values)', 'new': 'return sorted(values, reverse=True)'},
            {'path': self.test, 'old': 'order([2, 1]), [1, 2]', 'new': 'order([2, 1]), [2, 1]'},
        ])
        self.assertEqual(state['status'], 'passed', state)
        self.assertIn('reverse=True', state['source_diff'])
        self.assertEqual(state['tests'], [self.test])
        rebuilt = self.root / 'rebuilt'
        index = engineering_source.load_build_index(self.docs)
        engineering_source.rebuild(self.docs, rebuilt, index['documents'], index=index)
        self.assertEqual((rebuilt / self.code).read_bytes(), (self.repo / self.code).read_bytes())
        self.assertEqual(check_repository(self.repo), [])

    def test_a_failing_regression_keeps_original_code(self):
        old_package = (self.docs / 'rebuild-implementation.zip').read_bytes()
        state = self.finish([
            {'path': self.code, 'old': 'return sorted(values)', 'new': 'return sorted(values, reverse=True)'},
            {'path': self.test, 'old': 'order([2, 1]), [1, 2]', 'new': 'order([2, 1]), [3, 2, 1]'},
        ])
        self.assertEqual(state['status'], 'failed', state)
        self.assertIn('回归验证未通过', state['message'])
        self.assertGreater(self.llm.complete_json.call_count, 2)
        self.assertEqual((self.repo / self.code).read_bytes(), self.seed[self.code])
        self.assertEqual((self.docs / 'rebuild-implementation.zip').read_bytes(), old_package)
        self.assertIn('从大到小', (self.docs / 'ordering.md').read_text(encoding='utf-8'))

    def test_scope_and_test_retention_are_enforced(self):
        with self.assertRaises(engineering_alignment.AlignmentError):
            engineering_alignment.patch_files({self.code: self.seed[self.code]},
                                              {'edits': [{'path': '../private.py', 'old': 'x', 'new': 'y'}]}, {self.test})
        with self.assertRaises(engineering_alignment.AlignmentError):
            engineering_alignment.patch_files({self.test: self.seed[self.test]},
                                              {'edits': [{'path': self.test, 'old': 'def test_order',
                                                          'new': 'def removed'}]}, {self.test})

    def test_another_provider_does_not_receive_repository_contents(self):
        self.app.config.llm_provider = 'anthropic'
        state = self.finish([])
        self.assertEqual(state['status'], 'blocked', state)
        self.llm.complete_json.assert_not_called()
