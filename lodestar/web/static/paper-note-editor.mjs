import {noteHTML} from './paper-study.mjs';
import {markdown} from './markdown.mjs';
import {bindMarkdownBold,toggleMarkdownBold} from './composer.mjs';

const flowchart=['```mermaid','flowchart LR','  A[输入] --> B[处理] --> C[输出]','```'].join('\n');

export function tableMarkdown(headers, rows, divider) {
  const cell = value => value.trim().replace(/[\r\n]+/g, ' ').replace(/\\/g, '\\\\').replace(/\|/g, '\\|');
  const row = values => '| '+values.map(cell).join(' | ')+' |';
  return [row(headers), divider || row(headers.map(()=> '---')), ...rows.map(row)].join('\n');
}

function inlineText(node) {
  if(node.nodeType===Node.TEXT_NODE)return node.data.replace(/\u00a0/g,' ');
  if(node.nodeType!==Node.ELEMENT_NODE)return '';
  if(node.hasAttribute('data-note-source'))return node.dataset.noteSource;
  if(node.matches('br'))return '\n';
  if(node.matches('svg'))return '';
  const text=[...node.childNodes].map(inlineText).join('');
  if(node.matches('mark'))return text.replace(/[^\n]+/g,line=>line.replace(/^(\s*)(\S(?:.*\S)?)(\s*)$/,'$1==$2==$3'));
  if(node.matches('strong,b') || node.style?.fontWeight==='bold' || Number(node.style?.fontWeight)>=600){
    return text.replace(/[^\n]+/g,line=>line.replace(/^(\s*)(\S(?:.*\S)?)(\s*)$/,'$1**$2**$3'));
  }
  if(node.matches('code')&&text&&!/[\n`]/.test(text))return '`'+text+'`';
  if(node.matches('a'))return '['+text+']('+node.getAttribute('href')+')';
  if(node.matches('div,p')&&node.previousSibling&&!inlineEndsWithBreak(node.previousSibling))return '\n'+text;
  return text;
}

function inlineEndsWithBreak(node) {
  return node.nodeName==='BR' || (node.nodeType===Node.TEXT_NODE && node.data.endsWith('\n'));
}

function textMarkdown(element) {
  const content=()=>[...element.childNodes].map(inlineText).join('').trim();
  if(element.matches('h1,h2,h3,h4'))return '#'.repeat(Number(element.tagName[1]))+' '+content();
  return content();
}

const draftKey=(paper,topic)=>'lodestar-paper-note-draft:'+paper+':'+topic;
export function readPaperDraft(paper,topic){
  try{
    const value=JSON.parse(localStorage.getItem(draftKey(paper,topic)));
    return value && typeof value.base==='string' && typeof value.body==='string' ? value : null;
  }catch{return null;}
}
export function editInlineNote(host, trigger, body, saveNote, mountDiagrams, {paper,topic}={}) {
  const original=document.createDocumentFragment();
  original.append(...host.childNodes);
  host.classList.add('paper-note-editing');
  trigger.hidden=true;
  host.innerHTML=`<div class="paper-note-edit-toolbar" aria-label="笔记编辑">
    <div class="paper-note-format-actions">
      <button type="button" class="secondary" data-bold aria-pressed="false" aria-disabled="true"
        aria-keyshortcuts="Control+B Meta+B" title="加粗（Ctrl+B）">加粗</button>
      <button type="button" class="secondary" data-insert-table aria-expanded="false">插入表格</button>
      <button type="button" class="secondary" data-insert-diagram>插入流程图</button>
      <button type="button" class="subtle" data-source-mode aria-pressed="false">Markdown</button>
    </div>
    <div class="paper-note-save-actions"><button type="button" class="subtle" data-discard hidden>放弃修改</button>
    <button type="button" class="subtle" data-cancel>稍后再写</button>
    <button type="button" class="primary" data-save>保存笔记</button></div>
  </div>
  <div class="paper-note-table-options" hidden>
    <label>列数 <select data-columns></select></label>
    <label>数据行数 <select data-rows></select></label>
    <button type="button" class="secondary" data-add-table>插入</button>
  </div>
  <p class="paper-note-draft-status fineprint" role="status" hidden></p>
  <details class="paper-note-older-draft" hidden><summary>查看之前的草稿</summary>
    <textarea aria-label="之前的草稿" readonly rows="4"></textarea>
    <button type="button" class="secondary" data-restore-draft>接着写这份草稿</button>
  </details>
  <p class="paper-note-edit-error" role="alert" hidden></p>
  <div class="paper-note-source-editor" hidden>
    <textarea aria-label="笔记 Markdown 源码" rows="9" spellcheck="false"></textarea>
    <div class="fineprint">预览</div>
    <div data-note-preview></div>
  </div>
  <div class="paper-note-edit-body"></div>`;
  const get=selector=>host.querySelector(selector);
  const content=get('.paper-note-edit-body'), feedback=get('[role=alert]');
  const sourceEditor=get('.paper-note-source-editor'), sourceField=sourceEditor.querySelector('textarea');
  const preview=get('[data-note-preview]'), mode=get('[data-source-mode]');
  const tableOptions=get('.paper-note-table-options'), insertTable=get('[data-insert-table]');
  const save=get('[data-save]'), cancel=get('[data-cancel]'), discard=get('[data-discard]'), bold=get('[data-bold]');
  const columns=get('[data-columns]'), rows=get('[data-rows]');
  const choices=(start,count)=>Array.from({length:count},(_,i)=>'<option>'+String(start+i)+'</option>').join('');
  columns.innerHTML=choices(2,5); columns.value='3';
  rows.innerHTML=choices(1,10); rows.value='2';
  const snapshots=new WeakMap(), initialFields=new WeakMap();
  let lastBlock=null, savedRange=null, saving=false, loadedBody, previewTimer;

  function enable(element,label) {
    element.contentEditable='true';
    element.setAttribute('role','textbox');
    element.setAttribute('aria-label',label);
    element.setAttribute('aria-multiline',String(!element.matches('th,td,h1,h2,h3,h4')));
    element.tabIndex=0;
  }

  function addBlock(block, after=null) {
    const section=document.createElement('div');
    section.className='paper-note-edit-block';
    section.innerHTML=block.html;
    section.querySelectorAll('a').forEach(link=>{link.contentEditable='false';});
    const editable=[...section.querySelectorAll('p,h1,h2,h3,h4,li,th,td')]
      .filter(element=>!element.closest('[data-note-source],figure,pre'));
    editable.forEach(element=>{
      if(element.matches('th,td')){
        const column=element.cellIndex+1;
        enable(element,element.matches('th') ? '第 '+column+' 列表头' : '第 '+(element.parentElement.sectionRowIndex+1)+' 行第 '+column+' 列');
      }else{
        enable(element,element.matches('li') ? '列表项' : element.matches('p') ? '笔记正文' : '笔记标题');
      }
    });
    editable.forEach(element=>initialFields.set(element,element.innerHTML));
    const fields=editable;
    snapshots.set(section,{...block,fields});
    if(after?.parentElement===content)after.after(section);
    else content.append(section);
    return section;
  }

  const fieldChanged=element=>initialFields.get(element)!==element.innerHTML;
  function serialize(element, block) {
    if(element.matches('p,h1,h2,h3,h4,li'))return textMarkdown(element);
    if(element.matches('ul,ol')){
      return [...element.children].map((item,i)=>
        (element.matches('ol') ? (element.start+i)+'. ' : '- ')+textMarkdown(item).replaceAll('\n',' ')).join('\n');
    }
    if(element.matches('table')){
      const cells=(row,i)=>[...row.cells].map((cell,j)=>
        fieldChanged(cell) ? textMarkdown(cell) : block?.tableRows?.[i]?.[j] ?? textMarkdown(cell));
      return tableMarkdown(cells(element.tHead.rows[0],0),
        [...element.tBodies[0].rows].map((row,i)=>cells(row,i+1)),block?.divider);
    }
    if(element.matches('.table-wrap'))return serialize(element.querySelector('table'),block);
    if(element.matches('blockquote')){
      const lines=[...element.children].map((child,i)=>{
        const piece=block?.children?.[i];
        return [...child.querySelectorAll('[contenteditable="true"]'),child].some(field=>initialFields.has(field)&&fieldChanged(field))
          ? serialize(child,piece) : piece?.source ?? '';
      });
      return lines.join('\n\n').split('\n').map(line=>'> '+line).join('\n');
    }
    if(element.matches('hr'))return '---';
    if(element.matches('figure,pre'))return block?.source || '';
    return '';
  }

  function addEmpty(after=null) {
    return addBlock({html:'<p data-note-placeholder="写下你的想法…"></p>',source:''},after);
  }

  const draftStatus=get('.paper-note-draft-status'), olderDraft=get('.paper-note-older-draft');
  const saved=paper ? readPaperDraft(paper,topic) : null;
  const key=paper ? draftKey(paper,topic) : null;
  const restored=saved?.base===body;
  let conflict=Boolean(saved && !restored);

  function showDraftStatus(text){
    draftStatus.textContent=text;
    draftStatus.hidden=!text;
  }
  function fillContent(text){
    loadedBody=text;
    lastBlock=savedRange=null;
    content.replaceChildren();
    const blocks=[];
    markdown(text,null,blocks);
    for(const block of blocks)addBlock(block);
    if(!content.querySelector('[contenteditable="true"]'))addEmpty();
  }
  function serializeSections(sections){
    return sections.map(section=>{
      const block=snapshots.get(section);
      return block.fields.some(fieldChanged) ? serialize(section.firstElementChild,block) : block.source;
    }).filter(Boolean).join('\n\n');
  }
  function currentBody(){
    if(!sourceEditor.hidden)return sourceField.value;
    const sections=[...content.children];
    return sections.some(section=>{
      const block=snapshots.get(section);
      return block.inserted || block.fields.some(fieldChanged);
    }) ? serializeSections(sections) : loadedBody;
  }
  function clearDraft(){
    if(!key || conflict)return;
    try{localStorage.removeItem(key);}catch{}
  }
  function persistDraft(){
    const next=currentBody();
    discard.hidden=next===body;
    if(!key || conflict)return false;
    if(next===body){clearDraft();showDraftStatus('');return true;}
    try{
      localStorage.setItem(key,JSON.stringify({base:body,body:next}));
      showDraftStatus('草稿已保留');
      return true;
    }catch{showDraftStatus('草稿暂时无法保留，请先保存笔记');return false;}
  }
  fillContent(restored?saved.body:body);
  if(restored){discard.hidden=false;showDraftStatus('已恢复草稿');}
  if(conflict){
    olderDraft.hidden=false;
    olderDraft.querySelector('textarea').value=saved.body;
    showDraftStatus('笔记已更新，之前的草稿还在');
    get('[data-restore-draft]').onclick=()=>{
      if(currentBody()!==body){showDraftStatus('请先保存或放弃这次修改，再打开之前的草稿');return;}
      conflict=false;
      if(sourceEditor.hidden)fillContent(saved.body);
      else {sourceField.value=saved.body;renderPreview();}
      olderDraft.hidden=true;
      if(persistDraft())showDraftStatus('已恢复草稿');
      (sourceEditor.hidden ? content.querySelector('[contenteditable="true"]') : sourceField)?.focus();
      mountDiagrams(content);
    };
  }
  content.addEventListener('input',persistDraft);

  function editableOf(node) {
    const element=node.nodeType===Node.ELEMENT_NODE ? node : node.parentElement;
    const field=element?.closest('[contenteditable]');
    return field?.isContentEditable && content.contains(field) ? field : null;
  }

  function editingField(range) {
    if(!range)return null;
    const field=editableOf(range.startContainer);
    return field===editableOf(range.endContainer) ? field : null;
  }

  function rememberSelection() {
    const selection=window.getSelection();
    const range=selection.rangeCount ? selection.getRangeAt(0) : null;
    if(!editingField(range)){
      bold.setAttribute('aria-disabled','true');
      bold.setAttribute('aria-pressed','false');
      return;
    }
    savedRange=range.cloneRange();
    bold.setAttribute('aria-disabled','false');
    bold.setAttribute('aria-pressed',String(document.queryCommandState('bold')));
  }

  function toggleBold() {
    if(!sourceEditor.hidden)return toggleMarkdownBold(sourceField);
    const field=editingField(savedRange);
    if(!field || bold.getAttribute('aria-disabled')==='true')return;
    const selection=window.getSelection();
    const range=selection.rangeCount ? selection.getRangeAt(0) : null;
    if(document.activeElement!==field || editingField(range)!==field){
      const restore=savedRange;
      field.focus({preventScroll:true});
      selection.removeAllRanges();
      selection.addRange(restore);
    }
    // Use the same browser editing history as typing and pasting.
    document.execCommand('bold');
    persistDraft();
    rememberSelection();
  }

  bold.addEventListener('mousedown',event=>event.preventDefault());
  bold.onclick=toggleBold;
  for(const type of ['keyup','pointerup','input'])content.addEventListener(type,rememberSelection);
  content.addEventListener('focusin',event=>{
    lastBlock=event.target.closest('.paper-note-edit-block');
    rememberSelection();
  });
  content.addEventListener('click',event=>{
    if(event.target.closest('a'))event.preventDefault();
  });
  function addPlainText(event) {
    const editable=event.target.closest('[contenteditable="true"]');
    if(!editable)return;
    if(event.type==='drop'){event.preventDefault();return;}
    event.preventDefault();
    const value=event.clipboardData.getData('text/plain');
    // Use the browser's text insertion so Ctrl+Z also undoes pasting.
    document.execCommand('insertText',false,editable.matches('th,td,h1,h2,h3,h4,li') ? value.replace(/[\r\n]+/g,' ') : value);
  }
  content.addEventListener('paste',addPlainText);
  content.addEventListener('drop',addPlainText);
  bindMarkdownBold(content,()=>{rememberSelection();toggleBold();});
  content.addEventListener('keydown',event=>{
    if(event.key==='Enter'&&!event.isComposing&&event.target.matches('th,td,h1,h2,h3,h4,li')){
      event.preventDefault();
      const fields=[...content.querySelectorAll('[contenteditable="true"]')];
      const next=fields[fields.indexOf(event.target)+1];
      (next||addEmpty(lastBlock).querySelector('p')).focus();
    }
  });

  function showTableOptions(show) {
    tableOptions.hidden=!show;
    insertTable.setAttribute('aria-expanded',String(show));
  }
  function renderPreview(){
    clearTimeout(previewTimer);
    if(sourceEditor.hidden||!host.isConnected)return;
    preview.innerHTML=markdown(sourceField.value);
    mountDiagrams(preview);
  }
  function sourceChanged(){
    persistDraft();
    clearTimeout(previewTimer);
    previewTimer=setTimeout(renderPreview,350);
  }
  sourceField.oninput=sourceChanged;
  bindMarkdownBold(sourceField,toggleBold);
  function switchMode(source){
    const text=currentBody();
    showTableOptions(false);
    sourceEditor.hidden=!source;
    content.hidden=source;
    mode.textContent=source?'返回正文':'Markdown';
    mode.setAttribute('aria-pressed',String(source));
    if(source){
      sourceField.value=text;
      sourceField.focus();
      sourceField.setSelectionRange(text.length,text.length);
      bold.setAttribute('aria-disabled','false');
      bold.setAttribute('aria-pressed','false');
      renderPreview();
    }else{
      clearTimeout(previewTimer);
      preview.replaceChildren();
      fillContent(text);
      mountDiagrams(content);
      content.querySelector('[contenteditable="true"]')?.focus();
    }
  }
  mode.onclick=()=>switchMode(sourceEditor.hidden);
  function insertSource(block,label){
    let at;
    if(sourceEditor.hidden){
      const sections=[...content.children];
      const index=sections.indexOf(lastBlock);
      const prefix=serializeSections(sections.slice(0,index+1));
      switchMode(true);
      if(index>=0 && sourceField.value.startsWith(prefix))at=prefix.length;
    }
    at??=sourceField.selectionEnd;
    const before=sourceField.value.slice(0,at), after=sourceField.value.slice(at);
    const head=before && !before.endsWith('\n\n')?'\n\n':'';
    const tail=after && !after.startsWith('\n\n')?'\n\n':'';
    sourceField.setRangeText(head+block+tail,at,at);
    const start=at+head.length+block.indexOf(label);
    sourceField.focus();
    sourceField.setSelectionRange(start,start+label.length);
    showTableOptions(false);
    persistDraft();
    renderPreview();
  }
  get('[data-insert-diagram]').onclick=()=>insertSource(flowchart,'输入');
  insertTable.onclick=()=>{
    const show=tableOptions.hidden;
    showTableOptions(show);
    if(show)columns.focus();
  };
  get('[data-add-table]').onclick=()=>{
    const heads=Array.from({length:Number(columns.value)},(_,i)=>'列 '+(i+1));
    const data=Array.from({length:Number(rows.value)},()=>heads.map(()=>''));
    const source=tableMarkdown(heads,data);
    if(!sourceEditor.hidden)return insertSource(source,heads[0]);
    const table=addBlock({html:markdown(source),source,inserted:true},lastBlock);
    if(!table.nextElementSibling)addEmpty(table);
    showTableOptions(false);
    table.querySelector('th').focus();
    persistDraft();
  };

  function finish(newBody) {
    clearTimeout(previewTimer);
    host.classList.remove('paper-note-editing');
    trigger.hidden=false;
    trigger.textContent=paper&&readPaperDraft(paper,topic) ? '继续编辑' :
      (newBody??body) || topic!=='personal' ? '编辑笔记' : '写笔记';
    if(newBody===undefined)host.replaceChildren(original);
    else {host.innerHTML=noteHTML(newBody);mountDiagrams(host);}
    trigger.focus({preventScroll:true});
  }
  cancel.onclick=()=>{
    if(saving)return;
    if(currentBody()===body || persistDraft())finish();
    else if(conflict)showDraftStatus('之前的草稿还在。请先保存或放弃这次修改。');
  };
  discard.onclick=()=>{if(!saving){clearDraft();finish();}};
  save.onclick=async()=>{
    if(saving)return;
    const next=currentBody();
    if(next===body){clearDraft();finish();return;}
    saving=true;
    feedback.hidden=true;
    host.setAttribute('aria-busy','true');
    host.inert=true;
    save.textContent='正在保存…';
    try{const savedBody=await saveNote(next);clearDraft();finish(savedBody);}
    catch(error){feedback.textContent=error.message;feedback.hidden=false;}
    finally{
      saving=false;host.inert=false;
      host.removeAttribute('aria-busy');
      save.textContent='保存笔记';
      if(feedback.isConnected&&!feedback.hidden)save.focus();
    }
  };
  mountDiagrams(content);
  content.querySelector('[contenteditable="true"]')?.focus({preventScroll:true});
}
