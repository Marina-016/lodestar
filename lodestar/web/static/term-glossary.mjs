// Small, reviewed AI glossary for zero-request hover definitions. No user memory.
// Definitions are paraphrases of the linked primary sources; no remote asset loads.
const attention='https://arxiv.org/html/1706.03762v7';
const entries=[
  {aliases:['KV cache','KV-cache'],full_name:'Key-Value Cache',chinese_name:'键值缓存',explanation:'生成下一个词时，复用之前各个词在注意力层中的键和值，避免反复计算。它用额外显存换取更快的生成速度。',example:'像把已经整理好的资料留在手边，下次接着读时不用从头整理。',source_url:'https://huggingface.co/docs/transformers/en/cache_explanation'},
  {aliases:['QKV'],full_name:'Query, Key, Value',chinese_name:'查询、键和值',explanation:'注意力机制里的三组表示。Q 与 K 用来计算相关程度，再按这个程度汇总 V 中的信息。',example:'Q 像检索问题，K 像资料索引，V 是实际取回的内容。',source_url:attention},
  {aliases:['MHA'],full_name:'Multi-Head Attention',chinese_name:'多头注意力',explanation:'同时运行多组注意力，让模型从不同的表示角度建立联系，再把各组结果组合起来。',example:'像几个人各从一个角度读同一段材料，最后合并发现。',source_url:attention},
  {aliases:['FFN'],full_name:'Feed-Forward Network',chinese_name:'前馈网络',explanation:'Transformer 中对每个位置分别进行特征变换的网络。在原始结构中，它由两层线性变换和中间的非线性激活组成。',example:'注意力负责从别处取信息，FFN 再加工当前位置的表示。',source_url:attention},
  {aliases:['RAG'],full_name:'Retrieval-Augmented Generation',chinese_name:'检索增强生成',explanation:'先检索与问题相关的资料，再把资料交给生成模型作为回答依据。资料的相关性和质量会影响回答效果。',example:'先查项目文档，再根据找到的段落回答，而不是只靠模型已有知识。',source_url:'https://arxiv.org/abs/2005.11401'},
  {aliases:['LoRA'],full_name:'Low-Rank Adaptation',chinese_name:'低秩适配',explanation:'冻结原模型的权重，训练额外的低秩矩阵来适配新任务，从而减少需要训练的参数量。',example:'保留大部分原模型，只学习一组小的增量来完成专项调整。',source_url:'https://arxiv.org/abs/2106.09685'},
];
export const glossaryAliases=entries.flatMap(e=>e.aliases);
const key=text=>text.toLowerCase().replace(/[-\s]+/g,' ');
// Recognize reviewed compound terms without treating every multiword selection as a term.
export function isGlossaryTerm(text){
  const term=key(text.trim().replace(/（/g,'(').replace(/）/g,')'));
  return entries.some(entry=>[
    ...entry.aliases,entry.full_name,entry.chinese_name,
    ...entry.aliases.map(alias=>`${entry.chinese_name}(${alias})`),
  ].some(name=>key(name)===term));
}

export function glossaryLookup(term,paragraph=''){
  const entry=entries.find(e=>e.aliases.some(a=>key(a)===key(term)));
  if(!entry)return null;
  // These are AI meanings, not a universal acronym dictionary. Ambiguity falls
  // through to the contextual model response instead of forcing an expansion.
  if(!/(注意力|大模型|语言模型|神经|推理|训练|微调|检索|生成|显存|transformer|attention|inference|fine.?tun|language model|neural|retriev|LLM|QKV)/i.test(paragraph))return null;
  if(/(不是|并非|不代表|不指|歧义|多义|另一种含义|not\s+(?:mean|refer)|ambiguous|different\s+meaning)/i.test(paragraph))return null;
  return {...entry,aliases:undefined,caveat:''};
}
export function hoverTermAt(text,offset){
  if(typeof text!=='string'||offset<0||offset>text.length)return null;
  const patterns=[...glossaryAliases.filter(a=>a.includes(' ')||a.includes('-')).map(a=>new RegExp('(?<![A-Za-z0-9_])'+a.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')+'(?![A-Za-z0-9_])','gi')),
    /(?<![A-Za-z0-9_])(?:[A-Z]{2,}[A-Za-z0-9]*(?:[-/][A-Za-z0-9]+)*|[A-Z][a-z]+[A-Z][A-Za-z0-9]*|[a-z][A-Z]{2,}[A-Za-z0-9]*)(?![A-Za-z0-9_])/g];
  for(const pattern of patterns)for(const match of text.matchAll(pattern)){
    const start=match.index,end=start+match[0].length;
    if(offset>=start&&offset<=end)return {text:match[0],start,end};
  }
  return null;
}
