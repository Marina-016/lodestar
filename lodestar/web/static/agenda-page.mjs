import {agendaDayEntries, agendaHref, agendaKey, agendaRows, agendaStartTime, crossesDay, dateLabel, localToday, monthBands, monthDays, onDay, shiftDay, shiftMonth, validAgendaDay, weekDays, weekdayLabel} from './agenda.mjs';
import {escape as esc} from './markdown.mjs';
import {initializeMobileNavigation, initializeNavigation} from './navigation.mjs';
import {$, apiClient} from './ui.mjs';

initializeNavigation({replaceOnRefresh:true});
initializeMobileNavigation();

const api=apiClient('日程暂不可用');
const query=new URLSearchParams(location.search);
const item=query.get('item')||'main';
const layout=$('#agenda-layout');
const editor=$('#agenda-editor');
const dateInput=$('#agenda-day');
const daysGrid=$('#agenda-days');
const events=$('#agenda-events');
const more=$('#agenda-more');
const alert=$('#agenda-alert');
const status=$('#agenda-status');
const add=$('#agenda-add');
const todayButton=$('#agenda-today');
const previous=$('#agenda-prev'),next=$('#agenda-next');
const requestedDay=query.get('day');
let selected=validAgendaDay(requestedDay)?requestedDay:localToday();
let view=query.get('view')==='week'?'week':'month';
let data=null, dayItems=[], nextDayOffset=null, loadedRange='', epoch=0, editing=null, saving=false;

const calendarDays=()=>view==='month'?monthDays(selected):weekDays(selected);
const neighboringDate=step=>view==='month'?shiftMonth(selected,step):shiftDay(selected,step*7);

function notice(message=''){
  alert.textContent=message;
  alert.hidden=!message;
}

function address(entry='',creating=false){
  history.replaceState(history.state,'',agendaHref({day:selected,entry,add:creating,item,view}));
}

function renderCalendar(days){
  layout.dataset.view=view;
  dateInput.value=selected;
  const focusedDay=daysGrid.contains(document.activeElement)?document.activeElement.dataset.agendaDay:null;
  const validDays=days.filter(validAgendaDay);
  const today=localToday();
  todayButton.disabled=selected===today;
  const monthly=view==='month';
  previous.setAttribute('aria-label',monthly?'上个月':'上一周');
  next.setAttribute('aria-label',monthly?'下个月':'下一周');
  previous.disabled=!validAgendaDay(neighboringDate(-1));
  next.disabled=!validAgendaDay(neighboringDate(1));
  const first=validDays[0],last=validDays.at(-1);
  const year=day=>Number(day.slice(0,4))+'年';
  $('#agenda-period').textContent=monthly?year(selected)+Number(selected.slice(5,7))+'月':
    year(first)+dateLabel(first,'')+' – '+(year(first)===year(last)?'':year(last))+dateLabel(last,'');
  for(const control of layout.querySelectorAll('[data-agenda-view]'))
    control.setAttribute('aria-pressed',String(control.dataset.agendaView===view));
  $('#agenda-calendar-limit').hidden=!data?.truncated||!!data.previews;
  daysGrid.setAttribute('aria-label',monthly?'本月日期':'本周日期');
  const bands=monthly?monthBands(days,data?.spans||[]):null;
  function renderCell(day){
    if(!validAgendaDay(day))return '<span aria-hidden="true"></span>';
    const entries=data&&!data.truncated?agendaDayEntries(data.items,day):[];
    const preview=data?.previews?.[day];
    const count=preview?.count??entries.length;
    const outside=monthly&&day.slice(0,7)!==selected.slice(0,7);
    const spanTitles=bands?.byDay.get(day)||[];
    const schedule=monthly?(preview?.singles||entries.filter(entry=>!crossesDay(entry))).slice(0,2-spanTitles.length):[];
    const remaining=count-schedule.length-spanTitles.length;
    const cells=schedule.map(entry=>{
      const time=entry.starts_at?.slice(0,10)===day?agendaStartTime(entry):'';
      const label=time?time+' '+entry.title:entry.title;
      const markup=`<span class="agenda-cell-title" title="${esc(label)}">${time?`<time class="agenda-cell-time" datetime="${esc(entry.starts_at)}">${esc(time)}</time> `:''}<span class="agenda-cell-name">${esc(entry.title)}</span></span>`;
      return {label,markup};
    });
    const label=[dateLabel(day,''),weekdayLabel(day),day===today?'今天':'',...spanTitles,...cells.map(cell=>cell.label),
      remaining?(schedule.length||spanTitles.length?'另有 ':'')+remaining+' 项日程':''].filter(Boolean).join(' · ');
    const previewHTML=monthly?`<span class="agenda-cell-titles" aria-hidden="true">${cells.map(cell=>cell.markup).join('')}${remaining?`<small>+${remaining}</small>`:''}</span>`:
      count?`<small aria-hidden="true">${count} 项</small>`:'';
    return `<button type="button" data-agenda-day="${day}" class="${outside?'agenda-outside':''}" aria-pressed="${day===selected}" ${day===today?'aria-current="date"':''} aria-label="${esc(label)}"><strong>${Number(day.slice(8,10))}</strong>${previewHTML}</button>`;
  }
  if(bands){
    daysGrid.innerHTML=bands.weeks.map((bars,week)=>{
      const cells=days.slice(week*7,week*7+7).map(renderCell).join('');
      const spans=bars.map(bar=>`<span class="agenda-band${bar.continuesBefore?' continues-before':''}${bar.continuesAfter?' continues-after':''}" data-left="${bar.left}" data-right="${bar.right}" data-lane="${bar.lane}">${bar.label?esc(bar.title):''}</span>`).join('');
      return `<div class="agenda-weekline" data-band-rows="${Math.max(0,...bars.map(bar=>bar.lane))}">${cells}<div class="agenda-bands" aria-hidden="true">${spans}</div></div>`;
    }).join('');
    for(const band of daysGrid.querySelectorAll('.agenda-band')){
      band.style.gridColumn=band.dataset.left+' / '+band.dataset.right;
      band.style.gridRow=band.dataset.lane;
    }
  }else daysGrid.innerHTML=days.map(renderCell).join('');
  if(focusedDay)daysGrid.querySelector(`[data-agenda-day="${focusedDay}"]`)?.focus({preventScroll:true});
}

function renderDay(packet,loading=false){
  dayItems=packet?.items||[];
  nextDayOffset=packet?.next_offset??null;
  $('#agenda-selected-date').textContent=dateLabel(selected,'')+' · '+weekdayLabel(selected);
  events.setAttribute('aria-busy',String(loading));
  events.innerHTML=loading?'<p class="agenda-empty">正在读取日程…</p>':agendaRows(dayItems,selected);
  more.hidden=nextDayOffset===null;
  more.disabled=false;
}

function dayURL(day){
  return '/api/agenda?from='+day+'&to='+day;
}

async function load(force=false){
  const cells=calendarDays(),days=cells.filter(validAgendaDay);
  const range='from='+days[0]+'&to='+days.at(-1);
  const ticket=++epoch;
  try{
    if(force||loadedRange!==range){
      loadedRange='';
      data=null;
      renderCalendar(cells);
      renderDay(null,true);
      const result=await api('/api/agenda?'+range+(view==='month'?'&previews=1':''));
      if(ticket!==epoch)return false;
      data=result;
      loadedRange=range;
    }
    renderCalendar(cells);
    if(data.truncated){
      renderDay(null,true);
      const day=await api(dayURL(selected));
      if(ticket!==epoch)return false;
      renderDay(day);
    }else renderDay(data);
    return true;
  }catch(error){
    if(ticket===epoch){
      events.setAttribute('aria-busy','false');
      events.textContent='';
      notice('读取日程失败：'+error.message);
    }
    return false;
  }
}

async function loadMore(){
  if(nextDayOffset===null||more.disabled)return;
  const ticket=epoch;
  more.disabled=true;
  notice();
  try{
    const packet=await api(dayURL(selected)+'&offset='+nextDayOffset);
    if(ticket!==epoch)return;
    const seen=new Set(dayItems.map(agendaKey));
    const added=packet.items.filter(entry=>!seen.has(agendaKey(entry)));
    const restoreFocus=document.activeElement===more;
    renderDay({...packet,items:[...dayItems,...added]});
    if(more.hidden&&restoreFocus){
      const id=agendaKey(added[0]||dayItems.at(-1)||{});
      if(id)events.querySelector(`[data-agenda-edit="${CSS.escape(id)}"]`)?.focus();
    }
  }catch(error){
    if(ticket===epoch){
      notice('读取更多日程失败：'+error.message);
      more.disabled=false;
    }
  }
}

function choose(day){
  if(editing||!validAgendaDay(day)||day===selected)return;
  selected=day;
  status.textContent='';
  notice();
  address();
  void load();
}

function setEditor(active){
  editor.hidden=!active;
  layout.hidden=active;
  add.hidden=active;
}

function edit(entry=null){
  if(editing)return;
  editing=entry||{};
  address(entry?agendaKey(entry):'',!entry);
  setEditor(true);
  notice();
  status.textContent='';
  const startAt=entry?.series_starts_at||entry?.starts_at,endAt=entry?.series_ends_at||entry?.ends_at;
  const date=startAt?.slice(0,10)||selected,start=startAt?.slice(11,16)||'';
  const rule=entry?.recurrence;
  editor.innerHTML=`<form id="agenda-form"><h2>${rule?'编辑整组周期日程':entry?'编辑日程':'添加日程'}</h2>
      <label for="agenda-entry-title">日程名称</label><input id="agenda-entry-title" name="title" value="${esc(entry?.title||'')}" maxlength="200" required>
      <div class="agenda-dates"><div><label for="agenda-date">日期</label><input id="agenda-date" name="date" type="date" min="0001-01-01" max="9999-12-31" value="${date}" required></div><div><label for="agenda-time">时间（可选）</label><input id="agenda-time" name="time" type="time" value="${start}"></div></div>
      <details class="agenda-extra" ${entry?.ends_at||entry?.note?'open':''}><summary>备注与结束时间</summary>
        <label for="agenda-note">备注</label><textarea id="agenda-note" name="note" rows="2" maxlength="2000">${esc(entry?.note||'')}</textarea>
        <div class="agenda-dates"><div><label for="agenda-end-date">结束日期（可选）</label><input id="agenda-end-date" name="end_date" type="date" min="0001-01-01" max="9999-12-31" value="${endAt?.slice(0,10)||''}"></div><div><label for="agenda-end-time">结束时间（可选）</label><input id="agenda-end-time" name="end_time" type="time" value="${endAt?.slice(11,16)||''}"></div></div>
      </details>
      <label for="agenda-frequency">重复</label>
      <select id="agenda-frequency" name="frequency">${[['','不重复'],['daily','按天'],['weekly','按周'],['monthly','按月']].map(([key,label])=>`<option value="${key}" ${key===(rule?.frequency||'')?'selected':''}>${label}</option>`).join('')}</select>
      <div id="agenda-repeat" ${rule?'':'hidden'}>
        <div class="agenda-dates"><div><label for="agenda-interval">重复间隔</label><input id="agenda-interval" name="interval" type="number" min="1" max="${data?.recurrence_max_interval||365}" value="${rule?.interval||1}"></div>
        <div><label for="agenda-until">重复截止日期（可选）</label><input id="agenda-until" name="until" type="date" value="${esc(rule?.until||'')}"></div></div>
        <fieldset id="agenda-repeat-days" class="agenda-repeat-days" ${rule?.frequency==='weekly'?'':'hidden'}><legend>每周日期（留空时按首次日期）</legend>
        ${['一','二','三','四','五','六','日'].map((day,i)=>`<label><input name="weekday" type="checkbox" value="${i+1}" ${rule?.weekdays?.includes(i+1)?'checked':''}>周${day}</label>`).join('')}</fieldset>
      </div>
      <div class="agenda-form-actions"><button type="submit" class="primary">保存</button><button type="button" class="secondary" data-agenda-back>返回日程</button>${entry?`<button type="button" class="subtle agenda-remove" data-agenda-remove>${rule?'移除整组周期日程':'移除日程'}</button>`:''}</div></form>`;
  $('#agenda-frequency').onchange=event=>{
    $('#agenda-repeat').hidden=!event.target.value;
    $('#agenda-repeat-days').hidden=event.target.value!=='weekly';
  };
  $('#agenda-entry-title').focus();
}

function closeEditor(){
  const id=agendaKey(editing||{});
  editing=null;
  editor.replaceChildren();
  setEditor(false);
  notice();
  address();
  (id?events.querySelector(`[data-agenda-edit="${CSS.escape(id)}"]`):add)?.focus({preventScroll:true});
}

async function save(body){
  if(saving)return;
  saving=true;
  notice();
  const form=$('#agenda-form');
  const controls=[...form.elements];
  form.setAttribute('aria-busy','true');
  controls.forEach(control=>control.disabled=true);
  try{
    const value=await api('/api/agenda',{...body,source_item:item});
    if(body.status!=='cancelled'&&!editing?.occurrence_id)selected=value.starts_at.slice(0,10);
    closeEditor();
    await load(true);
    status.textContent=body.status==='cancelled'?'日程已移除':'日程已保存';
    add.focus({preventScroll:true});
  }catch(error){
    notice(error.message);
    form.removeAttribute('aria-busy');
    controls.forEach(control=>control.disabled=false);
  }finally{saving=false;}
}

previous.onclick=()=>choose(neighboringDate(-1));
next.onclick=()=>choose(neighboringDate(1));
todayButton.onclick=()=>choose(localToday());
dateInput.onchange=()=>choose(dateInput.value);
add.onclick=()=>edit();
more.onclick=()=>void loadMore();
layout.addEventListener('click',event=>{
  const mode=event.target.closest('[data-agenda-view]')?.dataset.agendaView;
  if(!mode||mode===view||editing)return;
  view=mode;
  notice();
  address();
  void load();
});
daysGrid.addEventListener('click',event=>{
  const day=event.target.closest('[data-agenda-day]')?.dataset.agendaDay;
  if(!day)return;
  choose(day);
  const title=$('#agenda-selected-date');
  if(title.getBoundingClientRect().bottom+48>innerHeight)title.scrollIntoView({block:'start'});
});
events.addEventListener('click',event=>{
  const id=event.target.closest('[data-agenda-edit]')?.dataset.agendaEdit;
  const entry=dayItems.find(entry=>agendaKey(entry)===id);
  if(entry)edit(entry);
});
editor.addEventListener('click',event=>{
  if(saving)return;
  if(event.target.closest('[data-agenda-back]'))closeEditor();
  if(event.target.closest('[data-agenda-remove]')&&editing?.id)
    void save({id:editing.id,revision:editing.revision,status:'cancelled'});
});
editor.addEventListener('submit',event=>{
  if(event.target.id!=='agenda-form')return;
  event.preventDefault();
  const form=new FormData(event.target),fields=Object.fromEntries(form);
  if(fields.end_time&&!fields.time)return notice('填写开始时间后，才能设置结束时间。');
  if(fields.end_date&&fields.time&&!fields.end_time)return notice('请填写结束时间，或清空结束日期。');
  const end=fields.end_time?(fields.end_date||fields.date)+'T'+fields.end_time:fields.end_date||'';
  const weekdays=form.getAll('weekday').map(Number);
  const recurrence=fields.frequency?{frequency:fields.frequency,interval:Number(fields.interval||1),
    ...(fields.frequency==='weekly'&&weekdays.length?{weekdays}:{}),...(fields.until?{until:fields.until}:{})}:null;
  void save({title:fields.title,note:fields.note,starts_at:fields.date+(fields.time?'T'+fields.time:''),ends_at:end,recurrence,
    ...(editing?.id?{id:editing.id,revision:editing.revision}:{})});
});

const initialDay=selected, initialView=view;
const ready=await load();
if(!editing&&selected===initialDay&&view===initialView){
  const entry=dayItems.find(entry=>(agendaKey(entry)===query.get('entry')||entry.id===query.get('entry'))&&onDay(entry,selected));
  if(entry)edit(entry);
  else if(query.get('new')==='1')edit();
  else {
    address();
    if(ready&&query.get('entry'))notice('这条日程在所选日期不可用。');
  }
}
window.addEventListener('pageshow',event=>{if(event.persisted&&!editing)void load(true);});
