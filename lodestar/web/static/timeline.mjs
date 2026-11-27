const CHAT_GAP_MS = 2 * 60 * 60 * 1000;

function timestamp(value) {
  const normalized=typeof value === "string" && /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(value) ? value.replace(" ","T")+"Z" : value;
  const parsed = Date.parse(normalized || "");
  return Number.isFinite(parsed) ? parsed : null;
}

export function pendingNewChat(previous,itemId,now=Date.now()) {
  const earlier=timestamp(previous?.created_at);
  return itemId==='main'&&earlier!==null&&Number.isFinite(now)&&now-earlier>=CHAT_GAP_MS;
}

export function beginsNewChat(previous,current,itemId) {
  if(current?.role!=='user')return false;
  const later=timestamp(current.created_at);
  return later!==null&&pendingNewChat(previous,itemId,later);
}

export function timestampLabel(value) {
  const parsed = timestamp(value);
  if (parsed === null) return "";
  return new Intl.DateTimeFormat("zh-CN", {
    month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false,
  }).format(new Date(parsed));
}

export function sessionDateLabel(value) {
  const parsed = timestamp(value);
  if (parsed === null) return "";
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric", month: "long", day: "numeric", weekday: "short", hour: "2-digit", minute: "2-digit", hour12: false,
  }).format(new Date(parsed));
}

// Preview the same timeline boundary before the next message exists.
// A single deadline also handles an open tab crossing the gap or local midnight.
export function initializeChatBoundaryPreview({element,getContext,renderDivider,onLayout=()=>{}}) {
  let timer=null,shownDay='';
  function update() {
    clearTimeout(timer);timer=null;
    const {previous,itemId,busy}=getContext(),now=Date.now();
    const due=!busy&&pendingNewChat(previous,itemId,now);
    let changed=element.hidden===due;
    element.hidden=!due;
    if(due){
      const day=Math.floor(now/60000);
      if(day!==shownDay){element.innerHTML=renderDivider({created_at:new Date(now).toISOString()});shownDay=day;changed=true;}
    }else if(shownDay){element.replaceChildren();shownDay='';changed=true;}
    if(changed)onLayout();
    const earlier=timestamp(previous?.created_at);
    if(busy||itemId!=='main'||earlier===null)return;
    const midnight=new Date(now);midnight.setHours(24,0,0,0);
    const deadline=due?Math.min(midnight.getTime(),(Math.floor(now/60000)+1)*60000):earlier+CHAT_GAP_MS;
    timer=setTimeout(update,Math.max(1,Math.min(deadline-now,2147483647)));
  }
  window.addEventListener('focus',update);
  document.addEventListener('visibilitychange',update);
  update();
  return {update,destroy(){clearTimeout(timer);window.removeEventListener('focus',update);document.removeEventListener('visibilitychange',update);}};
}
