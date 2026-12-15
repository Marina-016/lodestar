import test from 'node:test';
import assert from 'node:assert/strict';
import {matchingObjects,schemaDescriptions,schemaDetail} from '../lodestar/web/static/database-schema.mjs';

const child={
  name:'child <script>',type:'table',sql:"CREATE TABLE x (v TEXT DEFAULT '<i>')",
  columns:[{name:'Value',type:'TEXT',pk:1,not_null:1,hidden:0,default_sql:"'<img>'"}],
  foreign_keys:[{id:0,seq:0,target:'parent "row"',source_column:'Value',target_column:null,
    on_update:'NO ACTION',on_delete:'CASCADE'}],
  indexes:[{name:'child_index',is_unique:1,partial:1,origin:'c',sql:'CREATE UNIQUE INDEX child_index',
    columns:[{name:null,cid:-2,descending:1}]}],
};

test('finds SQLite objects by table name, field name or documented purpose',()=>{
  assert.deepEqual(matchingObjects([child],' CHilD '),[child]);
  assert.deepEqual(matchingObjects([child],'valUe'),[child]);
  assert.deepEqual(matchingObjects([child],'版本',new Map([[child.name,'保存版本历史']])),[child]);
  assert.deepEqual(matchingObjects([child],'not present'),[]);
});

test('reads editable table descriptions from their Markdown section',()=>{
  const markdown=[
    '| `unrelated` | before |',
    '## 数据表说明',
    '| 数据表 | 用途 |',
    '| --- | --- |',
    '| `paper_study_state` | 保存论文学习进度。 |',
    '| `sources` | 记录论文 \\| 网页。 |',
    '## 下一节',
    '| `another` | after |',
  ].join('\r\n');
  assert.deepEqual([...schemaDescriptions(markdown)],[
    ['paper_study_state','保存论文学习进度。'],['sources','记录论文 | 网页。'],
  ]);
});

test('renders constraints and definitions as text and links known foreign tables',()=>{
  const html=schemaDetail(child,()=>true,'保存 <strong>版本</strong>。');
  assert.match(html,/主键 1 · 非空/);
  assert.match(html,/表达式<\/code> DESC/);
  assert.match(html,/唯一 · 部分索引/);
  assert.match(html,/data-schema-name="parent &quot;row&quot;"/);
  assert.match(html,/CASCADE/);
  assert.match(html,/&lt;img&gt;/);
  assert.match(html,/保存 &lt;strong&gt;版本&lt;\/strong&gt;。/);
  assert.match(html,/aria-selected="true" tabindex="0">\s*字段/);
  assert.doesNotMatch(html,/<script>|<img>|<i>/);
  assert.doesNotMatch(html,/<details/);
  assert.doesNotMatch(schemaDetail(child,()=>false),/data-schema-name=/);
});

test('omits empty structure tabs and keeps a valid selected tab',()=>{
  const sample={...child,foreign_keys:[],indexes:[]};
  const html=schemaDetail(sample,()=>false,'保存版本。','sql');
  assert.match(html,/aria-selected="true" tabindex="0">\s*SQL/);
  assert.doesNotMatch(html,/id="schema-tab-(keys|indexes)"/);
});
