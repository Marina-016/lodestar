import json
import unittest
from unittest.mock import patch
from tests import test_project_files
from lodestar.web import project_insights as insights, project_files, paper_hub, memory
from lodestar import project_workspaces as git


class ProjectInsightTests(unittest.TestCase):
    setUp = test_project_files.FilePermissionTests.setUp
    allow = test_project_files.FilePermissionTests.allow

    def inspect(self, **data):
        return insights.handle(self.app,dict(project_id=self.pid, **data))

    def seed(self):
        (self.path/'memory.py').write_text('import torch\n\ndef retrieve(query):\n    return search(query)\n',encoding='utf8')
        self.allow()
        with self.app.workspace() as ws,ws.conn:
            pid = paper_hub.remember(ws,{'title':'Retrieve and rerank','url':'https://arxiv.org/abs/2601.00001'},
                                     kind='arxiv',ref='2601.00001',project_id=self.pid)
            packet = dict(ident='2601.00001v1',title='Retrieve and rerank',source='PDF',
                          chunks=[dict(id=1,page=3,kind='text',section='Method',
                                       text='We use a cross encoder for reranking the top candidates.')])
            ws.conn.execute("INSERT INTO study_snapshots VALUES(?,1,'v1',?,NULL,CURRENT_TIMESTAMP)",(pid,json.dumps(packet)))
        return pid

    def test_index_review_and_project_isolation(self):
        pid=self.seed()
        view=self.inspect()
        self.assertEqual(view['updated'],1)
        self.assertEqual(view['modules'][0]['imports'],['torch'])
        self.assertEqual(view['modules'][0]['symbols'][0]['line'],3)
        match=view['suggestions'][0]
        self.assertEqual((match['line'],match['page'],match['topic'],match['similar']),(3,3,'重排序',False))
        with patch.object(insights,'analyze',side_effect=AssertionError('index should be reused')):
            self.assertEqual(self.inspect()['updated'],0)
        self.assertFalse(insights.handle(self.app,dict(project_id=self.other))['suggestions'])
        args=dict(action='review',key=match['key'],paper_id=pid,previous='pending',state='adopted')
        self.assertEqual(self.inspect(**args)['suggestions'][0]['state'],'adopted')
        with self.assertRaises(memory.MemoryBusy):
            self.inspect(**args)
        args.update(previous='adopted',state='deferred')
        self.assertEqual(self.inspect(**args)['suggestions'][0]['state'],'deferred')
        (self.path/'memory.py').write_text('def retrieve(query): pass')
        self.assertEqual(self.inspect()['invalid'],['memory.py'])
        with self.assertRaises(memory.MemoryBusy):
            self.inspect(**args)
        self.allow()
        self.assertEqual(self.inspect()['suggestions'][0]['state'],'pending')

    def test_revocation_and_head_change(self):
        self.seed()
        self.inspect()
        git._run(self.path,'commit','--allow-empty','-qm','new')
        self.assertFalse(self.inspect()['suggestions'])
        self.allow()
        self.assertTrue(self.inspect()['suggestions'])
        with self.app.workspace() as ws, ws.conn:
            project_files.save(ws,self.pid,{'path':'memory.py','approved':False})
            self.assertFalse(ws.conn.execute('SELECT * FROM project_module_index').fetchall())
        self.assertFalse(self.inspect()['modules'])

    def test_no_match_for_abstract_or_bibliography(self):
        pid=self.seed()
        with self.app.workspace() as ws,ws.conn:
            ws.conn.execute("""UPDATE study_snapshots SET packet=json_set(packet,'$.source','摘要')""")
        self.assertFalse(self.inspect(paper_id=pid)['suggestions'])
        with self.app.workspace() as ws,ws.conn:
            ws.conn.execute("""UPDATE study_snapshots SET packet=json_set(packet,'$.source','PDF','$.chunks[0].kind','reference')""")
        self.assertFalse(self.inspect()['suggestions'])

    def test_revision_and_invalid_inputs(self):
        fields={'issues':'重排序耗时','constraints':'CPU only'}
        saved=self.inspect(action='save',revision=0,fields=fields)
        self.assertEqual(saved['fields'],fields)
        with self.assertRaises(memory.MemoryBusy):
            self.inspect(action='save',revision=0,fields={})
        with self.assertRaises(ValueError):
            self.inspect(action='save',revision=1,fields={'other':'no'})
        self.assertFalse(insights.handle(self.app,dict(project_id=self.other))['brief']['fields'])
        self.seed()
        self.assertTrue(self.inspect()['suggestions'][0]['issue'])
