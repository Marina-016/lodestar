import test from 'node:test';
import assert from 'node:assert/strict';
import {alignmentRequest,documentHTML,documentLink,catalogHTML,documentRowHTML,discussionReference} from '../lodestar/web/static/engineering-view.mjs';
import {stageEngineeringReference,takeEngineeringReference} from '../lodestar/web/static/engineering-handoff.mjs';

const storage=()=>{const data=new Map();return {getItem:k=>data.get(k)||null,setItem:(k,v)=>data.set(k,v),removeItem:k=>data.delete(k)};};
test('documentation renders untrusted Markdown safely and resolves repository document links',()=>{
  const html=documentHTML('# A\n\n<img src=x onerror=bad()>\n\n[上下文](context.md)\n\n[bad](javascript:alert(1))','guide.md');
  assert.ok(!html.includes('<img')&&!html.includes('href="javascript:'));
  assert.ok(html.includes('href="/engineering?doc=context.md"')&&html.includes('data-document="context.md"'));
  assert.equal(documentLink('decisions/a.md','../context.md'),'/engineering?doc=context.md');
  assert.equal(documentLink('a.md','https://evil.test/a.md'),'');
  assert.equal(documentLink('a.md','../../.secret.md'),'');
});
test('catalog escapes titles and paths while preserving selected document identity',()=>{
  const html=catalogHTML([{path:'a.md',title:'<script>x</script>',category:'系统总览'}],['系统总览'],'a.md');
  assert.ok(html.includes('aria-pressed="true"')&&html.includes('&lt;script&gt;')&&!html.includes('<script>'));
});
test('pending specifications are visible in the directory and the handoff names the saved file',()=>{
  const doc={path:'agent-prd.md',title:'产品规格',content:'尚未提交到对话的规格内容',spec_pending:true};
  assert.ok(documentRowHTML(doc,doc.path).includes('>待对齐</small>'));
  assert.ok(!documentRowHTML({...doc,spec_pending:false},doc.path).includes('待对齐'));
  const request=alignmentRequest(doc);
  assert.match(request,/对齐 LOLO 规格 docs\/agent-prd\.md/);
  assert.match(request,/最新已保存版本/);
  assert.ok(!request.includes(doc.content));
});
test('core designs have a stable explicit order without being repeated in topic groups',()=>{
  const documents=[{path:'context.md',title:'上下文原始长标题',nav_title:'上下文设计',nav_section:'core',nav_order:40,category:'记忆'},
    {path:'harness.md',title:'原生对话循环的完整设计',nav_title:'对话 Harness',nav_section:'core',nav_order:20,category:'工具'},
    {path:'experiment.md',title:'实验',category:'记忆',design_status:'historical'}];
  const html=catalogHTML(documents,['工具','记忆'],'context.md');
  assert.ok(html.indexOf('data-document="harness.md"')<html.indexOf('data-document="context.md"'));
  assert.equal(html.match(/data-document="context.md"/g).length,1);
  assert.ok(html.includes('核心设计')&&html.includes('全部专题')&&html.includes('历史'));
  const row=documentRowHTML(documents[0],'context.md');
  assert.ok(row.includes('aria-current="page"')&&row.includes('>上下文设计</span>'));
  assert.ok(row.includes('title="上下文原始长标题\ncontext.md"')&&!row.includes('<small>context.md'));
});
test('selected topics expand, user choices persist and search exposes every result',()=>{
  const docs=[{path:'a.md',title:'A',category:'系统总览'},{path:'b.md',title:'B',category:'研究'}];
  const categories=['系统总览','研究'];
  const initial=catalogHTML(docs,categories,'b.md');
  assert.ok(initial.includes('data-group="研究" open'));
  assert.ok(!initial.includes('data-group="系统总览" open'));
  const closed=catalogHTML(docs,categories,'b.md',{expanded:{研究:false}});
  assert.ok(!closed.includes('data-group="研究" open'));
  const search=catalogHTML(docs,categories,'b.md',{expanded:{研究:false},searching:true});
  assert.equal(search.match(/data-search="true" open/g).length,2);
});
test('discussion stages a bounded explicit selection and preserves the existing chat draft',()=>{
  const doc={path:'a.md',title:'A',content:'全文'.repeat(10000),digest:'version',design_status:'draft',implementation_status:'unchecked'};
  const excerpt=discussionReference(doc,'选中的一段');
  assert.ok(excerpt.includes('docs/a.md')&&excerpt.includes('version')&&excerpt.endsWith('选中的一段'));
  assert.ok(discussionReference(doc).includes('[文档节选]'));
  assert.ok(discussionReference({...doc,draft:true}).includes('底稿版本：version'));
  const s=storage(),url=stageEngineeringReference(s,excerpt),id=new URL(url,'http://local').searchParams.get('engineering');
  assert.equal(takeEngineeringReference(s,'wrong','原草稿'),null);
  const result=takeEngineeringReference(s,id,'已有参考');
  assert.ok(result.startsWith('已有参考\n\n')&&result.endsWith('选中的一段'));
  assert.equal(takeEngineeringReference(s,id,''),null);
});
test('a full composer and expired handoff never erase pending reference data',()=>{
  const s=storage(),url=stageEngineeringReference(s,'设计'),id=new URL(url,'http://local').searchParams.get('engineering');
  assert.throws(()=>takeEngineeringReference(s,id,'x'.repeat(24000)),/草稿.*保留/);
  assert.equal(takeEngineeringReference(s,id,''),'设计');
  const expired=stageEngineeringReference(s,'旧设计'),oldId=new URL(expired,'http://local').searchParams.get('engineering');
  assert.equal(takeEngineeringReference(s,oldId,'',Date.now()+31*60*1000),null);
});
