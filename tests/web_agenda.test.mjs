import test from 'node:test';
import assert from 'node:assert/strict';
import {agendaDayEntries,agendaHref,agendaRows,agendaStartTime,dateLabel,monthBands,monthDays,shiftDay,shiftMonth,validAgendaDay,weekDays,widgetHTML,onDay} from '../lodestar/web/static/agenda.mjs';
import {actionHTML} from '../lodestar/web/static/actions.mjs';

test('date-only calendar events never invent a midnight clock time',()=>{
  assert.equal(agendaStartTime({starts_at:'2026-11-26'}),'');
  assert.equal(agendaStartTime({starts_at:'2026-11-26T00:00+08:00'}),'00:00');
  assert.equal(agendaStartTime({starts_at:'2026-11-26T15:30+08:00'}),'15:30');
  assert.equal(dateLabel('2026-11-20','2026-11-20'),'今天');
  assert.equal(dateLabel('2026-11-26T15:00+08:00','2026-11-20'),'11月26日 15:00');
  const html=agendaRows([{id:'defense',title:'答辩',starts_at:'2026-11-26',status:'open'}],'2026-11-26');
  assert.ok(html.includes('时间未定'));assert.ok(!html.includes('00:00'));assert.ok(!html.includes('agenda-check'));
});
test('daily view isolates dates and renders past dates without overdue or completion semantics',()=>{
  const items=[{id:'old',title:'昨天的组会',starts_at:'2026-11-19',status:'open'}, {id:'next',title:'答辩',starts_at:'2026-11-26',status:'open'}];
  const past=agendaRows(items,'2026-11-19');
  assert.ok(past.includes('昨天的组会'));assert.ok(!past.includes('答辩'));assert.ok(!past.includes('overdue'));assert.ok(!past.includes('aria-pressed'));
  assert.ok(agendaRows(items,'2026-11-20').includes('这天没有日程'));
  assert.ok(onDay({starts_at:'2026-11-19',ends_at:'2026-11-21'},'2026-11-20'));
});
test('per-day entries rank known start times before dates without a time',()=>{
  const entries=[
    {id:'ongoing',starts_at:'2026-12-01',ends_at:'2026-12-02'},
    {id:'unspecified',starts_at:'2026-12-02'},
    {id:'late',starts_at:'2026-12-02T18:00+08:00'},
    {id:'early',starts_at:'2026-12-02T09:00+08:00'},
    {id:'midnight',starts_at:'2026-12-02T00:00+08:00'},
  ];
  assert.deepEqual(agendaDayEntries(entries,'2026-12-02').map(entry=>entry.id),['midnight','early','late','ongoing','unspecified']);
});
test('civil day navigation crosses month/year without depending on machine timezone',()=>{
  assert.equal(shiftDay('2026-12-31',1),'2027-01-01');
  assert.deepEqual(weekDays('2026-11-26'),['2026-11-23','2026-11-24','2026-11-25','2026-11-26','2026-11-27','2026-11-28','2026-11-29']);
});
test('month grid includes all days and pads complete weeks across the new year',()=>{
  const december=monthDays('2026-12-10');
  assert.equal(december[0],'2026-11-30');
  assert.equal(december.at(-1),'2027-01-03');
  assert.equal(december.length,35);
  assert.equal(monthDays('2026-08-01').length,42);
  assert.equal(monthDays('2021-02-01').length,28);
  assert.ok(monthDays('2024-02-01').includes('2024-02-29'));
});
test('a multi-day band crosses weeks without repeating its title',()=>{
  const bands=monthBands(monthDays('2026-12-01'),[{title:'评审周',starts_at:'2026-12-05',ends_at:'2026-12-09'}]);
  assert.equal(bands.weeks[0][0].label,true);
  assert.equal(bands.weeks[0][0].continuesAfter,true);
  assert.equal(bands.weeks[1][0].label,false);
  assert.equal(bands.weeks[1][0].continuesBefore,true);
  assert.deepEqual(bands.byDay.get('2026-12-08'),['评审周']);
});
test('moving by month preserves the selected day where possible and clamps shorter months',()=>{
  assert.equal(shiftMonth('2024-01-31',1),'2024-02-29');
  assert.equal(shiftMonth('2026-03-31',-1),'2026-02-28');
  assert.equal(shiftMonth('2026-12-31',1),'2027-01-31');
  assert.equal(shiftMonth('9999-12-31',1),null);
  assert.equal(shiftMonth('0001-01-01',-1),null);
});
test('daily note keeps upcoming defense visible even with no events today and escapes content',()=>{
  const html=widgetHTML({today:'2026-11-20',items:[{id:'" onclick="evil',title:'答辩 <script>bad</script>',starts_at:'2026-11-26',days_until:6}]});
  assert.ok(html.includes('今天没有日程'));assert.ok(html.includes('6 天后'));assert.ok(html.includes('周四'));assert.ok(html.includes('&lt;script&gt;'));
  assert.ok(html.includes('href="/agenda?day=2026-11-26&amp;entry='));
  assert.ok(!html.includes('<script>'));assert.ok(!html.includes(' onclick="evil'));assert.ok(!html.includes('待完成'));
});
test('calendar receipts represent recorded dates and open their actual day',()=>{
  const html=actionHTML([{action:'manage_schedule',id:'a',title:'答辩',starts_at:'2026-11-26',status:'open'}]);
  assert.ok(html.includes('已记录日程'));assert.ok(html.includes('href="/agenda?day=2026-11-26&amp;entry=a"'));
  const removed=actionHTML([{action:'manage_schedule',id:'a',title:'答辩',starts_at:'2026-11-26',status:'cancelled'}]);
  assert.ok(removed.includes('href="/agenda?day=2026-11-26"'));
  assert.ok(!html.includes('已提交任务'));assert.equal(actionHTML([]),'');
});

test('calendar deep links preserve a valid day and source chat',()=>{
  assert.equal(agendaHref({day:'2026-02-29',item:'main'}),'/agenda');
  assert.equal(agendaHref({day:'2028-02-29',add:true,item:'study-1'}),'/agenda?day=2028-02-29&new=1&item=study-1');
  assert.equal(agendaHref({day:'2026-12-10',view:'week'}),'/agenda?day=2026-12-10&view=week');
  assert.equal(agendaHref({day:'2026-12-10',view:'month'}),'/agenda?day=2026-12-10');
  assert.equal(validAgendaDay('2026-04-31'),false);
  assert.equal(validAgendaDay('2026-11-26'),true);
});
