import test from 'node:test';
import assert from 'node:assert/strict';
import {assistantHTML,userMessage} from '../lodestar/web/static/message-view.mjs';
test('user messages render references inertly and respect current busy state without globals',()=>{
 const message={id:1,content:'<script>bad()</script>',metadata:{reference_text:'<img src=x>'}};
 const idle=userMessage(message,false),busy=userMessage(message,true);
 assert.ok(idle.includes('delete-message'));assert.ok(!busy.includes('delete-message'));
 assert.ok(idle.includes('&lt;script&gt;'));assert.ok(!idle.includes('<img'));
});
test('only the latest completed answer offers actionable followups and host receipts',()=>{
 const first={id:1,role:'assistant',content:'First',metadata:{suggested_prompts:[{label:'查看例子',prompt:'请针对刚才的方法给出一个具体例子。'}]}};
 const later={id:2,role:'user',content:'New question'};
 const render=(messages,isBusy=false)=>assistantHTML({text:first.content,id:first.id,message:first,messages,isBusy,referenceCount:2,receipts:[{action:'local_file',id:'receipt',path:'main.py'}]});
 assert.ok(render([first]).includes('data-next-prompt='));assert.ok(!render([first,later]).includes('data-next-prompt='));
 assert.ok(!render([first],true).includes('data-next-prompt='));assert.ok(render([first]).includes('data-local-change="receipt"'));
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
  assert.ok(retired.includes('上下文已失效'));
  assert.ok(!retired.includes('continue-answer'));
  assert.ok(!retired.includes('可以点「继续生成」'));
  assert.ok(assistantHTML({...options,historyAfter:6}).includes('continue-answer'));
 }
});
