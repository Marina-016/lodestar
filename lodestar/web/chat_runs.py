"""Foreground reply execution and optional exposure audit, with one owned lifecycle."""
import json
import time
import threading

from lodestar.llm import LLMClient, LLMError
from lodestar.memory import repo
from lodestar.web import memory, model_health

def execute(app, run_id, item, cfg, message, reference_text, signal, background=False,
            retry_user_message_id=None):
    started_at = time.time()
    clock_start = time.monotonic()
    timing = {'first_text_ms': None, 'phases': []}
    starting_message_id = 0
    def check_cancel():
        if signal.is_set():
            raise LLMError('Run cancelled by user', code='cancelled', role='conversation')

    with app.workspace(cfg) as ws:
        llm = None
        try:
            with app.lock, ws.conn:
                row = ws.conn.execute('SELECT status,policy,retry_user_message_id,continue_message_id FROM web_runs WHERE id=?', (run_id,)).fetchone()
                if row['status'] not in ('queued','cancelling'):
                    return
                starting_message_id = ws.conn.execute('SELECT coalesce(MAX(id),0) FROM messages WHERE conversation_id=?',
                    (item['conversation_id'],)).fetchone()[0]
                ws.conn.execute("UPDATE web_runs SET status='running' WHERE id=? AND status='queued'", (run_id,))
            policy = json.loads(row['policy'])
            retry_user_message_id = row['retry_user_message_id']
            continue_message_id = row['continue_message_id']
            # A queued cancellation still records its input and stopped answer,
            # but never constructs a provider client or starts inference.
            llm = None if signal.is_set() else app.llm_factory(cfg)
            if isinstance(llm, LLMClient):
                llm.cancel_signal = signal
                if cfg.llm_thinking or cfg.llm_thinking_mode == 'default':
                    def deliver_thinking(chunk):
                        if not signal.is_set() and timing['first_text_ms'] is None:
                            app.append_thinking(run_id, chunk)
                    llm.on_reasoning = deliver_thinking
            from lodestar.memory.assistant import mark_accessed, recall_packet
            from lodestar.web.tools import assistant_tools
            with ws.conn:
                recall_query = message + '\n' + reference_text
                note_rows, notes = recall_packet(ws.conn, memory.notes(ws, item, active_only=True), recall_query, dict(item))
                mark_accessed(ws.conn, note_rows)
            def deliver(text):
                check_cancel()
                if text.strip() and timing['first_text_ms'] is None:
                    timing['first_text_ms'] = round((time.monotonic()-clock_start)*1000)
                    app.clear_thinking(run_id)
                app.event(ws,run_id,'text',text)

            def progress(action):
                check_cancel()
                if len(timing['phases']) < 64:
                    timing['phases'].append({'action':action,'elapsed_ms':round((time.monotonic()-clock_start)*1000)})
                app.event(ws,run_id,'progress',action)
            from lodestar.web import agenda
            plans = agenda.context(ws)
            agent = app.agent_factory(ws,llm)
            if continue_message_id is not None:
                from lodestar.agent.continuation import continue_turn
                result = continue_turn(agent,item['conversation_id'],continue_message_id,
                    user_agenda=plans,user_id=app.user(item['id']),on_text=deliver,on_progress=progress,check_cancel=check_cancel,run_id=run_id)
            else:
                result = agent.turn(item['conversation_id'],message,
                user_id=app.user(item['id']), memory_notes=notes, user_agenda=plans, check_cancel=check_cancel,
                reference_text=reference_text,
                history_after=item['context_after'], track_exposure=False,
                execution_policy=policy,
                reuse_user_message_id=retry_user_message_id,
                assistant_tools=assistant_tools(app, item, run_id, message, check_cancel, reference_text=reference_text, user_authored=not background, execution_policy=policy, on_progress=progress),
                on_text=deliver, on_progress=progress)
            timing['response_ms'] = round((time.monotonic()-clock_start)*1000)
            result['timing'] = timing
            scope = {'item_id': item['id'], 'project_id': item['project_id'], 'user_id': app.user(),
                     'history_after': item['context_after'], 'background': background, 'execution_policy': policy,
                     'retry_user_message_id': retry_user_message_id,
                     'memory': [{'id': r['id'], 'scope': r['scope'], 'revision': r['revision']} for r in note_rows]}
            result['web_context'] = scope
            result['action_receipts'] = app.action_receipts(ws, run_id)
            with app.lock, ws.conn:
                model_health.observe(ws.conn, cfg, result, llm, started_at)
            last = ws.conn.execute("SELECT id,metadata FROM messages WHERE conversation_id=? AND role='assistant' AND coalesce(kind,'')<>'superseded' ORDER BY id DESC LIMIT 1", (item['conversation_id'],)).fetchone()
            # Capture the evidence before releasing the foreground slot. A
            # subsequent turn can replace session evidence while this worker
            # records learning in the background.
            exposure_sources = []
            discussion = None
            if (continue_message_id is None and not background and result.get('status') not in ('error', 'cancelled')
                    and result.get('route_reason') != 'resolved paper link'):
                session = ws.conn.execute('SELECT evidence FROM agent_sessions WHERE conversation_id=?',
                                          (item['conversation_id'],)).fetchone()
                exposure_sources = [s for s in json.loads(session['evidence'])
                                    if s.get('source_type') == 'paper' and s.get('content')] if session else []
                if last:
                    from lodestar.web import paper_notes
                    from lodestar.agent.paper_recommendations import notebook_declined
                    already_saved = any(r.get('action') == 'paper_note' and r.get('status') == 'ready'
                                        for r in result['action_receipts'])
                    if not already_saved and not notebook_declined(message):
                        discussion = paper_notes.prepare(ws, item, result, last['id'])
                if 'paper_activity' in result:
                    from lodestar.agent.paper_recommendations import paper_key
                    allowed = {paper_key(p['url']) for p in discussion['papers']} if discussion else set()
                    exposure_sources = [s for s in exposure_sources if paper_key(s['url']) in allowed]
            if exposure_sources:
                result['learning_exposure_status'] = 'pending'
            if discussion:
                result['paper_notes_status'] = 'pending'
            if last:
                previous = json.loads(last['metadata'])
                if continue_message_id is not None:
                    result['action_receipts'] = previous.get('action_receipts', []) + result['action_receipts']
                run_ids = list(dict.fromkeys([*previous.get('run_ids', []), previous.get('run_id'), run_id]))
                metadata = {**previous, 'web_context': scope, 'run_id': run_id, 'run_ids': [r for r in run_ids if r],
                            'action_receipts': result['action_receipts'], 'timing':timing,
                            **({'learning_exposure_status': 'pending'} if exposure_sources else {}),
                            **({'paper_notes_status': 'pending'} if discussion else {})}
                with ws.conn:
                    ws.conn.execute('UPDATE messages SET metadata=? WHERE id=?', (json.dumps(metadata,ensure_ascii=False),last['id']))
                    if discussion:
                        ws.conn.execute('INSERT OR REPLACE INTO paper_notebook_audits VALUES(?,?,?,?)',
                            (last['id'],run_id,json.dumps(discussion,ensure_ascii=False),
                             json.dumps([{'url':s['url'],'source_type':'paper','read_depth':s.get('read_depth'),
                                          'content':s['content'][:6000]} for s in exposure_sources],ensure_ascii=False)))
            with app.lock, ws.conn:
                status = 'error' if result.get('status') == 'error' else 'completed'
                if signal.is_set() or result.get('status') == 'cancelled':
                    status = 'cancelled'
                ws.conn.execute("UPDATE web_runs SET status=?, result=? WHERE id=? AND status IN ('running','cancelling')",
                    (status,json.dumps(result,ensure_ascii=False),run_id))
                app.clear_thinking(run_id)
            # The reply is now complete and the next user turn is allowed.
            # Keep ownership of this worker/client until the optional audit
            # finishes, without keeping the conversation in 'running'.
            if status == 'completed' and (exposure_sources or discussion) and last:
                app._record_reply_exposure(ws, llm, item, run_id, last['id'],
                                            message, result['answer'], exposure_sources, signal,
                                            **({'discussion': discussion} if discussion else {}))
        except Exception:
            # Provider bodies and credentials must never become browser diagnostics.
            with app.lock, ws.conn:
                active = ws.conn.execute('SELECT status FROM web_runs WHERE id=?', (run_id,)).fetchone()
                # Optional work after completion must not retire a delivered reply.
                if active and active['status'] in ('queued', 'running', 'cancelling'):
                    status = 'cancelled' if signal.is_set() else 'error'
                    timing['response_ms'] = round((time.monotonic()-clock_start)*1000)
                    failure = _persist_failed_reply(app, ws, run_id, item, cfg, message, reference_text,
                                                    status, starting_message_id, timing)
                    ws.conn.execute("UPDATE web_runs SET status=?,result=? WHERE id=? AND status IN ('queued','running','cancelling')",
                        (status,json.dumps(failure,ensure_ascii=False),run_id))
        finally:
            try:
                from lodestar.web.background import notify
                with ws.conn:
                    terminal=ws.conn.execute('SELECT status FROM web_runs WHERE id=?',(run_id,)).fetchone()
                    if terminal and terminal[0] not in ('queued','running','cancelling'):
                        notify(ws.conn,'run:'+run_id,'task',item['id'],terminal[0])
            finally:
                with app.lock:
                    app.cancel_signals.pop(run_id, None)
                    app.clear_thinking(run_id)
                if llm is not None:
                    llm.close()


def _persist_failed_reply(app, ws, run_id, item, cfg, message, reference_text, status, starting_message_id, timing):
    """Keep committed prose or received events without exposing exception bodies."""
    from lodestar.agent.continuation import answer_text
    from lodestar.chat_settings import snapshot
    run = ws.conn.execute('SELECT continue_message_id,retry_user_message_id FROM web_runs WHERE id=?', (run_id,)).fetchone()
    last = ws.conn.execute("SELECT * FROM messages WHERE conversation_id=? AND coalesce(kind,'')<>'superseded' ORDER BY id DESC LIMIT 1",
                           (item['conversation_id'],)).fetchone()
    chunks = [json.loads(row[0]) for row in ws.conn.execute(
        "SELECT data FROM web_events WHERE run_id=? AND kind='text' ORDER BY id", (run_id,))]
    partial = ''.join(chunk for chunk in chunks if isinstance(chunk, str))
    continuation = run['continue_message_id'] is not None
    owned_reply = last and last['role'] == 'assistant' and (
        last['id'] == run['continue_message_id'] if continuation else last['id'] > starting_message_id)
    metadata = json.loads(last['metadata'] or '{}') if owned_reply else {}
    if owned_reply:
        # A committed answer already includes its streamed chunks. An uncommitted
        # continuation needs the original prefix followed by this run's events.
        committed = not continuation or run_id in (metadata.get('last_continue_run_id'), metadata.get('run_id'))
        partial = answer_text(dict(last)) + ('' if committed else partial)
    receipts = app.action_receipts(ws, run_id)
    if continuation:
        receipts = list({json.dumps(r, sort_keys=True, ensure_ascii=False): r
                         for r in metadata.get('action_receipts', []) + receipts}.values())
    notice = '本轮已停止，运行记录已保留。' if status == 'cancelled' else '本轮未完成，记录已保留。请检查本地服务配置后重试。'
    diagnostic = {'code': 'cancelled' if status == 'cancelled' else 'internal_error'}
    answer = partial + '\n\n' + notice if partial else notice
    metadata.update(run_id=run_id, status=status, partial_answer=partial, model_error=diagnostic,
        error_message=notice, action_receipts=receipts, timing=timing, model_configuration=snapshot(cfg),
        run_ids=list(dict.fromkeys(r for r in [*metadata.get('run_ids', []), metadata.get('run_id'), run_id] if r)))
    if continuation:
        metadata['last_continue_run_id'] = run_id
    if owned_reply:
        ws.conn.execute('UPDATE messages SET content=?,kind=?,metadata=? WHERE id=?',
            (answer, status, json.dumps(metadata, ensure_ascii=False), last['id']))
    elif not continuation:
        if not last or last['role'] != 'user' or (last['id'] <= starting_message_id and run['retry_user_message_id'] is None):
            repo.add_message(ws.conn, item['conversation_id'], 'user', message,
                             metadata={'reference_text': reference_text} if reference_text else {})
        repo.add_message(ws.conn, item['conversation_id'], 'assistant', answer, kind=status, metadata=metadata)
    return {'status': status, 'answer': answer, 'partial_answer': partial, 'model_error': diagnostic,
            'error_message': notice, 'action_receipts': receipts, 'timing': timing}


def _store_audit(ws, run_id, message_id, outcome):
    row=ws.conn.execute('SELECT metadata,kind FROM messages WHERE id=?',(message_id,)).fetchone()
    if not row or row['kind'] in ('superseded','cancelled','error'):
        return
    metadata=json.loads(row['metadata'])
    if metadata.get('run_id')!=run_id:
        return
    run=ws.conn.execute('SELECT result FROM web_runs WHERE id=?',(run_id,)).fetchone()
    if not run:
        return
    result=json.loads(run['result'])
    if result.get('source_removed'):
        return
    ws.conn.execute('UPDATE messages SET metadata=? WHERE id=?',
                    (json.dumps({**metadata,**outcome},ensure_ascii=False),message_id))
    ws.conn.execute('UPDATE web_runs SET result=? WHERE id=?',
                    (json.dumps({**result,**outcome},ensure_ascii=False),run_id))
    if outcome.get('paper_notes_status') in ('recorded','no_relevant_notes'):
        ws.conn.execute('DELETE FROM paper_notebook_audits WHERE message_id=?',(message_id,))


def _record_reply_exposure(app, ws, llm, item, run_id, message_id, goal, answer, sources, signal, *, discussion=None, retry=False):
    """Commit paper writes and their receipt together. A retry never regenerates the answer."""
    from lodestar.agent.exposure import record_exposure
    from lodestar.web import paper_notes
    outcome={}
    def save_notebook(value):
        with app.lock, ws.conn:
            if app.closing or signal.is_set():
                return
            reading=paper_notes.save_study(ws,discussion,value['study_updates'])
            notes=paper_notes.save(ws,discussion,value['notes'],
                preserve_reading={r['paper_id'] for r in reading},sources=sources)
            progress={'paper_reading_updates':reading,'paper_notes':notes,
                      'paper_notes_status':'recorded' if notes or any(r['applied'] for r in reading) else 'no_relevant_notes'}
            _store_audit(ws,run_id,message_id,progress)
        outcome.update(progress)
    try:
        if app.closing or signal.is_set():
            state='cancelled'
        else:
            task=ws.conn.execute('SELECT task_id FROM agent_sessions WHERE conversation_id=?',
                                 (item['conversation_id'],)).fetchone()
            exposure=record_exposure(ws,llm,task['task_id'] if task else None,
                app.user(item['id']),answer,sources,goal=goal,
                **({'discussion_papers':discussion['papers'],'on_notebook':save_notebook} if discussion else {}),
                **({'record_items':False} if retry else {}))
            state='recorded' if exposure else 'no_supported_methods'
            if not retry:
                outcome['learning_exposure']=exposure
    except Exception as error:
        state='error'
        if not retry:
            outcome['learning_exposure_error']=type(error).__name__
    if not retry:
        outcome['learning_exposure_status']=state
    if discussion and 'paper_notes_status' not in outcome:
        outcome['paper_notes_status']='cancelled' if app.closing or signal.is_set() else 'error'
    try:
        with app.lock, ws.conn:
            _store_audit(ws,run_id,message_id,outcome)
    except Exception:
        pass  # An audit cannot fail or replace an already delivered reply.


def notebook_status(app, ws, item, ids):
    visible={}
    for message_id in ids:
        if message_id<=item['context_after']:
            continue
        row=ws.conn.execute("""SELECT metadata FROM messages WHERE id=? AND conversation_id=?
            AND role='assistant' AND coalesce(kind,'') NOT IN ('superseded','error','cancelled')""",
            (message_id,item['conversation_id'])).fetchone()
        if not row:
            continue
        metadata=json.loads(row['metadata'])
        state=metadata.get('paper_notes_status')
        if not state:
            continue
        run=metadata.get('run_id')
        if state=='pending' and run not in app.workers and 'notebook:'+str(run) not in app.workers:
            state='error'
        visible[str(message_id)]={'paper_notes_status':state,
            'paper_notes':metadata.get('paper_notes',[]),'paper_reading_updates':metadata.get('paper_reading_updates',[])}
    return visible


def retry_notebook(app, item_id, message_id):
    from lodestar.web import paper_notes
    from lodestar.web.server import Conflict
    if type(message_id) is not int or message_id<1:
        raise ValueError('消息编号无效')
    with app.lock,app.workspace() as ws,ws.conn:
        if app.closing:
            raise Conflict('服务正在关闭')
        item=app.item(ws,item_id)
        result=notebook_status(app,ws,item,[message_id]).get(str(message_id))
        if not result or result['paper_notes_status']=='no_relevant_notes':
            raise LookupError('此轮没有可重新整理的学习记录')
        if result['paper_notes_status'] not in ('error','cancelled'):
            return result
        row=ws.conn.execute('SELECT content,metadata FROM messages WHERE id=?',(message_id,)).fetchone()
        metadata=json.loads(row['metadata'])
        run_id=metadata.get('run_id')
        run=ws.conn.execute("SELECT result FROM web_runs WHERE id=? AND item_id=? AND status='completed'",
                            (run_id,item_id)).fetchone()
        if not run:
            raise Conflict('这条回答的运行记录已失效')
        cfg=app.config_for(item)
        if cfg.model_calls_disabled and cfg.llm_mode!='mock':
            raise Conflict('模型调用已暂停')
        if model_health.view(ws.conn,cfg,[cfg.model])['current_blocked']:
            raise Conflict('当前模型暂不可用，请先检查模型设置')
        frozen=ws.conn.execute('SELECT * FROM paper_notebook_audits WHERE message_id=? AND run_id=?',(message_id,run_id)).fetchone()
        if frozen:
            packet=json.loads(frozen['packet'])
            sources=json.loads(frozen['sources'])
        else:
            # Older failed audits have no frozen reading versions or excerpts.
            packet=paper_notes.prepare(ws,item,json.loads(run['result']),message_id)
            sources=[]
            if packet:
                for paper in packet['papers']:
                    paper['study_revision']=-1
        pair=paper_notes._current(ws,packet) if packet else None
        if not pair:
            raise Conflict('原始问题或回答已变更，无法重新整理')
        user,answer=pair
        key='notebook:'+run_id
        signal=threading.Event()
        def work():
            llm=None
            try:
                with app.workspace(cfg) as owned:
                    try:
                        if signal.is_set() or app.closing:
                            raise Conflict('服务正在关闭')
                        llm=app.llm_factory(cfg)
                        if isinstance(llm,LLMClient):
                            llm.cancel_signal=signal
                        _record_reply_exposure(app,owned,llm,item,run_id,message_id,user['content'],
                                               answer['content'],sources,signal,discussion=packet,retry=True)
                    except Exception:
                        with app.lock, owned.conn:
                            _store_audit(owned,run_id,message_id,{'paper_notes_status':'error'})
            finally:
                with app.lock:
                    app.workers.pop(key,None)
                    app.cancel_signals.pop(key,None)
                if llm is not None:
                    llm.close()
        pending={'paper_notes_status':'pending','paper_notes':[],'paper_reading_updates':[]}
        _store_audit(ws,run_id,message_id,pending)
        ws.conn.commit()  # The worker must see the pending transition before reading.
        worker=threading.Thread(target=work,daemon=True)
        app.workers[key]=worker
        app.cancel_signals[key]=signal
        try:
            worker.start()
        except RuntimeError:
            app.workers.pop(key,None)
            app.cancel_signals.pop(key,None)
            _store_audit(ws,run_id,message_id,{'paper_notes_status':'error'})
            return {'paper_notes_status':'error'}
        return pending
