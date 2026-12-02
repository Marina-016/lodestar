import './appearance.js';
import {initializeRetrievalStatus} from './retrieval-status.mjs';
const {APPEARANCE_KEY,normalizeAppearance,contrastRatio,appearanceTokens,readAppearance,applyAppearance}=globalThis.LodestarAppearance;
export {normalizeAppearance,contrastRatio,appearanceTokens};

// Shared navigation is rendered by the HTTP adapter before first paint.
export function initializeNavigation() {
  applyAppearance(readAppearance());
  for(const dialog of document.querySelectorAll('dialog')) {
    dialog.addEventListener('close',()=>clearFormError(dialog));
  }
  const sidebar = document.querySelector('#sidebar');
  if (!sidebar) return;
  const reopen = document.querySelector('#sidebar-reopen');
  if (!reopen || sidebar.dataset.bound) return;
  sidebar.dataset.bound='true';
  const path=location.pathname;
  initializeRetrievalStatus({visible:['/','/papers','/engineering'].includes(path),showDetails:path==='/engineering'});
  let animationTimer,contentMotion;
  const content=document.querySelector('main');
  const desktop = matchMedia('(min-width: 761px)');
  let collapsed = false;
  try { collapsed = localStorage.getItem('lodestar-sidebar-collapsed') === 'true'; } catch {}
  function apply() {
    document.documentElement.classList.toggle('sidebar-collapsed', collapsed);
    sidebar.inert = collapsed && desktop.matches;
    sidebar.querySelector('#sidebar-toggle').setAttribute('aria-expanded', String(!collapsed));
    reopen.setAttribute('aria-expanded', String(!collapsed));
  }
  function toggle(value) {
    const before=content?.getBoundingClientRect().left;
    contentMotion?.cancel();
    clearTimeout(animationTimer);
    document.documentElement.classList.add('navigation-changing');
    collapsed = value;
    try { localStorage.setItem('lodestar-sidebar-collapsed', String(value)); } catch {}
    apply();
    // Reflow text once, then move the settled content on the compositor.
    // Animating margin on a long transcript would rewrap every frame.
    const shift=before-content?.getBoundingClientRect().left;
    if(shift && content?.animate && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      contentMotion=content.animate([{transform:`translateX(${shift}px)`},{transform:'none'}],
        {duration:180,easing:'cubic-bezier(.22,1,.36,1)'});
    }
    animationTimer=setTimeout(()=>document.documentElement.classList.remove('navigation-changing'),220);
    (value ? reopen : sidebar.querySelector('#sidebar-toggle')).focus();
  }
  sidebar.querySelector('#sidebar-toggle').onclick = () => toggle(true);
  reopen.onclick = () => toggle(false);
  desktop.addEventListener('change', apply);
  apply();

}

// Secondary workspace pages share the same mobile focus boundary and task links.
export async function initializePageNavigation() {
  const $=s=>document.querySelector(s),sidebar=$('#sidebar'),main=$('#main'),menu=$('#menu'),backdrop=$('#nav-backdrop');
  if(!sidebar||!main||!menu||!backdrop)return;
  function close(restore=false) {
    sidebar.classList.remove('open');backdrop.hidden=true;main.inert=false;menu.setAttribute('aria-expanded','false');
    if(restore)menu.focus();
  }
  menu.onclick=()=>{
    if(sidebar.classList.contains('open'))return close(true);
    sidebar.classList.add('open');backdrop.hidden=false;main.inert=true;menu.setAttribute('aria-expanded','true');sidebar.querySelector('a,button')?.focus();
  };
  backdrop.onclick=()=>close(true);
  document.addEventListener('keydown',event=>{
    if(!sidebar.classList.contains('open'))return;
    if(event.key==='Escape')return close(true);
    if(event.key!=='Tab')return;
    const links=[...sidebar.querySelectorAll('a[href],button:not([disabled]),summary')].filter(e=>e.getClientRects().length);
    const first=links[0],last=links.at(-1);
    if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus();}
    else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus();}
  });
  window.addEventListener('resize',()=>{if(innerWidth>760)close();});
  try {
    const response=await fetch('/api/library');if(!response.ok)return;
    const value=await response.json(),tasks=value.items.filter(t=>t.id!=='main'&&t.status!=='archived');
    $('#task-count').textContent=value.items.filter(t=>t.id!=='main').length;
    $('#tasks-empty').hidden=!!tasks.length;
    $('#tasks-empty').textContent=value.items.some(t=>t.id!=='main')?'任务已归档，可在“查看全部”中找回。':'暂无研究任务';
    const rows=tasks.map(t=>{
      const link=document.createElement('a');link.className='nav-item';link.href='/?item='+encodeURIComponent(t.id);
      const label=document.createElement('span');label.className='task-name';label.textContent=t.name;link.append(label);return link;
    });
    $('#task-list').replaceChildren(...rows);
  }catch{$('#tasks-empty').textContent='任务列表暂时不可用';}
}


export function initializeAppearance() {
  const dialog=document.querySelector('#appearance-dialog'),trigger=document.querySelector('#appearance-settings');
  if(!dialog || !trigger) return;
  let current=readAppearance();
  const presets={
    accent:[['默认','default','#1d1d1f'],['海蓝','#0071e3'],['薄荷','#16836b'],['薰紫','#7764c0'],['暖橙','#c76932'],['玫粉','#bd577d']],
    bubble:[['默认','default','#f5f5f7'],['雾蓝','#e8f0fe'],['浅绿','#e8f4ee'],['淡紫','#eeeafa'],['奶杏','#fff0df'],['浅粉','#fce8ef'],['深海','#253950']],
  };
  for(const [kind,colors] of Object.entries(presets)) {
    const container=dialog.querySelector(`[data-appearance-presets="${kind}"]`);
    container.innerHTML=colors.map(([name,value])=>`<button type="button" class="appearance-swatch" data-appearance-kind="${kind}" data-color="${value}" aria-label="${kind==='accent' ? '重点色' : '气泡颜色'}：${name}" aria-pressed="false"><i aria-hidden="true"></i><span>${name}</span></button>`).join('');
    // Use trusted script properties; this app disallows inline HTML style attributes.
    colors.forEach(([,value,swatch],index)=>{container.children[index].querySelector('i').style.backgroundColor=swatch || value;});
  }
  function update(value,persist=false) {
    current=normalizeAppearance(value);applyAppearance(current);
    for(const kind of ['accent','bubble']) {
      const chosen=current[kind]==='default' ? (kind==='accent' ? '#0071e3' : '#f5f5f7') : current[kind];
      dialog.querySelector(`#appearance-${kind}`).value=chosen;
      dialog.querySelector(`[data-appearance-value="${kind}"]`).textContent=current[kind]==='default' ? '默认' : chosen.toUpperCase();
      for(const button of dialog.querySelectorAll(`[data-appearance-kind="${kind}"]`)) button.setAttribute('aria-pressed',String(button.dataset.color===current[kind]));
    }
    if(persist) {try {localStorage.setItem(APPEARANCE_KEY,JSON.stringify(current));} catch {}}
  }
  dialog.addEventListener('click',event=>{
    const button=event.target.closest('[data-appearance-kind]');
    if(button) update({...current,[button.dataset.appearanceKind]:button.dataset.color},true);
  });
  for(const kind of ['accent','bubble']) dialog.querySelector(`#appearance-${kind}`).addEventListener('input',event=>update({...current,[kind]:event.target.value},true));
  dialog.querySelector('#appearance-reset').onclick=()=>update({},true);
  trigger.onclick=()=>{update(readAppearance());dialog.showModal();};
  window.addEventListener('storage',event=>{
    if(event.key===APPEARANCE_KEY || event.key===null) update(readAppearance());
  });
  update(current);
}
// A browser-local reading preference shared by main chat and task chats.
export function initializeChatWidth() {
  const control=document.querySelector('#chat-width');
  if(!control) return;
  const key='lodestar-chat-width';
  function apply(value) {
    const mode=['compact','standard','wide'].includes(value) ? value : 'standard';
    document.documentElement.dataset.chatWidth=mode;
    control.value=mode;
  }
  let saved='standard';
  try {saved=localStorage.getItem(key) || saved;} catch {}
  apply(saved);
  control.addEventListener('change',()=>{
    apply(control.value);
    try {localStorage.setItem(key,control.value);} catch {}
  });
  window.addEventListener('storage',event=>{
    if(event.key===key) apply(event.newValue);
  });
}


// Keep validation errors inside native dialogs (which render above the page).
export function showFormError(message) {
  const dialog=document.querySelector('dialog[open]');
  if(!dialog) return false;
  let feedback=dialog.querySelector('.form-feedback');
  if(!feedback) {
    feedback=document.createElement('div');
    feedback.className='form-feedback'; feedback.setAttribute('role','alert');
    feedback.tabIndex=-1;
    const actions=dialog.querySelector('.dialog-actions');
    (actions || dialog).insertAdjacentElement(actions ? 'beforebegin' : 'beforeend',feedback);
  }
  feedback.textContent=message; feedback.hidden=!message;
  if(message) feedback.focus();
  return true;
}

export function clearFormError(form) {
  const feedback=(form.closest('dialog') || form).querySelector('.form-feedback');
  if(feedback) { feedback.hidden=true; feedback.textContent=''; }
}


const detailScrollPositions=new WeakMap();
export function hideDetail({restore=false}={}) {
  const scroll=document.querySelector('.library-scroll');
  scroll?.classList.remove('detail-visible');
  if(restore && scroll)scroll.scrollTop=detailScrollPositions.get(scroll)||0;
}
export function revealDetail() {
  const detail=document.querySelector('#entry-detail');
  if(!detail)return;
  const scroll=detail.closest('.library-scroll');
  if(scroll && !scroll.classList.contains('detail-visible'))detailScrollPositions.set(scroll,scroll.scrollTop);
  scroll?.classList.add('detail-visible');
  detail.querySelector('.detail-back')?.remove();
  const back=document.createElement('button');back.type='button';
  back.className='subtle detail-back';back.textContent='← 返回列表';
  back.onclick=event=>{
    event.stopPropagation();
    hideDetail({restore:true});
    if(location.pathname==='/papers') {
      const url=new URL(location.href);for(const key of ['paper','topic','note','clip'])url.searchParams.delete(key);history.replaceState(null,'',url);
    }
    const row=document.querySelector('#entry-list .selected') || document.querySelector('#entry-list .library-row');
    row?.focus({preventScroll:true});
  };
  detail.prepend(back);
  if(scroll && (matchMedia('(max-width:1100px)').matches || scroll.classList.contains('paper-library')))scroll.scrollTop=0;
}
