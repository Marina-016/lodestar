"""Calendar rules stored once and expanded inside a requested date window."""
import json
from datetime import date, timedelta
from pathlib import Path


MAX_INTERVAL = json.loads((Path(__file__).with_name('static') / 'agenda-rules.json').read_text(encoding='utf-8'))['max_interval']


def day_of(value):
    return date.fromisoformat(value[:10])


def normalize(rule, starts_at):
    if rule is None or rule=={'frequency':'none'}:
        return None
    if not isinstance(rule, dict) or set(rule)-{'frequency','interval','weekdays','until'}:
        raise ValueError('重复规则无效')
    frequency = rule.get('frequency')
    interval = rule.get('interval',1)
    if frequency not in ('daily','weekly','monthly') or type(interval) is not int or not 1<=interval<=MAX_INTERVAL:
        raise ValueError(f'重复规则须为按天、周或月，间隔为 1 至 {MAX_INTERVAL}')
    start = day_of(starts_at)
    result = {'frequency':frequency,'interval':interval}
    if frequency=='weekly':
        weekdays = rule.get('weekdays',[start.isoweekday()])
        if (not isinstance(weekdays,list) or not 1<=len(weekdays)<=7
            or any(type(n) is not int or not 1<=n<=7 for n in weekdays)
            or start.isoweekday() not in weekdays):
            raise ValueError('每周重复的首次日期须符合所选星期')
        result['weekdays'] = sorted(set(weekdays))
    elif 'weekdays' in rule:
        raise ValueError('只有按周重复可以指定星期')
    until = rule.get('until')
    if until is not None:
        end = date.fromisoformat(until) if isinstance(until,str) and len(until)==10 else None
        if end is None or end<start:
            raise ValueError('重复截止日期不能早于首次日期')
        result['until'] = end.isoformat()
    return result


def row_value(row):
    entry = dict(row)
    entry['recurrence'] = json.loads(entry['recurrence']) if entry['recurrence'] else None
    return entry


def occurrences(entry, start, end):
    anchor = day_of(entry['starts_at'])
    anchor_end = day_of(entry['ends_at'] or entry['starts_at'])
    span = (anchor_end-anchor).days
    earliest = date.fromordinal(max(anchor.toordinal(),start.toordinal()-span))
    rule = entry['recurrence']
    last = min(end,day_of(rule['until'])) if rule.get('until') else end
    interval, frequency = rule['interval'],rule['frequency']
    for ordinal in range(earliest.toordinal(),last.toordinal()+1):
        day = date.fromordinal(ordinal)
        elapsed = ordinal-anchor.toordinal()
        if frequency=='daily':
            matches = elapsed%interval==0
        elif frequency=='weekly':
            matches = (elapsed+anchor.weekday())//7%interval==0 and day.isoweekday() in rule['weekdays']
        else:
            matches = ((day.year-anchor.year)*12+day.month-anchor.month)%interval==0 and day.day==anchor.day
        if not matches:
            continue
        end_at = None
        if entry['ends_at']:
            final = date.fromordinal(min(date.max.toordinal(),ordinal+span))
            end_at = final.isoformat()+entry['ends_at'][10:]
        yield {**entry,'starts_at':day.isoformat()+entry['starts_at'][10:],'ends_at':end_at,
               'series_starts_at':entry['starts_at'],'series_ends_at':entry['ends_at'],
               'occurrence_id':entry['id']+'@'+day.isoformat()}
