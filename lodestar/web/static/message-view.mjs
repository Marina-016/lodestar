import { escape as esc, markdown } from './markdown.mjs';
import { referenceHTML } from './quote.mjs';
import { actionHTML } from './actions.mjs';
import { nextStepsHTML, visibleAnswer } from './followups.mjs';
import { sessionDateLabel, timestampLabel } from './timeline.mjs';
import { waitingHTML, responseNotice, answerBody, canContinue } from './response-ui.mjs';
import { icon } from './ui.mjs';

function messageTime(message) {
  const label = timestampLabel(message.created_at);
  return label ? `<time class="message-timestamp" datetime="${esc(message.created_at)}">${esc(label)}</time>` : "";
}
function messageReference(message) {
  const text = message.metadata?.reference_text;
  if (typeof text !== "string" || !text.trim()) return "";
  return `<details class="user-reference"><summary>参考文本 · ${text.trim().length} 字</summary><pre>${referenceHTML(text.trim())}</pre></details>`;
}
export function newChatDivider(message) {
  const date = sessionDateLabel(message.created_at);
  if (!date) return "";
  return `<div class="new-chat-divider" role="separator" tabindex="0" aria-label="${esc(date)}"><time datetime="${esc(message.created_at)}">${esc(date)}</time></div>`;
}
export function userMessage(message, isBusy = false) {
  return `<article class="message message-user" data-message="${esc(message.id)}" tabindex="0">${messageReference(message)}<div class="user-bubble">${esc(message.content)}</div><div class="message-actions user-message-actions">${messageTime(message)}<button class="subtle copy-question" data-id="${esc(message.id)}" title="复制这条问题" aria-label="复制这条问题">${icon("copy")}<span>复制问题</span></button>${!isBusy ? `<button class="subtle delete-message" data-id="${esc(message.id)}" title="删除这一轮问题和回答" aria-label="删除这一轮问题和回答">${icon("trash")}</button>` : ''}</div></article>`;
}
export function notebookReceipt(meta={},messageId){
 const status=meta.paper_notes_status;
 if(status==='pending')return meta.notebook_retrying ? '<span>正在补记…</span>' : '';
 if(status==='error'||status==='cancelled')return `<div class="notebook-unsaved">${icon('paper')}<span>学习记录还没保存</span>
   <button class="subtle" type="button" data-notebook-retry="${esc(messageId)}">再试一次</button></div>`;
 if(status!=='recorded')return '';
 const links=new Map();
 for(const note of meta.paper_notes||[]){
   const paper=Number(note.paper_id),topic=Number(note.topic_id);
   if(paper>0&&topic>0)links.set(paper,{href:'/papers?paper='+paper+'&amp;topic='+topic,label:note.topic ? '笔记 · '+note.topic : '查看笔记'});
 }
 const reading={inbox:'待整理',later:'待学',reading:'在学',read:'已读',archived:'已归档'};
 for(const update of meta.paper_reading_updates||[]){
   const paper=Number(update.paper_id);
   if(update.applied&&paper>0&&!links.has(paper))links.set(paper,{href:'/papers?paper='+paper,label:reading[update.status] ? '学习进度 · '+reading[update.status] : '查看学习进度'});
 }
 if(!links.size)return '';
 return [...links.values()].map(link=>
   `<a class="notebook-open" href="${link.href}">${icon('paper')}<span>${esc(link.label)}</span><span aria-hidden="true">↗</span></a>`).join('');
}

export function replyBody(text, {streaming = false} = {}) {
  if (streaming && /^#{1,4}[ \t]*$/.test(text)) return null;
  const html = markdown(text);
  const prose = text.replace(/\[([^\]\n]+)\]\([^\s)]+\)/g, '$1').trim();
  const width = prose.replace(/\s+/g, ' ').replace(/[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]/gu, '  ').length;
  const structured = /<(?:h[1-4]|pre|figure|table|blockquote|hr)\b|class="(?:diagram-pending|math-display)\b/.test(html);
  const reading = structured || width > 460 || prose.split('\n').filter(line => line.trim()).length > 6;
  return {html, layout: reading ? 'answer-reading' : streaming ? '' : 'answer-bubble'};
}

// Display actual reading depth outside the answer so it never becomes model prose.
export function arxivReceipt(metadata) {
  const papers = new Map();
  for (const event of metadata?.dialogue_events || []) {
    const url = event?.params?.url;
    if(event?.action !== 'read_paper' || typeof url !== 'string' ||
       !/^https:\/\/arxiv\.org\/abs\/\d{4}\.\d{4,5}(?:v[1-9]\d*)?$/.test(url)) continue;
    const depth = event.result?.error ? '' : event.result?.read_depth;
    if(depth !== 'full' && depth !== 'abstract') continue;
    const title = metadata.source_details?.find(p=>p.url===url)?.title || 'arXiv ' + url.split('/').pop();
    if(papers.has(url) && depth === 'abstract') continue;
    papers.set(url, '<a class="arxiv-receipt" target="_blank" rel="noopener noreferrer" href="'+url+'">' +
      icon('book') + '<span>' + esc(title) + '</span><small>' + (depth === 'full' ? '已读正文片段' : '仅摘要') + ' ↗</small></a>');
  }
  return [...papers.values()].slice(0,3).join('');
}

export function assistantHTML({text, error = false, id = "draft", receipts, message = {}, messages, isBusy, referenceCount, historyAfter = 0}) {
  const count = referenceCount;
  const retired = Number(id) <= historyAfter;
  const visible = text && visibleAnswer(text);
  const body = visible ? replyBody(visible) : {html: waitingHTML(), layout: ''};
  let answer = body.html;
  let layout = body.layout;
  if (error || message.kind==='error') {
    layout = '';
    answer=(message.metadata?.partial_answer ? markdown(message.metadata.partial_answer) : '')+
      responseNotice('error',message.metadata || {},retired);
  } else if(message.kind==='cancelled') {
    layout = '';
    const newerQuestion=messages.some(m=>m.role==='user'&&Number(m.id)>Number(id));
    answer=newerQuestion?`<details class="interrupted-answer"><summary>此前未完成的回答</summary>${message.metadata?.partial_answer?markdown(message.metadata.partial_answer):'已停止'}</details>`:(message.metadata?.partial_answer ? markdown(message.metadata.partial_answer) : '')+responseNotice('cancelled',message.metadata || {},retired);
  }
  if (!error && message.metadata?.paper_delivery?.status === 'not_found') {
    answer += '<p class="paper-delivery-status">未找到可核实的论文原文</p>';
  }
  const index = messages.findIndex((entry) => String(entry.id) === String(id));
  const laterMessages = index < 0 ? [] : messages.slice(index + 1);
  const latestAssistant = [...messages].reverse().find((entry) => entry.role === "assistant");
  const latestResponse = id !== "draft" && !isBusy && index >= 0
    && !laterMessages.some((entry) => entry.role === "user")
    && String(latestAssistant?.id) === String(id);
  const followups=latestResponse&&!retired&&!error&&!['error','cancelled'].includes(message.kind)
    ? nextStepsHTML(message.metadata?.suggested_prompts,id) : '';
  const retry = latestResponse ? `<button class="subtle retry-answer" data-id="${esc(id)}" title="重新生成这条回答">${icon("retry")}<span>重新生成</span></button>` : "";
  const resume = latestResponse && canContinue(message, historyAfter) ? `<button class="subtle continue-answer" data-id="${esc(id)}" title="保留已有内容，在这条回答里接着写">${icon("arrow")}<span>继续生成</span></button>` : '';
  const remove = !isBusy ? `<button class="subtle delete-message" data-id="${esc(id)}" title="删除这条回答">${icon("trash")}<span>删除</span></button>` : '';
  const more = retry || remove ? `<details class="message-more"><summary aria-label="更多回答操作" title="更多操作">${icon('more')}</summary><div class="message-action-menu" aria-label="回答操作">${retry}${remove.replace('<span>删除</span>','<span>删除回答</span>')}</div></details>` : '';
  const actions = id === "draft" ? "" : `<div class="message-actions">${resume}<button class="subtle copy-answer" data-id="${esc(id)}" title="复制完整回答">${icon("copy")}<span>复制</span></button><button class="subtle quote-answer" data-id="${esc(id)}" title="将整段回答加入参考文本">${icon("paper")}<span>引用整段</span></button><button class="subtle inspect-answer" data-id="${esc(id)}" title="查看这条回答的引用来源与历史依据">${icon("context")}<span>查看来源</span>${count ? `<span class="source-count">${count}</span>` : ""}</button>${more}</div>`;
  const notebook=id!=='draft'&&!retired&&!error&&!['cancelled','error'].includes(message.kind)
    ? `<div class="notebook-receipt" role="status">${notebookReceipt(message.metadata,id)}</div>` : '';
  return `<article class="message message-assistant ${error ? "message-error" : ""}" data-message="${esc(id)}"${id === "draft" ? "" : ' tabindex="0"'}><div class="assistant-meta"><img class="assistant-avatar" src="/lolo-avatar.png" alt="" width="24" height="24" loading="lazy" decoding="async"><span>lolo</span>${messageTime(message)}</div>${retired ? "" : arxivReceipt(message.metadata)}<div class="answer${layout ? ' '+layout : ''}">${answer}</div><div class="execution">${actionHTML(receipts, { pending: id === "draft" })}</div>${notebook}${followups}${actions}</article>`;
}
