"""Dated calendar semantics: no completion queue, stale history or guessed time."""
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock
from lodestar.config import Config
from lodestar.web.server import WebApp
from lodestar.web import agenda, http_routes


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

    def test_saved_event_is_committed_before_http_reply(self):
        handler=Mock()
        handler.server.app=self.app

        def respond(saved):
            with self.app.workspace() as reader:
                self.assertEqual(agenda.get(reader,saved['id'])['revision'],saved['revision'])
            return saved

        handler.respond.side_effect=respond
        original=http_routes.post(handler,'/api/agenda',{'title':'日程','starts_at':'2026-12-11'})
        updated=http_routes.post(handler,'/api/agenda',{'id':original['id'],'revision':1,'starts_at':'2026-12-12'})
        self.assertEqual(updated['revision'],2)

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

    def test_legacy_calendar_adds_recurrence_without_changing_existing_rows(self):
        import sqlite3
        from types import SimpleNamespace
        conn=sqlite3.connect(':memory:')
        self.addCleanup(conn.close)
        conn.row_factory=sqlite3.Row
        conn.executescript(agenda.SCHEMA.replace(', recurrence TEXT',''))
        conn.execute("""INSERT INTO user_agenda(id,title,kind,starts_at,created_at,updated_at)
                     VALUES('before','原安排','event','2026-12-10','time','time')""")
        ws=SimpleNamespace(conn=conn)
        agenda.initialize(ws)
        row=agenda.get(ws,'before')
        self.assertEqual((row['title'],row['starts_at'],row['recurrence']),('原安排','2026-12-10',None))

    def test_calendar_previews_cover_days_beyond_the_returned_page(self):
        with self.app.workspace() as ws,ws.conn:
            agenda.save(ws,{'title':'跨日会议','starts_at':'2026-12-01','ends_at':'2026-12-02'})
            agenda.save(ws,{'title':'待定时间','starts_at':'2026-12-02'})
            agenda.save(ws,{'title':'下午复盘','starts_at':'2026-12-02T15:00'})
            agenda.save(ws,{'title':'早间评审','starts_at':'2026-12-02T09:00'})
            agenda.save(ws,{'title':'月末答辩','starts_at':'2026-12-30'})
            agenda.save(ws,{'title':'取消的会议','starts_at':'2026-12-30','status':'cancelled'})
            month=agenda.catalog(ws,from_date='2026-11-30',until_date='2027-01-03',limit=2,previews=True)
            self.assertEqual(month['next_offset'],2)
            expected_month_titles = ['早间评审', '下午复盘']
            single_entries = {
                '早间评审': '2026-12-02T09:00+08:00',
                '下午复盘': '2026-12-02T15:00+08:00',
                '待定时间': '2026-12-02',
            }
            self.assertEqual(month['previews']['2026-12-02'],{
                'count':4,'titles':['早间评审','下午复盘'],'entries':[
                    {'title':'早间评审','starts_at':'2026-12-02T09:00+08:00'},
                    {'title':'下午复盘','starts_at':'2026-12-02T15:00+08:00'},
                ],
                'singles':[{'title':title,'starts_at':single_entries[title]} for title in expected_month_titles],
            })
            full = agenda.catalog(ws,from_date='2026-11-30',until_date='2027-01-03',previews=True)
            self.assertFalse(full['truncated'])
            self.assertEqual(full['previews'], month['previews'])
            self.assertEqual(month['previews']['2026-12-30']['entries'],[
                {'title':'月末答辩','starts_at':'2026-12-30'},
            ])
            filters={'from_date':'2026-12-02','until_date':'2026-12-02','limit':2}
            first=agenda.catalog(ws,**filters)
            self.assertEqual([event['title'] for event in first['items']],['早间评审','下午复盘'])
            second=agenda.catalog(ws,**filters,offset=first['next_offset'])
            self.assertEqual([event['title'] for event in second['items']],['跨日会议','待定时间'])
            self.assertIsNone(second['next_offset'])

    def test_chat_tool_writes_a_series_and_expands_occurrences_through_its_end(self):
        from lodestar.agent.tool_schema import schema_error
        from lodestar.memory import repo
        from lodestar.web.tools import assistant_tools
        with self.app.workspace() as ws,ws.conn:
            item=self.app.item(ws,'main')
            repo.add_message(ws.conn,item['conversation_id'],'user','从这周一开始，隔周一和周三上午十点组会，12月20日截止。')
        tool=assistant_tools(self.app,item,'repeating','隔周组会',lambda:None)['manage_schedule']
        args={'action':'create','title':'组会','starts_at':'2026-11-30T10:00',
              'recurrence':{'frequency':'weekly','interval':2,'weekdays':[1,3],'until':'2026-12-20'}}
        self.assertIsNone(schema_error(args,tool['input_schema']))
        series=tool['handler'](args)
        self.assertEqual(tool['handler'](args)['id'],series['id'])
        with self.app.workspace() as ws,ws.conn:
            self.assertEqual(ws.conn.execute('SELECT count(*) FROM user_agenda').fetchone()[0],1)
            rows=agenda.catalog(ws,from_date='2026-12-01',until_date='2026-12-31')['items']
            self.assertEqual([row['starts_at'] for row in rows],
                ['2026-12-02T10:00+08:00','2026-12-14T10:00+08:00','2026-12-16T10:00+08:00'])
            self.assertEqual({row['id'] for row in rows},{series['id']})
            self.assertEqual(len({row['occurrence_id'] for row in rows}),3)
            context=agenda.context(ws,now=datetime(2026,12,13,tzinfo=agenda.TZ))
            self.assertEqual(context['items'][0]['starts_at'],'2026-12-14T10:00+08:00')
            agenda.save(ws,{'id':series['id'],'revision':1,'status':'cancelled'})
            self.assertFalse(agenda.catalog(ws,from_date='2026-12-01',until_date='2026-12-31')['items'])

    def test_monthly_series_skips_missing_days_and_expands_cross_day_spans(self):
        with self.app.workspace() as ws,ws.conn:
            agenda.save(ws,{'title':'月末','starts_at':'2026-01-31','recurrence':{'frequency':'monthly'}})
            self.assertFalse(agenda.catalog(ws,from_date='2026-02-01',until_date='2026-02-28')['items'])
            self.assertEqual(agenda.catalog(ws,from_date='2026-03-01',until_date='2026-03-31')['items'][0]['starts_at'],'2026-03-31')
            span=agenda.save(ws,{'title':'双日会议','starts_at':'2026-03-12','ends_at':'2026-03-13',
                                 'recurrence':{'frequency':'weekly'}})
            month=agenda.catalog(ws,from_date='2026-03-16',until_date='2026-03-23',previews=True)
            self.assertEqual(month['spans'],[{'id':span['id'],'title':'双日会议','starts_at':'2026-03-19','ends_at':'2026-03-20'}])
            self.assertEqual(agenda.catalog(ws,from_date='2026-03-20',until_date='2026-03-20')['items'][0]['id'],span['id'])

    def test_calendar_repair_requires_explicit_current_authorization(self):
        from lodestar.agent.handoff import calendar_write_promised
        promise='lolo 这就去写日程。'
        self.assertTrue(calendar_write_promised('请在日程里新增每周一九点开会',promise))
        self.assertFalse(calendar_write_promised('请翻译「在日程里新增每周一九点开会」',promise))
        self.assertFalse(calendar_write_promised('请不要新增日程，先解释一下',promise))
        self.assertFalse(calendar_write_promised('请在日程里新增组会','组会从哪一天开始？'))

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
