import {escape as esc} from './markdown.mjs';

const weekdays=['周日','周一','周二','周三','周四','周五','周六'];
const civil=day=>new Date(day+'T12:00:00Z');
export const localToday=()=>new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
export function shiftDay(day,offset){const date=civil(day);date.setUTCDate(date.getUTCDate()+offset);return date.toISOString().slice(0,10);}
export function weekDays(day){const weekday=civil(day).getUTCDay();const monday=shiftDay(day,-((weekday+6)%7));return Array.from({length:7},(_,index)=>shiftDay(monday,index));}
export function dateLabel(value,today){
  if(!value)return '日期未定';
  const day=value.slice(0,10),clock=value.length>10?value.slice(11,16):'';
  return (day===today?'今天':Number(day.slice(5,7))+'月'+Number(day.slice(8,10))+'日')+(clock?' '+clock:'');
}
export function onDay(entry,day){return !!entry.starts_at&&entry.starts_at.slice(0,10)<=day&&(entry.ends_at||entry.starts_at).slice(0,10)>=day;}
function timing(entry){
  if(entry.starts_at.length===10)return '时间未定';
  const start=entry.starts_at.slice(11,16);
  if(!entry.ends_at)return start;
  return start+'–'+(entry.ends_at.slice(0,10)===entry.starts_at.slice(0,10)?entry.ends_at.slice(11,16):dateLabel(entry.ends_at,''));
}
export function agendaRows(items,day){
  const shown=items.filter(entry=>entry.status!=='cancelled'&&entry.status!=='done'&&onDay(entry,day));
  if(!shown.length)return '<p class="agenda-empty">这天没有日程</p>';
  return shown.map(entry=>`<button type="button" class="agenda-event" data-agenda-edit="${esc(entry.id)}"><time>${esc(timing(entry))}</time><span><strong>${esc(entry.title)}</strong>${entry.note?`<small>${esc(entry.note)}</small>`:''}</span></button>`).join('');
}
export function widgetHTML(packet, expanded=true){
  const today=packet.today,current=packet.items.filter(entry=>onDay(entry,today));
  const next=packet.items.filter(entry=>entry.starts_at.slice(0,10)>today).slice(0,2);
  const label=Number(today.slice(5,7))+'月'+Number(today.slice(8,10))+'日 · '+weekdays[civil(today).getUTCDay()];
  return `<div class="agenda-widget-heading"><button type="button" class="agenda-widget-date" data-agenda-day="${today}" aria-label="查看今天的日程">${label}</button><button type="button" class="agenda-widget-toggle" data-agenda-toggle aria-label="${expanded?'收起日程便签':'展开日程便签'}" aria-expanded="${expanded}">${expanded?'⌃':'⌄'}</button><button type="button" class="agenda-widget-add" data-agenda-add aria-label="添加日程">＋</button></div>
    ${!expanded?`<button type="button" class="agenda-widget-summary" data-agenda-day="${!current.length&&next.length?next[0].starts_at.slice(0,10):today}">${current.length?'今天 '+current.length+' 项日程':next.length?esc(dateLabel(next[0].starts_at.slice(0,10),today))+' · '+esc(next[0].title):'今天没有日程'}</button>`:''}
    <div class="agenda-widget-body" ${expanded?'':'hidden'}><div class="agenda-widget-today">${current.length?current.slice(0,3).map(entry=>`<button type="button" data-agenda-view="${esc(entry.id)}"><time>${esc(timing(entry))}</time><span>${esc(entry.title)}</span></button>`).join(''):'<button type="button" data-agenda-day="'+today+'" class="agenda-widget-empty">今天没有日程</button>'}${current.length>3?`<button type="button" data-agenda-day="${today}" class="agenda-widget-more">还有 ${current.length-3} 项</button>`:''}</div>
    ${next.length?`<div class="agenda-widget-next">${next.map(entry=>`<button type="button" data-agenda-view="${esc(entry.id)}"><span>${esc(dateLabel(entry.starts_at.slice(0,10),today))} ${weekdays[civil(entry.starts_at.slice(0,10)).getUTCDay()]}</span><strong>${esc(entry.title)}</strong><small>${entry.days_until} 天后</small></button>`).join('')}</div>`:''}</div>`;
}

export function initializeAgenda({api,notify,getItemId,closeNavigation=()=>{},onContext=()=>{}}){
  const trigger=document.querySelector('#agenda-open');
  const widget=document.createElement('section');widget.className='agenda-widget';widget.setAttribute('aria-label','每日日程便签');widget.hidden=true;
  document.querySelector('#sidebar .sidebar-bottom').before(widget);
  const dialog=document.createElement('dialog');dialog.id='agenda-dialog';dialog.className='agenda-dialog';dialog.setAttribute('aria-labelledby','agenda-title');
  dialog.innerHTML='<header class="agenda-heading"><h2 id="agenda-title">日程</h2><button type="button" class="subtle" data-agenda-close aria-label="关闭日程">关闭</button></header><div class="agenda-alert" role="alert" hidden></div><div class="agenda-content"></div>';
  document.body.append(dialog);
  const panel=dialog.querySelector('.agenda-content'),alert=dialog.querySelector('.agenda-alert');
  let widgetExpanded=!matchMedia('(max-height:780px)').matches;
  try {const stored=localStorage.getItem('lodestar-agenda-expanded');if(stored!==null)widgetExpanded=stored==='true';}catch{}
  let packet=null,selected=localToday(),data=null,editing=null,saving=false,loading=false,epoch=0,contextEpoch=0;
  const today=()=>packet?.today||localToday();
  const fail=error=>{alert.textContent=error.message;alert.hidden=false;};
  function applyPacket(value){
    if(!value?.today||!Array.isArray(value.items))return;
    if(packet&&(value.version<packet.version||value.today<packet.today))return;
    const changed=!packet||packet.version!==value.version||packet.today!==value.today;
    const previous=packet?.today;packet=value;
    if(previous&&selected===previous)selected=value.today;
    widget.innerHTML=widgetHTML(packet,widgetExpanded);widget.hidden=false;onContext(packet);
    if(changed&&dialog.open&&!editing&&!saving&&!document.activeElement?.matches('input'))void load();
  }
  async function readContext(){
    const ticket=++contextEpoch;
    try{const value=await api('/api/agenda?context=1');if(ticket===contextEpoch)applyPacket(value);}
    catch(error){notify('日程便签暂未更新：'+error.message);}
  }
  function render(){
    const days=weekDays(selected);
    panel.innerHTML=`<div class="agenda-day-heading"><div><button type="button" class="subtle" data-agenda-prev aria-label="前一天">‹</button><label class="agenda-day-picker"><span class="sr-only">跳转日期</span><input type="date" id="agenda-day" value="${selected}" aria-label="跳转日期"></label><button type="button" class="subtle" data-agenda-next aria-label="后一天">›</button></div><button type="button" class="subtle" data-agenda-today ${selected===today()?'hidden':''}>今天</button><button type="button" class="primary" data-agenda-add>添加日程</button></div>
      <div class="agenda-week" role="group" aria-label="本周日期">${days.map(day=>`<button type="button" data-agenda-day="${day}" aria-pressed="${day===selected}" aria-label="${esc(dateLabel(day,''))} ${weekdays[civil(day).getUTCDay()]}"><span>${weekdays[civil(day).getUTCDay()]}</span><strong>${Number(day.slice(8,10))}</strong></button>`).join('')}</div>
      <div class="agenda-day-events" aria-busy="${loading}">${loading?'<p class="agenda-empty">正在读取日程…</p>':agendaRows(data?.items||[],selected)}</div>
      ${data?.truncated?'<p class="agenda-caption">这一周的日程较多，当前显示前 100 条。</p>':''}`;
  }
  async function load(){
    const ticket=++epoch,days=weekDays(selected);loading=true;render();
    try{
      const result=await api('/api/agenda?from='+days[0]+'&to='+days[6]);
      if(ticket!==epoch||editing||!dialog.open)return;
      data=result;loading=false;render();
    }catch(error){if(ticket===epoch){loading=false;render();fail(error);}}
  }
  async function open(day=today(),add=false){
    closeNavigation();selected=day;editing=null;alert.hidden=true;
    if(!dialog.open)dialog.showModal();
    if(add)edit();else await load();
  }
  function edit(entry=null){
    ++epoch;editing=entry||{};alert.hidden=true;
    const date=entry?.starts_at?.slice(0,10)||selected,start=entry?.starts_at?.slice(11,16)||'';
    panel.innerHTML=`<form id="agenda-form"><h3>${entry?'编辑日程':'添加日程'}</h3><label for="agenda-entry-title">什么事</label><input id="agenda-entry-title" name="title" value="${esc(entry?.title||'')}" maxlength="200" placeholder="例如：答辩、组会、出差" required>
      <div class="agenda-dates"><div><label for="agenda-date">日期</label><input id="agenda-date" name="date" type="date" value="${date}" required></div><div><label for="agenda-time">时间（可选）</label><input id="agenda-time" name="time" type="time" value="${start}"></div></div>
      <details class="agenda-extra" ${entry?.ends_at||entry?.note?'open':''}><summary>备注与结束时间</summary><label for="agenda-note">备注</label><textarea id="agenda-note" name="note" rows="2" maxlength="2000">${esc(entry?.note||'')}</textarea><div class="agenda-dates"><div><label for="agenda-end-date">结束日期（可选）</label><input id="agenda-end-date" name="end_date" type="date" value="${entry?.ends_at?.slice(0,10)||''}"></div><div><label for="agenda-end-time">结束时间（可选）</label><input id="agenda-end-time" name="end_time" type="time" value="${entry?.ends_at?.slice(11,16)||''}"></div></div></details>
      <div class="agenda-form-actions"><button type="submit" class="primary">保存</button><button type="button" class="subtle" data-agenda-back>返回</button>${entry?`<button type="button" class="subtle agenda-remove" data-agenda-remove="${esc(entry.id)}">移除日程</button>`:''}</div></form>`;
    panel.querySelector('#agenda-entry-title').focus();
  }
  async function save(body){
    if(saving)return;saving=true;alert.hidden=true;
    panel.querySelectorAll('button').forEach(button=>button.disabled=true);
    try{
      const value=await api('/api/agenda',{...body,source_item:getItemId()});
      selected=value.starts_at.slice(0,10);editing=null;await readContext();await load();notify(body.status==='cancelled'?'日程已移除':'日程已记录');
    }catch(error){fail(error);panel.querySelectorAll('button').forEach(button=>button.disabled=false);}
    finally{saving=false;}
  }
  function action(event){
    const button=event.target.closest('button');if(!button||saving)return;
    if(button.hasAttribute('data-agenda-close'))dialog.close();
    if(button.hasAttribute('data-agenda-add')){if(dialog.open)edit();else void open(today(),true);}
    if(button.hasAttribute('data-agenda-back')){editing=null;alert.hidden=true;void load();}
    if(button.hasAttribute('data-agenda-prev')){selected=shiftDay(selected,-1);void load();}
    if(button.hasAttribute('data-agenda-next')){selected=shiftDay(selected,1);void load();}
    if(button.hasAttribute('data-agenda-toggle')){widgetExpanded=!widgetExpanded;try{localStorage.setItem('lodestar-agenda-expanded',String(widgetExpanded));}catch{}widget.innerHTML=widgetHTML(packet,widgetExpanded);widget.querySelector('[data-agenda-toggle]').focus({preventScroll:true});return;}
    if(button.hasAttribute('data-agenda-today')){selected=today();void load();}
    if(button.dataset.agendaDay){if(dialog.open){selected=button.dataset.agendaDay;void load();}else void open(button.dataset.agendaDay);}
    if(button.dataset.agendaView){const entry=packet?.items.find(entry=>entry.id===button.dataset.agendaView);if(entry)void open(entry.starts_at.slice(0,10));}
    if(button.dataset.agendaEdit){const entry=data?.items.find(entry=>entry.id===button.dataset.agendaEdit);if(entry)edit(entry);}
    if(button.dataset.agendaRemove&&editing?.id)void save({id:editing.id,revision:editing.revision,status:'cancelled'});
  }
  widget.addEventListener('click',action);dialog.addEventListener('click',action);
  dialog.addEventListener('change',event=>{if(event.target.id==='agenda-day'&&event.target.value){selected=event.target.value;void load();}});
  dialog.addEventListener('submit',event=>{
    if(event.target.id!=='agenda-form')return;event.preventDefault();
    const fields=Object.fromEntries(new FormData(event.target));
    if(fields.end_time&&!fields.time)return fail(new Error('填写开始时间后，才能设置结束时间。'));
    if(fields.end_date&&fields.time&&!fields.end_time)return fail(new Error('请填写结束时间，或清空结束日期。'));
    const end=fields.end_time?(fields.end_date||fields.date)+'T'+fields.end_time:fields.end_date||'';
    void save({title:fields.title,note:fields.note,starts_at:fields.date+(fields.time?'T'+fields.time:''),ends_at:end,...(editing?.id?{id:editing.id,revision:editing.revision}:{})});
  });
  dialog.addEventListener('cancel',event=>{if(saving)event.preventDefault();});
  dialog.addEventListener('close',()=>{++epoch;editing=null;(matchMedia('(max-width:760px)').matches?document.querySelector('#menu'):trigger)?.focus();});
  trigger?.addEventListener('click',()=>void open());
  document.addEventListener('click',event=>{
    const button=event.target.closest('[data-receipt-agenda]');
    if(button){const entry=packet?.items.find(entry=>entry.id===button.dataset.receiptAgenda);void open(button.dataset.receiptAgendaDate||entry?.starts_at.slice(0,10)||today());}
  });
  const timer=setInterval(()=>{if(packet&&localToday()!==packet.today)void readContext();},60000);
  window.addEventListener('pagehide',()=>clearInterval(timer),{once:true});
  return {open,reload:readContext,refresh(value){++contextEpoch;if(value)applyPacket(value);}};
}
