"""Dated calendar semantics: no completion queue, stale history or guessed time."""
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock
from lodestar.config import Config
from lodestar.web.server import WebApp
from lodestar.web import agenda


class CalendarTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name)
        self.app=WebApp(Config(llm_mode='mock',search_mode='mock',workspace_dir=root,db_path=root/'web.db'),llm_factory=Mock(side_effect=AssertionError('unexpected model call')))
        self.addCleanup(self.app.close)

    def test_calendar_provides_next_thursday_and_research_purpose_without_guessing_clock(self):
        with self.app.workspace() as ws,ws.conn:
            event=agenda.save(ws,{'title':'答辩','starts_at':'2026-11-26','note':'最近发送的论文用于准备答辩'})
            packet=agenda.context(ws,now=datetime(2026,11,20,tzinfo=agenda.TZ))
            self.assertEqual(packet['date_reference']['next_week']['thursday'],'2026-11-26')
            self.assertEqual(packet['items'][0]['id'],event['id'])
            self.assertEqual(packet['items'][0]['days_until'],6)
            self.assertTrue(packet['items'][0]['time_unspecified'])
            self.assertEqual(packet['items'][0]['note'],'最近发送的论文用于准备答辩')
            self.assertEqual(event['starts_at'],'2026-11-26')

    def test_past_dates_leave_context_but_remain_readable_by_day(self):
        with self.app.workspace() as ws,ws.conn:
            event=agenda.save(ws,{'title':'答辩','starts_at':'2026-11-26'})
            later=agenda.context(ws,now=datetime(2026,11,27,tzinfo=agenda.TZ))
            self.assertEqual(later['items'],[])
            self.assertEqual(later['recent_past'][0]['id'],event['id'])
            self.assertEqual(later['recent_past'][0]['days_since_end'],1)
            self.assertEqual(later['recent_past'][0]['completion_status'],'unknown')
            self.assertEqual(agenda.get(ws,event['id'])['status'],'open')
            self.assertEqual(agenda.catalog(ws,from_date='2026-11-26',until_date='2026-11-26')['items'][0]['id'],event['id'])
            self.assertEqual(agenda.catalog(ws,from_date='2026-11-27',until_date='2026-11-27')['items'],[])

    def test_rescheduling_updates_original_and_current_context_drops_old_date(self):
        with self.app.workspace() as ws,ws.conn:
            event=agenda.save(ws,{'title':'答辩','starts_at':'2026-11-26'})
            moved=agenda.save(ws,{'id':event['id'],'revision':1,'starts_at':'2026-11-27'})
            self.assertEqual(moved['id'],event['id']);self.assertEqual(moved['revision'],2)
            packet=agenda.context(ws,now=datetime(2026,11,20,tzinfo=agenda.TZ))
            self.assertEqual(packet['items'][0]['starts_at'],'2026-11-27')
            self.assertEqual(packet['items'][0]['days_until'],7)
            self.assertEqual(packet['total_in_window'],1)
            with self.assertRaises(ValueError):agenda.save(ws,{'title':'无日期的任务'})
            with self.assertRaises(ValueError):agenda.save(ws,{'title':'待办','kind':'todo','starts_at':'2026-11-21'})
            with self.assertRaises(ValueError):agenda.save(ws,{'id':event['id'],'revision':2,'status':'done'})

    def test_ongoing_spans_and_future_milestones_survive_many_events_today(self):
        with self.app.workspace() as ws,ws.conn:
            for n in range(15):agenda.save(ws,{'title':f'今天的安排 {n}','starts_at':'2026-11-20'})
            future=agenda.save(ws,{'title':'下周答辩','starts_at':'2026-11-26'})
            span=agenda.save(ws,{'title':'会议','starts_at':'2026-11-19','ends_at':'2026-11-21'})
            packet=agenda.context(ws,now=datetime(2026,11,20,tzinfo=agenda.TZ))
            self.assertEqual(len(packet['items']),12);self.assertTrue(packet['truncated'])
            self.assertIn(future['id'],[item['id'] for item in packet['items']])
            day=agenda.catalog(ws,from_date='2026-11-20',until_date='2026-11-20')
            self.assertIn(span['id'],[item['id'] for item in day['items']])

    def test_legacy_todos_are_preserved_but_not_injected_as_calendar_events(self):
        with self.app.workspace() as ws,ws.conn:
            now=agenda.stamp()
            ws.conn.execute("INSERT INTO user_agenda(id,title,kind,starts_at,created_at,updated_at) VALUES('legacy','旧待办','todo','2026-11-26',?,?)",(now,now))
            self.assertEqual(agenda.catalog(ws)['items'],[])
            self.assertEqual(agenda.context(ws,now=datetime(2026,11,20,tzinfo=agenda.TZ))['items'],[])
            self.assertEqual(agenda.get(ws,'legacy')['title'],'旧待办')


    def test_tool_conflict_returns_current_state_without_applying_stale_write(self):
        from lodestar.memory import repo
        from lodestar.web.tools import assistant_tools
        with self.app.workspace() as ws,ws.conn:
            item=self.app.item(ws,'main')
            repo.add_message(ws.conn,item['conversation_id'],'user','答辩改到下周五')
            ws.conn.execute("INSERT INTO web_runs(id,item_id,request_key,status,message,config) VALUES('move','main','move','running','reschedule','{}')")
            original=agenda.save(ws,{'title':'答辩','starts_at':'2026-11-26'})
        tool=assistant_tools(self.app,item,'move','答辩改到下周五',lambda:None)['manage_schedule']['handler']
        stale=tool({'action':'update','id':original['id'],'revision':9,'starts_at':'2026-11-27'})
        self.assertEqual(stale['error_type'],'revision_conflict')
        self.assertEqual(stale['current']['revision'],1)
        self.assertEqual(stale['current']['starts_at'],'2026-11-26')
        moved=tool({'action':'update','id':original['id'],'revision':stale['current']['revision'],'starts_at':'2026-11-27'})
        self.assertEqual(moved['revision'],2)
        with self.app.workspace() as ws:
            self.assertEqual(len(agenda.catalog(ws)['items']),1)
            self.assertEqual(agenda.get(ws,original['id'])['starts_at'],'2026-11-27')


if __name__=='__main__':unittest.main()
