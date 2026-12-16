import {escape as esc,safeUrl} from './markdown.mjs';
import {paperAssessment,paperMastery,learningDate,readingStates,studyPanel,studyEditor,studyEvidence} from './paper-study.mjs';
import {impactPanel} from './impact.mjs';

const depthNames={metadata:'论文基本信息',abstract:'摘要',method:'方法部分',experiments:'实验部分',full:'正文摘录'};
const priorityNames={high:'高',normal:'普通',low:'低'};
const relevanceNames={unassessed:'待判断',high:'高度相关',medium:'中等相关',low:'低相关',adopted:'已采用',rejected:'不采用'};
const fact=(label,html)=>`<div><dt>${label}</dt><dd>${html}</dd></div>`;
const paperLinks=paper=>[...new Set([paper.canonical_url,...(paper.links||[])].map(safeUrl).filter(Boolean))];
const publication=paper=>paper.publication?.date ? paper.publication :
 paper.published_year ? {date:String(paper.published_year),kind:'year'} : null;

export function paperCitation(paper){
 const people=(paper.authors||[]).join(', ');
 const venue=[paper.venue,publication(paper)?.date?.slice(0,4)].filter(Boolean).join(', ');
 const link=paperLinks(paper)[0];
 return [people,paper.title,venue].filter(Boolean).map(part=>part.replace(/[.。]$/,'')+'.').concat(link||[]).join(' ');
}

function sourceLink(url){
 const source=new URL(url);
 const arxiv=source.hostname==='arxiv.org' && source.pathname.match(/^\/(?:abs|pdf)\/(.+)$/);
 const name=arxiv ? 'arXiv '+arxiv[1] : source.hostname==='doi.org' ? 'DOI '+source.pathname.slice(1) : source.hostname+source.pathname;
 return `<a class="paper-info-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(name)} <span aria-hidden="true">↗</span></a>`;
}

function bibliography(paper,links){
 const published=publication(paper);
 const dateLabel=published?.kind==='preprint'?'arXiv 首投':published?.kind==='year'?'发表年份':'发表日期';
 return `<section class="paper-info-card">
   <div class="paper-info-heading"><h3>书目信息</h3><div class="paper-info-actions">
     <button type="button" class="subtle" data-action="copy-paper-citation">复制引用</button>
     <button type="button" class="secondary" data-action="edit-paper">编辑资料</button>
   </div></div>
   <dl class="paper-info-facts">
    ${fact(dateLabel,published?`<time datetime="${esc(published.date)}">${esc(published.date)}</time>`:'未收录')}
    ${paper.authors?.length?fact('作者',esc(paper.authors.join('、'))):''}
    ${paper.venue?fact('发表渠道',esc(paper.venue)):''}
    ${links.length?fact('来源链接',`<div class="paper-info-links">${links.map(sourceLink).join('')}</div>`):''}
   </dl>
   ${paper.keywords?.length?`<div class="paper-info-keywords"><h4>关键词</h4><ul>${paper.keywords.map(term=>`<li>${esc(term)}</li>`).join('')}</ul></div>`:''}
 </section>`;
}

function studyProgress(value){
 const paper=value.paper,study=paper.study;
 if(!study)return '';
 const mastery=paperMastery(paper), date=learningDate(paper.studied_at);
 return `<section class="paper-study-overview" aria-label="学习进度">
   <dl class="paper-study-summary">
     ${fact('学习状态',`<span class="paper-list-tag paper-list-reading" data-progress="${esc(study.status)}">${esc(readingStates[study.status]||'待整理')}</span>`)}
     ${fact('掌握程度',`<span class="paper-list-tag paper-list-mastery" data-rated="${mastery.rated}" title="${esc(paperAssessment(paper))}">${esc(mastery.label)}</span>`)}
     ${fact('最近学习',date?`<time datetime="${esc(paper.studied_at)}">${esc(date)}</time>`:'尚无记录')}
   </dl>
   <details id="paper-study-controls" class="paper-study-controls">
     <summary>调整状态与自评</summary>
     ${studyEditor(value)}
   </details>
 </section>`;
}

function projectCard(projects,relation){
 if(!projects.length&&!relation)return '';
 const tags=(relation?.tags||[]).map(term=>`<i>${esc(term)}</i>`).join('');
 return `<section class="paper-info-card paper-info-project">
   <div class="paper-info-heading"><h3>所属项目</h3></div>
   ${projects.length?`<ul>${projects.map(p=>`<li>${esc(p.project_name)}</li>`).join('')}</ul>`:''}
   ${relation?`<dl class="paper-info-facts">
     ${fact('阅读资料',esc(depthNames[relation.reading_depth]||relation.reading_depth||'未记录'))}
     ${fact('优先级',esc(priorityNames[relation.priority]||'普通'))}
     ${fact('相关性',esc(relevanceNames[relation.relevance]||'待判断'))}
   </dl>`:''}
   ${relation?.note?`<p class="memory-body">${esc(relation.note)}</p>`:''}
   ${tags?`<div class="paper-tags">${tags}</div>`:''}
 </section>`;
}

function disclosure(id,label,value,body){
 return `<div class="paper-info-support">
   <details id="${id}" class="paper-info-disclosure">
     <summary><span>${label}</span><span class="paper-info-summary-value">${value}</span></summary>
     <div class="paper-info-disclosure-body">${body}</div>
   </details>
 </div>`;
}

function learningEvidence(value){
 const origins=[...new Map((value.origins||[]).filter(o=>o.message_id).map(o=>[o.item_id+':'+o.message_id,o])).values()];
 const links=origins.map(o=>`<a class="related-task" href="/?item=${encodeURIComponent(o.item_id)}&amp;message=${Number(o.message_id)}">${esc(o.label||'原始讨论')} ↗</a>`).join('');
 const evidence=studyEvidence(value);
 if(!evidence.length&&!links)return '';
 return disclosure('paper-learning-evidence','学习依据',evidence.length ? evidence.length+' 条' : '',
   evidence.join('')+(links?`<h4>相关对话</h4>${links}`:''));
}

function citationMetrics(impact){
 const indicators=Object.values(impact?.providers||{});
 const status=impact?.supported===false?'暂无数据':indicators.some(p=>p.fetched_at)?'已查询':
  indicators.length?'暂无结果':'尚未查询';
 return disclosure('paper-citation-metrics','引用指标',status,impactPanel(impact||{},{heading:false}));
}

export function paperDetail(value){
 const p=value.paper,links=paperLinks(p);
 const meta=(p.authors?.length?[p.authors.join(' · '),p.venue]:[p.venue]).filter(Boolean).join(' · ');
 const count=Number(value.discussions?.total||0)+(value.clips?.length||0);
 return `<div class="paper-detail" data-paper-id="${Number(p.id)}">
  <header class="paper-detail-heading"><h2>${esc(p.title)}</h2>${meta?`<p class="paper-byline">${esc(meta)}</p>`:''}
   <div class="paper-primary-actions"><button type="button" class="primary" data-action="use-paper">继续学习</button><button type="button" class="secondary" data-action="favorite-paper" aria-pressed="${!!p.favorite}">${p.favorite?'已收藏':'收藏'}</button>${links.length?`<a class="secondary" href="${esc(links[0])}" target="_blank" rel="noopener noreferrer">打开原文 ↗</a>`:''}</div>
  </header>
  <div class="paper-detail-tabs" role="tablist" aria-label="论文内容"><button type="button" id="paper-tab-notes" role="tab" data-paper-tab="notes" aria-selected="true" aria-controls="paper-panel-notes">学习记录${count?` <span title="${count} 条主题笔记">${count}</span>`:''}</button><button type="button" id="paper-tab-info" role="tab" data-paper-tab="info" aria-selected="false" aria-controls="paper-panel-info" tabindex="-1">论文资料</button>${p.canonical_url?.startsWith('https://arxiv.org/abs/')?'<button type="button" id="paper-tab-reader" role="tab" data-paper-tab="reader" aria-selected="false" aria-controls="paper-panel-reader" tabindex="-1">精读</button>':''}</div>
  <section id="paper-panel-notes" class="paper-detail-panel" role="tabpanel" aria-labelledby="paper-tab-notes">
   ${studyProgress(value)}
   ${studyPanel(value)}
   ${learningEvidence(value)}
  </section>
  <section id="paper-panel-info" class="paper-detail-panel" role="tabpanel" aria-labelledby="paper-tab-info" hidden>
   ${bibliography(p,links)}
   ${projectCard(value.projects||[],value.project)}
   ${citationMetrics(value.impact)}
  </section>
  <section id="paper-panel-reader" class="paper-detail-panel" role="tabpanel" aria-labelledby="paper-tab-reader" hidden></section>
 </div>`;
}

export function selectPaperTab(root,name,{focus=false}={}){
 const selected=['reader','info'].includes(name)?name:'notes';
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

export function paperTabKey(root,event){
 const current=event.target.closest('[data-paper-tab]');
 if(!current||!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
 event.preventDefault();
 const names=Array.from(root.querySelectorAll('[data-paper-tab]'),el=>el.dataset.paperTab);
 const i=names.indexOf(current.dataset.paperTab);
 const name=event.key==='Home'?names[0]:event.key==='End'?names.at(-1):names[(i+(event.key==='ArrowLeft'?-1:1)+names.length)%names.length];
 selectPaperTab(root,name,{focus:true});
}
