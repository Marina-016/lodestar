import {extractMath} from './math.mjs';
// Small safe Markdown renderer. Raw HTML is always text; links allow HTTP(S) only.
export const escape = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
export function safeUrl(value) {
  try {
    const u = new URL(value);
    return ["http:", "https:"].includes(u.protocol) ? u.href : "";
  } catch {
    return "";
  }
}
export function displayHost(value) {
  const safe = safeUrl(value);
  if (!safe) return "";
  return new URL(safe).hostname.replace(/^www\./, "");
}
function isRawUrl(value) {
  return /^https?:\/\/\S+$/i.test(String(value || "").trim());
}
const sourceNames = new Map([
  ['arxiv.org', 'arXiv'], ['export.arxiv.org', 'arXiv'],
  ['github.com', 'GitHub'], ['openreview.net', 'OpenReview'],
  ['huggingface.co', 'Hugging Face'], ['doi.org', 'DOI'],
]);
function sourceLabel(url, label) {
  const host = displayHost(url), name = sourceNames.get(host) || host;
  const plain = String(label || '').replace(/\s+/g, '').toLowerCase();
  const hosts = new Set([host, name, new URL(url).hostname].map(v => v.replace(/\s+/g, '').toLowerCase()));
  const generic = !plain || isRawUrl(label) || hosts.has(plain) ||
    ['打开来源','查看来源','打开链接','查看原文','阅读原文','论文链接','原文链接','原文','来源','链接','source','link'].some(prefix =>
      plain === prefix || [...hosts].some(h => [prefix+h,prefix+':'+h,prefix+'：'+h].includes(plain)));
  return {host, name:generic ? name : label, compact:generic};
}
function externalLink(url, label) {
  const {host, name, compact} = sourceLabel(url, label);
  const paper = ['arxiv.org','export.arxiv.org'].includes(host) ? new URL(url).pathname.match(/^\/(?:abs|pdf)\/(.+?)(?:\.pdf)?$/)?.[1] : '';
  const destination = host + (paper ? ' · '+paper : '');
  return `<a class="inline-source-link" data-link-style="${compact ? 'source' : 'text'}" href="${escape(url)}" target="_blank" rel="noopener noreferrer" title="${escape(destination)} · 在新标签页打开" aria-label="${escape(name)}，打开外部来源：${escape(destination)}"><span>${escape(name)}</span><svg class="source-link-arrow" viewBox="0 0 16 16" width="12" height="12" aria-hidden="true" focusable="false"><path d="M4 12 12 4M5 4h7v7"/></svg></a>`;
}
// Presentation-only cleanup of a standalone link row; never rewrite stored text.
function linkRow(text) {
  const match = text.match(/^\s*(?:\*\*(?:论文链接|原文链接|来源链接|链接|来源)(?:\*\*\s*[:：]|\s*[:：]\*\*)|(?:论文链接|原文链接|来源链接|链接|来源)\s*[:：])\s*(.+?)\s*$/);
  if (!match) return text;
  let body = match[1];
  if (body.startsWith('**') && body.endsWith('**')) body = body.slice(2,-2);
  if (body.startsWith('<') && body.endsWith('>')) body = body.slice(1,-1);
  const named = body.match(/^\[[^\]\n]+\]\(([^\s)]+)\)$/);
  return safeUrl(named ? named[1] : body) ? body : text;
}
function localHistoryUrl(value) {
  if(typeof value!=="string" || !value.startsWith("/history?")) return "";
  const params=new URLSearchParams(value.slice(9));
  return [...params.keys()].every(k=>["item","message"].includes(k)) && /^[a-zA-Z0-9_-]+$/.test(params.get("item") || "") && /^[1-9][0-9]*$/.test(params.get("message") || "") ? value : "";
}
function inline(text, links) {
  const token =
    /(`[^`\n]+`|\*\*(?:[^*]|\*(?!\*))+\*\*|(?<![=\\A-Za-z0-9_])==(?=[^\s=])(?:(?!==)[^\n])+?(?<![\s=])==(?!=|[A-Za-z0-9_])|<\[[^\]\n]+\]\([^\s)]+\)>|<https?:\/\/[^\s<>]+>|\[[^\]\n]+\]\([^\s)]+\)|https?:\/\/[^\s<>]+)/g;
  let out = "",
    cursor = 0;
  for (const match of text.matchAll(token)) {
    out += escape(text.slice(cursor, match.index)).replaceAll("\n","<br>");
    const part = match[0];
    if (part.startsWith("`"))
      out += `<code>${escape(part.slice(1, -1))}</code>`;
    else if (part.startsWith("**"))
      out += `<strong>${inline(part.slice(2, -2), links)}</strong>`;
    else if (part.startsWith("=="))
      out += `<mark class="answer-highlight">${inline(part.slice(2, -2), links)}</mark>`;
    else {
      const link = part.startsWith("<") && part.endsWith(">") ? part.slice(1,-1) : part;
      let label = link,
        url = link;
      if (link.startsWith("[")) {
        const p = link.lastIndexOf("](");
        label = link.slice(1, p);
        url = link.slice(p + 2, -1);
      }
      const safe = safeUrl(url) || localHistoryUrl(url);
      if (safeUrl(safe)) links?.push(safe);
      out += safe
        ? safeUrl(safe)
          ? externalLink(safe, label)
          : `<a href="${escape(safe)}">${escape(isRawUrl(label) ? "查看记录" : label)}</a>`
        : escape(label);
    }
    cursor = match.index + part.length;
  }
  return out + escape(text.slice(cursor)).replaceAll("\n","<br>");
}
function listItem(line) {
  const match=/^[ \t]*(?:([-*+])|(\d{1,9})[.)、．])[ \t]+(.*)$/.exec(line);
  return match ? {ordered:!!match[2],start:Number(match[2]||1),text:match[3]} : null;
}
function tableCells(line) {
  const text=line.trim(), cells=[''];
  for(let i=0;i<text.length;i++){
    const char=text[i];
    if(char==='\\' && (text[i+1]==='|' || text[i+1]==='\\')) cells[cells.length-1]+=text[++i];
    else if(char==='|') cells.push('');
    else cells[cells.length-1]+=char;
  }
  if(text.startsWith('|')) cells.shift();
  if(text.endsWith('|') && cells.at(-1)==='') cells.pop();
  return cells.map(cell=>cell.trim());
}
export function markdown(source, links = null, blocks = null) {
  const renderInline = (text) => inline(linkRow(text), links);
  const math=extractMath(source);
  const lines = math.source
    .replace(/\r/g, "")
    .split("\n");
  let out = "",
    p = [], paragraphStart = 0;
  const append = (html, start, end, extra, editableHtml = html) => {
    out += html;
    blocks?.push({...extra, source:math.restoreSource(lines.slice(start,end).join("\n")), html:math.restoreEditable(editableHtml)});
  };
  const flush = () => {
    if (p.length) {
      append(`<p>${inline(p.map(linkRow).join("\n"),links)}</p>`,paragraphStart,paragraphStart+p.length);
      p = [];
    }
  };
  for (let i = 0; i < lines.length; i++) {
    const startLine = i, line = lines[i];
    if (/^```/.test(line)) {
      flush();
      const diagram = /^```mermaid\s*$/i.test(line);
      let code = [], html;
      while (++i < lines.length && !/^```/.test(lines[i])) code.push(lines[i]);
      if (diagram && i >= lines.length) {
        html = '<div class="diagram-pending" role="status">图表生成中…</div>';
      } else if (diagram) {
        const source = code.join('\n');
        const type = source.trim().split(/\s/)[0];
        const label = ({mindmap:'层级图',sequenceDiagram:'时序图',classDiagram:'结构图',erDiagram:'关系图'})[type] || '流程图';
        html = `<figure class="diagram-card"><div class="diagram-toolbar"><strong>${label}</strong><div><button type="button" data-diagram-action="expand" disabled>放大查看</button><button type="button" data-diagram-action="copy">复制代码</button><button type="button" data-diagram-action="svg" disabled>下载 SVG</button><button type="button" data-diagram-action="png" disabled>下载 PNG</button></div></div><div class="diagram-preview"></div><figcaption class="diagram-status" role="status">回答完成后显示图表</figcaption><details class="diagram-code"><summary>查看图表代码</summary><pre><code>${escape(source)}</code></pre></details></figure>`;
      } else html = `<pre><code>${escape(code.join("\n"))}</code></pre>`;
      append(html,startLine,i+1);
    } else if (/^#{1,4}\s/.test(line)) {
      flush();
      const m = line.match(/^(#{1,4})\s+(.*)$/);
      append(`<h${m[1].length}>${renderInline(m[2])}</h${m[1].length}>`,i,i+1);
    } else if (/^\s*[-*_]{3,}\s*$/.test(line)) {
      flush();
      append("<hr>",i,i+1);
    } else if (
      line.includes("|") &&
      i + 1 < lines.length &&
      /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)+\|?\s*$/.test(lines[i + 1])
    ) {
      flush();
      let html =
        '<div class="table-wrap"><table><thead><tr>' +
        tableCells(line)
          .map((c) => `<th>${renderInline(c)}</th>`)
          .join("") +
        "</tr></thead><tbody>";
      i++;
      while (i + 1 < lines.length && lines[i + 1].includes("|"))
        html +=
          "<tr>" +
          tableCells(lines[++i])
            .map((c) => `<td>${renderInline(c)}</td>`)
            .join("") +
          "</tr>";
      const table = blocks && {
        tableRows: [lines[startLine],...lines.slice(startLine+2,i+1)].map(row=>tableCells(row).map(math.restoreSource)),
        divider: lines[startLine+1],
      };
      append(html+"</tbody></table></div>",startLine,i+1,table);
    } else if (listItem(line)) {
      flush();
      const first=listItem(line),tag=first.ordered?'ol':'ul';
      const start=first.ordered&&first.start!==1?` start="${first.start}"`:'';
      const sameList=item=>item&&item.ordered===first.ordered;
      let html=`<${tag}${start}>`;
      while(i<lines.length){
        const item=listItem(lines[i]);
        if(!sameList(item))break;
        html+=`<li>${renderInline(item.text)}</li>`;
        i++;
        // Blank lines separate loose items, not independent lists starting at 1.
        const gap=i;
        while(i<lines.length&&!lines[i].trim())i++;
        if(i>gap&&!sameList(listItem(lines[i]||''))){i=gap;break;}
      }
      i--;
      append(html+`</${tag}>`,startLine,i+1);
    } else if (/^ {0,3}>/.test(line)) {
      flush();
      const quoted = [];
      while (i < lines.length && /^ {0,3}>/.test(lines[i])) {
        quoted.push(lines[i].replace(/^ {0,3}>[ \t]?/, ""));
        i++;
      }
      i--;
      // A copied prompt is often one multi-line quote. Reparse its contents so
      // headings, dividers and fenced code remain structural rather than raw text.
      const inner = quoted.join("\n");
      const children = blocks ? [] : null;
      const html = markdown(inner, links, children);
      append(`<blockquote>${html}</blockquote>`,startLine,i+1,{children},
        blocks ? `<blockquote>${children.map(block=>block.html).join("")}</blockquote>` : undefined);
    } else if (!line.trim()) flush();
    else {
      if (!p.length) paragraphStart = i;
      p.push(line);
    }
  }
  flush();
  return math.restore(out);
}

// Use the same parser as the displayed answer; code samples are not citations.
export function linkedUrls(source) {
  const links = [];
  markdown(source, links);
  return [...new Set(links)];
}
