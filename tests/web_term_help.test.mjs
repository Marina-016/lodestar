import test from 'node:test';
import assert from 'node:assert/strict';
import {explainable,explanationHTML,matchesExplanation} from '../lodestar/web/static/term-help.mjs';
test('short acronyms and technical phrases are eligible; long passages remain quote-only',()=>{
  for(const word of ['Q','QKV','KV cache','RMSNorm','检索增强生成'])assert.ok(explainable(word));
  for(const word of ['', '   ','。！？','x'.repeat(161)])assert.ok(!explainable(word));
});
test('full names, definitions and ambiguity notes are inert text',()=>{
  const html=explanationHTML({full_name:'<img src=x onerror=bad>',chinese_name:'"<script>',explanation:'<svg onload=bad>',example:'<iframe>',caveat:'上下文不足，无法确定具体全称。'});
  assert.ok(!html.includes('<img')&&!html.includes('<script>')&&!html.includes('<iframe>'));
  assert.ok(html.includes('&lt;img')&&html.includes('上下文不足'));
});
test('a non-acronym does not acquire a fabricated full-name row',()=>{
  const html=explanationHTML({full_name:'',chinese_name:'',explanation:'说明',example:'',caveat:''});
  assert.ok(!html.includes('term-full-name')&&!html.includes('term-example'));
});


test('hover identifies acronym boundaries and the whole KV cache phrase',async()=>{
  const {hoverTermAt}=await import('../lodestar/web/static/term-glossary.mjs');
  assert.equal(hoverTermAt('用QKV计算相关性',2).text,'QKV');
  assert.equal(hoverTermAt('复用 KV cache 提高推理速度',7).text,'KV cache');
  assert.equal(hoverTermAt('使用 LoRA 微调',5).text,'LoRA');
  assert.equal(hoverTermAt('ordinary English words',5),null);
  assert.equal(hoverTermAt('snake_case_variable',5),null);
});
test('local definitions are immediate, sourced and restricted to their AI meaning',async()=>{
  const {glossaryLookup}=await import('../lodestar/web/static/term-glossary.mjs');
  const local=glossaryLookup('QKV','自注意力用 QKV 匹配与聚合信息。');
  assert.equal(local.full_name,'Query, Key, Value');assert.ok(local.source_url.startsWith('https://arxiv.org/'));
  assert.equal(glossaryLookup('NAS','NAS 有多个含义。'),null);
  assert.equal(glossaryLookup('RAG','The rag is an old cloth.'),null);
  assert.equal(glossaryLookup('QKV','这里的 QKV 并非注意力里的含义。'),null);
});

test('ordinary sentences and paragraphs stay quote-only, even below the API size limit',()=>{
  const passages=[
    '这是一段普通正文，选中后应该只提供引用，不要自动发起解释。',
    '这里是一整句话而不是需要解释的技术名词',
    'This passage contains several ordinary words selected for quoting',
    'A complete sentence.',
    '先看结论。再看证据。',
    'QKV\nRAG',
    'x'.repeat(49),
  ];
  for(const passage of passages){assert.ok(passage.length<=160);assert.equal(explainable(passage),false,passage);}
  for(const term of ['multi-head attention','retrieval-augmented generation','检索增强生成（RAG）','C++'])
    assert.equal(explainable(term),true,term);
});

test('even a short unpunctuated sentence stays quote-only',()=>{
  for(const sentence of ['我懂了','模型会变慢','请继续','这很重要','We agree','It works','This is slow','QKV helps','RAG 能检索','KV cache 会占显存'])
    assert.equal(explainable(sentence),false,sentence);
  for(const word of ['注意力','上下文','verifier','QKV','RMSNorm','KV cache','multi-head attention','检索增强生成（RAG）'])
    assert.equal(explainable(word),true,word);
});

test('remote definitions must match the selected word, answer and chat before display or caching',()=>{
  const selected={item:'main',messageId:7,text:'verifier'};
  const response={item:'main',message_id:7,term:'verifier'};
  assert.equal(matchesExplanation(response,selected),true);
  for(const changed of [{term:'MoE'},{message_id:8},{item:'other'},{term:undefined}])
    assert.equal(matchesExplanation({...response,...changed},selected),false);
});
