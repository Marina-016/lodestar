"""Deduplicate committed effects only within the same original user turn/retry."""
import functools
import hashlib
import json

SCHEMA = '''CREATE TABLE IF NOT EXISTS web_tool_effects (
 conversation_id TEXT NOT NULL, user_message_id INTEGER NOT NULL, tool TEXT NOT NULL,
 signature TEXT NOT NULL, result TEXT NOT NULL,
 PRIMARY KEY(conversation_id,user_message_id,tool,signature))'''
MUTATIONS = {'optimize_code','create_task','create_artifact','write_file','edit_file','remove_file','run_local_command','manage_schedule'}
RESULT_KEYS = {'id','name','format','kind','path','size','digest','applied','change_id','download_url','preview_url',
               'status','exit_code','title','revision','starts_at','ends_at','unchanged','run_id','submitted','external_retrieval'}


def guard(app, item, tools):
    for name in MUTATIONS & tools.keys():
        original = tools[name]['handler']
        @functools.wraps(original)
        def execute(args, original=original, name=name):
            if name == 'manage_schedule' and args.get('action') == 'list':
                return original(args)
            signature = hashlib.sha256(json.dumps(args, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
            # The same conversation is serialized by WebApp. No raw content,
            # command text or forgotten memory is retained in this ledger.
            with app.workspace() as ws, ws.conn:
                source = ws.conn.execute("SELECT id FROM messages WHERE conversation_id=? AND role='user' ORDER BY id DESC LIMIT 1", (item['conversation_id'],)).fetchone()
                if source:
                    row = ws.conn.execute('SELECT result FROM web_tool_effects WHERE conversation_id=? AND user_message_id=? AND tool=? AND signature=?',
                        (item['conversation_id'], source['id'], name, signature)).fetchone()
                    if row:
                        previous=json.loads(row['result'])
                        if previous.get('_pending'):
                            return {'error':'An earlier identical action was started but its completion is uncertain. No action was repeated. Inspect the existing file, task or command receipt before deciding what remains.', 'error_type':'effect_uncertain', 'reused_pending_effect':True}
                        return {**previous, 'reused_committed_effect':True,
                                'note':'This exact action already committed for this user turn. It was not executed again. Inspect its current state if needed.'}
                    ws.conn.execute('INSERT INTO web_tool_effects VALUES(?,?,?,?,?)',
                        (item['conversation_id'],source['id'],name,signature,json.dumps({'_pending':True})))
            # Persist the reservation before touching a file/command/task. A
            # process interruption cannot turn an uncertain effect into a replay.
            result = original(args)
            if source and not result.get('error'):
                safe = {k:v for k,v in result.items() if k in RESULT_KEYS}
                with app.workspace() as ws, ws.conn:
                    ws.conn.execute('UPDATE web_tool_effects SET result=? WHERE conversation_id=? AND user_message_id=? AND tool=? AND signature=?',
                        (json.dumps(safe,ensure_ascii=False),item['conversation_id'],source['id'],name,signature))
            return result
        tools[name]['handler'] = execute
    return tools
