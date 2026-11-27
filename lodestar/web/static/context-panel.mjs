import { displayHost, escape as esc, safeUrl } from './markdown.mjs';
import { sourceGroups, evidenceHTML } from './sources.mjs';
import { showFormError } from './navigation.mjs';
import { $, icon } from './ui.mjs';

export function filterTasks(items, filter='all', query='') {
  const needle=query.trim().toLocaleLowerCase();
  return items.filter(t=>t.id!=='main' && (filter==='all'||t.status===filter) && t.name.toLocaleLowerCase().includes(needle));
}
export function taskCounts(items) {
  return Object.fromEntries(['all','active','completed','archived'].map(key=>[key,filterTasks(items,key).length]));
}

export function initializeContextPanel({api, getState, getItemId, reload, notify, closeNavigation, projectOptions, taskStatus, applyInspection}) {
  let drawerKind = '', drawerFocus = null, noteId = null, learningId = null, memoryFocusId = null;
  let contextTab = 'scope', inspectionMode = 'space', taskFilter = 'all', taskQuery = '';
  const scopeLabels = {personal: "个人 · 共享", project: "项目", task: "仅当前任务"};
  const memoryStatusLabels = {active: "已启用", stale: "待核实", disabled: "已停用", archived: "已归档"};
  const memoryTierLabels = {session: "短期", durable: "长期"};
  function sourcesFor(messageId = null) {
    const message = messageId
      ? getState().messages.find((m) => String(m.id) === String(messageId))
      : [...getState().messages].reverse().find((m) => m.role === "assistant");
    const key = String(message?.id || "latest");
    if (sourceCache.has(key)) return sourceCache.get(key);
    const sources = sourceGroups(message, getState().messages);
    sourceCache.set(key, sources);
    return sources;
  }
  let sourceMessage = null;
  const inspectedMessages = new Set();
  let sourceCache = new Map();
  let pendingEvidenceUrl = "";
  function sourceHTML(source, index = 0) {
    const url = safeUrl(source.url);
    const host = displayHost(url);
    const title = source.title && !/^https?:\/\//i.test(source.title) ? source.title : "打开来源";
    const depth = source.observed === false ? "未关联检索记录" : source.read_depth === "full" ? "正文片段" : source.read_depth === "web" ? "网页片段" : source.read_depth === "abstract" ? "已读摘要" : "检索候选";
    const authority = ({primary:"官方 / 项目", paper:"论文", secondary:"网页报道", signal:"社区线索"})[source.authority] || "";
    return `<article class="source-item"><span class="source-index">${index + 1}</span><div class="source-body">${url ? `<a class="source-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer" aria-label="打开外部来源：${esc(host)}"><span>${esc(title)}</span><span class="source-action">打开 ${icon("out")}</span></a>` : esc(source.title || "来源")}<div class="source-host">${esc(host)}</div><div class="source-meta"><span class="source-depth">${depth}</span>${authority ? `<span class="source-origin">${authority}</span>` : ""}<span>${esc(source.date?.slice(0, 10) || "日期未标注")}</span>${source.venue ? `<span>${esc(source.venue)}</span>` : ""}</div>${evidenceHTML(source)}</div></article>`;
  }
  function openDrawer(kind) {
    drawerFocus = $("#sidebar").classList.contains("open") ? $("#menu") : document.activeElement;
    closeNavigation();
    $(".app").inert = true;
    drawerKind = kind;
    $('#context').setAttribute('aria-expanded',String(kind==='context'));
    $('#task-center').setAttribute('aria-expanded',String(kind==='tasks'));
    sourceMessage = null;
    renderDrawer();
    $("#drawer").hidden = false;
    $("#drawer-backdrop").hidden = false;
    $("#close-drawer").focus({preventScroll:true});
    $("#drawer").scrollTop=0;
  }
  async function hydrateMessageInspection(messageId) {
    if (!messageId || inspectedMessages.has(String(messageId))) return;
    try {
      const detail = await api(`/api/message-inspection?item=${encodeURIComponent(getItemId())}&message=${encodeURIComponent(messageId)}`);
      applyInspection(detail.messages);
      inspectedMessages.add(String(messageId));
      sourceCache = new Map();
      if (drawerKind === "context" && String(sourceMessage) === String(messageId)) {
        const openEvidence=[...$('#drawer-content').querySelectorAll('.source-evidence[open]')].map(node=>({url:node.dataset.evidenceUrl,technical:!!node.querySelector('.evidence-technical[open]')}));
        const activeEvidence=document.activeElement?.closest('[data-evidence-url]')?.dataset.evidenceUrl;
        const previousScroll=$('#drawer').scrollTop;
        renderDrawer();
        for(const saved of openEvidence) {
          const node=[...$('#drawer-content').querySelectorAll('[data-evidence-url]')].find(n=>n.dataset.evidenceUrl===saved.url);
          if(node){node.open=true;if(saved.technical&&node.querySelector('.evidence-technical'))node.querySelector('.evidence-technical').open=true;}
        }
        $('#drawer').scrollTop=previousScroll;
        if(activeEvidence)[...$('#drawer-content').querySelectorAll('[data-evidence-url]')].find(n=>n.dataset.evidenceUrl===activeEvidence)?.querySelector('summary')?.focus({preventScroll:true});
        if (pendingEvidenceUrl) {
          const evidence = [...document.querySelectorAll("[data-evidence-url]")]
            .find((element) => element.dataset.evidenceUrl === pendingEvidenceUrl);
          pendingEvidenceUrl = "";
          if (evidence) {
            evidence.open = true;
            evidence.querySelector("summary")?.focus();
            evidence.scrollIntoView({block: "nearest"});
          }
        }
      }
    } catch (error) {
      notify("未能加载这条回答的来源详情：" + error.message);
    }
  }
  function openContext(messageId = null, evidenceUrl = "") {
    inspectionMode=messageId ? 'answer':'space';contextTab=messageId ? 'sources':'scope';
    openDrawer("context");
    sourceMessage = messageId || null;
    pendingEvidenceUrl = evidenceUrl;
    renderDrawer();
    $("#drawer").scrollTop=0;
    if (messageId) void hydrateMessageInspection(sourceMessage);
  }
  function closeDrawer() {
    if (!drawerKind) return;
    $(".app").inert = false;
    (drawerFocus?.isConnected?drawerFocus:$("#context"))?.focus();
    drawerKind = "";
    $('#context').setAttribute('aria-expanded','false');$('#task-center').setAttribute('aria-expanded','false');
    $("#drawer").hidden = true;
    $("#drawer-backdrop").hidden = true;
  }
  function renderDrawer() {
    const target = $("#drawer-content");
    $("#drawer-title").textContent = {
      context: "当前上下文",
      memory: "记忆",
      tasks: "任务",
      projects: "项目",
    }[drawerKind];
    $("#drawer-eyebrow").textContent = getState().item.name.toUpperCase();
    if (drawerKind === "context") {
      const { references: sources, retrieval } = sourcesFor(sourceMessage);
      const message = sourceMessage
        ? getState().messages.find((m) => String(m.id) === String(sourceMessage))
        : [...getState().messages].reverse().find((m) => m.role === "assistant");
      const used = message?.metadata?.web_context?.memory;
      const config =
        message?.metadata?.model_configuration || getState().configuration;
      const web = message?.metadata?.web_context;
      const loading = message?.metadata?.inspection_available && !inspectedMessages.has(String(message.id));
      const answerMode=inspectionMode==='answer';
      const effectiveConfig=answerMode?config:getState().configuration;
      const memory=answerMode?used:getState().context_notes;
      $('#drawer-title').textContent=answerMode?'回答来源':'对话设置';
      target.innerHTML=`<div class="inspector-intro"><span class="inspector-label">${answerMode?'这一条回答':'当前对话空间'}</span><p>${answerMode?'查看这条回答保存的来源和当时使用的上下文。':'这些设置影响下一轮回答，已保存的回答与证据保持原样。'}</p></div>
        ${answerMode?`<div class="panel-tabs inspector-tabs" role="tablist" aria-label="上下文分类"><button type="button" role="tab" id="context-tab-scope" aria-controls="context-scope" aria-selected="${contextTab==='scope'}" tabindex="${contextTab==='scope'?0:-1}" data-context-tab="scope">当时上下文</button><button type="button" role="tab" id="context-tab-sources" aria-controls="context-sources" aria-selected="${contextTab==='sources'}" tabindex="${contextTab==='sources'?0:-1}" data-context-tab="sources">引用来源 <span>${sources.length}</span></button></div>`:''}
        <section id="context-scope" ${answerMode?'role="tabpanel" aria-labelledby="context-tab-scope"':'aria-label="下一轮对话范围"'} ${!answerMode||contextTab==='scope'?'':'hidden'}>
        <section class="drawer-section inspector-card"><h3>${answerMode?'回答使用的范围':'下一轮可用范围'}</h3><div class="detail-row"><span>对话空间</span><strong>${esc(getState().item.name)}</strong></div><div class="detail-row"><span>对话记录</span><span>当前空间 · 变更边界后的近期记录</span></div><div class="detail-row"><span>记忆</span><span>${memory?.length || 0} 条${answerMode?'本轮带入':'当前可用'}</span></div><div class="detail-row"><span>模型</span><span class="model-value">${esc(effectiveConfig.model)}</span></div>${web?.history_after&&answerMode?'<p class="panel-info">本轮跳过了记忆变更前的模型上下文，历史聊天仍可查看。</p>':''}</section>
        ${memory?.some(n=>n.content)?`<section class="drawer-section inspector-card"><h3>${answerMode?'本轮使用的记忆':'可用记忆'}</h3><div class="context-memory-list">${memory.filter(n=>n.content).slice(0,12).map(n=>`<article><span>${esc(scopeLabels[n.scope] || '记忆')}</span><p>${esc(n.content)}</p></article>`).join('')}</div></section>`:''}
        ${answerMode?`<section class="drawer-section inspector-card"><h3>当时项目</h3><p>${web && 'project_id' in web ? (web.project_id===null?'未绑定项目':esc(getState().projects.find(p=>p.id===web.project_id)?.name||'原项目')):'这条回答未保存项目归属记录'}</p><p class="fineprint">历史记录 · 下一轮范围在顶部“对话设置”调整。</p></section>`:`        <section class="drawer-section inspector-card"><h3>项目归属 <button type="button" class="subtle" id="register-project">${icon('plus')}新建项目</button></h3><label for="bind-project" class="sr-only">绑定项目</label><select id="bind-project" aria-label="绑定项目">${projectOptions(getState().item.project_id)}</select><p class="fineprint">下一轮生效；代码读取需另行授权。</p></section>` }<p class="panel-info">个人记忆共享，项目记忆限同项目。</p></section>
        <section id="context-sources" role="tabpanel" aria-labelledby="context-tab-sources" ${answerMode&&contextTab==='sources'?'':'hidden'}><section class="drawer-section"><div class="source-section-heading"><h3>回答引用 <span>${sources.length}</span></h3><span>保留当时的证据</span></div>${sources.length?sources.map(sourceHTML).join(''):'<div class="empty-state"><span class="empty-icon">'+icon('paper')+'</span><strong>这条回答没有引用来源</strong><span>没有引用链接，不代表内容已核实。</span></div>'}${loading?'<p class="panel-info" role="status">正在读取保存的证据…</p>':''}</section>${retrieval.length?`<details class="retrieval-records drawer-section"><summary>未引用的检索记录 <span>${retrieval.length}</span></summary><p class="panel-info">本轮检索或阅读过，但没有在回答中引用。</p>${retrieval.map(sourceHTML).join('')}</details>`:''}<p class="panel-info">“检索候选”“已读摘要”“正文片段”代表不同阅读深度。引用链接本身不代表已核实结论。</p></section>`;
      for(const tab of target.querySelectorAll('[data-context-tab]'))tab.onclick=()=>{
        contextTab=tab.dataset.contextTab;renderDrawer();$('#context-tab-'+contextTab).focus();
      };
      if (!answerMode) $("#bind-project").onchange = async (e) => {
        e.target.disabled=true;
        try { await api("/api/item", {item: getItemId(), project_id: Number(e.target.value) || null}); await reload(); notify("项目归属已更新，下一轮生效"); }
        catch (error) { if(!showFormError(error.message)) notify(error.message); renderDrawer(); }
      };
      if (!answerMode) $("#register-project").onclick = () => $("#project-dialog").showModal();
    }
    if (drawerKind === "memory") {
      target.innerHTML = `<section class="drawer-section"><h3>个人与项目记忆 <button class="subtle" id="add-note">＋ 添加</button></h3><p>查看所有已保存的事实和偏好。范围决定哪些任务可以使用。</p><input class="memory-search" id="memory-search" type="search" placeholder="搜索记忆" aria-label="搜索记忆"><div id="notes-list"></div></section><section class="drawer-section"><h3>论文与学习</h3><p><a class="text-link" href="/papers?item=${encodeURIComponent(getItemId())}">阅读进度与掌握自评 ↗</a></p><p><a class="text-link" href="/papers?tab=learning&amp;item=${encodeURIComponent(getItemId())}">知识与方法记录 ↗</a></p></section><p class="panel-info">纠正、停用和遗忘会更新后续上下文边界，避免旧回答再次带入失效记忆。已有聊天仍保留；已发送给模型的信息无法撤回。</p>`;
      renderNotes();
      $("#memory-search").oninput = renderNotes;
      $("#add-note").onclick = () => editNote();
    }
    if (drawerKind === "tasks") {
      const tasks=getState().items.filter(t=>t.id!=='main');
      const shown=filterTasks(tasks,taskFilter,taskQuery), counts=taskCounts(tasks);
      target.innerHTML=`<div class="inspector-intro"><span class="inspector-label">把研究分开，随时接续</span><p>任务各自保留对话、来源与设置，共享适用范围内的记忆。</p></div><div class="drawer-toolbar"><input type="search" id="drawer-task-search" aria-label="搜索任务" placeholder="搜索研究课题…" value="${esc(taskQuery)}"><button type="button" class="primary" data-create-task>${icon('plus')}新建</button></div><div class="task-filter" role="group" aria-label="任务状态">${[['all','全部'],['active','进行中'],['completed','已完成'],['archived','已归档']].map(([value,label])=>`<button type="button" aria-pressed="${taskFilter===value}" data-task-filter="${value}">${label} <span>${counts[value]}</span></button>`).join('')}</div><p class="panel-count" role="status">${shown.length} 个${taskQuery?'匹配的':''}任务</p><div class="drawer-task-results">${taskCards(shown)}</div>`;
      $('#drawer-task-search').oninput=event=>{
        taskQuery=event.target.value;
        const matches=filterTasks(tasks,taskFilter,taskQuery);
        target.querySelector('.drawer-task-results').innerHTML=taskCards(matches);target.querySelector('.panel-count').textContent=matches.length+' 个匹配的任务';
      };
    }
  }
  function taskCards(tasks) {
    return tasks.length?tasks.map(t=>`<button type="button" class="task-card" data-open-task="${esc(t.id)}"><div class="task-card-top"><span class="task-card-icon">${icon('task')}</span><strong>${esc(t.name)}</strong>${icon('diagonal')}</div><span class="task-card-state" data-state="${esc(t.status)}"><i></i>${esc(taskStatus(t))}</span><small>${esc(getState().projects.find(p=>p.id===t.project_id)?.name || '未绑定项目')}</small></button>`).join(''):'<div class="empty-state"><span class="empty-icon">'+icon('task')+'</span><strong>这里暂时没有任务</strong><span>试试其他筛选，或为想持续研究的课题新建任务。</span></div>';
  }
  function confirmAction({title,description,preview='',label='确认'}) {
    const dialog=$('#confirm-action-dialog');
    $('#confirm-action-title').textContent=title;$('#confirm-action-copy').textContent=description;
    $('#confirm-action-preview').textContent=preview;$('#confirm-action-preview').hidden=!preview;
    $('#confirm-action-submit').textContent=label;dialog.returnValue='';dialog.showModal();dialog.querySelector('.secondary').focus();
    $('#confirm-action-submit').onclick=()=>dialog.close('confirmed');
    return new Promise(resolve=>dialog.addEventListener('close',()=>resolve(dialog.returnValue==='confirmed'),{once:true}));
  }
  function renderNotes() {
    const q = $("#memory-search").value.toLowerCase();
    const notes = getState().notes.filter((n) => n.content.toLowerCase().includes(q));
    $("#notes-list").innerHTML = notes.length
      ? notes
          .map(
            (n) =>
              `<article class="note-item ${n.status === "disabled" || n.status === "archived" ? "disabled" : ""}${n.id === memoryFocusId ? " is-focused" : ""}" data-memory-note="${esc(n.id)}"><p>${esc(n.content)}</p><div class="source-meta"><span>${memoryStatusLabels[n.status] || esc(n.status)}</span><span>${memoryTierLabels[n.tier] || "长期"} · ${esc(n.priority || "P1")}</span><span>${esc(scopeLabels[n.scope])}${n.project_id ? " · " + esc(getState().projects.find((p) => p.id === n.project_id)?.name || "") : n.item_id ? " · " + esc(getState().items.find((t) => t.id === n.item_id)?.name || "") : ""}</span><span>${n.reference_date ? `资料 ${esc(n.reference_date)}` : `记录 ${esc(String(n.created_at || "").slice(0, 10))}`}</span><span>${n.source === "conversation" ? "来自对话" : n.source === "legacy" ? "旧记录保留" : "手动保存"}</span>${n.source_message_id ? `<span>消息 #${n.source_message_id}</span>` : ""}</div><div class="note-actions"><button class="subtle" data-note="${n.id}" data-action="edit">编辑</button><button class="subtle" data-note="${n.id}" data-action="toggle">${n.status === "active" ? "停用" : "恢复"}</button><button class="subtle danger-text" data-note="${n.id}" data-action="delete">遗忘</button></div></article>`,
          )
          .join("")
      : '<div class="empty-state">' +
        (q ? "没有找到匹配的记忆。" : "把希望长期沿用的偏好，留在这里。") +
        "</div>";
    if (memoryFocusId) {
      const focus = document.querySelector(`[data-memory-note="${CSS.escape(memoryFocusId)}"]`);
      if (focus) focus.scrollIntoView({ block: "nearest" });
      memoryFocusId = null;
    }
  }
  function editNote(id = null) {
    noteId = id;
    const n = getState().notes.find((n) => n.id === id);
    $("#note-title").textContent = id ? "编辑记忆" : "添加记忆";
    $("#note-content").value = n?.content || "";
    $("#note-scope").textContent = "个人记忆共享，项目记忆按项目使用。";
    $("#note-range").value = n?.scope || "personal";
    $("#note-tier").value = n?.tier || "durable";
    $("#note-priority").value = n?.priority || "P1";
    $("#note-kind").value = n?.kind || "note";
    $("#note-reference-date").value = n?.reference_date || "";
    $("#note-project").innerHTML = projectOptions(n?.project_id || getState().item.project_id);
    updateNoteScope();
    $("#note-dialog").showModal();
  }
  $("#note-form").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api("/api/notes", {
        item: getItemId(),
        id: noteId,
        revision: getState().notes.find((n) => n.id === noteId)?.revision,
        scope: $("#note-range").value,
        project_id: Number($("#note-project").value) || null,
        tier: $("#note-tier").value,
        priority: $("#note-priority").value,
        kind: $("#note-kind").value,
        reference_date: $("#note-reference-date").value || null,
        content: $("#note-content").value,
      });
      $("#note-dialog").close();
      await reload();
      notify("记忆已保存");
    } catch (error) {
      if(!showFormError(error.message)) notify(error.message);
    }
  };
  $("#drawer-content").onclick = async (e) => {
    if(e.target.closest('[data-create-task]')){$('#new-task').click();return;}
    const filter=e.target.closest('[data-task-filter]');
    if(filter){taskFilter=filter.dataset.taskFilter;renderDrawer();$('#drawer-content [data-task-filter="'+taskFilter+'"]').focus();return;}
    const task = e.target.closest("[data-open-task]");
    if (task) { closeDrawer(); return reload(task.dataset.openTask); }
    const learningButton = e.target.closest("[data-learning]");
    if (learningButton) {
      const evidence = getState().learning.flatMap((l) => l.evidence).find((r) => r.id === Number(learningButton.dataset.learning));
      if (learningButton.dataset.action === "correct") {
        learningId = evidence.id;
        $("#learning-technology").value = evidence.technology;
        $("#learning-method").value = evidence.method;
        $("#learning-evidence").value = "";
        $("#learning-dialog").showModal();
        return;
      }
      if (!await confirmAction({title:'撤销这条学习证据？',description:'后续掌握情况将按剩余证据重新计算。撤销不会删除原始对话。',preview:evidence.evidence,label:'撤销证据'})) return;
      try { await api("/api/learning", {id: evidence.id, action: "revoke"}); await reload(); }
      catch (error) { if(!showFormError(error.message)) notify(error.message); }
      return;
    }
    const b = e.target.closest("[data-note]");
    if (!b) return;
    const note = getState().notes.find((n) => n.id === b.dataset.note);
    if (b.dataset.action === "edit") return editNote(note.id);
    if (
      b.dataset.action === "delete" &&
      !await confirmAction({title:'遗忘这条记忆？',description:'记忆及其修订正文将被清除，无法在记忆页恢复。已有聊天、备份和已发送的信息不会删除。',preview:note.content,label:'遗忘记忆'})
    )
      return;
    try {
      await api("/api/notes", {
        item: getItemId(),
        id: note.id,
        revision: note.revision,
        status:
          b.dataset.action === "delete"
            ? "deleted"
            : note.status === "active"
              ? "disabled"
              : "active",
      });
      await reload();
    } catch (error) {
      if(!showFormError(error.message)) notify(error.message);
    }
  };
  $("#context").onclick = () => openContext();
  $("#task-center").onclick = () => openDrawer("tasks");
  function updateNoteScope() {
    $("#note-project").hidden = $("#note-project-label").hidden = $("#note-range").value !== "project";
  }
  $("#note-range").onchange = updateNoteScope;
  $("#project-form").onsubmit = async (e) => {
    e.preventDefault();
    try {
      const project = await api("/api/projects", {name: $("#project-name").value, description: $("#project-description").value,
        allow_model_description:$('#project-description-allow').checked});
      await api("/api/item", {item: getItemId(), project_id: project.id});
      $("#project-dialog").close(); $("#project-form").reset(); await reload();
    } catch (error) { if(!showFormError(error.message)) notify(error.message); }
  };
  $("#learning-form").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api("/api/learning", {id: learningId, action: "correct", technology: $("#learning-technology").value,
        method: $("#learning-method").value, evidence: $("#learning-evidence").value});
      $("#learning-dialog").close(); await reload();
    } catch (error) { if(!showFormError(error.message)) notify(error.message); }
  };
  $("#close-drawer").onclick = closeDrawer;
  $("#drawer-backdrop").onclick = closeDrawer;
  function invalidate() {
    sourceCache = new Map();
    inspectedMessages.clear();
  }
  function openMemory(id) {
    memoryFocusId = id;
    openDrawer('memory');
  }
  return {
    sourcesFor, invalidate, openMemory, openContext,
    open: openDrawer, close: closeDrawer, render: renderDrawer,
    get kind() { return drawerKind; },
  };
}
