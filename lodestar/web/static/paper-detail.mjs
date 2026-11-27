import {escape as esc,safeUrl} from './markdown.mjs';
import {readingStates,masteryStates,studyPanel,studyEditor,studyEvidence} from './paper-study.mjs';
import {impactPanel} from './impact.mjs';

const depthNames={metadata:'元数据',abstract:'摘要',method:'方法段落',experiments:'实验段落',full:'有界全文证据'};
const priorityNames={high:'高',normal:'普通',low:'低'};
const relevanceNames={unassessed:'待判断',high:'高度相关',medium:'中等相关',low:'低相关',adopted:'已采用',rejected:'不采用'};
const action=(name,label,extra='')=>`<button type="button" class="subtle" data-action="${name}" ${extra}>${label}</button>`;

export function paperDetail(value){
 const p=value.paper,s=p.study;
 const links=[...new Set([p.canonical_url,...(p.links||[])].filter(safeUrl))];
 const people=(p.authors||[]).join(' · ');
 const meta=[p.published_year,p.venue,people].filter(Boolean).join(' · ');
 const count=Number(value.discussions?.total||0);
 const relation=value.project;
 const projects=value.projects||[];
 const origins=[...new Map((value.origins||[]).filter(o=>o.message_id).map(o=>[o.item_id+':'+o.message_id,o])).values()];
 const originLinks=origins.map(o=>`<a class="related-task" href="/?item=${encodeURIComponent(o.item_id)}&amp;message=${Number(o.message_id)}">${esc(o.label||'原始讨论')} ↗</a>`).join('');
 const projectSection=projects.length||relation?`<section class="paper-info-section"><h3>所属项目</h3>${projects.map(r=>`<p class="paper-project-name">${esc(r.project_name)}</p>`).join('')}${relation?`<dl class="paper-info-facts"><div><dt>阅读资料</dt><dd>${esc(depthNames[relation.reading_depth]||relation.reading_depth||'未记录')}</dd></div><div><dt>优先级</dt><dd>${esc(priorityNames[relation.priority]||relation.priority||'普通')}</dd></div><div><dt>相关性</dt><dd>${esc(relevanceNames[relation.relevance]||relation.relevance||'待判断')}</dd></div></dl>${relation.note?`<p class="memory-body">${esc(relation.note)}</p>`:''}${relation.tags?.length?`<p class="paper-tags">${relation.tags.map(t=>`<i>${esc(t)}</i>`).join('')}</p>`:''}`:''}</section>`:'';
 return `<div class="paper-detail" data-paper-id="${Number(p.id)}">
  <header class="paper-detail-heading"><h2>${esc(p.title)}</h2>${meta?`<p class="paper-byline">${esc(meta)}</p>`:''}
   ${s?`<div class="paper-progress"><span class="paper-status" title="lolo 根据实际学习讨论自动记录；可在论文资料中调整">${esc(readingStates[s.status]||'待整理')}</span><span class="paper-auto-label">自动记录</span>${s.mastery&&s.mastery!=='unknown'?`<span class="paper-self-assessment">自评：${esc(masteryStates[s.mastery]||s.mastery)}</span>`:''}</div>`:''}
   <div class="paper-primary-actions"><button type="button" class="primary" data-action="use-paper" title="带上论文资料继续对话，不会自动读取 PDF">继续学习</button>${links.length?`<a class="secondary" href="${esc(links[0])}" target="_blank" rel="noopener noreferrer">打开原文 ↗</a>`:''}</div>
  </header>
  <div class="paper-detail-tabs" role="tablist" aria-label="论文内容"><button type="button" id="paper-tab-notes" role="tab" data-paper-tab="notes" aria-selected="true" aria-controls="paper-panel-notes">学习笔记${count?` <span>${count}</span>`:''}</button><button type="button" id="paper-tab-info" role="tab" data-paper-tab="info" aria-selected="false" aria-controls="paper-panel-info" tabindex="-1">论文资料</button></div>
  <section id="paper-panel-notes" class="paper-detail-panel" role="tabpanel" aria-labelledby="paper-tab-notes">${studyPanel(value)}</section>
  <section id="paper-panel-info" class="paper-detail-panel" role="tabpanel" aria-labelledby="paper-tab-info" hidden>
   <section class="paper-info-section"><div class="paper-section-heading"><h3>基本信息</h3>${action('edit-paper','编辑资料')}</div><dl class="paper-info-facts">${people?`<div><dt>作者</dt><dd>${esc(people)}</dd></div>`:''}${p.published_year?`<div><dt>年份</dt><dd>${Number(p.published_year)}</dd></div>`:''}${p.venue?`<div><dt>发表</dt><dd>${esc(p.venue)}</dd></div>`:''}${links.length?`<div><dt>来源</dt><dd>${links.map((link,i)=>`<a class="text-link repository-link" href="${esc(link)}" target="_blank" rel="noopener noreferrer">${i?'备用链接 ↗':esc(link.replace(/^https:\/\//,''))+' ↗'}</a>`).join('<br>')}</dd></div>`:''}</dl>${p.keywords?.length?`<p class="paper-tags">${p.keywords.map(t=>`<i>${esc(t)}</i>`).join('')}</p>`:''}</section>
   ${projectSection}
   ${s?`<section class="paper-info-section"><div class="paper-section-heading"><h3>阅读状态与我的笔记</h3>${action('study-later',s.status==='later'?'已加入待学':'稍后学',s.status==='later'?'disabled':'')}</div>${studyEditor(value)}</section>`:''}
   <details id="paper-learning-evidence" class="paper-info-disclosure"><summary>学习依据 <span>${(value.evidence||[]).length}</span></summary>${studyEvidence(value)}${originLinks?`<h4>相关对话</h4>${originLinks}`:''}</details>
   <details id="paper-citation-metrics" class="paper-info-disclosure"><summary>引用指标</summary>${impactPanel(value.impact||{})}</details>
  </section>
 </div>`;
}

export function selectPaperTab(root,name,{focus=false}={}){
 const selected=name==='info'?'info':'notes';
 for(const button of root.querySelectorAll('[data-paper-tab]')){
  const active=button.dataset.paperTab===selected;
  button.setAttribute('aria-selected',String(active));button.tabIndex=active?0:-1;
  if(active&&focus)button.focus();
 }
 for(const panel of root.querySelectorAll('.paper-detail-panel'))panel.hidden=panel.id!==`paper-panel-${selected}`;
}

export function paperViewState(root){
 const scroll=root.closest?.('.library-scroll');
 const drafts={};
 for(const id of ['study-note','study-status','study-mastery']){
  const field=root.querySelector('#'+id);if(!field)continue;
  const original=field.tagName==='TEXTAREA'?field.defaultValue:[...field.options].find(o=>o.defaultSelected)?.value;
  if(field.value!==original)drafts[id]=field.value;
 }
 return {paperId:root.querySelector('.paper-detail')?.dataset.paperId,
  tab:root.querySelector('[data-paper-tab][aria-selected="true"]')?.dataset.paperTab||'notes',
  open:[...root.querySelectorAll('details[id][open]')].map(e=>e.id),drafts,
  scrollTop:scroll?.classList.contains('detail-visible')?scroll.scrollTop:undefined};
}

export function restorePaperView(root,state){
 if(!state||root.querySelector('.paper-detail')?.dataset.paperId!==state.paperId)return;
 selectPaperTab(root,state.tab);
 for(const element of root.querySelectorAll('details[id]'))element.open=state.open.includes(element.id);
 for(const [id,value] of Object.entries(state.drafts||{})){
  const field=root.querySelector('#'+id);if(field)field.value=value;
 }
}

export function openStudyEditor(root){
 selectPaperTab(root,'info');
 const editor=root.querySelector('#study-note');
 editor?.scrollIntoView({block:'center'});editor?.focus({preventScroll:true});
}

export function paperTabKey(root,event){
 const current=event.target.closest('[data-paper-tab]');
 if(!current||!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
 event.preventDefault();
 const name=event.key==='Home'?'notes':event.key==='End'?'info':current.dataset.paperTab==='notes'?'info':'notes';
 selectPaperTab(root,name,{focus:true});
}
