"""由实际讨论形成的论文笔记；不覆盖个人笔记，不推断掌握程度。"""
from __future__ import annotations

import hashlib
import json
import re
from lodestar.memory import papers

SCHEMA = '''
CREATE TABLE IF NOT EXISTS paper_discussion_notes (
 id INTEGER PRIMARY KEY, paper_id INTEGER NOT NULL REFERENCES library_papers(id),
 item_id TEXT NOT NULL, project_id INTEGER, user_message_id INTEGER NOT NULL,
 assistant_message_id INTEGER NOT NULL, user_digest TEXT NOT NULL, answer_digest TEXT NOT NULL,
 topic TEXT NOT NULL, topics TEXT NOT NULL, note TEXT NOT NULL, user_state TEXT NOT NULL,
 user_quote TEXT NOT NULL, answer_quote TEXT NOT NULL, created_at TEXT NOT NULL,
 topic_root INTEGER, omit_blocks TEXT NOT NULL DEFAULT '[]',
 value_kind TEXT NOT NULL DEFAULT 'legacy', value_quote TEXT NOT NULL DEFAULT '',value_delta TEXT NOT NULL DEFAULT '',
 information_gain TEXT NOT NULL DEFAULT 'legacy',
 UNIQUE(paper_id,assistant_message_id)
);
CREATE INDEX IF NOT EXISTS paper_discussion_order ON paper_discussion_notes(paper_id,assistant_message_id);
'''
STATES = {'discussed':'已讨论', 'questioned':'待厘清', 'self_reported':'用户自述'}
VALUE_KINDS={'mechanism','comparison','finding','boundary','correction','learning_gap'}


def initialize(conn):
    conn.executescript(SCHEMA)
    columns={r[1] for r in conn.execute('PRAGMA table_info(paper_discussion_notes)')}
    for name,definition in {'topic_root':'INTEGER','omit_blocks':"TEXT NOT NULL DEFAULT '[]'",
            'value_kind':"TEXT NOT NULL DEFAULT 'legacy'",'value_quote':"TEXT NOT NULL DEFAULT ''",
            'value_delta':"TEXT NOT NULL DEFAULT ''",'information_gain':"TEXT NOT NULL DEFAULT 'legacy'"}.items():
        if name not in columns:conn.execute(f'ALTER TABLE paper_discussion_notes ADD COLUMN {name} {definition}')
    conn.execute('CREATE INDEX IF NOT EXISTS paper_note_topics ON paper_discussion_notes(paper_id,topic_root)')


def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()



def prepare(ws, item, result, assistant_id):
    """冻结本轮的论文候选与两条原始消息，不在回答完成后读取新会话焦点。"""
    references=result.get('referenced_papers') or []
    if not references and isinstance(result.get('paper_focus'),dict):references=[result['paper_focus']]
    targets=[];seen=set()
    for source in references[:6]:
        if not isinstance(source,dict) or source.get('source_type')!='paper':continue
        try:key,url=papers.identity(source.get('url',''))
        except ValueError:continue
        if key in seen:continue
        seen.add(key)
        state=ws.conn.execute('SELECT s.revision,p.id,s.status FROM library_papers p JOIN paper_study_state s ON s.paper_id=p.id WHERE p.paper_key=?',(key,)).fetchone()
        notebook=catalog(ws,state['id'],item=item,limit=8,truncate=False)['notes'] if state else []
        targets.append({**{k:source[k] for k in ('authors','date','keywords','venue') if k in source},
                        'url':url,'title':str(source.get('title') or key)[:300],
                        'source_type':'paper','study_revision':state[0] if state else 1,'study_status':state['status'] if state else 'inbox','notebook':notebook})
        if len(targets)==3:break
    if not targets:return None
    answer=ws.conn.execute("SELECT * FROM messages WHERE id=? AND conversation_id=? AND role='assistant' AND coalesce(kind,'') NOT IN ('error','cancelled','superseded')",(assistant_id,item['conversation_id'])).fetchone()
    user=ws.conn.execute("SELECT * FROM messages WHERE conversation_id=? AND id<? AND role='user' AND coalesce(kind,'') NOT IN ('error','cancelled','superseded') ORDER BY id DESC LIMIT 1",(item['conversation_id'],assistant_id)).fetchone()
    if not answer or not user or user['id']<=item['context_after']:return None
    return {'papers':targets,'item_id':item['id'],'project_id':item['project_id'],
            'user_message_id':user['id'],'assistant_message_id':answer['id'],
            'user_digest':digest(user['content']),'answer_digest':digest(answer['content'])}


def _current(ws, packet):
    item=ws.conn.execute("SELECT * FROM web_items WHERE id=? AND owner='local'",(packet['item_id'],)).fetchone()
    if not item or item['context_after']>=packet['user_message_id'] or item['project_id']!=packet['project_id']:return None
    user=ws.conn.execute("SELECT * FROM messages WHERE id=? AND conversation_id=? AND role='user' AND coalesce(kind,'') NOT IN ('superseded','error','cancelled')",(packet['user_message_id'],item['conversation_id'])).fetchone()
    answer=ws.conn.execute("SELECT * FROM messages WHERE id=? AND conversation_id=? AND role='assistant' AND coalesce(kind,'') NOT IN ('superseded','error','cancelled')",(packet['assistant_message_id'],item['conversation_id'])).fetchone()
    if not user or not answer or digest(user['content'])!=packet['user_digest'] or digest(answer['content'])!=packet['answer_digest']:return None
    return user,answer


def _body(note,answer):
    from lodestar.agent.exposure import discussion_blocks
    choices=note.get('block_ids')
    blocks=discussion_blocks(answer)
    if not isinstance(choices,list) or not 0<=len(choices)<=80 or any(type(i) is not int or not 0<=i<len(blocks) for i in choices):return None
    choices=list(dict.fromkeys(choices))
    if len(choices)>6:
        quote=note.get('value_quote')
        anchors=[i for i in choices if isinstance(quote,str) and quote[:500] in blocks[i]['text']]
        if not anchors:return None
        choices=anchors[:1]
    text='\n\n'.join(blocks[i]['text'] for i in sorted(set(choices)))
    if text and all(re.fullmatch(r'#{1,6}\s+[^\n]+',blocks[i]['text']) for i in choices):return None
    return text if len(text)<=6000 else None


def _normalized(text):
    return text.replace('\r\n','\n').strip()


def _fingerprint(note):
    return digest(json.dumps({k:note[k] for k in ('topic','user_state','blocks')},ensure_ascii=False,sort_keys=True))


def _combine(blocks, additions, omitted):
    values=[];seen=set()
    for block in [*blocks,*additions]:
        if block['ref'] in omitted:continue
        key=_normalized(block['text'])
        if key and key not in seen:values.append(block);seen.add(key)
    return values


def save_study(ws, packet, updates):
    """根据本轮用户表达更新阅读进度；来源、版本和自评由宿主保护。"""
    from lodestar.web import paper_hub
    current=_current(ws,packet)
    if current is None or not isinstance(updates,list):return []
    user,answer=current
    saved=[];seen=set()
    for update in updates[:3]:
        if not isinstance(update,dict):continue
        ref=update.get('paper_ref')
        if type(ref) is not int or not 0<=ref<len(packet['papers']):continue
        target=packet['papers'][ref];quote=update.get('user_quote');status=update.get('status')
        if ref in seen or status not in {'later','reading','read','archived'}:continue
        if not isinstance(quote,str) or not 2<=len(quote.strip())<=800 or quote not in user['content']:continue
        seen.add(ref)
        paper_id=paper_hub.remember(ws,target,kind='message',ref=answer['id'],item_id=packet['item_id'],
            message_id=answer['id'],project_id=packet['project_id'],label='阅读进度')
        state=ws.conn.execute('SELECT * FROM paper_study_state WHERE paper_id=?',(paper_id,)).fetchone()
        if state['revision']!=target['study_revision']:continue
        changed=state['status']!=status
        if changed:
            paper_hub.update(ws,{'id':paper_id,'revision':state['revision'],'status':status},
                source='discussion:'+str(answer['id']))
        saved.append({'paper_id':paper_id,'status':status,'user_quote':quote,'message_id':answer['id'],'applied':changed})
    return saved


def save(ws, packet, notes, *, preserve_reading=()):
    """只接收获准论文与有界内容；来源摘录由宿主取自冻结的原始消息；重试不重复写，异步记录不覆盖人工修改。"""
    from lodestar.web import paper_hub
    current=_current(ws,packet)
    if current is None or not isinstance(notes,list):return []
    user,answer=current
    targets={papers.identity(p['url'])[0]:p for p in packet['papers']}
    item=ws.conn.execute('SELECT * FROM web_items WHERE id=?',(packet['item_id'],)).fetchone()
    saved=[]
    for note in notes[:3]:
        if not isinstance(note,dict):continue
        ref=note.get('paper_ref')
        if 'paper_ref' in note:
            if type(ref) is not int or not 0<=ref<len(packet['papers']):continue
            target=packet['papers'][ref]
        else:
            try:key,_=papers.identity(note.get('paper_url',''))
            except ValueError:continue
            target=targets.get(key)
        if not target:continue
        limits={'topic':100}
        if any(not isinstance(note.get(k),str) or not note[k].strip() or len(note[k])>v for k,v in limits.items()):continue
        if note.get('user_state') not in STATES:continue
        kind=note.get('value_kind');quote=note.get('value_quote')
        if kind not in VALUE_KINDS or not isinstance(quote,str) or not (2 if kind=='learning_gap' else 8)<=len(quote.strip())<=6000:continue
        quote=quote[:500]
        delta=note.get('value_delta')
        if not isinstance(delta,str) or not 8<=len(delta.strip())<=300:continue
        gain=note.get('information_gain')
        if gain not in {'new_information','learning_state','structured_review'}:continue
        if (kind=='learning_gap')!=(gain=='learning_state'):continue
        state_quote=note.get('state_quote','')
        supported=isinstance(state_quote,str) and state_quote.strip() and state_quote in user['content']
        user_state=note['user_state'] if note['user_state']=='discussed' or supported else 'discussed'
        body=_body(note,answer['content'])
        if body is None:continue
        if kind=='learning_gap':
            if quote not in user['content'] or not supported:continue
        elif not body or quote not in body:continue
        old_id=note.get('existing_topic')
        frozen=next((n for n in target.get('notebook',[]) if type(old_id) is int and n['id']==old_id),None)
        old_paper=ws.conn.execute('SELECT id FROM library_papers WHERE paper_key=?',(papers.identity(target['url'])[0],)).fetchone()
        current_notes=catalog(ws,old_paper[0],item=item,limit=20,truncate=False)['notes'] if old_paper else []
        previous=next((n for n in current_notes if n['id']==old_id),None) if frozen else None
        if old_id is not None and (previous is None or _fingerprint(previous)!=_fingerprint(frozen)):continue
        omitted=note.get('drop_blocks',[])
        allowed={b['ref'] for b in previous['blocks']} if previous else set()
        if not isinstance(omitted,list) or len(omitted)>80 or any(not isinstance(v,str) or v not in allowed for v in omitted):continue
        if gain=='structured_review':
            request=note.get('review_request_quote')
            if not previous or not omitted or not isinstance(request,str) or not 4<=len(request)<=300 or request not in user['content']:continue
            if not re.search(r'^\s*\|.+\|\s*\n\s*\|(?:\s*:?-{3,}:?\s*\|)+',body,re.M):continue
        if kind=='learning_gap' and (not previous or user_state=='discussed' or user_state==previous['user_state'] or body or omitted):continue
        from lodestar.agent.exposure import discussion_blocks
        additions=[{'ref':'new:'+str(b['id']),'text':b['text']} for b in discussion_blocks(body)]
        old_text=_normalized(previous['note'] if previous else '\n'.join(n['note'] for n in current_notes))
        novel=any(_normalized(b['text']) not in old_text for b in additions)
        if kind!='learning_gap' and not novel:continue
        if gain=='new_information' and _normalized(quote) in old_text:continue
        combined=_combine(previous['blocks'] if previous else [],additions,set(omitted))
        if len(combined)>8 or len('\n\n'.join(b['text'] for b in combined))>6000:continue
        if previous is None and any(_normalized(note['topic'])==_normalized(n['topic']) for n in current_notes):continue
        topics=note.get('topics',[])
        if not isinstance(topics,list) or len(topics)>30 or any(not isinstance(t,str) or not 1<=len(t.strip())<=80 for t in topics):continue
        paper_id=paper_hub.remember(ws,target,kind='message',ref=answer['id'],item_id=packet['item_id'],
                                    message_id=answer['id'],project_id=packet['project_id'],label='论文讨论')
        row=ws.conn.execute('''INSERT OR IGNORE INTO paper_discussion_notes
            (paper_id,item_id,project_id,user_message_id,assistant_message_id,user_digest,answer_digest,
             topic,topics,note,user_state,user_quote,answer_quote,created_at,topic_root,omit_blocks,value_kind,value_quote,value_delta,information_gain)
             VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (paper_id,packet['item_id'],packet['project_id'],user['id'],answer['id'],packet['user_digest'],packet['answer_digest'],
             note['topic'].strip(),json.dumps(list(dict.fromkeys(t.strip() for t in topics))[:6],ensure_ascii=False),
             body,user_state,state_quote[:180] if supported and note['user_state']!='discussed' else '',
             body[:800],papers._now(),previous['id'] if previous else None,
             json.dumps(omitted),kind,quote,delta.strip(),gain))
        if row.rowcount!=1:continue
        saved.append({'id':row.lastrowid,'paper_id':paper_id,'topic':note['topic'].strip(),
            'topic_id':previous['id'] if previous else row.lastrowid,'action':'updated' if previous else 'created'})
        state=ws.conn.execute('SELECT * FROM paper_study_state WHERE paper_id=?',(paper_id,)).fetchone()
        if paper_id not in preserve_reading and state['status'] in ('inbox','later') and state['revision']==target['study_revision']:
            paper_hub.update(ws,{'id':paper_id,'revision':state['revision'],'status':'reading'},source='discussion')
    return saved


def catalog(ws, paper_id, *, before=None, item=None, limit=12, truncate=True):
    if type(paper_id) is not int or not 1<=limit<=20 or (before is not None and (type(before) is not int or before<1)):
        raise ValueError('论文笔记范围无效')
    ws.conn.create_function('paper_note_digest',1,digest,deterministic=True)
    joins=''' FROM paper_discussion_notes n JOIN web_items i ON i.id=n.item_id
        JOIN messages u ON u.id=n.user_message_id AND u.conversation_id=i.conversation_id
        JOIN messages a ON a.id=n.assistant_message_id AND a.conversation_id=i.conversation_id '''
    where="""n.paper_id=? AND n.value_kind<>'discarded' AND i.owner='local' AND u.role='user' AND a.role='assistant'
        AND coalesce(u.kind,'') NOT IN ('superseded','error','cancelled')
        AND coalesce(a.kind,'') NOT IN ('superseded','error','cancelled')
        AND n.user_digest=paper_note_digest(u.content) AND n.answer_digest=paper_note_digest(a.content)"""
    args=[paper_id]
    if item is not None:
        where+=' AND u.id>i.context_after AND a.id>i.context_after AND (n.project_id IS NULL OR n.item_id=? OR n.project_id=?)'
        args.extend([item['id'],item['project_id']])
    rows=ws.conn.execute('SELECT n.*,a.created_at AS discussed_at'+joins+' WHERE '+where+' ORDER BY n.assistant_message_id,n.id',args).fetchall()
    from lodestar.agent.exposure import discussion_blocks
    groups={}
    for row in rows:
        root=row['topic_root'] or row['id'];old=groups.get(root)
        additions=[{'ref':str(row['id'])+':'+str(b['id']),'text':b['text']} for b in discussion_blocks(row['note'])]
        blocks=_combine(old['blocks'] if old else [],additions,set(json.loads(row['omit_blocks'])))
        state=row['user_state']
        if old and old['user_state']=='questioned' and state=='discussed':state='questioned'
        user_quote=row['user_quote'] if row['user_state']!='discussed' else ''
        if not user_quote and old and state==old['user_state']:user_quote=old['user_quote']
        sources=[*(old['source_messages'] if old else []),{'item_id':row['item_id'],'message_id':row['assistant_message_id']}]
        topics=list(dict.fromkeys([*json.loads(row['topics']),*(old['topics'] if old else [])]))[:6]
        groups[root]={**dict(row),'id':root,'revision_id':row['id'],'topic_root':root,'topics':topics,
            'blocks':blocks,'note':'\n\n'.join(b['text'] for b in blocks),'user_state':state,
            'user_quote':user_quote,'source_messages':sources,'source_count':len(sources)}
    ordered=sorted(groups.values(),key=lambda n:n['assistant_message_id'],reverse=True)
    total=len(ordered)
    if before is not None:ordered=[n for n in ordered if n['assistant_message_id']<before]
    values=ordered[:limit]
    for value in values:
        value['source_messages']=value['source_messages'][-20:]
        if truncate:value.pop('blocks',None)
        if item is not None and truncate and len(value['note'])>2400:value.update(note=value['note'][:2400],note_truncated=True)
        if item is not None and truncate:
            for field in ('answer_quote','user_digest','answer_digest','value_quote','value_delta','omit_blocks','information_gain'):
                value.pop(field,None)
    return {'notes':values,'total':total,'next_before':values[-1]['assistant_message_id'] if len(ordered)>limit else None,
            'latest_state':values[0]['user_state'] if values else None}
