// Plain-text composer editing. No requests or conversation state.
export function boldEdit(value,start,end){
  if(start>=2 && value.slice(start-2,start)==='**' && value.slice(end,end+2)==='**'){
    start-=2;
    end+=2;
  }
  const lines=value.slice(start,end).split('\n');
  const parts=lines.map(line=>line.match(/^((?:[ \t]*>[ \t]?)*[ \t]*)(.*?)([ \t]*)$/s));
  const marked=text=>text.length>=4 && text.startsWith('**') && text.endsWith('**');
  const remove=parts.every(([,,text])=>!text||marked(text));
  const replacement=start===end ? '****' : parts.map(([,prefix,text,tail])=>{
    if(!text)return prefix+tail;
    const body=remove ? text.slice(2,-2) : marked(text) ? text : '**'+text+'**';
    return prefix+body+tail;
  }).join('\n');
  return {start,end,replacement};
}

export function toggleMarkdownBold(field) {
  const {value,selectionStart,selectionEnd}=field;
  const {start,end,replacement}=boldEdit(value,selectionStart,selectionEnd);
  field.focus();
  if(field.maxLength>=0 && value.length+replacement.length-(end-start)>field.maxLength)return false;
  field.setSelectionRange(start,end);
  if(!document.execCommand(replacement?'insertText':'delete',false,replacement)){
    field.setRangeText(replacement,start,end);
    field.dispatchEvent(new Event('input',{bubbles:true}));
  }
  const offset=start===end?2:0;
  field.setSelectionRange(start+offset,start+replacement.length-offset);
  return true;
}

export function bindMarkdownBold(field,toggle){
  field.addEventListener('keydown',event=>{
    if(!event.isComposing && !event.altKey && !event.shiftKey && (event.ctrlKey||event.metaKey) && event.key.toLowerCase()==='b'){
      event.preventDefault();
      toggle();
    }
  });
}

function listItem(line){
  const match=/^([ \t]*)(\d+)([.)、．])([ \t]*)(.*)$/.exec(line);
  if(!match||!Number.isSafeInteger(Number(match[2])+1))return null;
  if(/[.．]/.test(match[3])&&!match[4]&&/^\d/.test(match[5]))return null;
  return {indent:match[1],digits:match[2],marker:match[3],content:match[5]};
}

export function orderedListBreak(value,start,end=start){
  const lineStart=value.lastIndexOf('\n',start-1)+1;
  const next=value.indexOf('\n',start),lineEnd=next<0?value.length:next;
  if(end>lineEnd)return null;
  let fence=null;
  for(const line of value.slice(0,lineStart).split('\n')){
    const mark=/^[ \t]*(`{3,}|~{3,})(.*)$/.exec(line);
    if(!mark)continue;
    if(!fence)fence=mark[1];
    else if(mark[1][0]===fence[0]&&mark[1].length>=fence.length&&!mark[2].trim())fence=null;
  }
  if(fence)return null;
  const item=listItem(value.slice(lineStart,lineEnd));
  if(!item||start<lineStart+item.indent.length+item.digits.length+item.marker.length)return null;
  const previousEnd=lineStart-1,previousStart=value.lastIndexOf('\n',previousEnd-1)+1;
  const previous=lineStart?listItem(value.slice(previousStart,previousEnd)):null;
  // A bare first "1." can start a list; an empty following item ends it.
  if(!item.content.trim()&&previous?.indent===item.indent)
    return {start:lineStart,end:lineEnd,text:item.indent};
  const spaces=/^[ \t]*/.exec(value.slice(end,lineEnd))[0].length;
  const number=String(Number(item.digits)+1).padStart(item.digits.length,'0');
  return {start,end:end+spaces,text:`\n${item.indent}${number}${item.marker} `};
}

export function initializeOrderedLists(field,isComposing=()=>false){
  field.addEventListener('beforeinput',event=>{
    if(!['insertLineBreak','insertParagraph'].includes(event.inputType)
      ||event.isComposing||isComposing()||!event.cancelable)return;
    const edit=orderedListBreak(field.value,field.selectionStart,field.selectionEnd);
    if(!edit)return;
    event.preventDefault();
    field.setSelectionRange(edit.start,edit.end);
    // Native editing preserves the browser's undo history.
    let applied=false;
    try{applied=document.execCommand(edit.text?'insertText':'delete',false,edit.text);}catch{}
    if(!applied){
      field.setRangeText(edit.text,edit.start,edit.end,'end');
      field.dispatchEvent(new Event('input',{bubbles:true}));
    }
  });
}
