import {escape as esc,markdown} from './markdown.mjs';
import {timestampLabel} from './timeline.mjs';
export const readingStates={inbox:'待整理',later:'待学',reading:'在学',read:'已读',archived:'已归档'};
export const masteryStates={unknown:'未评估',aware:'已了解',understand:'能理解',explain:'能讲清',apply:'能应用'};
export const eventNames={explained:'助手讲解',discussed:'参与讨论',attempted:'尝试实践',self_report:'用户自述',demonstrated_explanation:'讲解表现',demonstrated_implementation:'实现表现',demonstrated_application:'应用表现'};
export const evidenceLevels={unknown:'尚无掌握验证',can_explain:'有讲解表现记录',can_implement:'有实现表现记录',can_apply:'有应用表现记录'};
export const stateOptions=(values,selected)=>Object.entries(values).map(([v,label])=>`<option value="${v}"${selected===v?' selected':''}>${label}</option>`).join('');
const evidenceFields=[['paper_quote','原文依据'],['explanation_quote','讲解摘录'],['user_quote','用户表达'],['content','记录内容'],['note','补充说明']];
function evidenceValue(raw){
 try{return typeof raw==='string'?JSON.parse(raw):raw;}catch{return raw;}
}
export function observationText(raw){
 const value=evidenceValue(raw);
 if(value && typeof value==='object'){
  if(typeof value.content==='string')return value.content;
  const known=evidenceFields.filter(([key])=>typeof value[key]==='string').map(([key,label])=>label+'：'+value[key]);
  return known.join('\n\n')||'这条记录保存了结构化证据。';
 }
 return String(value??'');
}
export function observationHTML(raw){
 const value=evidenceValue(raw);
 if(value && typeof value==='object'){
  const known=evidenceFields.filter(([key])=>typeof value[key]==='string');
  if(known.length)return `<dl class="learning-observation">${known.map(([key,label])=>`<div><dt>${label}</dt><dd>${esc(value[key])}</dd></div>`).join('')}</dl>`;
  return `<p class="fineprint">这条记录保存了结构化证据。</p><details class="evidence-technical"><summary>技术详情</summary><pre>${esc(JSON.stringify(value,null,2))}</pre></details>`;
 }
 return `<p class="memory-body">${esc(String(value??''))}</p>`;
}
function evidenceCard(e){
 const date=timestampLabel(e.created_at);
 return `<article class="study-evidence"><strong>${esc(e.technology)}${e.method?' · '+esc(e.method):''}</strong><span class="row-meta">${esc(eventNames[e.event]||'学习记录')}${date?' · '+esc(date):''}</span>${observationHTML(e.evidence)}</article>`;
}
function noteSources(n){
 const sources=n.source_messages||[{item_id:n.item_id,message_id:n.assistant_message_id}];
 const link=(source,label)=>`<a class="text-link" href="/?item=${encodeURIComponent(source.item_id)}&amp;message=${Number(source.message_id)}">${label} ↗</a>`;
 if(sources.length<=1)return link(sources[0]||{item_id:n.item_id,message_id:n.assistant_message_id},'原始讨论');
 return `<details class="paper-note-origins"><summary>原始来源 ${Number(n.source_count||sources.length)}</summary>${Number(n.source_count)>sources.length?'<span>展示最近的来源</span>':''}${sources.map((source,i)=>link(source,'讨论 '+(i+1))).join('')}</details>`;
}
export function discussionNotesHTML(packet={notes:[],total:0},{markLatest=false}={}){
 const states={discussed:'已讨论',questioned:'待厘清',self_reported:'用户自述'};
 return `<div class="paper-discussion-list">${packet.notes.map((n,i)=>`<details id="paper-note-${Number(n.id||n.assistant_message_id)}" class="paper-discussion" name="paper-notebook"><summary><div class="paper-discussion-heading"><strong>${esc(n.topic)}</strong><div class="paper-discussion-meta"><span class="discussion-state ${n.user_state==='questioned'?'is-questioned':''}">${esc(states[n.user_state]||'已讨论')}</span><time>${esc(timestampLabel(n.discussed_at||n.created_at))}</time>${markLatest&&i===0?'<span class="discussion-latest">最近</span>':''}</div></div></summary><div class="paper-discussion-body">${n.user_quote?`<blockquote class="discussion-user"><span>我的理解与疑问</span><p>${esc(n.user_quote)}</p></blockquote>`:''}<div class="paper-topics">${(n.topics||[]).map(t=>`<span>${esc(t)}</span>`).join('')}</div><div class="answer discussion-note-content">${markdown(n.note)}</div><footer class="paper-note-source"><span title="来自原对话，尚未核验论文原文">讨论要点 · 原文待核对</span>${noteSources(n)}</footer></div></details>`).join('')}</div>${packet.next_before?`<button type="button" class="subtle" data-discussion-before="${Number(packet.next_before)}">更早的笔记</button>`:''}`;
}
export function studyPanel(value){
 const s=value.paper.study,discussions=value.discussions||{notes:[],total:0};
 return `${discussions.total?`<div id="paper-discussions">${discussionNotesHTML(discussions,{markLatest:true})}</div>`:'<div class="paper-notes-empty"><strong>还没有讨论笔记</strong><p>有值得复习的新内容时，lolo 会整理到这里。</p></div>'}
 ${s?.note?`<section class="paper-personal-note"><div class="paper-section-heading"><h3>我的笔记</h3><button type="button" class="subtle" data-open-study>编辑</button></div><p class="memory-body">${esc(s.note)}</p></section>`:s?'<button type="button" class="subtle paper-add-note" data-open-study>＋ 写下我的笔记</button>':''}`;
}
export function studyEditor(value){
 const p=value.paper,s=p.study;if(!s)return '';
 return `<form id="paper-study-form" class="paper-study"><div class="study-fields"><div><label for="study-status">阅读状态</label><select id="study-status">${stateOptions(readingStates,s.status)}</select></div><div><label for="study-mastery">掌握自评</label><select id="study-mastery">${stateOptions(masteryStates,s.mastery)}</select></div></div><label for="study-note">我的笔记</label><textarea id="study-note" maxlength="3000" rows="3" placeholder="想学什么、哪里还没理解…">${esc(s.note)}</textarea><div class="library-actions"><button type="submit" class="primary">保存</button><span class="fineprint">${esc(evidenceLevels[p.evidence_mastery]||'尚无掌握验证')}</span></div><p id="study-feedback" class="fineprint" role="status"></p></form>`;
}
export function studyEvidence(value){
 const evidence=value.evidence||[];
 return evidence.length?evidence.map(evidenceCard).join(''):'<p class="fineprint">还没有学习依据记录。</p>';
}
