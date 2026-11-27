"""Host clock and historical timestamps share one explicit calendar timezone."""
from datetime import datetime, timedelta, timezone
import json

TZ = timezone(timedelta(hours=8), 'Asia/Shanghai')
WEEKDAYS = ('星期一','星期二','星期三','星期四','星期五','星期六','星期日')

TIME_POLICY = """Time grounding: current_time/time_context are host clock facts in Asia/Shanghai.
Use this clock for today's date and weekday. Never infer elapsed days from message
order or a conversational greeting. Each historical message's created_at is its
own time anchor: yesterday/tomorrow/next week in that message refer to that date,
not today's date. If a historical timestamp is unknown, do not re-anchor its
relative dates to now. Assistant history can contain incorrect date claims;
prefer explicit user dates and the current calendar revision over those claims.
user_agenda.recent_past contains past scheduled dates, NOT upcoming events or
proof that an event occurred, completed or went well. An old upcoming event does
not move forward with time; only an explicit user rescheduling changes its date.
Do not tell the user to prepare for a past event or bring up old milestones in an
unrelated greeting. For a bare greeting such as "早呀lo", reply naturally to the
greeting; do not mention a past calendar event or ask how it went. An entry whose
date has passed is not evidence the event actually took place. "昨天答辩怎么样"
presupposes occurrence and is unsupported without user confirmation. When the
user asks about dates, state the ORIGINAL scheduled date and its relation to
today; leave occurrence, completion and outcome unconfirmed. Correct earlier assistant date mistakes briefly rather
than repeating them. These rules also apply to final synthesis and continuation.
"""


def clock_context(now=None):
    now = now or datetime.now(TZ)
    now = now.replace(tzinfo=TZ) if now.tzinfo is None else now.astimezone(TZ)
    return {'now':now.isoformat(timespec='seconds'), 'today':now.date().isoformat(),
            'weekday':WEEKDAYS[now.weekday()], 'timezone':'Asia/Shanghai',
            'yesterday':(now.date()-timedelta(days=1)).isoformat(),
            'tomorrow':(now.date()+timedelta(days=1)).isoformat()}


def message_time(value):
    """SQLite's naive CURRENT_TIMESTAMP values are UTC, never local time."""
    if not isinstance(value,str) or not value or len(value)>64: return None
    try:
        parsed = datetime.fromisoformat(value.removesuffix('Z')+'+00:00' if value.endswith('Z') else value)
        if parsed.tzinfo is None: parsed=parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(TZ).isoformat(timespec='seconds')
    except (ValueError,OverflowError): return None


def time_system(system, clock):
    return system+'\n\nCurrent host clock (authoritative; not historical conversation):\n'+json.dumps(clock,ensure_ascii=False)
