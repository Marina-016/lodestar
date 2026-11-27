import {escape as esc} from './markdown.mjs';
import {initializeNavigation,initializePageNavigation} from './navigation.mjs';
import {mountDiagrams} from './diagrams.mjs';
import {catalogHTML,documentRowHTML,documentHTML,discussionReference,designStates,implementationStates} from './engineering-view.mjs';
import {stageEngineeringReference} from './engineering-handoff.mjs';

initializeNavigation();
initializePageNavigation();
const $=s=>window.document.querySelector(s),params=new URLSearchParams(location.search);
const token=$('meta[name="lodestar-token"]').content;
let packet={documents:[],categories:[]},currentDoc=null,editing=false,creating=false,epoch=0,catalogEpoch=0,searchTimer,busy=false,proposal=null;
const memoryDrafts=new Map();
let expandedGroups={};
try{
  const stored=JSON.parse(sessionStorage.getItem('lodestar-engineering-groups')||'{}');
  if(stored&&typeof stored==='object')expandedGroups=Object.fromEntries(Object.entries(stored).filter(([key,value])=>key.length<80&&typeof value==='boolean'));
}catch{}
function rememberGroups(){try{sessionStorage.setItem('lodestar-engineering-groups',JSON.stringify(expandedGroups));}catch{}}
function closeDirectory(){
  $('#engineering-layout').classList.remove('directory-open');
  $('#engineering-show-docs').setAttribute('aria-expanded','false');
  $('#engineering-show-docs').textContent='文档目录';
}
function revealSelection(){
  const list=$('#engineering-documents'),row=list.querySelector('.engineering-doc.selected');
  if(!row||!list.getClientRects().length)return;
  const outer=list.getBoundingClientRect(),inner=row.getBoundingClientRect();
  if(inner.top<outer.top+8||inner.bottom>outer.bottom-8)row.scrollIntoView({block:'nearest',inline:'nearest'});
}

const options=(values,selected)=>Object.entries(values).map(([v,label])=>`<option value="${esc(v)}"${v===selected?' selected':''}>${esc(label)}</option>`).join('');
function notice(text='') {$('#engineering-notice').textContent=text;$('#engineering-notice').hidden=!text;}
async function api(path,data) {
  const r=await fetch(path,data?{method:'POST',headers:{'Content-Type':'application/json','X-Lodestar-Token':token},body:JSON.stringify(data)}:{});
  const v=await r.json();if(!r.ok)throw Error(v.error||'操作失败');return v;
}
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
  $('#engineering-state').innerHTML=`<span>${esc(designStates[currentDoc.design_status])}</span><span>${esc(implementationStates[currentDoc.implementation_status])}</span>`;
  const check=currentDoc.code_verification;
  if(check)$('#engineering-state').insertAdjacentHTML('beforeend',`<span title="${esc((check.reviewed_at?'核对日期：'+check.reviewed_at+'。':'')+'摘要一致不代表语义或测试通过。'+(check.changed?.length?'变化：'+check.changed.join('、'):''))}">${esc({matched:'基线一致',changed:'需复核',unreviewed:'未核对'}[check.status]||'未核对')}</span>`);
  $('#engineering-preview').innerHTML=documentHTML(editing?$('#engineering-editor').value:currentDoc.content,currentDoc.path);
  mountDiagrams($('#engineering-preview'));
  const related=(currentDoc.related||[]).map(path=>`<a href="/engineering?doc=${encodeURIComponent(path)}" data-document="${esc(path)}">${esc(packet.documents.find(d=>d.path===path)?.title||path)}</a>`).join('');
  $('#engineering-related').innerHTML=related||'<span>暂无关联文档</span>';
  $('#engineering-code').textContent=(currentDoc.code||[]).join('\n')||'尚未标注';
  $('#engineering-details').hidden=false;
}
function setMode(mode) {
  editing=mode;
  $('#engineering-editor-pane').hidden=!mode;
  $('#engineering-edit').hidden=mode;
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
    const draft=readDraft(path);
    if(draft&&typeof draft.content==='string'){
      const stale=draft.digest!==doc.digest||draft.revision!==doc.revision;
      fillEditor(draft);setMode(true);notice(stale?'本地文件已变化；已恢复原草稿，请先复制草稿并重新读取后合并。':'已恢复未保存的草稿');
    }else setMode(false);
    $('#engineering-placeholder').hidden=true;$('#engineering-document').hidden=false;
    drawContent();drawList({reveal:true});if(closeCatalog)closeDirectory();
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
    $('#engineering-diff').textContent=result.diff||'正文未修改';
    $('#engineering-review-meta').textContent=[proposal.category,designStates[proposal.design_status],implementationStates[result.metadata.implementation_status]].join(' · ');
    $('#engineering-diff-truncated').hidden=!result.truncated;
    $('#engineering-save-error').textContent='';$('#engineering-save-dialog').showModal();
  }catch(error){notice(error.message);}finally{busy=false;$('#engineering-review').disabled=false;}
};
$('#engineering-save').onclick=async()=>{
  if(busy||!proposal)return;
  busy=true;$('#engineering-save').disabled=true;
  try{
    const saved=await api('/api/engineering-document',proposal);
    clearDraft(saved.path);currentDoc=saved;creating=false;fillEditor();setMode(false);drawContent();
    $('#engineering-save-dialog').close();notice('已保存');history.replaceState(null,'','/engineering?doc='+encodeURIComponent(saved.path));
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
$('#engineering-discuss').onclick=()=>{
  try{
    const selection=window.getSelection(),range=selection?.rangeCount?selection.getRangeAt(0):null;
    const selected=range&&$('#engineering-preview').contains(range.commonAncestorContainer)?selection.toString():'';
    const doc=editing?{...currentDoc,...values(),draft:true,title:currentDoc.title+'（未保存草稿）',
      implementation_status:$('#engineering-editor').value!==currentDoc.content?'unchecked':$('#engineering-implementation-status').value}:currentDoc;
    const href=stageEngineeringReference(sessionStorage,discussionReference(doc,selected));stash();location.href=href;
  }catch(error){notice(error.message||'浏览器暂存不可用，请复制文档到参考文本。');}
};
$('#engineering-show-docs').onclick=()=>{
  const visible=$('#engineering-layout').classList.toggle('directory-open');
  $('#engineering-show-docs').setAttribute('aria-expanded',String(visible));
  $('#engineering-show-docs').textContent=visible?'返回文档':'文档目录';
  if(visible)requestAnimationFrame(revealSelection);
};
$('#engineering-show-docs').disabled=false;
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
    const initial=params.get('doc')||packet.documents.find(d=>d.path==='engineering-guide.md')?.path||packet.documents[0]?.path;
    if(initial)await open(initial,{updateURL:false,closeCatalog:false});
  }
}
catch(error){notice(error.message);}
