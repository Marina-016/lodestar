import './appearance.js';
import {initializeWorkspaceTools} from './workspace.mjs';
import {initializeRetrievalStatus} from './retrieval-status.mjs';
import {initializePageRefresh} from './ui.mjs';
const {APPEARANCE_KEY,normalizeAppearance,contrastRatio,appearanceTokens,readAppearance,applyAppearance}=globalThis.LodestarAppearance;
export {normalizeAppearance,contrastRatio,appearanceTokens};

// Shared navigation is rendered by the HTTP adapter before first paint.
export function initializeNavigation({replaceOnRefresh=false}={}) {
  initializePageRefresh({replace:replaceOnRefresh});
  initializeWorkspaceTools();
  initializeChatWidth();
  initializeAppearance();
  if(!document.getElementById('lolo-companion')&&document.getElementById('pref-lolo')){
    import('./companion.mjs').then(({initializeCompanion})=>initializeCompanion());
  }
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
    if(shift && content?.animate && document.documentElement.dataset.motion!=='reduced' && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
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

export function trapFocus(event, scope) {
  if (event.key !== 'Tab' || !scope) return;
  const controls = [...scope.querySelectorAll('a[href],button,summary,input,select,textarea,[tabindex="0"]')]
    .filter(element => !element.disabled && element.getClientRects().length);
  const [first, last] = [controls[0], controls.at(-1)];
  if (!first || document.activeElement !== (event.shiftKey ? first : last)) return;
  event.preventDefault();
  (event.shiftKey ? last : first).focus();
}

export function initializeMobileNavigation({initialFocus='a', keyboard=true} = {}) {
  const sidebar = document.querySelector('#sidebar');
  const main = document.querySelector('#main');
  const menu = document.querySelector('#menu');
  const backdrop = document.querySelector('#nav-backdrop');
  function setOpen(open) {
    sidebar.classList.toggle('open', open);
    main.inert = open;
    backdrop.hidden = !open;
    menu.setAttribute('aria-expanded', String(open));
  }
  function close(restoreFocus = false) {
    setOpen(false);
    if (restoreFocus) menu.focus();
  }
  menu.onclick = () => {
    if (sidebar.classList.contains('open')) return close(true);
    setOpen(true);
    sidebar.querySelector(initialFocus)?.focus();
  };
  backdrop.onclick = () => close(true);
  if (keyboard) document.addEventListener('keydown', event => {
    if (!sidebar.classList.contains('open') || document.querySelector('dialog[open]')) return;
    if (event.key === 'Escape') close(true);
    else trapFocus(event, sidebar);
  });
  window.addEventListener('resize', () => { if (innerWidth > 760) close(); });
  return close;
}


export function initializeAppearance() {
  const dialog=document.querySelector('#settings-dialog'),trigger=document.querySelector('#appearance-settings');
  if(!dialog) return;
  let current=readAppearance();
  const presets={
    accent:[['默认','default','#7357ca'],['海蓝','#0071e3'],['薄荷','#16836b'],['薰紫','#7764c0'],['暖橙','#c76932'],['玫粉','#bd577d']],
    bubble:[['默认','default','#f5f5f7'],['雾蓝','#e8f0fe'],['浅绿','#e8f4ee'],['淡紫','#eeeafa'],['奶杏','#fff0df'],['浅粉','#fce8ef'],['深海','#253950']],
  };
  for(const [kind,colors] of Object.entries(presets)) {
    const container=dialog.querySelector(`[data-appearance-presets="${kind}"]`);
    container.innerHTML=colors.map(([name,value])=>`<button type="button" class="appearance-swatch" data-appearance-kind="${kind}" data-color="${value}" aria-label="${kind==='accent' ? '重点色' : '气泡颜色'}：${name}" aria-pressed="false"><i aria-hidden="true"></i><span>${name}</span></button>`).join('');
    for(const option of container.children)option.title=option.getAttribute('aria-label');
    // Use trusted script properties; this app disallows inline HTML style attributes.
    colors.forEach(([,value,swatch],index)=>{container.children[index].querySelector('i').style.backgroundColor=swatch || value;});
  }
  function update(value,persist=false) {
    current=normalizeAppearance(value);applyAppearance(current);
    for(const kind of ['accent','bubble']) {
      const chosen=current[kind]==='default' ? (kind==='accent' ? '#7357ca' : '#f5f5f7') : current[kind];
      dialog.querySelector(`#appearance-${kind}`).value=chosen;
      dialog.querySelector(`[data-appearance-value="${kind}"]`).textContent=current[kind]==='default' ? '默认' : chosen.toUpperCase();
      for(const button of dialog.querySelectorAll(`[data-appearance-kind="${kind}"]`)) button.setAttribute('aria-pressed',String(button.dataset.color===current[kind]));
    }
    if(persist) {try {localStorage.setItem(APPEARANCE_KEY,JSON.stringify(current));}
      catch {dialog.querySelector('#pref-hint').textContent='无法保存，仅本次生效';}}
  }
  dialog.addEventListener('click',event=>{
    const button=event.target.closest('[data-appearance-kind]');
    if(button) update({...current,[button.dataset.appearanceKind]:button.dataset.color},true);
  });
  for(const kind of ['accent','bubble']) dialog.querySelector(`#appearance-${kind}`).addEventListener('input',event=>update({...current,[kind]:event.target.value},true));
  dialog.querySelector('#appearance-reset').onclick=e=>update({...current,[e.currentTarget.dataset.kind]:'default'},true);
  if(trigger)trigger.onclick=()=>dialog.openPane('theme');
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
    if(location.pathname==='/projects'){
      const url=new URL(location.href);url.searchParams.delete('project');url.searchParams.delete('panel');history.replaceState(null,'',url);
    }
    if(location.pathname==='/papers') {
      const url=new URL(location.href);for(const key of ['paper','topic','note','clip'])url.searchParams.delete(key);history.replaceState(null,'',url);
    }
    const row=document.querySelector('#entry-list .selected') || document.querySelector('#entry-list .library-row');
    row?.focus({preventScroll:true});
  };
  detail.prepend(back);
  if(scroll && (matchMedia('(max-width:1100px)').matches || scroll.classList.contains('paper-library')))scroll.scrollTop=0;
}
