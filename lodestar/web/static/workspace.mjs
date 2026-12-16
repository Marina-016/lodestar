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
  const settings=createDialog('设置','<header><strong>设置</strong><button aria-label="关闭" data-dismiss>×</button></header><section><label>界面主题<select><option value="light">浅色</option><option value="dark">深色</option><option value="system">跟随系统</option></select></label><button data-more="appearance">外观与 lolo　›</button><button data-more="model">模型与对话设置　›</button></section>');
  const theme=settings.querySelector('select');
  const appearance=globalThis.LodestarAppearance;
  document.querySelector('#workspace-settings').onclick=()=>{
    theme.value=appearance.readTheme();
    settings.showModal();
  };
  theme.onchange=()=>{
    try{localStorage.setItem('lodestar-theme',theme.value);}catch{}
    appearance.applyTheme(theme.value);
  };
  for(const button of settings.querySelectorAll('[data-more]'))button.onclick=()=>{
    const target=document.querySelector('#'+button.dataset.more+'-settings');
    settings.close();
    if(target){
      if(document.querySelector('#sidebar.open'))document.querySelector('#menu').click();
      target.click();
    }else location.assign('/?settings='+button.dataset.more);
  };
}
