import {escape as esc} from './markdown.mjs';

const code=value=>`<code>${esc(String(value))}</code>`;
const missing='—';
const table=(head,body)=>`<div class="schema-table" tabindex="0" role="region" aria-label="${head[0]}"><table>
  <thead><tr>${head.map(label=>`<th scope="col">${label}</th>`).join('')}</tr></thead>
  <tbody>${body.map(cells=>`<tr><th scope="row">${cells[0]}</th>${cells.slice(1).map(cell=>`<td>${cell}</td>`).join('')}</tr>`).join('')}</tbody>
</table></div>`;

export function schemaDescriptions(markdown){
  const lines=markdown.split(/\r?\n/);
  const start=lines.findIndex(line=>line.trim()==='## 数据表说明');
  const descriptions=new Map();
  if(start<0)return descriptions;
  for(const line of lines.slice(start+1)){
    if(/^#{1,2}\s/.test(line))break;
    const row=line.match(/^\s*\|\s*`([^`]+)`\s*\|\s*(.+?)\s*\|\s*$/);
    if(row&&row[2].trim())descriptions.set(row[1],row[2].trim().replace(/\\\|/g,'|'));
  }
  return descriptions;
}

export function matchingObjects(objects,query,descriptions){
  const term=query.trim().toLowerCase();
  return term?objects.filter(item=>item.name.toLowerCase().includes(term)||
    item.columns.some(column=>column.name.toLowerCase().includes(term))||
    descriptions?.get(item.name)?.toLowerCase().includes(term)):objects;
}

export function schemaDetail(item,canOpen,description,activeTab){
  const fields=item.columns.map(column=>[
    code(column.name),column.type?code(column.type):missing,
    [column.pk?`主键 ${column.pk}`:'',column.not_null?'非空':'',
      ({1:'隐藏',2:'生成（虚拟）',3:'生成（存储）'})[column.hidden]].filter(Boolean).join(' · ')||missing,
    column.default_sql===null?missing:code(column.default_sql),
  ]);
  const keys=item.foreign_keys.map(key=>[
    `#${key.id+1}.${key.seq+1} ${code(key.source_column)}`,
    (canOpen(key.target)?`<button type="button" class="schema-related" data-schema-name="${esc(key.target)}">${code(key.target)}</button>`:code(key.target))+
      (key.target_column===null?'（主键）':`.${code(key.target_column)}`),
    code(key.on_update),code(key.on_delete),
  ]);
  const indexes=item.indexes.map(index=>[
    code(index.name),
    index.columns.map(column=>`${code(column.name??(column.cid===-1?'rowid':'表达式'))}${column.descending?' DESC':''}`).join(', '),
    [index.is_unique?'唯一':'',index.partial?'部分索引':'',({pk:'主键',u:'唯一约束',c:'显式创建'})[index.origin]].filter(Boolean).join(' · '),
  ]);
  const definitions=[item,...item.indexes].filter(entry=>entry.sql);
  const tabs=[
    {id:'fields',label:'字段',count:fields.length,content:table(['字段','声明类型','约束','默认值'],fields)},
  ];
  if(keys.length)tabs.push({
    id:'keys',label:'外键',count:new Set(item.foreign_keys.map(key=>key.id)).size,
    content:table(['来源字段','引用目标','更新规则','删除规则'],keys),
  });
  if(indexes.length)tabs.push({
    id:'indexes',label:'索引',count:indexes.length,content:table(['索引','索引字段','属性'],indexes),
  });
  if(definitions.length)tabs.push({
    id:'sql',label:'SQL',content:definitions.map(entry=>`<figure><figcaption>${code(entry.name)}</figcaption>
      <pre tabindex="0">${code(entry.sql)}</pre></figure>`).join(''),
  });
  const current=tabs.find(tab=>tab.id===activeTab)||tabs[0];
  return `<header class="schema-object-header">
    <div><h2 tabindex="-1">${code(item.name)}</h2><span>${item.type==='view'?'视图':'表'}</span></div>
    <p class="schema-description">${esc(description||'用途说明待补充。')}</p>
  </header>
  <div class="schema-tabs" role="tablist" aria-label="表结构">
    ${tabs.map(tab=>`<button type="button" id="schema-tab-${tab.id}" role="tab" data-schema-tab="${tab.id}"
      aria-controls="schema-pane-${tab.id}" aria-selected="${tab===current}" tabindex="${tab===current?0:-1}">
      ${tab.label}${tab.count===undefined?'':` <span>${tab.count}</span>`}
    </button>`).join('')}
  </div>
  ${tabs.map(tab=>`<section class="schema-pane" id="schema-pane-${tab.id}" role="tabpanel"
    aria-labelledby="schema-tab-${tab.id}"${tab===current?'':' hidden'}>${tab.content}</section>`).join('')}`;
}

export function initializeDatabaseSchema(root){
  const $=id=>root.querySelector('#schema-'+id);
  const switcher=$('switcher'),trigger=$('database'),menu=$('databases');
  const search=$('search'),browser=$('browser'),status=$('status');
  const list=$('objects'),detail=$('detail'),count=$('count'),refresh=$('refresh');
  let databases,request,selected;
  let descriptions=new Map();
  let databaseId='application';
  function closeMenu(restoreFocus=false){
    menu.hidden=true;
    trigger.setAttribute('aria-expanded','false');
    if(restoreFocus)trigger.focus();
  }
  function openMenu(index){
    menu.hidden=false;
    trigger.setAttribute('aria-expanded','true');
    (index===undefined?menu.querySelector('[aria-checked="true"]'):menu.children[index])?.focus();
  }
  function renderDatabases(db){
    $('database-label').textContent=db.label;
    $('database-file').textContent=db.file;
    menu.innerHTML=databases.map(option=>`<button type="button" role="menuitemradio" tabindex="-1"
      aria-checked="${option===db}" data-schema-database="${esc(option.id)}">
      <span class="schema-db-icon" aria-hidden="true"></span>
      <span class="schema-db-copy"><span>${esc(option.label)}</span>${code(option.file)}</span>
      <span class="schema-db-check" aria-hidden="true"></span>
    </button>`).join('');
  }
  function showStatus(message=''){
    status.textContent=message;
    status.hidden=!message;
  }
  function render(focus){
    const db=databases.find(item=>item.id===databaseId)||databases[0];
    if(!db)return;
    browser.hidden=db.status!=='ready';
    showStatus(({
      missing:'此数据库尚未创建。',
      unavailable:'暂时无法读取此数据库。可以尝试刷新。',
    })[db.status]);
    if(browser.hidden)return;
    const objects=matchingObjects(db.objects,search.value,descriptions);
    const views=objects.filter(item=>item.type==='view').length;
    count.textContent=`${objects.length-views} 张表${views?` · ${views} 个视图`:''}`;
    const active=objects.find(item=>item.name===selected)||objects[0];
    selected=active?.name;
    const tab=active?.name===detail.dataset.schemaObject?detail.querySelector('[aria-selected="true"]')?.dataset.schemaTab:undefined;
    detail.dataset.schemaObject=active?.name||'';
    const scrollTop=list.scrollTop;
    list.innerHTML=objects.map(item=>`<li><button type="button" data-schema-name="${esc(item.name)}"
      aria-current="${item===active}" title="${esc([item.name,descriptions.get(item.name)].filter(Boolean).join('\n'))}">
      <span class="schema-object-icon${item.type==='view'?' is-view':''}" aria-hidden="true"></span>
      <code class="schema-object-name">${esc(item.name)}</code>${item.type==='view'?'<small>视图</small>':''}
    </button></li>`).join('');
    detail.innerHTML=active?schemaDetail(active,name=>db.objects.some(item=>item.name===name),descriptions.get(active.name),tab):
      `<p>${search.value.trim()?'未找到匹配的表、字段或用途。':'此数据库没有表或视图。'}</p>`;
    list.scrollTop=scrollTop;
    const activeRow=list.querySelector('[aria-current="true"]');
    if(activeRow){
      const frame=list.getBoundingClientRect(),row=activeRow.getBoundingClientRect();
      if(row.top<frame.top)list.scrollTop-=frame.top-row.top+2;
      else if(row.bottom>frame.bottom)list.scrollTop+=row.bottom-frame.bottom+2;
    }
    if(focus==='detail')detail.querySelector('h2')?.focus();
    if(focus==='list')activeRow?.focus({preventScroll:true});
  }
  async function load(){
    request?.abort();
    const controller=new AbortController();
    request=controller;
    refresh.disabled=true;
    closeMenu();
    trigger.disabled=true;
    showStatus('正在读取数据库结构…');
    try{
      const response=await fetch('/api/engineering-schema',{cache:'no-store',signal:controller.signal});
      if(!response.ok)throw Error();
      const result=await response.json();
      if(request!==controller)return;
      databases=result.databases;
      const db=databases.find(option=>option.id===databaseId)||databases[0];
      if(db)renderDatabases(db);
      render();
    }catch{
      if(request===controller)showStatus('无法读取数据库结构。可以尝试刷新。');
    }finally{
      if(request===controller){
        request=null;
        refresh.disabled=false;
        trigger.disabled=!databases?.length;
      }
    }
  }
  trigger.onclick=()=>menu.hidden?openMenu():closeMenu(true);
  trigger.onkeydown=event=>{
    if(event.key!=='ArrowDown'&&event.key!=='ArrowUp')return;
    event.preventDefault();
    openMenu(event.key==='ArrowDown'?0:menu.children.length-1);
  };
  menu.onclick=event=>{
    const option=event.target.closest('[data-schema-database]');
    if(!option)return;
    closeMenu(true);
    if(option.dataset.schemaDatabase===databaseId)return;
    databaseId=option.dataset.schemaDatabase;
    renderDatabases(databases.find(db=>db.id===databaseId));
    search.value='';
    list.scrollTop=0;
    selected=undefined;
    render();
  };
  menu.onkeydown=event=>{
    if(event.key==='Escape'){
      event.preventDefault();
      closeMenu(true);
      return;
    }
    if(event.key==='Tab'){
      closeMenu(true);
      return;
    }
    const items=Array.from(menu.children);
    const current=items.indexOf(event.target);
    const next=({
      ArrowDown:(current+1)%items.length,
      ArrowUp:(current+items.length-1)%items.length,
      Home:0,End:items.length-1,
    })[event.key];
    if(next===undefined)return;
    event.preventDefault();
    items[next]?.focus();
  };
  switcher.addEventListener('focusout',event=>{
    if(!switcher.contains(event.relatedTarget))closeMenu();
  });
  root.ownerDocument.addEventListener('pointerdown',event=>{
    if(!menu.hidden&&!switcher.contains(event.target))closeMenu();
  });
  search.oninput=()=>{
    list.scrollTop=0;
    render();
  };
  function activateTab(tab){
    for(const button of detail.querySelectorAll('[role="tab"]')){
      const active=button===tab;
      button.setAttribute('aria-selected',String(active));
      button.tabIndex=active?0:-1;
    }
    for(const panel of detail.querySelectorAll('[role="tabpanel"]'))panel.hidden=panel.id!==tab.getAttribute('aria-controls');
  }
  detail.addEventListener('keydown',event=>{
    if(!event.target.matches('[role="tab"]'))return;
    const tabs=Array.from(event.target.parentElement.children);
    const index=tabs.indexOf(event.target);
    const next=({
      ArrowRight:(index+1)%tabs.length,ArrowLeft:(index+tabs.length-1)%tabs.length,
      Home:0,End:tabs.length-1,
    })[event.key];
    if(next===undefined)return;
    event.preventDefault();
    activateTab(tabs[next]);
    tabs[next].focus();
  });
  refresh.onclick=load;
  root.addEventListener('click',event=>{
    const tab=event.target.closest('[data-schema-tab]');
    if(tab){
      activateTab(tab);
      return;
    }
    const button=event.target.closest('[data-schema-name]');
    if(!button)return;
    const fromList=list.contains(button);
    if(!fromList)search.value='';
    selected=button.dataset.schemaName;
    render(fromList?'list':'detail');
  });
  return {setVisible(show,markdown=''){
    root.hidden=!show;
    if(!show)closeMenu();
    if(show){
      descriptions=schemaDescriptions(markdown);
      if(databases)render();
      else if(!request)load();
    }
    if(!show&&request){
      request.abort();
      request=null;
      refresh.disabled=false;
      trigger.disabled=!databases?.length;
      showStatus();
    }
  }};
}
