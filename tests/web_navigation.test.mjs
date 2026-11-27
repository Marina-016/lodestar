import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const bootstrap=readFileSync(new URL('../lodestar/web/static/appearance.js',import.meta.url),'utf8');
test('the blocking head script restores sidebar width before page modules run',()=>{
  for(const collapsed of [true,false]) {
    const classes=new Set(),properties=new Map();
    const context={localStorage:{getItem:key=>key==='lodestar-sidebar-collapsed'?String(collapsed):null},document:{documentElement:{style:{setProperty:(key,value)=>properties.set(key,value)},classList:{toggle:(key,on)=>on?classes.add(key):classes.delete(key)}}}};
    vm.runInNewContext(bootstrap,context);
    assert.equal(classes.has('sidebar-collapsed'),collapsed);
    assert.ok(properties.has('--nav-active-bg'));
  }
});
test('unavailable browser preference storage still permits a normal first paint',()=>{
  const context={localStorage:{getItem(){throw Error('storage disabled');}},document:{documentElement:{style:{setProperty(){}},classList:{toggle(){}}}}};
  assert.doesNotThrow(()=>vm.runInNewContext(bootstrap,context));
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
