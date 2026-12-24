import {escape as esc,safeUrl} from './markdown.mjs';
import {selectedQuote} from './quote.mjs';
import {glossaryLookup,hoverTermAt,isGlossaryTerm} from './term-glossary.mjs';

const wordSegmenter=typeof Intl.Segmenter==='function' ? new Intl.Segmenter('zh',{granularity:'word'}) : null;

export function explainable(text){
  if(typeof text!=='string')return false;
  const term=text.trim();
  // Auto-explain a compact term, not an arbitrary selection that fits the API.
  if(!term||term.length>48||!/[\p{L}]/u.test(term))return false;
  if(!/^[\p{L}\p{N}\p{M} _+/#().（）-]+$/u.test(term)||term.endsWith('.'))return false;
  if((term.match(/\p{Script=Han}/gu)||[]).length>12)return false;
  if(isGlossaryTerm(term))return true;
  if(/^[A-Za-z][A-Za-z0-9_+/#.-]*$/.test(term))return true;
  // A sentence may be very short and have no punctuation. Require one lexical word;
  // only the reviewed glossary can opt a compound term into auto-explanation.
  if(!wordSegmenter)return false;
  const words=[...wordSegmenter.segment(term)].filter(part=>part.isWordLike);
  return words.length===1&&words[0].segment===term;
}
export function matchesExplanation(value,target){
  return value?.item===target.item&&Number(value.message_id)===target.messageId
    &&value.term===target.text.trim().replace(/\s+/gu,' ');
}
export function explanationHTML(value){
  const url=safeUrl(value.source_url),full=value.full_name?`<p class="term-full-name">${esc(value.full_name)}</p>`:'';
  return `${full}${value.chinese_name?`<p class="term-chinese-name">${esc(value.chinese_name)}</p>`:''}${value.explanation?`<p class="term-definition">${esc(value.explanation)}</p>`:''}${value.example?`<div class="term-example"><span>举个例子</span><p>${esc(value.example)}</p></div>`:''}${value.caveat?`<p class="term-caveat">${esc(value.caveat)}</p>`:''}${url?`<a class="term-source" href="${esc(url)}" target="_blank" rel="noopener noreferrer" title="查看释义来源">来源 ↗</a>`:''}`;
}
export function initializeTermHelp({api,getContext,quote,record}){
  const toolbar=document.querySelector('#selection-tools'),quoteButton=document.querySelector('#quote-selection');
  const saveButton=document.querySelector('#save-selection');
  const card=document.createElement('section');card.id='term-help';card.className='term-help';card.hidden=true;card.tabIndex=-1;card.setAttribute('role','dialog');card.setAttribute('aria-modal','false');card.setAttribute('aria-labelledby','term-help-title');
  card.innerHTML='<header><h3 id="term-help-title"></h3><div class="term-card-actions"><button type="button" class="term-quote" aria-label="引用这个词">引用</button><button type="button" class="term-quote term-record">记到笔记</button><button type="button" class="term-close" aria-label="关闭词语解释"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="m4 4 8 8M4 12l8-8"/></svg></button></div></header><div class="term-help-body" aria-live="polite"></div>';
  document.body.append(card);
  const body=card.querySelector('.term-help-body'),cache=new Map(),failures=new Map();
  let selected=null,opened=null,job=null,poll=null,epoch=0,frame=null,currentItem='',request=null,dwell=null,leave=null,dragging=false,candidate=null,lastJob=null,shown='',dismissedSelection='';
  const context=()=>getContext();
  const cacheKey=v=>JSON.stringify([v.item,v.messageId,v.signature,v.context_hint,v.text.toLowerCase(),v.configuration]);
  function cached(v){const key=cacheKey(v),hit=cache.get(key);if(hit&&performance.now()-hit.time<1800000)return hit.result;cache.delete(key);return null;}
  function remember(v,result){const key=cacheKey(v);cache.delete(key);cache.set(key,{result,time:performance.now()});while(cache.size>32)cache.delete(cache.keys().next().value);}
  const same=(a,b)=>a&&b&&a.messageId===b.messageId&&a.item===b.item&&a.text===b.text&&a.context_hint===b.context_hint;
  function position(element,rect){
    element.style.left='12px';element.style.top='12px';
    const bounds=element.getBoundingClientRect(),width=window.innerWidth,height=window.innerHeight,below=rect.bottom+8,above=rect.top-bounds.height-8;
    element.style.left=Math.max(12,Math.min(rect.left,width-bounds.width-12))+'px';
    element.style.top=Math.max(12,Math.min(below+bounds.height<=height-12?below:above>=12?above:12,height-bounds.height-12))+'px';
  }
  function cancelRemote(value){if(value&&['queued','running'].includes(value.status))api('/api/term-explanation-cancel',{item:value.item,id:value.id}).catch(()=>{});}
  function hideToolbar(){toolbar.hidden=true;selected=null;}
  function close(){
    epoch++;clearTimeout(poll);clearTimeout(leave);clearTimeout(dwell);poll=leave=dwell=null;
    if(job&&['queued','running'].includes(job.status)){lastJob=job.id;cancelRemote(job);}
    job=null;opened=null;candidate=null;request=null;card.hidden=true;shown='';
  }
  function clear(){hideToolbar();close();}
  function packet(answer,node,text,rect,trigger){
    const messageId=Number(answer.closest('[data-message]')?.dataset.message),message=context().messages?.find(m=>Number(m.id)===messageId),para=node.closest('p,li,td,th,h1,h2,h3,h4,pre,blockquote');
    const active=context().activeRun,streaming=active&&['queued','running','cancelling'].includes(active.status)&&Number(active.continue_message_id)===messageId;
    return {text,messageId:Number.isSafeInteger(messageId)&&messageId>0&&message&&!streaming?messageId:null,item:context().itemId,
      configuration:JSON.stringify(context().configuration),context_hint:(para?.textContent||'').slice(0,1800),rect:{left:rect.left,top:rect.top,bottom:rect.bottom},trigger,
      uiOnly:Boolean(node.closest('.response-notice,.response-wait')),
      signature:message?JSON.stringify([message.content,message.kind,message.metadata?.partial_answer]):''};
  }
  function visible(rect){const area=document.querySelector('#scroll-area')?.getBoundingClientRect();return (rect.width||rect.height)&&rect.bottom>=0&&rect.top<=innerHeight&&(!area||rect.bottom>=area.top&&rect.top<=area.bottom);}
  function selectionData(){
    const selection=window.getSelection();if(!selection||!selection.rangeCount||selection.isCollapsed)return null;
    const range=selection.getRangeAt(0),node=range.startContainer.nodeType===Node.ELEMENT_NODE?range.startContainer:range.startContainer.parentElement,answer=node?.closest('.message-assistant .answer');
    if(!answer||!answer.contains(range.endContainer)||!answer.isConnected||document.querySelector('dialog[open]'))return null;
    const text=selection.toString().trim(),rect=range.getBoundingClientRect();
    return text&&visible(rect)?{...packet(answer,node,text,rect,'selection'),range:range.cloneRange()}:null;
  }
  function hoverData(event){
    if(event.pointerType==='touch'||document.querySelector('dialog[open]'))return null;
    const node=event.target.closest?.('.message-assistant .answer');if(!node||event.target.closest('a,button,pre,.diagram-card'))return null;
    const range=document.caretRangeFromPoint?.(event.clientX,event.clientY);
    if(!range||range.startContainer.nodeType!==Node.TEXT_NODE||!node.contains(range.startContainer))return null;
    const match=hoverTermAt(range.startContainer.textContent,range.startOffset);if(!match)return null;
    const mark=document.createRange();mark.setStart(range.startContainer,match.start);mark.setEnd(range.startContainer,match.end);
    const rect=[...mark.getClientRects()].find(r=>event.clientX>=r.left-1&&event.clientX<=r.right+1&&event.clientY>=r.top-1&&event.clientY<=r.bottom+1);
    return rect&&visible(rect)?packet(node,range.startContainer.parentElement,match.text,rect,'hover'):null;
  }
  function render(html){if(shown!==html){body.innerHTML=html;shown=html;}if(opened)position(card,opened.rect);}
  function loading(){render('<p class="term-loading" role="status"><span aria-hidden="true"></span>正在解释…</p>');}
  function error(message){render(`<p class="term-error" role="alert">${esc(message)}</p><button type="button" class="term-retry">重试</button>`);}
  async function receive(value,mine,target){
    if(mine!==epoch){cancelRemote(value);return;}
    if(!matchesExplanation(value,target)){
      if(value?.item===target.item)cancelRemote(value);
      const message='这条解释没有对应当前选词，请重试。';
      failures.set(cacheKey(target),{time:performance.now(),message});
      request=null;job=null;error(message);return;
    }
    job=value;
    if(value.status==='completed'){remember(target,value.result);render(explanationHTML(value.result));return;}
    if(['error','cancelled'].includes(value.status)){failures.set(cacheKey(target),{time:performance.now(),message:value.error||'解释未完成，可以重试。'});error(value.error||'解释未完成，可以重试。');return;}
    if(value.partial&&Object.values(value.partial).some(Boolean))render(explanationHTML(value.partial)+'<span class="term-streaming" role="status">正在补充…</span>');
    poll=setTimeout(async()=>{
      try{await receive(await api('/api/term-explanation?item='+encodeURIComponent(value.item)+'&id='+encodeURIComponent(value.id)),mine,target);}
      catch(e){if(mine===epoch){failures.set(cacheKey(target),{time:performance.now(),message:e.message});error(e.message);}}
    },150);
  }
  async function run(){
    const mine=++epoch,target=opened;clearTimeout(poll);job=null;loading();
    request=request||{item:target.item,message_id:target.messageId,selection:target.text,context_hint:target.context_hint,key:crypto.randomUUID(),supersedes:lastJob};lastJob=null;
    try{await receive(await api('/api/term-explanation',request),mine,target);}
    catch(e){if(mine===epoch){failures.set(cacheKey(target),{time:performance.now(),message:e.message});error(e.message);}}
  }
  function open(value){
    if(!value?.messageId||!explainable(value.text))return;
    if(same(opened,value)){clearTimeout(leave);return;}
    close();opened=value;hideToolbar();card.querySelector('h3').textContent=value.text;card.hidden=false;
    card.querySelector('.term-record').hidden=value.uiOnly;
    // Hover never moves keyboard focus or changes the user's selection/draft.
    const local=cached(value)||glossaryLookup(value.text,value.context_hint);
    if(local){remember(value,local);render(explanationHTML(local));return;}
    const failed=failures.get(cacheKey(value));if(failed&&performance.now()-failed.time<15000){error(failed.message);return;}
    run();
  }
  function updateSelection(){
    frame=null;
    const value=selectionData();
    if(!value){
      hideToolbar();
      if(candidate?.trigger==='selection'){clearTimeout(dwell);candidate=null;}
      return;
    }
    if(dragging){hideToolbar();return;}
    if(same(opened,value))return;
    if(opened)close();
    selected=value;
    // Quoting is available immediately, including while auto-explanation waits.
    saveButton.hidden=!value.messageId||Boolean(value.uiOnly);
    toolbar.querySelector('.selection-divider').hidden=saveButton.hidden;
    toolbar.hidden=false;
    position(toolbar,value.rect);
    if(cacheKey(value)===dismissedSelection)return;
    if(value.messageId&&explainable(value.text)){
      clearTimeout(dwell);candidate=value;
      dwell=setTimeout(()=>{if(same(candidate,value))open(value);},120);
    }
  }
  function selectionChanged(){if(frame===null)frame=requestAnimationFrame(updateSelection);}
  document.addEventListener('pointermove',event=>{
    if(dragging||card.contains(event.target)||toolbar.contains(event.target)||opened?.trigger==='selection')return;
    // A deliberate text selection owns the interaction until it is cleared.
    if(selectionData())return;
    const value=hoverData(event);
    if(value&&value.messageId){
      clearTimeout(leave);leave=null;if(same(opened,value)||same(candidate,value))return;
      clearTimeout(dwell);candidate=value;dwell=setTimeout(()=>{if(same(candidate,value))open(value);},glossaryLookup(value.text,value.context_hint)||cached(value)?220:400);
    }else{clearTimeout(dwell);candidate=null;if(opened?.trigger==='hover'&&leave===null)leave=setTimeout(close,280);}
  });
  card.addEventListener('pointerenter',()=>{clearTimeout(leave);leave=null;clearTimeout(dwell);});
  card.addEventListener('pointerleave',()=>{if(opened?.trigger==='hover'){clearTimeout(leave);leave=setTimeout(close,280);}});
  document.addEventListener('pointerdown',e=>{if(!toolbar.contains(e.target)&&!card.contains(e.target)){dragging=true;dismissedSelection='';hideToolbar();close();}});
  document.addEventListener('pointerup',()=>{dragging=false;selectionChanged();});
  document.addEventListener('pointercancel',()=>{dragging=false;selectionChanged();});
  toolbar.addEventListener('pointerdown',e=>{if(e.target.closest('button'))e.preventDefault();});
  card.addEventListener('pointerdown',e=>{if(e.target.closest('button'))e.preventDefault();});
  function quoteTarget(value){
    if(!value?.text)return;
    const text=value.range ? selectedQuote(value.range,value.text) : value.text;
    clear();
    window.getSelection()?.removeAllRanges();
    quote(text);
  }
  quoteButton.addEventListener('click',()=>quoteTarget(selected));
  card.querySelector('.term-quote').addEventListener('click',()=>quoteTarget(opened));
  function recordTarget(value){
    if(!value?.messageId||value.uiOnly)return;
    clear();
    window.getSelection()?.removeAllRanges();
    record({item:value.item,message_id:value.messageId,selection:value.text});
  }
  saveButton.addEventListener('click',()=>recordTarget(selected));
  card.querySelector('.term-record').addEventListener('click',()=>recordTarget(opened));
  function dismiss(restoreQuote=true){
    const value=selectionData();
    dismissedSelection=value?cacheKey(value):'';
    clear();
    if(value&&restoreQuote)selectionChanged();
  }
  card.querySelector('.term-close').addEventListener('click',()=>dismiss());
  body.addEventListener('click',e=>{if(e.target.closest('.term-retry')&&opened){failures.delete(cacheKey(opened));if(job?.status==='error'||job?.status==='cancelled')request=null;run();}});
  document.addEventListener('selectionchange',selectionChanged);
  document.addEventListener('keydown',e=>{if(e.key==='Escape')dismiss(false);});
  document.addEventListener('scroll',e=>{if(!card.contains(e.target))clear();},true);
  window.addEventListener('resize',()=>{hideToolbar();if(opened&&!card.hidden)position(card,opened.rect);});
  function update(){
    const value=context();if(currentItem!==value.itemId){currentItem=value.itemId;clear();cache.clear();failures.clear();}
    if(opened){const message=value.messages?.find(m=>Number(m.id)===opened.messageId);if(!message||JSON.stringify([message.content,message.kind,message.metadata?.partial_answer])!==opened.signature||JSON.stringify(value.configuration)!==opened.configuration)clear();}
  }
  update();return {clear,update};
}
