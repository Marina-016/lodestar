import test from 'node:test';
import assert from 'node:assert/strict';
import { streamDisplay } from '../lodestar/web/static/stream.mjs';

test('network batches render progressively without splitting emoji and stop cleanly', () => {
  let nextId = 0;
  const frames = new Map(), rendered = [];
  const display = streamDisplay(text => rendered.push(text), {
    schedule: cb => { frames.set(++nextId, cb); return nextId; },
    cancel: id => frames.delete(id),
  });
  const text = '新的内容🙂'.repeat(15);
  display.update(text);
  for (let time = 40; frames.size && time < 4000; time += 40) {
    const batch = [...frames.values()]; frames.clear();
    for (const cb of batch) cb(time);
  }
  assert.ok(rendered.length > 1);
  assert.ok(rendered[0].length < text.length);
  assert.equal(rendered.at(-1), text);
  assert.ok(rendered.every(value => text.startsWith(value) && !/[\uD800-\uDBFF]$/.test(value)));
  display.update(text + '追加');
  display.stop();
  assert.equal(frames.size, 0);
});

test('returning from reading above plays the buffered tail gradually',()=>{
  const frames=new Map(),rendered=[];let id=0;
  const display=streamDisplay(text=>rendered.push(text),{
    schedule:cb=>{frames.set(++id,cb);return id;},cancel:id=>frames.delete(id),
  });
  display.update('最初的正文');
  display.pause();
  assert.equal(frames.size,0);
  display.update('最初的正文🙂更多内容');display.update('最初的正文🙂更多内容\n完整的尾部');
  assert.equal(frames.size,0);assert.equal(rendered.length,0);
  display.resume();
  const [frame]=frames.values();frames.clear();frame(30);
  assert.deepEqual(rendered,['最']);
  display.stop();display.pause();display.resume();
  assert.equal(rendered.length,1);
});

test('a finished reply plays the last network batch without a full-text jump',async()=>{
  const frames=new Map(),rendered=[];let next=0;
  const display=streamDisplay(text=>rendered.push(Array.from(text).length),{
    schedule:cb=>{frames.set(++next,cb);return next;},cancel:id=>frames.delete(id),
  });
  const text='最后一个批次🙂'.repeat(50);
  display.update(text);
  let drained=false;
  const done=display.drain().then(()=>{drained=true;});
  for(let now=0;frames.size;now+=33) {
    const batch=[...frames.values()];frames.clear();
    batch.forEach(cb=>cb(now));
  }
  assert.equal(drained,false);
  await done;
  assert.equal(rendered.at(-1),Array.from(text).length);
  assert.ok(rendered.length>25);
  assert.ok(rendered.every((length,index)=>length-(rendered[index-1]||0)<=12));
});
test('returning before the first token preserves the waiting card',()=>{
  const rendered=[];
  const display=streamDisplay(text=>rendered.push(text),{schedule:()=>1,cancel:()=>{}});
  display.pause();display.resume();
  assert.deepEqual(rendered,[]);
  display.stop();
});

test('a long completed response catches up within 36 frames without losing characters',async()=>{
  let frame,count=0,shown='';
  const stream=streamDisplay(t=>{shown=t;count++},{schedule:cb=>{frame=cb;return 1;},cancel:()=>{}});
  const text='效率🙂'.repeat(5000);
  stream.update(text.slice(0,100));frame(0);
  stream.update(text);
  const done=stream.drain();
  for(let i=1;i<=36;i++)frame(40*i);
  await done;
  assert.equal(shown,text);
  assert.ok(count<=37);
});

test('stream correction replaces painted text even after appending a new batch',()=>{
  let frame,shown;
  const stream=streamDisplay(t=>shown=t,{schedule:cb=>{frame=cb;return 1;},cancel:()=>{}});
  stream.update('abc');frame(0);frame(40);
  stream.update('改');stream.update('改好');frame(80);
  assert.equal(shown,'改好');
});
