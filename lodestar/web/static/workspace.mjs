// Shared local search and appearance preferences. All result URLs are built here.
const destinations=[
  ['搜索对话','/history'],['论文库','/papers'],['发现与订阅','/research'],
  ['已收藏','/papers?view=favorites'],['项目','/projects'],['工程设计','/engineering'],
  ['知识点','/memory?tab=learning'],['学习记录','/memory?view=study'],
  ['笔记','/memory?view=notes'],['记忆','/memory'],['日程','/agenda']
];

export function searchRows(result,q) {
  const rows=[];
  const add=(type,title,path,params)=>rows.push([type,title,path+'?'+new URLSearchParams(params)]);
  for(const p of result.papers)add('论文',p.title,'/papers',{paper:p.id});
  for(const p of result.projects)add('项目',p.name,'/projects',{project:p.id});
  for(const t of result.tasks)add('任务',t.name,'/',{item:t.id});
  for(const k of result.knowledge)add('知识',[k.technology,k.method].filter(Boolean).join(' · '),'/memory',{tab:'learning',q:k.technology});
  for(const m of result.memories)add('记忆',m.title,'/memory',{q,memory:m.id});
  for(const m of result.messages)add('对话',m.excerpt,'/history',{query:q,item:m.item,message:m.id});
  return rows;
}

function createDialog(title,body){
  const dialog=document.createElement('dialog');
  dialog.className='workspace-dialog';
  dialog.setAttribute('aria-label',title);
  dialog.innerHTML=body;
  document.body.append(dialog);
  dialog.addEventListener('click',e=>{
    if(e.target.closest('[data-dismiss]'))dialog.close();
    if(e.target!==dialog)return;
    const rect=dialog.getBoundingClientRect();
    if(e.clientX<rect.left||e.clientX>rect.right||e.clientY<rect.top||e.clientY>rect.bottom)dialog.close();
  });
  return dialog;
}

export function initializeWorkspaceTools(){
  const trigger=document.querySelector('#workspace-search');
  if(!trigger||trigger.dataset.ready)return;
  trigger.dataset.ready='true';
  if(/Mac|iPhone|iPad/.test(navigator.platform))trigger.querySelector('kbd').textContent='⌘ K';
  const search=createDialog('全局搜索','<header><input type="search" maxlength="200" aria-label="搜索工作空间" placeholder="搜索论文、项目、任务、知识与对话…" autocomplete="off" autofocus><button data-dismiss aria-label="关闭">Esc</button></header><div class="workspace-hits"></div><footer role="status"></footer>');
  const input=search.querySelector('input'),hits=search.querySelector('.workspace-hits'),status=search.querySelector('footer');
  let index=0,timer,controller;
  function focusRow(next){
    if(!hits.children.length)return;
    hits.children[index]?.classList.remove('highlight');
    index=(next+hits.children.length)%hits.children.length;
    const row=hits.children[index];
    row.classList.add('highlight');
    row.scrollIntoView({block:'nearest'});
    input.setAttribute('aria-activedescendant',row.id);
  }
  function render(rows,message){
    hits.replaceChildren();
    input.removeAttribute('aria-activedescendant');
    for(const [type,title,href] of rows){
      const row=document.createElement('a'),label=document.createElement('small'),name=document.createElement('span');
      row.href=href;
      row.id='workspace-hit-'+hits.children.length;
      label.textContent=type;
      name.textContent=title;
      row.append(label,name);
      hits.append(row);
    }
    status.textContent=message;
    focusRow(0);
  }
  function cancel(){clearTimeout(timer);controller?.abort();}
  function find(){
    cancel();
    const q=input.value.trim();
    const shortcuts=destinations.filter(([label])=>label.includes(q)).map(([label,url])=>['前往',label,url]);
    if(!q)return render(shortcuts,'↑ ↓ 选择　 Enter 打开　 Esc 关闭');
    render(shortcuts,'正在搜索本地工作空间…');
    timer=setTimeout(async()=>{
      controller=new AbortController();
      const {signal}=controller;
      try{
        const resp=await fetch('/api/workspace-search?'+new URLSearchParams({query:q}),{signal});
        if(!resp.ok)throw new Error();
        const result=await resp.json();
        if(signal.aborted)return;
        const rows=[...shortcuts,...searchRows(result,q)];
        render(rows,rows.length?'↑ ↓ 选择　 Enter 打开　 Esc 关闭':'没有找到匹配的记录，试试其他关键词');
      }catch{if(!signal.aborted)render(shortcuts,'本地搜索暂时不可用，请稍后重试');}
    },180);
  }
  input.addEventListener('input',e=>{if(!e.isComposing)find();else cancel();});
  input.addEventListener('compositionend',find);
  input.addEventListener('keydown',e=>{
    if(e.isComposing)return;
    if(['ArrowDown','ArrowUp','Enter'].includes(e.key)){
      e.preventDefault();
      if(e.key==='Enter')hits.children[index]?.click();
      else focusRow(index+(e.key==='ArrowDown'?1:-1));
    }
  });
  search.addEventListener('close',cancel);
  trigger.onclick=()=>{search.showModal();input.value='';find();input.focus();};
  document.addEventListener('keydown',e=>{
    if(!(e.ctrlKey||e.metaKey)||e.altKey||e.isComposing||e.key.toLowerCase()!=='k')return;
    if(document.querySelector('dialog[open]')&&!search.open)return;
    e.preventDefault();
    if(search.open)search.close();else trigger.click();
  });
  initializePreferences();
}

export function settingsItem(search, stored) {
  return new URLSearchParams(search).get('item') || stored || 'main';
}

function initializePreferences(){
  const dialog=document.getElementById('settings-dialog');
  if(!dialog)return;
  const q=selector=>dialog.querySelector(selector);
  const tabs=[...dialog.querySelectorAll('[data-pane]')];
  const nav=q('.pref-nav'), appearance=globalThis.LodestarAppearance;
  const motion=q('#pref-motion');
  const opener=document.querySelector('#workspace-settings');
  const busy=()=>q('form').getAttribute('aria-busy')==='true';
  let generation=0;
  function sync(){
    for(const b of dialog.querySelectorAll('[data-theme-value]')){
      b.setAttribute('aria-pressed',String(b.dataset.themeValue===appearance.readTheme()));
    }
    motion.checked=document.documentElement.dataset.motion==='reduced';
  }
  function store(key,value){
    try{localStorage.setItem(key,value);}
    catch{q('#pref-hint').textContent='无法保存，仅本次生效';}
  }
  for(const button of dialog.querySelectorAll('[data-theme-value]'))button.onclick=()=>{
    store('lodestar-theme',button.dataset.themeValue);
    appearance.applyTheme(button.dataset.themeValue);
    for(const b of dialog.querySelectorAll('[data-theme-value]'))b.setAttribute('aria-pressed',String(b===button));
  };
  motion.onchange=()=>{
    const mode=motion.checked?'reduced':'system';
    document.documentElement.dataset.motion=mode;store('lodestar-motion',mode);
  };
  const compact=matchMedia('(max-width: 680px)');
  const orientation=()=>nav.setAttribute('aria-orientation',compact.matches?'horizontal':'vertical');
  orientation();compact.addEventListener('change',orientation);
  window.addEventListener('storage',()=>{if(dialog.open)sync();});
  dialog.addEventListener('cancel',e=>{if(busy())e.preventDefault();});
  const unsaved=q('#pref-unsaved');
  const form=q('#settings-form');
  const dirty=()=>{dialog.pendingModel=true;};
  form.addEventListener('input',dirty);
  form.addEventListener('change',dirty);
  form.addEventListener('click',e=>{if(e.target.closest('[data-reasoning]'))dirty();});
  unsaved.onclick=()=>open('model');
  dialog.addEventListener('close',()=>{
    dialog.pendingModel=false;
    generation++;dialog.modelReady=false;
    opener.setAttribute('aria-expanded','false');
  });
  dialog.addEventListener('click',e=>{
    if(busy())return;
    if(e.target.closest('[data-pref-close]'))dialog.close();
    if(e.target===dialog){
      const r=dialog.getBoundingClientRect();
      if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dialog.close();
    }
  });
  async function enterModel(focus){
    if(dialog.modelReady)return;
    dialog.modelReady=true;
    const revision=++generation;
    const loading=q('#pref-loading');
    loading.hidden=false;loading.textContent='正在读取对话设置…';
    q('form').hidden=true;q('#pref-save').disabled=true;
    try{
      if(!document.querySelector('#model-settings')){
        const [{initializeModelSettings},{apiClient}]=await Promise.all([import('./model-settings.mjs'),import('./ui.mjs')]);
        const api=apiClient('无法读取模型设置');
        let stored;
        try{stored=localStorage.getItem('lodestar-item');}catch{}
        const item=settingsItem(location.search,stored);
        const state=await api('/api/item-settings',{item});
        if(revision!==generation||!dialog.open)return;
        initializeModelSettings({api,getState:()=>state,getItemId:()=>item,isBusy:()=>false,
          applySettings:value=>Object.assign(state,value),reload:async()=>{},notify:()=>{}});
      }
      if(!dialog.loadModel?.(focus))throw new Error('当前对话尚未就绪，请稍后重试。');
      loading.hidden=true;q('form').hidden=false;q('#pref-save').disabled=false;
      if(focus==='reasoning')q('#reasoning-options button[aria-pressed="true"]')?.focus();
    }catch(error){
      dialog.modelReady=false;
      loading.textContent=error.message+' ';
      const retry=document.createElement('button');retry.type='button';retry.className='secondary';
      retry.textContent='重试';retry.onclick=()=>enterModel(focus);loading.append(retry);
    }
  }
  function open(name='theme',focus){
    if(busy())return;
    const active=tabs.find(tab=>tab.dataset.pane===name)||tabs[0];
    const model=name==='model';
    if(!dialog.open)sync();
    for(const tab of tabs){
      tab.setAttribute('aria-selected',String(tab===active));
      tab.tabIndex=tab===active?0:-1;
      document.getElementById(tab.getAttribute('aria-controls')).hidden=tab!==active;
    }
    q('#settings-title').textContent=active.textContent;
    q('#appearance-reset').hidden=!['theme','chat'].includes(name);
    q('#appearance-reset').textContent=name==='theme'?'恢复默认重点色':'恢复默认气泡';
    q('#appearance-reset').dataset.kind=name==='theme'?'accent':'bubble';
    q('#pref-save').hidden=q('#pref-cancel').hidden=!model;
    q('#pref-done').hidden=model;
    unsaved.hidden=model||!dialog.pendingModel;
    q('#pref-hint').hidden=!unsaved.hidden;
    q('#pref-hint').textContent=model?'保存后下一轮生效':'自动保存在此浏览器';
    q('.form-feedback').hidden=true;
    dialog.dataset.pane=name;
    if(!dialog.open)dialog.showModal();
    opener.setAttribute('aria-expanded','true');
    q('.pref-scroll').scrollTop=0;
    active.focus({preventScroll:true});
    if(model)enterModel(focus);
  }
  dialog.openPane=open;
  opener.setAttribute('aria-controls',dialog.id);
  opener.setAttribute('aria-expanded','false');
  opener.onclick=()=>open();
  document.addEventListener('keydown',e=>{
    if(e.key!==','||!(e.ctrlKey||e.metaKey)||e.isComposing||e.altKey||document.querySelector('dialog[open]'))return;
    e.preventDefault();open();
  });
  for(const tab of tabs)tab.onclick=()=>open(tab.dataset.pane);
  nav.onkeydown=e=>{
    if(!e.target.matches('[data-pane]'))return;
    const i=tabs.indexOf(e.target);
    const next={Home:0,End:tabs.length-1,ArrowRight:i+1,ArrowLeft:i-1,ArrowDown:i+1,ArrowUp:i-1}[e.key];
    if(next===undefined)return;
    e.stopPropagation();e.preventDefault();tabs[(next+tabs.length)%tabs.length].click();
  };
}
