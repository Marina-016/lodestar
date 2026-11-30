import test from 'node:test';
import assert from 'node:assert/strict';
import { noteRow, noteDetail, paperList, paperRow, paperDetail, projectRow, projectDetail, stamp } from '../lodestar/web/static/library-views.mjs';
const note={id:'m1',content:'<script>untrusted</script>',scope:'project',revision:2,status:'active',source:'user'};
test('memory content and identifiers are escaped, not executable HTML',()=>{
  const html=noteRow({...note,id:'" onclick="bad'},null);
  assert.ok(html.includes('&lt;script&gt;')); assert.ok(!html.includes('<script>'));
  assert.ok(!html.includes('data-entry="" onclick="bad'));
});
test('content history discloses limits and absence of complete historical scope',()=>{
  const html=noteDetail(note,{revisions:[{revision:1,content:'<img src=x>',created_at:'2026-10-23'}],truncated:true});
  assert.ok(html.includes('最近 40')); assert.ok(html.includes('旧版修订没有完整'));
  assert.ok(!html.includes('<img src=x>'));
});
test('project overview distinguishes real checkout from metadata-only import',()=>{
  const p={id:1,name:'Project',memory_count:0,status:'active'};
  assert.ok(projectRow({...p,has_workspace:true},null).includes('Git 工作区'));
  assert.ok(projectRow({...p,repository:{}},null).includes('待建立工作区'));
});
test('repository README is plain escaped data, not remote HTML/images',()=>{
  const html=projectDetail({id:1,name:'Project',description:'',status:'active',memory_count:0,tasks:[],versions:[],
    repository:{repository:'https://github.com/a/b',branch:'master',commit_sha:'a'.repeat(40),allow_model_readme:false},
    readme:'<img src="https://example.invalid/private">',workspace:null},'主对话');
  assert.ok(!html.includes('<img src=')); assert.ok(html.includes('仅本地保存'));
  assert.ok(html.includes('还没有成功建立本地工作区'));
});
test('unsafe repository links and remote commit subjects cannot inject markup',()=>{
  const html=projectDetail({id:1,name:'Project',status:'active',memory_count:0,tasks:[],versions:[],readme:'',
    repository:{repository:'javascript:alert(1)',branch:'master',commit_sha:'a'.repeat(40)},
    workspace:{path:'C:/fixture',branch:'master',commit_sha:'a'.repeat(40),commits:[{sha:'b'.repeat(40),subject:'<svg onload=bad>',date:'2026-10-23'}]}},'主对话');
  assert.ok(!html.includes('href="javascript:')); assert.ok(!html.includes('<svg onload='));
  assert.ok(html.includes('&lt;svg onload=bad&gt;'));
});
test('paper cards keep untrusted metadata inert and do not expose unsafe links',()=>{
  const html=paperDetail({paper:{id:1,title:'<img src=x>',canonical_url:'https://arxiv.org/abs/2601.00001',links:['javascript:bad','https://arxiv.org/abs/2601.00001'],authors:['<svg>'],keywords:['<script>'],metadata_source:'manual'},projects:[],project:null},'main');
  assert.ok(!html.includes('<img src=x>')); assert.ok(!html.includes('<svg>'));
  assert.ok(!html.includes('href="javascript:')); assert.ok(html.includes('继续学习'));
  assert.ok(paperRow({id:1,title:'<script>',authors:[],keywords:['<b>']},null).includes('&lt;script&gt;'));
});
test('paper rows label reading and mastery separately and read publication year from detail',()=>{
  const paper={id:84,title:'Unlimited OCR Works',published_year:2026,keywords:['OCR','R-SWA'],
    study:{status:'reading',mastery:'unknown'},assessment:{kind:'reported_progress',label:'整体掌握待验证'}};
  const html=paperList([paper,{...paper,id:78,study:{status:'read',mastery:'explain'}}],84);
  assert.match(html,/<ul class="paper-list-rows" role="list"/);
  assert.match(html,/data-progress="reading"[^>]*>.*学习状态：<\/span>在学/);
  assert.match(html,/data-progress="read"[^>]*>.*学习状态：<\/span>已读/);
  assert.match(html,/data-rated="false"[^>]*>.*掌握程度：<\/span>待验证/);
  assert.match(html,/data-rated="true"[^>]*>.*掌握程度：<\/span>自评 · 能讲清/);
  assert.match(html,/data-paper="84" aria-pressed="true"/);
  assert.doesNotMatch(html,/2026/);
  assert.match(paperList([paper],null,{links:true}),/href="\/papers\?paper=84"/);
  assert.match(paperDetail({paper}),/<dt>发表年份<\/dt><dd><time datetime="2026">2026<\/time><\/dd>/);
});
test('paper rows label both dates and identify arXiv submissions',()=>{
  const paper={id:84,title:'Unlimited OCR Works',study:{status:'reading',mastery:'unknown'},
    studied_at:'2026-11-24T09:31:58+00:00',publication:{kind:'preprint',date:'2026-06-22'}};
  const html=paperList([paper],84);
  assert.match(html,/最近学习<\/span><time datetime="2026-11-24T09:31:58\+00:00">2026-11-24<\/time>/);
  assert.match(html,/发表日期<\/span><time datetime="2026-06-22">2026-06-22<\/time><small>arXiv 首投/);
  assert.match(paperRow({...paper,publication:{kind:'year',date:'2026'}},null),/<small>仅年份<\/small>/);
});
test('SQLite UTC timestamps and explicit UTC ISO dates display the same local time',()=>{
  assert.equal(stamp('2026-10-26 01:31:00'),stamp('2026-10-26T01:31:00Z'));
  assert.equal(stamp('<svg>'),'&lt;svg&gt;');
});

test('a questioned paper points to its effective topic in either rendering mode',()=>{
 const paper={id:9,title:'试验',questioned_topic:{id:23,topic:'<读法>'}};
 assert.match(paperRow(paper,null),/data-paper="9" data-topic="23"/);
 assert.match(paperRow(paper,null,{links:true}),/paper=9&amp;topic=23&amp;review=1/);
 assert.match(paperRow(paper,null),/待厘清 · &lt;读法&gt;/);
});
