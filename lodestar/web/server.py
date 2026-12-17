"""Local-only HTTP adapter; model calls happen only after an explicit send."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import replace
import json
from pathlib import Path
import secrets
import os
import threading
import time
import uuid
import webbrowser

from lodestar.agent.conversation import ConversationAgent
from lodestar.chat_settings import configure, snapshot
from lodestar.config import load_config
from lodestar.context import Workspace
from lodestar.llm import LLMClient, LLMError
from lodestar.memory import learning, repo
from lodestar.providers.capabilities import apply_reasoning, reasoning_choices
from lodestar.web import memory, model_health
from lodestar.web import projects, chat_runs
from lodestar.web.http_server import make_server
from lodestar.project_sources import fetch_snapshot, RepositoryError
from lodestar import project_workspaces
from lodestar.web.maintenance import backup_database, workspace_lease

SCHEMA = '''
CREATE TABLE IF NOT EXISTS web_items (
 id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL,
 conversation_id TEXT NOT NULL, settings TEXT NOT NULL DEFAULT '{}',
 status TEXT NOT NULL DEFAULT 'active', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS web_runs (
 id TEXT PRIMARY KEY, item_id TEXT NOT NULL, request_key TEXT NOT NULL,
 status TEXT NOT NULL, message TEXT NOT NULL, config TEXT NOT NULL,
 retry_user_message_id INTEGER, continue_message_id INTEGER,
 result TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(item_id,request_key)
);
CREATE UNIQUE INDEX IF NOT EXISTS web_one_active_run ON web_runs(item_id)
 WHERE status IN ('queued','running','cancelling');
CREATE TABLE IF NOT EXISTS web_events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, kind TEXT NOT NULL, data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS web_notes (
 id TEXT PRIMARY KEY, item_id TEXT NOT NULL, content TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'active', revision INTEGER NOT NULL DEFAULT 1,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
'''


Conflict = memory.MemoryBusy


class WebApp:
    """An isolated Web database, without migrating or merging existing CLI history."""
    def __init__(self, config, *, agent_factory=ConversationAgent, llm_factory=LLMClient):
        self.config = replace(config)
        self.agent_factory, self.llm_factory = agent_factory, llm_factory
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.RLock()
        self.catalog_cache = None
        self.cancel_signals = {}
        self.code_reviews = {}
        self.thinking = {}
        self.workers = {}
        self.project_operations = {}
        self.project_workers = set()
        self.closing = False
        self.instance_id=uuid.uuid4().hex
        self.scheduler=None
        from lodestar.web.retrieval_status import ArxivProbe
        self.retrieval_probe=ArxivProbe()
        from lodestar.web.term_help import TermHelp
        self.term_help=TermHelp(self)
        from lodestar.web.engineering_alignment import EngineeringAlignment
        self.engineering_alignment=EngineeringAlignment(self)
        with self.workspace(initialize=True) as ws, ws.conn:
            ws.conn.executescript(SCHEMA)
            ws.conn.executescript(model_health.SCHEMA)
            from lodestar.web import agenda, tool_effects
            agenda.initialize(ws)
            ws.conn.execute(tool_effects.SCHEMA)
            memory.initialize(ws)
            projects.initialize(ws)
            from lodestar.web import paper_hub
            paper_hub.initialize(ws)
            from lodestar.web import local_files
            local_files.initialize(ws)
            local_files.recover(ws)
            from lodestar.web import interruptions
            interruptions.initialize(ws)
            ws.conn.execute("UPDATE web_followups SET status='interrupted',error='服务已重启，补充内容保留，请重新发送' WHERE status IN ('pending','starting')")
            from lodestar.web.background import notify
            for pending in ws.conn.execute("SELECT id,project_id FROM web_research_jobs WHERE status IN ('queued','running')").fetchall():
                notify(ws.conn,'research:'+pending['id'],'research',pending['project_id'],'interrupted')
            for pending in ws.conn.execute("SELECT id,item_id FROM web_runs WHERE status IN ('queued','running','cancelling')").fetchall():
                notify(ws.conn,'run:'+pending['id'],'task',pending['item_id'],'interrupted')
            ws.conn.execute("UPDATE web_research_jobs SET status='interrupted' WHERE status IN ('queued','running')")
            index = ws.conn.execute("SELECT sql FROM sqlite_master WHERE name='web_one_active_run'").fetchone()[0]
            if 'cancelling' not in index:
                ws.conn.execute('DROP INDEX web_one_active_run')
                ws.conn.execute("CREATE UNIQUE INDEX web_one_active_run ON web_runs(item_id) WHERE status IN ('queued','running','cancelling')")
            ws.conn.execute("UPDATE web_runs SET status='interrupted' WHERE status IN ('queued','running','cancelling')")
            from lodestar.web.recovery import recover_latest_interrupted
            recover_latest_interrupted(ws.conn)
            if not ws.conn.execute("SELECT 1 FROM web_items WHERE id='main'").fetchone():
                self._create(ws, 'main', '主对话')
            ws.conn.commit()

    @contextmanager
    def workspace(self, config=None, *, initialize=False):
        config = config or self.config
        ws = Workspace(config, initialize=initialize or config.db_path != self.config.db_path)
        try:
            yield ws
        finally:
            ws.close()

    def _create(self, ws, item_id, name, project_id=None, parent_id=None, dispatch_key=None):
        session = ConversationAgent(ws, None).start(user_id=self.user(item_id), project_id=project_id)
        ws.conn.execute('INSERT INTO web_items(id,owner,name,conversation_id,project_id,parent_id,dispatch_key) VALUES(?,?,?,?,?,?,?)',
                        (item_id, 'local', name, session, project_id, parent_id, dispatch_key))
        if item_id != 'main' and parent_id is None:
            main = ws.conn.execute("SELECT settings FROM web_items WHERE id='main'").fetchone()
            if main:
                preferences = {k:v for k,v in json.loads(main[0]).items()
                               if k in {'model','profile','thinking','reasoning'}}
                ws.conn.execute('UPDATE web_items SET settings=? WHERE id=?',
                                (json.dumps(preferences),item_id))
        return item_id

    @staticmethod
    def user(item_id=None):
        return memory.USER

    def item(self, ws, item_id):
        row = ws.conn.execute('SELECT * FROM web_items WHERE id=? AND owner=?', (item_id, 'local')).fetchone()
        if row is None:
            raise LookupError('找不到这个空间')
        return dict(row)

    def config_for(self, item):
        settings = json.loads(item['settings'])
        allowed = {k: v for k, v in settings.items() if k in {'model', 'profile', 'thinking'}}
        if allowed.get('profile') == 'custom':
            allowed.pop('profile')
        cfg = configure(self.config, **allowed)
        if 'reasoning' in settings:
            cfg = apply_reasoning(cfg, settings['reasoning'])
        if 'enabled' in settings:
            cfg = replace(cfg, model_calls_disabled=not settings['enabled'])
        return cfg

    @staticmethod
    def _source_preview(value):
        """Keep a source's identity in navigation state, never its saved body."""
        if not isinstance(value, dict):
            return {}
        fields = ('url', 'title', 'date', 'venue', 'read_depth', 'read_query',
                  'record_url', 'related_paper_url', 'authors', 'year', 'source_type',
                  'provider', 'authority', 'dynamic_source', 'retrieved_at')
        return {key: value[key] for key in fields if value.get(key) not in (None, '', [], {})}

    @classmethod
    def _metadata_preview(cls, metadata):
        """A bounded projection for the main conversation response.

        The complete provenance stays in SQLite and is fetched only when the
        user opens a reply's source/context panel. Sending the full saved body
        of every tool read with every navigation makes switching tasks laggy.
        """
        preview = {key: metadata[key] for key in ('reference_text', 'model_configuration', 'action_receipts',
                                                   'run_id', 'status', 'model_error', 'partial_answer', 'suggested_prompts',
                                                   'paper_focus', 'referenced_papers', 'error_message', 'timing',
                                                   'paper_notes_status', 'paper_reading_updates', 'paper_notes',
                                                   'request_intent', 'paper_delivery')
                   if key in metadata}
        candidates = [cls._source_preview(source) for source in metadata.get('candidates', [])]
        details = [cls._source_preview(source) for source in metadata.get('source_details', [])]
        if candidates:
            preview['candidates'] = [source for source in candidates if source]
        if details:
            preview['source_details'] = [source for source in details if source]
        events = []
        for event in metadata.get('dialogue_events', []):
            if not isinstance(event, dict):
                continue
            result = event.get('result') if isinstance(event.get('result'), dict) else {}
            params = event.get('params') if isinstance(event.get('params'), dict) else {}
            item = {'action': event.get('action'),
                    'params': {key: params[key] for key in ('url', 'query') if key in params},
                    'result': {key: result[key] for key in ('error', 'record_url', 'read_depth') if key in result}}
            sources = [cls._source_preview(source) for source in result.get('sources', [])]
            if sources:
                item['result']['sources'] = [source for source in sources if source]
            if item['action'] or item['params'] or item['result']:
                events.append(item)
        if events:
            preview['dialogue_events'] = events
        preview['inspection_available'] = bool({'candidates', 'source_details', 'dialogue_events', 'web_context'} & metadata.keys())
        return preview

    def _message_view(self, row, *, compact=False):
        value = dict(row)
        metadata = json.loads(value['metadata'])
        if (value.get('role')=='assistant' and value.get('kind')=='text'
                and '<dots_function_call>' in value.get('content','')):
            from lodestar.providers.tool_markup import ToolMarkupGuard
            guard=ToolMarkupGuard();guard.feed(value['content'],final=True)
            if guard.invalid:
                # Presentation only: preserve the original transcript and all
                # prior execution receipts; a malformed text block is no receipt.
                value['kind']='error'
                value['content']='这条旧回复把工具调用写成了文字，lolo没有据此执行新操作。原始记录还在，可以继续提问或重新生成最后一条回答。'
                metadata={**metadata,'model_error':{'code':'tool_protocol','role':'conversation'},'error_message':value['content']}
                metadata.pop('partial_answer',None)
        value['metadata'] = self._metadata_preview(metadata) if compact else metadata
        return value

    def message_inspection(self, item_id, message_id):
        """Return one reply's owned provenance plus only its preceding window."""
        if type(message_id) is not int or message_id < 1:
            raise ValueError('消息标识无效')
        with self.workspace() as ws:
            item = self.item(ws, item_id)
            rows = ws.conn.execute('''SELECT * FROM messages WHERE conversation_id=? AND id<=? AND coalesce(kind,'')<>'superseded'
                                      ORDER BY id DESC LIMIT 200''',
                                   (item['conversation_id'], message_id)).fetchall()
            if not rows or rows[0]['id'] != message_id:
                raise LookupError('找不到这条消息')
            return {'message_id': message_id,
                    'messages': [self._message_view(row) for row in reversed(rows)]}

    def item_settings(self, item_id):
        # Settings opened outside chat need no messages, notebooks or memory.
        with self.workspace() as ws:
            item = self.item(ws, item_id)
            cfg = self.config_for(item)
            last = ws.conn.execute('SELECT config,result FROM web_runs WHERE item_id=? ORDER BY rowid DESC LIMIT 1',
                                   (item_id,)).fetchone()
            selection = model_health.view(ws.conn,cfg,[cfg.model,*cfg.model_profiles.values()],last_run=last)
            return {'item': {k:item[k] for k in ('id','name','settings')},
                    'models':selection['models'], 'model_selection':selection,
                    'configuration':snapshot(cfg), 'enabled':not cfg.model_calls_disabled,
                    'reasoning':reasoning_choices(cfg,include_current=True)}

    def state(self, item_id='main', *, compact=False):
        with self.workspace() as ws, ws.conn:
            item = self.item(ws, item_id)
            cfg = self.config_for(item)
            rows = ws.conn.execute("SELECT * FROM messages WHERE conversation_id=? AND coalesce(kind,'')<>'superseded' ORDER BY id DESC LIMIT 200",
                                   (item['conversation_id'],)).fetchall()
            messages = [self._message_view(row, compact=compact) for row in reversed(rows)]
            run = ws.conn.execute('SELECT * FROM web_runs WHERE item_id=? ORDER BY rowid DESC LIMIT 1', (item_id,)).fetchone()
            selection = model_health.view(ws.conn, cfg,
                [cfg.model, *cfg.model_profiles.values()], last_run=run)
            context_notes = memory.notes(ws, item, active_only=True)
            notes = [dict(r) for r in ws.conn.execute("""SELECT * FROM assistant_memories WHERE user_id=?
                ORDER BY CASE priority WHEN 'P0' THEN 0 WHEN 'P1' THEN 1 ELSE 2 END,updated_at DESC,id""", (self.user(),))]
            run_value = dict(run) if run else None
            if compact and run_value:
                # Completion payload can contain every stored evidence body; the
                # polling endpoint is the only caller that needs it.
                run_value.pop('result', None)
            from lodestar.web import agenda
            from lodestar.agent import continuity
            working = continuity.packet(ws.conn, item['conversation_id'], 2**63-1, item['context_after'], '')
            from lodestar.web.interruptions import view as followup_view
            return {'followup':followup_view(ws,item_id),'item': item, 'items': self.task_list(ws),
                    'messages': messages, 'run': run_value, 'notes': notes,
                    'context_notes': context_notes, 'agenda': agenda.context(ws), 'working_state': working['working_state'],
                    'learning': learning.profile(ws.conn, user_id=self.user(item_id)),
                    'projects': repo.list_projects(ws.conn), 'configuration': snapshot(cfg),
                    'models': selection['models'], 'model_selection': selection,
                    'reasoning': reasoning_choices(cfg, include_current=True),
                    'enabled': not cfg.model_calls_disabled, 'mode': cfg.llm_mode}

    def models(self, item_id):
        # An explicit directory request may run while inference is paused. It only
        # reads model IDs; no completion or chargeable search is triggered here.
        with self.workspace() as ws:
            cfg = self.config_for(self.item(ws, item_id))
        with self.lock:
            if cfg.llm_provider == 'diandian':
                # This endpoint supports completions but has no model directory.
                ids = [cfg.model, *cfg.model_profiles.values()]
            elif self.catalog_cache and time.monotonic() - self.catalog_cache[0] < 60:
                ids = self.catalog_cache[1]
            else:
                client = self.llm_factory(replace(cfg, model_calls_disabled=False))
                try:
                    ids = client.list_models()
                finally:
                    client.close()
                self.catalog_cache = (time.monotonic(), ids)
        with self.workspace() as ws:
            run = ws.conn.execute('SELECT * FROM web_runs WHERE item_id=? ORDER BY rowid DESC LIMIT 1', (item_id,)).fetchone()
            selection = model_health.view(ws.conn, cfg, ids, last_run=run)
        return {**selection, 'reasoning': {model: reasoning_choices(
                    replace(cfg, model=model, llm_thinking=False, llm_thinking_mode='default'))
                    for model in selection['models']}}

    def restore_model(self, item_id, model):
        with self.lock, self.workspace() as ws, ws.conn:
            cfg = self.config_for(self.item(ws, item_id))
            model_health.restore(ws.conn, cfg, model)

    def select_model_default(self, item_id):
        """Only a fresh matching successful configuration, never a directory guess."""
        with self.lock, self.workspace() as ws:
            item = self.item(ws, item_id)
            cfg = self.config_for(item)
            run = ws.conn.execute('SELECT * FROM web_runs WHERE item_id=? ORDER BY rowid DESC LIMIT 1', (item_id,)).fetchone()
            selection = model_health.view(ws.conn, cfg, [cfg.model], last_run=run)
            target = selection['recommended_model']
            explicit = json.loads(item['settings']).get('model')
            if (not target or target == cfg.model or (explicit and not selection['current_blocked'])
                    or ws.conn.execute("SELECT 1 FROM web_runs WHERE item_id=? AND status IN ('queued','running','cancelling')", (item_id,)).fetchone()):
                return {'changed': False}
            self.update(item_id, {'settings': {'model': target}})
            return {'changed': True, 'model': target}

    def task_list(self, ws):
        rows = ws.conn.execute("SELECT i.*,r.status AS run_status,r.id AS run_id,(SELECT data FROM web_events WHERE run_id=r.id AND kind='progress' ORDER BY id DESC LIMIT 1) AS progress FROM web_items i LEFT JOIN web_runs r ON r.rowid=(SELECT MAX(rowid) FROM web_runs WHERE item_id=i.id) WHERE i.owner='local' ORDER BY i.created_at,i.id")
        return [dict(r) for r in rows]

    def project(self, data):
        return self.save_project({'name':data.get('name',''),'description':data.get('description',''),
                                 'allow_model_description':data.get('allow_model_description',False)})

    def library(self):
        with self.workspace() as ws:
            return {'projects':projects.catalog(ws),'items':self.task_list(ws)}

    def paper_library(self, data):
        from lodestar.memory import papers
        action = data.get('action', 'save')
        if action == 'refresh_impact':
            from lodestar.paper_impact import lookup
            with self.lock, self.workspace() as ws:
                if self.closing:
                    raise Conflict('服务正在关闭，请稍后再操作资料库')
                value = papers.detail(ws.conn, data.get('id'), data.get('project_id'))
            # External metadata requests must not hold the global application lock.
            with self.workspace() as ws, ws.conn:
                lookup(ws.conn, value['paper']['canonical_url'], title=value['paper']['title'], refresh=True)
                return papers.detail(ws.conn, data['id'], data.get('project_id'))
        with self.lock, self.workspace() as ws, ws.conn:
            if self.closing:
                raise Conflict('服务正在关闭，请稍后再操作资料库')
            if action == 'save':
                from lodestar.web import paper_hub
                existing_paper=ws.conn.execute('SELECT id FROM library_papers WHERE paper_key=?',(papers.identity(data.get('url',''))[0],)).fetchone()
                value=papers.save(ws.conn, data)
                paper_hub.ensure_state(ws.conn,value['paper']['id'])
                state=ws.conn.execute('SELECT revision FROM paper_study_state WHERE paper_id=?',(value['paper']['id'],)).fetchone()
                if data.get('study_revision') is not None or not existing_paper:
                    paper_hub.update(ws,{'id':value['paper']['id'],'revision':data.get('study_revision',state['revision']),
                        'status':data.get('status','inbox')})
                return paper_hub.detail(ws,value['paper']['id'],data.get('project_id'))
            if action == 'attach_inbox':
                return papers.attach_inbox(ws.conn, data.get('project_id'), data.get('recommendation_id'))
            raise ValueError('资料库操作无效')

    def save_project(self, data):
        with self.lock, self.workspace() as ws, ws.conn:
            if self.closing or f"project:{data.get('id')}" in self.project_operations:
                raise Conflict('项目正在同步或服务正在关闭，请完成后再修改')
            return projects.save(ws,data)

    def import_project(self, data):
        from lodestar.project_sources import repository_url
        project_id = data.get('id')
        operation = f'project:{project_id}' if project_id is not None else repository_url(data.get('url')).lower()
        with self.lock:
            if self.closing or operation in self.project_operations:
                raise Conflict('该项目已有导入或同步正在执行，请等待完成')
            self.project_operations[operation] = threading.current_thread()
            self.project_workers.add(threading.current_thread())
        try:
            return self._import_project(data,project_id)
        finally:
            with self.lock:
                for key,owner in list(self.project_operations.items()):
                    if owner is threading.current_thread():
                        del self.project_operations[key]
                self.project_workers.discard(threading.current_thread())

    def _import_project(self, data, project_id):
        # Network reads must not hold a DB transaction or block unrelated sends.
        checkout = None
        if project_id is not None:
            if type(project_id) is not int:
                raise ValueError('项目 ID 无效')
            with self.workspace() as ws:
                projects.check_revision(ws,project_id,data.get('revision'))
                source = ws.conn.execute('SELECT repository,branch FROM web_project_sources WHERE project_id=?',(project_id,)).fetchone()
                if not source:
                    raise ValueError('此项目还没有 GitHub 关联')
                url, branch = source['repository'], source['branch']
                checkout = ws.conn.execute('SELECT directory FROM web_project_checkouts WHERE project_id=?',(project_id,)).fetchone()
                if ws.conn.execute("SELECT 1 FROM web_runs r JOIN web_items i ON i.id=r.item_id WHERE i.project_id=? AND r.status IN ('queued','running','cancelling')",(project_id,)).fetchone():
                    raise Conflict('所属项目仍有任务运行，请等待或停止后再同步')
        else:
            url, branch = data.get('url'), data.get('branch','')
        snapshot = fetch_snapshot(url,branch)
        new = project_id is None
        if new:
            with self.lock, self.workspace() as ws, ws.conn:
                project_id = projects.apply_snapshot(ws,snapshot)
                self.project_operations[f'project:{project_id}'] = threading.current_thread()
            # Keep partial import visible if cloning fails; no rollback claim.
        try:
            if checkout:
                project_workspaces.sync(self.config.workspace_dir,checkout[0],snapshot)
                key = checkout[0]
            else:
                key = project_workspaces.clone(self.config.workspace_dir,snapshot)
        except RepositoryError as error:
            error.project_id = project_id
            raise
        with self.lock, self.workspace() as ws, ws.conn:
            if not new:
                projects.apply_snapshot(ws,snapshot,project_id=project_id,revision=data.get('revision'))
            ws.conn.execute('INSERT OR REPLACE INTO web_project_checkouts(project_id,directory) VALUES(?,?)',(project_id,key))
        return project_id

    def research_job(self,data):
        with self.lock:
            return self._research_job_locked(data)

    def _research_job_locked(self,data):
        from lodestar.web import research
        project_id,action=data.get('project_id'),data.get('action')
        if action not in ('read','assess','plan','tick'): raise ValueError('研究操作无效')
        key=data.get('key')
        if not isinstance(key,str) or not 1<=len(key)<=100: raise ValueError('请提供操作标识')
        goal=data.get('goal','')
        if not isinstance(goal,str) or len(goal)>4000:raise ValueError('研究目标过长')
        payload={'paper_id':data.get('paper_id'),'goal':goal}
        with self.lock, self.workspace() as ws, ws.conn:
            research.project(ws,project_id)
            previous=ws.conn.execute('SELECT id,payload,action FROM web_research_jobs WHERE project_id=? AND request_key=?',(project_id,key)).fetchone()
            encoded=json.dumps(payload,ensure_ascii=False,sort_keys=True)
            if previous:
                if previous['payload']!=encoded or previous['action']!=action:raise Conflict('操作标识已用于其他请求')
                return previous['id']
            if self.closing or f'project:{project_id}' in self.project_operations:raise Conflict('项目操作中，请等待结束')
            if ws.conn.execute("SELECT 1 FROM web_runs r JOIN web_items i ON i.id=r.item_id WHERE i.project_id=? AND r.status IN ('queued','running','cancelling')",(project_id,)).fetchone():raise Conflict('项目任务仍在运行')
            if action!='tick':
                from lodestar.agent.candidate import _recommendation
                _recommendation(ws,project_id,payload['paper_id'])
            cfg=self.config_for(self.item(ws,'main'))
            if action in ('assess','plan'):
                if cfg.model_calls_disabled and cfg.llm_mode!='mock':raise Conflict('模型调用已暂停；未发请求')
                if model_health.view(ws.conn,cfg,[cfg.model])['current_blocked']:raise Conflict('当前模型不可用；未自动切换')
            job_id=uuid.uuid4().hex
            ws.conn.execute('INSERT INTO web_research_jobs(id,project_id,action,status,request_key,payload,config) VALUES(?,?,?,?,?,?,?)',
                (job_id,project_id,action,'queued',key,encoded,json.dumps(snapshot(cfg))))
        worker=None
        try:
            worker=threading.Thread(target=self.execute_research,args=(job_id,project_id,action,payload,cfg),daemon=True)
            self.project_operations[f'project:{project_id}']=worker;self.project_workers.add(worker)
            worker.start()
        except Exception:
            with self.lock,self.workspace() as ws,ws.conn:
                self.project_workers.discard(worker);self.project_operations.pop(f'project:{project_id}',None)
                ws.conn.execute("UPDATE web_research_jobs SET status='error',result=? WHERE id=?",(json.dumps({'error':'工作线程未能启动，未自动重试'}),job_id))
                from lodestar.web.background import notify
                notify(ws.conn,'research:'+job_id,'research',project_id,'error')
            raise Conflict('研究操作未能启动；已保留失败记录') from None
        return job_id

    def execute_research(self,job_id,project_id,action,payload,cfg):
        from lodestar.agent import candidate,watch
        llm=None
        try:
            with self.workspace(cfg) as ws:
                with ws.conn:ws.conn.execute("UPDATE web_research_jobs SET status='running' WHERE id=?",(job_id,))
                if action=='read':result=candidate.read(ws,project_id,payload['paper_id'])
                elif action=='tick':
                    result=watch.tick(ws,project_id=project_id)
                    if any(r['status']!='ok' for r in result['runs']): result['status']='error'
                else:
                    from lodestar.agent.project_evidence import collect
                    saved=candidate.evidence(ws,project_id,payload['paper_id'])
                    context=collect(ws,payload['goal'],[saved['evidence']] if saved else [],project_id,live=True)
                    if context['status']!='ready' or not context['documents'] or not context['papers']:
                        result={'status':'insufficient_evidence','missing':context['missing'],'model_calls':0}
                    else:
                        llm=self.llm_factory(cfg)
                        result=(candidate.assess(ws,llm,project_id,payload['paper_id'],payload['goal']) if action=='assess' else
                                candidate.plan(ws,llm,project_id,payload['paper_id'],payload['goal']))
                with ws.conn:ws.conn.execute('UPDATE web_research_jobs SET status=?,result=? WHERE id=?',
                    ('completed' if (action=='tick' and result.get('status')!='error') or (action=='read' and result.get('status')=='read') or (action=='assess' and result.get('status')=='assessed') or (action=='plan' and result.get('status')=='draft' and result.get('contract_valid')) else 'error',json.dumps(result,ensure_ascii=False),job_id))
        except Exception:
            with self.workspace() as ws,ws.conn:ws.conn.execute("UPDATE web_research_jobs SET status='error',result=? WHERE id=?",(json.dumps({'error':'研究操作未完成；已保存的证据保留，未自动重试'}),job_id))
        finally:
            try:
                from lodestar.web.background import notify
                with self.workspace() as ws,ws.conn:
                    row=ws.conn.execute('SELECT status,result FROM web_research_jobs WHERE id=?',(job_id,)).fetchone()
                    result=json.loads(row['result']) if row else {}
                    # Unchanged successful subscription checks stay quiet.
                    meaningful=action!='tick' or not row or row['status']!='completed' or any(r.get('new_recommendations',0)>0 for r in result.get('runs',[]))
                    if row and meaningful:notify(ws.conn,'research:'+job_id,'research',project_id,row['status'])
            finally:
                try:
                    if llm is not None:llm.close()
                finally:
                    with self.lock:
                        self.project_operations.pop(f'project:{project_id}',None);self.project_workers.discard(threading.current_thread())

    def create(self, name, project_id=None, *, parent_id=None, dispatch_key=None):
        name = str(name).strip()[:80]
        if not name:
            raise ValueError('请输入任务名称')
        with self.lock, self.workspace() as ws, ws.conn:
            if project_id is not None and (type(project_id) is not int or not ws.conn.execute('SELECT 1 FROM projects WHERE id=?', (project_id,)).fetchone()):
                raise ValueError('项目无效')
            if dispatch_key:
                previous = ws.conn.execute('SELECT id FROM web_items WHERE dispatch_key=?', (dispatch_key,)).fetchone()
                if previous:
                    return previous['id']
            return self._create(ws, uuid.uuid4().hex[:12], name, project_id, parent_id, dispatch_key)

    def update(self, item_id, data):
        with self.lock, self.workspace() as ws, ws.conn:
            item = self.item(ws, item_id)
            if 'project_id' in data:
                project_id = data['project_id']
                if project_id is not None and (type(project_id) is not int or not ws.conn.execute('SELECT 1 FROM projects WHERE id=?', (project_id,)).fetchone()):
                    raise ValueError('项目无效')
                memory.invalidate(ws, [item])
                ws.conn.execute('UPDATE web_items SET project_id=? WHERE id=?', (project_id, item_id))
                ws.conn.execute('UPDATE agent_sessions SET project_id=? WHERE conversation_id=?', (project_id, item['conversation_id']))
            if 'settings' in data:
                settings = data['settings']
                if not isinstance(settings, dict) or set(settings) - {'model','profile','thinking','reasoning','enabled'}:
                    raise ValueError('模型设置无效')
                if 'enabled' in settings and not isinstance(settings['enabled'], bool):
                    raise ValueError('调用开关无效')
                previous = json.loads(item['settings'])
                if settings.get('reasoning') == 'current' and settings.get('model', self.config.model) != previous.get('model', self.config.model):
                    raise ValueError('切换模型后请重新选择推理强度')
                item['settings'] = json.dumps({**previous, **settings})
                self.config_for(item)
                ws.conn.execute('UPDATE web_items SET settings=? WHERE id=?', (item['settings'], item_id))
            if 'name' in data:
                name = str(data['name']).strip()[:80]
                if not name:
                    raise ValueError('请输入任务名称')
                ws.conn.execute('UPDATE web_items SET name=? WHERE id=?', (name, item_id))
            if 'status' in data:
                if item_id == 'main' or data['status'] not in ('active','completed','archived'):
                    raise ValueError('状态无效')
                ws.conn.execute('UPDATE web_items SET status=? WHERE id=?', (data['status'], item_id))

    def note(self, item_id, data):
        with self.lock, self.workspace() as ws, ws.conn:
            return memory.edit(ws, self.item(ws, item_id), data, catalog=True)

    def learning(self, data):
        with self.lock, self.workspace() as ws, ws.conn:
            memory.edit_learning(ws, data)

    def submit(self, item_id, message, key, *, reference_text='', background=False, policy=None):
        # Shutdown must not release the workspace while a committed queued run
        # is still between persistence, worker startup and startup-error cleanup.
        with self.lock:
            if self.closing:
                raise Conflict('服务正在关闭；请重启后再发送')
            return self._submit_locked(item_id, message, key, reference_text=reference_text,
                                       background=background, policy=policy)

    def _submit_locked(self, item_id, message, key, *, reference_text, background, policy,
                       retry_user_message_id=None, continue_message_id=None, internal_followup=False):
        if not isinstance(message, str) or not message.strip() or len(message) > 24000:
            raise ValueError('请输入 1–24000 字的问题')
        if not isinstance(reference_text, str):
            raise ValueError('参考文本必须是文字')
        reference_text = reference_text.strip()
        if len(message) + len(reference_text) > 24000:
            raise ValueError('问题与参考文本合计不能超过 24000 字')
        if not isinstance(key, str) or not 1 <= len(key) <= 100:
            raise ValueError('提交标识无效')
        if retry_user_message_id is not None and (type(retry_user_message_id) is not int or retry_user_message_id < 1):
            raise ValueError('重试消息无效')
        with self.lock, self.workspace() as ws, ws.conn:
            item = self.item(ws, item_id)
            existing = ws.conn.execute('SELECT id FROM web_runs WHERE item_id=? AND request_key=?', (item_id,key)).fetchone()
            if existing:
                return existing['id']
            if not internal_followup and ws.conn.execute("SELECT 1 FROM web_followups WHERE item_id=? AND status IN ('pending','starting')",(item_id,)).fetchone():raise Conflict('补充已收到，正在接续')
            if item['status'] != 'active':
                raise Conflict('请先恢复此任务')
            if ws.conn.execute("SELECT 1 FROM web_runs WHERE item_id=? AND status IN ('queued','running','cancelling')", (item_id,)).fetchone():
                raise Conflict('当前空间正在回答，请稍后再发送')
            cfg = self.config_for(item)
            if f"project:{item['project_id']}" in self.project_operations:
                raise Conflict('所属项目正在同步工作区，请完成后再发送')
            selection = model_health.view(ws.conn, cfg, [cfg.model])
            if selection['current_blocked']:
                raise Conflict('此模型或请求配置已确认不可用，请先在模型设置中选择其他模型；不会自动重试或付费回退')
            if cfg.model_calls_disabled and cfg.llm_mode != 'mock':
                raise Conflict('模型调用已暂停，请在模型设置中启用后发送')
            ws.conn.execute("UPDATE web_followups SET status='dismissed' WHERE item_id=? AND status IN ('error','interrupted')",(item_id,))
            run_id = uuid.uuid4().hex
            ws.conn.execute('INSERT INTO web_runs(id,item_id,request_key,status,message,config,policy,retry_user_message_id,continue_message_id) VALUES(?,?,?,?,?,?,?,?,?)',
                            (run_id,item_id,key,'queued',message,json.dumps(snapshot(cfg)),json.dumps(policy or {},ensure_ascii=False),retry_user_message_id,continue_message_id))
            if retry_user_message_id is not None:
                # Keep source IDs and committed action receipts, retire the old prose.
                old_replies = ws.conn.execute("SELECT id,metadata FROM messages WHERE conversation_id=? AND id>? AND role='assistant' AND coalesce(kind,'')<>'superseded'",
                    (item['conversation_id'], retry_user_message_id)).fetchall()
                for old in old_replies:
                    previous = json.loads(old['metadata'] or '{}')
                    retired = {'replaced_by_run': run_id, 'source_removed': True, 'run_id': previous.get('run_id'),
                               'run_ids': previous.get('run_ids', []),
                               'action_receipts': previous.get('action_receipts', []),
                               'retry_evidence': previous.get('retry_evidence') or {
                                   'candidates': previous.get('candidates', []),
                                   'sources': previous.get('source_details', []),
                                   'operations': [e for e in previous.get('dialogue_events', []) or []
                                       if e.get('action') in ('search_papers','discover_papers','search_web','read_webpage','read_paper','verify_paper','get_paper_impact','search_updates')]}}
                    ws.conn.execute("UPDATE messages SET content='',kind='superseded',metadata=? WHERE id=?",
                                    (json.dumps(retired,ensure_ascii=False),old['id']))
                    ws.conn.execute('DELETE FROM paper_notebook_audits WHERE message_id=?',(old['id'],))
            signal = self.cancel_signals[run_id] = threading.Event()
        try:
            def work(*worker_args):
                try:
                    self.execute(*worker_args)
                finally:
                    with self.lock:
                        self.workers.pop(run_id, None)
                    from lodestar.web.interruptions import dispatch
                    dispatch(self,item['id'])

            with self.lock:
                if self.closing:
                    raise Conflict('服务正在关闭；本轮未启动')
                worker = threading.Thread(target=work, args=(run_id,item,cfg,message,reference_text,signal,background,retry_user_message_id), daemon=True)
                self.workers[run_id] = worker
                worker.start()
        except Exception:
            # No worker exists to release this queued slot. Keep the failed
            # attempt visible, then propagate the actual startup exception.
            try:
                with self.lock, self.workspace() as ws, ws.conn:
                    # A stop acknowledged during startup stays a user cancellation.
                    status = 'cancelled' if signal.is_set() else 'error'
                    answer = ('本轮已停止，运行记录已保留。' if signal.is_set() else
                              '本轮未启动，记录已保留。可以重试；不会自动调用模型。')
                    failure = {'answer': answer, 'runtime_error': {'code': 'worker_start_failed'}, 'action_receipts': []}
                    updated = ws.conn.execute(
                        "UPDATE web_runs SET status=?,result=? WHERE id=? AND status IN ('queued','cancelling')",
                        (status, json.dumps(failure, ensure_ascii=False), run_id))
                    if updated.rowcount:
                        if continue_message_id is not None:
                            # A failed worker start must never replace the existing prose.
                            return run_id
                        if retry_user_message_id is None:
                            repo.add_message(ws.conn, item['conversation_id'], 'user', message,
                                             metadata={'run_id': run_id,
                                                       **({'reference_text': reference_text} if reference_text else {})})
                        repo.add_message(ws.conn, item['conversation_id'], 'assistant', answer, kind=status,
                                         metadata={'run_id': run_id, 'status': status, **failure})
            finally:
                with self.lock:
                    self.cancel_signals.pop(run_id, None)
                    self.workers.pop(run_id, None)
            raise
        return run_id

    def retry(self, item_id, message_id, key):
        return self._resume_answer(item_id, message_id, key)

    def continue_answer(self, item_id, message_id, key):
        return self._resume_answer(item_id, message_id, key, continuing=True)

    def _resume_answer(self, item_id, message_id, key, *, continuing=False):
        """Reserve a run for the current answer in the same lock as eligibility checks."""
        if type(message_id) is not int or message_id < 1:
            raise ValueError('消息标识无效')
        with self.lock, self.workspace() as ws:
            item = self.item(ws, item_id)
            existing = ws.conn.execute('SELECT id FROM web_runs WHERE item_id=? AND request_key=?', (item_id,key)).fetchone()
            if existing:
                return existing['id']
            target = ws.conn.execute("""SELECT * FROM messages WHERE id=? AND role='assistant' AND id=(
                SELECT id FROM messages WHERE conversation_id=? AND coalesce(kind,'')<>'superseded'
                ORDER BY id DESC LIMIT 1)""", (message_id, item['conversation_id'])).fetchone()
            if continuing:
                from lodestar.agent.continuation import can_continue
                if target is None or not can_continue(dict(target)):
                    raise Conflict('只能继续最后一条已有正文、尚未完成的回答')
                if message_id <= item['context_after']:
                    raise Conflict('这条回答的上下文已失效，已有内容保留，请重新提问')
                return self._submit_locked(item_id, '继续完成上一条回答', key, reference_text='',
                    background=False, policy={}, continue_message_id=message_id)
            if target is None:
                raise Conflict('只能重新生成当前最后一条回答')
            user = ws.conn.execute('''SELECT * FROM messages WHERE conversation_id=? AND role='user' AND id<?
                                      ORDER BY id DESC LIMIT 1''',
                                   (item['conversation_id'], message_id)).fetchone()
            if user is None:
                raise LookupError('找不到这条回答对应的问题')
            try:
                metadata = json.loads(user['metadata'] or '{}')
            except ValueError:
                metadata = {}
            reference_text = metadata.get('reference_text', '') if isinstance(metadata, dict) else ''
            if not isinstance(reference_text, str):
                reference_text = ''
            message = user['content']
            target_meta=json.loads(target['metadata'] or '{}')
            previous_run=ws.conn.execute('SELECT policy FROM web_runs WHERE id=? AND item_id=?',(target_meta.get('run_id'),item_id)).fetchone()
            retry_policy=json.loads(previous_run['policy']) if previous_run else {}
            return self._submit_locked(item_id, message, key, reference_text=reference_text,
                                       background=False, policy=retry_policy, retry_user_message_id=user['id'])

    def delete_message(self, item_id, message_id):
        """Tombstone IDs for source integrity; remove prose and replayable run data."""
        if type(message_id) is not int or message_id < 1:
            raise ValueError('消息标识无效')
        with self.lock, self.workspace() as ws, ws.conn:
            item = self.item(ws, item_id)
            if ws.conn.execute("SELECT 1 FROM web_runs WHERE item_id=? AND status IN ('queued','running','cancelling')", (item_id,)).fetchone():
                raise Conflict('先等 lolo 停下，再删除这条消息吧')
            target = ws.conn.execute('SELECT * FROM messages WHERE id=? AND conversation_id=?',
                                     (message_id,item['conversation_id'])).fetchone()
            if target is None:
                raise LookupError('找不到这条消息')
            rows = [target]
            if target['role'] == 'user':
                following = ws.conn.execute('SELECT * FROM messages WHERE conversation_id=? AND id>? ORDER BY id',
                                             (item['conversation_id'],message_id)).fetchall()
                for row in following:
                    if row['role'] == 'user':
                        break
                    rows.append(row)
            ids = [row['id'] for row in rows]
            run_ids = set()
            for row in rows:
                previous = json.loads(row['metadata'] or '{}')
                run_ids.update(previous.get('run_ids', []))
                if previous.get('run_id'):
                    run_ids.add(previous['run_id'])
                # Older retries / continuations may also contain the removed text.
                for run in ws.conn.execute('SELECT id,result FROM web_runs WHERE item_id=? AND (retry_user_message_id=? OR continue_message_id=?)',
                                            (item_id,row['id'],row['id'])):
                    run_ids.add(run['id'])
                retired = {'source_removed': True, 'deleted_at': repo._now(),
                           'action_receipts': previous.get('action_receipts', [])}
                ws.conn.execute("UPDATE messages SET content='',kind='superseded',metadata=? WHERE id=?",
                    (json.dumps(retired,ensure_ascii=False),row['id']))
                ws.conn.execute('DELETE FROM paper_notebook_audits WHERE message_id=?',(row['id'],))
            for run_id in run_ids:
                if not ws.conn.execute('SELECT 1 FROM web_runs WHERE id=? AND item_id=?', (run_id,item_id)).fetchone():
                    continue
                receipts = self.action_receipts(ws, run_id)
                ws.conn.execute("UPDATE web_runs SET message='',result=? WHERE id=? AND item_id=?",
                    (json.dumps({'source_removed':True,'action_receipts':receipts},ensure_ascii=False),run_id,item_id))
                ws.conn.execute("DELETE FROM web_events WHERE run_id=? AND kind<>'action'", (run_id,))
            # Reconstruct future source focus from remaining visible messages.
            ws.conn.execute("UPDATE agent_sessions SET evidence='[]' WHERE conversation_id=?", (item['conversation_id'],))
            return {'deleted_ids': ids}

    def start_scheduler(self):
        from lodestar.web.background import Scheduler
        with self.lock:
            if self.scheduler is None and not self.closing:
                scheduler=Scheduler(self)
                scheduler.start()
                self.scheduler=scheduler

    def close(self):
        """Keep the process lease until all cooperative writes/clients have stopped."""
        with self.lock:
            self.closing = True
            if self.scheduler is not None:self.scheduler.stop.set()
            for signal in self.cancel_signals.values():
                signal.set()
            workers = list(self.workers.values()) + list(self.project_workers)
        self.term_help.close()
        self.retrieval_probe.close()
        if self.scheduler is not None:self.scheduler.thread.join()
        for worker in workers:
            if worker is not threading.current_thread():
                worker.join()

    def cancel(self, item_id, run_id):
        if not isinstance(run_id, str) or not run_id:
            raise ValueError('运行标识无效')
        with self.lock, self.workspace() as ws, ws.conn:
            self.item(ws, item_id)
            ws.conn.execute("UPDATE web_followups SET status='cancelled' WHERE item_id=? AND status='pending'",(item_id,))
            row = ws.conn.execute('SELECT status FROM web_runs WHERE id=? AND item_id=?', (run_id,item_id)).fetchone()
            if row is None:
                raise LookupError('找不到这次运行')
            if row['status'] in ('queued','running'):
                ws.conn.execute("UPDATE web_runs SET status='cancelling' WHERE id=?", (run_id,))
                signal = self.cancel_signals.get(run_id)
                if signal:
                    signal.set()
                return 'cancelling'
            return row['status']

    def event(self, ws, run_id, kind, data):
        with self.lock, ws.conn:
            inserted = ws.conn.execute("INSERT INTO web_events(run_id,kind,data) SELECT ?,?,? WHERE EXISTS (SELECT 1 FROM web_runs WHERE id=? AND status='running')",
                (run_id,kind,json.dumps(data,ensure_ascii=False),run_id))
            if not inserted.rowcount:
                raise LLMError('Run is no longer accepting events', code='cancelled', role='conversation')

    def record_action(self, ws, run_id, receipt):
        """Host-only facts, retained even if cancellation follows a committed effect.

        Call in the mutation's transaction when possible. Never store memory text
        here: forgetting a memory must not leave another copy in action history.
        """
        data = json.dumps(receipt, ensure_ascii=False, sort_keys=True)
        ws.conn.execute("INSERT INTO web_events(run_id,kind,data) SELECT ?,'action',? WHERE EXISTS "
            "(SELECT 1 FROM web_runs WHERE id=?) AND NOT EXISTS "
            "(SELECT 1 FROM web_events WHERE run_id=? AND kind='action' AND data=?)",
            (run_id,data,run_id,run_id,data))

    @staticmethod
    def action_receipts(ws, run_id):
        inherited = []
        run = ws.conn.execute('SELECT item_id,retry_user_message_id FROM web_runs WHERE id=?', (run_id,)).fetchone()
        if run and run['retry_user_message_id']:
            for row in ws.conn.execute("SELECT m.metadata FROM messages m JOIN web_items i ON i.conversation_id=m.conversation_id WHERE i.id=? AND m.id>? AND m.kind='superseded' ORDER BY m.id", (run['item_id'],run['retry_user_message_id'])):
                meta=json.loads(row['metadata'] or '{}')
                if meta.get('replaced_by_run')==run_id:
                    inherited.extend(meta.get('action_receipts', []))
        current = [json.loads(r['data']) for r in ws.conn.execute(
            "SELECT data FROM web_events WHERE run_id=? AND kind='action' ORDER BY id", (run_id,))]
        unique = {json.dumps(receipt,sort_keys=True,ensure_ascii=False):receipt for receipt in inherited+current}
        return list(unique.values())

    def execute(self, run_id, item, cfg, message, reference_text, signal, background=False,
                retry_user_message_id=None):
        return chat_runs.execute(self, run_id, item, cfg, message, reference_text, signal,
                                 background, retry_user_message_id)

    def _record_reply_exposure(self, ws, llm, item, run_id, message_id, goal, answer, sources, signal, **kwargs):
        return chat_runs._record_reply_exposure(self, ws, llm, item, run_id, message_id,
                                                goal, answer, sources, signal, **kwargs)

    def append_thinking(self, run_id, chunk):
        # Keep provider text in the running application only, outside SQLite
        # and the model's persisted conversation history.
        if not isinstance(chunk, str) or not chunk:
            return
        with self.lock:
            text, revision = self.thinking.get(run_id, ('', 0))
            self.thinking[run_id] = ((text + chunk)[-12000:].lstrip(), revision + 1)
            if len(self.thinking) > 12:
                self.thinking.pop(next(iter(self.thinking)))

    def clear_thinking(self, run_id):
        with self.lock:
            self.thinking.pop(run_id, None)

    def events(self, run_id, after, thinking_revision=0):
        with self.workspace() as ws:
            row = ws.conn.execute('SELECT r.* FROM web_runs r JOIN web_items i ON i.id=r.item_id WHERE r.id=? AND i.owner=?', (run_id,'local')).fetchone()
            if row is None:
                raise LookupError('找不到这次运行')
            events = [{'id':r['id'],'kind':r['kind'],'data':json.loads(r['data'])} for r in ws.conn.execute('SELECT * FROM web_events WHERE run_id=? AND id>? ORDER BY id LIMIT 500', (run_id,after))]
            response = {'run':dict(row),'events':events}
        with self.lock:
            text, revision = self.thinking.get(run_id, ('', 0))
        if row['status']=='running' and text and revision != thinking_revision:
            response['thinking'] = {'text':text,'revision':revision}
        return response


def serve(port=8123, open_browser=True, config=None, data_dir=None, background_service=False):
    cfg = config or load_config()
    root = Path(data_dir).resolve() if data_dir is not None else Path(__file__).resolve().parents[2] / 'workspace' / 'web'
    cfg = replace(cfg,db_path=root/'web.db',workspace_dir=root)
    # Reserve the port before initialization can recover/migrate any run state.
    server = make_server(None,port)
    app = None
    try:
        with workspace_lease(cfg.db_path):
            try:
                if cfg.db_path.exists():
                    backup = root / 'backups' / f'pre-start-{time.time_ns()}-{uuid.uuid4().hex[:8]}.db'
                    backup_database(cfg.db_path, backup)
                    print(f'启动前数据库备份: {backup}', flush=True)
                app = WebApp(cfg)
                server.app = app
                app.start_scheduler()
                if background_service:
                    from lodestar.web.background import marker
                    record=marker(root)
                    record.write_text(json.dumps({'instance_id':app.instance_id,'token':app.token,'port':server.server_port,'pid':os.getpid()}),encoding='utf-8')
                    if os.name!='nt':record.chmod(0o600)
                url = f'http://127.0.0.1:{server.server_port}'
                print(f'Lodestar 本地工作空间: {url}',flush=True)
                if open_browser:
                    webbrowser.open(url)
                try:
                    server.serve_forever()
                except KeyboardInterrupt:
                    pass
            finally:
                try:
                    if app is not None:
                        if app.workers:
                            print('正在停止运行；已发出的网络请求可能需等待超时。', flush=True)
                        app.close()
                        if background_service:
                            from lodestar.web.background import marker,_record
                            value=_record(root)
                            if value and value['instance_id']==app.instance_id:marker(root).unlink(missing_ok=True)
                finally:
                    server.server_close()
    finally:
        server.server_close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=8123)
    parser.add_argument('--no-browser',action='store_true')
    parser.add_argument('--data-dir', type=Path, help='独立本地数据目录（默认 workspace/web）')
    args = parser.parse_args()
    serve(args.port,not args.no_browser,data_dir=args.data_dir)
