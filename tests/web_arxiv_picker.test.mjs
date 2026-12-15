import test from 'node:test';
import assert from 'node:assert/strict';
import {arxivURL, resultHTML, studyDraft} from '../lodestar/web/static/arxiv-picker.mjs';

test('only standalone arXiv references are interpreted as study commands', () => {
  const url = 'https://arxiv.org/abs/1706.03762v7';
  for(const value of ['1706.03762v7', 'arXiv:1706.03762v7', url,
      'https://arxiv.org/pdf/1706.03762v7.pdf#page=2', 'https://arxiv.org/html/1706.03762v7?x=1']) {
    assert.equal(arxivURL(value), url);
  }
  for(const value of ['do not read '+url, url+'/more', 'https://arxiv.org.bad/abs/1706.03762', 'file:///a', '1706.03762v0'])
    assert.equal(arxivURL(value), '');
  assert.equal(studyDraft('', url), '精读 '+url);
  assert.equal(studyDraft('draft', url), 'draft\n精读 '+url);
  assert.equal(studyDraft('draft '+url, url), 'draft '+url);
});

test('untrusted titles, links and content are rendered as text', () => {
  const entry = {url:'https://arxiv.org/abs/1706.03762v7', title:'<img>', authors:['<script>'],abstract:'<a>'};
  const html = resultHTML(entry,0);
  assert.doesNotMatch(html,/<img>|<script>|<a>/);
  assert.match(html, /&lt;img&gt;/);
  assert.equal(resultHTML({...entry,url:'javascript:alert(1)'},1),'');
});

import {arxivReceipt} from '../lodestar/web/static/message-view.mjs';
test('reading labels are grounded in tool observations, never candidate links', () => {
  const url='https://arxiv.org/abs/1706.03762v7';
  const metadata={source_details:[{url,title:'<script>paper'}],dialogue_events:[]};
  assert.equal(arxivReceipt(metadata),'');
  const event={action:'read_paper',params:{url},result:{read_depth:'abstract'}};
  metadata.dialogue_events.push(event);
  assert.match(arxivReceipt(metadata),/仅摘要/);
  metadata.dialogue_events.push({...event,result:{read_depth:'full'}},event);
  assert.match(arxivReceipt(metadata),/已读正文片段/);
  assert.doesNotMatch(arxivReceipt(metadata),/仅摘要|<script>/);
  assert.equal(arxivReceipt({dialogue_events:[{...event,result:{error:'failed'}}]}),'');
});
