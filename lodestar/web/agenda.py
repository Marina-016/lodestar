"""A lightweight personal calendar, shared by its widget and model context."""
import re
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from lodestar.web.agenda_recurrence import MAX_INTERVAL, day_of, normalize, occurrences, row_value
from lodestar.web.memory import MemoryBusy

from lodestar.time_context import TZ
CONTEXT_RULES = json.loads((Path(__file__).with_name('static') / 'agenda-context-rules.json').read_text(encoding='utf-8'))
SCHEMA = '''CREATE TABLE IF NOT EXISTS user_agenda (
 id TEXT PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL,
 starts_at TEXT, ends_at TEXT, status TEXT NOT NULL DEFAULT 'open',
 note TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL DEFAULT 1, recurrence TEXT,
 source_item TEXT, source_message INTEGER, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
 CREATE INDEX IF NOT EXISTS user_agenda_date ON user_agenda(status,starts_at);'''


def initialize(ws):
    ws.conn.executescript(SCHEMA)
    if not any(row[1]=='recurrence' for row in ws.conn.execute('PRAGMA table_info(user_agenda)')):
        ws.conn.execute('ALTER TABLE user_agenda ADD COLUMN recurrence TEXT')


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
    return row_value(row)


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
    recurrence = normalize(field('recurrence', None), start)
    rule_json = json.dumps(recurrence,sort_keys=True) if recurrence else None
    values = (title.strip(), 'event', start, end, status, note.strip())
    if old and recurrence==old['recurrence'] and values == tuple(old[k] for k in ('title', 'kind', 'starts_at', 'ends_at', 'status', 'note')):
        return {**old, 'unchanged': True}
    now = stamp()
    if old:
        changed = ws.conn.execute('UPDATE user_agenda SET title=?,kind=?,starts_at=?,ends_at=?,status=?,note=?,recurrence=?,revision=revision+1,updated_at=? WHERE id=? AND revision=?',
            (*values, rule_json, now, old['id'], old['revision'])).rowcount
        if not changed:
            raise MemoryBusy('这条日程已更新，请重新读取后修改')
        entry_id = old['id']
    else:
        duplicate = ws.conn.execute('SELECT id FROM user_agenda WHERE title=? AND kind=? AND starts_at IS ? AND ends_at IS ? AND status=? AND note=? AND recurrence IS ?', (*values, rule_json)).fetchone()
        if duplicate:
            return {**get(ws, duplicate['id']), 'unchanged': True}
        entry_id = uuid.uuid4().hex
        ws.conn.execute('INSERT INTO user_agenda(id,title,kind,starts_at,ends_at,status,note,recurrence,source_item,source_message,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
            (entry_id, *values, rule_json, source_item, source_message, now, now))
    return get(ws, entry_id)


def _start_order(prefix=''):
    starts_at = prefix + 'starts_at'
    return f'length({starts_at})=10,{starts_at},{prefix}created_at,{prefix}id'


def _day_order(entry):
    return len(entry['starts_at'])==10,entry['starts_at'],entry['created_at'],entry['id']


def _end_day(entry):
    return day_of(entry['ends_at'] or entry['starts_at'])


def _window(ws,start,end,clause=" WHERE kind='event' AND status='open'",params=()):
    rows=ws.conn.execute(f"""SELECT * FROM user_agenda{clause}
        AND substr(starts_at,1,10)<=? AND
        (recurrence IS NOT NULL OR substr(coalesce(ends_at,starts_at),1,10)>=?)""",
        (*params,end.isoformat(),start.isoformat()))
    events=[]
    for row in rows:
        entry=row_value(row)
        if entry['recurrence']:
            if (end-start).days>=366:
                raise ValueError('请在一年内查看重复日程，可分段查看更长时间')
            events.extend(occurrences(entry,start,end))
        else:
            events.append(entry)
    return events


def _month_single_order(entries):
    return sorted(entries, key=lambda item: len(item['starts_at']) == 10)


def _calendar_previews(events,start,end):
    previews = {}
    for event in sorted(events,key=_day_order):
        first,last=day_of(event['starts_at']),_end_day(event)
        entry={key:event[key] for key in ('title','starts_at')}
        for ordinal in range(max(start,first).toordinal(),min(end,last).toordinal()+1):
            day=date.fromordinal(ordinal).isoformat()
            preview=previews.setdefault(day,{'count':0,'titles':[],'entries':[],'singles':[]})
            preview['count']+=1
            if len(preview['entries'])<2:
                preview['titles'].append(event['title'])
                preview['entries'].append(entry)
            if first==last:
                preview['singles'].append(entry)
    for preview in previews.values():
        preview['singles'] = _month_single_order(preview['singles'])[:2]
    return previews


def catalog(ws, *, status='open', query='', limit=100, from_date=None, until_date=None, offset=0, previews=False):
    if status not in ('open', 'done', 'cancelled', 'all') or not isinstance(query, str) or len(query) > 200:
        raise ValueError('筛选条件无效')
    start, end = _date(from_date), _date(until_date)
    if start and len(start) != 10 or end and len(end) != 10 or start and end and start > end:
        raise ValueError('请选择正确的日期范围')
    if type(offset) is not int or not 0 <= offset < (1 << 63):
        raise ValueError('日程列表位置无效')
    if previews and (not start or not end or (datetime.fromisoformat(end)-datetime.fromisoformat(start)).days>=42):
        raise ValueError('请选择最多六周的日历范围')
    where, params = ["kind='event'"], []
    if status != 'all':
        where.append('status=?'); params.append(status)
    if query:
        where.append('(instr(lower(title),lower(?))>0 OR instr(lower(note),lower(?))>0)')
        params += [query, query]
    if start and end:
        first,last=day_of(start),day_of(end)
        events=_window(ws,first,last,' WHERE '+' AND '.join(where),params)
        ordered=sorted(events,key=_day_order if start==end else lambda entry:(entry['starts_at'][:10],*_day_order(entry)))
        count=len(ordered)
        rows=ordered[offset:offset+limit]
    else:
        if start:
            where.append('substr(coalesce(ends_at,starts_at),1,10)>=?'); params.append(start)
        if end:
            where.append('substr(starts_at,1,10)<=?'); params.append(end)
        clause=' WHERE '+' AND '.join(where)
        count=ws.conn.execute('SELECT COUNT(*) FROM user_agenda'+clause,params).fetchone()[0]
        rows=[row_value(row) for row in ws.conn.execute(f'SELECT * FROM user_agenda{clause} '
            f'ORDER BY starts_at IS NULL,substr(starts_at,1,10),{_start_order()} LIMIT ? OFFSET ?',(*params,limit,offset))]
    next_offset = offset+len(rows) if count>offset+len(rows) else None
    result = {'items':rows, 'total':count, 'truncated':next_offset is not None,
              'next_offset':next_offset, 'timezone':'Asia/Shanghai', 'notifications':'none',
              'reminder_scheduled':False, 'from_date':start, 'until_date':end,
              'recurrence_max_interval':MAX_INTERVAL}
    if previews:
        result['spans']=[{key:event[key] for key in ('id','title','starts_at','ends_at')} for event in ordered
                         if _end_day(event)>day_of(event['starts_at'])]
        result['previews']=_calendar_previews(events,first,last)
    return result


def context(ws, *, now=None):
    now = now or datetime.now(TZ)
    now = now.replace(tzinfo=TZ) if now.tzinfo is None else now.astimezone(TZ)
    future_days, recent_days = (CONTEXT_RULES[key] for key in ('future_days', 'recent_days'))
    upcoming_limit, today_minimum, recent_limit = (
        CONTEXT_RULES[key] for key in ('upcoming_limit', 'today_minimum', 'recent_limit'))
    today, until = now.date().isoformat(), (now + timedelta(days=future_days)).date().isoformat()
    monday = now.date() - timedelta(days=now.weekday())
    window=_window(ws,now.date()-timedelta(days=recent_days),day_of(until))
    current=sorted((row for row in window if day_of(row['starts_at'])<=now.date()<=_end_day(row)),key=_day_order)
    future=sorted((row for row in window if row['starts_at'][:10]>today),
                  key=lambda row:(row['starts_at'][:10],*_day_order(row)))
    priority = min(today_minimum, len(current))
    selected = current[:priority] + future[:upcoming_limit-priority]
    selected.extend(current[priority:priority+upcoming_limit-len(selected)])
    total=len(current)+len(future)
    items = []
    for row in selected:
        entry = {k:row[k] for k in ('id','title','starts_at','ends_at','revision','recurrence')}
        if row['recurrence']:
            entry['series_starts_at']=row['series_starts_at']
            entry['occurrence_id']=row['occurrence_id']
        entry.update(note=row['note'][:400], note_truncated=len(row['note'])>400,
                     time_unspecified=len(row['starts_at'])==10,
                     days_until=max(0,(datetime.fromisoformat(row['starts_at'][:10]).date()-now.date()).days))
        items.append(entry)
    days = ('monday','tuesday','wednesday','thursday','friday','saturday','sunday')
    version=ws.conn.execute("SELECT coalesce(max(updated_at),'') FROM user_agenda").fetchone()[0]
    past=sorted((row for row in window if _end_day(row)<now.date()),key=lambda row:row['ends_at'] or row['starts_at'],reverse=True)[:recent_limit]
    recent_past=[{**{key:row[key] for key in ('id','title','starts_at','ends_at','revision')},'days_since_end':(now.date()-_end_day(row)).days,
                  'time_unspecified':len(row['starts_at'])==10,'completion_status':'unknown'} for row in past]
    return {'today': today, 'timezone': 'Asia/Shanghai', 'version':version, 'items': items,
            'recent_past':recent_past,
            'recent_past_note':'Past scheduled dates for temporal grounding only, not upcoming work or proof of completion. Do not revive these events from old tomorrow/next-week wording or mention them in unrelated greetings.',
            'total_in_window': total, 'truncated': total > len(items),
            'date_reference': {week:{day:(monday+timedelta(days=offset+i)).isoformat() for i,day in enumerate(days)} for week,offset in (('this_week',0),('next_week',7))},
            'note': f'Current user calendar, not a todo queue or durable memory. Ongoing/today and next {future_days} days, at most {upcoming_limit} entries. Past events leave upcoming items by date without a completion action; recent_past separately preserves at most {recent_limit} scheduled dates from the past {recent_days} days, never proof of completion. Date-only means the clock time is unspecified. Use relevant milestones (e.g. an upcoming thesis defense) to prioritize useful work and evidence, without reciting the schedule in every reply or inventing preparation tasks. Current calendar revisions supersede older schedule statements; latest user corrections still win. No automatic alarms.'}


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
                app.record_action(ws,run_id,{'action':'manage_schedule','id':result['id'],'title':result['title'],'status':result['status'],
                    'starts_at':result['starts_at'],'operation':args['action'],**({'recurrence':result['recurrence']} if result['recurrence'] else {})})
            return {**result,'user_agenda':context(ws),'reminder_scheduled':False,'notifications_available':False,'delivery':'saved_to_calendar_only'}
    return {'manage_schedule': definition('Read and maintain the user calendar. Capture dated events explicitly stated in the CURRENT message. 下周四要答辩 records a date without a clock time. Resolve relative dates using user_agenda.today and date_reference. For 每天, 每周, 隔周, 每月 and related requests, create one series with recurrence.frequency (daily, weekly or monthly), interval (e.g. 2 for 隔周), optional weekly weekdays as ISO numbers 1–7 (Monday–Sunday), and optional inclusive until date. starts_at is the first occurrence; if no start date is stated, use the next matching day on or after today and use the next date if its stated time has passed. Only explicit or unambiguous user instructions authorize a write; clarify a missing date or ambiguous recurrence. Do not infer events from quoted examples or history, create undated todos, invent clock times or promise notifications. With a date range the list returns occurrences; recurring occurrences retain the series id and revision and expose series_starts_at. Update/cancel that id only when the whole series is requested. A request to change a single occurrence cannot be applied to the whole series. recurrence.frequency=none stops recurrence while preserving the anchor as a single event. Date-only YYYY-MM-DD remains date-only. Default list covers today and the next 30 days. Use both from_date and until_date for an explicit occurrence range. Calendar entries are separate from durable memory.',
        {'action':{'type':'string','enum':['list','create','update']}, 'id':{'type':'string'}, 'revision':{'type':'integer','minimum':1},
         'query':{'type':'string','maxLength':200},'from_date':{'type':'string'},'until_date':{'type':'string'},
         'title':{'type':'string','maxLength':200},'kind':{'type':'string','enum':['event']},
         'starts_at':{'type':'string','description':'Calendar date YYYY-MM-DD if no clock time stated, or ISO 8601 datetime.'},'ends_at':{'type':'string'},
         'recurrence':{'type':'object','required':['frequency'],'additionalProperties':False,'properties':{
             'frequency':{'type':'string','enum':['daily','weekly','monthly','none']},
             'interval':{'type':'integer','minimum':1,'maximum':MAX_INTERVAL},
             'weekdays':{'type':'array','minItems':1,'maxItems':7,'items':{'type':'integer','minimum':1,'maximum':7}},
             'until':{'type':'string','minLength':10,'maxLength':10}}},
         'status':{'type':'string','enum':['open','cancelled','all']},'note':{'type':'string','maxLength':2000}},manage,['action'])}
