import {escape as esc} from './markdown.mjs';
import {initializeNavigation, initializeMobileNavigation} from './navigation.mjs';
import {mountDiagrams} from './diagrams.mjs';
import {catalogHTML,documentRowHTML,documentHTML,discussionReference,alignmentRequest,designStates,implementationStates} from './engineering-view.mjs';
import {stageEngineeringReference} from './engineering-handoff.mjs';
import {initializeDatabaseSchema} from './database-schema.mjs';
import { $, apiClient } from './ui.mjs';

const params=new URLSearchParams(location.search);
initializeNavigation();
const closeSidebar=initializeMobileNavigation();
const databaseSchema=initializeDatabaseSchema($('#engineering-schema'));
const api = apiClient('操作失败');
let packet={documents:[],categories:[]},currentDoc=null,editing=false,creating=false,epoch=0,catalogEpoch=0,searchTimer,busy=false,proposal=null;
let sourceEpoch=0;
let alignmentTimer, alignmentState;
const alignmentActive=new Set(['queued','planning','testing']);

function showAlignment(state) {
  alignmentState=state;
  const panel=$('#engineering-alignment-status');
  panel.hidden=!state?.status;
  if(!state?.status)return;
  $('#engineering-alignment-message').textContent=state.message||'';
  $('#engineering-alignment-diff').textContent=state.source_diff||'';
  $('#engineering-alignment-details').hidden=!state.source_diff;
  $('#engineering-alignment-retry').hidden=!['failed','blocked','interrupted'].includes(state.status);
  $('#engineering-align').hidden=editing||!currentDoc?.spec_pending||alignmentActive.has(state.status);
}

async function watchAlignment(initial) {
  clearTimeout(alignmentTimer);
  const doc=currentDoc;
  if(!doc?.digest){showAlignment(null);return;}
  try {
    const state=initial||await api('/api/engineering-alignment?path='+encodeURIComponent(doc.path));
    if(currentDoc?.path!==doc.path||currentDoc.digest!==doc.digest)return;
    const finished=alignmentActive.has(alignmentState?.status)&&state.status==='passed';
    showAlignment(state.digest===doc.digest?state:null);
    if(state.digest!==doc.digest)return;
    if(alignmentActive.has(state.status))alignmentTimer=setTimeout(watchAlignment,1800);
    if(finished&&!editing){
      const updated=await api('/api/engineering-document?path='+encodeURIComponent(doc.path));
      if(currentDoc?.path!==doc.path||currentDoc.digest!==doc.digest||editing)return;
      currentDoc=updated;setMode(false);drawContent();
      await catalog();
    }
  }catch(error){
    if(currentDoc?.path===doc.path&&alignmentActive.has(alignmentState?.status))
      alignmentTimer=setTimeout(watchAlignment,3800);
  }
}
const memoryDrafts=new Map();
let expandedGroups={};
try{
  const stored=JSON.parse(sessionStorage.getItem('lodestar-engineering-groups')||'{}');
  if(stored&&typeof stored==='object')expandedGroups=Object.fromEntries(Object.entries(stored).filter(([key,value])=>key.length<80&&typeof value==='boolean'));
}catch{}
function rememberGroups(){try{sessionStorage.setItem('lodestar-engineering-groups',JSON.stringify(expandedGroups));}catch{}}
const layout=$('#engineering-layout');
const directory=$('#engineering-catalog'),directoryToggle=$('#engineering-show-docs');
const narrow=matchMedia('(max-width:760px)');
let directoryOpen=!narrow.matches;
function updateNavigation(){
  layout.classList.toggle('directory-open',directoryOpen);
  directoryToggle.setAttribute('aria-expanded',String(directoryOpen));
  directoryToggle.textContent=directoryOpen?(narrow.matches?'返回文档':'收起目录'):'文档目录';
  if(directoryOpen)revealSelection();
}
function closeDirectory(){
  if(!narrow.matches||!directoryOpen)return;
  const moveFocus=directory.contains(window.document.activeElement);
  directoryOpen=false;
  updateNavigation();
  if(moveFocus)$('#engineering-title').focus({preventScroll:true});
}
updateNavigation();
function revealSelection(){
  const list=$('#engineering-documents'),row=list.querySelector('.engineering-doc.selected');
  if(!row||!list.getClientRects().length)return;
  const outer=list.getBoundingClientRect(),inner=row.getBoundingClientRect();
  if(inner.top<outer.top+8||inner.bottom>outer.bottom-8)row.scrollIntoView({block:'nearest',inline:'nearest'});
}

const options=(values,selected)=>Object.entries(values).map(([v,label])=>`<option value="${esc(v)}"${v===selected?' selected':''}>${esc(label)}</option>`).join('');
function notice(text='') {$('#engineering-notice').textContent=text;$('#engineering-notice').hidden=!text;}
const draftKey=path=>'lodestar-engineering-draft:'+path;
function newDraftPaths() {
  try{return JSON.parse(sessionStorage.getItem('lodestar-engineering-new-drafts')||'[]').filter(p=>typeof p==='string');}
  catch{return [...memoryDrafts].filter(([,d])=>d.create).map(([p])=>p);}
}
function readDraft(path) {
  try {return memoryDrafts.get(path)||JSON.parse(sessionStorage.getItem(draftKey(path))||'null');}catch{return memoryDrafts.get(path)||null;}
}
function values() {
  return {path:currentDoc.path,content:$('#engineering-editor').value,digest:currentDoc.digest,revision:currentDoc.revision,
    category:$('#engineering-category').value,design_status:$('#engineering-design-status').value,
    implementation_status:$('#engineering-implementation-status').value,create:creating};
}
function stash() {
  if(!currentDoc||!editing)return;
  const draft=values();memoryDrafts.set(currentDoc.path,draft);
  try{
    sessionStorage.setItem(draftKey(currentDoc.path),JSON.stringify(draft));
    if(creating)sessionStorage.setItem('lodestar-engineering-new-drafts',JSON.stringify([...new Set([...newDraftPaths(),currentDoc.path])]));
  }catch{notice('浏览器草稿空间不足，请保存文档或复制内容。');}
}
function clearDraft(path) {
  memoryDrafts.delete(path);
  try{sessionStorage.removeItem(draftKey(path));sessionStorage.setItem('lodestar-engineering-new-drafts',JSON.stringify(newDraftPaths().filter(p=>p!==path)));}catch{}
}
function drawList({reveal=false}={}) {
  const list=$('#engineering-documents'),scroll=list.scrollTop;
  const focused=list.contains(window.document.activeElement)?window.document.activeElement?.closest?.('[data-document]')?.dataset.document:null;
  const drafts=newDraftPaths().map(path=>({path,draft:readDraft(path)})).filter(d=>d.draft?.create);
  const tray=drafts.length?`<section class="engineering-core engineering-drafts"><h3>未保存草稿</h3>${drafts.map(d=>documentRowHTML({path:d.path,title:d.draft.content.match(/^#\s+(.+)/m)?.[1]||d.path},currentDoc?.path,{draft:true})).join('')}</section>`:'';
  const searching=!!$('#engineering-search').value.trim();
  if(reveal&&currentDoc?.nav_section!=='core'&&currentDoc?.category){expandedGroups[currentDoc.category]=true;rememberGroups();}
  list.innerHTML=tray+catalogHTML(packet.documents,packet.categories,currentDoc?.path,{expanded:expandedGroups,searching});
  list.scrollTop=scroll;
  if(focused){const row=[...list.querySelectorAll('[data-document]')].find(e=>e.dataset.document===focused);row?.focus({preventScroll:true});}
  $('#engineering-count').textContent=packet.documents.length+(searching?' 个结果':' 篇');
  if(reveal)revealSelection();
}
function activateDraft(path,draft,{closeCatalog=true}={}) {
  currentDoc={...draft,path,title:draft.content.match(/^#\s+(.+)/m)?.[1]||path,related:[],code:[]};
  creating=true;fillEditor(draft);setMode(true);$('#engineering-placeholder').hidden=true;$('#engineering-document').hidden=false;drawContent();drawList({reveal:true});notice('已恢复未保存的草稿');
  if(closeCatalog)closeDirectory();
}
async function catalog() {
  const version=++catalogEpoch;
  const result=await api('/api/engineering?query='+encodeURIComponent($('#engineering-search').value));
  if(version!==catalogEpoch)return;
  packet=result;
  $('#engineering-new').disabled=!packet.available;
  $('#engineering-root').textContent=packet.root;
  drawList();
  if(!packet.available)notice('当前安装没有仓库 docs 目录。请从 lolo 源码目录启动。');
  else if(packet.skipped||packet.truncated)notice('部分文档超出读取范围，可在本地编辑器查看。');
}
function drawContent() {
  $('#engineering-title').textContent=currentDoc.title;
  $('#engineering-path').textContent='docs/'+currentDoc.path;
  const labels=[designStates[currentDoc.design_status], currentDoc.implementation_status==='unchecked'?'':implementationStates[currentDoc.implementation_status]];
  const generation=currentDoc.generation;
  if(generation)labels.push({matched:'运行参数与文档一致',drifted:'运行参数与文档有差异',invalid:'运行参数无效'}[generation.status]);
  $('#engineering-state').innerHTML=labels.filter(Boolean).map(label=>`<span>${esc(label)}</span>`).join('');
  const check=currentDoc.code_verification;
  if(check)$('#engineering-state').insertAdjacentHTML('beforeend',`<span title="${esc((check.reviewed_at?'上次核对 '+check.reviewed_at:'')+(check.changed?.length?' · 有文件变更':''))}">${currentDoc.spec_pending?(generation?'规格待复核':'待对齐代码'):esc({matched:'已核对',changed:'实现待复核'}[check.status]||'未核对')}</span>`);
  $('#engineering-preview').innerHTML=documentHTML(editing?$('#engineering-editor').value:currentDoc.content,currentDoc.path);
  mountDiagrams($('#engineering-preview'));
  const related=(currentDoc.related||[]).map(path=>`<a href="/engineering?doc=${encodeURIComponent(path)}" data-document="${esc(path)}">${esc(packet.documents.find(d=>d.path===path)?.title||path)}</a>`).join('');
  $('#engineering-related').innerHTML=related||'<span>暂无关联文档</span>';
  const paths=[...new Set([...(currentDoc.code||[]),...(currentDoc.tests||[])])];
  $('#engineering-code').innerHTML=paths.map(path=>`<button type="button" class="subtle" data-engineering-source="${esc(path)}">${esc(path)}</button>`).join('')||'尚未标注';
  ++sourceEpoch;
  $('#engineering-code-preview').hidden=true;
  $('#engineering-details').hidden=false;
}
$('#engineering-code').addEventListener('click',async event=>{
  const path=event.target.closest('[data-engineering-source]')?.dataset.engineeringSource;
  if(!path||!currentDoc)return;
  const ticket=++sourceEpoch,view=$('#engineering-code-preview');
  view.hidden=false;
  view.textContent='正在读取本地代码…';
  try{
    const file=await api('/api/engineering-source?'+new URLSearchParams({doc:currentDoc.path,path}));
    const sections=Object.entries(file.sections||{}).map(([name,[first,last]])=>name+' · '+first+'–'+last+' 行');
    if(ticket===sourceEpoch)view.textContent=[file.path,...sections,'',file.text+(file.truncated?'\n\n[超过预览长度]':'')].join('\n');
  }catch(error){if(ticket===sourceEpoch)view.textContent=error.message;}
});
function setMode(mode) {
  editing=mode;
  databaseSchema.setVisible(!mode&&currentDoc?.path==='data-design.md',currentDoc?.content);
  $('#engineering-editor-pane').hidden=!mode;
  $('#engineering-edit').hidden=mode;
  $('#engineering-align').hidden=mode||!currentDoc?.spec_pending||alignmentActive.has(alignmentState?.status);
  $('#engineering-finish-edit').hidden=!mode||creating;
  $('#engineering-review').hidden=!mode;
  $('#engineering-preview').hidden=false;
  $('#engineering-work').classList.toggle('editing',mode);
  $('#engineering-edit-preview').hidden=!mode;
  $('#engineering-history').disabled=creating;
}
function fillEditor(draft) {
  const value=draft||currentDoc;
  $('#engineering-editor').value=value.content;
  $('#engineering-category').innerHTML=options(Object.fromEntries(packet.categories.map(c=>[c,c])),value.category);
  $('#engineering-design-status').innerHTML=options(designStates,value.design_status);
  $('#engineering-implementation-status').innerHTML=options(implementationStates,value.implementation_status);
  if(draft){currentDoc.digest=draft.digest;currentDoc.revision=draft.revision;creating=draft.create;}
}
async function open(path,{updateURL=true,closeCatalog=true}={}) {
  clearTimeout(alignmentTimer);showAlignment(null);
  if(busy)return;
  stash();const version=++epoch;notice();
  const pending=readDraft(path);
  if(pending?.create&&typeof pending.content==='string'){
    activateDraft(path,pending,{closeCatalog});if(updateURL)history.replaceState(null,'','/engineering?draft='+encodeURIComponent(path));return;
  }
  try{
    const doc=await api('/api/engineering-document?path='+encodeURIComponent(path));
    if(version!==epoch)return;
    currentDoc=doc;creating=false;fillEditor();
    const listed=packet.documents.find(entry=>entry.path===doc.path);
    if(listed)listed.spec_pending=doc.spec_pending;
    const draft=readDraft(path);
    if(draft&&typeof draft.content==='string'){
      const stale=draft.digest!==doc.digest||draft.revision!==doc.revision;
      fillEditor(draft);setMode(true);notice(stale?'本地文件已变化；已恢复原草稿，请先复制草稿并重新读取后合并。':'已恢复未保存的草稿');
    }else setMode(false);
    $('#engineering-placeholder').hidden=true;$('#engineering-document').hidden=false;
    drawContent();drawList({reveal:true});if(closeCatalog)closeDirectory();
    void watchAlignment();
    if(updateURL||doc.path!==path)history.replaceState(null,'','/engineering?doc='+encodeURIComponent(doc.path));
    $('#engineering-reading').scrollTop=0;
  }catch(error){if(version===epoch)notice(error.message);}
}
async function followDocument(event) {
  const link=event.target.closest('[data-document]');if(!link)return;
  if(event.ctrlKey||event.metaKey||event.shiftKey)return;
  event.preventDefault();await open(link.dataset.document);
}
$('#engineering-documents').onclick=followDocument;
$('#engineering-documents').addEventListener('toggle',event=>{
  const group=event.target;
  if(!group.matches('.engineering-group[data-group]')||!$('#engineering-documents').contains(group)||group.dataset.search==='true'||$('#engineering-search').value.trim())return;
  if(expandedGroups[group.dataset.group]===group.open)return;
  expandedGroups[group.dataset.group]=group.open;rememberGroups();
},true);
$('#engineering-preview').addEventListener('click',followDocument);
$('#engineering-preview').addEventListener('click',event=>{
  const section=event.target.closest('[data-source-start]');
  if(!section)return;
  if(!editing){fillEditor();setMode(true);}
  const editor=$('#engineering-editor'),start=Number(section.dataset.sourceStart);
  editor.focus();
  editor.setSelectionRange(start,start+Number(section.dataset.sourceLength));
  editor.scrollTop=editor.value.slice(0,start).split('\n').length*parseFloat(getComputedStyle(editor).lineHeight);
});
$('#engineering-related').onclick=followDocument;
$('#engineering-search').oninput=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>catalog().catch(e=>notice(e.message)),180);};
$('#engineering-edit').onclick=()=>{fillEditor(readDraft(currentDoc.path));setMode(true);$('#engineering-editor').focus();};
$('#engineering-editor').oninput=stash;
for(const id of ['engineering-category','engineering-design-status','engineering-implementation-status'])$('#'+id).onchange=stash;
$('#engineering-edit-preview').onclick=()=>{drawContent();$('#engineering-preview').hidden=false;};
$('#engineering-finish-edit').onclick=()=>{stash();setMode(false);drawContent();notice('草稿已保留');};
$('#engineering-reload').onclick=()=>{
  if(!currentDoc)return;
  // Keep unsaved text available for manual merging rather than silently replacing it.
  if(editing){stash();notice('请先复制需要保留的草稿，再使用“放弃草稿”。');return;}
  open(currentDoc.path);
};
$('#engineering-discard').onclick=()=>{
  if(!currentDoc)return;
  clearDraft(currentDoc.path);editing=false;
  if(creating){creating=false;$('#engineering-document').hidden=true;$('#engineering-placeholder').hidden=false;currentDoc=null;drawList();history.replaceState(null,'','/engineering');notice();return;}
  open(currentDoc.path);
};
$('#engineering-review').onclick=async()=>{
  if(busy)return;
  busy=true;$('#engineering-review').disabled=true;stash();
  try{
    proposal=values();const result=await api('/api/engineering-preview',proposal);
    const generation=result.generation;
    if(generation)proposal.source_review=generation.review;
    $('#engineering-diff').textContent=result.diff||'正文未修改';
    $('#engineering-source-review').hidden=!generation;
    $('#engineering-source-diff').textContent=generation?.diff||'运行参数无改动';
    $('#engineering-save').textContent=generation?.diff?'保存文档并同步参数':'保存到仓库';
    $('#engineering-review-meta').textContent=[proposal.category,designStates[proposal.design_status],implementationStates[result.metadata.implementation_status]].join(' · ');
    $('#engineering-diff-truncated').hidden=!(result.truncated||generation?.truncated);
    $('#engineering-save-error').textContent='';$('#engineering-save-dialog').showModal();
  }catch(error){notice(error.message);}finally{busy=false;$('#engineering-review').disabled=false;}
};
$('#engineering-save').onclick=async()=>{
  if(busy||!proposal)return;
  busy=true;$('#engineering-save').disabled=true;
  try{
    const saved=await api('/api/engineering-document',proposal);
    clearDraft(saved.path);currentDoc=saved;creating=false;fillEditor();setMode(false);drawContent();
    $('#engineering-save-dialog').close();
    notice(saved.alignment?.message||(saved.updated_source_count?`已同步 ${saved.updated_source_count} 个运行参数文件，重启后加载`:
      saved.spec_pending&&!saved.generation?'已保存，待对齐代码':'已保存'));
    void watchAlignment(saved.alignment);
    history.replaceState(null,'','/engineering?doc='+encodeURIComponent(saved.path));
    await catalog();
  }catch(error){$('#engineering-save-error').textContent=error.message;}finally{busy=false;$('#engineering-save').disabled=false;}
};
$('#engineering-new').onclick=()=>{$('#engineering-new-form').reset();$('#engineering-new-category').innerHTML=options(Object.fromEntries(packet.categories.map(c=>[c,c])),packet.categories[0]);$('#engineering-new-dialog').showModal();};
$('#engineering-new-form').onsubmit=event=>{
  event.preventDefault();if(busy)return;stash();++epoch;
  const title=$('#engineering-new-title').value.trim(),path=$('#engineering-new-path').value.trim();
  if(!title||!path)return;
  currentDoc={title,path,content:'# '+title+'\n\n',digest:'',revision:'',category:$('#engineering-new-category').value,design_status:'draft',implementation_status:'unchecked',related:[],code:[]};
  creating=true;fillEditor();setMode(true);$('#engineering-placeholder').hidden=true;$('#engineering-document').hidden=false;drawContent();
  history.replaceState(null,'','/engineering?draft='+encodeURIComponent(path));
  $('#engineering-new-dialog').close();closeDirectory();stash();drawList();$('#engineering-editor').focus();
};
$('#engineering-history').onclick=async()=>{
  try{
    const result=await api('/api/engineering-history?path='+encodeURIComponent(currentDoc.path));
    $('#engineering-revisions').innerHTML=result.revisions.length?result.revisions.map(r=>`<button type="button" data-revision="${r.id}"><span>${r.kind==='saved'?'保存版本':'修改前快照'}</span><time>${esc(new Date(r.created_at).toLocaleString('zh-CN',{hour12:false}))}</time><code>${r.digest.slice(0,8)}</code></button>`).join(''):'<p>暂无修订记录</p>';
    $('#engineering-revision-body').textContent='';$('#engineering-use-revision').hidden=true;$('#engineering-history-dialog').showModal();
  }catch(error){notice(error.message);}
};
let revisionContent='';
$('#engineering-revisions').onclick=async event=>{
  const button=event.target.closest('[data-revision]');if(!button)return;
  try{
    const value=await api('/api/engineering-history?path='+encodeURIComponent(currentDoc.path)+'&revision='+button.dataset.revision);
    revisionContent=value.content;$('#engineering-revision-body').textContent=value.content;$('#engineering-use-revision').hidden=false;
  }catch(error){notice(error.message);}
};
$('#engineering-use-revision').onclick=()=>{if(!editing)fillEditor();setMode(true);$('#engineering-editor').value=revisionContent;stash();drawContent();$('#engineering-history-dialog').close();notice('历史版本已放入编辑器，检查差异后可保存。');};
$('#engineering-align').onclick=async()=>{
  if(editing||busy||!currentDoc?.spec_pending)return;
  const doc=currentDoc;
  try{
    await navigator.clipboard.writeText(alignmentRequest(doc));
    notice('已复制对齐任务，粘贴到这个项目的 Codex 对话即可。');
  }catch{
    notice(`可在 Codex 输入「对齐规格 docs/${doc.path}」。`);
  }
};
$('#engineering-alignment-retry').onclick=async()=>{
  if(!currentDoc||editing||busy)return;
  try{
    const state=await api('/api/engineering-alignment',{path:currentDoc.path});
    void watchAlignment(state);
  }catch(error){notice(error.message);}
};
$('#engineering-discuss').onclick=()=>{
  try{
    const selection=window.getSelection(),range=selection?.rangeCount?selection.getRangeAt(0):null;
    const selected=range&&$('#engineering-preview').contains(range.commonAncestorContainer)?selection.toString():'';
    const doc=editing?{...currentDoc,...values(),draft:true,title:currentDoc.title+'（未保存草稿）',
      implementation_status:$('#engineering-editor').value!==currentDoc.content?'unchecked':$('#engineering-implementation-status').value}:currentDoc;
    const href=stageEngineeringReference(sessionStorage,discussionReference(doc,selected));stash();location.href=href;
  }catch(error){notice(error.message||'浏览器暂存不可用，请复制文档到参考文本。');}
};
directoryToggle.onclick=()=>{
  directoryOpen=!directoryOpen;
  updateNavigation();
  if(directoryOpen&&narrow.matches)directory.querySelector('.engineering-doc.selected')?.focus({preventScroll:true});
};
$('#nav-engineering').addEventListener('click',event=>{
  if(event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
  event.preventDefault();
  closeSidebar(true);
});
narrow.addEventListener('change',()=>{
  directoryOpen=!narrow.matches;
  updateNavigation();
});
window.document.addEventListener('keydown',event=>{
  if(event.key!=='Escape'||event.defaultPrevented||window.document.querySelector('dialog[open],#retrieval-status-detail:popover-open'))return;
  if(narrow.matches&&directoryOpen){
    closeDirectory();
    directoryToggle.focus();
  }
});
for(const button of window.document.querySelectorAll('[data-close]'))button.onclick=()=>{if(!busy)$('#'+button.dataset.close).close();};
for(const dialog of window.document.querySelectorAll('dialog'))dialog.addEventListener('cancel',event=>{if(busy)event.preventDefault();});
window.addEventListener('pagehide',stash);
window.addEventListener('beforeunload',stash);
try{
  await catalog();
  const pendingPath=params.get('draft'),draft=pendingPath?readDraft(pendingPath):null;
  if(draft?.create&&typeof draft.content==='string'){
    activateDraft(pendingPath,draft,{closeCatalog:false});
  }else{
    const initial=params.get('doc')||packet.documents.find(d=>d.path==='agent-prd.md')?.path||packet.documents[0]?.path;
    if(initial)await open(initial,{updateURL:false,closeCatalog:false});
  }
}
catch(error){notice(error.message);}
