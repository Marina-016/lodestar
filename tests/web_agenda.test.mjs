import test from 'node:test';
import assert from 'node:assert/strict';
import {agendaRows,dateLabel,shiftDay,weekDays,widgetHTML,onDay} from '../lodestar/web/static/agenda.mjs';
import {actionHTML} from '../lodestar/web/static/actions.mjs';

test('date-only calendar events never invent a midnight clock time',()=>{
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
test('civil day navigation crosses month/year without depending on machine timezone',()=>{
  assert.equal(shiftDay('2026-12-31',1),'2027-01-01');
  assert.deepEqual(weekDays('2026-11-26'),['2026-11-23','2026-11-24','2026-11-25','2026-11-26','2026-11-27','2026-11-28','2026-11-29']);
});
test('daily note keeps upcoming defense visible even with no events today and escapes content',()=>{
  const html=widgetHTML({today:'2026-11-20',items:[{id:'" onclick="evil',title:'答辩 <script>bad</script>',starts_at:'2026-11-26',days_until:6}]});
  assert.ok(html.includes('今天没有日程'));assert.ok(html.includes('6 天后'));assert.ok(html.includes('周四'));assert.ok(html.includes('&lt;script&gt;'));
  assert.ok(!html.includes('<script>'));assert.ok(!html.includes(' onclick="evil'));assert.ok(!html.includes('待完成'));
});
test('calendar receipts represent recorded dates and open their actual day',()=>{
  const html=actionHTML([{action:'manage_schedule',id:'a',title:'答辩',starts_at:'2026-11-26',status:'open'}]);
  assert.ok(html.includes('已记录日程'));assert.ok(html.includes('data-receipt-agenda-date="2026-11-26"'));
  assert.ok(!html.includes('已提交任务'));assert.equal(actionHTML([]),'');
});
