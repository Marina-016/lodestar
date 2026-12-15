import test from 'node:test';
import assert from 'node:assert/strict';
import { actionHTML, artifactOpenLink } from '../lodestar/web/static/actions.mjs';
import { artifactCard } from '../lodestar/web/static/local-work.mjs';
import { waitingCopy } from '../lodestar/web/static/response-ui.mjs';

test('removed artifact receipts preserve history without broken preview or download actions',()=>{
  const html=actionHTML([{action:'local_artifact',id:'removed',name:'old.zip',status:'removed'}]);
  assert.ok(html.includes('已移除 old.zip'));
  assert.ok(!html.includes('href=')&&!html.includes('data-local-artifact='));
});
test('local receipts use audited ids and escaped content, never model links',()=>{
  const html=actionHTML([{action:'local_artifact',id:'abc',name:'<img src=x onerror=evil()>'},{action:'local_file',id:'change',path:'<script>'},{action:'local_command',id:'cmd',status:'error',exit_code:7}]);
  assert.ok(html.includes('/api/local-artifact?id=abc'));assert.ok(html.includes('&lt;img'));assert.ok(!html.includes('<script>'));assert.ok(html.includes('退出码 7'));assert.ok(!html.includes('命令已完成'));
});
test('artifact download cannot supply executable URL or markup',()=>{
  const html=artifactCard({id:'x" onmouseover="evil',name:'<script>',kind:'html',path:'<img>'});
  assert.ok(!html.includes('<script>'));assert.ok(html.includes('x%22%20onmouseover%3D%22evil'));assert.ok(!html.includes('href="javascript:'));
});
test('waiting for user approval stays clear after a long wait',()=>{
  const copy=waitingCopy('await_command_approval',120);assert.ok(copy.detail.includes('完整命令'));assert.ok(!copy.detail.includes('模型'));
});

test('HTML opens directly in a new tab from cards and audited chat receipts',()=>{
  const artifact={id:'actual-id',name:'report.html',kind:'html',status:'ready'};
  for(const html of [artifactCard(artifact),actionHTML([{action:'local_artifact',id:artifact.id,name:artifact.name,format:'html'}])]){
    assert.ok(html.includes('href="/local-preview?id=actual-id"'));
    assert.ok(html.includes('target="_blank"')&&html.includes('rel="noopener noreferrer"'));
    assert.ok(html.indexOf('class="local-open"')<html.indexOf('data-local-artifact='));
    assert.ok(html.includes('/api/local-artifact?id=actual-id'));
  }
});
test('opening trusts the host format and encodes IDs instead of supplied URLs',()=>{
  assert.equal(artifactOpenLink({id:'word',name:'looks.html',kind:'docx'}),'');
  assert.equal(artifactOpenLink({id:'old',kind:'html',status:'reverted'}),'');
  assert.equal(artifactOpenLink({kind:'html'}),'');
  const html=artifactOpenLink({id:'x" onmouseover="bad',kind:'html',name:'<img>',preview_url:'javascript:bad()'});
  assert.ok(html.includes('id=x%22%20onmouseover%3D%22bad'));
  assert.ok(!html.includes('<img')&&!html.includes('javascript:'));
});

import {reviewHTML} from '../lodestar/web/static/local-work.mjs';
test('review escapes all untrusted fields, shows both sides and does not auto-approve',()=>{
  const attack='<img src=x onerror=alert(1)>';
  const html=reviewHTML({reason:attack,path:attack,root:attack,id:'test',quote:attack,
    check:attack,command:attack,diff:['--- a','+++ b','-old','+'+attack].join('\n')});
  assert.ok(!html.includes('<img'));
  assert.match(html,/diff-add/);
  assert.match(html,/diff-del/);
  assert.match(html,/data-review-reject/);
  assert.match(html,/data-review-approve/);
});

test('only successful paired checks display metrics and link to both outputs',()=>{
  const record={action:'optimization',path:'a.py',id:'c',baseline_id:'b',trial_id:'t',
    status:'completed',metrics:[{name:'<script>',before:5,after:4}]};
  const html=actionHTML([record]);
  assert.ok(!html.includes('<script>'));
  assert.match(html,/<td>5<\/td><td>4<\/td>/);
  assert.match(html,/data-local-command="b"/);
  assert.match(html,/data-local-command="t"/);
  assert.ok(!actionHTML([{...record,status:'error'}]).includes('<table>'));
});
