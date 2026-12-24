import {escape as esc,markdown,safeUrl} from './markdown.mjs';
import {referenceHTML} from './quote.mjs';
import {timestampLabel} from './timeline.mjs';
export const readingStates={inbox:'待整理',later:'待学',reading:'在学',read:'已读',archived:'已归档'};
export const masteryStates={unknown:'无手动自评',aware:'已了解',understand:'能理解',explain:'能讲清',apply:'能应用'};
export const eventNames={explained:'助手讲解',discussed:'参与讨论',attempted:'尝试实践',self_report:'用户自述',demonstrated_explanation:'讲解表现',demonstrated_implementation:'实现表现',demonstrated_application:'应用表现'};
export const evidenceLevels={unknown:'尚无掌握验证',can_explain:'有讲解表现记录',can_implement:'有实现表现记录',can_apply:'有应用表现记录'};
export const stateOptions=(values,selected)=>Object.entries(values).map(([v,label])=>`<option value="${v}"${selected===v?' selected':''}>${label}</option>`).join('');
export function paperAssessment(p){
 const s=p.study;
 if(p.assessment?.label)return p.assessment.label;
 if(!s)return '';
 if(s.mastery!=='unknown'&&masteryStates[s.mastery])return '自评 · '+masteryStates[s.mastery];
 if(s.status==='reading')return '已开始学习 · 掌握待验证';
 if(s.status==='read')return '已读 · 掌握待验证';
 return '尚无学习记录';
}
const learningDay = new Intl.DateTimeFormat('sv-SE',{year:'numeric',month:'2-digit',day:'2-digit'});
export function learningDate(value){
 return value && Number.isFinite(Date.parse(value)) ? learningDay.format(new Date(value)) : '';
}
export function paperMastery(paper){
 const mastery=paper.study?.mastery;
 const selfAssessment=mastery!=='unknown' && masteryStates[mastery];
 const evidence=paper.evidence_mastery!=='unknown' && evidenceLevels[paper.evidence_mastery];
 return {label:selfAssessment ? '自评 · '+selfAssessment : evidence || '待验证',rated:Boolean(selfAssessment || evidence)};
}
const evidenceFields=[['paper_quote','原文依据'],['explanation_quote','讲解摘录'],['user_quote','用户表达'],['content','记录内容'],['note','补充说明']];
function evidenceValue(raw){
 try{return typeof raw==='string'?JSON.parse(raw):raw;}catch{return raw;}
}
export function observationHTML(raw){
 const value=evidenceValue(raw);
 if(value && typeof value==='object'){
  const known=evidenceFields.filter(([key])=>typeof value[key]==='string');
  if(known.length)return `<dl class="learning-observation">${known.map(([key,label])=>`<div><dt>${label}</dt><dd>${esc(value[key])}</dd></div>`).join('')}</dl>`;
  return '';
 }
 return `<p class="memory-body">${esc(String(value??''))}</p>`;
}
function evidenceCard(e){
 const content=observationHTML(e.evidence);
 if(!content)return '';
 const date=timestampLabel(e.created_at);
 return `<article class="study-evidence"><strong>${esc(e.technology)}${e.method?' · '+esc(e.method):''}</strong><span class="row-meta">${esc(eventNames[e.event]||'学习记录')}${date?' · '+esc(date):''}</span>${content}</article>`;
}
function noteSources(n){
 const sources=n.source_messages||[{item_id:n.item_id,message_id:n.assistant_message_id}];
 const link=(source,label)=>`<a class="text-link" href="/?item=${encodeURIComponent(source.item_id)}&amp;message=${Number(source.message_id)}">${label} ↗</a>`;
 if(!sources.length)return '';
 if(sources.length===1)return link(sources[0],'查看原对话');
 return `<details class="paper-note-origins"><summary>相关对话 · ${Number(n.source_count||sources.length)} 条</summary>${Number(n.source_count)>sources.length?'<span>最近的对话</span>':''}${sources.map((source,i)=>link(source,'对话 '+(i+1))).join('')}</details>`;
}
export function paperEvidenceHTML(note){
 const entries=(note.paper_evidence||[]).filter(entry=>safeUrl(entry.url));
 if(!entries.length)return '<span class="paper-evidence-pending">原文待核对</span>';
 return `<details class="paper-evidence"><summary>查看原文摘录 · ${entries.length} 条</summary>
  ${entries.map(entry=>`<div class="paper-evidence-entry">
    <strong>${esc(entry.claim)}</strong><blockquote>${referenceHTML(entry.quote)}</blockquote>
    ${entry.location?`<span>${esc(entry.location)} · </span>`:''}<a class="text-link" href="${esc(safeUrl(entry.url))}" target="_blank" rel="noopener noreferrer">${entry.read_depth==='abstract'?'查看论文摘要':'打开论文原文'} ↗</a>
  </div>`).join('')}</details>`;
}
// Only the selected note crosses the page boundary. Treat summaries and evidence separately.
export function methodReference(paper,note) {
  const sources=(note.paper_evidence||[]).filter(e=>safeUrl(e.url)&&e.quote).slice(0,4);
  const evidence=sources.map(e=>[
    e.read_depth==='abstract'?'摘要摘录':'原文摘录', e.location, safeUrl(e.url), e.quote
  ].filter(Boolean).join(' · '));
  return [
    '论文：'+paper.title, safeUrl(paper.canonical_url),
    '学习主题：'+note.topic,
    '学习笔记（整理内容，需与论文核对）',note.note,
    ...evidence,
    sources.length?'':'本条笔记没有附原文摘录，不能据此确认论文的实验结论。'
  ].filter(Boolean).join('\n');
}

// Break up a long plain introduction without touching Markdown blocks after it.
export function noteHTML(text){
 const source=String(text??'');
 const intro=source.split('\n\n',1)[0];
 if(intro.length<150 || /[\n`$*#|>\[\\]|==|https?:\/\//i.test(intro))return markdown(source);
 const paragraphs=[];
 let current='';
 for(const sentence of intro.split(/(?<=[。！？])|(?<=[.!?])(?=\s)/u)){
  current+=sentence;
  if(current.length>=64){paragraphs.push(current);current='';}
 }
 if(current)paragraphs.push(current);
 return paragraphs.map(part=>'<p>'+esc(part)+'</p>').join('')+markdown(source.slice(intro.length));
}

export function discussionNotesHTML(packet={notes:[],total:0},{markLatest=false}={}){
 const states={discussed:'已讨论',questioned:'待厘清',self_reported:'用户自述'};
 return `<div class="paper-discussion-list">${packet.notes.map((n,i)=>`<details id="paper-note-${Number(n.id||n.assistant_message_id)}" class="paper-discussion" name="paper-notebook"><summary><div class="paper-discussion-heading"><strong>${esc(n.topic)}</strong><div class="paper-discussion-meta">${states[n.user_state]?`<span class="discussion-state ${n.user_state==='questioned'?'is-questioned':''}">${esc(states[n.user_state])}</span>`:''}<time>${esc(timestampLabel(n.discussed_at||n.created_at))}</time>${markLatest&&i===0?'<span class="discussion-latest">最近</span>':''}</div></div></summary><div class="paper-discussion-body">
 <div class="paper-topic-tools"><div class="paper-topics">${(n.topics||[]).map(t=>`<span>${esc(t)}</span>`).join('')}</div>
 ${Number(n.id)>0?`<button type="button" class="subtle" data-apply-topic="${Number(n.id)}">用于项目</button>`:''}
 ${n.edit_version?`<button type="button" class="subtle" data-edit-paper-note="${Number(n.id)}">编辑笔记</button>`:''}</div>
 <div class="answer discussion-note-content" data-note-content>${noteHTML(n.note)}</div><footer class="paper-note-source"><div class="paper-note-evidence">${paperEvidenceHTML(n)}</div><div class="paper-note-refs">${noteSources(n)}${n.user_quote?`<details><summary>我的理解与疑问</summary><p>${esc(n.user_quote)}</p></details>`:''}</div></footer></div></details>`).join('')}</div>${packet.next_before?`<button type="button" class="subtle" data-discussion-before="${Number(packet.next_before)}">更早的笔记</button>`:''}`;
}
export function clipHTML(clip){
 const id=Number(clip.id), ready=clip.status==='ready';
 const title=ready?clip.title:clip.status==='pending'?'LOLO 正在整理':'摘录待整理';
 return `<details id="paper-clip-${id}" class="paper-discussion"><summary><div class="paper-discussion-heading"><strong>${esc(title)}</strong><div class="paper-discussion-meta"><time>${esc(timestampLabel(clip.created_at))}</time></div></div></summary>
  <div class="paper-discussion-body">${ready?`<div class="paper-topic-tools"><button type="button" class="subtle" data-edit-paper-note="clip:${id}">编辑笔记</button></div><div class="answer discussion-note-content" data-note-content>${noteHTML(clip.note)}</div>`:
  clip.status==='pending'?'<p class="fineprint">摘录已保留，整理好后会显示在这里。</p>':`<button type="button" class="secondary" data-retry-clip="${id}">让 LOLO 整理</button>`}
  <footer class="paper-note-source"><details class="paper-clip-selection"><summary>查看选段</summary><p>${esc(clip.selection)}</p></details><a class="text-link" href="/history?item=${encodeURIComponent(clip.item_id)}&amp;message=${Number(clip.message_id)}">查看原对话 ↗</a></footer></div></details>`;
}
export function studyPanel(value){
 const s=value.paper.study,discussions=value.discussions||{notes:[],total:0},clips=value.clips||[];
 return `${discussions.total||clips.length?`<div id="paper-discussions">
 ${clips.length?`<div class="paper-discussion-list paper-clips">${clips.map(clipHTML).join('')}</div>`:''}
 ${discussions.total?discussionNotesHTML(discussions,{markLatest:!clips.length}):''}</div>`:'<div class="paper-notes-empty"><strong>还没有讨论笔记</strong><p>有值得复习的新内容时，lolo 会整理到这里。</p></div>'}
 ${s?`<section class="paper-personal-note" id="paper-personal-note"><div class="paper-section-heading"><h3 tabindex="-1">我的笔记</h3><button type="button" class="subtle" data-edit-paper-note="personal">${s.note?'编辑笔记':'写笔记'}</button></div>${s.note?'':'<p class="fineprint">写下自己的理解、疑问和想法。</p>'}<div class="answer" data-note-content>${noteHTML(s.note)}</div></section>`:''}`;
}
export function studyEditor(value){
 const s=value.paper.study;if(!s)return '';
 return `<form id="paper-study-form" class="paper-study"><div class="study-fields"><div><label for="study-status">阅读状态</label><select id="study-status">${stateOptions(readingStates,s.status)}</select></div><div><label for="study-mastery">掌握自评</label><select id="study-mastery">${stateOptions(masteryStates,s.mastery)}</select></div></div><div class="paper-study-actions"><button type="submit" class="primary" disabled>保存学习状态</button></div><p id="study-feedback" class="fineprint" role="status"></p></form>`;
}
export function studyEvidence(value){
 return (value.evidence||[]).map(evidenceCard).filter(Boolean);
}
