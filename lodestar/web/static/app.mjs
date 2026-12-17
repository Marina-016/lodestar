import { arxivURL, initializeArxiv, studyDraft } from './arxiv-picker.mjs';
import { actionHTML } from './actions.mjs';
import { agendaHref, initializeAgendaWidget } from './agenda.mjs';
import { initializeOrderedLists } from './composer.mjs';
import { initializeDrafts } from './drafts.mjs';
import { takeEngineeringReference } from './engineering-handoff.mjs';
import { escape as esc, markdown, safeUrl } from "./markdown.mjs";
import { defaultModel } from "./models.mjs";
import { quoteMarkdown } from "./quote.mjs";
import { beginsNewChat, initializeChatBoundaryPreview } from "./timeline.mjs";
import { visibleAnswer } from "./followups.mjs";
import { streamDisplay, scrollFollower, patchStream } from "./stream.mjs";
import { initializeNavigation, initializeMobileNavigation, trapFocus, initializeChatWidth, initializeAppearance, showFormError, clearFormError } from "./navigation.mjs";
import { initializeCompanion } from "./companion.mjs";
import { mountDiagrams } from "./diagrams.mjs";
import { impactReference } from "./impact.mjs";
import { waitingHTML, updateWaiting, answerBody, canContinue } from "./response-ui.mjs";
import { initializeLocalWork } from "./local-work.mjs";
import { initializeTermHelp } from "./term-help.mjs";
import { initializePaperExcerpts } from './paper-excerpts.mjs';
import { $, apiClient, icon } from './ui.mjs';
import { initializeModelSettings } from './model-settings.mjs';
import { initializeContextPanel } from './context-panel.mjs';
import { assistantHTML, newChatDivider, userMessage, notebookReceipt, replyBody } from './message-view.mjs';
initializeNavigation();
initializeChatWidth();
initializeAppearance();
const companion = initializeCompanion({notify:toast});
let activeStream=null, stoppingRunId=null, followupWatch=null, notebookTimer=null;
let followScroll=null, streamViewport=null, viewportFrame=null;
const api = apiClient('请求未完成');
const closeNavigation = initializeMobileNavigation({initialFocus: '#home', keyboard: false});
const reloadPage = $('#reload-page');
let submitting = false;
let state = null,
  itemId = "main",
  generation = 0,
  activeRun = null,
  showArchived = false,
  toastTimer;
const REFERENCE_PASTE_THRESHOLD = 600;
let referenceExpanded = false;
let deletingMessageId = null;
let composingPrompt = false;
initializeOrderedLists($("#prompt"),()=>composingPrompt);
let finishAfterComposition = null;
try {
  itemId = localStorage.getItem("lodestar-item") || "main";
} catch {}
const initialQuery = new URLSearchParams(location.search);
itemId = initialQuery.get('item') || itemId;
let requestedPaperId = Number(initialQuery.get('paper')) || null;
let requestedMessageId = Number(initialQuery.get('message')) || null;
const agenda=initializeAgendaWidget({api,notify:toast,getItemId:()=>itemId,onContext:packet=>{if(state)state.agenda=packet;}});
const localWork=initializeLocalWork({api,getContext:()=>({itemId,active:!!activeRun||!!state?.run&&["queued","running","cancelling"].includes(state.run.status)}),notify:toast});
function choosePaper(url) {
  const prompt = $('#prompt');
  if (!state || prompt.disabled) return toast('当前对话无法编辑，请切换到进行中的任务');
  prompt.value = studyDraft(prompt.value, url);
  prompt.dispatchEvent(new Event('input'));
  drafts.save();
  prompt.focus();
  toast('已加入草稿，发送后开始精读');
}
initializeArxiv({api, current:()=>itemId, choose:choosePaper});
const recordExcerpt=initializePaperExcerpts({api,notify:toast});
const termHelp=initializeTermHelp({api,getContext:()=>({itemId,messages:state?.messages||[],configuration:state?.configuration,activeRun}),quote:insertQuote,record:recordExcerpt});
const chatBoundary = initializeChatBoundaryPreview({element:$('#new-chat-preview'),
  getContext:()=>({previous:state?.messages.at(-1),itemId,
    busy:busy()||['queued','running','cancelling'].includes(state?.run?.status)||['pending','starting'].includes(state?.followup?.status)}),
  renderDivider:newChatDivider,onLayout:()=>scrollBottom()});
const modelSettings = initializeModelSettings({api, getState:()=>state, getItemId:()=>itemId,
  isBusy:busy, reload:load, notify:toast, applySettings(updated) {
    Object.assign(state, {configuration:updated.configuration, reasoning:updated.reasoning,
      enabled:updated.enabled, models:updated.models, model_selection:updated.model_selection});
    state.item.settings = updated.item.settings;
  }});
const contextPanel = initializeContextPanel({api, getState:()=>state, getItemId:()=>itemId,
  reload:load, notify:toast, closeNavigation, projectOptions, taskStatus,
  applyInspection(messages) {
    const full = new Map(messages.map(message=>[String(message.id),message]));
    state.messages = state.messages.map(message=>full.get(String(message.id))||message);
  }});
const labels = {
  optimize_code:'正在核对候选改动',
  await_code_review:'等待你审阅代码差异',
  await_command_approval:"等待你确认命令",
  workspace_info:"正在查看工作目录",
  list_directory:"正在浏览文件",
  search_local_files:"正在搜索本地文件",
  read_file:"正在读取文件",
  write_file:"正在保存文件",
  edit_file:"正在修改文件",
  remove_file:"正在移除文件",
  create_artifact:"正在生成产物",
  review_artifact:"正在检查产物",
  manage_schedule:"正在记录日程",
  update_conversation:"正在整理当前任务",
  run_local_command:"正在运行已批准的命令",
  model_request: "lolo 正在组织回答",
  get_paper_impact: "正在查论文引用指标",
  search_papers: "正在检索论文",
  discover_papers: "正在发现近期论文",
  search_web: "正在搜索网页",
  search_updates: "正在检索近期动态",
  read_paper: "正在阅读论文",
  read_webpage: "正在阅读网页",
  verify_paper: "正在核查发表信息",
  project_context: "正在查看项目资料",
  create_task: "正在派发任务",
  list_tasks: "正在查看任务进度",
  read_task: "正在读取任务结果",
  read_memory: "正在回顾记忆",
  manage_memory: "正在更新记忆",
  record_learning: "正在记录学习反馈",
};
const runLabels = { queued: "排队中", running: "运行中", cancelling: "停止中", completed: "本轮完成", error: "需要重试", cancelled: "已停止", interrupted: "已中断" };
const drafts = initializeDrafts({prompt: $('#prompt'), reference: $('#reference-text'), onRestore() {
  referenceExpanded = false;
  $('#prompt').style.height = 'auto';
  resizePrompt();
  syncReferenceInput();
}});
reloadPage?.addEventListener('click', event => {
  if (submitting) {event.preventDefault();return;}
  drafts.save();
  setStatus('正在刷新当前对话…',true);
});
function projectOptions(value) {
  return '<option value="">未绑定项目</option>' + state.projects.map((p) => `<option value="${p.id}" ${p.id === value ? "selected" : ""}>${esc(p.name)}</option>`).join("");
}
function taskStatus(t) {
  if (t.status !== "active") return t.status === "completed" ? "已完成" : "已归档";
  if (t.run_status === "running" && t.progress) {
    try { return labels[JSON.parse(t.progress)] || "运行中"; } catch {}
  }
  return runLabels[t.run_status] || "待开始";
}
function toast(message,action) {
  const notice=$("#toast");
  notice.textContent = message;
  if(action?.href){
    const link=document.createElement('a');link.href=action.href;link.textContent=action.label;
    notice.append(' ',link);
  }
  notice.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (notice.hidden = true), action?.href ? 8000 : 4500);
}
function setStatus(text, busy = false) {
  companion.status(text, busy);
  if ($("#run-status").textContent !== text) $("#run-status").textContent = text;
  $("#run-status").classList.toggle("busy", busy);
  $("#composer").setAttribute("aria-busy", String(busy));
}
function nearBottom() {
  const el = $("#scroll-area");
  return el.scrollHeight - el.scrollTop - el.clientHeight < 24;
}
function updateLatest() {
  $("#scroll-latest").hidden = !state?.messages.length || (followScroll?.following && nearBottom());
}
function scrollBottom(force = false) {
  if(force) followScroll?.latest();
  else followScroll?.follow();
}
function syncStreamViewport() {
  if(followScroll?.following) {streamViewport?.display.resume();return;}
  if(viewportFrame!==null || !streamViewport) return;
  viewportFrame=requestAnimationFrame(()=>{
    viewportFrame=null;
    if(!streamViewport) return;
    const root=streamViewport.root()?.querySelector('.answer');
    if(!root) return;
    const view=$('#scroll-area').getBoundingClientRect(), tail=root.getBoundingClientRect().bottom;
    if(!followScroll.following && (tail>view.bottom+120 || tail<view.top)) streamViewport.display.pause();
    else streamViewport.display.resume();
  });
}
function readingPosition() {
  const area=$('#scroll-area'), edge=area.getBoundingClientRect().top;
  const message=[...$('#messages').children].find(el=>el.matches('.message') && el.getBoundingClientRect().bottom>edge);
  return {top:area.scrollTop,id:message?.dataset.message,offset:message ? message.getBoundingClientRect().top-edge : 0};
}
function restoreReadingPosition(position) {
  const area=$('#scroll-area');
  const message=position.id && $(`[data-message="${CSS.escape(position.id)}"]`);
  area.scrollTop=message ? area.scrollTop+message.getBoundingClientRect().top-area.getBoundingClientRect().top-position.offset : position.top;
}
function busy() {
  return !!activeRun || submitting;
}
function controls() {
  chatBoundary.update();
  localWork.update();
  termHelp.update();
  const inactive=!state||state.item.status!=='active',paused=state&&!state.enabled&&state.mode!=='mock';
  const queued=['pending','starting'].includes(state?.followup?.status),stopping=activeRun?.status==='cancelling';
  const typed=!!$('#prompt').value.trim();
  reloadPage?.setAttribute('aria-disabled',String(submitting));
  const finishing=activeRun && !['queued','running','cancelling'].includes(activeRun.status);
  $('#send').disabled=submitting||inactive||paused||state?.model_selection?.current_blocked||!typed||queued||stopping||finishing;
  $('#prompt').disabled=inactive;$('#thinking').disabled=!state;$('#model-settings').disabled=!state;
  $('#stop').hidden=(!activeRun||finishing)&&!queued;$('#stop').disabled=submitting||(stopping&&!queued);
  $('#send').classList.toggle('is-busy',submitting);
  $('#send use').setAttribute('href','#i-arrow');
  $('#send').setAttribute('aria-label',activeRun?'补充并重新回答':'发送问题');
  const interrupting=!!activeRun&&!stopping&&!queued;
  $('#send').classList.toggle('is-interrupting',interrupting);
  $('#send .send-label').hidden=!activeRun&&!queued;
  $('#send .send-label').textContent=queued?'补充已收到':stopping?'正在停止':'补充并重新回答';
  $('#send').title=queued?'补充已收到':activeRun?'停止当前回答，按补充要求接着回答':typed?'发送问题':'输入问题';
  $('#prompt').placeholder=activeRun?'可以补充要求，或纠正刚才的问题…':'粘贴 arXiv 链接、编号，或直接提问…';
}
function queuedMessage() {
  if(['error','interrupted'].includes(state?.followup?.status))return `<article class="message message-user queued-message"><div class="user-bubble">${esc(state.followup.message)}</div><small>${esc(state.followup.error)} <button type="button" class="subtle" data-followup-retry>重新填写</button></small></article>`;
  return ['pending','starting'].includes(state?.followup?.status)?`<article class="message message-user queued-message"><div class="user-bubble">${esc(state.followup.message)}</div><small>已补充，正在接续</small></article>`:'';
}
function watchFollowup() {
  const pending=state?.followup;if(!pending||!['pending','starting'].includes(pending.status))return;
  const key=pending.id,id=itemId;if(followupWatch===key)return;followupWatch=key;
  const check=async()=>{
    if(itemId!==id||followupWatch!==key){if(followupWatch===key)followupWatch=null;return;}
    try {
      const data=await api('/api/state?item='+encodeURIComponent(id));
      if(itemId!==id)return;
      if(data.followup&&['pending','starting'].includes(data.followup.status)){setTimeout(check,350);return;}
      followupWatch=null;if(data.run?.id===activeRun?.id&&['queued','running','cancelling'].includes(data.run.status)){state.followup=null;return;}await load(id);
      if(data.followup?.error)setStatus(data.followup.error);
    }catch{setTimeout(check,1200);}
  };setTimeout(check,200);
}
async function stopCurrent() {
  const run=activeRun||{id:state?.followup?.supersedes_run};if(!run.id)return;
  const epoch=generation;stoppingRunId=run.id;
  if(activeRun)activeRun.status='cancelling';controls();setStatus('正在停止…',true);
  try{
    await api('/api/cancel',{item:itemId,run:run.id});
    if(epoch!==generation)return;
    state.followup=null;followupWatch=null;controls();
  }catch(error){setStatus(error.message);}
}

function referenceText() {
  return $("#reference-text").value.trim();
}
function syncReferenceInput() {
  const text = referenceText();
  $("#reference-input").hidden = !referenceExpanded && !text;
  $("#reference-count").textContent = text ? `${text.length} / 24000 字` : "";
  $('#reference-text').hidden = !referenceExpanded;
  $('#reference-preview').hidden = referenceExpanded;
  $('#reference-preview').textContent = text ? text.replace(/^>\s?/gm,'').replace(/\s+/g,' ').slice(0,180) : '添加需要参考的文字';
  $('#toggle-reference').textContent = referenceExpanded ? '收起' : '展开';
  $('#toggle-reference').setAttribute('aria-expanded',String(referenceExpanded));
  $('#toggle-reference').title = referenceExpanded ? '收起编辑区，内容保留并随本次问题发送' : '展开并编辑参考文本';
}
function showReferenceInput() {
  referenceExpanded = true;
  syncReferenceInput();
  $("#reference-text").focus();
}
function appendReference(text) {
  const incoming = String(text || "").trim();
  if (!incoming) return false;
  const field = $("#reference-text"), current = field.value.trim();
  const next = current ? `${current}\n\n${incoming}` : incoming;
  if (next.length > 24000) {
    toast("参考文本最多 24000 字，请删减后再添加");
    return false;
  }
  field.value = next;
  referenceExpanded = false;
  syncReferenceInput();
  field.dispatchEvent(new Event("input", { bubbles: true }));
  return true;
}
function clearReferenceInput() {
  $("#reference-text").value = "";
  referenceExpanded = false;
  syncReferenceInput();
  try { sessionStorage.removeItem('lodestar-reference:' + itemId); } catch {}
}
async function addRequestedPaperReference() {
  const paperId = requestedPaperId;
  requestedPaperId = null;
  if (!paperId) return;
  try {
    const value = await api('/api/paper-library?id=' + encodeURIComponent(paperId));
    if(!state || (initialQuery.get('item') && initialQuery.get('item')!==itemId))return;
    const paper = value.paper;
    if (!paper?.title || !paper?.canonical_url) throw new Error('论文资料不完整');
    const metadata = [
      `标题：${paper.title}`,
      `链接：${paper.canonical_url}`,
      paper.authors?.length ? `作者：${paper.authors.join('；')}` : '',
      paper.published_year ? `年份：${paper.published_year}` : '',
      paper.venue ? `发表：${paper.venue}` : '',
      paper.keywords?.length ? `关键词：${paper.keywords.join('；')}` : '',
      value.project?.reading_depth ? `项目阅读深度：${value.project.reading_depth}` : '',
      impactReference(value.impact),
    ].filter(Boolean).join('\n');
    if (appendReference(`论文资料（用户明确引用；以下是元数据，不代表已经阅读全文）\n${metadata}`)) {
      toast('论文资料已加入参考文本；写下想继续问的问题即可');$('#prompt').focus();
    }
    const url = new URL(location.href);
    url.searchParams.delete('paper');
    history.replaceState(null, '', url.pathname + (url.search ? url.search : '') + url.hash);
  } catch (error) {
    toast('未能加入论文资料：' + error.message);
  }
}
function paintNotebook(id, result){
  const message=state.messages.find(m=>String(m.id)===String(id));
  if(!message)return;
  message.metadata={...message.metadata,...result};
  const view=$(`[data-message="${CSS.escape(String(id))}"] .notebook-receipt`);
  if(view)view.innerHTML=notebookReceipt(message.metadata,id);
}
function watchNotebook(delay=900){
  clearTimeout(notebookTimer);
  const ids=state.messages.filter(m=>m.role==='assistant'&&m.id>state.item.context_after
     &&m.metadata?.paper_notes_status==='pending').slice(-12).map(m=>m.id);
  if(!ids.length)return;
  const item=itemId, epoch=generation;
  notebookTimer=setTimeout(async()=>{
    const query=new URLSearchParams({item,messages:ids.join(',')});
    try{
      const result=await api('/api/paper-notebook-status?'+query);
      if(epoch!==generation||item!==itemId)return;
      for(const id of ids)paintNotebook(id,result[id]||{paper_notes_status:''});
    }catch{
      if(epoch===generation&&item===itemId)watchNotebook(Math.min(10000,delay*2));
      return;
    }
    watchNotebook();
  },delay);
}
let messageLimit=60;
function renderMessages() {
  const start=requestedMessageId ? 0 : Math.max(0,state.messages.length-messageLimit);
  const older=start ? `<button class="earlier-messages subtle" type="button">加载更早的消息 · 剩余 ${start} 条</button>` : '';
  $("#messages").innerHTML = older + state.messages.slice(start)
    .map((m, offset) =>
      `${beginsNewChat(state.messages[start + offset - 1], m, itemId) ? newChatDivider(m) : ""}${m.role === "user"
        ? userMessage(m, busy())
        : assistant(
            m.content,
            m.kind === "error",
            m.id,
            m.metadata?.action_receipts,
            m,
          )}`,
    )
    .join("") + queuedMessage();
  $("#main").classList.toggle("is-empty", !state.messages.length);
  $("#welcome").hidden = !!state.messages.length;
  $("#messages").hidden = !state.messages.length;
  mountDiagrams($("#messages"));
  watchNotebook();
  $('#study-history').href = '/memory?view=study&item=' + encodeURIComponent(itemId);
  $("#welcome h1").textContent =
    itemId === "main" ? "今天想研究什么？" : state.item.name;
  $("#welcome>p").innerHTML =
    itemId === "main"
      ? "和 lolo 一起读论文，把新方法用到项目里。"
      : "从第一个问题开始，围绕这个课题积累资料、讨论和记忆。";
}
function assistant(text, error = false, id = 'draft', receipts, message = {}) {
  return assistantHTML({text, error, id, receipts, message, messages: state.messages,
    isBusy: busy(), historyAfter: state.item.context_after,
    referenceCount: id === 'draft' ? 0 : contextPanel.sourcesFor(id).references.length});
}
function render() {
  $('#memory').href='/memory?item='+encodeURIComponent(itemId);
  $('#projects').href='/projects?item='+encodeURIComponent(itemId);
  $('#agenda-open').href=agendaHref({item:itemId});
  $("#space-name").textContent = state.item.name;
  $("#space-subtitle").textContent =
    itemId === "main" ? "持续研究" : "任务";
  $("#task-options").hidden = itemId === "main";
  $("#home").classList.toggle("active", itemId === "main");
  $("#home").setAttribute("aria-current", itemId === "main" ? "page" : "false");
  renderTasks();
  const working=state.working_state||[], work=document.querySelector('#current-work');
  work.hidden=!working.length;
  work.querySelector('div').innerHTML=working.slice(0,6).map(entry=>`<p><span>${({goal:'目标',constraint:'条件',correction:'更正',open_question:'待解决',progress:'进展'})[entry.kind]||'当前'} </span>${esc(entry.content)}</p>`).join('');
  agenda.refresh(state.agenda);
  modelSettings.render();
  const project = state.projects.find((p) => p.id === state.item.project_id);
  $('#project-context span').textContent=project?.name||'关联项目';
  $('#project-context').title=project?'切换项目 · '+project.name:'关联当前对话的项目';
  $('#nav-papers').href='/papers?item='+encodeURIComponent(itemId);
  $("#scope-label").textContent = `共享个人记忆${project ? " · " + project.name : ""} · 当前任务对话`;
  renderMessages();
  if (requestedMessageId) {
    messageLimit=Math.max(messageLimit,state.messages.length);
    const target = document.querySelector(`[data-message="${CSS.escape(String(requestedMessageId))}"]`);
    if (target) {
      target.scrollIntoView({ block: "center" });
      target.classList.add("is-source-target");
      requestedMessageId = null;
    }
  }
  controls();
  if (contextPanel.kind) contextPanel.render();
}
function renderTasks() {
  const tasks = state.items.filter((t) => t.id !== "main");
  $("#task-count").textContent = tasks.length;
  $("#task-list").innerHTML = tasks
    .filter((t) => showArchived || t.status !== "archived")
    .map(
      (t) =>
        `<button class="nav-item ${t.id === itemId ? "active" : ""} ${t.status === "completed" ? "task-completed" : ""}" data-item="${esc(t.id)}" aria-current="${t.id === itemId ? "page" : "false"}">${icon("task")}<span class="task-name">${esc(t.name)}<small class="task-state">${esc(taskStatus(t))}</small></span></button>`,
    )
    .join("");
  $("#tasks-empty").hidden = tasks.length > 0;
  $("#archived-toggle").setAttribute("aria-expanded",String(showArchived));
  $("#archived-toggle").setAttribute("aria-controls","task-list");
  $("#archived-toggle").hidden = !tasks.some((t) => t.status === "archived");
  $("#archived-toggle").textContent = showArchived
    ? "收起已归档任务"
    : `查看已归档任务（${tasks.filter(t=>t.status==='archived').length}）`;
}
async function load(id = itemId) {
  const epoch = ++generation;
  activeRun = null;
  submitting = false;
  setStatus(state ? '' : '正在加载对话…');
  let stateReceived=false;
  try {
    let data = await api("/api/state?item=" + encodeURIComponent(id));
    if (epoch !== generation) return;
    stateReceived=true;
    if (defaultModel(data)) {
      try {
        const selected = await api('/api/model-default', {item:id});
        if (epoch !== generation) return;
        if (selected.changed) data = await api('/api/state?item=' + encodeURIComponent(id));
      } catch {} // A model selection failure does not invalidate the loaded conversation.
    }
    if (epoch !== generation) return;
    state = data;
    contextPanel.invalidate();
    if(itemId!==id)messageLimit=60;
    itemId = id;
    drafts.activate(id);
    const url=new URL(location.href);
    if (url.searchParams.get('item')!==itemId) {
      url.searchParams.set('item',itemId);
      history.replaceState(history.state,'',url);
    }
    try {
      localStorage.setItem("lodestar-item", id);
    } catch {}
    setStatus('');
    render();
    closeNavigation();
    watchFollowup();
    scrollBottom(true);
    if (state.run && ["queued", "running", "cancelling"].includes(state.run.status))
      startPoll(state.run);
    else if (state.run?.status === "cancelled")
      setStatus("本轮已停止，已保留生成内容。");
    else if (state.run?.status === "interrupted")
      setStatus("上次回答中断了，可以重新生成。");
    else if (!state.enabled && state.mode !== "mock")
      setStatus("回答已暂停，可以在模型设置里开启。");
    else if (state.mode === "mock") setStatus("离线演示");
    if(state.followup?.error)setStatus(state.followup.error);
    if (!activeRun && state.model_selection?.current_blocked)
      setStatus('当前模型不可用 · 点击模型名称选择其他模型');
  } catch (error) {
    if (epoch !== generation) return;
    if (!stateReceived && id !== 'main' && error.status===404) return load('main');
    setStatus("暂时无法打开对话，请刷新重试。");
    controls();
  }
}
function startPoll(run) {
  activeRun = run;
  controls();
  $("#main").classList.remove("is-empty");
  $("#welcome").hidden = true;
  $("#messages").hidden = false;
  let after = 0,
    text = "",
    receipts = [],
    epoch = generation;
  const continuing = state.messages.find(m=>Number(m.id)===Number(run.continue_message_id));
  const previousText = continuing ? answerBody(continuing) : '';
  const streamRoot = () => $(`[data-message="${continuing ? continuing.id : 'draft'}"]`);
  let completedLayout;
  let thinkingRevision = 0;
  let thinkingContent, thinkingScroll;
  const thinkingDisplay = streamDisplay(value => {
    if (epoch !== generation || !thinkingContent) { hideThinking(); return; }
    thinkingContent.textContent=value;
    thinkingContent.hidden=!value;
    thinkingScroll.follow();
  });
  function hideThinking() {
    thinkingDisplay.stop();
    releaseThinkingContent();
  }
  function releaseThinkingContent() {
    if (thinkingContent) {
      thinkingContent.removeEventListener('keydown',thinkingScroll.key);
      thinkingContent.textContent='';
      thinkingContent.hidden=true;
    }
    thinkingScroll?.destroy();
    thinkingScroll=thinkingContent=null;
  }
  function updateThinking(value) {
    const content = streamRoot()?.querySelector('.wait-thinking');
    if (!content || !value?.text) return;
    thinkingRevision = value.revision;
    if (content!==thinkingContent) {
      releaseThinkingContent();
      thinkingContent=content;
      thinkingScroll=scrollFollower(content,{smooth:!matchMedia('(prefers-reduced-motion: reduce)').matches});
      content.addEventListener('keydown',thinkingScroll.key);
    }
    thinkingDisplay.update(value.text.replace(/\r\n?/g,'\n').replace(/\n(?:[ \t]*\n)+/g,'\n'));
  }
  const display = streamDisplay((value) => {
    if (epoch !== generation) { stopDisplay(); return; }
    if (composingPrompt) return;
    const el = streamRoot()?.querySelector('.answer');
    if (!el) return;
    const body=replyBody(previousText + value,{streaming:true});
    if (!body) return;
    const layout = completedLayout ?? (body.layout || (el.classList.contains('answer-reading') ? 'answer-reading' : ''));
    el.classList.toggle('answer-reading', layout === 'answer-reading');
    el.classList.toggle('answer-bubble', layout === 'answer-bubble');
    patchStream(el,body.html);
    scrollBottom();
    if(!followScroll.following) syncStreamViewport();
  },{interval:()=>followScroll.following ? 28 : 45});
  streamViewport={display,root:streamRoot};
  function stopDisplay() {
    display.stop();
    hideThinking();
    if(streamViewport?.display===display) streamViewport=null;
  }
  activeStream=display;
  const waitStarted=Date.now();
  let waitPhase='model_request';
  const waitTimer=setInterval(()=>{
    if(epoch!==generation || text) {clearInterval(waitTimer); return;}
    updateWaiting(streamRoot(),waitPhase,(Date.now()-waitStarted)/1000);
  },1000);
  if (continuing) {
    const root=streamRoot();
    const answer=root.querySelector('.answer');
    answer.innerHTML=markdown(previousText)+waitingHTML();
    root.querySelector('.message-actions')?.remove();
    root.querySelector('.next-steps')?.remove();
  } else $("#messages").insertAdjacentHTML(
    "beforeend",
    assistant("", false, "draft", []),
  );
  setStatus(run.status === "cancelling" ? "收到，lolo 正在停下…" : "lolo 接到问题啦，稍等一下…", true);
  scrollBottom(true);
  const tick = async () => {
    if (epoch !== generation) { stopDisplay(); clearInterval(waitTimer); return; }
    try {
      const data = await api(
        `/api/events?run=${encodeURIComponent(run.id)}&after=${after}&thinking=${thinkingRevision}`,
      );
      if (epoch !== generation) { stopDisplay(); return; }
      activeRun = data.run;
      if(stoppingRunId===run.id && ['queued','running'].includes(activeRun.status)) activeRun.status='cancelling';
      controls();
      for (const event of data.events) {
        after = event.id;
        if (event.kind === "text") {
          text += event.data;
          if(stoppingRunId!==run.id) setStatus("lolo 正在写给你…", true);
        } else if (event.kind === "action") {
          receipts.push(event.data);
          if(event.data.action==='manage_schedule')void agenda.reload();
          const el = streamRoot()?.querySelector('.execution');
          if (el) el.innerHTML = actionHTML(receipts, { pending: true });
        } else if (event.kind === "progress") {
          waitPhase=event.data;
          if(['await_code_review','await_command_approval'].includes(waitPhase))void localWork.refresh({force:true});
          updateWaiting(streamRoot(),waitPhase,(Date.now()-waitStarted)/1000);
          if(stoppingRunId!==run.id) setStatus((labels[event.data] || "lolo 正在准备资料") + "…", true);
        }
      }
      const visible=visibleAnswer(text);
      const running=['queued','running','cancelling'].includes(data.run.status);
      if (visible.trim() || !running || activeRun.status==='cancelling') hideThinking();
      else updateThinking(data.thinking);
      if (activeRun.status === "cancelling") setStatus("收到，lolo 正在停下…", true);
      if (!composingPrompt) scrollBottom();
      if (running) {
        if(stoppingRunId!==run.id) display.update(visible);
        const approval=['await_command_approval','await_code_review'].includes(waitPhase);
        setTimeout(tick, document.hidden ? 900 : approval ? 420 : data.events.length ? 110 : 220);
        return;
      }
      clearInterval(waitTimer);
      if(stoppingRunId===run.id) stoppingRunId=null;
      const result = JSON.parse(data.run.result || "{}");
      let drain;
      if (data.run.status==='completed' && !composingPrompt) {
        const finalText=visibleAnswer(result.answer || (previousText+visible));
        if (!document.hidden && !matchMedia('(prefers-reduced-motion: reduce)').matches && finalText.startsWith(previousText)) {
          completedLayout = replyBody(finalText).layout;
          display.update(finalText.slice(previousText.length));
          const release=()=>{if(document.hidden)display.pause();};
          document.addEventListener('visibilitychange',release);
          drain=display.drain().finally(()=>document.removeEventListener('visibilitychange',release));
        }
      }
      const [response] = await Promise.all([
        api("/api/state?item=" + encodeURIComponent(itemId)),
        drain,
      ]);
      stopDisplay();
      if (epoch !== generation) return;
      const follow = followScroll.following;
      const reading = follow ? null : readingPosition();
      activeRun = null;
      if (composingPrompt) {
        setStatus("");
        controls();
        finishAfterComposition = () => { if (epoch === generation) load(itemId); };
        return;
      }
      state = response;
      contextPanel.invalidate();
      render();
      if(state.run&&state.run.id!==run.id&&['queued','running','cancelling'].includes(state.run.status)){startPoll(state.run);return;}
      watchFollowup();
      if (
        result.answer &&
        !state.messages.some(
          (m) => m.role === "assistant" && m.content === result.answer,
        )
      )
        $("#messages").insertAdjacentHTML(
          "beforeend",
          assistant(
            result.answer,
            data.run.status === "error",
            "draft", result.action_receipts || receipts,
          ),
        );
      setStatus(
        data.run.status === "completed"
          ? ""
          : data.run.status === "cancelled" ? (text ? "停好啦，已生成的内容给你留着。" : "停好啦，想继续时再叫 lolo。")
          : data.run.status === "interrupted"
            ? "这轮被中断了，可以重新生成。"
            : state.messages.some(m=>canContinue(m, state.item.context_after)) ? "这条还没写完，可以继续生成，已有内容会保留。" : "这次没接上，可以点重新生成再试一次。",
      );
      if(reading) restoreReadingPosition(reading);
      else scrollBottom();
    } catch (error) {
      stopDisplay();
      clearInterval(waitTimer);
      if (epoch !== generation) return;
      setStatus("连接断开了，刷新页面可查看最新进度。");
      activeRun = null;
      controls();
    }
  };
  tick();
}
$('#stop').onclick=stopCurrent;
$("#composer").addEventListener("submit", async (event) => {
  event.preventDefault();
  const typed = $("#prompt").value.trim();
  const paper = arxivURL(typed);
  const message = paper ? studyDraft('', paper) : typed;
  const reference = referenceText();
  if (!message || submitting || !state || composingPrompt || (activeRun && !['queued','running'].includes(activeRun.status))
      || ['pending','starting'].includes(state.followup?.status)) return;
  const id = itemId,
    epoch = generation;
  const interrupted=activeRun?.id;
  const submittedDraft = drafts.capture();
  submitting = true;
  controls();
  setStatus("把问题交给 lolo…", true);
  try {
    const request = await api(interrupted?"/api/interrupt":"/api/send", {
      ...(interrupted?{run:interrupted}:{}),
      item: id,
      message,
      reference,
      key: crypto.randomUUID(),
    });
    drafts.submitted(id, submittedDraft);
    if (epoch !== generation) return;
    submitting = false;
    if(interrupted){
      state.followup=request.status==='pending'?request:null;
      if(activeRun)activeRun.status='cancelling';
      renderMessages();controls();
      if(state.followup)watchFollowup();else await load(id);
      return;
    }
    state.messages.push({ role: "user", content: message, created_at:new Date().toISOString(),
      metadata: reference ? { reference_text: reference } : {} });
    renderMessages();
    startPoll({ id: request.id, status: "queued", config: JSON.stringify(state.configuration) });
  } catch (error) {
    if (epoch !== generation) return;
    submitting = false;
    setStatus(error.message);
    controls();
    if(!showFormError(error.message)) toast(error.message);
  }
});
async function resumeAnswer(messageId, continuing = false) {
  if (!state || busy()) {
    if (!continuing) toast("当前回答尚未结束，请稍后再重新生成");
    return;
  }
  const epoch = generation;
  submitting = true;
  if (!continuing) setStatus("换个思路，lolo 重新写一版…", true);
  renderMessages();
  controls();
  try {
    const request = await api(continuing ? '/api/continue' : '/api/retry', {
      item: itemId,
      message_id: Number(messageId),
      key: crypto.randomUUID(),
    });
    if (epoch !== generation) return;
    submitting = false;
    if (!continuing) {
      state.messages = state.messages.filter(message => String(message.id) !== String(messageId));
      contextPanel.invalidate();
      renderMessages();
    }
    startPoll({id: request.id, status: 'queued', config: JSON.stringify(state.configuration),
      ...(continuing ? {continue_message_id: Number(messageId)} : {})});
  } catch (error) {
    if (epoch !== generation) return;
    submitting = false;
    setStatus(error.message);
    renderMessages();
    controls();
    if(!showFormError(error.message)) toast(error.message);
  }
}
function requestDeleteMessage(message) {
  if(busy()) {toast('先等 lolo 停下，再删除吧');return;}
  deletingMessageId=message.id;
  $('#delete-message-title').textContent=message.role==='user' ? '删除这一轮对话？' : '删除这条回答？';
  $('#delete-message-description').textContent=(message.role==='user' ? '这条问题和它后面的回答将一起删除。' : '你的问题会保留，只删除这条回答。')+
    '删除后无法撤销，不再进入历史搜索和后续上下文。已保存的记忆、已执行的任务会保留，需要单独管理。';
  $('#delete-message-preview').textContent=(message.metadata?.partial_answer || message.content || '').slice(0,240);
  $('#delete-message-dialog').showModal();$('#delete-message-form .secondary').focus();
}
$('#delete-message-form').onsubmit=async(event)=>{
  event.preventDefault();
  if(busy() || deletingMessageId===null) return;
  const epoch=generation, button=event.submitter || $('#delete-message-form .primary');
  button.disabled=true;
  try {
    const result=await api('/api/delete-message',{item:itemId,message_id:Number(deletingMessageId)});
    $('#delete-message-dialog').close();
    if(epoch!==generation) return;
    state.messages=state.messages.filter(m=>!result.deleted_ids.includes(m.id));
    contextPanel.invalidate();renderMessages();
    if(contextPanel.kind==='context') contextPanel.close();
    setStatus('');toast('已删除，这些内容不会再带入后续对话');
  } catch(error) {if(!showFormError(error.message)) toast(error.message);}
  finally {button.disabled=false;}
};
$("#prompt").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing && !composingPrompt && event.keyCode !== 229) {
    event.preventDefault();
    if (!submitting && (!activeRun || activeRun.status!=="cancelling")) $("#composer").requestSubmit();
  }
});
function resizePrompt() {
  const prompt = $("#prompt");
  const previous = prompt.style.height;
  prompt.style.height = "auto";
  const next = Math.min(prompt.scrollHeight, 190) + "px";
  prompt.style.height = next === previous ? previous : next;
}
// Reflow wrapped drafts when the chat width, sidebar or viewport changes.
let promptWidth;
new ResizeObserver(([entry]) => {
  if (entry.contentRect.width === promptWidth) return;
  promptWidth = entry.contentRect.width;
  resizePrompt();
}).observe($("#prompt"));
$("#prompt").addEventListener("compositionstart", () => { composingPrompt = true; });
$("#prompt").addEventListener("compositionend", () => {
  composingPrompt = false;
  resizePrompt();
  const finish = finishAfterComposition;
  finishAfterComposition = null;
  if (finish) finish();
});
$("#prompt").addEventListener("input", (event) => {
  if (!composingPrompt && !event.isComposing) resizePrompt();
  controls();
});
$("#prompt").addEventListener("paste", (event) => {
  const pasted = event.clipboardData?.getData("text/plain") || "";
  if (pasted.trim().length < REFERENCE_PASTE_THRESHOLD) return;
  event.preventDefault();
  if (appendReference(pasted)) {
    $("#prompt").focus();
    toast("长文本已放到参考文本；请在下方写问题");
  }
});
$("#reference-text").addEventListener("input", () => {
  syncReferenceInput();
});
$("#add-reference").onclick = showReferenceInput;
$("#clear-reference").onclick = () => {clearReferenceInput();$('#prompt').focus();};
$('#toggle-reference').onclick=()=>{
  referenceExpanded=!referenceExpanded;syncReferenceInput();
  if(referenceExpanded) $('#reference-text').focus();
};
$('#reference-preview').onclick=showReferenceInput;
// A full management page must not discard an unsent question when returning.
window.addEventListener('pagehide',()=>{
  drafts.save();
});
document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-prompt]");
  if (!button) return;
  if($('#prompt').value.trim() && $('#prompt').value.trim()!==button.dataset.prompt){$('#prompt').focus();toast('已保留正在编辑的问题，清空后可选择灵感。');return;}
  $("#prompt").value = button.dataset.prompt;
  $("#prompt").dispatchEvent(new Event("input"));
  $("#prompt").focus();
});
$('#project-context').onclick=()=>{
  if(!state||busy())return toast('本轮结束后可以切换项目');
  $('#project-choice').innerHTML=projectOptions(state.item.project_id);
  $('#project-overview').href=$('#projects').href;
  $('#project-context-dialog').showModal();
};
$('#project-context-form').onsubmit=async event=>{
  event.preventDefault();
  if(!state||busy())return toast('本轮结束后可以切换项目');
  const id=itemId,project=Number($('#project-choice').value)||null;
  try{
    if(project!==state.item.project_id){
      await api('/api/item',{item:id,project_id:project});
      if(id===itemId)await load(id);
    }
    $('#project-context-dialog').close();
  }catch(error){if(!showFormError(error.message))toast(error.message);}
};
$("#home").onclick = () => load("main");
$("#task-list").onclick = (e) => {
  const b = e.target.closest("[data-item]");
  if (b) load(b.dataset.item);
};
$("#archived-toggle").onclick = () => {
  showArchived = !showArchived;
  render();
};
$("#new-task").onclick = () => {
  $("#task-name").value = "";
  $("#task-project").innerHTML = projectOptions(state.item.project_id);
  $("#task-dialog").showModal();
};
$("#task-form").onsubmit = async (e) => {
  e.preventDefault();
  try {
    const task = await api("/api/items", { name: $("#task-name").value, project_id: Number($("#task-project").value) || null });
    $("#task-dialog").close();
    contextPanel.close();
    await load(task.id);
  } catch (error) {
    if(!showFormError(error.message)) toast(error.message);
  }
};
$("#task-options").onclick = () => {
  $("#manage-name").value = state.item.name;
  $("#manage-status").value = state.item.status;
  $("#manage-project").innerHTML = projectOptions(state.item.project_id);
  $("#manage-dialog").showModal();
};
$("#manage-form").onsubmit = async (e) => {
  e.preventDefault();
  try {
    await api("/api/item", {
      item: itemId,
      name: $("#manage-name").value,
      status: $("#manage-status").value,
      ...((Number($("#manage-project").value) || null) !== state.item.project_id ? {project_id: Number($("#manage-project").value) || null} : {}),
    });
    $("#manage-dialog").close();
    await load();
  } catch (error) {
    if(!showFormError(error.message)) toast(error.message);
  }
};
$("#messages").onclick = async (e) => {
  if(e.target.closest('.earlier-messages')){
    const first=$('#messages .message');
    const top=first?.getBoundingClientRect().top;
    const index=Math.max(0,state.messages.length-messageLimit);
    messageLimit+=60;
    renderMessages();
    const anchor=document.querySelectorAll('#messages .message')[Math.min(60,index)];
    if(first&&anchor) $('.scroll-area').scrollTop+=anchor.getBoundingClientRect().top-top;
    return;
  }
  const link = e.target.closest(".answer a");
  if (link) {
    const article = link.closest("[data-message]");
    const source = article && contextPanel.sourcesFor(article.dataset.message).references.find(s=>safeUrl(s.url)===safeUrl(link.href));
    if (source) {
      e.preventDefault(); contextPanel.openContext(article.dataset.message, source.url);
      return;
    }
  }
  const b = e.target.closest("button");
  if (!b) return;
  b.closest(".message-more")?.removeAttribute("open");
  if(b.dataset.notebookRetry){
    const item=itemId,id=Number(b.dataset.notebookRetry);
    b.disabled=true;
    try{
      const result=await api('/api/paper-notebook-retry',{item,message_id:id});
      if(item===itemId){paintNotebook(id,{...result,notebook_retrying:true});watchNotebook();}
    }catch{toast('暂时无法补记，请稍后再试。');b.disabled=false;}
    return;
  }
  if(b.hasAttribute('data-followup-retry')){
    if($('#prompt').value.trim())return toast('先保留当前输入，再重新填写补充。');
    $('#prompt').value=state.followup.message;$('#prompt').dispatchEvent(new Event('input'));if(state.followup.reference_text)appendReference(state.followup.reference_text);$('#prompt').focus();return;
  }
  if (b.dataset.nextPrompt) {
    if (busy()) { toast("当前回答尚未结束，请稍后选择下一步"); return; }
    const prompt = $("#prompt");
    if (prompt.value.trim()) {
      prompt.focus();
      toast("已保留你正在编辑的内容；可手动替换为这条建议");
      return;
    }
    prompt.value = b.dataset.nextPrompt;
    prompt.dispatchEvent(new Event("input", { bubbles: true }));
    $("#composer").requestSubmit();
    return;
  }
  if (b.classList.contains("retry-answer")) {
    await resumeAnswer(b.dataset.id);
    return;
  }
  if (b.classList.contains('continue-answer')) {await resumeAnswer(b.dataset.id, true);return;}
  if (b.dataset.receiptItem) return load(b.dataset.receiptItem);
  if (b.dataset.receiptMemory) {
    contextPanel.openMemory(b.dataset.receiptMemory);
    return;
  }
  const message = state.messages.find((m) => String(m.id) === b.dataset.id);
  if (!message) return;
  if (b.classList.contains('delete-message')) {requestDeleteMessage(message);return;}
  if (b.classList.contains("copy-question")) {
    try {
      await navigator.clipboard.writeText(answerBody(message) || message.content);
      toast("已复制问题");
    } catch {
      toast("浏览器未允许复制，请手动选择文字");
    }
    return;
  }
  if (b.classList.contains("copy-answer")) {
    try {
      await navigator.clipboard.writeText(answerBody(message) || message.content);
      const original = b.innerHTML;
      b.innerHTML = `${icon("check")}<span>已复制</span>`;
      setTimeout(() => { if (b.isConnected) b.innerHTML = original; }, 1600);
      toast("已复制回答");
    } catch {
      toast("浏览器未允许复制，请手动选择文字");
    }
    return;
  }
  if (b.classList.contains("quote-answer")) {
    insertQuote(answerBody(message) || message.content);
    return;
  }
  if (b.classList.contains("inspect-answer")) {
    contextPanel.openContext(b.dataset.id);
  }
};
function insertQuote(text) {
  const quote = quoteMarkdown(text);
  if (!quote) return;
  if (!appendReference(quote)) return;
  const prompt = $("#prompt");
  prompt.focus();
  prompt.setSelectionRange(prompt.value.length, prompt.value.length);
  termHelp.clear();
  toast("已加入上方参考文本");
}
followScroll=scrollFollower($('#scroll-area'),{onChange:()=>{updateLatest();syncStreamViewport();}});
$('#chat-width').addEventListener('change',()=>{followScroll.follow();syncStreamViewport();});
document.addEventListener('keydown',event=>followScroll.key(event),{capture:true});
new ResizeObserver(()=>{followScroll.follow();syncStreamViewport();}).observe($('#scroll-area'));
$("#scroll-latest").onclick = () => scrollBottom(true);
window.addEventListener("resize", updateLatest);
$("#home-shortcut").textContent = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘ 1" : "Ctrl 1";
for (const button of document.querySelectorAll("[data-close]"))
  button.onclick = () => {
    const dialog=$("#" + button.dataset.close);
    if(!dialog.querySelector('form[aria-busy="true"]')) dialog.close();
  };
document.addEventListener("keydown", (e) => {
  // Native dialogs manage their own Escape and focus cycle.
  if (document.querySelector("dialog[open]")) return;
  if (e.key === "Escape") {
    const navOpen = $("#sidebar").classList.contains("open");
    contextPanel.close();
    closeNavigation(navOpen);
  }
  if (e.key === "Tab") {
    const scope = contextPanel.kind ? $("#drawer") : $("#sidebar").classList.contains("open") ? $("#sidebar") : null;
    trapFocus(e, scope);
  }
  if ((e.metaKey || e.ctrlKey) && e.key === "1") {
    e.preventDefault();
    load("main");
  }
});
function chooseAppearanceTab(name) {
  $('#appearance-dialog').scrollTop=0;
  for(const tab of document.querySelectorAll('[data-appearance-tab]')) {
    const active=tab.dataset.appearanceTab===name;tab.setAttribute('aria-selected',String(active));tab.tabIndex=active?0:-1;
    document.querySelector('#'+tab.getAttribute('aria-controls')).hidden=!active;
  }
  $('#appearance-reset').hidden=name!=='colors';
}
$('#appearance-settings').addEventListener('click',()=>$('#appearance-dialog').scrollTop=0);
for(const tab of document.querySelectorAll('[data-appearance-tab]'))tab.onclick=()=>chooseAppearanceTab(tab.dataset.appearanceTab);
document.addEventListener('keydown',event=>{
  const tab=event.target.closest('[role="tab"]');
  if(tab&&['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) {
    const tabs=[...tab.parentElement.querySelectorAll('[role="tab"]')],index=tabs.indexOf(tab);
    const next=event.key==='Home'?tabs[0]:event.key==='End'?tabs.at(-1):tabs[(index+(event.key==='ArrowRight'?1:-1)+tabs.length)%tabs.length];
    event.preventDefault();next.click();next.focus();
  }
  if(event.key==='Escape')for(const menu of document.querySelectorAll('.message-more[open]')){menu.open=false;menu.querySelector('summary').focus();}
});
document.addEventListener('click',event=>{
  for(const menu of document.querySelectorAll('.message-more[open]'))if(!menu.contains(event.target))menu.open=false;
});
document.addEventListener('toggle',event=>{
  if(event.target.matches?.('.message-more[open]'))for(const menu of document.querySelectorAll('.message-more[open]'))if(menu!==event.target)menu.open=false;
},true);
$('#companion-menu [data-companion="settings"]').onclick=()=>{
  $('#companion-menu').hidden=true;$('.companion-pet').setAttribute('aria-expanded','false');
  chooseAppearanceTab('lolo');$('#appearance-settings').click();
};

for(const [triggerId,dialogId] of [['context','drawer'],['task-center','drawer'],['new-task','task-dialog'],['task-options','manage-dialog'],['model-settings','settings-dialog'],['thinking','settings-dialog'],['appearance-settings','appearance-dialog']]) {
  const trigger=$('#'+triggerId),dialog=$('#'+dialogId);
  trigger.setAttribute('aria-haspopup','dialog');trigger.setAttribute('aria-controls',dialogId);
  if(dialog.tagName==='DIALOG') {
    const update=()=>trigger.setAttribute('aria-expanded',String(dialog.open));
    new MutationObserver(update).observe(dialog,{attributes:true,attributeFilter:['open']});update();
  }
}
// One pending state for every dialog save, including task and model settings.
for(const dialog of document.querySelectorAll('dialog')) {
  dialog.addEventListener('cancel',e=>{if(dialog.querySelector('form[aria-busy="true"]'))e.preventDefault();});
  const form=dialog.querySelector('form');
  if(!form?.onsubmit)continue;
  const submitHandler=form.onsubmit;
  form.onsubmit=async event=>{
    event.preventDefault();if(form.getAttribute('aria-busy')==='true')return;
    form.setAttribute('aria-busy','true');clearFormError(form);
    const controls=[...form.querySelectorAll('button,input,select,textarea')],previous=controls.map(c=>c.disabled);
    const submit=form.querySelector('button[type="submit"],.dialog-actions .primary'),label=submit?.textContent;
    controls.forEach(c=>c.disabled=true);if(submit)submit.textContent=form.id==='delete-message-form'?'正在删除…':'正在保存…';
    try{await submitHandler.call(form,event);}
    finally{controls.forEach((c,i)=>c.disabled=previous[i]);if(submit)submit.textContent=label;form.removeAttribute('aria-busy');}
  };
}
await load();
await addRequestedPaperReference();
if (initialQuery.has('study') && state && itemId===initialQuery.get('item')) {
  const url = new URL(location.href);
  const paper = arxivURL(initialQuery.get('study'));
  url.searchParams.delete('study');
  history.replaceState(history.state,'',url);
  if(paper) choosePaper(paper);
}
if(initialQuery.has('reading') && state){
  try{
    const data=JSON.parse(sessionStorage.getItem('lodestar-reading'));
    if(data?.key!==initialQuery.get('reading')||data.item!==itemId||(data.projectId!=null&&state.item.project_id!==data.projectId)||!(Math.abs(Date.now()-data.created)<1800000))
      toast('精读引用已过期或对话已切换，请重新选择');
    else if(appendReference(data.reference)){
      const input=$('#prompt');
      input.value=[input.value,data.prompt].filter(Boolean).join('\n\n');
      input.dispatchEvent(new Event('input'));drafts.save();
      sessionStorage.removeItem('lodestar-reading');
      const url=new URL(location.href);url.searchParams.delete('reading');history.replaceState(null,'',url);
      input.focus();toast('论文片段已加入参考文本，确认后发送');
    }
  }catch{toast('无法读取精读引用，请检查浏览器存储设置');}
}
if(initialQuery.has('method') && state){
  try{
    const packet=JSON.parse(sessionStorage.getItem('lodestar-method')||'null');
    if(!packet||packet.key!==initialQuery.get('method')||packet.item!==itemId||
      !Number.isFinite(packet.created)||Math.abs(Date.now()-packet.created)>1800000){
      toast('引用已过期或对话已切换，请从论文笔记重新选择');
    }else if(appendReference(packet.reference)){
      if(!$('#prompt').value.trim()){
        $('#prompt').value='对照这条笔记和项目代码，判断方法是否适用。适用时请给出可审阅的改动，并用项目测试对比修改前后。说明证据、代价和未验证的假设。';
        $('#prompt').dispatchEvent(new Event('input'));
      }
      drafts.save();
      sessionStorage.removeItem('lodestar-method');
      const url=new URL(location.href);
      url.searchParams.delete('method');
      history.replaceState(null,'',url);
      $('#prompt').focus();
      toast('笔记和已有摘录已加入参考文本，确认后发送');
    }
  }catch{toast('无法读取笔记引用，请检查浏览器存储设置');}
}
if(initialQuery.has('engineering') && state) {
  try {
    const reference=takeEngineeringReference(sessionStorage,initialQuery.get('engineering'),$('#reference-text').value);
    if(reference!==null){
      $('#reference-text').value=reference;syncReferenceInput();drafts.save();$('#prompt').focus();toast('设计已加入参考文本，输入问题后发送');
      const url=new URL(location.href);url.searchParams.delete('engineering');history.replaceState(null,'',url.pathname+url.search);
    }else toast('设计引用已过期或不可用，请从工程设计重新加入');
  } catch(error) {toast(error.message);}
}
if(['appearance','model'].includes(initialQuery.get('settings'))){
  const url=new URL(location.href);
  url.searchParams.delete('settings');
  history.replaceState(null,'',url);
  document.getElementById(initialQuery.get('settings')+'-settings').click();
}
if (initialQuery.has('new-task')) $("#new-task").click();
if (initialQuery.has('tasks')) contextPanel.open('tasks');
if (initialQuery.has('new-task') || initialQuery.has('tasks')) {
  const url = new URL(location.href);
  url.searchParams.delete('new-task'); url.searchParams.delete('tasks');
  history.replaceState(null, '', url.pathname + url.search);
}
// Status-only polling never calls a model, reloads a transcript or interrupts typing.
setInterval(async () => {
  if (!state || document.hidden) return;
  try {
    const data = await api("/api/tasks");
    if (JSON.stringify(data.items) === JSON.stringify(state.items)) return;
    state.items = data.items;
    renderTasks();
    if (contextPanel.kind === "tasks") contextPanel.render();
  } catch {}
}, 3000);
