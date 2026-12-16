"""Local paper index: shared reading state, explicit self assessment and source links."""
from __future__ import annotations
from datetime import date, datetime, timezone
import json
import re
from lodestar.memory import papers

SCHEMA = """
CREATE TABLE IF NOT EXISTS study_snapshots (
 paper_id INTEGER NOT NULL REFERENCES library_papers(id) ON DELETE CASCADE,
 version INTEGER NOT NULL, digest TEXT NOT NULL, packet TEXT NOT NULL,
 report TEXT, fetched_at TEXT NOT NULL, PRIMARY KEY(paper_id,version)
);

CREATE TABLE IF NOT EXISTS paper_favorites (
 paper_id INTEGER PRIMARY KEY REFERENCES library_papers(id) ON DELETE CASCADE,
 saved_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS paper_study_state (
 paper_id INTEGER PRIMARY KEY REFERENCES library_papers(id),
 status TEXT NOT NULL DEFAULT 'inbox', mastery TEXT NOT NULL DEFAULT 'unknown',
 note TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL DEFAULT 1, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS paper_origins (
 paper_id INTEGER NOT NULL REFERENCES library_papers(id), kind TEXT NOT NULL, ref TEXT NOT NULL,
 item_id TEXT, message_id INTEGER, project_id INTEGER, label TEXT NOT NULL DEFAULT '',
 PRIMARY KEY(paper_id,kind,ref)
);
CREATE TABLE IF NOT EXISTS paper_study_changes (
 id INTEGER PRIMARY KEY, paper_id INTEGER NOT NULL, revision INTEGER NOT NULL,
 status TEXT NOT NULL, mastery TEXT NOT NULL, note TEXT NOT NULL, source TEXT NOT NULL,
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS paper_index_messages (message_id INTEGER PRIMARY KEY, fingerprint TEXT NOT NULL);
"""
MASTERY = {'unknown','aware','understand','explain','apply'}
PERSONAL_NOTE_LIMIT = 20000
EXCERPT_LIMIT = 4000
URL = re.compile(r'https://(?:arxiv\.org/(?:abs|pdf)/\d{4}\.\d{4,5}(?:v\d+)?(?:\.pdf)?|doi\.org/[^\s<>\[\]）)"\']+)', re.I)

def initialize(ws):
    ws.conn.executescript(SCHEMA)
    from lodestar.web import paper_notes
    paper_notes.initialize(ws.conn)
    from lodestar.web import paper_clips
    paper_clips.initialize(ws.conn)

def ensure_state(conn, paper_id):
    old = conn.execute('SELECT status FROM library_paper_projects WHERE paper_id=? ORDER BY updated_at DESC LIMIT 1',(paper_id,)).fetchone()
    conn.execute('INSERT OR IGNORE INTO paper_study_state(paper_id,status,updated_at) VALUES(?,?,?)',
                 (paper_id, old['status'] if old else 'inbox', papers._now()))

def remember(ws, source, *, kind, ref, item_id=None, message_id=None, project_id=None, label=''):
    conn=ws.conn
    key,url=papers.identity(source.get('url',''))
    row=conn.execute('SELECT * FROM library_papers WHERE paper_key=?',(key,)).fetchone()
    title=str(source.get('title') or key).strip()[:300]
    keywords=papers._values(source.get('keywords',[]),'关键词',30,80)
    if row:
        paper_id=row['id']
        # Later citations can carry metadata even if the title was already known.
        fields={}
        placeholders={key.casefold(),url.casefold()}
        if row['title'].casefold() in placeholders and title.casefold() not in placeholders:
            fields['title']=title
        if not json.loads(row['authors']) and source.get('authors'):
            fields['authors']=json.dumps(papers._values(source['authors'],'作者',40,120),ensure_ascii=False)
        if not json.loads(row['keywords']) and keywords:
            fields['keywords']=json.dumps(keywords,ensure_ascii=False)
        year=papers._year(source.get('date'))
        if row['published_year'] is None and year:
            fields['published_year']=year
        if fields:
            assignments=', '.join(f'{name}=?' for name in fields)
            conn.execute(f'UPDATE library_papers SET {assignments},revision=revision+1,updated_at=? WHERE id=?',
                (*fields.values(),papers._now(),paper_id))
    else:
        paper_id=papers.save(conn,{'url':url,'title':title,'authors':source.get('authors',[]),
            'keywords':keywords,'published_year':papers._year(source.get('date'))})['paper']['id']
    ensure_state(conn,paper_id)
    conn.execute('INSERT OR IGNORE INTO paper_origins(paper_id,kind,ref,item_id,message_id,project_id,label) VALUES(?,?,?,?,?,?,?)',
        (paper_id,kind,str(ref),item_id,message_id,project_id,label[:300]))
    if project_id is not None:
        now=papers._now()
        conn.execute('INSERT OR IGNORE INTO library_paper_projects(paper_id,project_id,created_at,updated_at) VALUES(?,?,?,?)',(paper_id,project_id,now,now))
    return paper_id

def sync(ws):
    """Index actual saved evidence/citations, without downloads, model calls or mastery inference."""
    from hashlib import sha256
    conn=ws.conn
    # Source removal/revocation must also remove its visible learning association.
    conn.execute("DELETE FROM paper_origins WHERE kind='learning' AND ref NOT IN (SELECT cast(id AS TEXT) FROM learning_events WHERE user_id='web:local' AND revoked_at IS NULL)")
    for r in conn.execute("SELECT * FROM learning_events WHERE user_id='web:local' AND revoked_at IS NULL AND paper_url<>''").fetchall():
        try:
            remember(ws,{'url':r['paper_url']},kind='learning',ref=r['id'],label=r['technology'])
        except ValueError:
            continue
    for r in conn.execute('SELECT * FROM paper_recommendations').fetchall():
        try:
            remember(ws,json.loads(r['source']),kind='recommendation',ref=r['id'],project_id=r['project_id'],label='项目推荐')
        except (ValueError,TypeError):
            continue
    conn.execute("DELETE FROM paper_origins WHERE kind='message' AND NOT EXISTS (SELECT 1 FROM messages m JOIN web_items i ON i.conversation_id=m.conversation_id WHERE cast(m.id AS TEXT)=paper_origins.ref AND i.owner='local' AND coalesce(m.kind,'') NOT IN ('superseded','error','cancelled'))")
    rows=conn.execute("SELECT m.*,i.id AS item_id,i.project_id FROM messages m JOIN web_items i ON i.conversation_id=m.conversation_id WHERE i.owner='local' AND m.role IN ('user','assistant') AND coalesce(m.kind,'') NOT IN ('superseded','error','cancelled')").fetchall()
    for r in rows:
        fingerprint=sha256((r['content']+str(r['metadata'])).encode()).hexdigest()
        indexed=conn.execute('SELECT fingerprint FROM paper_index_messages WHERE message_id=?',(r['id'],)).fetchone()
        if indexed and indexed[0]==fingerprint:
            continue
        conn.execute("DELETE FROM paper_origins WHERE kind='message' AND ref=?",(str(r['id']),))
        plain=re.sub(r'```.*?```','',r['content'],flags=re.S)
        try:
            meta=json.loads(r['metadata'] or '{}')
        except ValueError:
            meta={}
        sources=meta.get('source_details',[])
        sources=sources if isinstance(sources,list) else []
        known={}
        for s in sources:
            if not isinstance(s,dict) or not isinstance(s.get('url'),str): continue
            title=s.get('title','')
            name=title.split(':',1)[0].strip() if isinstance(title,str) else ''
            if s['url'] in plain or (len(name)>=4 and name.casefold() in plain.casefold()):
                try:
                    key,_=papers.identity(s['url'])
                    if key.startswith(('arxiv:','doi:')) or s.get('source_type')=='paper': known[key]=s
                except ValueError: pass
        for url in URL.findall(plain):
            url=url.rstrip('.,;。；')
            try:
                key,_=papers.identity(url)
                label=re.search(r'\[([^]\n]{2,300})\]\('+re.escape(url)+r'\)',plain)
                known.setdefault(key,{'url':url,**({'title':label[1]} if label else {})})
            except ValueError: pass
        for s in known.values():
            try:
                remember(ws,s,kind='message',ref=r['id'],item_id=r['item_id'],message_id=r['id'],project_id=r['project_id'],label='对话提及')
            except (ValueError,TypeError): pass
        conn.execute('INSERT OR REPLACE INTO paper_index_messages VALUES(?,?)',(r['id'],fingerprint))
    for r in conn.execute('SELECT id FROM library_papers').fetchall(): ensure_state(conn,r['id'])

def evidence(conn,paper_id):
    return [dict(r) for r in conn.execute("""SELECT e.*, m.created_at AS participant_at FROM paper_origins o
        JOIN learning_events e ON cast(e.id AS TEXT)=o.ref LEFT JOIN messages m ON m.id=o.message_id
        WHERE o.paper_id=? AND o.kind='learning' AND e.user_id='web:local' AND e.revoked_at IS NULL
        AND (o.message_id IS NULL OR EXISTS (SELECT 1 FROM messages m JOIN web_items i ON i.conversation_id=m.conversation_id
            WHERE m.id=o.message_id AND i.id=o.item_id AND i.owner='local' AND m.role='user'
            AND coalesce(m.kind,'') NOT IN ('superseded','error','cancelled')))
        ORDER BY e.id DESC""",(paper_id,))]

def _day(value):
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:[T ].+)?',value):
        return ''
    try:
        return date.fromisoformat(value[:10]).isoformat()
    except ValueError:
        return ''


def _publication(conn, paper):
    dates={'published':set(), 'preprint':set()}
    rows=conn.execute("""SELECT m.metadata FROM paper_origins o JOIN messages m ON m.id=o.message_id
        JOIN web_items i ON i.id=o.item_id AND i.conversation_id=m.conversation_id
        WHERE o.paper_id=? AND o.kind='message' AND i.owner='local'
          AND coalesce(m.kind,'') NOT IN ('superseded','error','cancelled')
        UNION ALL
        SELECT json_object('source_details',json_array(json(r.source))) FROM paper_origins o
        JOIN paper_recommendations r ON CAST(r.id AS TEXT)=o.ref
        WHERE o.paper_id=? AND o.kind='recommendation' AND json_valid(r.source)""",(paper['id'],paper['id']))
    for row in rows:
        try:
            metadata=json.loads(row[0] or '{}')
        except ValueError:
            continue
        if not isinstance(metadata,dict):
            continue
        for field in ('source_details','referenced_papers'):
            sources=metadata.get(field)
            if not isinstance(sources,list):
                continue
            for source in sources:
                if not isinstance(source,dict):
                    continue
                try:
                    key,_=papers.identity(source.get('url',''))
                except ValueError:
                    continue
                if key!=paper['paper_key']:
                    continue
                published=_day(source.get('publication_date')) if source.get('is_published') is True else ''
                if not published and key.startswith('doi:') and source.get('is_published') is True:
                    published=_day(source.get('date'))
                if published:
                    dates['published'].add(published)
                if key.startswith('arxiv:') and (preprint:=_day(source.get('date'))):
                    dates['preprint'].add(preprint)
    for kind, values in dates.items():
        if len(values)==1:
            return {'date':next(iter(values)), 'kind':kind}
    year=paper.get('published_year')
    return {'date':str(year), 'kind':'year'} if year else None


def _study_time(value):
    if not isinstance(value,str):
        return None
    try:
        parsed=datetime.fromisoformat(value)
    except ValueError:
        return None
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def _study_date(ws, paper_id, observations, discussions=None):
    conn=ws.conn
    values=[r['participant_at'] or r['created_at'] for r in observations if r['actor']=='user']
    saved=conn.execute('SELECT max(created_at) FROM paper_note_clips WHERE paper_id=?',(paper_id,)).fetchone()[0]
    if saved:values.append(saved)
    if discussions is None and conn.execute("""SELECT 1 FROM paper_discussion_notes
            WHERE paper_id=? AND value_kind<>'discarded' LIMIT 1""",(paper_id,)).fetchone():
        from lodestar.web import paper_notes
        discussions=paper_notes.catalog(ws,paper_id,limit=1)
    if discussions:
        values.extend(n['discussed_at'] for n in discussions['notes'])

    previous=('inbox','unknown')
    changes=conn.execute("""SELECT status,mastery,source,created_at FROM paper_study_changes
        WHERE paper_id=? ORDER BY revision,id""",(paper_id,))
    for status, mastery, source, when in changes:
        changed=(status,mastery)!=previous
        previous=(status,mastery)
        if source=='saved_excerpt':
            values.append(when)
        if not changed or status not in ('reading','read'):
            continue
        if source=='user':
            values.append(when)
        match=re.fullmatch(r'(reviewed_discussion|user_message|discussion):(\d+)',source)
        if match:
            role='assistant' if match[1]=='discussion' else 'user'
            message=conn.execute("""SELECT m.created_at FROM messages m JOIN web_items i
                    ON i.conversation_id=m.conversation_id AND i.owner='local'
                WHERE m.id=? AND m.role=? AND coalesce(m.kind,'') NOT IN ('superseded','error','cancelled')""",
                (int(match[2]),role)).fetchone()
            if message:
                values.append(message[0])
    latest=max((value for raw in values if (value:=_study_time(raw)) is not None),default=None)
    return latest.isoformat() if latest else None


def _dated(ws,paper,observations=None,discussions=None):
    paper['publication']=_publication(ws.conn,paper)
    paper['studied_at']=_study_date(ws,paper['id'],evidence(ws.conn,paper['id']) if observations is None else observations,
                                  discussions)
    return paper


def _assessment(conn, state, evidence_level, rows):
    mastery=state['mastery']
    if mastery!='unknown':
        label={'aware':'已了解','understand':'能理解','explain':'能讲清','apply':'能应用'}[mastery]
        return {'kind':'self_report','label':f'自评 · {label}'}
    if evidence_level!='unknown':
        label={'can_explain':'有讲解表现','can_implement':'有实现表现','can_apply':'有应用表现'}[evidence_level]
        return {'kind':'demonstrated','label':f'{label} · 有学习依据'}
    if any(r['actor']=='user' and r['event']=='self_report' for r in rows):
        return {'kind':'reported_progress','label':'有学习自述 · 整体掌握待验证'}
    status=state['status']
    if status=='read':
        return {'kind':'read','label':'已读 · 掌握待验证'}
    if status=='reading' or any(r['actor']=='user' for r in rows):
        return {'kind':'in_progress','label':'已开始学习 · 掌握待验证'}
    if conn.execute('SELECT 1 FROM paper_note_clips WHERE paper_id=? LIMIT 1',(state['paper_id'],)).fetchone() or (
            state['note'] and conn.execute("SELECT 1 FROM paper_study_changes WHERE paper_id=? AND source='saved_excerpt' LIMIT 1",
                                          (state['paper_id'],)).fetchone()):
        return {'kind':'in_progress','label':'有学习摘录 · 掌握待验证'}
    if status in ('later','archived') and conn.execute(
            "SELECT 1 FROM paper_study_changes WHERE paper_id=? AND status IN ('reading','read') LIMIT 1",
            (state['paper_id'],)).fetchone():
        return {'kind':'in_progress','label':'有学习记录 · 掌握待验证'}
    if status=='later':
        return {'kind':'not_started','label':'待学 · 尚无学习记录'}
    if status=='archived':
        return {'kind':'not_started','label':'已归档 · 尚无学习记录'}
    return {'kind':'not_started','label':'尚无学习记录'}

def enrich(conn,paper):
    paper=dict(paper)
    state=conn.execute('SELECT * FROM paper_study_state WHERE paper_id=?',(paper['id'],)).fetchone()
    paper['study']=dict(state) if state else None
    paper['paper_revision']=paper['revision']
    paper['study_revision']=state['revision'] if state else None
    rows=evidence(conn,paper['id'])
    paper['recorded_keywords']=list(paper.get('keywords',[]))
    paper['evidence_count']=len(rows)
    levels={'demonstrated_explanation':1,'demonstrated_implementation':2,'demonstrated_application':3}
    paper['evidence_mastery']=['unknown','can_explain','can_implement','can_apply'][
        max((levels.get(r['event'],0) for r in rows if r['actor']=='user'),default=0)]
    paper['assessment']=_assessment(conn,state,paper['evidence_mastery'],rows) if state else None
    return paper

def detail(ws,paper_id,project_id=None,*,topic_id=None):
    value=papers.detail(ws.conn,paper_id,project_id)
    value['paper']=enrich(ws.conn,value['paper'])
    value['paper']['favorite']=bool(ws.conn.execute(
        'SELECT 1 FROM paper_favorites WHERE paper_id=?',(paper_id,)).fetchone())
    observations=evidence(ws.conn,paper_id)
    value['evidence']=observations[:40]
    value['origins']=[dict(r) for r in ws.conn.execute('SELECT * FROM paper_origins WHERE paper_id=? ORDER BY message_id DESC LIMIT 40',(paper_id,))]
    from lodestar.web import paper_clips, paper_notes
    value['clips']=paper_clips.catalog(ws.conn,paper_id)
    value['discussions']=paper_notes.catalog(ws,paper_id)
    if topic_id and not any(note['id']==topic_id for note in value['discussions']['notes']):
        matches=paper_notes.catalog(ws,paper_id,topic_id=topic_id,limit=1)['notes']
        value['discussions']['notes']+=matches
    _dated(ws,value['paper'],observations,value['discussions'])
    return value

def set_favorite(ws, data):
    paper_id, saved = data.get('id'), data.get('favorite')
    if type(paper_id) is not int or type(saved) is not bool:
        raise ValueError('收藏参数无效')
    if not ws.conn.execute('SELECT 1 FROM library_papers WHERE id=?', (paper_id,)).fetchone():
        raise LookupError('找不到论文')
    if saved:
        ws.conn.execute('INSERT OR IGNORE INTO paper_favorites VALUES (?,?)',
                        (paper_id, datetime.now(timezone.utc).isoformat()))
    else:
        ws.conn.execute('DELETE FROM paper_favorites WHERE paper_id=?', (paper_id,))
    return {'id':paper_id, 'favorite':saved}


def catalog(ws,*,query='',status='',mastery='',project_id=None,page=1,learned_only=False,sort='',questioned=False,view=''):
    if view not in ('','all','favorites','notes','reading','study','discover'):
        raise ValueError('未知论文视图')
    if not isinstance(query,str) or len(query)>200 or status not in {'',*papers.STATUSES} or mastery not in {'',*MASTERY} or sort not in ('','study','publication') or type(page) is not int or not 1<=page<=100000:
        raise ValueError('论文筛选条件无效')
    from lodestar.web import paper_notes
    # Narrow the candidate list before computing evidence and dates.
    clauses, args = [], []
    if project_id:
        clauses.append('p.id IN (SELECT paper_id FROM library_paper_projects WHERE project_id=?)')
        args.append(int(project_id))
    if view=='favorites':
        clauses.append('p.id IN (SELECT paper_id FROM paper_favorites)')
    if view=='notes':
        clauses.append("""(s.note<>'' OR p.id IN (SELECT paper_id FROM paper_note_clips WHERE status='ready')
            OR p.id IN (SELECT paper_id FROM paper_discussion_notes WHERE value_kind<>'discarded'))""")
    if view=='reading':
        clauses.append("s.status='reading'")
    for field,value in [('status',status),('mastery',mastery)]:
        if value:
            clauses.append('s.'+field+'=?')
            args.append(value)
    sql='SELECT p.* FROM library_papers p LEFT JOIN paper_study_state s ON s.paper_id=p.id'
    if clauses:
        sql+=' WHERE '+' AND '.join(clauses)
    rows=[]
    needle=query.strip().casefold()
    # Finish the cursor before note lookups register their SQLite digest function.
    candidates=ws.conn.execute(sql+' ORDER BY p.updated_at DESC,p.id DESC',args).fetchall()
    for r in candidates:
        p=papers._row(r)
        if needle and needle not in ' '.join([p['title'],*p['authors'],*p['keywords']]).casefold(): continue
        p=enrich(ws.conn,p)
        learned=bool(p['assessment'] and p['assessment']['kind']!='not_started')
        if (learned_only or view=='study') and not learned: continue
        if view=='discover' and (learned or p['study'] and p['study']['status']=='archived'): continue
        if view=='notes' and not (p['study'] or {}).get('note'):
            clip=ws.conn.execute("SELECT 1 FROM paper_note_clips WHERE paper_id=? AND status='ready' LIMIT 1",(p['id'],)).fetchone()
            if not clip and not paper_notes.catalog(ws,p['id'],limit=1)['notes']: continue
        if questioned:
            notes=paper_notes.catalog(ws,p['id'],limit=1,user_state='questioned')['notes']
            if not notes: continue
            p['questioned_topic']={key:notes[0][key] for key in ('id','topic')}
        rows.append(p)
    if sort:
        for paper in rows:
            _dated(ws,paper)
        rows.sort(key=lambda p: (p['publication'] or {}).get('date','') if sort=='publication' else p['studied_at'] or '',
                  reverse=True)
    visible=rows[(page-1)*40:page*40]
    if not sort:
        for paper in visible:
            _dated(ws,paper)
    return {'papers':visible,'total':len(rows),'page':page}

def excerpt_choices(ws,query=''):
    if not isinstance(query,str) or len(query)>200:
        raise ValueError('搜索内容太长')
    terms=query.casefold().split()
    rows=ws.conn.execute('SELECT id,title,authors,keywords FROM library_papers ORDER BY updated_at DESC,id DESC')
    choices=[]
    for row in rows:
        searchable=' '.join((row['title'],row['authors'],row['keywords'])).casefold()
        if all(term in searchable for term in terms):
            choices.append({'paper_id':row['id'],'title':row['title']})
            if len(choices)>=24:break
    return choices


def _excerpt_targets(ws,row,item):
    meta=json.loads(row['metadata'] or '{}')
    targets={}
    references=meta.get('referenced_papers')
    if references is None:
        references=[meta.get('paper_focus')]
    for source in references[:12] if isinstance(references,list) else []:
        if not isinstance(source,dict) or source.get('source_type')!='paper':continue
        try:key,url=papers.identity(source.get('url',''))
        except ValueError:continue
        found=ws.conn.execute('SELECT id,title FROM library_papers WHERE paper_key=?',(key,)).fetchone()
        targets[key]={'paper_id':found['id'],'url':url,'title':found['title']} if found else {
            'url':url,'title':str(source.get('title') or key)[:300]}
    if targets:return list(targets.values())
    return [dict(p) for p in ws.conn.execute('''SELECT DISTINCT p.id AS paper_id,p.title FROM library_papers p
        JOIN paper_origins o ON o.paper_id=p.id WHERE o.item_id=? AND o.message_id=? AND o.kind IN ('message','discussion')
        ORDER BY p.id LIMIT 12''',(item['id'],row['id']))]


def resolve_excerpt(ws,item,data):
    selection,message_id=data.get('selection'),data.get('message_id')
    if not isinstance(selection,str) or not selection.strip() or len(selection.strip())>EXCERPT_LIMIT:
        raise ValueError(f'请选择 1 至 {EXCERPT_LIMIT} 字的内容')
    if type(message_id) is not int:
        raise ValueError('请从已保存的回答里选择文字')
    row=ws.conn.execute("""SELECT id,metadata FROM messages WHERE id=? AND conversation_id=?
        AND role='assistant' AND coalesce(kind,'')<>'superseded'""",(message_id,item['conversation_id'])).fetchone()
    if not row:raise LookupError('找不到这条回答，请重新选择')
    paper_id,url=data.get('paper_id'),data.get('url')
    if paper_id is None:
        targets=_excerpt_targets(ws,row,item)
        target=next((p for p in targets if p.get('url')==url),None) if url else targets[0] if len(targets)==1 else None
        if url and not target:raise ValueError('请选择对应的论文')
        if target is None:
            return {'choices':targets or excerpt_choices(ws)}
        paper_id=target.get('paper_id')
        if paper_id is None:
            paper_id=remember(ws,target,kind='message',ref=message_id,item_id=item['id'],message_id=message_id,
                              project_id=item['project_id'],label='对话提及')
    if type(paper_id) is not int:
        raise ValueError('请选择对应的论文')
    paper=ws.conn.execute('SELECT title FROM library_papers WHERE id=?',(paper_id,)).fetchone()
    if not paper:raise LookupError('找不到这篇论文')
    ensure_state(ws.conn,paper_id)
    return {'paper_id':paper_id,'title':paper['title']}


def update(ws,data,*,source='user'):
    paper_id=data.get('id')
    if type(paper_id) is not int or not ws.conn.execute('SELECT 1 FROM library_papers WHERE id=?',(paper_id,)).fetchone(): raise ValueError('找不到论文')
    ensure_state(ws.conn,paper_id)
    old=dict(ws.conn.execute('SELECT * FROM paper_study_state WHERE paper_id=?',(paper_id,)).fetchone())
    if data.get('revision')!=old['revision']: raise ValueError('论文学习状态已更新，请刷新后保存')
    status=data.get('status',old['status']); mastery=data.get('mastery',old['mastery']); note=data.get('note',old['note'])
    if status not in papers.STATUSES or mastery not in MASTERY or not isinstance(note,str) or len(note)>PERSONAL_NOTE_LIMIT: raise ValueError('阅读状态、掌握自评或笔记无效')
    now=papers._now();revision=old['revision']+1
    ws.conn.execute('UPDATE paper_study_state SET status=?,mastery=?,note=?,revision=?,updated_at=? WHERE paper_id=?',(status,mastery,note.strip(),revision,now,paper_id))
    ws.conn.execute('INSERT INTO paper_study_changes(paper_id,revision,status,mastery,note,source,created_at) VALUES(?,?,?,?,?,?,?)',(paper_id,revision,status,mastery,note.strip(),source,now))
    return detail(ws,paper_id)


class PaperConflict(ValueError):
    def __init__(self,message,current):
        super().__init__(message)
        self.current=current

def edit(ws,data,*,source='user'):
    """Atomically edit metadata and/or study state with independent versions."""
    paper_id=data.get('id')
    if type(paper_id) is not int:raise ValueError('论文 ID 无效')
    current=detail(ws,paper_id);paper=current['paper'];state=paper['study']
    if 'note' in data:raise ValueError('「我的笔记」由用户在论文页编辑')
    requested={k:data[k] for k in ('status','mastery') if k in data}
    has_keywords='keywords' in data
    if not requested and not has_keywords:raise ValueError('请指定要更新的关键词或学习字段')
    keywords=papers._values(data['keywords'],'关键词',30,80) if has_keywords else paper['recorded_keywords']
    if 'status' in requested and requested['status'] not in papers.STATUSES:raise ValueError('阅读状态无效')
    if 'mastery' in requested and requested['mastery'] not in MASTERY:raise ValueError('掌握自评无效')
    if has_keywords and type(data.get('paper_revision')) is not int:raise ValueError('关键词更新需要 paper_revision，请先 list')
    if requested and type(data.get('study_revision')) is not int:raise ValueError('学习状态更新需要 study_revision，请先 list')
    metadata_changed=has_keywords and keywords!=paper['recorded_keywords']
    study_changed=any(value!=state[key] for key,value in requested.items())
    if not metadata_changed and not study_changed:return {**current,'applied':False,'unchanged':True}
    if metadata_changed and data['paper_revision']!=paper['paper_revision']:
        raise PaperConflict('论文资料版本已更新，请根据当前值重新判断需要修改的字段',current)
    if study_changed and data['study_revision']!=paper['study_revision']:
        raise PaperConflict('论文学习状态版本已更新，请根据当前值重新判断需要修改的字段',current)
    ws.conn.execute('SAVEPOINT paper_tool_edit')
    try:
        changed=[]
        if metadata_changed:
            row=ws.conn.execute('UPDATE library_papers SET keywords=?,revision=revision+1,updated_at=? WHERE id=? AND revision=?',
                (json.dumps(keywords,ensure_ascii=False),papers._now(),paper_id,data['paper_revision']))
            if row.rowcount!=1:raise PaperConflict('论文资料已被其他操作修改',detail(ws,paper_id))
            changed.append('keywords')
        if study_changed:
            update(ws,{'id':paper_id,'revision':data['study_revision'],**requested},source=source)
            changed.extend(key for key,value in requested.items() if value!=state[key])
        value=detail(ws,paper_id)
    except Exception:
        ws.conn.execute('ROLLBACK TO SAVEPOINT paper_tool_edit');ws.conn.execute('RELEASE SAVEPOINT paper_tool_edit')
        raise
    ws.conn.execute('RELEASE SAVEPOINT paper_tool_edit')
    return {**value,'applied':True,'unchanged':False,'changed_fields':changed}
