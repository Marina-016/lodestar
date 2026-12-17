import {test} from 'node:test';
import assert from 'node:assert/strict';
import {assessmentDraft,evidenceCard} from '../lodestar/web/static/project-insights.mjs';
import {projectDetail} from '../lodestar/web/static/library-views.mjs';
test('code and paper content are escaped and point to the exact version',()=>{
 const html=evidenceCard({key:'abc',source:'PDF',ident:'2601.00001v4',page:7,topic:'检索',
 state:'pending',commit:'123',path:'src/search.py',line:5,code:'<script>bad()</script>',digest:'abcd',
 section:'Methods',title:'Test',cost:'中',metric:'Recall',quote:'<img onerror=bad>',paper_id:1},{fields:{issues:'<svg>'}});
 assert.match(html,/2601\.00001v4#page=7/);assert.ok(!/<(script|svg|img)/.test(html));
 assert.match(html,/src\/search.py/);assert.match(html,/采纳/);assert.match(html,/延后/);assert.match(html,/忽略/);
});
test('profiles and suggestions share the existing project workspace',()=>{
 const html=projectDetail({id:1,tasks:[],status:'active',name:'x',memory_count:0},'main');
 for(const panel of ['profile','suggestions']){
   assert.ok(html.includes('data-project-panel="'+panel+'"'));
   assert.ok(html.includes('data-project-view="'+panel+'" hidden'));
 }
});
test('assessment drafts contain the selected fields and no copied code',()=>{
 const s={topic:'检索',title:'test',ident:'2601.00001v1',section:'Method',quote:'paper quote',code:'PRIVATE_CODE',metric:'recall'};
 const draft=assessmentDraft(s,37,'main',{issues:'queue delay'});
 assert.equal(draft.projectId,37);
 assert.match(draft.reference,/queue delay/);
 assert.ok(!JSON.stringify(draft).includes('PRIVATE_CODE'));
 assert.ok(!assessmentDraft(s,37,'main').reference.includes('queue delay'));
});
