import {escape} from './markdown.mjs';

export function quoteMarkdown(text) {
  return String(text || "").trim().split(/\r?\n/).filter((line, index, rows) => line || rows.length > 1)
    .map((line) => `> ${line}`).join("\n");
}

// References are inert. Leave code, links and HTML as literal text.
export function referenceHTML(text, compact=false) {
  text=String(text??'');
  const source=compact ? text.trim().replace(/^ {0,3}>[ \t]?/gm,'') : text;
  const tokens=/```[\s\S]*?(?:```|$)|`[^`\n]+`|\*\*(?:[^*]|\*(?!\*))+\*\*/g;
  let html='',cursor=0;
  for(const {0:part,index} of source.matchAll(tokens)){
    html+=escape(source.slice(cursor,index));
    html+=part.startsWith('**') ? '<strong>'+escape(part.slice(2,-2))+'</strong>' : escape(part);
    cursor=index+part.length;
  }
  html+=escape(source.slice(cursor));
  return compact ? html.replace(/\s+/g,' ') : html;
}

// Preserve emphasis only when the fragment corresponds exactly to the visible
// selection. Complex selections (tables, formulas, etc.) keep the browser text.
export function selectedQuote(range,text){
  const fragment=range.cloneContents();
  if(fragment.textContent.trim()!==text)return text;
  const node=range.commonAncestorContainer;
  const parent=node.nodeType===Node.ELEMENT_NODE ? node : node.parentElement;
  if(parent?.closest('strong,b'))return '**'+text+'**';
  for(const bold of fragment.querySelectorAll('strong,b')){
    if(bold.textContent.trim())bold.replaceWith('**'+bold.textContent+'**');
  }
  return fragment.textContent.trim();
}
