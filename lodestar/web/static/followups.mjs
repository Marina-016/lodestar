import { escape as esc } from "./markdown.mjs";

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
  return start === -1 || inCode(source,start) ? source : source.slice(0, start).trimEnd();
}

export function storedFollowups(value) {
  return validatedItems({ items: value });
}


export function nextStepsHTML(value,id){
  const items=storedFollowups(value).slice(0,2);
  if(!items.length)return '';
  return `<section class="next-steps" aria-label="推荐的下一步"><div class="next-steps-options">${items.map(step=>`<button type="button" class="next-step" data-id="${esc(id)}" data-next-prompt="${esc(step.prompt)}" title="${esc(step.prompt)}"><span class="next-step-prompt">${esc(step.label||step.prompt)}</span><span class="next-step-arrow" aria-hidden="true">↗</span></button>`).join('')}</div></section>`;
}
