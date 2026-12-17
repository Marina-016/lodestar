import {mountInsights} from './project-insights.mjs';
import {mountReader} from './study-reader.mjs';
import { initializeArxiv } from './arxiv-picker.mjs';
import { escape as esc, safeUrl } from './markdown.mjs';
import { scopes, noteRow, noteDetail, paperList, paperDetail, projectRow, projectDetail, stamp } from './library-views.mjs';
import {mountDiagrams} from './diagrams.mjs';
import {selectPaperTab,paperViewState,restorePaperView,paperTabKey,paperCitation} from './paper-detail.mjs';
import {editInlineNote,readPaperDraft} from './paper-note-editor.mjs';
import { initializeNavigation, initializeMobileNavigation, showFormError, clearFormError, revealDetail, hideDetail } from './navigation.mjs';
import { $, apiClient, pagination } from './ui.mjs';
import {methodReference,readingStates, masteryStates, eventNames, evidenceLevels, stateOptions, observationHTML, discussionNotesHTML, paperEvidenceHTML, clipHTML} from './paper-study.mjs';
if(location.pathname==='/memory' && new URLSearchParams(location.search).get('tab')==='papers')history.replaceState(null,'','/papers'+location.search);
initializeNavigation();
initializeMobileNavigation();
const api = apiClient('请求未完成');
const isProjects = location.pathname === '/projects';
const params = new URLSearchParams(location.search);
const isKnowledge = location.pathname==='/memory' && params.get('tab')!=='papers';
const knowledgePapers = isKnowledge && ['study','notes'].includes(params.get('view'));
const isPaperPage = !isProjects && (!isKnowledge || knowledgePapers);
const paperView=knowledgePapers ? params.get('view') : params.get('view')==='favorites'?'favorites':'all';
if(isPaperPage)$('.library-scroll').classList.add('paper-library');
let questionedOnly=params.get('review')==='1';
let library, records = [], selected = null, detail = null, memoryHistory = null;
let mode = isPaperPage && !['learning'].includes(params.get('tab')) ? 'papers' : !isProjects && ['papers','personal','project','task','learning'].includes(params.get('tab')) ? params.get('tab') : '', page = 1, total = 0, epoch = 0, timer, editing = null, learningEditing = null, paperEditing = null, pending = false;
let contextItem = params.get('item');
try { contextItem ||= localStorage.getItem('lodestar-item'); } catch {}
contextItem ||= 'main';
if(isPaperPage && !knowledgePapers) {
  $('[data-arxiv]').hidden=false;
  $('#add-entry').className='subtle';
  initializeArxiv({api, current:()=>contextItem, choose:url=>{
    location.href='/?'+new URLSearchParams({item:contextItem, study:url.split('/').pop()});
  }});
}

function notice(text) { $('#page-notice').textContent = text; $('#page-notice').hidden = !text; }
function toast(text) {
  $('#toast').textContent = text; $('#toast').hidden = false;
  clearTimeout(timer); timer = setTimeout(()=>$('#toast').hidden=true,4500);
}
const taskName = () => library.items.find(t=>t.id===contextItem)?.name || '主对话';
function options(rows, id, name='name') { return rows.map(r=>`<option value="${esc(String(r.id))}"${r.id===id ? ' selected' : ''}>${esc(r[name])}</option>`).join(''); }
function empty(title, text) { return `<div class="library-empty"><strong>${esc(title)}</strong>${esc(text)}</div>`; }
function renderRows() {
  const showPapers = !isProjects && mode==='papers' && records.length;
  $('#entry-list').innerHTML = showPapers ? paperList(records,selected) : records.length ? records.map(r=> isProjects ? projectRow(r,selected) : mode==='learning' ?
    `<button class="library-row ${selected===r.technology+'|'+r.method ? 'selected' : ''}" data-learning-index="${records.indexOf(r)}"><strong>${esc(r.technology)}</strong><span class="row-text">${esc(r.method || '未指定具体方法')}</span><span class="paper-tags"><i>${esc(r.technology)}</i>${r.method?`<i>${esc(r.method)}</i>`:''}</span><span class="row-meta">${Number(r.event_count)} 条学习记录 · ${Number(r.paper_count||0)} 篇来源论文 · ${esc(evidenceLevels[r.mastery] || '尚无掌握验证')}</span></button>` : noteRow(r,selected)).join('') :
    isProjects ? empty('让研究有一个项目落点','从 GitHub 导入真实工作区，或先记录一个项目的目标与约束。') :
    mode==='papers' && paperView==='favorites' ? empty('没有匹配的收藏','在论文详情点击「收藏」，就能从这里再次打开。') :
    knowledgePapers ? empty(paperView==='notes'?'没有匹配的笔记':'没有匹配的学习记录','在论文中记录笔记，或从对话选段整理。') :
    mode==='papers' ? ($('#library-search').value || $('#status-filter').value || $('#project-filter').value || $('#mastery-filter').value || questionedOnly
      ? empty('没有匹配的学习记录','试试其他关键词，或清除筛选条件。')
      : '<div class="study-empty"><svg aria-hidden="true"><use href="#i-book"/></svg><strong>从一篇论文开始</strong><p>在 arXiv 找到感兴趣的论文，带到对话里精读。<br>有了学习记录，就能在这里继续追问、回顾笔记。</p><button type="button" class="subtle" data-start-study>去 arXiv 找论文 →</button></div>') :
    mode==='learning' ? empty('还没有匹配的学习证据','从对话中记录你讨论、尝试过的方法。助手读过论文不等于你已掌握。') :
    empty('没有匹配的记忆','添加希望长期沿用的偏好、项目事实或任务备注，也可以更换筛选条件。');
  for(const row of document.querySelectorAll('.library-row')) row.setAttribute('aria-pressed',String(row.classList.contains('selected')));
  $('#pagination').innerHTML = isProjects || mode === 'learning' ? '' :
    pagination(page, total, 40, {previous: '← 上一页', next: '下一页 →'});
}
function tabs(counts={}) {
  if (isProjects) return;
  const tabs=$('#library-tabs');
  if(isPaperPage || mode==='learning'){tabs.hidden=true;return;}
  tabs.hidden=false;
  tabs.setAttribute('aria-label','记忆分类');
  tabs.innerHTML = [['','全部'],['personal','个人'],['project','项目'],['task','任务']].map(([key,label])=>`<button data-mode="${key}" aria-pressed="${mode===key}">${label}${counts[key] ? ' · '+counts[key] : ''}</button>`).join('');
}
async function refreshLibrary() {
  library = await api('/api/library');
  if (!library.items.some(t=>t.id===contextItem)) contextItem='main';
  $('#return-chat').href = '/?item='+encodeURIComponent(contextItem);
  for (const [id,path] of [['nav-projects','/projects'],['nav-memory','/memory']]) $('#'+id).href=path+'?item='+encodeURIComponent(contextItem);
  const tasks = library.items.filter(t=>t.id!=='main' && t.status!=='archived');
  $('#task-count').textContent = library.items.filter(t=>t.id!=='main').length;
  $('#task-list').innerHTML = tasks.map(t=>`<a class="nav-item" href="/?item=${encodeURIComponent(t.id)}"><svg><use href="#i-task" /></svg><span class="task-name">${esc(t.name)}</span></a>`).join('');
  $('#tasks-empty').hidden = !!tasks.length;
  $('#tasks-empty').textContent=library.items.some(t=>t.id!=='main')?'已归档任务可在「查看全部」中找回':'暂无研究任务';
  const project = $('#project-filter').value || params.get('project') || '';
  $('#project-filter').innerHTML = '<option value="">所有项目</option>'+options(library.projects,Number(project));
  if(mode==='papers') updatePaperFilters();
}
async function load() {
  const version = ++epoch;
  $('#list-summary').textContent = '正在读取…';
  try {
    if (isProjects) {
      const q = $('#library-search').value.toLocaleLowerCase();
      records = library.projects.filter(p=>(!$('#status-filter').value || p.status===$('#status-filter').value)
        && (p.name+' '+(p.description||'')+' '+(p.repository?.repository||'')).toLocaleLowerCase().includes(q));
      total=records.length; $('#list-summary').textContent=total+' 个项目';
    } else if (mode==='papers') {
      const query = new URLSearchParams({view:paperView,query:$('#library-search').value,status:$('#status-filter').value,page:String(page),sort:$('#paper-sort').value});
      if ($('#project-filter').value) query.set('project',$('#project-filter').value);
      if($('#mastery-filter').value) query.set('mastery',$('#mastery-filter').value);
      if(questionedOnly)query.set('questioned','1');
      const result = await api('/api/papers?'+query);
      if (version!==epoch) return;
      records=result.papers; total=result.total;
      $('#list-summary').textContent=`${total} 篇${questionedOnly?'有待厘清主题的':''}论文`;
    } else if (mode==='learning') {
      const result = await api('/api/learning-library?query='+encodeURIComponent($('#library-search').value));
      if (version!==epoch) return;
      records=result.profiles; total=result.matching_profiles;
      $('#list-summary').textContent=`${total} 项匹配 · ${result.active_profiles} 项已记录方法${result.profiles_truncated ? ' · 当前展示前 20 项，请搜索其余方法' : ''}`;
    } else {
      const query = new URLSearchParams({query:$('#library-search').value,scope:mode,status:$('#status-filter').value,page:String(page)});
      if ($('#project-filter').value && !['personal','task'].includes(mode)) query.set('project',$('#project-filter').value);
      const result = await api('/api/memory-library?'+query);
      if (version!==epoch) return;
      records=result.notes; total=result.total; tabs(result.counts);
      $('#list-summary').textContent=`${total} 条匹配 · 仅启用的记忆会按范围参与后续对话`;
    }
    renderRows();
  } catch(error) { if(version===epoch) { $('#list-summary').textContent='读取失败'; notice(error.message); } }
}
function clearDetail() { hideDetail(); selected=null; detail=null; memoryHistory=null; const url=new URL(location.href);for(const key of ['paper','topic','note','clip'])url.searchParams.delete(key);if(isProjects)url.searchParams.delete('project');history.replaceState(null,'',url); $('#entry-detail').innerHTML='<div class="library-placeholder">选择一项，查看内容与来历。</div>'; }
async function openProject(id) {
  selected=Number(id); renderRows();
  const expected=selected;
  try {
    const value=await api('/api/project?id='+selected);
    if(selected!==expected) return;
    detail=value;
    const url=new URL(location.href);
    url.searchParams.set('project',selected);
    history.replaceState(history.state,'',url);
    $('.library-scroll').classList.remove('project-focus');
    $('#entry-detail').innerHTML=projectDetail(detail,taskName()); revealDetail();
    mountInsights($('#entry-detail'),api,detail,contextItem);
    if(Number(params.get('project'))===detail.id&&['profile','suggestions'].includes(params.get('panel'))){
      $('#entry-detail').querySelector('[data-project-panel="'+params.get('panel')+'"]').click();
      params.delete('panel');
    }
  } catch(error) { if(selected===expected) notice(error.message); }
}
async function openNote(id) {
  selected=id; detail=records.find(n=>n.id===id); renderRows();
  try {
    const result=await api('/api/memory-history?id='+encodeURIComponent(id));
    if(selected!==id) return;
    memoryHistory=result;
    // Never combine a stale row with a newer content history across tabs.
    if(result.revision!==detail.revision) { clearDetail(); await load(); return toast('这条记忆已更新，请重新打开'); }
    $('#entry-detail').innerHTML=noteDetail(detail,result); revealDetail();
  } catch(error) { if(selected===id) notice(error.message); }
}
function syncStudySave(form){
  if(!form)return;
  const changed=[...form.querySelectorAll('select')].some(field=>!field.selectedOptions[0]?.defaultSelected);
  form.querySelector('[type=submit]').disabled=!changed;
}
function renderPaper(value,view){
  $('#entry-detail').innerHTML=paperDetail(value);restorePaperView($('#entry-detail'),view);
  if($('#paper-tab-reader')){
    if(params.get('reader')==='1' && String(value.paper.id)===params.get('paper')){
      selectPaperTab($('#entry-detail'),'reader');
      params.delete('reader');
    }
    mountReader($('#paper-panel-reader'),api,value.paper,contextItem);
  }
  markPaperDrafts(value.paper.id);syncStudySave($('#paper-study-form'));mountDiagrams($('#entry-detail'));revealDetail();
  watchClips();
  if(view?.paperId===String(value.paper.id)&&Number.isFinite(view.scrollTop))$('.library-scroll').scrollTop=view.scrollTop;
}
function markPaperDrafts(id){
  for(const button of $('#entry-detail').querySelectorAll('[data-edit-paper-note]')){
    if(readPaperDraft(id,button.dataset.editPaperNote))button.textContent='继续编辑';
  }
}
function showingPaper(id){return mode==='papers'&&selected===id&&$('.library-scroll').classList.contains('detail-visible');}
let clipTimer;
const clipPath=id=>'/api/paper-excerpt?id='+Number(id);
function refreshClip(value){
  if(!showingPaper(value.paper_id))return;
  const node=document.getElementById('paper-clip-'+value.id);
  if(!node)return;
  const expanded=node.open;
  const focused=node.contains(document.activeElement);
  node.outerHTML=clipHTML(value);
  const next=document.getElementById('paper-clip-'+value.id);
  next.open=expanded;
  if(focused)next.querySelector('summary').focus({preventScroll:true});
  detail.clips=detail.clips.map(clip=>clip.id===value.id?value:clip);
  markPaperDrafts(value.paper_id);mountDiagrams(next);
}
function watchClips(){
  clearTimeout(clipTimer);
  const paper=selected, clips=(detail?.clips||[]).filter(clip=>clip.status==='pending');
  if(!showingPaper(paper)||!clips.length)return;
  clipTimer=setTimeout(async()=>{
    const values=await Promise.allSettled(clips.map(clip=>api(clipPath(clip.id))));
    if(!showingPaper(paper))return;
    for(const result of values)if(result.status==='fulfilled'&&result.value.status!=='pending')refreshClip(result.value);
    watchClips();
  },1600);
}
async function openPaperNote(button) {
  const paperId=selected, target=button.dataset.editPaperNote;
  if(!showingPaper(paperId))return;
  if(target==='personal'){
    selectPaperTab($('#entry-detail'),'notes');
    const section=$('.paper-personal-note');
    const trigger=section.querySelector('[data-edit-paper-note]');
    const host=section.querySelector('[data-note-content]');
    if(host.classList.contains('paper-note-editing')){
      host.querySelector('[contenteditable="true"]')?.focus();
      return;
    }
    editInlineNote(host,trigger,detail.paper.study.note,async body=>{
      if(pending)throw new Error('正在保存其他修改，请稍后重试');
      pending=true;
      try{
        const result=await api('/api/paper-study',{id:paperId,revision:detail.paper.study.revision,note:body});
        const study=result.paper.study;
        if(showingPaper(paperId)){
          detail.paper.study=study;
          trigger.textContent=study.note ? '编辑笔记' : '写笔记';
          toast('笔记已保存');
        }
        return study.note;
      }finally{pending=false;}
    },mountDiagrams,{paper:paperId,topic:target});
    host.scrollIntoView({block:'nearest'});
    return;
  }
  const clipId=target.startsWith('clip:')?Number(target.slice(5)):0;
  const topicId=Number(target);
  button.disabled=true;
  try {
    const note=await api(clipId?clipPath(clipId):'/api/paper-discussions?'+new URLSearchParams({paper:String(paperId),topic:String(topicId)}));
    if(!showingPaper(paperId)||!button.isConnected)return;
    const host=button.closest('.paper-discussion').querySelector('[data-note-content]');
    editInlineNote(host,button,note.note,async body=>{
      if(pending)throw new Error('正在保存其他修改，请稍后重试');
      pending=true;
      try{
        const saved=clipId?await api('/api/paper-excerpt',{action:'edit',id:clipId,revision:note.revision,note:body}):
          await api('/api/paper-discussions',{paper_id:paperId,topic_id:topicId,version:note.edit_version,body});
        if(showingPaper(paperId)){
          if(clipId)detail.clips=detail.clips.map(old=>old.id===saved.id?saved:old);
          else{
            detail.discussions.notes=detail.discussions.notes.map(old=>old.id===saved.id ? saved : old);
            const evidence=button.closest('.paper-discussion')?.querySelector('.paper-note-evidence');
            if(evidence)evidence.innerHTML=paperEvidenceHTML(saved);
          }
          toast('笔记已保存');
        }
        return saved.note;
      }finally{pending=false;}
    },mountDiagrams,{paper:paperId,topic:target});
  } catch(exc) { if(showingPaper(paperId))notice(exc.message); }
  finally { button.disabled=false; }
}
async function openPaper(id,view=paperViewState($('#entry-detail')),topicId=null,{personal=false,clipId=null}={}) {
  selected=Number(id); detail=records.find(p=>p.id===selected); renderRows();
  const expected=selected;
  try {
    const project=$('#project-filter').value;
    const query=new URLSearchParams({id:String(selected)});
    if(project)query.set('project',project);
    if(Number.isSafeInteger(topicId)&&topicId>0)query.set('topic',String(topicId));
    const result=await api('/api/papers?'+query);
    if(selected!==expected) return;
    detail=result;
    renderPaper(result,view);
    const topic=topicId&&document.getElementById('paper-note-'+topicId),clip=clipId&&document.getElementById('paper-clip-'+clipId);
    if(topic||clip){
      selectPaperTab($('#entry-detail'),'notes');
      const target=topic||clip;
      target.open=true;
      target.scrollIntoView({block:'nearest'});
      target.querySelector('summary')?.focus({preventScroll:true});
    }else if(personal){
      selectPaperTab($('#entry-detail'),'notes');
      const note=$('#paper-personal-note');
      note?.scrollIntoView({block:'nearest'});
      note?.querySelector('h3').focus({preventScroll:true});
    }
    if(isPaperPage){
      const url=new URL(location.href);
      url.searchParams.set('paper',String(selected));
      if(topic)url.searchParams.set('topic',String(topicId));else url.searchParams.delete('topic');
      if(clip&&!topic)url.searchParams.set('clip',String(clipId));else url.searchParams.delete('clip');
      if(personal&&!topic&&!clip)url.searchParams.set('note','mine');else url.searchParams.delete('note');
      history.replaceState(null,'',url);
    }
  } catch(error) { if(selected===expected) notice(error.message); }
}
function openLearning(index) {
  detail=records[Number(index)]; selected=detail.technology+'|'+detail.method; renderRows();
  $('#entry-detail').innerHTML=`<div class="detail-heading"><span class="eyebrow">知识与方法</span><h2>${esc(detail.technology)}</h2></div><p class="memory-body">${esc(detail.method || '未指定具体方法')}</p><p class="fineprint">${esc(evidenceLevels[detail.mastery] || '尚无掌握验证')} · ${Number(detail.event_count)} 条有效事件</p>${detail.evidence.map(e=>`<article class="detail-section"><p class="row-meta">${esc(eventNames[e.event] || '学习记录')} · ${stamp(e.created_at)}</p>${observationHTML(e.evidence)}${safeUrl(e.paper_url) ? `<a class="text-link" href="${esc(safeUrl(e.paper_url))}" target="_blank" rel="noopener noreferrer">关联论文 ↗</a>` : ''}<div class="library-actions detail-actions"><button class="secondary" data-correct="${e.id}">纠正</button><button class="subtle" data-revoke="${e.id}">撤销证据</button></div></article>`).join('')}`; revealDetail();
}
function owners() {
  const scope=$('#entry-scope').value;
  $('#entry-owner').hidden=$('#entry-owner-label').hidden=scope==='personal';
  $('#entry-owner-label').textContent=scope==='project' ? '所属项目' : '所属任务';
  $('#entry-owner').innerHTML=scope==='project' ? options(library.projects,detail?.project_id) : options(library.items,detail?.item_id || contextItem);
  if(scope==='project' && !library.projects.length) $('#entry-owner').innerHTML='<option value="">请先在项目页创建项目</option>';
  $('#entry-owner').required=scope!=='personal';
}
function editNote(value=null) {
  editing=value;
  $('#entry-title').textContent=value ? '编辑记忆' : '添加记忆';
  $('#entry-content').value=value?.content || '';
  $('#entry-scope').value=value?.scope || ($('#project-filter').value ? 'project' : 'personal');
  $('#entry-tier').value=value?.tier || 'durable';
  $('#entry-priority').value=value?.priority || 'P1';
  $('#entry-kind').value=value?.kind || 'note';
  $('#entry-reference-date').value=value?.reference_date || '';
  owners();
  if(!value && $('#project-filter').value) $('#entry-owner').value=$('#project-filter').value;
  $('#entry-dialog').showModal(); $('#entry-content').focus();
}
function editProject(value=null) {
  editing=value;
  $('#project-editor-title').textContent=value ? '编辑项目' : '新建项目';
  $('#project-name').value=value?.name || ''; $('#project-description').value=value?.description || '';
  $('#project-status').value=value?.status || 'active';
  $('#project-description-allow').checked=value?.allow_model_description || false;
  $('#readme-permission').hidden=!value?.readme;
  $('#project-readme-allow').checked=!!value?.repository?.allow_model_readme;
  $('#project-editor').showModal(); $('#project-name').focus();
}
function splitValues(value) { return Array.isArray(value) ? value.join(', ') : ''; }
function editPaper(value=null) {
  paperEditing=value;
  const paper=value?.paper || {}, relation=value?.project || {};
  const selectedProject=relation.project_id || Number($('#project-filter').value) || '';
  $('#paper-editor-title').textContent=value ? '编辑论文资料' : '添加论文';
  $('#paper-title').value=paper.title || '';
  $('#paper-url').value=paper.canonical_url || '';
  $('#paper-authors').value=splitValues(paper.authors);
  $('#paper-year').value=paper.published_year || '';
  $('#paper-venue').value=paper.venue || '';
  $('#paper-keywords').value=splitValues(paper.recorded_keywords || paper.keywords);
  $('#paper-project').innerHTML='<option value="">暂不关联项目</option>'+options(library.projects,Number(selectedProject));
  $('#paper-project').value=String(selectedProject);
  $('#paper-status').value=paper.study?.status || relation.status || 'inbox';
  $('#paper-priority').value=relation.priority || 'normal';
  $('#paper-relevance').value=relation.relevance || 'unassessed';
  $('#paper-tags').value=splitValues(relation.tags);
  $('#paper-note').value=relation.note || '';
  $('#paper-editor').showModal(); $('#paper-title').focus();
}
async function save(form,event,action) {
  event.preventDefault(); if(pending) return;
  pending=true; const controls=[...form.querySelectorAll('button,input,select,textarea')];
  const previous=controls.map(e=>e.disabled); controls.forEach(e=>e.disabled=true);
  form.setAttribute('aria-busy','true'); clearFormError(form);
  const submit=form.querySelector('[type=submit]'), label=submit?.textContent; if(submit) submit.textContent='正在保存…';
  try { await action(); } catch(error) {
    notice(error.message); if(!showFormError(error.message)) toast(error.message);
    if(error.data?.project_id) { $('#import-dialog').close(); await refreshLibrary(); await load(); await openProject(error.data.project_id); }
  } finally { controls.forEach((e,i)=>e.disabled=previous[i]); form.removeAttribute('aria-busy'); if(submit) submit.textContent=label; pending=false; }
}
$('#entry-form').onsubmit=e=>save($('#entry-form'),e,async()=>{
  const scope=$('#entry-scope').value;
  await api('/api/notes',{item:contextItem,id:editing?.id,revision:editing?.revision,scope,
    project_id:scope==='project' ? Number($('#entry-owner').value) : null,
    ...(scope==='task' ? {item_id:$('#entry-owner').value} : {}),
    tier:$('#entry-tier').value,priority:$('#entry-priority').value,kind:$('#entry-kind').value,
    reference_date:$('#entry-reference-date').value || null,
    content:$('#entry-content').value});
  $('#entry-dialog').close(); clearDetail(); await load(); toast('记忆已保存');
});
$('#project-editor-form').onsubmit=e=>save($('#project-editor-form'),e,async()=>{
  const result=await api('/api/project-save',{id:editing?.id,revision:editing?.revision,name:$('#project-name').value,
    description:$('#project-description').value,status:$('#project-status').value,
    allow_model_description:$('#project-description-allow').checked,allow_model_readme:$('#project-readme-allow').checked});
  $('#project-editor').close(); await refreshLibrary(); await load(); await openProject(result.id); toast('项目已保存');
});
$('#import-form').onsubmit=e=>save($('#import-form'),e,async()=>{
  $('#import-status').textContent='正在读取仓库并建立工作区，请等待；不会自动重试。';
  try {
    const result=await api('/api/project-import',{url:$('#repository-url').value,branch:$('#repository-branch').value});
    $('#import-dialog').close(); await refreshLibrary(); await load(); await openProject(result.id); notice('项目与本地 Git 工作区已建立；资料尚未授权给模型。');
  } finally { $('#import-status').textContent=''; }
});
$('#learning-form').onsubmit=e=>save($('#learning-form'),e,async()=>{
  await api('/api/learning',{id:learningEditing,action:'correct',technology:$('#learning-technology').value,
    method:$('#learning-method').value,evidence:$('#learning-evidence').value});
  $('#learning-editor').close(); clearDetail(); await load(); toast('学习证据已纠正');
});
$('#paper-editor-form').onsubmit=e=>save($('#paper-editor-form'),e,async()=>{
  const projectId=Number($('#paper-project').value) || null;
  const existing=paperEditing?.paper, relation=paperEditing?.project;
  const result=await api('/api/paper-library',{action:'save',id:existing?.id,revision:existing?.revision,study_revision:existing?.study?.revision,
    title:$('#paper-title').value,url:$('#paper-url').value,
    authors:$('#paper-authors').value, published_year:$('#paper-year').value ? Number($('#paper-year').value) : null,
    venue:$('#paper-venue').value,keywords:$('#paper-keywords').value,metadata_source:existing?.metadata_source || 'manual',
    project_id:projectId,status:$('#paper-status').value,priority:$('#paper-priority').value,
    relevance:$('#paper-relevance').value,tags:$('#paper-tags').value,note:$('#paper-note').value,
    reading_depth:relation?.reading_depth || 'metadata'});
  const view=paperViewState($('#entry-detail'));
  $('#paper-editor').close(); paperEditing=null; clearDetail(); await load(); await openPaper(result.paper.id,view); toast('论文资料已保存');
});
$('#entry-detail').onclick=async event=>{
  if(event.target.closest('#paper-panel-reader,[data-insight]'))return;
  const button=event.target.closest('button'); if(!button || pending) return;
  if(button.dataset.paperTab)return selectPaperTab($('#entry-detail'),button.dataset.paperTab);
  if(button.dataset.applyTopic){
    const paper=detail.paper, topic=button.dataset.applyTopic;
    if(button.closest('.paper-discussion').querySelector('[contenteditable="true"]'))return toast('请先保存正在编辑的笔记');
    button.disabled=true;
    try{
      const note=await api('/api/paper-discussions?'+new URLSearchParams({paper:paper.id,topic}));
      if(!button.isConnected||selected!==paper.id)return;
      const reference=methodReference(paper,note);
      if(reference.length>24000)return toast('这条笔记较长，请选择需要的段落加入参考文本');
      const key=crypto.randomUUID();
      sessionStorage.setItem('lodestar-method',JSON.stringify({key,item:contextItem,reference,created:Date.now()}));
      location.assign('/?'+new URLSearchParams({item:contextItem,method:key}));
    }catch(e){notice(e.message);}
    finally{button.disabled=false;}
    return;
  }
  if(button.dataset.editPaperNote)return openPaperNote(button);
  if(button.dataset.retryClip){
    button.disabled=true;
    try{
      const clip=await api('/api/paper-excerpt',{action:'retry',id:Number(button.dataset.retryClip)});
      if(clip.message)toast(clip.message);
      refreshClip(clip);watchClips();
    }catch(error){notice(error.message);}
    finally{button.disabled=false;}
    return;
  }
  if(button.dataset.discussionBefore){
    const paper=selected,cursor=button.dataset.discussionBefore;button.disabled=true;
    try{const packet=await api('/api/paper-discussions?paper='+paper+'&before='+cursor);if(selected!==paper||!button.isConnected)return;packet.notes=packet.notes.filter(note=>!document.getElementById('paper-note-'+note.id));button.insertAdjacentHTML('beforebegin',discussionNotesHTML(packet));button.remove();markPaperDrafts(paper);mountDiagrams($('#paper-discussions'));}
    catch(error){notice(error.message);button.disabled=false;}return;
  }
  const action=button.dataset.action;
  const originalLabel=button.textContent;
  if(action==='favorite-paper'){
    const paper=detail.paper;
    button.disabled=true;
    try{
      const result=await api('/api/paper-favorite',{id:paper.id,favorite:!paper.favorite});
      paper.favorite=result.favorite;
      button.textContent=result.favorite?'已收藏':'收藏';
      button.setAttribute('aria-pressed',String(result.favorite));
      if(paperView==='favorites')await load();
    }catch(error){toast(error.message);}
    finally{button.disabled=false;}
    return;
  }
  if(button.dataset.projectPanel){
    const panel=button.dataset.projectPanel;
    const focus=['profile','suggestions'].includes(panel);
    $('.library-scroll').classList.toggle('project-focus',focus);
    if(focus)$('.library-scroll').scrollTop=0;
    const projectURL=new URL(location.href);
    if(focus)projectURL.searchParams.set('panel',panel);else projectURL.searchParams.delete('panel');
    history.replaceState(null,'',projectURL);
    for(const tab of $('#entry-detail').querySelectorAll('[data-project-panel]'))tab.setAttribute('aria-pressed',String(tab===button));
    for(const view of $('#entry-detail').querySelectorAll('[data-project-view]'))view.hidden=view.dataset.projectView!==panel;
    return;
  }
  if(action==='edit-note') return editNote(detail);
  if(action==='edit-project') return editProject(detail);
  if(action==='edit-paper') return editPaper(detail);
  if(action==='use-paper') return location.assign('/?item='+encodeURIComponent(contextItem)+'&paper='+encodeURIComponent(detail.paper.id));
  if(action==='project-files') return openFiles();
  if(action==='vault-notes') return openVault();
  if(button.dataset.correct) {
    const evidence=detail.evidence.find(e=>e.id===Number(button.dataset.correct)); learningEditing=evidence.id;
    $('#learning-technology').value=evidence.technology; $('#learning-method').value=evidence.method;
    $('#learning-evidence').value=''; $('#learning-editor').showModal(); return;
  }
  button.disabled=true;
  try {
    if(action==='refresh-impact') {
      const id=detail.paper.id, project=$('#project-filter').value;
      button.textContent='正在查询…';
      const result=await api('/api/paper-library',{action:'refresh_impact',id,project_id:project ? Number(project) : null});
      if(showingPaper(id) && $('#project-filter').value===project) {
        const view=paperViewState($('#entry-detail'));detail=result;renderPaper(result,view);
        toast('指标查询已结束；缺失和限流状态请查看各来源说明');
      }
      return;
    }
    if(button.dataset.revoke) {
      if(!confirm('撤销这条学习证据？后续掌握情况将依据剩余证据重新计算。')) return;
      await api('/api/learning',{id:Number(button.dataset.revoke),action:'revoke'});
      clearDetail(); await load(); return;
    }
    if(action==='toggle-note' || action==='forget-note') {
      if(action==='forget-note' && !confirm('确认遗忘这条记忆及其修订正文？已有聊天、备份和已外发信息不会删除。此操作无法在记忆页恢复。')) return;
      await api('/api/notes',{item:contextItem,id:detail.id,revision:detail.revision,status:action==='forget-note' ? 'deleted' : detail.status==='active' ? 'disabled' : 'active'});
      clearDetail(); await load(); toast(action==='forget-note' ? '记忆及其修订正文已遗忘；聊天和备份仍保留' : '记忆状态已更新');
    } else if(action==='bind-project') {
      await api('/api/item',{item:contextItem,project_id:detail.id});
      notice('已将 '+taskName()+' 绑定到 '+detail.name+'；没有自动发送消息。');
    } else if(action==='copy-paper-citation') {
      await navigator.clipboard.writeText(paperCitation(detail.paper)); toast('已复制引用');
    } else if(action==='copy-path') {
      await navigator.clipboard.writeText(detail.workspace.path); toast('已复制工作区路径');
    } else if(action==='refresh-project') await openProject(detail.id);
    else if(action==='sync-project') {
      pending=true; notice('正在安全同步；不会覆盖改动、自动提交或推送。');
      await api('/api/project-import',{id:detail.id,revision:detail.revision});
      const id=detail.id; await refreshLibrary(); await load(); await openProject(id);
      notice('工作区已安全同步。若资料版本变化，README 外发许可已重新关闭，请检查后再授权。');
    }
  } catch(error) { notice(error.message); }
  finally { pending=false; button.disabled=false; if(action==='refresh-impact') button.textContent=originalLabel; }
};
$('#entry-detail').addEventListener('keydown',event=>paperTabKey($('#entry-detail'),event));
$('#entry-detail').addEventListener('toggle',event=>{if(event.target.matches('.paper-discussion[open]'))mountDiagrams(event.target);},true);
$('#entry-list').onclick=event=>{
  const button=event.target.closest('button'); if(!button) return;
  if(button.dataset.project) openProject(button.dataset.project);
  else if(button.dataset.entry) openNote(button.dataset.entry);
  else if(button.dataset.paper) openPaper(button.dataset.paper,undefined,Number(button.dataset.topic)||null);
  else if(button.dataset.learningIndex!==undefined) openLearning(button.dataset.learningIndex);
};
$('#pagination').onclick=event=>{ const button=event.target.closest('[data-page]'); if(button) { page=Number(button.dataset.page); clearDetail(); load(); } };
$('#library-tabs').onclick=event=>{
  const button=event.target.closest('[data-mode]'); if(!button || pending) return;
  if(isPaperPage && !['papers','learning'].includes(button.dataset.mode))return;
  mode=button.dataset.mode; page=1; clearDetail(); configureMode(); tabs();
  const next=new URLSearchParams(location.search);
  if(mode) next.set('tab',mode); else next.delete('tab');
  history.replaceState(null,'',location.pathname+(next.size ? '?'+next : ''));
  load();
};
let searchTimer;
function refreshResults() {
  clearTimeout(searchTimer);
  if(mode==='papers') updatePaperFilters();
  page=1; clearDetail(); load();
}
$('#library-search').oninput=()=>{ clearTimeout(searchTimer); searchTimer=setTimeout(refreshResults,250); };
for(const selector of ['#status-filter','#project-filter','#mastery-filter','#paper-sort']) $(selector).onchange=refreshResults;
$('#entry-scope').onchange=owners;
$('#entry-list').addEventListener('click',event=>{
  if(event.target.closest('[data-start-study]')) $('[data-arxiv]').click();
});
$('#add-entry').onclick=()=> isProjects ? editProject() : mode==='papers' ? editPaper() : editNote();
$('#import-project').onclick=()=>{ $('#import-form').reset(); $('#import-dialog').showModal(); $('#repository-url').focus(); };
for(const button of document.querySelectorAll('[data-close]')) button.onclick=()=>{if(!pending) $('#'+button.dataset.close).close();};
for(const dialog of document.querySelectorAll('dialog')) dialog.addEventListener('cancel',e=>{ if(pending) e.preventDefault(); });
$('#mastery-filter').innerHTML='<option value="">所有掌握程度</option>'+stateOptions(masteryStates,'');
const paperQuick=$('#paper-quick-filters'), filterPanel=$('#paper-filter-panel'), filterToggle=$('#paper-filter-toggle');
function showPaperFilters(open) {
  filterPanel.hidden=!open;
  filterToggle.setAttribute('aria-expanded',String(open));
}
function updatePaperFilters() {
  const status=$('#status-filter').value;
  for(const button of paperQuick.querySelectorAll('[data-paper-status]')){
    const active=button.dataset.paperStatus===status && (status!==''||!questionedOnly);
    button.setAttribute('aria-pressed',String(active));
  }
  $('[data-paper-questioned]').setAttribute('aria-pressed',String(questionedOnly));
  const count=Number(Boolean($('#project-filter').value))+Number(Boolean($('#mastery-filter').value))
    +Number(!['','reading','read'].includes(status));
  $('#paper-filter-count').hidden=!count;
  $('#paper-filter-count').textContent=count;
  $('#paper-filter-reset').disabled=!(count||status||questionedOnly);
}
function setQuestioned(value){
  questionedOnly=value;
  const url=new URL(location.href);
  if(value)url.searchParams.set('review','1');else url.searchParams.delete('review');
  history.replaceState(null,'',url);
}
paperQuick.onclick=event=>{
  const button=event.target.closest('[data-paper-status],[data-paper-questioned]');
  if(!button)return;
  if(button.hasAttribute('data-paper-questioned'))setQuestioned(!questionedOnly);
  else{
    $('#status-filter').value=button.dataset.paperStatus;
    if(!button.dataset.paperStatus)setQuestioned(false);
  }
  refreshResults();
};
filterToggle.onclick=()=>showPaperFilters(filterPanel.hidden);
$('#paper-filter-reset').onclick=()=>{
  for(const selector of ['#status-filter','#project-filter','#mastery-filter']) $(selector).value='';
  setQuestioned(false);refreshResults();
};
$('#entry-detail').addEventListener('change',event=>syncStudySave(event.target.closest('#paper-study-form')));
$('#entry-detail').addEventListener('submit',async e=>{
 const form=e.target;
 if(form.id!=='paper-study-form')return;
 e.preventDefault();
 const button=form.querySelector('[type=submit]');
 if(pending||button.disabled)return;
 const {paper}=detail,id=selected,feedback=form.querySelector('#study-feedback');
 const data={id,revision:paper.study.revision,status:$('#study-status').value,mastery:$('#study-mastery').value};
 const controls=[...form.querySelectorAll('select,button')];
 pending=true;controls.forEach(control=>control.disabled=true);feedback.textContent='正在保存…';
 try{
   await api('/api/paper-study',data);
   await load();
   if(showingPaper(id)){
     const view=paperViewState($('#entry-detail'));
     view.drafts={};
     view.open=view.open.filter(openId=>openId!=='paper-study-controls');
     await openPaper(id,view);
     $('#paper-study-controls > summary')?.focus({preventScroll:true});
   }
   toast('学习状态已保存');
 }catch(error){
   if(form.isConnected)feedback.textContent=error.message;
 }finally{
   pending=false;
   if(form.isConnected){controls.forEach(control=>control.disabled=false);syncStudySave(form);}
 }
});
function configureMode() {
  if(isProjects) return;
  const papers=mode==='papers', learning=mode==='learning';
  $('#library-search').placeholder=papers ? '搜索标题、作者或关键词…' : learning ? '搜索技术或方法…' : '搜索记忆内容…';
  $('#page-name').textContent=$('#page-title').textContent=isKnowledge ? '知识' : '论文';
  document.title='Lodestar · '+$('#page-title').textContent;
  $('#page-description').textContent=knowledgePapers ? (paperView==='notes'?'按论文回顾个人笔记、对话整理和摘录。':'从上次读到的地方继续。') : papers ? '从 arXiv 找论文，回顾阅读进度与笔记。' : learning ? '按知识点查看讨论、实践与掌握依据。' : '对话中沿用的偏好与事实。';
  $('#add-entry').textContent=papers ? '手动登记' : '添加记忆';
  $('#project-filter').hidden=['learning','personal','task'].includes(mode);
  $('#status-filter').hidden=learning;
  $('#add-entry').hidden=learning || knowledgePapers;
  const tools=$('.library-tools'), actions=$('#paper-toolbar-actions'), viewTabs=$('#library-tabs');
  const statusFilter=$('#status-filter'), projectFilter=$('#project-filter');
  $('#library-status-label').textContent=papers ? '学习状态' : '状态';
  $('.library-scroll').classList.toggle('paper-list-mode',papers);
  actions.hidden=paperQuick.hidden=!papers;
  showPaperFilters(false);
  if(papers) {
    viewTabs.after(tools,filterPanel);
    $('#paper-status-field').append(statusFilter);
    $('#paper-project-field').append(projectFilter);
    statusFilter.innerHTML='<option value="">所有学习状态</option>'+stateOptions(readingStates,'');
    updatePaperFilters();
  } else {
    tools.after(filterPanel,viewTabs);
    actions.before(statusFilter,projectFilter);
    statusFilter.innerHTML='<option value="">所有记忆状态</option><option value="active">已启用</option><option value="stale">待核实</option><option value="disabled">已停用</option><option value="archived">已归档</option>';
  }
  $('#library-boundary').hidden=true;
  $('#library-boundary').textContent=papers ? '论文资料长期保存在本地数据库，按项目分别维护状态。保存或从研究收件箱纳入不会下载 PDF、抓取网页、调用模型，也不会自动成为记忆或学习证据。' : '记忆长期保存在本地数据库。个人事实跨任务，项目事实限同项目，任务备注只用于指定任务。停用可恢复；遗忘不清除聊天、备份或服务商已接收的信息。学习证据与普通事实分开维护。';
}
$('#page-name').textContent=$('#page-title').textContent=isProjects ? '项目' : '记忆与资料';
document.title='Lodestar · '+(isProjects ? '项目' : '记忆与资料');
$('#page-description').textContent=isProjects ? '把论文、实验与代码变更放回对应项目。' : '';
$('#library-search').value=(params.get('q')||'').slice(0,200);
const sectionTabs=document.createElement('nav');
sectionTabs.className='workspace-tabs';
sectionTabs.setAttribute('aria-label','工作区分区');
$('.library-heading').after(sectionTabs);
const section=isProjects?'项目概览':isKnowledge?
  (mode==='learning'?'知识点':knowledgePapers?(paperView==='notes'?'笔记':'学习记录'):'记忆'):
  (mode==='learning'?'知识点':paperView==='favorites'?'已收藏':'论文库');
const links=isProjects?[['项目概览','/projects'],['工程设计','/engineering']]:
  isKnowledge?[['知识点','/memory?tab=learning'],['学习记录','/memory?view=study'],['笔记','/memory?view=notes'],['记忆','/memory']]:
  [['论文库','/papers'],['发现','/research'],['已收藏','/papers?view=favorites'],['知识点','/memory?tab=learning']];
for(const [name,path] of links){
  const link=document.createElement('a'),url=new URL(path,location.origin);
  if(params.has('item') && path!=='/engineering')url.searchParams.set('item',contextItem);
  if(!isProjects && !isKnowledge && params.has('project') && name!=='知识点')url.searchParams.set('project',params.get('project'));
  link.href=url.href;link.textContent=name;
  if(name===section)link.setAttribute('aria-current','location');
  sectionTabs.append(link);
}
$('#add-entry').textContent=isProjects ? '新建项目' : '添加记忆';
$('#connect-local').hidden=!isProjects;$('#import-project').hidden=!isProjects; $('#library-tabs').hidden=isProjects; $('#project-filter').hidden=isProjects;
if(isProjects) {
  $('#library-search').placeholder='搜索项目名称、目标或仓库…';
  $('#status-filter').innerHTML='<option value="">所有状态</option><option value="active">进行中</option><option value="idea">构想中</option><option value="paused">已暂停</option><option value="archived">已归档</option>';
  $('#library-boundary').textContent='Git 工作区与项目资料不是个人记忆。导入不会运行代码或自动授予模型读取权限；仅显式批准的说明、README 与文件片段可按需外发。项目工作区不包含在 Web 数据库备份中，请单独备份本地未推送提交。';
} else configureMode();
try { await refreshLibrary(); tabs(); await load();
  if(params.has('memory') && isKnowledge && records.some(n=>n.id===params.get('memory')))await openNote(params.get('memory'));
  if(isProjects&&params.get('project'))await openProject(params.get('project')); if(params.get('paper') && mode==='papers') await openPaper(Number(params.get('paper')),undefined,Number(params.get('topic'))||null,{personal:params.get('note')==='mine',clipId:Number(params.get('clip'))||null}); if(params.get('new') && mode==='papers')editPaper(); } catch(error) { notice('本地服务未连接：'+error.message); }

let filePacket=null,fileProject=null;
async function openFiles() {
 try {
  fileProject={id:detail.id,revision:detail.revision};filePacket=null;
  const result=await api('/api/project-files?id='+fileProject.id);
  $('#file-path').innerHTML=result.files.map(f=>`<option value="${esc(f.path)}">${esc(f.path)}${f.approved ? ' · 有快照许可（需版本相符）' : ''}</option>`).join('');
  resetFile();$('#files-dialog').showModal();
 } catch(error){notice(error.message);}
}
function resetFile(){filePacket=null;$('#file-preview').textContent='';$('#file-status').textContent='预览不会调用模型或发送文件。';$('#file-approve').checked=false;$('#grant-file').disabled=true;}
$('#file-path').onchange=resetFile;
$('#preview-file').onclick=async()=>{
 resetFile();const path=$('#file-path').value;
 try {
  const value=await api('/api/project-file-preview?id='+fileProject.id+'&path='+encodeURIComponent(path));
  if($('#file-path').value!==path)return;
  filePacket=value;$('#file-preview').textContent=value.content;
  $('#file-status').textContent=(value.commit_sha==='local'?'本地版本':('Git '+value.commit_sha.slice(0,10)))+' · '+value.original_chars+' 字符'+(value.truncated ? ' · 仅预览前4000字符' : '');
 } catch(error){$('#file-status').textContent=error.message;}
};
$('#file-approve').onchange=()=>$('#grant-file').disabled=!filePacket || !$('#file-approve').checked;
$('#files-form').onsubmit=e=>save($('#files-form'),e,async()=>{
 if(!filePacket || !$('#file-approve').checked) return;
 await api('/api/project-file',{...fileProject,...filePacket,approved:true});
 $('#files-dialog').close();await openProject(fileProject.id);toast('已批准此版本片段；未发送模型请求');
});
$('#revoke-file').onclick=async()=>{
 try {await api('/api/project-file',{...fileProject,path:$('#file-path').value,approved:false});$('#files-dialog').close();await openProject(fileProject.id);toast('文件许可已撤销，已外发信息无法撤回');}
 catch(error){$('#file-status').textContent=error.message;}
};

let vaultProject=null,vaultNote=null,vaultGeneration=0,vaultTimer;
$('#connect-local').onclick=()=>{$('#local-project-form').reset();$('#local-project-dialog').showModal();$('#local-root').focus();};
$('#local-project-form').onsubmit=e=>save($('#local-project-form'),e,async()=>{
 const value=await api('/api/project-local',{path:$('#local-root').value,name:$('#local-name').value});
 $('#local-project-dialog').close();await refreshLibrary();await load();await openProject(value.id);
});
async function vaultList(){
 const version=++vaultGeneration;
 try{const value=await api('/api/vault-notes?id='+vaultProject.id+'&q='+encodeURIComponent($('#vault-search').value));if(version!==vaultGeneration)return;
 $('#vault-files').innerHTML=value.files.length?value.files.map(f=>`<button type="button" class="vault-file" data-vault-path="${esc(f.path)}">${esc(f.path)}</button>`).join(''):'<p class="fineprint">没有匹配的笔记</p>';
 if(value.truncated)$('#vault-files').insertAdjacentHTML('beforeend','<p class="fineprint">结果已限制，请缩小搜索范围。</p>');
 }catch(error){showFormError(error.message);}
}
function newVaultNote(){if(pending)return;stashVaultDraft();$('#vault-open').hidden=true;vaultNote=null;$('#vault-form').reset();$('#vault-path').readOnly=false;$('#vault-save').disabled=false;$('#vault-status').textContent='新建 Markdown 笔记';$('#vault-path').focus();}
async function openVault(){vaultProject={id:detail.id,revision:detail.revision};$('#vault-title').textContent=detail.name;$('#vault-search').value='';$('#vault-dialog').showModal();$('#vault-form').reset();$('#vault-save').disabled=true;vaultNote=null;await vaultList();restoreVaultDraft();}
$('#vault-new').onclick=newVaultNote;
$('#vault-search').oninput=()=>{clearTimeout(vaultTimer);vaultTimer=setTimeout(vaultList,250);};
$('#vault-files').onclick=async e=>{
 const b=e.target.closest('[data-vault-path]');if(!b||pending)return;stashVaultDraft();
 const version=++vaultGeneration;
 try{const note=await api('/api/vault-note?id='+vaultProject.id+'&path='+encodeURIComponent(b.dataset.vaultPath));if(version!==vaultGeneration)return;
 const draft=readVaultDraft(note.path);vaultNote=draft?{...note,digest:draft.digest}:note;
 $('#vault-path').value=note.path;$('#vault-path').readOnly=true;$('#vault-content').value=draft?.content??note.content;$('#vault-save').disabled=false;
 $('#vault-status').textContent=draft?(draft.digest===note.digest?'已恢复未保存的草稿':'本地文件已变化，草稿仍保留；可另存为新笔记。'):'本地文件';
 setVaultOpen(note);
 for(const row of $('#vault-files').querySelectorAll('button'))row.classList.toggle('selected',row===b);
 }catch(error){showFormError(error.message);}
};
$('#vault-form').onsubmit=e=>save($('#vault-form'),e,async()=>{
 const path=$('#vault-path').value.trim();const note=await api('/api/vault-note',{...vaultProject,path,content:$('#vault-content').value,digest:vaultNote?.digest||''});
 vaultNote=note;clearVaultDraft(path);setVaultOpen(note);$('#vault-path').readOnly=true;$('#vault-status').textContent='已保存';
 const project=await api('/api/project?id='+vaultProject.id);vaultProject.revision=project.revision;detail=project;await vaultList();
});

const vaultDraftMemory=new Map();
function draftKey(path){return 'lodestar-vault-draft:'+vaultProject.id+':'+(path||'__new');}
function readVaultDraft(path){
 try{const value=vaultDraftMemory.get(draftKey(path))||JSON.parse(sessionStorage.getItem(draftKey(path))||'null');return value&&typeof value.content==='string'&&value.content.length<=200000?value:null;}catch{return null;}
}
function clearVaultDraft(path){vaultDraftMemory.delete(draftKey(path));try{sessionStorage.removeItem(draftKey(path));}catch{}}
function stashVaultDraft(){
 if(!vaultProject)return;const path=$('#vault-path').value.trim(),content=$('#vault-content').value;
 if(!content&&!path)return;
 if(vaultNote&&path===vaultNote.path&&content===vaultNote.content){clearVaultDraft(path);return;}
 const value={path,content,digest:vaultNote?.digest||''};vaultDraftMemory.set(draftKey(path),value);
 try{sessionStorage.setItem(draftKey(path),JSON.stringify(value));sessionStorage.setItem('lodestar-vault-last:'+vaultProject.id,path||'__new');}catch{$('#vault-status').textContent='浏览器草稿空间不足，请先保存到本地。';}
}
function restoreVaultDraft(){
 let path;try{path=sessionStorage.getItem('lodestar-vault-last:'+vaultProject.id);}catch{return;}
 if(!path)return;const draft=readVaultDraft(path==='__new'?'':path);if(!draft)return;
 if(!draft.digest){vaultNote=null;$('#vault-path').value=draft.path;$('#vault-path').readOnly=false;$('#vault-content').value=draft.content;$('#vault-save').disabled=false;$('#vault-status').textContent='已恢复未保存的草稿';}
 else [...$('#vault-files').querySelectorAll('[data-vault-path]')].find(b=>b.dataset.vaultPath===path)?.click();
}
function setVaultOpen(note){const a=$('#vault-open');a.hidden=!note.open_uri;if(note.open_uri?.startsWith('obsidian://open?path='))a.href=note.open_uri;}
$('#vault-content').addEventListener('input',stashVaultDraft);$('#vault-path').addEventListener('input',stashVaultDraft);
$('#vault-dialog').addEventListener('close',stashVaultDraft);window.addEventListener('pagehide',stashVaultDraft);
$('#vault-save-as').onclick=()=>{if(pending)return;stashVaultDraft();vaultNote=null;$('#vault-path').readOnly=false;$('#vault-path').value='';$('#vault-open').hidden=true;$('#vault-save').disabled=false;$('#vault-status').textContent='填写新路径，另存当前内容。';$('#vault-path').focus();};
