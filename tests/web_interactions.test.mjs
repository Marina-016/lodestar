import test from 'node:test';
import assert from 'node:assert/strict';
import {filterTasks,taskCounts} from '../lodestar/web/static/context-panel.mjs';
import {observationHTML} from '../lodestar/web/static/paper-study.mjs';
import {paperDetail} from '../lodestar/web/static/library-views.mjs';
import {newChatDivider} from '../lodestar/web/static/message-view.mjs';
import {widgetHTML} from '../lodestar/web/static/agenda.mjs';

const items=[{id:'main',name:'主对话',status:'active'},{id:'a',name:'Alpha',status:'active'},{id:'b',name:'Beta',status:'completed'},{id:'c',name:'Archived Alpha',status:'archived'}];
test('all tasks includes archived tasks and search respects the selected status',()=>{
 assert.deepEqual(taskCounts(items),{all:3,active:1,completed:1,archived:1});
 assert.deepEqual(filterTasks(items).map(t=>t.id),['a','b','c']);
 assert.deepEqual(filterTasks(items,'all','  ALPHA ').map(t=>t.id),['a','c']);
 assert.deepEqual(filterTasks(items,'archived','alpha').map(t=>t.id),['c']);
 assert.deepEqual(taskCounts(items.slice(0,1)),{all:0,active:0,completed:0,archived:0});
});
test('learning evidence presents labeled quotes without interpreting untrusted HTML',()=>{
 const raw=JSON.stringify({paper_quote:'<img src=x onerror=bad()>',explanation_quote:'解释与原文不同',message_id:42});
 const html=observationHTML(raw);
 assert.ok(html.includes('原文依据')&&html.includes('讲解摘录'));
 assert.ok(html.includes('&lt;img')&&!html.includes('<img'));
 assert.ok(!html.includes('paper_quote')&&!html.includes('message_id'));
 const unknown=observationHTML(JSON.stringify({legacy_payload:{a:'<script>bad()</script>'}}));
 assert.ok(unknown.includes('<details class="evidence-technical">'));
 assert.ok(!unknown.includes('<details open')&&!unknown.includes('<script>'));
 assert.ok(observationHTML('手工记下的感受').includes('手工记下的感受'));
});
test('paper reading actions precede long metadata and separate saved state from mastery',()=>{
 const html=paperDetail({paper:{id:1,title:'Test',links:['javascript:bad()','https://example.org/paper'],keywords:['long tag'],study:{status:'inbox',mastery:'understand',note:'<script>'},evidence_mastery:'unknown'},evidence:[],origins:[],projects:[],impact:{}},'main');
 assert.ok(html.indexOf('data-action="use-paper"')<html.indexOf('id="paper-panel-info"'));
 assert.ok(html.includes('继续学习')&&html.includes('打开原文')&&html.includes('稍后学'));
 assert.ok(html.includes('不会自动读取 PDF')&&!html.includes('href="javascript:'));
 assert.ok(html.includes('能理解')&&html.includes('尚无掌握验证'));
});
test('time dividers describe continuity instead of claiming a new isolated conversation',()=>{
 const html=newChatDivider({created_at:'2026-11-20T10:00:00Z'});
 assert.ok(html.includes('<time datetime=')&&html.includes('仍沿用当前对话空间'));
 assert.match(html, /\d{2}:\d{2}/);
 assert.ok(!html.includes('继续对话'));
 assert.equal(newChatDivider({created_at:'invalid'}),'');
 assert.ok(!html.includes('新对话'));
});
test('compact agenda keeps the next event discoverable and opens its actual day',()=>{
 const packet={today:'2026-11-20',items:[{id:'event',title:'答辩 <img>',starts_at:'2026-11-26',days_until:6}]};
 const html=widgetHTML(packet,false);
 assert.ok(html.includes('aria-expanded="false"')&&html.includes('agenda-widget-body" hidden'));
 assert.ok(html.includes('agenda-widget-summary" data-agenda-day="2026-11-26"'));
 assert.ok(html.includes('答辩 &lt;img&gt;')&&!html.includes('<img>'));
 assert.ok(widgetHTML(packet,true).includes('aria-expanded="true"'));
});
