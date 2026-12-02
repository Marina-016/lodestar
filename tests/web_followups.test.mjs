import test from 'node:test';
import assert from 'node:assert/strict';
import { splitModelFollowups, storedFollowups, visibleAnswer, nextStepsHTML } from '../lodestar/web/static/followups.mjs';

test('reads up to three model-authored follow-up prompts and removes the trailer', () => {
  const value = '这是实际回答。\n<!--lodestar-followups:{"items":[{"prompt":"请比较两个方案的实现代价。"},{"prompt":"请给我一个最小验证步骤。"}]}-->';
  const parsed = splitModelFollowups(value);
  assert.equal(parsed.answer, '这是实际回答。');
  assert.deepEqual(parsed.items.map((item) => item.prompt), ['请比较两个方案的实现代价。', '请给我一个最小验证步骤。']);
});

test('does not manufacture cards and hides an incomplete streamed trailer', () => {
  assert.deepEqual(storedFollowups(undefined), []);
  assert.deepEqual(splitModelFollowups('普通回答').items, []);
  assert.equal(visibleAnswer('回答正文\n<!--lodestar-followups:{"items":'), '回答正文');
  assert.equal(splitModelFollowups('回答\n<!--lodestar-followups:{bad}-->').answer, '回答\n<!--lodestar-followups:{bad}-->');
});


test('short action labels retain the full question and accept harmless trailer spacing',()=>{
  const text='具体回答。\n<!-- lodestar-followups : {"items":[{"label":"做个最小实验","prompt":"请针对当前的 KV cache 方案，设计一个最小延迟对比实验。"}]} -->';
  const result=splitModelFollowups(text);
  assert.equal(result.answer,'具体回答。');assert.equal(result.items[0].label,'做个最小实验');
  const html=nextStepsHTML(result.items,42);
  assert.ok(html.includes('data-next-prompt="请针对当前的 KV cache 方案'));
  assert.ok(html.includes('>做个最小实验</strong>'));
  assert.ok(html.includes('class="next-steps-label" aria-hidden="true">接下来可以'));
  assert.ok(html.includes('<small class="next-step-detail">请针对当前的 KV cache 方案'));
  assert.equal(nextStepsHTML(undefined,42),'');
});
test('suggestion markup is escaped, duplicates bounded, and invalid labels fall back to prompts',()=>{
  const items=[{label:'<img src=x>',prompt:'请解释这个方法。'},{label:'a'.repeat(33),prompt:'请设计验证实验。'},{prompt:'请比较备选方案。'},{prompt:'请解释这个方法。'}];
  const html=nextStepsHTML(items,'" onload="bad');
  assert.equal((html.match(/data-next-prompt=/g)||[]).length,3);
  assert.ok(!html.includes('<img'));assert.ok(html.includes('&lt;img'));
  assert.ok(html.includes('>请设计验证实验。</strong>'));
  assert.ok(!html.includes('data-id="" onload='));
});
test('bare generic questions do not show and a specific question can stand on its own',()=>{
  const generic=[{prompt:'请举个具体例子。'},{prompt:'看看适用边界'}];
  assert.equal(nextStepsHTML(generic,42),'');
  const prompt='强化学习的奖励算标签吗？';
  const html=nextStepsHTML([...generic,{label:'比较关键区别',prompt}],42);
  assert.equal((html.match(/data-next-prompt=/g)||[]).length,1);
  assert.ok(html.includes(`>${prompt}</strong>`));
  assert.ok(!html.includes('next-step-detail'));
});
test('hides the model presentation block while the answer streams',()=>{
  assert.equal(visibleAnswer('正文。\n\n### 下一步按钮：\n1. 看实'), '正文。');
});
test('a protocol example inside code stays answer data; a trailer after closed code works',()=>{
  const trailer='<!--lodestar-followups:{"items":[{"prompt":"请解释后续方案。"}]}-->';
  const sample='示例：\n```text\n'+trailer;
  assert.equal(splitModelFollowups(sample).answer,sample);assert.equal(visibleAnswer(sample),sample);
  const answer='代码示例：\n```python\nprint(1)\n```';
  assert.equal(splitModelFollowups(answer+'\n'+trailer).answer,answer);
  assert.equal(visibleAnswer('正文<!-- lodestar-followups : {"items":'),'正文');
});
