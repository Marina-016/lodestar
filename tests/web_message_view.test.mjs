import test from 'node:test';
import assert from 'node:assert/strict';
import {assistantHTML,replyBody,userMessage} from '../lodestar/web/static/message-view.mjs';
import {markdown} from '../lodestar/web/static/markdown.mjs';
import {referenceHTML,quoteMarkdown} from '../lodestar/web/static/quote.mjs';

test('quotes keep emphasis across lines, including selections, without activating reference markup',()=>{
 const text='**第一行\n第二行** 和 `**代码**` <img src=x>';
 const quote=quoteMarkdown(text);
 assert.match(replyBody(quote).html,/<blockquote><p><strong>第一行<br>第二行<\/strong> 和 <code>\*\*代码\*\*<\/code>/);
 assert.match(markdown('  > **A * B**'),/<blockquote><p><strong>A \* B<\/strong>/);
 assert.match(referenceHTML(quote,true),/^<strong>第一行 第二行<\/strong> 和 `\*\*代码\*\*` &lt;img/);
 const sent=userMessage({id:1,content:'问题',metadata:{reference_text:quote+'\n> https://example.org'}});
 assert.match(sent,/<strong>第一行\n&gt; 第二行<\/strong>/);
 assert.doesNotMatch(sent,/<img|<a href/);
 assert.doesNotMatch(referenceHTML('```js\n**代码**\n```'),/<strong>/);
});

test('short and medium replies use compact bubbles and structured or long replies use reading layout',()=>{
 const short='好的，==我记下了==。';
 const medium=Array.from({length:5},()=> '这是关于论文评测的一段解释。需要说明条件和结果，方便比较两种方案。').join('\n\n');
 const long='这是关于论文评测的一段解释。'.repeat(23);
 const structured=['# 研究问题\n## 数据与方法\n这里是正文', '| 方法 | 结果 |\n| --- | --- |\n| 甲 | 乙 |',
  '```mermaid\nflowchart LR\n A[输入] --> B[输出]\n```', '```mermaid\nflowchart LR'];
 assert.equal(replyBody(short).layout,'answer-bubble');
 assert.equal(replyBody(medium).layout,'answer-bubble');
 assert.equal(replyBody(medium,{streaming:true}).layout,'');
 assert.equal(replyBody(long).layout,'answer-reading');
 for(const text of structured)assert.equal(replyBody(text).layout,'answer-reading');
 const message={role:'assistant',kind:'text',id:5,content:short};
 assert.match(assistantHTML({text:short,id:5,message,messages:[message]}),/class="answer answer-bubble"/);
 assert.match(assistantHTML({text:structured[0],messages:[]}),/class="answer answer-reading"><h1>/);
 assert.doesNotMatch(assistantHTML({text:'',messages:[]}),/answer-(bubble|reading)/);
 assert.doesNotMatch(assistantHTML({text:short,error:true,messages:[]}),/answer-(bubble|reading)/);
});

test('streamed headings skip the temporary bubble for an incomplete opening marker',()=>{
 for(const text of ['#','##','## '])assert.equal(replyBody(text,{streaming:true}),null);
 assert.equal(replyBody('## 方法',{streaming:true}).layout,'answer-reading');
 assert.equal(replyBody('#42',{streaming:true}).layout,'');
 assert.equal(replyBody('#').html,'<p>#</p>');
});

test('model-selected highlights render in streaming and saved answers',()=>{
 const content='结论是==先验证口径==，再做 **横向比较**。';
 const message={id:3,role:'assistant',kind:'text',content,metadata:{}};
 for(const id of ['draft',message.id]){
  const html=assistantHTML({text:content,id,message,messages:[message],referenceCount:0});
  assert.match(html,/<mark class="answer-highlight">先验证口径<\/mark>/);
  assert.match(html,/<strong>横向比较<\/strong>/);
 }
 assert.doesNotMatch(markdown('还没写完的==短语'),/<mark/);
});
test('highlight syntax works in table cells and escapes unsafe text without touching code',()=>{
 const table=markdown('| 方案 | 结论 |\n| --- | --- |\n| 甲 | ==优先验证== |');
 assert.match(table,/<td><mark class="answer-highlight">优先验证<\/mark><\/td>/);
 assert.match(markdown('==<img src=x onerror=boom>=='),/<mark class="answer-highlight">&lt;img src=x onerror=boom&gt;<\/mark>/);
 assert.doesNotMatch(markdown('`==代码==`，a==b==c，\\==字面标记=='),/<mark/);
});
test('a saved paper note receipt opens the exact clip using host IDs',()=>{
 const message={id:1,role:'assistant',kind:'text',content:'整理好了'};
 const receipts=[{action:'paper_note',status:'ready',id:31,paper_id:14,title:'<要点>',url:'https://untrusted.example'}];
 const html=assistantHTML({text:message.content,id:message.id,message,messages:[message],receipts});
 assert.match(html,/href="\/papers\?paper=14&amp;clip=31">已保存学习笔记 · &lt;要点&gt;/);
 assert.doesNotMatch(html,/untrusted\.example/);
});
test('user messages render references inertly and respect current busy state without globals',()=>{
 const message={id:1,content:'<script>bad()</script>',metadata:{reference_text:'<img src=x>'}};
 const idle=userMessage(message,false),busy=userMessage(message,true);
 assert.ok(idle.includes('delete-message'));assert.ok(!busy.includes('delete-message'));
 assert.ok(idle.includes('&lt;script&gt;'));assert.ok(!idle.includes('<img'));
});
test('only the latest completed answer offers actionable followups and host receipts',()=>{
 const first={id:1,role:'assistant',content:'First',metadata:{suggested_prompts:[{prompt:'强化学习的奖励算标签吗？'}]}};
 const later={id:2,role:'user',content:'New question'};
 const render=(messages,isBusy=false)=>assistantHTML({text:first.content,id:first.id,message:first,messages,isBusy,referenceCount:2,receipts:[{action:'local_file',id:'receipt',path:'main.py'}]});
 assert.ok(render([first]).includes('data-next-prompt='));assert.ok(!render([first,later]).includes('data-next-prompt='));
 assert.ok(!render([first],true).includes('data-next-prompt='));assert.ok(render([first]).includes('data-local-change="receipt"'));
});
test('a long answer with headings and paper sources needs an actual model-authored choice',()=>{
 const message={id:2,role:'assistant',content:'## 几种学习机制\n'+'V-JEPA 2 用遮蔽的视频片段学习目标表征。'.repeat(30),
  metadata:{referenced_papers:[{title:'V-JEPA 2'}],source_details:[{title:'V-JEPA 2'}]}};
 const messages=[{id:1,role:'user',content:'除了自监督，还有哪几种学习机制？'},message];
 const html=assistantHTML({id:2,text:message.content,message,messages,isBusy:false});
 assert.ok(html.includes('几种学习机制'));
 assert.ok(!html.includes('next-steps'));
});
test('interrupted content stays resumable and metadata never becomes executable markup',()=>{
 const message={id:7,role:'assistant',kind:'cancelled',metadata:{partial_answer:'Saved prose',suggested_prompts:[{prompt:'Never offer a followup on this stopped answer.'}]}};
 const html=assistantHTML({text:'',id:7,message,messages:[message],isBusy:false,referenceCount:0,receipts:[]});
 assert.ok(html.includes('Saved prose'));assert.ok(html.includes('continue-answer'));assert.ok(!html.includes('data-next-prompt='));
 const unsafe=userMessage({id:'" onload="bad',content:'safe'},false);assert.ok(!unsafe.includes('data-id="" onload='));
});

test('a retired reply retains its prose but offers no continuation or stale instructions', () => {
 for (const kind of ['error', 'cancelled']) {
  const message={id:7,role:'assistant',kind,metadata:{partial_answer:'Saved prose',model_error:{code:'truncated'}}};
  const options={text:'',id:7,message,messages:[message],isBusy:false,referenceCount:0,receipts:[]};
  const retired=assistantHTML({...options,historyAfter:7});
  assert.ok(retired.includes('Saved prose'));
  assert.ok(retired.includes('请重新提问'));
  assert.ok(!retired.includes('continue-answer'));
  assert.ok(!retired.includes('可以点「继续生成」'));
  assert.ok(assistantHTML({...options,historyAfter:6}).includes('continue-answer'));
 }
});
