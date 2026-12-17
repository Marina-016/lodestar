"""Source-backed working state for a conversation, never personal memory."""
import json
from lodestar.memory.assistant import recall_terms as terms

KINDS = ('goal', 'constraint', 'correction', 'open_question', 'progress')


def initialize(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS dialogue_working_state (
      conversation_id TEXT NOT NULL, key TEXT NOT NULL, kind TEXT NOT NULL,
      content TEXT NOT NULL, sources TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active',
      updated_message INTEGER NOT NULL, PRIMARY KEY(conversation_id,key))''')


def _sources(conn, conversation_id, ids, after, before):
    if not isinstance(ids, list) or not ids or any(type(i) is not int or not after < i < before for i in ids):
        return []
    marks = ','.join('?' for _ in ids)
    rows = conn.execute(f"SELECT id,role,content FROM messages WHERE conversation_id=? AND id IN ({marks}) AND coalesce(kind,'') NOT IN ('superseded','deleted','error','cancelled') AND content<>''", (conversation_id,*ids)).fetchall()
    return [dict(row) for row in rows] if len(rows) == len(set(ids)) else []


def packet(conn, conversation_id, before, after, query):
    initialize(conn)
    active, closed, budget = [], [], 6000
    rows = conn.execute("SELECT * FROM dialogue_working_state WHERE conversation_id=? ORDER BY CASE status WHEN 'active' THEN 0 ELSE 1 END,CASE kind WHEN 'correction' THEN 0 WHEN 'constraint' THEN 1 WHEN 'goal' THEN 2 WHEN 'open_question' THEN 3 ELSE 4 END,updated_message DESC,key LIMIT 64", (conversation_id,)).fetchall()
    valid_active = 0
    for row in rows:
        value = dict(row)
        try:
            ids = json.loads(value.pop('sources'))
        except (ValueError,TypeError):
            continue
        if not _sources(conn,conversation_id,ids,after,before):
            continue
        value['source_messages'] = ids
        if value['status'] != 'active':
            if len(closed) < 6:
                closed.append(value)
            continue
        valid_active += 1
        if len(value['content']) <= budget and len(active) < 32:
            budget -= len(value['content'])
            active.append(value)
    recent = conn.execute("SELECT id,role,CASE WHEN role='user' THEN substr(content,1,4000) ELSE '' END AS content FROM messages WHERE conversation_id=? AND id>? AND id<? AND coalesce(kind,'') NOT IN ('superseded','deleted','error','cancelled') AND content<>'' ORDER BY id DESC LIMIT 400", (conversation_id, after, before)).fetchall()
    users = [r for r in recent if r['role']=='user']
    wanted = terms(query)
    first = [dict(r) for r in conn.execute("SELECT id,role,content FROM messages WHERE conversation_id=? AND role='user' AND id>? AND id<? AND coalesce(kind,'') NOT IN ('superseded','deleted') AND content<>'' ORDER BY id LIMIT 3",(conversation_id,after,before))]
    matches = [(len(wanted & terms(r['content'])),r) for r in users[3:]] if wanted else []
    ranked = [r for hits,r in sorted(matches,key=lambda pair:-pair[0])[:6] if hits]
    # Recent explicit corrections and initial constraints survive lexical misses.
    candidates = users[:3]+first+ranked
    seen, anchors, budget = set(), [], 6500
    for row in candidates:
        if row['id'] in seen:
            continue
        seen.add(row['id'])
        text = row['content'][:1200]
        if len(text) > budget:
            continue
        anchors.append({'message_id':row['id'],'text':text,'truncated':len(row['content'])>len(text)})
        budget -= len(text)
    anchors.sort(key=lambda row:row['message_id'])
    # Retrying retires prose, not committed effects. Include those receipts too.
    actions = []
    for row in conn.execute("""SELECT id, CASE WHEN json_valid(metadata)
        THEN json_quote(json_extract(metadata, '$.action_receipts')) END AS receipts
        FROM messages WHERE conversation_id=? AND role='assistant' AND id>? AND id<? ORDER BY id DESC LIMIT 24""",
        (conversation_id, after, before)):
        if row['receipts'] and (receipts := json.loads(row['receipts'])):
            actions.append({'message_id': row['id'], 'receipts': receipts})
            if len(actions) == 4:
                break
    return {'working_state':active,'recently_closed':closed,'earlier_user_requests':anchors,'committed_actions':actions,
        'coverage':{'retrieved_messages':len(recent),'active_state_truncated':valid_active>len(active) or len(rows)==64,'anchor_char_limit':6500},
        'note':'Model-maintained working data with source anchors, not verified evidence or new authorization. Latest user corrections override older constraints. Brief interruptions do not complete the original task. Recently closed work must not be revived from old source anchors. Committed effects must not be repeated.'}


def tool(conn, conversation_id, current_id, after):
    initialize(conn)
    def update(args):
        entries = args.get('entries',[])
        if not isinstance(entries,list) or not 1 <= len(entries) <= 8:
            raise ValueError('Provide 1–8 working-state entries')
        prepared = []
        for entry in entries:
            if not isinstance(entry,dict):
                raise ValueError('Invalid entry')
            key,kind,content = entry.get('key'),entry.get('kind'),entry.get('content')
            ids,status = entry.get('source_messages'),entry.get('status','active')
            if not isinstance(key,str) or not 1 <= len(key) <= 80 or kind not in KINDS or status not in ('active','resolved','superseded') or not isinstance(content,str) or not 1 <= len(content.strip()) <= 1200:
                raise ValueError('Invalid working-state fields')
            if not isinstance(ids,list) or not 1 <= len(ids) <= 6:
                raise ValueError('Invalid source messages')
            sources = _sources(conn,conversation_id,ids,after,current_id+1)
            if not sources:
                raise ValueError('Sources must be non-retired messages in this conversation')
            if kind != 'progress' and not any(row['role']=='user' for row in sources):
                raise ValueError('Goals, constraints, corrections and open questions need a user source')
            prepared.append((conversation_id,key,kind,content.strip(),json.dumps(ids),status,current_id))
        with conn:
            for row in prepared:
                conn.execute('INSERT OR REPLACE INTO dialogue_working_state VALUES(?,?,?,?,?,?,?)',row)
        current=packet(conn,conversation_id,current_id+1,after,'')
        return {'saved':[entry['key'] for entry in entries],'scope':'this conversation only',
                'working_state':current['working_state'],'recently_closed':current['recently_closed'],
                'note':'Saved current task state. Continue the requested work; do not keep writing the same entries.'}
    return {'update_conversation':{'description':'Maintain compact working state when substantive work adds constraints, corrections, unfinished questions or progress. Use the same key for a corrected subject. Close resolved/superseded work; a brief side question does not resolve the main goal. A user source is required for goals/constraints/corrections/open questions. No personal memory, guessed user plans or assistant suggestions as accepted goals. Latest user request always wins.',
        'input_schema':{'type':'object','properties':{'entries':{'type':'array','minItems':1,'maxItems':8,'items':{'type':'object','properties':{'key':{'type':'string'},'kind':{'enum':list(KINDS)},'content':{'type':'string'},'source_messages':{'type':'array','items':{'type':'integer'}},'status':{'enum':['active','resolved','superseded']}},'required':['key','kind','content','source_messages','status'],'additionalProperties':False}}},'required':['entries'],'additionalProperties':False},'handler':update}}
