import { escape as esc } from "./markdown.mjs";
import { icon } from "./ui.mjs";

// Optional response metadata emitted by the model. The host validates and stores
// it; this copy also keeps an in-progress streaming trailer out of the answer.
const TRAILER = /(?:\r?\n)?<!--\s*lodestar-followups\s*:\s*(\{[\s\S]*?\})\s*-->\s*$/i;
const INCOMPLETE_TRAILER = /<!--\s*lodestar-followups\s*:/i;

function validatedItems(value) {
  const raw = value?.items;
  if (!Array.isArray(raw)) return [];
  const seen = new Set();
  const items = [];
  for (const item of raw) {
    const prompt = typeof item?.prompt === "string" ? item.prompt.trim() : "";
    const key = prompt.toLocaleLowerCase();
    if (prompt.length < 4 || prompt.length > 400 || prompt.includes("<!--") || seen.has(key)) continue;
    seen.add(key);
    const label=typeof item.label==='string'?item.label.trim():'';
    items.push(label&&label.length<=32&&!label.includes('\n')&&!label.includes('<!--')?{prompt,label}:{prompt});
    if (items.length === 3) break;
  }
  return items;
}

function inCode(source,index){
  const prefix=source.slice(0,index);
  return (prefix.match(/^\s*```/gm)||[]).length%2===1 || prefix.split('\n').at(-1).split('`').length%2===0;
}
export function splitModelFollowups(text) {
  const source = String(text ?? "");
  const match = source.match(TRAILER);
  if (!match || inCode(source,source.indexOf('<!--',match.index))) return { answer: source, items: [] };
  try {
    const items = validatedItems(JSON.parse(match[1]));
    const answer = source.slice(0, match.index).trimEnd();
    return answer && items.length ? { answer, items } : { answer: source, items: [] };
  } catch {
    return { answer: source, items: [] };
  }
}

export function visibleAnswer(text) {
  const source = String(text ?? "");
  const parsed = splitModelFollowups(source);
  if (parsed.answer !== source) return parsed.answer;
  const start = source.search(INCOMPLETE_TRAILER);
  if(start!==-1&&!inCode(source,start))return source.slice(0,start).trimEnd();
  const heading=source.match(/(?:^|\r?\n)[ \t]*(?:#{2,4}[ \t]+)?(?:\*\*)?下一步按钮[：:](?:\*\*)?[ \t]*(?:\r?\n|$)/u);
  return heading&&heading.index>0&&!inCode(source,heading.index+1)?source.slice(0,heading.index).trimEnd():source;
}

export function storedFollowups(value) {
  return validatedItems({ items: value });
}

const GENERIC_QUESTION = /^(?:请\s*)?(?:继续|再讲讲|展开讲讲|(?:用例子说明|举(?:个|一个)?(?:具体)?例子|走一遍具体例子)(?:说明)?|核对原文(?:依据)?|比较关键区别|看(?:看|一下)适用边界|比较两条路线|继续落到下一步|核对关键依据)$/u;

export function nextStepsHTML(value,id){
  const items=storedFollowups(value).filter(({prompt})=>!GENERIC_QUESTION.test(prompt.replace(/[。？?！!]+$/u,'')));
  if(!items.length)return '';
  return `<section class="next-steps" aria-label="接下来可以"><span class="next-steps-label" aria-hidden="true">接下来可以</span><div class="next-steps-options">${items.map(({label,prompt})=>{
    const title=label&&!GENERIC_QUESTION.test(label.replace(/[。？?！!]+$/u,''))?label:prompt;
    const detail=title!==prompt?`<small class="next-step-detail">${esc(prompt)}</small>`:'';
    return `<button type="button" class="next-step" data-id="${esc(id)}" data-next-prompt="${esc(prompt)}" title="${esc(prompt)}"><span class="next-step-copy"><strong class="next-step-prompt">${esc(title)}</strong>${detail}</span><span class="next-step-arrow" aria-hidden="true">${icon('arrow')}</span></button>`;
  }).join('')}</div></section>`;
}
