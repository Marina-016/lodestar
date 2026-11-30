import {katex} from './math.bundle.mjs';

const escape=value=>String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const cache=new Map();
const escaped=(text,index)=>{let count=0;while(index>0&&text[--index]==='\\')count++;return count%2===1;};

function normalizeTex(source){
  let out='',literalEnd=0;
  for(let i=0;i<source.length;i++){
    // Keep literal underscores in text groups, including nested braces.
    const text=/^\\(?:text(?:bf|it|rm|sf|tt|normal|up)?|operatorname)\*?\s*\{/.exec(source.slice(i));
    if(text){
      let depth=1,j=i+text[0].length;
      for(;j<source.length&&depth;j++){
        if(escaped(source,j))continue;
        if(source[j]==='{')depth++;
        if(source[j]==='}')depth--;
      }
      literalEnd=Math.max(literalEnd,j);
    }
    if(i>=literalEnd&&source.startsWith('\\_{',i)){out+='_';i++;}
    else out+=source[i];
  }
  return out;
}

function renderFormula(source,display){
  const key=JSON.stringify([source,display]);
  if(cache.has(key))return cache.get(key);
  let html;
  try{
    if(source.length>6000)throw Error('Formula too large');
    const rendered=katex.renderToString(normalizeTex(source),{
      displayMode:display,output:'mathml',throwOnError:true,trust:false,
      strict:'ignore',maxExpand:200,maxSize:20,macros:{},
    });
    if(rendered.length>120000)throw Error('Formula output too large');
    html=`<span class="math-${display?'display':'inline'}">${rendered}</span>`;
  }catch{
    html=`<code class="math-source" title="公式暂未能排版">${escape(source)}</code>`;
  }
  cache.set(key,html);if(cache.size>96)cache.delete(cache.keys().next().value);
  return html;
}

function closing(text,delimiter,from,single){
  let index=text.indexOf(delimiter,from);
  while(index>=0){
    if(!escaped(text,index)&&(!single||(!/\s/.test(text[index-1])&&!/[\d$]/.test(text[index+1]||''))))return index;
    index=text.indexOf(delimiter,index+delimiter.length);
  }
  return -1;
}

// Protect math before Markdown handles underscores, tables, links or line breaks.
// Code, URLs and blockquotes stay opaque; quotes recurse through Markdown later.
export function extractMath(input){
  const source=String(input??'');let prefix='\uE000math';
  while(source.includes(prefix))prefix+='_';
  const formulas=[], raw=[];let out='',i=0,fence=null;
  while(i<source.length){
    const atLineStart=i===0||source[i-1]==='\n';
    if(atLineStart){
      const end=source.indexOf('\n',i),line=source.slice(i,end<0?source.length:end);
      const mark=/^[ \t]*(`{3,}|~{3,})(.*)$/.exec(line);
      if(mark||fence||/^[ \t]*>/.test(line)){
        if(mark&&!fence)fence=mark[1];
        else if(mark&&mark[1][0]===fence?.[0]&&mark[1].length>=fence.length&&!mark[2].trim())fence=null;
        const next=end<0?source.length:end+1;out+=source.slice(i,next);i=next;continue;
      }
    }
    if(source[i]==='`'){
      const run=/^`+/.exec(source.slice(i))[0],end=source.indexOf(run,i+run.length);
      const next=end<0?source.length:end+run.length;out+=source.slice(i,next);i=next;continue;
    }
    // Link labels are also copied into accessibility attributes by Markdown.
    // Keep the whole link opaque so rendered math cannot enter an attribute.
    const link=/^\[[^\]\n]+\]\([^\s)]+\)/.exec(source.slice(i));
    if(link){out+=link[0];i+=link[0].length;continue;}
    const url=/^https?:\/\/[^\s<>]+/.exec(source.slice(i));
    if(url){out+=url[0];i+=url[0].length;continue;}
    if(source[i]==='\\'&&['\\','$'].includes(source[i+1])){out+=source.slice(i,i+2);i+=2;continue;}
    let open='',close='',display=false;
    if(source.startsWith('$$',i)){open=close='$$';display=true;}
    else if(source.startsWith('\\[',i)){open='\\[';close='\\]';display=true;}
    else if(source.startsWith('\\(',i)){open='\\(';close='\\)';}
    else if(source[i]==='$'&&source[i+1]&&!/\s/.test(source[i+1]))open=close='$';
    if(open&&formulas.length<128){
      const end=closing(source,close,i+open.length,open==='$');
      const body=source.slice(i+open.length,end<0?source.length:end);
      if(end>=0&&body.trim()&&(open!=='$'||!body.includes('\n'))){
        const token=prefix+formulas.length+'\uE001';
        formulas.push(renderFormula(body,display));raw.push(source.slice(i,end+close.length));out+=token;i=end+close.length;continue;
      }
      if(end<0&&display){
        const token=prefix+formulas.length+'\uE001';
        formulas.push('<span class="math-pending" role="status">公式生成中…</span>');raw.push(source.slice(i));out+=token;i=source.length;continue;
      }
    }
    out+=source[i++];
  }
  const replace=(text,value)=>text.replace(new RegExp(prefix+'(\\d+)\uE001','g'),(_,index)=>value(Number(index)));
  return {source:out,restore:html=>replace(html,i=>formulas[i]),restoreSource:text=>replace(text,i=>raw[i]),
    restoreEditable:html=>replace(html,i=>
      '<span contenteditable="false" data-note-source="'+escape(raw[i])+'">'+formulas[i]+'</span>')};
}
