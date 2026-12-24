import test from 'node:test';
import assert from 'node:assert/strict';
import {boldEdit,orderedListBreak} from '../lodestar/web/static/composer.mjs';

test('bold toggles preserve quote markers, whitespace and blank lines',()=>{
  const original='> 第一行\n>\n> 第二行 ';
  const marked=boldEdit(original,0,original.length).replacement;
  assert.equal(marked,'> **第一行**\n>\n> **第二行** ');
  assert.equal(boldEdit(marked,0,marked.length).replacement,original);
  assert.deepEqual(boldEdit('> **结论**',4,6),{start:2,end:8,replacement:'结论'});
  assert.deepEqual(boldEdit('> ',2,2),{start:2,end:2,replacement:'****'});
});

function newline(text,start=text.length,end=start){
  const edit=orderedListBreak(text,start,end);
  return edit?text.slice(0,edit.start)+edit.text+text.slice(edit.end):null;
}
test('numbered lines continue, including a bare first marker and digit rollover',()=>{
  assert.equal(newline('1.'),'1.\n2. ');
  assert.equal(newline('1. 第一件事'),'1. 第一件事\n2. ');
  assert.equal(newline('9. 最后一项'),'9. 最后一项\n10. ');
});
test('preserves indentation, marker style and leading zeros',()=>{
  assert.equal(newline('  01) 子项'),'  01) 子项\n  02) ');
  assert.equal(newline('1、第一项'),'1、第一项\n2、 ');
});
test('an empty generated item exits the list without leaving a stray marker',()=>{
  assert.equal(newline('1. 内容\n2. '),'1. 内容\n');
  assert.equal(newline('1.\n2. '),'1.\n');
});
test('splitting or replacing within a list keeps the remaining text',()=>{
  assert.equal(newline('1. alpha beta',8),'1. alpha\n2. beta');
  assert.equal(newline('1. alpha beta',3,9),'1. \n2. beta');
  assert.equal(newline('1. alpha',1),null);
  assert.equal(newline('1. first\n2. second',5,12),null);
});
test('ordinary prose, decimals and fenced code stay native text editing',()=>{
  for(const text of ['普通正文','1.25','2026.11.18','```python\n1. item','~~~\n1. item'])assert.equal(newline(text),null,text);
  assert.equal(newline('```\n1. code\n```\n1. item'),'```\n1. code\n```\n1. item\n2. ');
});
