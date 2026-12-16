import {escape as esc} from './markdown.mjs';

const weekdays=['周日','周一','周二','周三','周四','周五','周六'];
const civil=day=>new Date(day+'T12:00:00Z');
export function validAgendaDay(day){
  return typeof day==='string' && /^(?!0000)\d{4}-\d{2}-\d{2}$/.test(day) &&
    Number.isFinite(+civil(day)) && civil(day).toISOString().slice(0,10)===day;
}
export const weekdayLabel=day=>weekdays[civil(day).getUTCDay()];
export function agendaHref({day,entry,add,item,view}={}){
  const query=new URLSearchParams();
  if(validAgendaDay(day))query.set('day',day);
  if(typeof entry==='string'&&entry.length<=56&&entry)query.set('entry',entry);
  else if(add)query.set('new','1');
  if(item&&item!=='main')query.set('item',item);
  if(view==='week')query.set('view',view);
  return '/agenda'+(query.size?'?'+query:'');
}
export const localToday=()=>new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
export function shiftDay(day,offset){const date=civil(day);date.setUTCDate(date.getUTCDate()+offset);return date.toISOString().slice(0,10);}
const mondayOffset=day=>(civil(day).getUTCDay()+6)%7;
export function weekDays(day){
  const leading=mondayOffset(day);
  return Array.from({length:7},(_,index)=>shiftDay(day,index-leading));
}
function lastDayOfMonth(first){
  const date=civil(first);
  date.setUTCMonth(date.getUTCMonth()+1,0);
  return date.getUTCDate();
}
export function monthDays(day){
  const first=day.slice(0,7)+'-01';
  const leading=mondayOffset(first);
  const cells=Math.ceil((leading+lastDayOfMonth(first))/7)*7;
  return Array.from({length:cells},(_,index)=>shiftDay(first,index-leading));
}
export function shiftMonth(day,offset){
  const date=civil(day.slice(0,7)+'-01');
  date.setUTCMonth(date.getUTCMonth()+offset);
  const first=date.toISOString().slice(0,10);
  if(!validAgendaDay(first))return null;
  const target=Math.min(Number(day.slice(8,10)),lastDayOfMonth(first));
  return first.slice(0,8)+String(target).padStart(2,'0');
}
export function dateLabel(value,today){
  if(!value)return '日期未定';
  const day=value.slice(0,10),clock=value.length>10?value.slice(11,16):'';
  return (day===today?'今天':Number(day.slice(5,7))+'月'+Number(day.slice(8,10))+'日')+(clock?' '+clock:'');
}
export function onDay(entry,day){return !!entry.starts_at&&entry.starts_at.slice(0,10)<=day&&(entry.ends_at||entry.starts_at).slice(0,10)>=day;}
export const crossesDay=entry=>!!entry.ends_at&&entry.ends_at.slice(0,10)>entry.starts_at.slice(0,10);
export function monthBands(days,spans){
  const weeks=Array.from({length:Math.ceil(days.length/7)},()=>[]);
  const byDay=new Map();
  const endOfLane=[-1,-1];
  const ranges=spans.map(event=>{
    const indexes=days.flatMap((day,i)=>validAgendaDay(day)&&onDay(event,day)?[i]:[]);
    return {event,from:indexes[0],to:indexes.at(-1)};
  }).filter(({from})=>from!==undefined).sort((a,b)=>a.from-b.from||b.to-a.to);
  for(const {event,from,to} of ranges){
    const lane=endOfLane.findIndex(end=>end<from);
    if(lane<0)continue;
    endOfLane[lane]=to;
    for(let i=from;i<=to;i++){
      const titles=byDay.get(days[i])||[];
      titles.push(event.title);
      byDay.set(days[i],titles);
    }
    for(let start=from;start<=to;){
      const week=Math.floor(start/7),end=Math.min(to,week*7+6);
      weeks[week].push({lane:lane+1,left:start%7+1,right:end%7+2,title:event.title,
        label:start===from,continuesBefore:start>from||event.starts_at.slice(0,10)<days[start],
        continuesAfter:end<to||event.ends_at.slice(0,10)>days[end]});
      start=end+1;
    }
  }
  return {weeks,byDay};
}
export function agendaStartTime(entry){return entry.starts_at?.slice(11,16)||'';}
export const agendaKey=entry=>entry.occurrence_id||entry.id;
export function recurrenceLabel(rule){
  const unit={daily:'天',weekly:'周',monthly:'月'}[rule?.frequency];
  if(!unit)return '';
  const weekdays=['周一','周二','周三','周四','周五','周六','周日'];
  const detail=rule.weekdays?.map(day=>weekdays[day-1]).join('、');
  return `每${rule.interval>1?rule.interval:''}${unit}${detail?' · '+detail:''}${rule.until?' · 至 '+rule.until:''}`;
}
export function agendaDayEntries(items,day){
  return items.filter(entry=>entry.status!=='cancelled'&&entry.status!=='done'&&onDay(entry,day))
    .sort((a,b)=>Number(!agendaStartTime(a))-Number(!agendaStartTime(b))||a.starts_at.localeCompare(b.starts_at));
}
function timing(entry){
  const start=agendaStartTime(entry);
  if(!start)return '时间未定';
  if(!entry.ends_at)return start;
  return start+'–'+(entry.ends_at.slice(0,10)===entry.starts_at.slice(0,10)?entry.ends_at.slice(11,16):dateLabel(entry.ends_at,''));
}
export function agendaRows(items,day){
  const shown=agendaDayEntries(items,day);
  if(!shown.length)return '<p class="agenda-empty">这天没有日程</p>';
  return shown.map(entry=>`<button type="button" class="agenda-event" data-agenda-edit="${esc(agendaKey(entry))}"><time>${esc(timing(entry))}</time><span><strong>${esc(entry.title)}</strong>${entry.recurrence?`<small>${esc(recurrenceLabel(entry.recurrence))}</small>`:''}${entry.note?`<small>${esc(entry.note)}</small>`:''}</span></button>`).join('');
}
export function widgetHTML(packet, expanded=true, item='main'){
  const {today}=packet,current=packet.items.filter(entry=>onDay(entry,today));
  const next=packet.items.filter(entry=>entry.starts_at.slice(0,10)>today).slice(0,2);
  const label=Number(today.slice(5,7))+'月'+Number(today.slice(8,10))+'日 · '+weekdayLabel(today);
  const link=(day,entry,add)=>esc(agendaHref({day,entry,add,item}));
  const summaryDay=!current.length&&next.length?next[0].starts_at.slice(0,10):today;
  return `<div class="agenda-widget-heading"><a class="agenda-widget-date" href="${link(today)}" aria-label="查看今天的日程">${esc(label)}</a><button type="button" class="agenda-widget-toggle" data-agenda-toggle aria-label="${expanded?'收起日程便签':'展开日程便签'}" aria-expanded="${expanded}"><svg aria-hidden="true" viewBox="0 0 16 16"><path d="m4 6 4 4 4-4"/></svg></button><a class="agenda-widget-add" href="${link(today,'',true)}" aria-label="添加日程">＋</a></div>
    ${!expanded?`<a class="agenda-widget-summary" href="${link(summaryDay)}">${current.length?'今天 '+current.length+' 项日程':next.length?esc(dateLabel(summaryDay,today))+' · '+esc(next[0].title):'今天没有日程'}</a>`:''}
    <div class="agenda-widget-body" ${expanded?'':'hidden'}><div class="agenda-widget-today">${current.length?current.slice(0,3).map(entry=>`<a href="${link(today,agendaKey(entry))}"><time>${esc(timing(entry))}</time><span>${esc(entry.title)}</span></a>`).join(''):`<a href="${link(today)}" class="agenda-widget-empty">今天没有日程</a>`}${current.length>3?`<a href="${link(today)}" class="agenda-widget-more">还有 ${current.length-3} 项</a>`:''}</div>
    ${next.length?`<div class="agenda-widget-next">${next.map(entry=>`<a href="${link(entry.starts_at.slice(0,10),agendaKey(entry))}"><span>${esc(dateLabel(entry.starts_at.slice(0,10),today))} ${weekdayLabel(entry.starts_at.slice(0,10))}</span><strong>${esc(entry.title)}</strong><small>${esc(entry.days_until)} 天后</small></a>`).join('')}</div>`:''}</div>`;
}

export function initializeAgendaWidget({api,notify,getItemId,onContext=()=>{}}){
  const widget=document.createElement('section');
  widget.className='agenda-widget';widget.setAttribute('aria-label','每日日程便签');widget.hidden=true;
  document.querySelector('#sidebar .workspace-footer').before(widget);
  let expanded=!matchMedia('(max-height:780px)').matches;
  try {
    const stored=localStorage.getItem('lodestar-agenda-expanded');
    if(stored!==null)expanded=stored==='true';
  }catch{}
  let packet=null,epoch=0;
  function render(){
    widget.innerHTML=widgetHTML(packet,expanded,getItemId());
    widget.hidden=false;
  }
  function apply(value){
    if(!value?.today||!Array.isArray(value.items)||
      (packet&&(value.version<packet.version||value.today<packet.today)))return;
    packet=value;
    render();
    onContext(packet);
  }
  async function reload(){
    const ticket=++epoch;
    try{
      const value=await api('/api/agenda?context=1');
      if(ticket===epoch)apply(value);
    }catch(error){if(ticket===epoch)notify('日程便签暂未更新：'+error.message);}
  }
  widget.addEventListener('click',event=>{
    if(!event.target.closest('[data-agenda-toggle]'))return;
    expanded=!expanded;
    try{localStorage.setItem('lodestar-agenda-expanded',String(expanded));}catch{}
    render();
    widget.querySelector('[data-agenda-toggle]').focus({preventScroll:true});
  });
  let timer;
  function startClock(){
    clearInterval(timer);
    timer=setInterval(()=>{if(packet&&localToday()!==packet.today)void reload();},60000);
  }
  startClock();
  window.addEventListener('pagehide',()=>clearInterval(timer));
  window.addEventListener('pageshow',event=>{if(event.persisted){startClock();void reload();}});
  return {reload,refresh(value){++epoch;if(value)apply(value);}};
}
