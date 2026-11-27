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
