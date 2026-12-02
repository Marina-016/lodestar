const LABELS={checking:'检测中',healthy:'正常',stale:'待更新',unknown:'未检查',mock:'离线',verification:'需验证',
  timeout:'上次超时',connection:'连接失败',rate_limited:'限流',unavailable:'暂不可用',error:'响应异常',can_retry:'可重试'};
const SIMPLE={checking:'检查中',healthy:'正常',stale:'待检查',unknown:'待检查',mock:'离线',
  cooldown:'稍后重试',rate_limited:'稍后重试',can_retry:'可重试'};
const SIMPLE_HINT={healthy:'可以搜索论文。',checking:'正在检查论文检索是否可用。',mock:'当前处于离线模式。',
  cooldown:'现在访问较忙，请稍后再查。',rate_limited:'现在访问较忙，请稍后再查。',
  can_retry:'可以重新检查。',stale:'可以检查当前状态。',unknown:'可以检查当前状态。'};

export function statusView(value,now=Date.now()/1000){
  let state=value.state,label=LABELS[state]||LABELS.unknown;
  if(state==='cooldown'){
    const seconds=Math.max(0,Math.ceil((value.retry_at||0)-now));
    label=seconds?`冷却 ${seconds}s`:'可重试';state=seconds?'cooldown':'can_retry';
  }
  if(state==='healthy'&&value.observed_at&&now-value.observed_at>900){state='stale';label=LABELS.stale;}
  const tone=state==='healthy'?'ok':['checking','unknown','stale','mock'].includes(state)?'neutral':'warning';
  return {state,label,tone};
}

function element(tag,className,text){
  const node=document.createElement(tag);if(className)node.className=className;
  if(text!==undefined)node.textContent=text;return node;
}
function observedTime(value){
  return value?new Date(value*1000).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false}):'尚无记录';
}
function arxivValues(data){
  const value=Array.isArray(data.providers)?data.providers.find(p=>p?.id==='arxiv'):null;
  if(!value)throw Error('invalid arXiv status');
  return [{...value,name:'arXiv'}];
}

function probeRequest(signal){
  const token=document.querySelector('meta[name="lodestar-token"]')?.content;
  if(!token)return;
  return fetch('/api/retrieval-probe',{method:'POST',headers:{'Content-Type':'application/json','X-Lodestar-Token':token},body:'{}',signal});
}

export function initializeRetrievalStatus({visible=false,showDetails=false}={}){
  if(!visible&&!showDetails){
    function check(){if(!document.hidden)probeRequest()?.catch(()=>{});}
    document.addEventListener('visibilitychange',check);
    window.addEventListener('pageshow',event=>{if(event.persisted)check();});
    check();
    return;
  }
  const header=document.querySelector('.topbar');
  if(!header||document.querySelector('#retrieval-status'))return;
  const button=element('button','retrieval-status-button');button.id='retrieval-status';button.type='button';
  button.setAttribute('popovertarget','retrieval-status-detail');button.setAttribute('aria-controls','retrieval-status-detail');button.setAttribute('aria-expanded','false');
  const panel=element('section','retrieval-status-popover');panel.id='retrieval-status-detail';
  panel.setAttribute('popover','auto');panel.setAttribute('aria-label','检索状态详情');
  const heading=element('div','retrieval-status-heading'),refresh=element('button','subtle',showDetails?'更新记录':'检查状态');refresh.type='button';
  heading.append(element('h2','',showDetails?'检索状态':'arXiv 检索'),refresh);
  const body=element('div','retrieval-status-body');
  panel.append(heading,body);
  if(showDetails)panel.append(element('p','retrieval-status-footnote','打开时自动检测 arXiv。'));
  header.insertBefore(button,header.querySelector('.header-actions')||header.lastElementChild);document.body.append(panel);
  let values=[{id:'arxiv',name:'arXiv',state:'unknown',detail:'正在读取本地记录'}];
  let timer,tick,pending,probePending,disposed=false;
  function render(){
    const now=Date.now()/1000,names=[];
    button.replaceChildren(...values.map(value=>{
      const view=statusView(value,now),chip=element('span','retrieval-status-chip');chip.dataset.tone=view.tone;
      const dot=element('i','retrieval-status-dot');dot.setAttribute('aria-hidden','true');
      const label=showDetails?view.label:SIMPLE[view.state]||'暂不可用';
      chip.append(dot,element('span','',value.name),element('b','',label));names.push(`${value.name} ${label}`);return chip;
    }));
    button.setAttribute('aria-label','检索状态：'+names.join('；'));button.title=names.join(' · ');
    body.replaceChildren(...values.map(value=>{
      const view=statusView(value,now),row=element('section','retrieval-status-provider'),title=element('div','retrieval-status-row');
      if(!showDetails){
        row.append(element('p','',SIMPLE_HINT[view.state]||'暂时连不上 arXiv，可以稍后再查。'));
        if(value.observed_at&&view.state!=='mock')row.append(element('small','',`上次检查 ${observedTime(value.observed_at)}`));
        return row;
      }
      const label=element('span','retrieval-status-value',view.label);label.dataset.tone=view.tone;
      title.append(element('h3','',value.name),label);row.append(title,element('p','',value.detail||'尚无实际请求记录'));
      row.append(element('small','',`记录于 ${observedTime(value.observed_at)}`+(value.elapsed_ms?` · 耗时 ${(value.elapsed_ms/1000).toFixed(1)} 秒`:'')));
      if(value.stats){const s=value.stats;row.append(element('small','retrieval-status-stats',`近 ${s.requests} 次：成功 ${s.successes} · 429 限流 ${s.rate_limited} · 未收到响应 ${s.no_response}`));}
      if(view.state==='can_retry')row.append(element('small','','冷却已结束，是否恢复仍需下一次实际请求确认。'));
      return row;
    }));
  }
  function position(){
    const rect=button.getBoundingClientRect(),width=Math.min(340,innerWidth-24);
    panel.style.width=width+'px';panel.style.left=Math.max(12,Math.min(rect.right-width,innerWidth-width-12))+'px';
    panel.style.top=(rect.bottom+9)+'px';
  }
  function schedule(){clearTimeout(timer);if(!disposed&&!document.hidden)timer=setTimeout(update,values.some(p=>p.state==='checking')?1000:15000);}
  async function probe(){
    if(disposed||document.hidden||probePending)return;
    const controller=new AbortController(),request=probeRequest(controller.signal);
    if(!request)return;
    probePending=controller;
    try{
      const response=await request;
      if(!response.ok)throw Error('probe unavailable');
      const data=await response.json();
      if(!disposed){values=arxivValues(data);render();}
    }catch(error){/* Keep the last observation; local polling remains available. */}
    finally{probePending=null;schedule();}
  }
  async function update(){
    if(disposed||document.hidden||pending)return;
    const controller=new AbortController();pending=controller;refresh.disabled=true;
    try{
      const response=await fetch('/api/retrieval-status',{signal:controller.signal});if(!response.ok)throw Error('status unavailable');
      const data=await response.json();
      values=arxivValues(data);
    }catch(error){if(error.name!=='AbortError')values=values.map(p=>({...p,state:'unknown',retry_at:null,detail:'本地状态暂不可读，稍后自动更新'}));}
    finally{pending=null;refresh.disabled=false;if(!disposed)render();schedule();}
  }
  panel.addEventListener('beforetoggle',event=>{if(event.newState==='open')position();});
  panel.addEventListener('toggle',event=>{button.setAttribute('aria-expanded',String(event.newState==='open'));});
  refresh.onclick=showDetails?update:()=>update().then(probe);
  document.addEventListener('visibilitychange',()=>{clearTimeout(timer);if(!document.hidden)update().then(probe);});
  window.addEventListener('resize',()=>{if(panel.matches(':popover-open'))position();});
  window.addEventListener('pagehide',()=>{disposed=true;clearTimeout(timer);clearInterval(tick);pending?.abort();probePending?.abort();});
  function startTick(){clearInterval(tick);if(showDetails)tick=setInterval(()=>{if(!document.hidden&&values.some(p=>p.state==='cooldown'))render();},1000);}
  window.addEventListener('pageshow',event=>{if(event.persisted){disposed=false;startTick();update().then(probe);}});
  startTick();
  render();update().then(probe);
}
