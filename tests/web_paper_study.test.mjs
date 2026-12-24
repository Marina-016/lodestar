import test from 'node:test';
import assert from 'node:assert/strict';
import {discussionNotesHTML,paperEvidenceHTML,clipHTML,noteHTML} from '../lodestar/web/static/paper-study.mjs';
import {paperDetail} from '../lodestar/web/static/paper-detail.mjs';
import {tableMarkdown} from '../lodestar/web/static/paper-note-editor.mjs';
import {markdown} from '../lodestar/web/static/markdown.mjs';
const studyPanel=value=>paperDetail({...value,paper:{id:1,...value.paper},projects:[]});

test('discussion, selected and personal notes display quoted bold, tables and editable diagrams together',()=>{
 const diagram='```mermaid\nflowchart LR\n  A[编码] --> B[解码]\n```';
 const note=['> **关键结论**',tableMarkdown(['方法','结果'],[['A','B']]),diagram].join('\n\n');
 for(const html of [discussionNotesHTML({notes:[{id:1,note}]}),clipHTML({id:1,status:'ready',note}),
     studyPanel({paper:{study:{status:'reading',mastery:'unknown',note}}})]){
  assert.match(html,/<blockquote><p><strong>关键结论<\/strong>/);
  assert.match(html,/<td>A<\/td><td>B<\/td>/);
  assert.match(html,/<figure class="diagram-card">/);
 }
 const blocks=[];
 markdown(note,null,blocks);
 assert.equal(blocks[2].source,diagram);
 assert.match(blocks[0].children[0].html,/<strong>关键结论<\/strong>/);
 const long='第一步提取特征。第二步对齐序列。'.repeat(16);
 assert.match(noteHTML(long),/<\/p><p>/);
 assert.equal(noteHTML(long).replace(/<\/?p>/g,''),long);
 assert.equal(noteHTML(diagram+'\n\n'+long),markdown(diagram+'\n\n'+long));
 assert.equal(noteHTML(long+'\n\n'+note),noteHTML(long)+markdown(note));
});

test('study notes, observations and origin identifiers cannot inject markup',()=>{
 const attack='<img src=x onerror=alert(1)>';
 const html=studyPanel({paper:{study:{status:'later',mastery:'unknown',note:'</textarea>'+attack},evidence_mastery:'unknown'},
  evidence:[{technology:attack,method:attack,event:'explained',evidence:attack}],
  origins:[{item_id:'" onclick="alert(1)',message_id:8,label:attack}]});
 assert.ok(!html.includes('<img'));assert.ok(!html.includes('</textarea><img'));
 assert.ok(html.includes('&lt;img'));assert.ok(html.includes('item=%22%20onclick%3D%22alert(1)'));
 assert.match(html,/<dt>掌握程度<\/dt>[\s\S]*?data-rated="false"[^>]*>待验证/);assert.ok(html.includes('助手讲解'));
});

test('a self-report correction is readable without promoting it to a demonstrated skill',()=>{
 const evidence=JSON.stringify({message_id:12,content:'我只看了摘要，还不会实现。',corrects:4});
 const html=studyPanel({paper:{study:{status:'read',mastery:'unknown',note:''},evidence_mastery:'unknown'},
  evidence:[{technology:'缓存',method:'对齐',event:'self_report',evidence},
   {technology:'缓存',event:'discussed',evidence:'旧版纯文本学习记录'}],origins:[]});
 assert.ok(html.includes('我只看了摘要，还不会实现。'));
 assert.ok(html.includes('旧版纯文本学习记录'));
 assert.ok(html.includes('用户自述'));assert.match(html,/<dt>掌握程度<\/dt>[\s\S]*?data-rated="false"[^>]*>待验证/);
});

test('automatic discussion notes preserve comparisons and source links without changing self assessment',()=>{
 const html=studyPanel({paper:{study:{status:'reading',mastery:'unknown',note:'我自己的笔记'},evidence_mastery:'unknown'},
   discussions:{total:1,next_before:27,notes:[{topic:'OCR 方法比较',topics:['CTC','Attention'],
     note:'| 方法 | 机制 |\n| --- | --- |\n| CTC | 序列对齐 |',user_state:'questioned',
     user_quote:'这个我还没听懂',item_id:'main',assistant_message_id:31}]},evidence:[],origins:[]});
 assert.ok(html.includes('学习记录')&&html.includes('<table>')&&html.includes('待厘清'));
 assert.ok(html.includes('<details><summary>我的理解与疑问</summary>')&&html.includes('这个我还没听懂'));
 assert.ok(html.includes('message=31')&&html.includes('data-discussion-before="27"'));
 assert.ok(html.includes('<option value="unknown" selected>无手动自评</option>')&&html.includes('我自己的笔记'));
 assert.ok(html.includes('在学')&&html.includes('调整状态与自评'));
 assert.doesNotMatch(html,/<textarea[^>]+id="study-note"/);
 assert.match(html,/<section id="paper-panel-notes"[\s\S]*保存学习状态/);
 assert.doesNotMatch(html,/<details[^>]*\sopen(?:\s|>)/);
});

test('discussion fields and Markdown remain inert when saved text contains markup',()=>{
 const attack='<img src=x onerror=alert(1)>';
 const html=discussionNotesHTML({notes:[{topic:attack,topics:[attack],note:attack,user_quote:attack,
   item_id:'" onclick="bad',assistant_message_id:9}],total:1});
 assert.ok(!html.includes('<img')&&!html.includes('href="/?item=" onclick='));
 assert.ok(html.includes('&lt;img')&&html.includes('item=%22%20onclick%3D%22bad'));
});

test('a topic shows curated content with stable identity and folded sources instead of copying every user question',()=>{
 const html=discussionNotesHTML({total:1,notes:[{id:4,topic:'CTC 与 Attention 的识别取舍',topics:[],
   note:'值得复习的比较表',user_state:'discussed',user_quote:'',item_id:'main',assistant_message_id:19,
   source_count:2,source_messages:[{item_id:'main',message_id:17},{item_id:'main',message_id:19}]}]});
 assert.ok(html.includes('id="paper-note-4"'));
 assert.ok(!html.includes('我的理解与疑问'));
 assert.ok(html.includes('相关对话 · 2 条')&&html.includes('message=17')&&html.includes('message=19'));
 assert.doesNotMatch(html,/<details[^>]*\sopen(?:\s|>)/);
});

test('paper note tables preserve delimiters and escape cell text',()=>{
 const table=tableMarkdown(['方法','引用'],[['A | B','<img src=x>'],['C:\\notes','结论']]);
 const html=markdown(table);
 assert.match(html,/<th>方法<\/th><th>引用<\/th>/);
 assert.match(html,/<td>A \| B<\/td><td>&lt;img src=x&gt;<\/td>/);
 assert.match(html,/<td>C:\\notes<\/td>/);
 assert.doesNotMatch(html,/<img/);
 assert.match(studyPanel({paper:{study:{status:'read',mastery:'unknown',note:table}}}),
     /class="paper-personal-note"[\s\S]*?<table>/);
 assert.match(discussionNotesHTML({notes:[{id:3,topic:'学习主题',note:'笔记',source_messages:[],edit_version:'1'}]}),
     /data-edit-paper-note="3">编辑笔记/);
});

test('inline note editing retains the source for untouched formulas, quoted code and table cells',()=>{
 const source=['**方法** $x^2$','| 方法 | 证据 |\n| :--- | ---: |\n| A \\| B | [原文](https://example.org) |',
   '> 解释 $y$\n>\n> ```js\n> const x = 2;\n> ```'].join('\n\n');
 const blocks=[];
 assert.equal(markdown(source,null,blocks),markdown(source));
 assert.equal(blocks.map(block=>block.source).join('\n\n'),source);
 assert.match(blocks[0].html,/data-note-source="\$x\^2\$"/);
 assert.deepEqual(blocks[1].tableRows[1],['A | B','[原文](https://example.org)']);
 assert.equal(blocks[1].divider,'| :--- | ---: |');
 assert.equal(blocks[2].children[1].source,'```js\nconst x = 2;\n```');
});


import {notebookReceipt} from '../lodestar/web/static/message-view.mjs';
test('notebook receipts link only to stored paper topics and stay quiet for repeats',()=>{
 assert.equal(notebookReceipt({paper_notes_status:'pending'},2),'');
 assert.equal(notebookReceipt({paper_notes_status:'no_relevant_notes'},2),'');
 assert.match(notebookReceipt({paper_notes_status:'error'},2),/data-notebook-retry="2">再试一次/);
 assert.match(notebookReceipt({paper_notes_status:'recorded',paper_notes:[{paper_id:2,topic_id:3,topic:'<tag>'}]},2),
   /paper=2&amp;topic=3">[\s\S]*笔记 · &lt;tag&gt;/);
});
test('paper evidence escapes quotes and old notes show their verification state',()=>{
 assert.match(paperEvidenceHTML({}),/待核对/);
 const html=paperEvidenceHTML({paper_evidence:[{url:'https://arxiv.org/abs/2611.12345',quote:'<table>',claim:'要点',location:'Section 2'}]});
 assert.match(html,/&lt;table&gt;/);
 assert.match(html,/Section 2/);
});

import {methodReference} from '../lodestar/web/static/paper-study.mjs';
test('topic handoff distinguishes notes, excerpts and unknown evidence',()=>{
 const paper={title:'A',canonical_url:'https://example.org/a'};
 const note={topic:'性能',note:'解释'};
 assert.match(methodReference(paper,note),/没有附原文摘录/);
 const result=methodReference(paper,{...note,paper_evidence:[
   {read_depth:'abstract',quote:'summary',url:paper.canonical_url},
   {quote:'unsafe',url:'javascript:alert(1)'}]});
 assert.match(result,/摘要摘录/);
 assert.match(result,/学习笔记/);
 assert.doesNotMatch(result,/unsafe/);
});
