"""Small host capabilities for model-led task and memory decisions."""
from __future__ import annotations

import hashlib
import json
import time

from lodestar.memory import assistant, learning
from lodestar.web import memory



def _task_transcript(ws, item, run, rows):
    """Link messages to owned runs and disclose bounded transcript coverage."""
    parsed = [(row, json.loads(row['metadata'])) for row in reversed(rows)]
    run_ids = {meta.get('run_id') for _, meta in parsed if isinstance(meta.get('run_id'), str)}
    linked_runs = {}
    if run_ids:
        placeholders = ','.join('?' for _ in run_ids)
        linked_runs = {r['id']: r['status'] for r in ws.conn.execute(
            f'SELECT id,status FROM web_runs WHERE item_id=? AND id IN ({placeholders})',
            [item['id'], *run_ids])}
    messages = []
    budget = 12000
    marker = '\n[Middle of message omitted; only beginning and ending retained]\n'
    for row, meta in parsed:
        original = row['content']
        truncated = len(original) > budget
        content = original
        if truncated:
            remaining = budget-len(marker)
            head = remaining*2//3
            content = original[:head]+marker+original[-(remaining-head):]
        recorded = meta.get('run_id')
        linked = recorded if isinstance(recorded, str) and recorded in linked_runs else None
        messages.append({'id': row['id'], 'role': row['role'], 'kind': row['kind'],
            'run_id': linked, 'run_status': linked_runs.get(linked),
            'run_link': 'current_run' if linked and run and linked == run['id'] else
                        'earlier_run' if linked else 'unlinked',
            'content': content, 'original_content_chars': len(original), 'content_truncated': truncated,
            'content_coverage': 'head_and_tail_excerpt' if truncated else 'complete_message',
            'sources': meta.get('source_details', [])})
    visible = ws.conn.execute('SELECT COUNT(*) FROM messages WHERE conversation_id=? AND id>?',
                              (item['conversation_id'], item['context_after'])).fetchone()[0]
    current = [m for m in messages if m['run_link'] == 'current_run']
    return messages, {'visible_messages': visible, 'returned_messages': len(messages),
        'message_limit': 6, 'messages_truncated': visible > len(messages),
        'content_char_budget_per_message': budget,
        'truncated_message_ids': [m['id'] for m in messages if m['content_truncated']],
        'current_run_message_ids': [m['id'] for m in current],
        'current_run_assistant_message_ids': [m['id'] for m in current if m['role'] == 'assistant'],
        'note': 'Bounded task transcript, not the entire history. Unlinked messages are not assigned to the latest run. '
                'No returned current-run message does not prove no result exists. Terminal status includes failure/cancellation. '
                'Source entries are metadata observed by this task, not delivery of their original bodies to the reader.'}


def assistant_tools(app, item, run_id, message, check_cancel, *, user_authored=True, execution_policy=None, on_progress=None, reference_text=""):
    def definition(description, properties, handler, required=()):
        return {'description': description, 'input_schema': {'type': 'object',
            'properties': properties, 'required': list(required), 'additionalProperties': False},
            'handler': handler}

    def read_memory(args):
        with app.workspace() as ws, ws.conn:
            ws.conn.execute('BEGIN')  # Counts and bounded results share one read snapshot.
            current = app.item(ws, item['id'])
            rows = memory.notes(ws, current, active_only=True)
            visible_notes = len(rows)
            active_learning = ws.conn.execute(
                'SELECT COUNT(*) FROM learning_events WHERE user_id=? AND revoked_at IS NULL',
                (memory.USER,)).fetchone()[0]
            query = args.get('query', '').strip()
            if query:
                wanted = assistant.recall_terms(query)
                rows = [r for r in rows if wanted & assistant.recall_terms(r['content']) or
                        (r['kind']=='reference' and assistant.reference_matches(r,query))]
            matched_notes = len(rows)
            memories = assistant.select_rows(rows, query, budget=12000, limit=30)
            memory_evidence = assistant.reconstruct_context(ws.conn, memories, query, char_budget=3000,
                                                            max_memories=3, item_id=current['id'], after=current['context_after'])
            recall = learning.retrieve(ws.conn, memory.USER, query or None, limit=8 if query else 20)
            learning_packet = learning.model_context(recall['profiles'])
            recalled = learning_packet['profiles']
            return {'memories': memories, 'memory_evidence': memory_evidence, 'learning': recalled,
                    'learning_context': learning_packet['coverage'],
                    'retrieval': {'query': query, 'filter_applied': bool(query),
                        'visible_active_notes': visible_notes, 'user_active_learning_events': active_learning,
                        'matching_memories': matched_notes, 'memories_truncated': len(memories) < matched_notes,
                        'user_active_learning_profiles': recall['active_profiles'],
                        'matching_learning_profiles': recall['matching_profiles'],
                        'learning_profiles_truncated': recall['matching_profiles'] > len(recalled),
                        'filter_fields': {'memories': ['content'], 'learning': ['technology', 'method']},
                        'returned_memories': len(memories), 'returned_learning_profiles': len(recalled),
                        'note': 'Query filters lexically; no matches does not mean no stored records. '
                                'Omit query for a bounded overview. Truncation flags distinguish matched-but-omitted '
                                'records from no matches; an overview is not necessarily the whole profile.'}}

    def manage_paper(args):
        from lodestar.web import paper_clips, paper_hub, paper_notes
        check_cancel()
        with app.lock, app.workspace() as ws, ws.conn:
            current=app.item(ws,item['id'])
            paper_hub.sync(ws)
            def scoped(value):
                notes=[{'title':clip['title'],'note':clip['note'][:1200]} for clip in value.get('clips',[])
                       if clip['status']=='ready' and clip['item_id']==current['id'] and clip['message_id']>current['context_after']][:3]
                return {**value,'clips':notes,'discussions':paper_notes.catalog(ws,value['paper']['id'],item=current,limit=3)}
            if args['action']=='list' and args.get('id') is not None:
                return scoped(paper_hub.detail(ws,args['id']))
            if args['action']=='list':
                return paper_hub.catalog(ws,query=args.get('query',''),status=args.get('status',''))
            if not user_authored:
                raise ValueError('后台研究不能替用户写学习笔记或修改阅读状态和掌握自评')
            if args['action']=='record_note':
                clip=paper_clips.record(ws,current,args)
                result={'id':clip['id'],'paper_id':clip['paper_id'],'status':clip['status'],'title':clip['title']}
                if clip['status']=='ready':
                    link=f"/papers?paper={clip['paper_id']}&clip={clip['id']}"
                    result['url']=link
                    app.record_action(ws,run_id,{'action':'paper_note',**result})
                return result
            if 'note' in args:
                raise ValueError('「我的笔记」由用户在论文页编辑')
            user_message=ws.conn.execute("SELECT id FROM messages WHERE conversation_id=? AND role='user' ORDER BY id DESC LIMIT 1",(current['conversation_id'],)).fetchone()
            if not user_message:
                raise ValueError('修改论文状态需要当前用户消息')
            paper_id=args.get('id')
            if args['action']=='save':
                paper_id=paper_hub.remember(ws,{'url':args.get('url',''),'title':args.get('title',''),'keywords':args.get('keywords',[])},
                    kind='message',ref=user_message['id'],item_id=current['id'],message_id=user_message['id'],project_id=current['project_id'],label='用户收藏')
            value=paper_hub.detail(ws,paper_id)
            changes={k:args[k] for k in ('keywords','status','mastery') if k in args}
            if args['action']=='save':
                changes.pop('keywords',None)  # remember handles creation; existing metadata stays curated.
            if changes:
                update={'id':paper_id,**changes}
                if 'keywords' in changes:
                    update['paper_revision']=args.get('paper_revision',args.get('revision') if not any(k in changes for k in ('status','mastery')) else None)
                if any(k in changes for k in ('status','mastery')):
                    update['study_revision']=(value['paper']['study_revision'] if args['action']=='save' else args.get('study_revision',args.get('revision')))
                try:
                    value=paper_hub.edit(ws,update,source='user_message:'+str(user_message['id']))
                except paper_hub.PaperConflict as conflict:
                    return {'error':'paper_conflict','message':str(conflict),'applied':False,'current':scoped(conflict.current),
                        'recovery':'Use current.paper.paper_revision for keywords and current.paper.study_revision for study fields. Preserve concurrent changes; do not guess or increment version numbers. If the requested values are already present, no write is needed.'}
            elif args['action']=='update':
                raise ValueError('请指定要更新的关键词或学习字段')
            else:
                value={**value,'applied':True}
            app.record_action(ws,run_id,{'action':'manage_paper','id':paper_id,'operation':args['action'],
                'status':value['paper']['study']['status'],'change':'unchanged' if value.get('unchanged') else 'applied',
                'changed_fields':value.get('changed_fields',[])})
            return scoped(value)

    def manage_memory(args):
        if not user_authored and args.get('scope', 'personal') == 'personal':
            raise ValueError('后台研究只保存任务或项目事实，不更新用户个人记忆')
        check_cancel()
        if args['action']=='update' and not args.get('id'):raise ValueError('更新需要已有记忆 ID，请先读取记忆')
        with app.lock, app.workspace() as ws, ws.conn:
            current = app.item(ws, item['id'])
            if not user_authored and args.get('id'):
                previous = ws.conn.execute('SELECT scope FROM assistant_memories WHERE id=? AND user_id=?',
                                           (args['id'], memory.USER)).fetchone()
                if previous and previous['scope'] == 'personal':
                    raise ValueError('后台研究不能修改个人记忆')
            user_message = ws.conn.execute("SELECT id FROM messages WHERE conversation_id=? AND role='user' ORDER BY id DESC LIMIT 1",
                                          (item['conversation_id'],)).fetchone()
            data = {k: v for k, v in args.items() if k != 'action'}
            if args['action'] == 'forget':
                if not args.get('id'):
                    raise ValueError('遗忘需要记忆 ID，请先读取记忆')
                data['status'] = 'deleted'
            duplicate = None
            if args['action'] in ('save','update'):
                rows=memory.notes(ws,current,active_only=True)
                if data.get('id'):
                    duplicate=next((row for row in rows if row['id']==data['id']),None)
                elif isinstance(data.get('content'),str):
                    duplicate=next((row for row in rows if row['scope']==data.get('scope','personal')
                        and row['content']==data['content'].strip()),None)
                    if duplicate:data['id']=duplicate['id']
            unchanged = (duplicate is not None and isinstance(data.get('content',duplicate['content']),str)
                and data.get('content',duplicate['content']).strip()==duplicate['content']
                and all(data[key]==duplicate[key] for key in ('tier','priority','kind','scope') if key in data))
            if unchanged:
                if user_message:
                    ws.conn.execute("INSERT OR IGNORE INTO assistant_memory_sources(memory_id,message_id,relation) VALUES(?,?,'supporting')",
                                    (duplicate['id'],user_message['id']))
                result={'id':duplicate['id'],'revision':duplicate['revision'],'noop':True,
                        'note':'This memory already contains the requested information. No change was needed; this request is satisfied. Do not repeat the same write.'}
            else:
                result = memory.edit(ws, current, data, allow_run=run_id,
                                     source='conversation', source_message_id=user_message['id'] if user_message else None)
            app.record_action(ws, run_id, {'action': 'manage_memory', 'id': result['id'],
                'operation': args['action'],
                'change': 'unchanged' if result.get('noop') else 'deleted' if result.get('deleted') else ('updated' if result.get('context_reset') else 'created'),
                **{k: result[k] for k in ('revision', 'deleted') if k in result}})
            visible, packet = assistant.recall_packet(ws.conn, memory.notes(ws, current, active_only=True), message, dict(current))
            assistant.mark_accessed(ws.conn, visible)
            result['managed_memory'] = packet
            return result

    def list_tasks(args):
        with app.workspace() as ws:
            return {'tasks': [{k: row[k] for k in ('id', 'name', 'status', 'run_status', 'project_id', 'parent_id')}
                              for row in app.task_list(ws) if row['id'] != 'main']}

    def read_task(args):
        wait_seconds = args.get('wait_seconds', 10)
        if type(wait_seconds) is not int or not 0 <= wait_seconds <= 20:
            raise ValueError('wait_seconds must be an integer from 0 to 20')
        started = time.monotonic()
        deadline = started + wait_seconds
        while True:
            check_cancel()
            with app.workspace() as ws, ws.conn:
                # A read transaction keeps the selected run and transcript in one
                # snapshot, even if a new run starts while we assemble the result.
                ws.conn.execute('BEGIN')
                other = app.item(ws, args['id'])
                run = ws.conn.execute('SELECT id,status FROM web_runs WHERE item_id=? ORDER BY rowid DESC LIMIT 1', (other['id'],)).fetchone()
                active = run is not None and run['status'] in ('queued', 'running', 'cancelling')
                if not active or time.monotonic() >= deadline:
                    check_cancel()
                    rows = ws.conn.execute('SELECT id,role,kind,content,metadata FROM messages WHERE conversation_id=? AND id>? ORDER BY id DESC LIMIT 6',
                                            (other['conversation_id'], other['context_after'])).fetchall()
                    check_cancel()
                    messages, transcript = _task_transcript(ws, other, run, rows)
                    outcome = ('not_started' if run is None else 'terminal' if not active
                               else 'snapshot' if wait_seconds == 0 else 'timeout')
                    return {'id': other['id'], 'name': other['name'], 'status': other['status'],
                            'run_id': run['id'] if run else None, 'run_status': run['status'] if run else None,
                            'messages': messages, 'transcript': transcript,
                            'wait': {'requested_seconds': wait_seconds,
                                     'elapsed_seconds': round(max(0, time.monotonic()-started), 3),
                                     'reached_terminal': run is not None and not active,
                                     'outcome': outcome}}
            # Neither app.lock nor a SQLite read transaction is held here.
            check_cancel()
            remaining = deadline - time.monotonic()
            if remaining > 0:
                time.sleep(min(.1, remaining))

    def create_task(args):
        check_cancel()
        quotes = args['constraints']
        if (type(quotes) is not list or len(quotes) > 8 or
                any(type(q) is not str or not q.strip() or len(q) > 500 or q not in message for q in quotes)):
            raise ValueError('约束须为本轮用户消息的原文摘录，不可编造或引用其他对话')
        if args['external_retrieval'] not in ('allowed', 'blocked'):
            raise ValueError('外部检索权限无效')
        with app.workspace() as ws:
            source = ws.conn.execute("SELECT id FROM messages WHERE conversation_id=? AND role='user' ORDER BY id DESC LIMIT 1",
                                     (item['conversation_id'],)).fetchone()
        policy = {'external_retrieval': 'blocked' if (execution_policy or {}).get('external_retrieval') == 'blocked'
                  else args['external_retrieval'], 'constraints': quotes,
                  'parent_run_id': run_id, 'source_message_id': source['id'] if source else None}
        key = run_id + ':' + hashlib.sha256(json.dumps(args, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        project = args.get('project_id', item['project_id'])
        task_id = app.create(args['name'], project, parent_id=item['id'], dispatch_key=key)
        with app.workspace() as ws:
            child = app.item(ws, task_id)
        receipt = {'action': 'create_task', 'id': task_id, 'name': child['name']}
        try:
            if not child['settings'] or child['settings'] == '{}':
                app.update(task_id, {'settings': json.loads(item['settings'])})
            check_cancel()
            instruction = args['instruction']
            if quotes:
                instruction += '\n\nUser constraints (verbatim from the current delegation request):\n' + json.dumps(quotes, ensure_ascii=False)
            child_run = app.submit(task_id, instruction, key, background=True, policy=policy)
        except Exception:
            with app.lock, app.workspace() as ws, ws.conn:
                app.record_action(ws, run_id, {**receipt, 'status': 'created_not_submitted'})
            raise
        with app.lock, app.workspace() as ws, ws.conn:
            app.record_action(ws, run_id, {**receipt, 'run_id': child_run, 'status': 'submitted',
                                        'external_retrieval': policy['external_retrieval']})
        return {'id': task_id, 'run_id': child_run, 'name': child['name'], 'status': 'submitted', 'policy': policy,
                'note': 'Task runs separately. Its output is research material, not evidence of user mastery. Use read_task to retrieve its result.'}

    def record_learning(args):
        check_cancel()
        action = args.get('action', 'record')
        with app.lock, app.workspace() as ws:
            row = ws.conn.execute("SELECT id FROM messages WHERE conversation_id=? AND role='user' ORDER BY id DESC LIMIT 1", (item['conversation_id'],)).fetchone()
            if row is None:
                raise ValueError('缺少用户消息证据')
            if action == 'record':
                if not args.get('technology') or not args.get('event') or 'id' in args:
                    raise ValueError('新增需要 technology 和 event；纠正或撤销请指定 action 和已有证据 ID')
                result = learning.record(ws.conn, user_id=memory.USER, technology=args['technology'],
                    method=args.get('method', ''), event=args['event'], actor='user',
                    evidence=json.dumps({'message_id': row['id'], 'content': message}, ensure_ascii=False))
                with ws.conn:
                    app.record_action(ws, run_id, {'action': 'record_learning', 'evidence_id': result['evidence_id'], 'event': args['event']})
                return result
            if action not in ('correct', 'revoke') or type(args.get('id')) is not int or args['id'] < 1:
                raise ValueError('纠正或撤销需要 action 和已有证据 ID，请先读取学习记忆')
            if action == 'revoke' and any(k in args for k in ('technology', 'method', 'event')):
                raise ValueError('撤销只需要证据 ID')
            if action == 'correct' and 'event' in args and args['event'] not in ('discussed', 'attempted', 'self_report'):
                raise ValueError('纠正的 event 无效；纠正结果始终保存为自评')
            # A schema-valid redundant event does not control the replacement:
            # edit_learning attaches the user message and always uses self_report.
            data = {k: v for k, v in args.items() if k in ('action', 'id', 'technology', 'method')}
            data['evidence'] = message
            with ws.conn:
                result = memory.edit_learning(ws, data, allow_run=run_id, source_message_id=row['id'])
                app.record_action(ws, run_id, {'action': 'record_learning', 'operation': action,
                    'id': args['id'], **{k: result[k] for k in ('evidence_id', 'event', 'revoked') if k in result}})
            current = app.item(ws, item['id'])
            learning_packet = learning.model_context(learning.profile(ws.conn, memory.USER, limit=20))
            result['learning'] = learning_packet['profiles']
            result['learning_context'] = learning_packet['coverage']
            result['managed_memory'] = assistant.prompt_rows(assistant.select_rows(memory.notes(ws, current, active_only=True), message))
            return result

    def search_history(args):
        from lodestar.web.history import search
        check_cancel()
        with app.workspace() as ws,ws.conn:
            current=app.item(ws,item['id'])
            return search(ws,args['query'],model_item=current)

    tools = {
        'search_history': definition('Search literal text in non-retired prior messages of this task, or tasks bound to its current project. Returns original message links and bounded excerpts. Historical assistant text is not verified evidence. No result does not prove no history exists.',
            {'query':{'type':'string','minLength':1,'maxLength':200}},search_history,['query']),
        'read_memory': definition('Read visible active personal/project/task facts and your user\'s learning evidence. query is an optional lexical filter; omit it for a bounded overview. Counts cover this space\'s visible notes, the current user\'s events and distinct technology/method profiles. Match counts and truncation flags disclose omitted records. Long evidence may be returned as an explicit omitted-text reference. Empty filtered results do not imply empty memory.',
                                 {'query': {'type': 'string'}}, read_memory),
        'manage_paper': definition('List saved papers or save/update a paper on explicit user request. When asked to record or fill in a paper learning note (学习记录、补上笔记), use record_note with the paper id, a short title, the Markdown note, and message_id plus a verbatim selection from the current chat. Use search_history to find the source message and quote. Only status=ready confirms a saved note; use its returned URL. A learning note is an in-app record. Do not substitute a generated file or a reading status update. The personal notebook is edited directly by the user. list with id reads bounded discussion notes and organized selections for the current scope; consult them when continuing that paper. Check original evidence before treating these notes as established paper findings. Paper backlogs such as later learning belong here with status=later, never in manage_memory. Read status and mastery are independent. Change mastery only for explicit user self-assessment, never from assistant explanation or background reading. List first. Keywords are paper metadata: update keywords with paper_revision. Status and mastery use study_revision. Never guess or increment versions. A conflict returns current values and versions. Reapply only still-authorized fields. Identical updates are no-ops. Legacy revision aliases paper_revision for keyword-only updates, study_revision for study updates; mixed edits need both explicit versions. Save requires a real paper URL and title. Do not invent URLs. Existing papers keep curated metadata.',
            {'action':{'type':'string','enum':['list','save','update','record_note']},'id':{'type':'integer'},'revision':{'type':'integer'},'paper_revision':{'type':'integer','minimum':1},'study_revision':{'type':'integer','minimum':1},
             'query':{'type':'string','maxLength':200},'title':{'type':'string','maxLength':300},'url':{'type':'string','maxLength':2000},
             'message_id':{'type':'integer','minimum':1},'selection':{'type':'string','maxLength':4000},
             'note':{'type':'string','maxLength':6000,'description':'Use short Markdown sections, lists for key points, tables for comparisons and fenced mermaid flowcharts for supported multi-step processes. Preserve evidence and conditions.'},
             'keywords':{'type':'array','items':{'type':'string','minLength':1,'maxLength':80},'maxItems':30},
             'status':{'type':'string','enum':['inbox','later','reading','read','archived']},
             'mastery':{'type':'string','enum':['unknown','aware','understand','explain','apply']}},manage_paper,['action']),
        'manage_memory': definition('Paper collections, reading backlogs and later-learning requests belong in manage_paper, not personal memory. Proactively save enduring preferences, explicit personal facts and confirmed project decisions stated by the user; their direct statement is confirmation, without requiring the words remember this or another approval. Skip one-turn requests, guesses and generic knowledge. Read visible memory and update the existing ID for the same subject; preserve unrelated facts. action=update requires an existing id and edits that record in place. Use action=forget only when the user explicitly requests erasure; never forget then save to implement a correction. tier=session expires into a durable P0/P1 note or archives P2 after one inactive day; durable is for cross-session facts. P0 is a core preference/fact, P1 is a reference that becomes stale after 90 days, P2 is a temporary conclusion that becomes stale after 30 days and archives after 180 days. Use only user-provided facts or confirmed project decisions. Never store technology definitions, infer mastery, or turn background reading into user exposure. scope defaults to personal; project requires a bound project; task keeps a local note. Read existing IDs before modifying them.',
            {'action': {'type': 'string', 'enum': ['save', 'update', 'forget']}, 'id': {'type': 'string'},
             'content': {'type': 'string', 'maxLength': 2000},
             'scope': {'type': 'string', 'enum': ['personal', 'project', 'task']},
             'tier': {'type': 'string', 'enum': ['session', 'durable']},
             'priority': {'type': 'string', 'enum': ['P0', 'P1', 'P2']},
             'kind': {'type': 'string', 'enum': ['preference', 'fact', 'claim', 'reference', 'note']}}, manage_memory, ['action']),
        'list_tasks': definition('List task names and current execution states without loading their transcripts.', {}, list_tasks),
        'read_task': definition('Read a selected task\'s recent results and source metadata when relevant to the user request. If active, wait up to wait_seconds (default 10, maximum 20) without another model call; 0 returns immediately. The wait outcome and run state are host observations, not a promise of completion. A timeout does not cancel the task. Message run links, kind and truncation are disclosed; source metadata does not mean you read the original bodies. Old context retired by memory corrections is excluded.',
                                {'id': {'type': 'string'},
                                 'wait_seconds': {'type': 'integer', 'minimum': 0, 'maximum': 20}}, read_task, ['id']),
    }
    if user_authored:
        tools['record_learning'] = definition('Record, correct or revoke the current user\'s technology/method learning evidence. action defaults to record and requires technology and event. For correct/revoke, read_memory first to find the evidence id. Corrections always become self_report; an optional discussed/attempted/self_report event is ignored and never upgrades mastery. Revoke accepts only action and id. The host attaches the actual user message and retires stale context after edits. Never record an assistant answer or research assignment as user learning.',
            {'action': {'type': 'string', 'enum': ['record', 'correct', 'revoke']},
             'id': {'type': 'integer', 'minimum': 1},
             'technology': {'type': 'string', 'minLength': 1, 'maxLength': 200},
             'method': {'type': 'string', 'maxLength': 300, 'description': 'The method identity explicitly named or described by the user, separately from technology. Never append learning depth, exposure, mastery or practice status to this name; those belong to the user evidence. For correct, omit method to keep the existing identity unless the user explicitly renames the method. Do not invent a method when unspecified.'},
             'event': {'type': 'string', 'enum': ['discussed', 'attempted', 'self_report']}},
            record_learning)
    if item['id'] == 'main':
        tools['create_task'] = definition('Dispatch separate research work only when the user asks. Give a self-contained instruction preserving relevant term meanings, not just topic names. constraints must quote all applicable constraints verbatim from the CURRENT user message; [] if none. Set external_retrieval=blocked if search/network is prohibited; the host enforces it for this child run. Do not omit constraints to enable tools. Only instruction and selected quotes reach the child, not parent history. Personal and bound project memory are shared. Project ID defaults to the current project. Submission is not completion; read_task returns progress/results.',
            {'name': {'type': 'string', 'minLength': 1, 'maxLength': 80},
             'instruction': {'type': 'string', 'minLength': 1, 'maxLength': 14000},
             'constraints': {'type': 'array', 'items': {'type': 'string', 'minLength': 1, 'maxLength': 500}, 'maxItems': 8},
             'external_retrieval': {'type': 'string', 'enum': ['allowed', 'blocked']},
             'project_id': {'type': 'integer', 'minimum': 1}}, create_task, ['name', 'instruction', 'constraints', 'external_retrieval'])
    from lodestar.web import local_tools
    tools.update(local_tools.tools(app,item,run_id,check_cancel,definition,user_authored=user_authored,
        execution_policy=execution_policy,on_progress=on_progress,reference_text=reference_text))
    from lodestar.web import agenda, tool_effects
    tools.update(agenda.tools(app,item,run_id,check_cancel,definition,user_authored=user_authored))
    tools['manage_schedule']['reconcile_answer'] = agenda.reconcile_answer
    return tool_effects.guard(app,item,tools)
