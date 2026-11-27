import test from 'node:test';
import assert from 'node:assert/strict';
import {paperDetail,selectPaperTab,paperTabKey,paperViewState,restorePaperView} from '../lodestar/web/static/paper-detail.mjs';

const paper={id:84,title:'Unlimited OCR Works',published_year:2026,authors:[],links:['https://arxiv.org/abs/2606.23050'],
 study:{status:'reading',mastery:'unknown',note:''}};
const notebook={total:1,notes:[{topic:'OCR 方法比较',item_id:'main',assistant_message_id:545,
 note:'具体讨论',user_state:'questioned',user_quote:'还没听懂',topics:[]}]};

test('paper arrival prioritizes continuing study and a closed notebook index',()=>{
 const html=paperDetail({paper,discussions:notebook});
 assert.ok(html.includes('继续学习')&&html.includes('打开原文'));
 assert.ok(html.includes('自动记录')&&html.includes('待厘清')&&html.includes('最近'));
 assert.ok(html.includes('aria-selected="true" aria-controls="paper-panel-notes"'));
 assert.match(html,/id="paper-panel-info"[^>]*hidden/);
 assert.doesNotMatch(html,/<details[^>]*\sopen(?:\s|>)/);
 assert.ok(!html.includes('作者待补充')&&!html.includes('自评：未评估'));
 const first=html.slice(0,html.indexOf('id="paper-panel-info"'));
 assert.ok(!first.includes('paper-study-form')&&!first.includes('引用影响力'));
});

test('empty papers retain a clear start and do not fabricate previous learning',()=>{
 const html=paperDetail({paper});
 assert.ok(html.includes('还没有讨论笔记')&&html.includes('继续学习'));
 assert.ok(!html.includes('最近')&&!html.includes('所属项目'));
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
