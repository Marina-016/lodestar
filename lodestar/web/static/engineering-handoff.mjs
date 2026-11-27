// Transfer one explicitly selected document to the chat composer, never auto-send.
const key='lodestar-engineering-handoff';
export function stageEngineeringReference(storage,reference) {
  if(typeof reference!=='string'||!reference.trim()||reference.length>14000)throw Error('引用内容过长');
  const id=crypto.randomUUID();
  storage.setItem(key,JSON.stringify({id,reference,created:Date.now()}));
  return '/?item=main&engineering='+encodeURIComponent(id);
}
export function takeEngineeringReference(storage,id,current,now=Date.now()) {
  let packet;
  try {packet=JSON.parse(storage.getItem(key)||'null');}catch{return null;}
  if(!packet||packet.id!==id||typeof packet.reference!=='string'||packet.reference.length>14000||!Number.isFinite(packet.created)||now-packet.created>30*60*1000||packet.created>now)return null;
  const reference=[current.trim(),packet.reference.trim()].filter(Boolean).join('\n\n');
  if(reference.length>24000)throw Error('参考文本已满，原草稿和设计引用均已保留。请先整理参考文本，再刷新重试。');
  storage.removeItem(key);
  return reference;
}
