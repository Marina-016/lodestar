import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const bootstrap=readFileSync(new URL('../lodestar/web/static/appearance.js',import.meta.url),'utf8');
test('the blocking head script restores sidebar width before page modules run',()=>{
  for(const collapsed of [true,false]) {
    const classes=new Set(),properties=new Map();
    const context={localStorage:{getItem:key=>key==='lodestar-sidebar-collapsed'?String(collapsed):null},document:{documentElement:{dataset:{},style:{setProperty:(key,value)=>properties.set(key,value)},classList:{toggle:(key,on)=>on?classes.add(key):classes.delete(key)}}}};
    vm.runInNewContext(bootstrap,context);
    assert.equal(classes.has('sidebar-collapsed'),collapsed);
    assert.ok(properties.has('--nav-active-bg'));
  }
});
test('unavailable browser preference storage still permits a normal first paint',()=>{
  const context={localStorage:{getItem(){throw Error('storage disabled');}},document:{documentElement:{dataset:{},style:{setProperty(){}},classList:{toggle(){}}}}};
  assert.doesNotThrow(()=>vm.runInNewContext(bootstrap,context));
});

test('theme is restored on first paint, with system and invalid value fallbacks',()=>{
  for(const [value,dark,expected] of [['system',true,'dark'],['system',false,'light'],['dark',false,'dark'],['other',true,'light']]){
    const root={dataset:{},style:{setProperty(){}},classList:{toggle(){}}};
    const context={document:{documentElement:root},localStorage:{getItem:k=>k==='lodestar-theme'?value:null},
      matchMedia:()=>({matches:dark,addEventListener(){}})};
    vm.runInNewContext(bootstrap,context);
    assert.equal(root.dataset.theme,expected);
  }
});

test('mobile navigation confines focus, restores it on close, and releases the page on resize', () => {
  const source = readFileSync(new URL('../lodestar/web/static/navigation.mjs', import.meta.url), 'utf8');
  const handlers = {}, classes = new Set();
  const doc = {activeElement: null, querySelector: key => elements[key], addEventListener: (key, fn) => handlers[key] = fn};
  const button = () => ({getClientRects: () => [1], setAttribute(key, value) { this[key] = value; },
    focus() { doc.activeElement = this; }});
  const home = button(), last = button(), menu = button(), main = {}, backdrop = {};
  const sidebar = {querySelector: () => home, querySelectorAll: () => [home, last], classList: {
    contains: key => classes.has(key), toggle: (key, open) => open ? classes.add(key) : classes.delete(key),
  }};
  const elements = {'#sidebar': sidebar, '#menu': menu, '#main': main, '#nav-backdrop': backdrop};
  const context = {document: doc, innerWidth: 480, window: {addEventListener: (key, fn) => handlers[key] = fn}};
  vm.runInNewContext(source.slice(source.indexOf('export function trapFocus'), source.indexOf('export function initializeAppearance')).replaceAll('export function', 'function'), context);
  context.initializeMobileNavigation();
  menu.onclick();
  assert.equal(main.inert, true);
  assert.equal(menu['aria-expanded'], 'true');
  assert.equal(doc.activeElement, home);
  handlers.keydown({key: 'Tab', shiftKey: true, preventDefault() {}});
  assert.equal(doc.activeElement, last);
  handlers.keydown({key: 'Escape'});
  assert.equal(doc.activeElement, menu);
  assert.equal(backdrop.hidden, true);
  menu.onclick();
  context.innerWidth = 900;
  handlers.resize();
  assert.equal(main.inert, false);
  assert.equal(menu['aria-expanded'], 'false');
});

test('narrow details and standalone paper pages restore the list position',()=>{
 for(const standalone of [false,true]){
  const source=readFileSync(new URL('../lodestar/web/static/navigation.mjs',import.meta.url),'utf8');
  const classes=new Set(standalone?['paper-library']:[]),buttons=[];
  const scroll={scrollTop:4380,classList:{add:v=>classes.add(v),remove:v=>classes.delete(v),contains:v=>classes.has(v)}};
  let focused=false,returned='';
  const row={focus:()=>{focused=true;}};
  const detail={closest:()=>scroll,querySelector:()=>buttons[0],prepend:b=>buttons.unshift(b)};
  const context={WeakMap,URL,location:{pathname:'/papers',href:'http://localhost/papers?paper=84&item=main'},
    history:{replaceState:(a,b,url)=>{returned=String(url);}},matchMedia:()=>({matches:!standalone}),
    document:{querySelector:s=>s==='#entry-detail'?detail:s==='.library-scroll'?scroll:row,
      createElement:()=>({remove(){buttons.splice(buttons.indexOf(this),1);}})}};
  vm.runInNewContext(source.slice(source.indexOf('const detailScrollPositions=')).replaceAll('export function','function'),context);
  context.revealDetail();
  assert.equal(classes.has('detail-visible'),true);assert.equal(scroll.scrollTop,0);
  scroll.scrollTop=700;context.revealDetail();
  assert.equal(buttons.length,1);
  buttons[0].onclick({stopPropagation(){}});
  assert.equal(classes.has('detail-visible'),false);assert.equal(scroll.scrollTop,4380);
  assert.equal(focused,true);assert.equal(returned,'http://localhost/papers?item=main');
 }
});

import {settingsItem} from '../lodestar/web/static/workspace.mjs';
test('model settings prefer the page task and use the last task as a fallback',()=>{
  assert.equal(settingsItem('?item=research','stale'),'research');
  assert.equal(settingsItem('?project=2','saved'),'saved');
  assert.equal(settingsItem('',null),'main');
});
test('saved dark accent and motion are restored before page paint',()=>{
  const dataset={}, colors=new Map();
  const store={'lodestar-theme':'dark','lodestar-motion':'reduced',
    'lodestar-appearance':JSON.stringify({accent:'#123456',bubble:'#253950'})};
  const context={localStorage:{getItem:key=>store[key]},document:{documentElement:{dataset,
    style:{setProperty:(k,v)=>colors.set(k,v)},classList:{toggle(){}}}}};
  vm.runInNewContext(bootstrap,context);
  assert.equal(dataset.motion,'reduced');
  assert.equal(colors.get('--custom-dark-bubble'),'#253950');
  assert.ok(context.LodestarAppearance.contrastRatio(colors.get('--custom-dark-accent'),'#33333e')>=4.5);
});
