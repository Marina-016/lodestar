"""Paper/source integration and human transcript retrieval regression checks."""
import json
import unittest
import threading
from unittest.mock import Mock
import requests
from lodestar.web.server import make_server
from lodestar.memory import learning, repo
from lodestar.web import paper_clips, paper_hub, conversation_search
from lodestar.web.tools import assistant_tools
from tests import test_web

class PaperHubTests(unittest.TestCase):
    setUp=test_web.WebTest.setUp
    tearDown=test_web.WebTest.tearDown

    def seed(self,ws):
        item=self.app.item(ws,'main');url='https://arxiv.org/abs/2601.00001v2'
        message=repo.add_message(ws.conn,item['conversation_id'],'assistant','推荐 [Test Paper]('+url+')。',metadata={'source_details':[
            {'url':url,'title':'Test Paper','source_type':'paper','keywords':['agents']},
            {'url':'https://arxiv.org/abs/2601.99999','title':'Unused Result','source_type':'paper'}]})
        record=learning.record(ws.conn,user_id='web:local',technology='KV cache',method='Selective transfer',event='explained',actor='agent',evidence='助手讲解过方法',paper_url='https://arxiv.org/pdf/2601.00001.pdf')
        return item,message,record['evidence_id']

    def test_workspace_views_keep_favorites_separate_from_learning(self):
        with self.app.workspace() as ws,ws.conn:
            self.seed(ws)
            paper_hub.sync(ws)
            paper=paper_hub.catalog(ws,view='discover')['papers'][0]
            pid=paper['id']
            for _ in range(2):
                paper_hub.set_favorite(ws,{'id':pid,'favorite':True})
            self.assertEqual(paper_hub.catalog(ws,view='favorites')['total'],1)
            self.assertTrue(paper_hub.detail(ws,pid)['paper']['favorite'])
            self.assertEqual(paper_hub.catalog(ws,view='study')['total'],0)
            self.assertEqual(paper_hub.catalog(ws,view='notes')['total'],0)
            paper_hub.update(ws,{'id':pid,'revision':1,'status':'reading','note':'实验笔记'})
            self.assertEqual(paper_hub.catalog(ws,view='notes')['total'],1)
            self.assertEqual(paper_hub.catalog(ws,view='discover')['total'],0)
            self.assertEqual(paper_hub.catalog(ws,view='study')['total'],1)
            paper_hub.set_favorite(ws,{'id':pid,'favorite':False})
            self.assertEqual(paper_hub.catalog(ws,view='favorites')['total'],0)
            self.assertEqual(paper_hub.detail(ws,pid)['paper']['study']['note'],'实验笔记')
            with self.assertRaises(ValueError):
                paper_hub.set_favorite(ws,{'id':pid,'favorite':'false'})

    def test_workspace_search_is_local_literal_and_bounded(self):
        with self.app.workspace() as ws,ws.conn:
            self.seed(ws)
            paper_hub.sync(ws)
            result=conversation_search.workspace_search(ws,'test paper')
            self.assertEqual(result['papers'][0]['title'],'Test Paper')
            self.assertEqual(result['messages'][0]['item'],'main')
            self.assertEqual(conversation_search.workspace_search(ws,'cache')['knowledge'][0]['technology'],'KV cache')
            self.assertFalse(conversation_search.workspace_search(ws,'%_')['papers'])
            for bad in [' ','a'*201]:
                with self.assertRaises(ValueError):
                    conversation_search.workspace_search(ws,bad)

    def test_evidence_and_actual_citation_deduplicate_without_claiming_mastery(self):
        with self.app.workspace() as ws,ws.conn:
            _,_,eid=self.seed(ws);paper_hub.sync(ws)
            result=paper_hub.catalog(ws,query='agents')
            self.assertEqual(result['total'],1)
            p=result['papers'][0];self.assertEqual(p['title'],'Test Paper');self.assertIn('agents',p['keywords'])
            self.assertEqual(p['study']['mastery'],'unknown');self.assertEqual(p['study']['status'],'inbox')
            self.assertEqual(p['assessment']['kind'],'not_started')
            self.assertEqual(p['keywords'],['agents'])
            self.assertEqual(paper_hub.catalog(ws,query='Selective transfer')['total'],0)
            self.assertEqual(paper_hub.catalog(ws,learned_only=True)['total'],0)
            self.assertEqual(len(paper_hub.detail(ws,p['id'])['evidence']),1)
            learning.revoke(ws.conn,eid,user_id='web:local');paper_hub.sync(ws)
            self.assertEqual(paper_hub.catalog(ws,query='Selective transfer')['total'],0)
            self.assertEqual(paper_hub.catalog(ws)['total'],1)

    def test_later_metadata_fills_empty_keywords_without_overwriting_curated_keywords(self):
        with self.app.workspace() as ws,ws.conn:
            url='https://arxiv.org/abs/2601.00001'
            pid=paper_hub.remember(ws,{'url':url,'title':'Known title'},kind='message',ref='1')
            paper_hub.remember(ws,{'url':url,'keywords':['KV cache']},kind='message',ref='2')
            paper_hub.remember(ws,{'url':url,'keywords':['generic technology']},kind='message',ref='3')
            paper=paper_hub.detail(ws,pid)['paper']
            self.assertEqual(paper['keywords'],['KV cache'])
            self.assertEqual(paper['title'],'Known title')

    def test_list_dates_keep_preprint_and_study_sources_distinct_and_sort_before_paging(self):
        with self.app.workspace() as ws,ws.conn:
            item=self.app.item(ws,'main')
            dated=[]
            for index, released, studied in [(1,'2026-01-15','2026-11-22'),(2,'2026-02-06','2026-10-04')]:
                url=f'https://arxiv.org/abs/2601.{index:05d}'
                message=repo.add_message(ws.conn,item['conversation_id'],'user','开始学习。')
                ws.conn.execute('UPDATE messages SET created_at=? WHERE id=?',(studied+'T18:00:00+00:00',message['id']))
                reference={'url':url,'title':f'Paper {index}','date':released,'source_type':'paper'}
                repo.add_message(ws.conn,item['conversation_id'],'assistant',url,
                                 metadata={'source_details':[reference]})
                paper_hub.sync(ws)
                paper_id=ws.conn.execute('SELECT id FROM library_papers WHERE canonical_url=?',(url,)).fetchone()[0]
                result=paper_hub.update(ws,{'id':paper_id,'revision':1,'status':'reading'},
                                        source=f"reviewed_discussion:{message['id']}")
                paper_hub.update(ws,{'id':paper_id,'revision':2,'note':'整理后的笔记'},source='reviewed_note_cleanup')
                paper=result['paper']
                self.assertEqual(paper['studied_at'],studied+'T18:00:00+00:00')
                self.assertEqual(paper['publication'],{'kind':'preprint','date':released})
                dated.append(paper_id)
            for sort, expected in [('study',dated),('publication',dated[::-1])]:
                result=paper_hub.catalog(ws,learned_only=True,sort=sort)
                self.assertEqual([p['id'] for p in result['papers']],expected)
            ws.conn.execute("UPDATE messages SET kind='superseded' WHERE role='user'")
            self.assertIsNone(paper_hub.detail(ws,dated[0])['paper']['studied_at'])

    def test_unbound_state_survives_sync_and_conflicting_update_is_rejected(self):
        with self.app.workspace() as ws,ws.conn:
            self.seed(ws);paper_hub.sync(ws);p=paper_hub.catalog(ws)['papers'][0]
            paper_hub.update(ws,{'id':p['id'],'revision':1,'status':'later','mastery':'understand','note':'摘要已懂，方法待学'})
            paper_hub.sync(ws)
            p=paper_hub.catalog(ws,status='later',mastery='understand')['papers'][0]
            self.assertEqual(p['study']['note'],'摘要已懂，方法待学')
            self.assertEqual(paper_hub.catalog(ws,learned_only=True)['total'],1)
            with self.assertRaises(ValueError):paper_hub.update(ws,{'id':p['id'],'revision':1,'status':'read'})
            self.assertEqual(paper_hub.detail(ws,p['id'])['paper']['study']['status'],'later')

    def test_duplicate_add_keeps_existing_study_state(self):
        first=self.app.paper_library({'title':'Paper','url':'https://arxiv.org/abs/2601.00001','status':'reading'})
        second=self.app.paper_library({'title':'Paper','url':'https://arxiv.org/pdf/2601.00001v2.pdf','status':'inbox'})
        self.assertEqual(first['paper']['id'],second['paper']['id'])
        self.assertEqual(second['paper']['study']['status'],'reading')

    def test_handpicked_excerpt_is_organized_once_and_leaves_personal_note_unchanged(self):
        llm=Mock()
        llm.complete_json.side_effect=[RuntimeError('temporary failure'),{'title':'顺序恢复','note':'- 先按页码排序。\n- 再汇总。'}]
        self.app.llm_factory=lambda config:llm
        paper=self.app.paper_library({'url':'https://arxiv.org/abs/2601.00001','title':'Selected Paper'})['paper']
        with self.app.lock,self.app.workspace() as ws,ws.conn:
            paper_hub.update(ws,{'id':paper['id'],'revision':paper['study_revision'],'note':'已有笔记'})
            item=self.app.item(ws,'main')
            text='第一段原话\n第二段原话'
            related={'url':paper['canonical_url'],'title':paper['title'],'source_type':'paper'}
            reply=repo.add_message(ws.conn,item['conversation_id'],'assistant',text,
                                   metadata={'referenced_papers':[related,related]})
            data={'message_id':reply['id'],'selection':text}
            clip=paper_clips.submit(self.app,ws,item,data)
            self.assertEqual((clip['paper_id'],clip['status']),(paper['id'],'pending'))
            worker=self.app.workers[f"paper-clip:{clip['id']}"]
        worker.join(5)
        with self.app.lock,self.app.workspace() as ws,ws.conn:
            failed=paper_clips.get(ws.conn,clip['id'])
            self.assertEqual((failed['status'],failed['selection']),('failed',text))
            paper_clips.submit(self.app,ws,None,{'action':'retry','id':clip['id']})
            worker=self.app.workers[f"paper-clip:{clip['id']}"]
        worker.join(5)
        with self.app.lock,self.app.workspace() as ws,ws.conn:
            result=paper_hub.detail(ws,paper['id']);saved=result['paper']
            self.assertEqual(saved['study']['note'],'已有笔记')
            self.assertEqual((saved['study']['status'],saved['study']['mastery']),('inbox','unknown'))
            self.assertTrue(saved['studied_at'])
            self.assertEqual(paper_hub.catalog(ws,learned_only=True)['total'],1)
            self.assertEqual(result['clips'][0]['title'],'顺序恢复')
            duplicate=paper_clips.submit(self.app,ws,item,data)
            self.assertEqual((duplicate['id'],duplicate['status'],llm.complete_json.call_count),(clip['id'],'ready',2))
            paper_clips.edit(ws.conn,{'id':clip['id'],'revision':1,'note':'改过了'})
            with self.assertRaises(ValueError):paper_clips.edit(ws.conn,{'id':clip['id'],'revision':1,'note':'过期的修改'})

    def test_legacy_excerpts_move_only_when_the_original_append_is_intact(self):
        paper=self.app.paper_library({'url':'https://arxiv.org/abs/2601.00001','title':'Selected Paper'})['paper']
        pid=paper['id']
        revision=paper['study_revision']
        unchanged='> 第一句\n> 第二句\n\n[查看原对话](/history?item=main&message=14)'
        other='> 旧摘录\n\n[查看原对话](/history?item=main&message=17)'
        with self.app.workspace() as ws,ws.conn:
            paper_hub.update(ws,{'id':pid,'revision':revision,'note':'个人想法'})
            first='个人想法\n\n'+unchanged
            paper_hub.update(ws,{'id':pid,'revision':revision+1,'note':first},source='saved_excerpt')
            paper_hub.update(ws,{'id':pid,'revision':revision+2,'note':first+'\n\n'+other},source='saved_excerpt')
            revised=other.replace('旧摘录','自己改过的正文')
            paper_hub.update(ws,{'id':pid,'revision':revision+3,'note':first+'\n\n'+revised+'\n\n其他自己的想法'})
            paper_clips.initialize(ws.conn);paper_clips.initialize(ws.conn)
            result=paper_hub.detail(ws,pid)
            self.assertEqual(result['paper']['study']['note'],'个人想法\n\n'+revised+'\n\n其他自己的想法')
            self.assertEqual([(c['selection'],c['status']) for c in result['clips']],[('第一句\n第二句','failed')])

    def test_excerpt_with_multiple_sources_requires_an_explicit_choice(self):
        with self.app.workspace() as ws,ws.conn:
            item=self.app.item(ws,'main')
            sources=[{'url':f'https://arxiv.org/abs/2601.{index:05d}','title':f'Source {index}','source_type':'paper'}
                     for index in (1,2)]
            reply=repo.add_message(ws.conn,item['conversation_id'],'assistant','Comparison',
                                   metadata={'referenced_papers':sources})
            data={'message_id':reply['id'],'selection':'Comparison'}
            self.assertEqual([p['title'] for p in paper_hub.resolve_excerpt(ws,item,data)['choices']],['Source 1','Source 2'])
            self.assertEqual(paper_hub.catalog(ws)['total'],0)
            with self.assertRaises(ValueError):
                paper_hub.resolve_excerpt(ws,item,{**data,'url':'https://arxiv.org/abs/2601.00003'})
            result=paper_hub.resolve_excerpt(ws,item,{**data,'url':sources[1]['url']})
            self.assertEqual(result['title'],'Source 2')
            unrelated=repo.add_message(ws.conn,item['conversation_id'],'assistant','Unrelated text')
            payload={**data,'message_id':unrelated['id'],'selection':'Unrelated text'}
            self.assertEqual([p['paper_id'] for p in paper_hub.resolve_excerpt(ws,item,payload)['choices']],[result['paper_id']])
            ws.conn.execute("UPDATE messages SET kind='superseded' WHERE id=?",(reply['id'],))
            with self.assertRaises(LookupError):paper_hub.resolve_excerpt(ws,item,data)

    def test_http_state_requires_token_and_conflicting_edit_rolls_back_metadata(self):
        first=self.app.paper_library({'title':'Original','url':'https://arxiv.org/abs/2601.00001','status':'later'})
        pid=first['paper']['id'];server=make_server(self.app,0)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        base='http://127.0.0.1:'+str(server.server_address[1])
        try:
            catalog=requests.get(base+'/api/papers',timeout=5).json()
            self.assertEqual(catalog['total'],0)
            payload={'id':pid,'revision':first['paper']['study']['revision'],'status':'reading'}
            self.assertEqual(requests.post(base+'/api/paper-study',json=payload,timeout=5).status_code,403)
            headers={'X-Lodestar-Token':self.app.token}
            changed=requests.post(base+'/api/paper-study',json=payload,headers=headers,timeout=5)
            self.assertEqual(changed.status_code,200)
            catalog=requests.get(base+'/api/papers',timeout=5).json()
            self.assertEqual([p['id'] for p in catalog['papers']],[pid])
            stale=requests.post(base+'/api/paper-library',headers=headers,json={'action':'save','id':pid,'revision':first['paper']['revision'],
                'study_revision':first['paper']['study']['revision'],'title':'Must roll back','url':first['paper']['canonical_url'],'status':'read'},timeout=5)
            self.assertEqual(stale.status_code,400)
            p=requests.get(base+'/api/papers?id='+str(pid),timeout=5).json()['paper']
            self.assertEqual(p['title'],'Original');self.assertEqual(p['study']['status'],'reading')
            paused=requests.post(base+'/api/paper-study',
                json={'id':pid,'revision':p['study']['revision'],'status':'later'},headers=headers,timeout=5)
            self.assertEqual(paused.status_code,200)
            self.assertEqual(requests.get(base+'/api/papers?status=later',timeout=5).json()['total'],1)
        finally:server.shutdown();server.server_close();thread.join(timeout=5)

    def test_code_example_and_unused_search_hit_are_not_papers(self):
        with self.app.workspace() as ws,ws.conn:
            item=self.app.item(ws,'main')
            repo.add_message(ws.conn,item['conversation_id'],'assistant','```\nhttps://arxiv.org/abs/2601.00001\n```',metadata={'source_details':[{'url':'https://arxiv.org/abs/2601.00002','title':'Unused','source_type':'paper'}]})
            paper_hub.sync(ws);self.assertEqual(paper_hub.catalog(ws)['total'],0)

    def test_dedicated_tool_saves_later_without_personal_memory_and_blocks_background_updates(self):
        with self.app.workspace() as ws,ws.conn:
            item=self.app.item(ws,'main')
            repo.add_message(ws.conn,item['conversation_id'],'user','把这篇论文加入待学。')
        tool=assistant_tools(self.app,item,'paper-tool','把这篇论文加入待学。',lambda:None)['manage_paper']['handler']
        result=tool({'action':'save','url':'https://arxiv.org/abs/2601.00001','title':'Test Paper','status':'later'})
        self.assertEqual(result['paper']['study']['status'],'later')
        with self.app.workspace() as ws:
            self.assertEqual(ws.conn.execute('SELECT COUNT(*) FROM assistant_memories').fetchone()[0],0)
        tool=assistant_tools(self.app,item,'background','',lambda:None,user_authored=False)['manage_paper']['handler']
        with self.assertRaises(ValueError):tool({'action':'update','id':result['paper']['id'],'revision':2,'mastery':'apply'})

    def test_paper_tool_saves_a_sourced_learning_note_and_preserves_edits(self):
        with self.app.workspace() as ws,ws.conn:
            item,source,_=self.seed(ws)
            paper_hub.sync(ws)
            pid=paper_hub.catalog(ws)['papers'][0]['id']
            original=paper_hub.update(ws,{'id':pid,'revision':1,'note':'个人笔记'})['paper']['study']
            repo.add_message(ws.conn,item['conversation_id'],'user','整理这个知识点，放进学习记录。')
        tool=assistant_tools(self.app,item,'paper-note','整理这个知识点，放进学习记录。',lambda:None)['manage_paper']
        args={'action':'record_note','id':pid,'message_id':source['id'],'selection':'Test Paper','title':'学习要点','note':'整理后的内容'}
        self.assertIn('record_note',tool['input_schema']['properties']['action']['enum'])
        with self.assertRaisesRegex(ValueError,'逐字来自'):
            tool['handler']({**args,'selection':'并未出现在消息里的话'})
        saved=tool['handler'](args)
        self.assertEqual(saved['status'],'ready')
        self.assertEqual(saved['url'],f"/papers?paper={pid}&clip={saved['id']}")
        with self.app.workspace() as ws,ws.conn:
            paper_clips.edit(ws.conn,{'id':saved['id'],'revision':1,'note':'手工更新后的摘录笔记'})
        self.assertEqual(tool['handler']({**args,'note':'重复调用'})['id'],saved['id'])
        background=assistant_tools(self.app,item,'background','',lambda:None,user_authored=False)['manage_paper']
        with self.assertRaises(ValueError):
            background['handler'](args)
        with self.app.workspace() as ws,ws.conn:
            current=paper_hub.detail(ws,pid)
            self.assertEqual(current['paper']['study'],original)
            self.assertEqual(len(current['clips']),1)
            self.assertEqual(current['clips'][0]['note'],'手工更新后的摘录笔记')
            ws.conn.execute("UPDATE web_items SET context_after=? WHERE id='main'",(source['id'],))
        with self.assertRaisesRegex(ValueError,'逐字来自'):
            tool['handler'](args)

class ConversationSearchTests(unittest.TestCase):
    setUp=test_web.WebTest.setUp
    tearDown=test_web.WebTest.tearDown

    def test_literal_search_returns_short_safe_data_and_bounded_context(self):
        with self.app.workspace() as ws,ws.conn:
            item=self.app.item(ws,'main');ids=[]
            for i in range(7):ids.append(repo.add_message(ws.conn,item['conversation_id'],'user' if i%2==0 else 'assistant',('x'*1000+'literal 100%_ token'+'y'*1000) if i==3 else 'context '+str(i))['id'])
            result=conversation_search.search(ws,query='100%_')
            self.assertEqual(result['total'],1);self.assertLess(len(result['matches'][0]['excerpt']),245)
            context=conversation_search.context(ws,'main',ids[3])
            self.assertEqual([m['id'] for m in context['messages']],ids[1:6])
            self.assertEqual(conversation_search.search(ws,query='100Xz')['total'],0)
            self.assertEqual(conversation_search.search(ws,role='assistant',query='token')['total'],1)
            self.assertEqual(conversation_search.search(ws,role='user',query='token')['total'],0)

    def test_empty_query_shows_one_recent_hit_per_owned_conversation(self):
        task=self.app.create('Second conversation')
        with self.app.workspace() as ws,ws.conn:
            for id in ('main',task):
                item=self.app.item(ws,id)
                for i in range(3):repo.add_message(ws.conn,item['conversation_id'],'user','recent '+str(i))
            recent=conversation_search.search(ws)
            self.assertEqual(recent['total'],2);self.assertTrue(recent['recent'])
            ws.conn.execute('UPDATE web_items SET owner=? WHERE id=?',('foreign',task))
            self.assertEqual(conversation_search.search(ws)['total'],1)
            with self.assertRaises(LookupError):conversation_search.context(ws,task,recent['matches'][0]['id'])
