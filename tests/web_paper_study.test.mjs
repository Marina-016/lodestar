import test from 'node:test';
import assert from 'node:assert/strict';
import {observationText,discussionNotesHTML} from '../lodestar/web/static/paper-study.mjs';
import {paperDetail} from '../lodestar/web/static/paper-detail.mjs';
const studyPanel=value=>paperDetail({...value,paper:{id:1,...value.paper},projects:[]});

test('study notes, observations and origin identifiers cannot inject markup',()=>{
 const attack='<img src=x onerror=alert(1)>';
 const html=studyPanel({paper:{study:{status:'later',mastery:'unknown',note:'</textarea>'+attack},evidence_mastery:'unknown'},
  evidence:[{technology:attack,method:attack,event:'explained',evidence:attack}],
  origins:[{item_id:'" onclick="alert(1)',message_id:8,label:attack}]});
 assert.ok(!html.includes('<img'));assert.ok(!html.includes('</textarea><img'));
 assert.ok(html.includes('&lt;img'));assert.ok(html.includes('item=%22%20onclick%3D%22alert(1)'));
 assert.ok(html.includes('尚无掌握验证'));assert.ok(html.includes('助手讲解'));
});

test('a self-report correction is readable without promoting it to a demonstrated skill',()=>{
 const evidence=JSON.stringify({message_id:12,content:'我只看了摘要，还不会实现。',corrects:4});
 assert.equal(observationText(evidence),'我只看了摘要，还不会实现。');
 assert.equal(observationText('not JSON'),'not JSON');
 const html=studyPanel({paper:{study:{status:'read',mastery:'unknown',note:''},evidence_mastery:'unknown'},
  evidence:[{technology:'缓存',method:'对齐',event:'self_report',evidence}],origins:[]});
 assert.ok(html.includes('我只看了摘要，还不会实现。'));
 assert.ok(html.includes('用户自述'));assert.ok(html.includes('尚无掌握验证'));
});

test('automatic discussion notes preserve comparisons and source links without changing self assessment',()=>{
 const html=studyPanel({paper:{study:{status:'reading',mastery:'unknown',note:'我自己的笔记'},evidence_mastery:'unknown'},
   discussions:{total:1,next_before:27,notes:[{topic:'OCR 方法比较',topics:['CTC','Attention'],
     note:'| 方法 | 机制 |\n| --- | --- |\n| CTC | 序列对齐 |',user_state:'questioned',
     user_quote:'这个我还没听懂',item_id:'main',assistant_message_id:31}]},evidence:[],origins:[]});
 assert.ok(html.includes('学习笔记')&&html.includes('<table>')&&html.includes('待厘清'));
 assert.ok(html.includes('我的理解与疑问')&&html.includes('这个我还没听懂'));
 assert.ok(html.includes('message=31')&&html.includes('data-discussion-before="27"'));
 assert.ok(html.includes('<option value="unknown" selected>未评估</option>')&&html.includes('我自己的笔记'));
 assert.ok(html.includes('自动记录')&&html.includes('阅读状态与我的笔记'));
 assert.ok(!html.includes('保存学习状态'));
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
 assert.ok(!html.includes('discussion-user')&&!html.includes('我的理解与疑问'));
 assert.ok(html.includes('原始来源 2')&&html.includes('message=17')&&html.includes('message=19'));
 assert.doesNotMatch(html,/<details[^>]*\sopen(?:\s|>)/);
});
