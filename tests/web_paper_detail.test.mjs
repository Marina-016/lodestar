import test from 'node:test';
import assert from 'node:assert/strict';
import {paperCitation,paperDetail,selectPaperTab,paperTabKey,paperViewState,restorePaperView} from '../lodestar/web/static/paper-detail.mjs';

const paper={id:84,title:'Unlimited OCR Works',published_year:2026,authors:[],links:['https://arxiv.org/abs/2606.23050'],
 study:{status:'reading',mastery:'unknown',note:''}};
const notebook={total:1,notes:[{topic:'OCR 方法比较',item_id:'main',assistant_message_id:545,
 note:'具体讨论',user_state:'questioned',user_quote:'还没听懂',topics:[]}]};

test('paper arrival prioritizes continuing study and a closed notebook index',()=>{
 const html=paperDetail({paper,discussions:notebook});
 assert.ok(html.includes('继续学习')&&html.includes('打开原文'));
 assert.ok(html.includes('在学')&&html.includes('待厘清')&&html.includes('最近'));
 assert.ok(html.includes('aria-selected="true" aria-controls="paper-panel-notes"'));
 assert.match(html,/id="paper-panel-info"[^>]*hidden/);
 assert.doesNotMatch(html,/<details[^>]*\sopen(?:\s|>)/);
 assert.ok(!html.includes('作者待补充')&&!html.includes('自评：未评估'));
 const first=html.slice(0,html.indexOf('id="paper-panel-info"'));
 assert.ok(first.includes('paper-study-form')&&!first.includes('引用指标'));
 const info=html.slice(html.indexOf('id="paper-panel-info"'));
 assert.ok(!info.includes('paper-study-form')&&info.includes('引用指标'));
});

test('empty papers retain a clear start and do not fabricate previous learning',()=>{
 const html=paperDetail({paper});
 assert.ok(html.includes('还没有讨论笔记')&&html.includes('继续学习'));
 assert.ok(!html.includes('discussion-latest')&&!html.includes('所属项目'));
 assert.match(html,/<dt>最近学习<\/dt><dd>尚无记录<\/dd>/);
});

function surface(id='84'){
 const tabs=['notes','info'].map(name=>({dataset:{paperTab:name},attributes:{'aria-selected':String(name==='notes')},
   setAttribute(k,v){this.attributes[k]=v;},focus(){this.focused=true;},closest(){return this;}}));
 const panels=['notes','info'].map(name=>({id:'paper-panel-'+name,hidden:name==='info'}));
 const fields={
  'study-note':{tagName:'TEXTAREA',defaultValue:'已保存',value:'已保存'},
  'study-status':{tagName:'SELECT',value:'reading',options:[{value:'reading',defaultSelected:true}]},
  'study-mastery':{tagName:'SELECT',value:'unknown',options:[{value:'unknown',defaultSelected:true}]},
 };
 const disclosures=[{id:'paper-citation-metrics',open:false}];
 const root={
  querySelectorAll(selector){return selector==='[data-paper-tab]'?tabs:selector==='.paper-detail-panel'?panels:selector==='details[id][open]'?disclosures.filter(d=>d.open):disclosures;},
  querySelector(selector){return selector==='.paper-detail'?{dataset:{paperId:id}}:selector.startsWith('[data-paper-tab]')?tabs.find(t=>t.attributes['aria-selected']==='true'):fields[selector.slice(1)];},
 };
 return {root,tabs,panels,fields,disclosures};
}

test('tabs support keyboard navigation and keep inactive content out of the reading path',()=>{
 const s=surface();let prevented=0;
 paperTabKey(s.root,{target:s.tabs[0],key:'ArrowRight',preventDefault(){prevented++;}});
 assert.equal(s.tabs[1].attributes['aria-selected'],'true');assert.equal(s.tabs[1].tabIndex,0);
 assert.equal(s.tabs[0].tabIndex,-1);assert.equal(s.tabs[1].focused,true);
 assert.deepEqual(s.panels.map(p=>p.hidden),[true,false]);
 paperTabKey(s.root,{target:s.tabs[1],key:'Home',preventDefault(){prevented++;}});
 assert.deepEqual(s.panels.map(p=>p.hidden),[false,true]);assert.equal(prevented,2);
 selectPaperTab(s.root,'unknown');assert.equal(s.tabs[0].attributes['aria-selected'],'true');
});

test('refresh restores the same paper panel, open evidence and unsaved edits without leaking them to other papers',()=>{
 const initial=surface();selectPaperTab(initial.root,'info');
 initial.fields['study-note'].value='';initial.disclosures[0].open=true;
 const saved=paperViewState(initial.root);
 assert.equal(saved.drafts['study-note'],'');
 const refreshed=surface();restorePaperView(refreshed.root,saved);
 assert.equal(refreshed.panels[1].hidden,false);assert.equal(refreshed.disclosures[0].open,true);
 assert.equal(refreshed.fields['study-note'].value,'');
 const different=surface('85');restorePaperView(different.root,saved);
 assert.equal(different.panels[1].hidden,true);assert.equal(different.fields['study-note'].value,'已保存');
});

test('paper information distinguishes the recorded dates, assessment and reading status',()=>{
 const withDates={...paper,authors:['Li Chen','Wei Liu'],studied_at:'2026-11-24T08:00:00Z',
   publication:{date:'2026-06-22',kind:'preprint'},keywords:['端到端 OCR'],
   study:{...paper.study,mastery:'explain'}};
 const html=paperDetail({paper:withDates,evidence:[{technology:'缓存',event:'self_report',evidence:'我能讲清缓存的用法'}]});
 assert.match(html,/<dt>arXiv 首投<\/dt><dd><time datetime="2026-06-22">2026-06-22/);
 assert.match(html,/<dt>最近学习<\/dt><dd><time datetime="2026-11-24T08:00:00Z">/);
 assert.match(html,/<dt>学习状态<\/dt>[\s\S]*?data-progress="reading">在学/);
 assert.match(html,/<dt>掌握程度<\/dt>[\s\S]*?data-rated="true"[^>]*>自评 · 能讲清/);
 assert.match(html,/<details id="paper-study-controls"[^>]*>\s*<summary>调整状态与自评/);
 assert.match(html,/<button type="submit" class="primary" disabled>保存学习状态/);
 const [learning,info]=html.split('id="paper-panel-info"');
 assert.match(learning,/学习记录[\s\S]*学习进度[\s\S]*我的笔记[\s\S]*学习依据/);
 assert.doesNotMatch(learning,/<dt>arXiv 首投|data-action="copy-paper-citation"/);
 assert.match(info,/书目信息[\s\S]*引用指标/);
 assert.doesNotMatch(info,/学习依据|调整状态与自评/);
 assert.match(paperDetail({paper}),/<dt>发表年份<\/dt><dd><time datetime="2026">2026/);
 assert.equal(paperCitation(withDates),'Li Chen, Wei Liu. Unlimited OCR Works. 2026. https://arxiv.org/abs/2606.23050');
});
