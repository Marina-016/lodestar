import json
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

from lodestar.time_context import TZ, clock_context, message_time
from lodestar.agent.conversation import ConversationAgent, _history_context
from lodestar.agent.dialogue import gather
from lodestar.agent.continuation import continue_turn
from lodestar.memory import repo
from lodestar.web import agenda
from tests.test_local_work import LocalFixture

NOW=datetime(2026,11,27,10,6,15,tzinfo=TZ)


def answer(text):return {'role':'assistant','content':[{'type':'text','text':text}]}


def historical(conn,cid,role,content,stamp,**kwargs):
    with patch('lodestar.memory.repo._now',return_value=stamp):
        return repo.add_message(conn,cid,role,content,**kwargs)


class ClockTests(unittest.TestCase):
    def test_calendar_clock_normalizes_utc_across_day_year_and_leap_day(self):
        clock=clock_context(datetime(2026,12,31,17,tzinfo=timezone.utc))
        self.assertEqual((clock['today'],clock['weekday'],clock['yesterday']),('2027-01-01','星期五','2026-12-31'))
        self.assertEqual(clock_context(datetime(2024,3,1,tzinfo=TZ))['yesterday'],'2024-02-29')
    def test_history_preserves_dates_and_treats_naive_sqlite_timestamps_as_utc(self):
        rows=[{'id':1,'role':'assistant','created_at':'2026-11-25 16:30:00','content':'明天答辩'},
              {'id':2,'role':'user','created_at':'2026-11-27T02:06:15Z','content':'早呀lo'}]
        packet=_history_context(rows)
        self.assertEqual(packet[0]['created_at'],'2026-11-26T00:30:00+08:00')
        self.assertEqual(packet[0]['content'],'明天答辩')
        self.assertEqual(packet[1]['created_at'],'2026-11-27T10:06:15+08:00')
        self.assertIsNone(message_time('unknown'))
        self.assertIsNone(_history_context([{'role':'user','created_at':'bad','content':'明天'}])[0]['created_at'])


class TemporalDialogueTests(LocalFixture):
    def setUp(self):
        super().setUp()
        self.llm=Mock();self.llm.dialogue_step.return_value=answer('早呀～今天周五。')
        with self.app.workspace() as ws,ws.conn:
            self.cid=self.app.item(ws,'main')['conversation_id']
            historical(ws.conn,self.cid,'user','下周四答辩','2026-11-20T06:38:05+00:00')
            historical(ws.conn,self.cid,'assistant','明天就答辩了。','2026-11-25T02:45:28+00:00')
            historical(ws.conn,self.cid,'assistant','昨天聊的形式化验证，你后天答辩。','2026-11-25T07:23:34+00:00')
            agenda.save(ws,{'title':'毕业论文答辩','starts_at':'2026-11-26'})

    def test_friday_greeting_receives_dated_history_past_event_and_persisted_clock(self):
        with self.app.workspace() as ws,patch('lodestar.agent.dialogue.clock_context',return_value=clock_context(NOW)):
            result=ConversationAgent(ws,self.llm).turn(self.cid,'早呀lo',user_id=self.app.user(),track_exposure=False,user_agenda=agenda.context(ws,now=NOW))
            system,messages,tools=self.llm.dialogue_step.call_args.args[:3]
            packet=json.JSONDecoder().raw_decode(messages[0]['content'].split('\n',1)[1])[0]
            self.assertIn('Current host clock',system);self.assertIn('2026-11-27',system)
            self.assertIn('not today',system);self.assertIn('unrelated greeting',system)
            self.assertEqual(packet['time_context']['weekday'],'星期五')
            self.assertEqual(packet['user_agenda']['items'],[])
            self.assertEqual(packet['user_agenda']['recent_past'][0]['starts_at'],'2026-11-26')
            self.assertEqual(packet['user_agenda']['recent_past'][0]['completion_status'],'unknown')
            old=next(m for m in packet['conversation'] if '明天就' in m['content'])
            self.assertEqual(old['created_at'],'2026-11-25T10:45:28+08:00')
            self.assertEqual(result['time_context']['today'],'2026-11-27')
            meta=json.loads(ws.conn.execute("SELECT metadata FROM messages WHERE conversation_id=? AND role='assistant' ORDER BY id DESC LIMIT 1",(self.cid,)).fetchone()[0])
            self.assertEqual(meta['time_context'],result['time_context'])
        text=messages[0]['content']
        self.assertIn('last_assistant_created_at',text);self.assertIn('2026-11-25T15:23:34+08:00',text)
        self.assertEqual(self.llm.dialogue_step.call_count,1)

    def test_reserved_final_answer_keeps_authoritative_clock(self):
        with self.app.workspace() as ws,patch('lodestar.agent.dialogue.clock_context',return_value=clock_context(NOW)):
            gather(ws,self.llm,{'message':'按原安排答辩是明天吗？','papers':[],'user_agenda':agenda.context(ws,now=NOW)},max_calls=0)
        system,messages,tools=self.llm.dialogue_step.call_args.args[:3]
        self.assertIn('2026-11-27',system);self.assertIn('past scheduled dates',system)
        self.assertIn('2026-11-26',messages[0]['content']);self.assertEqual(tools,[])

    def test_continuation_has_current_clock_without_overwriting_original_generation_time(self):
        original_clock=clock_context(datetime(2026,11,25,10,tzinfo=TZ))
        with self.app.workspace() as ws,ws.conn:
            row=historical(ws.conn,self.cid,'assistant','前面的解释。','2026-11-25T02:00:00+00:00',kind='error',metadata={'partial_answer':'前面的解释。','time_context':original_clock})
            agent=ConversationAgent(ws,self.llm)
            with patch('lodestar.agent.continuation.clock_context',return_value=clock_context(NOW)):
                result=continue_turn(agent,self.cid,row['id'],user_id=self.app.user(),user_agenda=agenda.context(ws,now=NOW))
            metadata=json.loads(ws.conn.execute('SELECT metadata FROM messages WHERE id=?',(row['id'],)).fetchone()[0])
        system,messages,tools=self.llm.dialogue_step.call_args.args[:3]
        self.assertIn('2026-11-27',system);self.assertIn('2026-11-25T10:45:28+08:00',str(messages))
        self.assertTrue(all(set(m)=={'role','content'} for m in messages))
        self.assertEqual(metadata['time_context'],original_clock)
        self.assertEqual(metadata['continuation_time_context']['today'],'2026-11-27')
        self.assertEqual(result['time_context']['today'],'2026-11-27');self.assertEqual(tools,[])


class PastCalendarTests(LocalFixture):
    def test_recent_past_is_bounded_and_excludes_cancelled_old_and_ongoing_events(self):
        with self.app.workspace() as ws,ws.conn:
            for day in range(18,27):agenda.save(ws,{'title':str(day),'starts_at':f'2026-11-{day:02}'})
            agenda.save(ws,{'title':'取消的安排','starts_at':'2026-11-26','status':'cancelled'})
            ongoing=agenda.save(ws,{'title':'进行中的会议','starts_at':'2026-11-26','ends_at':'2026-11-28'})
            packet=agenda.context(ws,now=NOW)
            self.assertEqual(len(packet['recent_past']),6)
            self.assertTrue(all(1<=r['days_since_end']<=7 for r in packet['recent_past']))
            self.assertNotIn('取消的安排',[r['title'] for r in packet['recent_past']])
            self.assertIn(ongoing['id'],[r['id'] for r in packet['items']])
            self.assertNotIn(ongoing['id'],[r['id'] for r in packet['recent_past']])
            midnight=agenda.context(ws,now=datetime(2026,11,26,17,tzinfo=timezone.utc))
            self.assertEqual(midnight['today'],'2026-11-27')
