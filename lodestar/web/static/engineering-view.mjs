import {escape as esc, markdown} from './markdown.mjs';

export const designStates={review:'待核对',draft:'草案',accepted:'已采纳',historical:'历史方案'};
export const implementationStates={unchecked:'待验证',planned:'待实现',partial:'部分实现',implemented:'已实现'};
export function documentLink(from,target) {
  if(typeof target!=='string'||target.includes('\\')||/^[a-z]+:/i.test(target)||target.startsWith('/'))return '';
  try {
    const url=new URL(target,'https://docs.invalid/'+from);
    const path=decodeURIComponent(url.pathname.slice(1));
    return path.endsWith('.md')&&!path.split('/').some(p=>p.startsWith('.'))?'/engineering?doc='+encodeURIComponent(path)+url.hash:'';
  } catch {return '';}
}
export function documentHTML(content,path) {
  const sources=[];
  const sourceBlocks=/^(~{3,}|`{3,})[a-zA-Z0-9_-]+ source=([.a-zA-Z0-9_/-]+)#([a-z][a-z0-9_-]*)[ \t]*\n([\s\S]*?)^\1[ \t]*$/gm;
  const narrative=content.replace(sourceBlocks,(block,_fence,file,section,code,offset)=>{
    const marker='ENGINEERINGSOURCEBLOCK'+sources.length+'TOKEN';
    const start=offset+block.indexOf('\n')+1;
    const title='<code>'+esc(file)+'</code>'+(section==='file'?'':' · '+esc(section));
    const edit='<button type="button" class="subtle" data-source-start="'+start+'" data-source-length="'+code.length+'">编辑规则</button>';
    sources.push({marker,html:'<details class="engineering-source-block"><summary>'+title+'</summary>'+edit+
      '<pre><code>'+esc(code)+'</code></pre></details>'});
    return '\n\n'+marker+'\n\n';
  });
  const links=[];
  // Resolve repository-relative Markdown links without permitting raw HTML.
  const source=narrative.replace(/\[([^\]\n]+)\]\(([^\s)]+)\)/g,(full,label,target)=>{
    const href=documentLink(path,target);
    if(!href)return full;
    const marker='ENGINEERINGLOCAL'+links.length+'LINK';
    links.push({marker,html:`<a href="${esc(href)}" data-document="${esc(decodeURIComponent(href.split('?doc=')[1].split('#')[0]))}">${esc(label)}</a>`});
    return marker;
  });
  let html=markdown(source);
  for(const {marker,html:link} of links)html=html.replace(marker,link);
  for(const {marker,html:block} of sources)html=html.replace('<p>'+marker+'</p>',()=>block);
  let serial=0;
  return html.replace(/<h([1-6])>/g,(_,n)=>`<h${n} id="engineering-heading-${serial++}">`);
}
const coreGlyphs={
  'engineering-guide.md':'<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v17H6.5A2.5 2.5 0 0 1 4 17.5Zm0 12A2.5 2.5 0 0 1 6.5 15H20M8 7h7m-7 4h5"/>',
  'agent-architecture.md':'<rect x="8" y="3" width="8" height="5" rx="1"/><rect x="2" y="16" width="8" height="5" rx="1"/><rect x="14" y="16" width="8" height="5" rx="1"/><path d="M12 8v4M6 16v-4h12v4"/>',
  'dialogue-harness.md':'<path d="M20 10a8 8 0 0 0-14-4L3 9m0-6v6h6M4 14a8 8 0 0 0 14 4l3-3m0 6v-6h-6"/>',
  'memory-design.md':'<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 8h8m-8 4h8m-8 4h4M9 1v3m6-3v3M9 20v3m6-3v3"/>',
  'context-design.md':'<path d="m12 3 9 5-9 5-9-5Zm-9 9 9 5 9-5M3 16l9 5 9-5"/>',
};
const genericGlyph='<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9Zm0 0v6h6M8 13h8m-8 4h5"/>';
const navIcon=path=>`<svg class="engineering-doc-icon" viewBox="0 0 24 24" aria-hidden="true">${path}</svg>`;
export function documentLabel(doc) {
  return typeof doc.nav_title==='string'&&doc.nav_title.trim()?doc.nav_title.trim():doc.title;
}
export function documentRowHTML(doc,selected,{draft=false}={}) {
  const active=selected===doc.path;
  const badge=draft?'草稿':doc.spec_pending?(doc.generation?'待复核':'待对齐'):doc.design_status==='historical'?'历史':'';
  return `<button type="button" class="engineering-doc${active?' selected':''}" data-document="${esc(doc.path)}" aria-pressed="${active}"${active?' aria-current="page"':''} title="${esc(doc.title)}\n${esc(doc.path)}">${navIcon(coreGlyphs[doc.path]||genericGlyph)}<span class="engineering-doc-label">${esc(documentLabel(doc))}</span>${badge?`<small class="engineering-doc-badge">${badge}</small>`:''}</button>`;
}
export function catalogHTML(documents,categories,selected,{expanded={},searching=false}={}) {
  if(!documents.length)return '<p class="engineering-empty">没有匹配的文档</p>';
  const sorted=[...documents].sort((a,b)=>(Number.isFinite(a.nav_order)?a.nav_order:1000)-(Number.isFinite(b.nav_order)?b.nav_order:1000)||String(documentLabel(a)).localeCompare(String(documentLabel(b)),'zh-CN'));
  const core=sorted.filter(d=>d.nav_section==='core');
  const labels={'系统总览':'产品与规划','Harness 与工具':'工具与检索','验证与发布':'评测与发布'};
  const groups=categories.map(category=>{
    const rows=sorted.filter(d=>d.category===category&&d.nav_section!=='core');
    const opened=searching||((typeof expanded[category]==='boolean')?expanded[category]:rows.some(d=>d.path===selected));
    return rows.length?`<details class="engineering-group" data-group="${esc(category)}"${searching?' data-search="true"':''}${opened?' open':''}><summary><svg class="engineering-group-chevron" viewBox="0 0 16 16" aria-hidden="true"><path d="m6 4 4 4-4 4"/></svg><span>${esc(labels[category]||category)}</span><small>${rows.length}</small></summary><div class="engineering-group-docs">${rows.map(d=>documentRowHTML(d,selected)).join('')}</div></details>`:'';
  }).join('');
  return `${core.length?`<section class="engineering-core"><h3>核心设计</h3>${core.map(d=>documentRowHTML(d,selected)).join('')}</section>`:''}${groups?`<div class="engineering-directory-label">全部专题</div>${groups}`:''}`;
}
export function discussionReference(doc,selection='') {
  const text=(selection.trim()||doc.content).slice(0,12000);
  return `工程设计：${doc.title}\n文件：docs/${doc.path}\n${doc.draft?'底稿版本':'内容版本'}：${doc.digest||'尚未保存'}\n设计状态：${designStates[doc.design_status]||'待核对'}；实现状态：${implementationStates[doc.implementation_status]||'待验证'}\n${text.length<(selection.trim()||doc.content).length?'[文档节选]\n':''}\n${text}`;
}

export function alignmentRequest(doc) {
  return `对齐 LOLO 规格 docs/${doc.path}。请在 LOLO 仓库读取此文件的最新已保存版本，与上次核对的正文比较。按实际行为变化修改代码和测试，检查受影响的设计文档；只改文字时如实记录。完成验证后只登记已核对的文档。`;
}
