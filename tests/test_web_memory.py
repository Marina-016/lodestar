"""Payload-level checks for shared identity, scoped facts and task delegation."""
import json
import sqlite3
import threading
import unittest
from unittest.mock import Mock, patch

from lodestar.agent.dialogue import gather
from lodestar.memory import assistant, learning, repo
from lodestar.web import memory
from lodestar.web.server import WebApp, Conflict
from lodestar.web.tools import assistant_tools
from tests import test_web
from tests.test_web import FakeLLM


class AssistantSchemaMigrationTests(unittest.TestCase):
    def test_legacy_memory_table_upgrades_before_recall_index_creation(self):
        conn = sqlite3.connect(':memory:')
        conn.row_factory = sqlite3.Row
        conn.execute('''CREATE TABLE assistant_memories (
            id TEXT PRIMARY KEY, user_id TEXT NOT NULL, scope TEXT NOT NULL,
            project_id INTEGER, item_id TEXT, content TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active', revision INTEGER NOT NULL DEFAULT 1,
            source TEXT NOT NULL DEFAULT 'user', source_message_id INTEGER,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )''')
        conn.execute("INSERT INTO assistant_memories(id,user_id,scope,content,source_message_id) VALUES('old','u','personal','你的名字叫 Marina',9)")
        conn.execute("INSERT INTO assistant_memories(id,user_id,scope,content) VALUES('paper','u','personal','CueMem\narXiv: 2609.12354v1 | 2026-09-11\nURL: https://arxiv.org/abs/2609.12354v1')")
        conn.executescript(assistant.SCHEMA)
        assistant.migrate(conn)
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(assistant_memories)')}
        self.assertTrue({'tier', 'priority', 'kind', 'stale_after', 'archive_after', 'expires_at', 'last_accessed_at', 'reference_date'} <= columns)
        self.assertEqual(conn.execute("SELECT relation FROM assistant_memory_sources WHERE memory_id='old'").fetchone()['relation'], 'primary')
        self.assertEqual(tuple(conn.execute("SELECT priority,kind FROM assistant_memories WHERE id='old'").fetchone()), ('P0', 'fact'))
        self.assertEqual(tuple(conn.execute("SELECT kind,reference_date FROM assistant_memories WHERE id='paper'").fetchone()), ('reference', '2026-09-11'))


class SharedMemoryTest(unittest.TestCase):
    setUp = test_web.WebTest.setUp
    tearDown = test_web.WebTest.tearDown
    wait = test_web.WebTest.wait
    gather = staticmethod(test_web.WebTest.gather)
    def project(self, name):
        return self.app.project({'name': name, 'description': 'Synthetic test project'})

    def context(self, item, text='Explain Harness'):
        captured = []
        def capture(ws, llm, context, project_id, **callbacks):
            captured.append(context)
            return self.gather(ws, llm, context, project_id, **callbacks)
        with patch('lodestar.agent.dialogue.gather', side_effect=capture):
            run = self.wait(self.app.submit(item, text, str(len(self.app.state(item)['messages']))))
        self.assertEqual(run['run']['status'], 'completed')
        return captured[0]

    def test_personal_and_learning_shared_but_transcripts_remain_local(self):
        a, b = self.app.create('A'), self.app.create('B')
        self.app.note(a, {'content': 'SHARED_PREFERENCE'})
        with self.app.workspace() as ws:
            learning.record(ws.conn, technology='Harness', method='Routing', event='self_report', evidence='USER_REPORT', user_id=memory.USER)
        self.context(a, 'PRIVATE_A_MESSAGE')
        packet = self.context(b)
        self.assertIn('SHARED_PREFERENCE', json.dumps(packet))
        self.assertIn('USER_REPORT', json.dumps(packet))
        self.assertNotIn('PRIVATE_A_MESSAGE', json.dumps(packet))
        self.assertEqual(self.app.state(a)['learning'], self.app.state(b)['learning'])

    def test_project_and_task_memory_do_not_leak_into_other_contexts(self):
        p, q = self.project('P'), self.project('Q')
        a, b, c = self.app.create('A', p), self.app.create('B', p), self.app.create('C', q)
        self.app.note(a, {'content': 'PROJECT_P_CANARY', 'scope': 'project'})
        self.app.note(a, {'content': 'TASK_A_CANARY', 'scope': 'task'})
        self.assertIn('PROJECT_P_CANARY', json.dumps(self.context(b)))
        self.assertNotIn('TASK_A_CANARY', json.dumps(self.context(b)))
        self.assertNotIn('PROJECT_P_CANARY', json.dumps(self.context(c)))
        self.assertNotIn('PROJECT_P_CANARY', json.dumps(self.context('main')))

    def test_correct_disable_forget_retire_old_payloads_and_revisions(self):
        a, b = self.app.create('A'), self.app.create('B')
        self.app.note(a, {'content': 'OLD_CANARY'})
        note = self.app.state(a)['notes'][0]
        self.context(a, 'OLD_CANARY was my preference')
        self.context(b, 'OLD_CANARY was my preference')
        self.app.note('main', {'id': note['id'], 'content': 'NEW_PREFERENCE'})
        for task in (a, b):
            packet = self.context(task, 'What preference should you use?')
            self.assertNotIn('OLD_CANARY', json.dumps(packet))
            self.assertIn('NEW_PREFERENCE', json.dumps(packet))
            self.assertGreater(len(self.app.state(task)['messages']), 2)
        self.app.note(a, {'id': note['id'], 'status': 'disabled'})
        self.assertNotIn('NEW_PREFERENCE', json.dumps(self.context(b, 'Continue')))
        self.app.note(a, {'id': note['id'], 'status': 'deleted'})
        with self.app.workspace() as ws:
            revisions = list(ws.conn.execute('SELECT content FROM assistant_memory_revisions WHERE memory_id=?', (note['id'],)))
            self.assertTrue(all(r['content'] is None for r in revisions))

    def test_global_hub_can_correct_other_project_but_model_cannot(self):
        p = self.project('P')
        task = self.app.create('A', p)
        self.app.note(task, {'content': 'Project fact', 'scope': 'project'})
        note = self.app.state()['notes'][0]
        self.app.note('main', {'id': note['id'], 'content': 'Corrected project fact'})
        with self.app.workspace() as ws:
            tools = assistant_tools(self.app, self.app.item(ws, 'main'), 'fake', 'Remember', lambda: None)
        with self.assertRaises(LookupError):
            tools['manage_memory']['handler']({'action': 'forget', 'id': note['id']})

    def test_old_web_data_migrates_once_with_ids_preserved(self):
        task = self.app.create('Legacy')
        with self.app.workspace() as ws, ws.conn:
            ws.conn.execute("DELETE FROM web_migrations WHERE name='shared_memory_v1'")
            ws.conn.execute("UPDATE agent_sessions SET user_id=? WHERE conversation_id=?", (memory.USER + ':' + task, self.app.item(ws, task)['conversation_id']))
            ws.conn.execute("INSERT INTO web_notes(id,item_id,content) VALUES('legacy-note',?,'LEGACY_TASK_FACT')", (task,))
            learning.record(ws.conn, technology='Harness', method='Legacy', event='discussed', evidence='Legacy evidence', user_id=memory.USER + ':' + task)
        reopened = WebApp(self.config, llm_factory=FakeLLM)
        self.assertEqual(reopened.state(task)['notes'][0]['id'], 'legacy-note')
        self.assertEqual(reopened.state(task)['notes'][0]['scope'], 'task')
        self.assertEqual(reopened.state()['learning'][0]['method'], 'Legacy')
        reopened.note(task, {'id': 'legacy-note', 'status': 'deleted'})
        self.assertEqual(WebApp(self.config, llm_factory=FakeLLM).state(task)['notes'], [])

    def test_inflight_shared_context_blocks_mutation_and_stale_edits(self):
        task = self.app.create('Busy')
        self.app.note('main', {'content': 'Shared'})
        note = self.app.state()['notes'][0]
        with self.app.workspace() as ws, ws.conn:
            ws.conn.execute("INSERT INTO web_runs(id,item_id,request_key,status,message,config) VALUES('busy',?,'busy','running','x','{}')", (task,))
        with self.assertRaises(Conflict):
            self.app.note('main', {'id': note['id'], 'status': 'deleted'})
        with self.app.workspace() as ws, ws.conn:
            ws.conn.execute("UPDATE web_runs SET status='completed' WHERE id='busy'")
        self.app.note('main', {'id': note['id'], 'content': 'New'})
        with self.assertRaises(Conflict):
            self.app.note('main', {'id': note['id'], 'revision': 1, 'content': 'Stale'})

    def test_learning_correction_downgrades_to_self_report_and_revoke_recomputes(self):
        with self.app.workspace() as ws:
            record = learning.record(ws.conn, technology='Harness', method='Routing', event='demonstrated_implementation', evidence='user code', user_id=memory.USER)
        self.app.learning({'id': record['evidence_id'], 'action': 'correct', 'evidence': 'I have only read it'})
        profile = self.app.state()['learning'][0]
        self.assertEqual(profile['mastery'], 'unknown')
        self.assertEqual(profile['evidence'][0]['event'], 'self_report')
        self.app.learning({'id': profile['evidence'][0]['id'], 'action': 'revoke'})
        self.assertEqual(self.app.state()['learning'], [])

    def test_model_dispatches_two_tasks_and_they_run_without_exposure(self):
        calls, lock = [], threading.Lock()
        class Scripted(FakeLLM):
            def __init__(self, cfg):
                super().__init__(cfg)
                self.steps = 0
            def dialogue_step(self, system, messages, tools, on_text=None):
                self.steps += 1
                text = json.dumps(messages)
                with lock:
                    calls.append(text)
                if 'DISPATCH_TWO' in text and self.steps == 1:
                    return {'role': 'assistant', 'content': [{'type': 'tool_use', 'id': name, 'name': 'create_task', 'input': {'name': name, 'instruction': 'Research ' + name, 'constraints': [], 'external_retrieval': 'allowed'}} for name in ('Harness', 'RAG')]}
                answer = 'Research complete' if 'DISPATCH_TWO' not in text else 'Two tasks started'
                if on_text: on_text(answer)
                return {'role': 'assistant', 'content': [{'type': 'text', 'text': answer}]}
        self.app.llm_factory = Scripted
        self.app.note('main', {'content': 'SHARED_RESEARCH_PREFERENCE'})
        result = self.wait(self.app.submit('main', 'DISPATCH_TWO', 'dispatch'))
        self.assertEqual(result['run']['status'], 'completed')
        tasks = [t for t in self.app.state()['items'] if t['id'] != 'main']
        self.assertEqual(len(tasks), 2)
        for task in tasks:
            self.wait(self.app.state(task['id'])['run']['id'])
            self.assertEqual(len(self.app.state(task['id'])['messages']), 2)
            self.assertEqual(task['parent_id'], 'main')
        self.assertTrue(all('SHARED_RESEARCH_PREFERENCE' in c for c in calls))
        self.assertEqual(self.app.state()['learning'], [])

    def test_constraint_handoff_is_source_bound_without_parent_transcript_or_unselected_text(self):
        self.context('main', 'PRIVATE_PARENT_HISTORY')
        captured = []
        class Scripted(FakeLLM):
            def __init__(self, cfg):
                super().__init__(cfg)
                self.steps = 0
            def dialogue_step(self, system, messages, tools, on_text=None):
                self.steps += 1
                captured.append((system, json.dumps(messages, ensure_ascii=False)))
                if any(t['name'] == 'create_task' for t in tools) and self.steps == 1:
                    return {'role': 'assistant', 'content': [{'type': 'tool_use', 'id': 'dispatch', 'name': 'create_task', 'input': {
                        'name': 'Harness', 'instruction': 'Explain agent harness mechanisms from existing knowledge.',
                        'constraints': ['本轮不要联网', '不要记成已学会'], 'external_retrieval': 'blocked'}}]}
                if 'Host execution policy' in system and self.steps == 1:
                    return {'role': 'assistant', 'content': [{'type': 'tool_use', 'id': 'forbidden', 'name': 'search_web', 'input': {'query': 'agent harness'}}]}
                return {'role': 'assistant', 'content': [{'type': 'text', 'text': 'Explanation; unverified details remain open.'}]}
        self.app.llm_factory = Scripted
        with patch('lodestar.tools.registry.call_tool') as external:
            parent = self.wait(self.app.submit('main', '派发 Harness。本轮不要联网，不要记成已学会。PRIVATE_UNSELECTED_CURRENT', 'handoff'))
            task = next(t for t in self.app.state()['items'] if t['id'] != 'main')
            child = self.wait(self.app.state(task['id'])['run']['id'])
        external.assert_not_called()
        policy = json.loads(child['run']['policy'])
        self.assertEqual(policy['external_retrieval'], 'blocked')
        self.assertEqual(policy['parent_run_id'], parent['run']['id'])
        with self.app.workspace() as ws:
            source = ws.conn.execute('SELECT content FROM messages WHERE id=?', (policy['source_message_id'],)).fetchone()
        self.assertIn('本轮不要联网', source['content'])
        children = [packet for system, packet in captured if 'Host execution policy' in system]
        self.assertTrue(children)
        self.assertTrue(all('本轮不要联网' in p and '不要记成已学会' in p for p in children))
        self.assertTrue(all('PRIVATE_PARENT_HISTORY' not in p and 'PRIVATE_UNSELECTED_CURRENT' not in p for p in children))
        self.assertEqual(self.app.state()['learning'], [])
        receipts = self.app.state()['messages'][-1]['metadata']['action_receipts']
        self.assertEqual(len(receipts), 1)
        self.assertEqual(receipts[0]['run_id'], child['run']['id'])
        with self.app.workspace() as ws:
            tools = assistant_tools(self.app, self.app.item(ws, 'main'), 'not-a-run', '新的派发请求', lambda: None)
        with self.assertRaises(ValueError):
            tools['create_task']['handler']({'name': 'Wrong', 'instruction': 'Read', 'constraints': ['PRIVATE_PARENT_HISTORY'], 'external_retrieval': 'blocked'})
        self.assertEqual(len(self.app.state()['items']), 2)

    def test_prose_only_claim_never_creates_a_host_receipt(self):
        class Prose(FakeLLM):
            def dialogue_step(self, *args, **kwargs):
                return {'role': 'assistant', 'content': [{'type': 'text', 'text': '任务已派发，记忆已保存。'}]}
        self.app.llm_factory = Prose
        result = self.wait(self.app.submit('main', '派发研究并记住偏好', 'prose-only'))
        self.assertEqual(json.loads(result['run']['result'])['action_receipts'], [])
        self.assertEqual(self.app.state()['messages'][-1]['metadata']['action_receipts'], [])
        self.assertEqual(len(self.app.state()['items']), 1)
        self.assertEqual(self.app.state()['notes'], [])
        self.assertEqual(self.app.state()['messages'][-1]['content'], '任务已派发，记忆已保存。')

    def test_partial_dispatch_receipt_survives_failure_and_exact_receipts_deduplicate(self):
        with self.app.workspace() as ws, ws.conn:
            ws.conn.execute("INSERT INTO web_runs(id,item_id,request_key,status,message,config) VALUES('parent','main','parent','running','Delegate','{}')")
            tools = assistant_tools(self.app, self.app.item(ws, 'main'), 'parent', 'Delegate', lambda: None)
        with patch.object(self.app, 'submit', side_effect=ValueError('Submit failed')):
            with self.assertRaises(ValueError):
                tools['create_task']['handler']({'name': 'Harness', 'instruction': 'Research', 'constraints': [], 'external_retrieval': 'allowed'})
        with self.app.workspace() as ws, ws.conn:
            receipts = self.app.action_receipts(ws, 'parent')
            self.assertEqual(receipts[0]['status'], 'created_not_submitted')
            self.assertNotIn('run_id', receipts[0])
            self.app.record_action(ws, 'parent', receipts[0])
            self.assertEqual(len(self.app.action_receipts(ws, 'parent')), 1)
        task = next(t for t in self.app.state()['items'] if t['id'] != 'main')
        self.assertIsNone(self.app.state(task['id'])['run'])

    def test_receipts_survive_parent_stream_error_after_dispatch(self):
        class Interrupted(FakeLLM):
            def __init__(self, cfg):
                super().__init__(cfg)
                self.steps = 0
            def dialogue_step(self, system, messages, tools, on_text=None):
                from lodestar.llm import LLMError
                self.steps += 1
                if any(t['name'] == 'create_task' for t in tools):
                    if self.steps == 1:
                        return {'role': 'assistant', 'content': [{'type': 'tool_use', 'id': 'dispatch', 'name': 'create_task', 'input': {
                            'name': 'Harness', 'instruction': 'Explain agent harness', 'constraints': [], 'external_retrieval': 'blocked'}}]}
                    raise LLMError('Empty stream', code='stream_interrupted')
                return {'role': 'assistant', 'content': [{'type': 'text', 'text': 'Research output'}]}
        self.app.llm_factory = Interrupted
        result = self.wait(self.app.submit('main', 'Delegate harness', 'dispatch-stream-error'))
        self.assertEqual(result['run']['status'], 'error')
        receipts = self.app.state()['messages'][-1]['metadata']['action_receipts']
        self.assertEqual(len(receipts), 1)
        child = self.wait(receipts[0]['run_id'])
        self.assertEqual(child['run']['status'], 'completed')
        reopened = WebApp(self.config, llm_factory=FakeLLM)
        self.assertEqual(reopened.state()['messages'][-1]['metadata']['action_receipts'], receipts)

    def test_duplicate_memory_is_scoped_and_does_not_create_revision_noise(self):
        with self.app.workspace() as ws:
            item=self.app.item(ws,'main')
        tools=assistant_tools(self.app,item,'no-run','preference fixture',lambda:None)
        data={'action':'save','content':'DEFAULT_LANGUAGE_ZH','kind':'preference','priority':'P0','tier':'durable'}
        first=tools['manage_memory']['handler'](data)
        repeated=tools['manage_memory']['handler'](data)
        self.assertEqual(first['id'],repeated['id'])
        self.assertEqual(first['revision'],repeated['revision'])
        self.assertTrue(repeated['noop'])
        scoped=tools['manage_memory']['handler']({**data,'scope':'task'})
        self.assertNotEqual(scoped['id'],first['id'])
        with self.assertRaises(ValueError):tools['manage_memory']['handler']({**data,'action':'update'})
        corrected=tools['manage_memory']['handler']({**data,'action':'update','id':first['id'],'content':'DEFAULT_LANGUAGE_EN'})
        self.assertEqual(corrected['id'],first['id'])
        self.assertEqual(corrected['revision'],first['revision']+1)
        again=tools['manage_memory']['handler']({**data,'action':'update','id':first['id'],'content':'DEFAULT_LANGUAGE_EN'})
        self.assertEqual(again['revision'],corrected['revision'])
        self.assertTrue(again['noop'])
        self.assertFalse(again.get('context_reset',False))
        with self.app.workspace() as ws:
            self.assertEqual(ws.conn.execute("SELECT count(*) FROM assistant_memories WHERE status='active'").fetchone()[0],2)

    def test_memory_receipts_contain_ids_and_revisions_not_forgotten_content(self):
        class Memory(FakeLLM):
            def __init__(self, cfg):
                self.steps = 0
            def dialogue_step(self, system, messages, tools, on_text=None):
                self.steps += 1
                if self.steps == 1:
                    args = {'action': 'save', 'content': 'PRIVATE_MEMORY_CANARY'}
                elif self.steps == 2:
                    saved = json.loads(messages[-1]['content'][0]['content'])
                    args = {'action': 'forget', 'id': saved['id']}
                else:
                    return {'role': 'assistant', 'content': [{'type': 'text', 'text': 'Saved then forgotten.'}]}
                return {'role': 'assistant', 'content': [{'type': 'tool_use', 'id': str(self.steps), 'name': 'manage_memory', 'input': args}]}
        self.app.llm_factory = Memory
        result = self.wait(self.app.submit('main', 'Remember then forget a synthetic preference', 'memory-receipts'))
        self.assertEqual(result['run']['status'], 'completed')
        receipts = self.app.state()['messages'][-1]['metadata']['action_receipts']
        self.assertEqual([r['operation'] for r in receipts], ['save', 'forget'])
        self.assertEqual(receipts[0]['id'], receipts[1]['id'])
        self.assertNotIn('PRIVATE_MEMORY_CANARY', json.dumps(receipts))
        self.assertEqual(self.app.state()['notes'], [])

    def test_forget_tool_clears_live_and_reserved_answer_context(self):
        self.app.note('main', {'content': 'FORGOTTEN_CANARY'})
        note = self.app.state()['notes'][0]
        self.context('main', 'FORGOTTEN_CANARY')
        with self.app.workspace() as ws:
            item = self.app.item(ws, 'main')
        tools = assistant_tools(self.app, item, 'not-a-run', 'Forget my old preference', lambda: None)
        responses = [{'role': 'assistant', 'content': [{'type': 'tool_use', 'id': 'forget', 'name': 'manage_memory', 'input': {'action': 'forget', 'id': note['id']}}]},
                     {'role': 'assistant', 'content': [{'type': 'text', 'text': 'Forgotten'}]}]
        client = Mock()
        client.dialogue_step.side_effect = responses
        with self.app.workspace() as ws:
            context = {'message': 'Forget my old preference', 'history': [{'role': 'assistant', 'content': 'FORGOTTEN_CANARY'}],
                       'managed_memory': ['FORGOTTEN_CANARY'], 'papers': [], 'candidates': []}
            gather(ws, client, context, max_calls=1, extra_tools=tools)
        self.assertNotIn('FORGOTTEN_CANARY', json.dumps(client.dialogue_step.call_args.args[1]))

    def test_background_cannot_relabel_personal_memory_or_record_user_learning(self):
        project = self.project('Background project')
        task = self.app.create('Background', project)
        self.app.note('main', {'content': 'PERSONAL_CANARY'})
        note = self.app.state()['notes'][0]
        with self.app.workspace() as ws:
            tools = assistant_tools(self.app, self.app.item(ws, task), 'background', 'Research', lambda: None, user_authored=False)
        self.assertNotIn('record_learning', tools)
        for action in ('save', 'forget'):
            with self.assertRaises(ValueError):
                tools['manage_memory']['handler']({'action': action, 'id': note['id'], 'scope': 'project', 'content': 'Changed'})
        tools['manage_memory']['handler']({'action': 'save', 'scope': 'task', 'content': 'Research finding'})
        self.assertEqual(next(n for n in self.app.state()['notes'] if n['id'] == note['id'])['content'], 'PERSONAL_CANARY')

    def test_learning_tool_attaches_user_evidence_and_never_demonstrates_mastery(self):
        self.context('main', 'I tried dynamic routing in my own prototype')
        with self.app.workspace() as ws:
            tools = assistant_tools(self.app, self.app.item(ws, 'main'), 'evidence', 'I tried dynamic routing in my own prototype', lambda: None)
        tools['record_learning']['handler']({'technology': 'Harness', 'method': 'Routing', 'event': 'attempted'})
        profile = self.app.state()['learning'][0]
        self.assertEqual(profile['mastery'], 'unknown')
        evidence = json.loads(profile['evidence'][0]['evidence'])
        self.assertIn('I tried dynamic routing', evidence['content'])
        self.assertIsInstance(evidence['message_id'], int)
        self.assertNotIn('demonstrated_implementation', tools['record_learning']['input_schema']['properties']['event']['enum'])

    def test_chinese_recall_ranks_newer_matches_and_bounds_sources(self):
        from lodestar.memory import assistant
        rows=[dict(id=i,scope='personal',content='付费意愿训练数据'+str(i),revision=1,tier='durable',
                   priority='P1',kind='note',updated_at=str(i),status='active') for i in range(1,6)]
        rows.append(dict(rows[-1],id=6,status='disabled'))
        from unittest.mock import patch
        with patch.object(assistant,'reconstruct_context',return_value={5:{'messages':['大'*7900]}}):
            selected, packet=assistant.recall_packet(None,rows,'怎样衡量付费意愿呢',{'id':'main'})
        self.assertEqual(selected[0]['id'],5)
        self.assertLessEqual(sum(map(len,packet)),8000)
        self.assertNotIn(6,[x['id'] for x in selected])

    def test_reset_blocks_original_source_even_in_same_task(self):
        from lodestar.memory import assistant
        self.context('main','Reset source private value')
        with self.app.workspace() as ws:
            cid=self.app.item(ws,'main')['conversation_id']
            mid=ws.conn.execute("SELECT max(id) FROM messages WHERE conversation_id=? AND role='user'",(cid,)).fetchone()[0]
        self.app.note('main',{'content':'Reset source cue','source_message_ids':[mid]})
        with self.app.workspace() as ws:
            rows=memory.notes(ws,self.app.item(ws,'main'),active_only=True)
            self.assertTrue(assistant.reconstruct_context(ws.conn,rows,'Reset source',item_id='main'))
            self.assertFalse(assistant.reconstruct_context(ws.conn,rows,'Reset source',item_id='main',after=mid))

    def test_automatic_recall_is_bounded_and_snapshot_matches_payload(self):
        for i in range(24):
            self.app.note('main', {'content': ('Routing preference ' if i == 23 else 'Unrelated preference ') + str(i) + 'x' * 1900})
        packet = self.context('main', 'Routing')
        self.assertLessEqual(sum(map(len, packet['managed_memory'])), 8000)
        self.assertIn('Routing preference', json.dumps(packet['managed_memory']))
        snapshot = self.app.state()['messages'][-1]['metadata']['web_context']['memory']
        self.assertEqual({r['id'] for r in snapshot}, {json.loads(r)['id'] for r in packet['managed_memory']})

    def test_core_facts_are_p0_and_return_before_relevance_ranked_memories(self):
        core = self.app.note('main', {'content': '你的名字叫 Marina'})
        self.app.note('main', {'content': 'A P1 reference about unrelated routing', 'priority': 'P1'})
        saved = next(n for n in self.app.state()['notes'] if n['id'] == core['id'])
        self.assertEqual((saved['priority'], saved['kind']), ('P0', 'fact'))
        packet = self.context('main', 'Explain unrelated routing')
        recalled = [json.loads(row) for row in packet['managed_memory']]
        self.assertEqual(recalled[0]['id'], core['id'])
        self.assertEqual(recalled[0]['priority'], 'P0')

    def test_reference_memory_injects_locator_and_freshness_not_saved_summary(self):
        saved = self.app.note('main', {'content': 'CueMem: Cue-Guided Context Reconstruction\n'
                                                  'arXiv: 2609.12354v1 | 2026-09-11\n'
                                                  'URL: https://arxiv.org/abs/2609.12354v1\n'
                                                  '核心思想：把记忆视为检索线索而不是证据摘要。'})
        note = next(n for n in self.app.state()['notes'] if n['id'] == saved['id'])
        self.assertEqual((note['kind'], note['reference_date']), ('reference', '2026-09-11'))
        packet = self.context('main', 'CueMem 的架构是什么？')
        recalled = next(json.loads(row) for row in packet['managed_memory'] if json.loads(row)['id'] == saved['id'])
        self.assertEqual(recalled['reference_date'], '2026-09-11')
        self.assertGreater(recalled['reference_age_days'], 0)
        self.assertEqual(recalled['locator']['url'], 'https://arxiv.org/abs/2609.12354v1')
        self.assertIn('检索线索', recalled['evidence_rule'])
        self.assertNotIn('核心思想', recalled['content'])

    def test_reference_memory_is_only_recalled_for_a_matching_question(self):
        self.app.note('main', {'content': '你的名字叫 Marina'})
        saved = self.app.note('main', {'content': 'CueMem: Cue-Guided Context Reconstruction\n'
                                                'https://arxiv.org/abs/2609.12354v1', 'kind': 'reference'})
        for question in ('你好', '给我介绍一篇论文吧', '推荐些参考资料',
                         'https://arxiv.org/abs/2611.00001'):
            packet = self.context('main', question)
            ids = {json.loads(row)['id'] for row in packet['managed_memory']}
            self.assertNotIn(saved['id'], ids)
            self.assertTrue(any(json.loads(row)['priority'] == 'P0' for row in packet['managed_memory']))
        packet = self.context('main', 'CueMem 的架构是什么？')
        self.assertIn(saved['id'], {json.loads(row)['id'] for row in packet['managed_memory']})

    def test_memory_metadata_lifecycle_and_source_anchors_are_preserved(self):
        self.context('main', 'SOURCE_ANCHOR_MESSAGE')
        with self.app.workspace() as ws:
            item = self.app.item(ws, 'main')
            source = ws.conn.execute("SELECT id FROM messages WHERE conversation_id=? AND role='user' ORDER BY id DESC LIMIT 1",
                                     (item['conversation_id'],)).fetchone()['id']
        saved = self.app.note('main', {'content': 'CueMem reference anchor', 'tier': 'session',
                                       'priority': 'P1', 'kind': 'reference',
                                       'source_message_ids': [source]})
        state = self.app.state()
        note = next(n for n in state['notes'] if n['id'] == saved['id'])
        self.assertEqual((note['tier'], note['priority'], note['kind']), ('session', 'P1', 'reference'))
        with self.app.workspace() as ws, ws.conn:
            ws.conn.execute("UPDATE assistant_memories SET expires_at='2000-01-01T00:00:00+00:00' WHERE id=?", (saved['id'],))
        promoted = next(n for n in self.app.state()['notes'] if n['id'] == saved['id'])
        self.assertEqual(promoted['tier'], 'durable')
        self.assertIsNotNone(promoted['stale_after'])
        temporary = self.app.note('main', {'content': 'Temporary session conclusion', 'tier': 'session', 'priority': 'P2'})
        with self.app.workspace() as ws, ws.conn:
            ws.conn.execute("UPDATE assistant_memories SET expires_at='2000-01-01T00:00:00+00:00' WHERE id=?", (temporary['id'],))
        archived = next(n for n in self.app.state()['notes'] if n['id'] == temporary['id'])
        self.assertEqual(archived['status'], 'archived')
        self.assertNotIn(temporary['id'], {n['id'] for n in self.app.state()['context_notes']})
        with self.app.workspace() as ws:
            details = memory.history(ws, saved['id'])
        self.assertEqual(details['sources'][0]['message_id'], source)
        self.assertEqual(details['sources'][0]['relation'], 'primary')
        self.assertIn('SOURCE_ANCHOR_MESSAGE', json.dumps(details['source_context'], ensure_ascii=False))

    def test_raw_anchor_context_never_crosses_task_scope(self):
        a, b = self.app.create('Source task'), self.app.create('Other task')
        self.context(a, 'PRIVATE_SOURCE_CONTEXT_SHOULD_NOT_LEAK')
        with self.app.workspace() as ws:
            item = self.app.item(ws, a)
            source = ws.conn.execute("SELECT id FROM messages WHERE conversation_id=? AND role='user' ORDER BY id DESC LIMIT 1",
                                     (item['conversation_id'],)).fetchone()['id']
        self.app.note(a, {'content': 'Shared memory cue', 'scope': 'personal', 'source_message_ids': [source]})
        packet = self.context(b, 'What is the shared memory cue?')
        self.assertIn('Shared memory cue', json.dumps(packet))
        self.assertNotIn('PRIVATE_SOURCE_CONTEXT_SHOULD_NOT_LEAK', json.dumps(packet))

    def test_read_memory_no_match_discloses_available_records_and_overview_returns_react(self):
        note = self.app.note('main', {'content': 'ReAct source-bound preference'})
        with self.app.workspace() as ws:
            evidence = learning.record(ws.conn, user_id=memory.USER, technology='ReAct', method='Tool use',
                event='self_report', evidence='I have read the method, not implemented it.')
            item = self.app.item(ws, 'main')
        read = assistant_tools(self.app, item, 'observe', 'Show my learning', lambda: None)['read_memory']['handler']
        filtered = read({'query': '技术 方法 学习 掌握'})
        self.assertEqual(filtered['memories'], [])
        self.assertEqual(filtered['learning'], [])
        facts = filtered['retrieval']
        self.assertTrue(facts['filter_applied'])
        self.assertEqual(facts['query'], '技术 方法 学习 掌握')
        self.assertEqual(facts['visible_active_notes'], 1)
        self.assertEqual(facts['user_active_learning_events'], 1)
        self.assertEqual(facts['returned_memories'], 0)
        self.assertEqual(facts['returned_learning_profiles'], 0)
        overview = read({})
        self.assertFalse(overview['retrieval']['filter_applied'])
        self.assertEqual(overview['memories'][0]['id'], note['id'])
        self.assertEqual(overview['learning'][0]['technology'], 'ReAct')
        self.assertEqual(overview['learning'][0]['evidence'][0]['id'], evidence['evidence_id'])
        self.assertEqual(overview['learning'][0]['mastery'], 'unknown')
        self.app.learning({'action': 'revoke', 'id': evidence['evidence_id']})
        self.app.note('main', {'id': note['id'], 'status': 'deleted'})
        empty = read({})
        self.assertEqual(empty['retrieval']['visible_active_notes'], 0)
        self.assertEqual(empty['retrieval']['user_active_learning_events'], 0)
        self.assertEqual(empty['memories'], [])
        self.assertEqual(empty['learning'], [])

    def test_read_memory_counts_only_visible_active_notes_and_current_user_learning(self):
        p, q = self.project('P retrieval'), self.project('Q retrieval')
        a, b, c = self.app.create('A', p), self.app.create('B', p), self.app.create('C', q)
        self.app.note('main', {'content': 'PERSONAL_VISIBLE'})
        self.app.note(a, {'content': 'PROJECT_P_VISIBLE', 'scope': 'project'})
        self.app.note(a, {'content': 'TASK_A_ONLY', 'scope': 'task'})
        self.app.note(c, {'content': 'PROJECT_Q_HIDDEN', 'scope': 'project'})
        self.app.note(c, {'content': 'TASK_C_HIDDEN', 'scope': 'task'})
        self.app.note('main', {'content': 'DISABLED_HIDDEN', 'status': 'disabled'})
        with self.app.workspace() as ws, ws.conn:
            assistant.save(ws.conn, 'other-user', content='FOREIGN_NOTE_HIDDEN')
            learning.record(ws.conn, user_id=memory.USER, technology='ReAct', method='Tool use',
                event='self_report', evidence='Current user evidence')
            learning.record(ws.conn, user_id='other-user', technology='FOREIGN_TECH_HIDDEN',
                event='self_report', evidence='Other user evidence')
        for item_id, visible_count in ((a, 3), (b, 2), ('main', 1)):
            with self.subTest(item=item_id), self.app.workspace() as ws:
                item = self.app.item(ws, item_id)
            read = assistant_tools(self.app, item, 'observe', 'Overview', lambda: None)['read_memory']['handler']
            result = read({})
            self.assertEqual(result['retrieval']['visible_active_notes'], visible_count)
            self.assertEqual(result['retrieval']['user_active_learning_events'], 1)
            self.assertEqual(result['retrieval']['returned_memories'], visible_count)
            self.assertEqual(result['retrieval']['returned_learning_profiles'], 1)
            encoded = json.dumps(result)
            for hidden in ('PROJECT_Q_HIDDEN', 'TASK_C_HIDDEN', 'FOREIGN_NOTE_HIDDEN',
                           'FOREIGN_TECH_HIDDEN', 'DISABLED_HIDDEN'):
                self.assertNotIn(hidden, encoded)
            if item_id != a:
                self.assertNotIn('TASK_A_ONLY', encoded)

    def test_read_memory_overview_stays_bounded_and_reports_returned_counts(self):
        for index in range(20):
            self.app.note('main', {'content': f'Preference {index} ' + 'x'*1900})
        with self.app.workspace() as ws:
            item = self.app.item(ws, 'main')
        read = assistant_tools(self.app, item, 'observe', 'Overview', lambda: None)['read_memory']['handler']
        result = read({})
        facts = result['retrieval']
        self.assertEqual(facts['visible_active_notes'], 20)
        self.assertEqual(facts['returned_memories'], len(result['memories']))
        self.assertLess(facts['returned_memories'], facts['visible_active_notes'])
        self.assertLessEqual(sum(map(len, assistant.prompt_rows(result['memories']))), 12000)

    def test_read_memory_counts_and_results_share_snapshot_during_revocation(self):
        self.app.note('main', {'content': 'ReAct preference'})
        with self.app.workspace() as ws:
            evidence = learning.record(ws.conn, user_id=memory.USER, technology='ReAct',
                event='self_report', evidence='Current evidence')
            item = self.app.item(ws, 'main')
        read = assistant_tools(self.app, item, 'observe', 'Overview', lambda: None)['read_memory']['handler']
        original = memory.notes

        def revoke_after_notes(ws, current, **kwargs):
            rows = original(ws, current, **kwargs)
            with self.app.workspace() as writer:
                learning.revoke(writer.conn, evidence['evidence_id'], memory.USER)
            return rows

        with patch('lodestar.web.tools.memory.notes', side_effect=revoke_after_notes):
            result = read({})
        self.assertEqual(result['retrieval']['user_active_learning_events'], 1)
        self.assertEqual(result['learning'][0]['technology'], 'ReAct')
        self.assertEqual(result['learning'][0]['evidence'][0]['id'], evidence['evidence_id'])
        self.assertEqual(read({})['retrieval']['user_active_learning_events'], 0)
