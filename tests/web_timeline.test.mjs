import test from "node:test";
import assert from "node:assert/strict";
import { beginsNewChat, timestampLabel, sessionDateLabel, pendingNewChat, initializeChatBoundaryPreview } from "../lodestar/web/static/timeline.mjs";

const at = (hour) => new Date(Date.UTC(2026, 10, 9, hour)).toISOString();

test("a main-chat user message after two idle hours starts a visual new-chat segment", () => {
  const previous = { role: "assistant", created_at: at(0) };
  assert.equal(beginsNewChat(previous, { role: "user", created_at: at(1) }, "main"), false);
  assert.equal(beginsNewChat(previous, { role: "user", created_at: at(2) }, "main"), true);
  assert.equal(beginsNewChat(previous, { role: "assistant", created_at: at(25) }, "main"), false);
  assert.equal(beginsNewChat(previous, { role: "user", created_at: at(25) }, "task-1"), false);
  assert.equal(beginsNewChat(previous, { role: "user", created_at: "not-a-date" }, "main"), false);
});

test("timestamps are absent rather than guessed when source data is invalid", () => {
  assert.equal(timestampLabel("not-a-date"), "");
  assert.notEqual(timestampLabel(at(0)), "");
});

test('a two-hour boundary is visible before a new user message is submitted',()=>{
  const previous={role:'assistant',created_at:at(0)};
  assert.equal(pendingNewChat(previous,'main',Date.parse(at(2))-1),false);
  assert.equal(pendingNewChat(previous,'main',Date.parse(at(2))),true);
  assert.equal(pendingNewChat(previous,'main',Date.parse(at(3))),true);
  assert.equal(beginsNewChat(previous,{role:'user',created_at:at(3)},'main'),true);
});
test('empty, task, invalid and future-dated histories do not preview a new chat',()=>{
  for(const previous of [null,undefined,{created_at:'bad'},{created_at:at(4)}])
    assert.equal(pendingNewChat(previous,'main',Date.parse(at(2))),false);
  assert.equal(pendingNewChat({created_at:at(0)},'task-1',Date.parse(at(3))),false);
  assert.equal(pendingNewChat({created_at:at(0)},'main',NaN),false);
});

test('a boundary layout change requests following once without rewriting typing or reading state',()=>{
  const before={window:globalThis.window,document:globalThis.document};
  globalThis.window=new EventTarget();globalThis.document=new EventTarget();
  const element={hidden:true,innerHTML:'',replaceChildren(){this.innerHTML='';}};
  const context={previous:{created_at:new Date(Date.now()-3*60*60*1000).toISOString()},itemId:'main',busy:false};
  let layouts=0,view;
  try{
    view=initializeChatBoundaryPreview({element,getContext:()=>context,renderDivider:()=>'<span>新对话</span>',onLayout:()=>layouts++});
    assert.equal(element.hidden,false);assert.equal(layouts,1);
    view.update();assert.equal(layouts,1);
    context.busy=true;view.update();assert.equal(element.hidden,true);assert.equal(layouts,2);
    context.busy=false;view.update();assert.equal(element.hidden,false);assert.equal(layouts,3);
  }finally{
    view?.destroy();
    for(const [name,value] of Object.entries(before)){if(value===undefined)delete globalThis[name];else globalThis[name]=value;}
  }
});

// Persisted SQLite UTC and explicit ISO times must label the same instant.
test('gap dividers include a local clock time without reinterpreting SQLite UTC',()=>{
  assert.equal(sessionDateLabel('2026-11-23 02:08:00'),sessionDateLabel('2026-11-23T02:08:00Z'));
  assert.match(sessionDateLabel('2026-11-23T02:08:00Z'),/\d{2}:\d{2}/);
});
