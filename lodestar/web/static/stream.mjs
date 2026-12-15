// Spread network batches across frames, with bounded catch-up and one render per
// frame. Array.from keeps emoji/surrogate pairs intact.
export function streamDisplay(render, {schedule = requestAnimationFrame, cancel = cancelAnimationFrame,
  interval=()=>28} = {}) {
  let target=[], latestText='', shown=0, frame=null, last=-Infinity, paused=false, stopped=false;
  let repaint=false, settled, draining, drainStep=0, visible='';
  function pending() { return repaint || shown < target.length; }
  function queue() {
    if (!stopped && !paused && frame === null && pending()) frame=schedule(tick);
  }
  function settle() {
    const finish=settled;
    settled=undefined;
    draining=undefined;
    finish?.();
  }
  function clearFrame() {
    if (frame !== null) cancel(frame);
    frame=null;
  }
  function tick(now) {
    frame = null;
    if (stopped || paused) return;
    if (now - last >= interval()) {
      const waiting=target.length-shown;
      const step=settled ? drainStep : Math.max(1,Math.ceil(waiting/65));
      const previous=shown;
      shown=Math.min(target.length,shown+step);
      visible=(repaint?'':visible)+target.slice(repaint?0:previous,shown).join('');
      repaint=false;
      render(visible);
      last = now;
    }
    if (pending()) queue();
    else settle();
  }
  return {
    update(text) {
      if(stopped || text===latestText) return;
      const append=text.startsWith(latestText) && !/[\uD800-\uDBFF]$/.test(latestText);
      repaint ||= !append && shown>0;
      if(append){
        for(const point of text.slice(latestText.length))target.push(point);
      }else target=Array.from(text);
      latestText=text;
      shown=Math.min(shown,target.length);
      queue();
    },
    pause() {
      paused=true;
      clearFrame();
      settle();
    },
    resume() {
      if(stopped || !paused) return;
      paused=false;
      queue();
    },
    drain() {
      if(stopped || paused || !pending()) return Promise.resolve();
      return draining ??= new Promise(resolve => {
        // Bound end-of-response catch-up even when a provider batches a whole paper.
        drainStep=Math.max(4,Math.ceil((target.length-shown)/36));
        settled=resolve;
        queue();
      });
    },
    stop() {
      stopped = true;
      clearFrame();
      settle();
    },
  };
}

// Following is user intent, not proximity to a growing reply. Never consume the
// native wheel/touch events; release following before the browser scrolls.
export function scrollFollower(area, {onChange=()=>{}, schedule=requestAnimationFrame,
  cancel=cancelAnimationFrame, bottomTolerance=3, smooth=false}={}) {
  let following=true, frame=null, lastTop=area.scrollTop, away=false, touchY=null, lastTarget=-1;
  const atBottom=()=>area.scrollHeight-area.scrollTop-area.clientHeight<=bottomTolerance;
  const notify=()=>onChange(following);
  function pause() {
    following=false;
    away ||= !atBottom();
    if(smooth && lastTarget!==-1) {
      area.scrollTo({top:area.scrollTop,behavior:'instant'});
      lastTarget=-1;
    }
    if(frame!==null) cancel(frame);
    frame=null;notify();
  }
  function writeBottom() {
    if(smooth) {
      const target=Math.max(0,area.scrollHeight-area.clientHeight);
      if(target!==lastTarget && !atBottom()) {
        area.scrollTo({top:target,behavior:'smooth'});
        lastTarget=target;
      }
    } else area.scrollTop=area.scrollHeight;
    lastTop=area.scrollTop;away=false;notify();
  }
  function follow() {
    if(!following || frame!==null) return;
    frame=schedule(()=>{frame=null;if(following) writeBottom();});
  }
  function latest() {
    following=true;
    lastTarget=-1;
    if(frame!==null) cancel(frame);
    frame=null;writeBottom();
  }
  function scroll() {
    const top=area.scrollTop;
    // Collapsing a waiting/error card can clamp scrollTop while still at the
    // bottom. That layout change is not an upward reading gesture.
    if(top<lastTop-1 && !atBottom()) pause();
    if(!atBottom()) away=true;
    else if(away && top>=lastTop && touchY===null) {following=true;away=false;}
    lastTop=top;notify();
  }
  function wheel(event) {
    if(event.deltaY<0) pause();
    else if(event.deltaY>0 && atBottom()) {following=true;notify();}
  }
  function touchStart(event) {touchY=event.touches?.[0]?.clientY ?? null;}
  function touchMove(event) {
    const y=event.touches?.[0]?.clientY;
    if(y!==undefined && touchY!==null && Math.abs(y-touchY)>1) pause();
    touchY=y ?? touchY;
  }
  function touchEnd() {touchY=null;scroll();}
  function key(event) {
    const target=event.target;
    if(target?.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target?.tagName || '')) return;
    if(['ArrowUp','PageUp','Home'].includes(event.key) || (event.key===' ' && event.shiftKey)) pause();
    else if(['End','PageDown','ArrowDown'].includes(event.key) && atBottom()) {following=true;notify();}
  }
  function pointer(event) {
    if(event.pointerType==='touch') return;
    const rect=area.getBoundingClientRect();
    if(event.clientX>=rect.right-18 || event.clientX<=rect.left+18) pause();
  }
  const events={scroll,wheel,touchstart:touchStart,touchmove:touchMove,touchend:touchEnd,touchcancel:touchEnd,pointerdown:pointer};
  for(const [name,handler] of Object.entries(events)) area.addEventListener(name,handler,{passive:true});
  return {get following(){return following;},atBottom,pause,follow,latest,key,
    destroy(){if(frame!==null) cancel(frame);for(const [name,handler] of Object.entries(events)) area.removeEventListener(name,handler);}};
}

// Reconcile safe renderer HTML in place: completed paragraphs, quotes and code
// stay mounted while only changed text/structure is patched. No scroll writes.
export function patchStream(root, html) {
  const template=root.ownerDocument.createElement('template');
  template.innerHTML=html;
  patchChildren(root,template.content);
}
function patchChildren(target, source) {
  let current=target.firstChild;
  for(const next of [...source.childNodes]) {
    if(!current) {target.appendChild(next);continue;}
    const after=current.nextSibling;
    if(current.isEqualNode(next)) {current=after;continue;}
    if(current.nodeType!==next.nodeType || current.nodeName!==next.nodeName) current.replaceWith(next);
    else if(current.nodeType===3 || current.nodeType===8) current.nodeValue=next.nodeValue;
    else {
      for(const attr of [...current.attributes]) if(!next.hasAttribute(attr.name)) current.removeAttribute(attr.name);
      for(const attr of [...next.attributes]) if(current.getAttribute(attr.name)!==attr.value) current.setAttribute(attr.name,attr.value);
      patchChildren(current,next);
    }
    current=after;
  }
  while(current) {const after=current.nextSibling;current.remove();current=after;}
}
