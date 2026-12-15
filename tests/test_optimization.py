"""Native tool integration with a deterministic provider and real, isolated project files."""
import os
import sys
import time
import threading
import requests
from lodestar.web.server import make_server
from unittest.mock import Mock

if __package__:
    from . import test_local_work as local
else:
    import test_local_work as local
from lodestar.agent.dialogue import code_promise_tools, named_code_change
calls, f = local.calls, local.f
from lodestar.web import optimization as opt
from lodestar.web.tools import assistant_tools


class OptimizationTests(local.LocalFixture):
    def post(self, path, data):
        return requests.post(self.url + path, json={'item':'main', **data},
                             headers={'X-Lodestar-Token':self.app.token}, timeout=4)

    def test_asset_revalidation_does_not_cache_private_data(self):
        url = self.url + '/style.css'
        asset = requests.get(url, timeout=4)
        headers = {'If-None-Match':asset.headers['ETag']}
        repeat = requests.get(url, headers=headers, timeout=4)
        self.assertEqual(repeat.status_code, 304)
        self.assertEqual(repeat.content, b'')
        for path in ('/', '/api/local-work?item=main'):
            response = requests.get(self.url + path, headers=headers, timeout=4)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers['Cache-Control'], 'no-store')

    def setUp(self):
        super().setUp()
        server = make_server(self.app, port=0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = 'http://127.0.0.1:' + str(server.server_port)
        self.connect()
        self.path = self.root / 'main.py'
        self.before = b'\xef\xbb\xbfdef unique(xs):\r\n    return sorted(set(xs))\r\n'
        self.path.write_bytes(self.before)
        self.args = {'path': 'main.py', 'base_digest': f.digest(self.before),
                     'edits': [{'old_text': 'sorted(set(xs))', 'new_text': 'list(dict.fromkeys(xs))'}],
                     'reason': '保留首次出现顺序，避免排序。', 'check': '核对重复输入与空列表。',
                     'quote': '保留插入顺序'}
        self.reads = {('main.py', f.digest(self.before)): [f.decode(self.before)]}

    def test_only_read_unambiguous_unchanged_code(self):
        for before, after in [('xs', 'ys'), ('sorted(set(xs))', '('), ('absent', 'new'), ('xs', 'xs')]:
            with self.subTest(before=before), self.assertRaises(ValueError):
                opt.candidate(self.root, {**self.args, 'edits': [{'old_text': before, 'new_text': after}]}, self.reads)
        with self.assertRaises(ValueError):
            opt.candidate(self.root, self.args, {})
        with self.assertRaises(ValueError):
            opt.candidate(self.root, {**self.args, 'edits': self.args['edits'] * 2}, self.reads)
        self.path.write_bytes(b'other')
        with self.assertRaises(ValueError):
            opt.candidate(self.root, self.args, self.reads)

    def test_permissions_quote_and_expiry(self):
        with self.app.workspace() as ws:
            item = dict(self.app.item(ws, 'main'))
        def tools(**kw):
            return assistant_tools(self.app, item, 'local-run', '优化', lambda: None, **kw)
        self.assertNotIn('optimize_code', tools(user_authored=False))
        self.connect('read')
        self.assertNotIn('optimize_code', tools())
        self.connect()
        self.run_row()
        with self.assertRaisesRegex(ValueError, '引用'):
            tools()['optimize_code']['handler'](self.args)
        with self.assertRaisesRegex(ValueError, '命令'):
            tools(execution_policy={'external_retrieval': 'blocked'}, reference_text=self.args['quote'])['optimize_code']['handler'](
                {**self.args, 'check_command': 'test'})
        result = opt.optimize(self.app, 'main', 'local-run', self.args, self.reads, self.args['quote'],
                              lambda: None, None, False, lambda: None, approval_timeout=0)
        self.assertEqual(result['status'], 'expired')
        self.assertEqual(self.path.read_bytes(), self.before)
        self.assertFalse(self.app.code_reviews)

    def test_measures_require_successful_complete_compatible_outputs(self):
        a = dict(status='completed', exit_code=0, truncated=False, output='log\n{"ms":5,"ok":true,"a":1}')
        b = {**a, 'output': '{"ms":3,"ok":false,"a":"1"}'}
        self.assertEqual(opt.metrics(a, b), [{'name':'ms','before':5,'after':3}])
        for option in [dict(truncated=True), dict(exit_code=1), dict(output='n/a'), dict(output='{"ms":NaN}')]:
            self.assertFalse(opt.metrics(a, {**b, **option}))

    def exercise(self, action):
        (self.root / 'check.py').write_text(
            "from main import unique\nimport json\nassert unique([])==[]\n"
            "v=unique([2,1,2]); assert sorted(v)==[1,2]\n"
            "print(json.dumps({'first':v[0]}))\n" + ("assert v[0]==1\n" if action=='fail' else ''), encoding='utf8')
        command = ("& " if os.name == 'nt' else '') + "'" + sys.executable.replace("'", "''") + "' -B check.py"
        steps = iter([calls({'tool':'read_file','path':'main.py'}),
                      calls({'tool':'optimize_code', **self.args, 'check_command': command}),
                      {'role':'assistant','content':[{'type':'text','text':'以执行记录为准。'}]}])
        llm = Mock(model='offline-fixture')
        llm.dialogue_step.side_effect = lambda *a, **k: next(steps)
        llm.complete_json.return_value = {'items': []}
        self.app.llm_factory = lambda config: llm
        rid = self.app.submit('main', '根据参考资料优化去重逻辑', 'code-test', reference_text='字典保留插入顺序。')
        seen, commands = False, set()
        until = time.monotonic() + 35
        while time.monotonic() < until:
            state = requests.get(self.url+'/api/local-work?item=main', timeout=4).json()
            review = state.get('review')
            if review and not seen:
                self.assertIn('+    return list(dict.fromkeys(xs))', review['diff'])
                self.assertEqual(self.path.read_bytes(), self.before)
                if action == 'conflict':
                    self.path.write_bytes(b'external = 42')
                decision = {'id':review['id'], 'approve':action != 'reject'}
                route = '/api/local-review'
                self.assertNotEqual(self.post(route, {**decision,'item':'unknown'}).status_code, 200)
                self.assertEqual(self.post(route, decision).status_code, 200)
                self.assertNotEqual(self.post(route, decision).status_code, 200)
                seen = True
            for row in state['commands']:
                if row['status'] == 'pending' and row['id'] not in commands:
                    self.assertEqual(row['command'], command)
                    commands.add(row['id'])
                    self.assertEqual(self.post('/api/local-command-decision', {'id':row['id'],'approve':True}).status_code, 200)
            run = self.app.events(rid, 0)['run']
            if run['status'] not in ('running','queued','cancelling'):
                break
            time.sleep(.06)
        self.assertEqual(run['status'], 'completed', run)
        self.assertTrue(seen, run)
        self.assertFalse(self.app.code_reviews)
        if action in ('reject','conflict'):
            self.assertEqual(self.path.read_bytes(), self.before if action=='reject' else b'external = 42')
            self.assertFalse(state['changes'])
            if action == 'reject':
                self.assertFalse(commands)
            return
        self.assertEqual(len(commands), 2)
        self.assertEqual(self.path.read_bytes(), self.before.replace(b'sorted(set(xs))', b'list(dict.fromkeys(xs))'))
        receipts = self.app.state()['messages'][-1]['metadata']['action_receipts']
        result = next(r for r in receipts if r['action'] == 'optimization')
        self.assertEqual(result['status'], 'completed' if action=='apply' else 'error')
        self.assertEqual(result['metrics'], [{'name':'first','before':1,'after':2}] if action=='apply' else [])
        self.assertEqual(self.post('/api/local-undo', {'id':result['id']}).status_code, 200)
        self.assertEqual(self.path.read_bytes(), self.before)

    def test_named_action_repair_is_narrow(self):
        goal = '请优化 main.py 的去重逻辑'
        self.assertTrue(named_code_change(goal))
        for prompt in ['请翻译“优化 main.py”', '如何优化 main.py？', '请优化 main.py，但不要读文件', '请解释优化算法']:
            self.assertFalse(named_code_change(prompt))
        self.assertIn('read_file', code_promise_tools(goal, '我先打开文件看看。', False))
        self.assertEqual(code_promise_tools(goal, '@@ -1 +1 @@', True), {'optimize_code'})
        self.assertFalse(code_promise_tools(goal, '这个数据结构不适用，无法保序。', True))
        self.assertFalse(code_promise_tools('只讲解如何优化', '我先看代码', False))

    def test_prose_diff_requires_native_call_and_rejection_stops_writes(self):
        args = self.args.copy()
        del args['base_digest']
        steps = iter([calls({'tool':'read_file','path':'main.py'}),
                      {'role':'assistant','content':[{'type':'text','text':'差异如下。\n@@ -1 +1 @@'}]},
                      calls({'tool':'optimize_code',**args}),
                      calls({'tool':'edit_file','path':'main.py','old_text':'unique','new_text':'wrong',
                             'base_digest':self.args['base_digest']}),
                      {'role':'assistant','content':[{'type':'text','text':'已保留原文件。'}]}])
        offered = []
        def generate(system,messages,tools,**kwargs):
            offered.append({t['name'] for t in tools})
            return next(steps)
        llm = Mock(model='offline-fixture')
        llm.dialogue_step.side_effect = generate
        llm.complete_json.return_value = {'items':[]}
        self.app.llm_factory = lambda cfg: llm
        rid = self.app.submit('main','请优化 main.py 的去重逻辑，先给我看差异。','native-review',
                              reference_text='字典保留插入顺序。')
        until = time.monotonic()+12
        rejected = False
        while time.monotonic()<until:
            with self.app.lock, self.app.workspace() as ws:
                review = self.app.code_reviews.get('main')
                if review and not rejected:
                    opt.decide(self.app, ws, 'main', review['view']['id'], False)
                    rejected = True
            run = self.app.events(rid,0)['run']
            if run['status'] not in ('running','queued','cancelling'):
                break
            time.sleep(.05)
        self.assertTrue(rejected, run)
        self.assertEqual(run['status'],'completed',run)
        self.assertEqual(offered[2],{'optimize_code'})
        self.assertTrue(all('edit_file' not in names for names in offered))
        self.assertEqual(self.path.read_bytes(),self.before)

    def test_apply_measure_and_undo(self):
        self.exercise('apply')

    def test_failed_verification_keeps_undo(self):
        self.exercise('fail')

    def test_reject_no_writes(self):
        self.exercise('reject')

    def test_external_edit_wins(self):
        self.exercise('conflict')
