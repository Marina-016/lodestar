import {test} from 'node:test';
import assert from 'node:assert/strict';
import {findingHTML,lesson} from '../lodestar/web/static/study-reader.mjs';
const chunk={id:1,page:3,text:'original evidence',section:'Method',kind:'text'};
const value={packet:{title:'First',ident:'2601.00001v2',coverage:'部分正文',chunks:[chunk]},
 report:{findings:{方法:{summary:'<img>',id:1,quote:'original evidence'}}}};
test('citations link to pinned page and escape untrusted content',()=>{
 const html=findingHTML(value,'方法');
 assert.ok(html.includes('2601.00001v2#page=3'));
 assert.ok(!html.includes('<img>'));
 assert.match(findingHTML(value,'局限'),/暂无/);
});
test('a lesson uses the chosen passage and level, comparison respects reference budget',()=>{
 const draft=lesson([value],'自测','能理解',chunk);
 assert.match(draft.prompt,/能理解/);
 assert.match(draft.reference,/original evidence/);
 const many={packet:{...value.packet,chunks:Array.from({length:80},(_,id)=>({...chunk,id,text:'abc'.repeat(400)}))}};
 const comparison=lesson(Array(4).fill(many),'对比');
 assert.ok(comparison.reference.length<=24000);
 assert.equal(comparison.reference.split('https://arxiv.org/abs/').length,5);
});