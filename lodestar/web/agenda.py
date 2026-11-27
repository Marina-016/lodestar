"""A lightweight personal calendar, shared by its widget and model context."""
import re
import uuid
from datetime import datetime, timedelta, timezone
from lodestar.web.memory import MemoryBusy

from lodestar.time_context import TZ
SCHEMA = '''CREATE TABLE IF NOT EXISTS user_agenda (
 id TEXT PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL,
 starts_at TEXT, ends_at TEXT, status TEXT NOT NULL DEFAULT 'open',
 note TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL DEFAULT 1,
 source_item TEXT, source_message INTEGER, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
 CREATE INDEX IF NOT EXISTS user_agenda_date ON user_agenda(status,starts_at);'''


def initialize(ws):
    ws.conn.executescript(SCHEMA)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def _date(value):
    if value in (None, ''):
        return None
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError('日期格式无效')
    try:
        if len(value) == 10:
            return datetime.strptime(value, '%Y-%m-%d').date().isoformat()
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=TZ)
        return parsed.astimezone(TZ).isoformat(timespec='minutes')
    except (ValueError, OverflowError):
        raise ValueError('请使用 YYYY-MM-DD 或带时间的 ISO 日期') from None


def _order(value):
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=TZ) if parsed.tzinfo is None else parsed


def get(ws, entry_id):
    row = ws.conn.execute('SELECT * FROM user_agenda WHERE id=?', (entry_id,)).fetchone()
    if row is None:
        raise LookupError('找不到这条日程')
    return dict(row)


def save(ws, data, *, source_item=None, source_message=None):
    if not isinstance(data, dict):
        raise ValueError('日程格式无效')
    if data.get('id') and (not isinstance(data['id'], str) or len(data['id']) > 40):
        raise ValueError('日程标识无效')
    old = get(ws, data['id']) if data.get('id') else None
    if old and (type(data.get('revision')) is not int or data['revision'] != old['revision']):
        raise MemoryBusy('这条日程已更新，请重新读取后修改')
    def field(key, default):
        return data[key] if key in data else old[key] if old else default
    title, note = field('title', ''), field('note', '')
    status = field('status', 'open')
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 200:
        raise ValueError('请输入 1–200 字的日程名称')
    if not isinstance(note, str) or len(note) > 2000:
        raise ValueError('备注不能超过 2000 字')
    # Historical todo rows remain in the database. The current writer creates
    # dated calendar events only; no destructive migration or completion queue.
    if data.get('kind', 'event') != 'event' or status not in ('open', 'cancelled'):
        raise ValueError('请记录日程；不需要待办类型或完成状态')
    start, end = _date(field('starts_at', None)), _date(field('ends_at', None))
    if not start:
        raise ValueError('请选择日程日期；具体时间可以留空')
    if end and ((len(start) == 10) != (len(end) == 10) or _order(end) < _order(start)):
        raise ValueError('结束时间不能早于开始时间，且需要相同的日期精度')
    values = (title.strip(), 'event', start, end, status, note.strip())
    if old and values == tuple(old[k] for k in ('title', 'kind', 'starts_at', 'ends_at', 'status', 'note')):
        return {**old, 'unchanged': True}
    now = stamp()
    if old:
        changed = ws.conn.execute('UPDATE user_agenda SET title=?,kind=?,starts_at=?,ends_at=?,status=?,note=?,revision=revision+1,updated_at=? WHERE id=? AND revision=?',
            (*values, now, old['id'], old['revision'])).rowcount
        if not changed:
            raise MemoryBusy('这条日程已更新，请重新读取后修改')
        entry_id = old['id']
    else:
        duplicate = ws.conn.execute('SELECT id FROM user_agenda WHERE title=? AND kind=? AND starts_at IS ? AND ends_at IS ? AND status=? AND note=?', values).fetchone()
        if duplicate:
            return {**get(ws, duplicate['id']), 'unchanged': True}
        entry_id = uuid.uuid4().hex
        ws.conn.execute('INSERT INTO user_agenda(id,title,kind,starts_at,ends_at,status,note,source_item,source_message,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
            (entry_id, *values, source_item, source_message, now, now))
    return get(ws, entry_id)


def catalog(ws, *, status='open', query='', limit=100, from_date=None, until_date=None):
    if status not in ('open', 'done', 'cancelled', 'all') or not isinstance(query, str) or len(query) > 200:
        raise ValueError('筛选条件无效')
    start, end = _date(from_date), _date(until_date)
    if start and len(start) != 10 or end and len(end) != 10 or start and end and start > end:
        raise ValueError('请选择正确的日期范围')
    where, params = ["kind='event'"], []
    if status != 'all':
        where.append('status=?'); params.append(status)
    if query:
        where.append('(instr(lower(title),lower(?))>0 OR instr(lower(note),lower(?))>0)')
        params += [query, query]
    if start:
        where.append('substr(coalesce(ends_at,starts_at),1,10)>=?'); params.append(start)
    if end:
        where.append('substr(starts_at,1,10)<=?'); params.append(end)
    clause = ' WHERE ' + ' AND '.join(where) if where else ''
    count = ws.conn.execute('SELECT COUNT(*) FROM user_agenda' + clause, params).fetchone()[0]
    rows = ws.conn.execute('SELECT * FROM user_agenda' + clause + ' ORDER BY starts_at IS NULL,starts_at,created_at,id LIMIT ?', (*params, limit)).fetchall()
    return {'items': [dict(r) for r in rows], 'total': count, 'truncated': count > len(rows),
            'timezone': 'Asia/Shanghai', 'notifications': 'none', 'reminder_scheduled': False,
            'from_date': start, 'until_date': end}


def context(ws, *, now=None):
    now = now or datetime.now(TZ)
    now = now.replace(tzinfo=TZ) if now.tzinfo is None else now.astimezone(TZ)
    today, until = now.date().isoformat(), (now + timedelta(days=30)).date().isoformat()
    monday = now.date() - timedelta(days=now.weekday())
    current = ws.conn.execute("SELECT * FROM user_agenda WHERE kind='event' AND status='open' AND substr(starts_at,1,10)<=? AND substr(coalesce(ends_at,starts_at),1,10)>=? ORDER BY starts_at,id LIMIT 12", (today, today)).fetchall()
    future = ws.conn.execute("SELECT * FROM user_agenda WHERE kind='event' AND status='open' AND substr(starts_at,1,10)>? AND substr(starts_at,1,10)<=? ORDER BY starts_at,id LIMIT 12", (today, until)).fetchall()
    selected = list(current[:6]) + list(future[:12-len(current[:6])])
    selected += list(current[6:6+max(0,12-len(selected))])
    total = ws.conn.execute("SELECT COUNT(*) FROM user_agenda WHERE kind='event' AND status='open' AND substr(starts_at,1,10)<=? AND substr(coalesce(ends_at,starts_at),1,10)>=?", (until, today)).fetchone()[0]
    items = []
    for row in selected:
        entry = {k:row[k] for k in ('id','title','starts_at','ends_at','revision')}
        entry.update(note=row['note'][:400], note_truncated=len(row['note'])>400,
                     time_unspecified=len(row['starts_at'])==10,
                     days_until=max(0,(datetime.fromisoformat(row['starts_at'][:10]).date()-now.date()).days))
        items.append(entry)
    days = ('monday','tuesday','wednesday','thursday','friday','saturday','sunday')
    version=ws.conn.execute("SELECT coalesce(max(updated_at),'') FROM user_agenda").fetchone()[0]
    since=(now.date()-timedelta(days=7)).isoformat()
    past=ws.conn.execute("SELECT id,title,starts_at,ends_at,revision FROM user_agenda WHERE kind='event' AND status='open' AND substr(coalesce(ends_at,starts_at),1,10)>=? AND substr(coalesce(ends_at,starts_at),1,10)<? ORDER BY coalesce(ends_at,starts_at) DESC,id LIMIT 6",(since,today)).fetchall()
    recent_past=[{**dict(row),'days_since_end':(now.date()-datetime.fromisoformat((row['ends_at'] or row['starts_at'])[:10]).date()).days,
                  'time_unspecified':len(row['starts_at'])==10,'completion_status':'unknown'} for row in past]
    return {'today': today, 'timezone': 'Asia/Shanghai', 'version':version, 'items': items,
            'recent_past':recent_past,
            'recent_past_note':'Past scheduled dates for temporal grounding only, not upcoming work or proof of completion. Do not revive these events from old tomorrow/next-week wording or mention them in unrelated greetings.',
            'total_in_window': total, 'truncated': total > len(items),
            'date_reference': {week:{day:(monday+timedelta(days=offset+i)).isoformat() for i,day in enumerate(days)} for week,offset in (('this_week',0),('next_week',7))},
            'note': 'Current user calendar, not a todo queue or durable memory. Ongoing/today and next 30 days, at most 12 entries. Past events leave upcoming items by date without a completion action; recent_past separately preserves at most 6 scheduled dates from the past 7 days, never proof of completion. Date-only means the clock time is unspecified. Use relevant milestones (e.g. an upcoming thesis defense) to prioritize useful work and evidence, without reciting the schedule in every reply or inventing preparation tasks. Current calendar revisions supersede older schedule statements; latest user corrections still win. No automatic alarms.'}


def reconcile_answer(text):
    pattern = r'(?:到时候|到时(?:间)?|届时|系统|lolo|我)(?:系统|lolo|我)?(?:将会|会|将)(?:主动|自动|及时|按时)?提醒(?:你|您)?'
    return re.sub(pattern, '日程已记录，目前不会主动发送提醒', text, flags=re.I)


def tools(app, item, run_id, check_cancel, definition, *, user_authored):
    def manage(args):
        check_cancel()
        with app.lock, app.workspace() as ws, ws.conn:
            app.item(ws, item['id'])
            if args['action'] == 'list':
                start = args.get('from_date')
                end = args.get('until_date')
                if not start and not end and not args.get('query'):
                    start = datetime.now(TZ).date().isoformat()
                    end = (datetime.now(TZ)+timedelta(days=30)).date().isoformat()
                return catalog(ws, status=args.get('status','open'), query=args.get('query',''), limit=30, from_date=start, until_date=end)
            if not user_authored:
                raise ValueError('后台研究不能修改用户日程')
            if app.closing:
                raise ValueError('服务正在关闭')
            source = ws.conn.execute("SELECT id FROM messages WHERE conversation_id=? AND role='user' ORDER BY id DESC LIMIT 1", (item['conversation_id'],)).fetchone()
            if not source:
                raise ValueError('找不到当前用户消息')
            if args['action']=='update' and not args.get('id'):
                raise ValueError('请提供已有日程的 id 和 revision 后更新')
            if args['action']=='create' and args.get('id'):
                raise ValueError('新增日程不能指定已有 id')
            try:
                result = save(ws, {k:v for k,v in args.items() if k not in ('action','query','from_date','until_date')}, source_item=item['id'], source_message=source['id'])
            except MemoryBusy:
                current=get(ws,args['id'])
                return {'error':'日程版本已变化；本次没有修改。','error_type':'revision_conflict',
                        'current':current,'user_agenda':context(ws),
                        'recovery':'Use current.id and current.revision, not a guessed or incremented version. Reapply only the fields still authorized by the latest user request.'}
            if not result.get('unchanged'):
                app.record_action(ws,run_id,{'action':'manage_schedule','id':result['id'],'title':result['title'],'status':result['status'],'starts_at':result['starts_at'],'operation':args['action']})
            return {**result,'user_agenda':context(ws),'reminder_scheduled':False,'notifications_available':False,'delivery':'saved_to_calendar_only'}
    return {'manage_schedule': definition('Read and maintain the lightweight user calendar shown in the daily note widget. Capture dated life/research events explicitly stated in the CURRENT user message, without requiring the words remember this. Example: 下周四要答辩 is an event; record its date and leave clock time unspecified. Use user_agenda.today and date_reference.next_week.thursday for relative dates. A direct statement is enough authorization; do not ask again just to save it. Never infer a date from assistant suggestions, quoted examples or old history, never create undated todos or completion checklists, never invent a clock time. If no date can be resolved, clarify that date rather than guessing. Use existing context/list to update the same id with revision when rescheduled; cancellation uses status=cancelled. Date-only YYYY-MM-DD is valid and does not mean midnight. Default list covers today/next30days; optional from_date/until_date narrow a date range and query searches titles/notes. Calendar milestones inform relevant paper/project help, not every unrelated reply. Do not store dated events as personal long-term memory, fabricate preparation events or promise alarms.',
        {'action':{'type':'string','enum':['list','create','update']}, 'id':{'type':'string'}, 'revision':{'type':'integer','minimum':1},
         'query':{'type':'string','maxLength':200},'from_date':{'type':'string'},'until_date':{'type':'string'},
         'title':{'type':'string','maxLength':200},'kind':{'type':'string','enum':['event']},
         'starts_at':{'type':'string','description':'Calendar date YYYY-MM-DD if no clock time stated, or ISO 8601 datetime.'},'ends_at':{'type':'string'},
         'status':{'type':'string','enum':['open','cancelled','all']},'note':{'type':'string','maxLength':2000}},manage,['action'])}
