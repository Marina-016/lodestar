"""Local-work acceptance uses isolated files, offline native tool calls and real shells."""
import io,json,os,subprocess,sys,tempfile,threading,time,unittest,zipfile
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
import requests
from lodestar.config import Config
from lodestar.web.server import WebApp,make_server
from lodestar.web import local_files as f,local_artifacts as a,local_commands as c
from lodestar.web.tools import assistant_tools
from lodestar.llm import LLMError

def calls(*ops):
    return {'role':'assistant','content':[{'type':'tool_use','id':'local_'+str(i),'name':op.pop('tool'),'input':op} for i,op in enumerate(ops)]}

class LocalFixture(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        # Match the registered root before injecting a replacement via Path.lstat.
        self.base=Path(self.tmp.name).resolve(strict=True)
        self.root=self.base/'project';self.root.mkdir()
        self.app=WebApp(Config(llm_mode='mock',search_mode='mock',workspace_dir=self.base/'state',db_path=self.base/'web.db'),llm_factory=Mock(side_effect=AssertionError('unexpected inference')))
        self.addCleanup(self.app.close)
        (self.root/'main.py').write_text('value = 1\n',encoding='utf-8')
    def connect(self,mode='write'):
        with self.app.workspace() as ws,ws.conn:
            old=f.info(ws,'main');return f.configure(ws,'main',{'path':str(self.root),'mode':mode,'revision':old['revision'] if old else None})
    def run_row(self,rid='local-run'):
        with self.app.workspace() as ws,ws.conn:ws.conn.execute("INSERT INTO web_runs(id,item_id,request_key,status,message,config) VALUES(?,'main',?,'running','fixture','{}')",(rid,rid))
    def command_thread(self,args,**kwargs):
        results=[];errors=[]
        def work():
            try:results.append(c.request(self.app,'main','local-run',args,lambda:None,**kwargs))
            except Exception as e:errors.append(e)
        thread=threading.Thread(target=work);thread.start();self.addCleanup(lambda:thread.join(6))
        return thread,results,errors
    def pending(self,timeout=4):
        until=time.monotonic()+timeout
        while time.monotonic()<until:
            with self.app.workspace() as ws:
                rows=f.state(ws,'main')['commands']
                if rows:return rows[0]
            time.sleep(.02)
        self.fail('no command approval request')
class LocalWorkTests(LocalFixture):
    def test_removed_image_renderer_cannot_create_a_file(self):
        with self.app.workspace() as ws:
            item=dict(self.app.item(ws,'main'))
            with self.assertRaises(ValueError):a.generate(ws,'main',{'format':'visual','name':'old','content':'<svg/>'})
            self.assertFalse(f.state(ws,'main')['artifacts'])
        tools=assistant_tools(self.app,item,None,'fixture',lambda:None)
        self.assertNotIn('render_visual',tools)
        self.assertNotIn('combine_visuals',tools)
        self.assertIn('read_artifact',tools)
        self.assertIn('html',tools['create_artifact']['input_schema']['properties']['format']['enum'])

    def test_permission_scope_private_paths_and_stale_edits(self):
        with self.app.workspace() as ws:
            with self.assertRaises(ValueError):f.read(ws,'main','main.py')
        self.connect('read')
        with self.app.workspace() as ws:
            first=f.read(ws,'main','main.py')
            with self.assertRaises(ValueError):f.write(ws,'main','main.py','new',base_digest=first['digest'])
            with self.assertRaises(ValueError):f.read(ws,'another','main.py')
        self.connect()
        for path in ['../main.py','C:/main.py','.env','.env.local','.git/config','node_modules/a.js','private_key.txt','a:stream','NUL.py','a\nb.py']:
            with self.subTest(path=path),self.app.workspace() as ws:
                with self.assertRaises(ValueError):f.read(ws,'main',path)
        (self.root/'main.py').write_text('external = 3\n',encoding='utf-8')
        with self.app.workspace() as ws:
            with self.assertRaises(ValueError):f.write(ws,'main','main.py','new',base_digest=first['digest'])
        self.assertIn('external', (self.root/'main.py').read_text())
    def test_backups_conflict_and_undo_removal(self):
        self.connect()
        with self.app.workspace() as ws,ws.conn:
            old=f.read(ws,'main','main.py');edited=f.edit(ws,'main','main.py','value = 1','value = 2',old['digest'])
            self.assertIn('+value = 2',f.change(ws,'main',edited['id'])['diff'])
            f.undo(ws,'main',edited['id']);self.assertEqual((self.root/'main.py').read_text(),'value = 1\n')
            removed=f.remove(ws,'main','main.py',old['digest']);self.assertFalse((self.root/'main.py').exists())
            f.undo(ws,'main',removed['id']);self.assertEqual((self.root/'main.py').read_text(),'value = 1\n')
            created=f.write(ws,'main','new.md','draft');(self.root/'new.md').write_text('outside edit',encoding='utf-8')
            with self.assertRaises(ValueError):f.undo(ws,'main',created['id'])
    def test_junction_and_root_replacement_are_rejected(self):
        outside=self.base/'outside';outside.mkdir();(outside/'canary.py').write_text('outside')
        link=self.root/'linked'
        reparse_point=nullcontext()
        if os.name=='nt':
            result=subprocess.run(['cmd','/c','mklink','/J',str(link),str(outside)],capture_output=True)
            if result.returncode==0:
                self.addCleanup(lambda:link.rmdir() if link.exists() else None)
            else:
                # The Windows sandbox can deny junction creation. Exercise the
                # same reparse-point guard with a real directory and file.
                link.mkdir()
                (link/'canary.py').write_text('outside')
                lstat=Path.lstat
                def with_reparse(path):
                    info=lstat(path)
                    if path==link:
                        return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400)
                    return info
                reparse_point=patch.object(Path,'lstat',with_reparse)
        else:link.symlink_to(outside,target_is_directory=True)
        self.connect()
        with reparse_point,self.app.workspace() as ws:
            with self.assertRaises(ValueError):f.read(ws,'main','linked/canary.py')
            self.assertNotIn('linked',json.dumps(f.listing(ws,'main')))
        lstat=Path.lstat
        def replaced_root(path):
            info=lstat(path)
            return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400) if path==self.root else info
        with patch.object(Path,'lstat',replaced_root),self.app.workspace() as ws:
            with self.assertRaises(ValueError):f.read(ws,'main','main.py')
    def test_default_artifacts_native_word_unique_names_and_undo(self):
        with self.app.workspace() as ws,ws.conn:
            first=a.generate(ws,'main',{'format':'md','name':'notes','content':'# Notes\nFixture'})
            second=a.generate(ws,'main',{'format':'md','name':'notes','content':'Second'})
            self.assertEqual(first['name'],'notes.md');self.assertEqual(second['name'],'notes-2.md')
            self.assertEqual(a.get(ws,first['id'])[1],b'# Notes\nFixture')
            word=a.generate(ws,'main',{'format':'docx','name':'review','title':'Local work verification','content':'This isolated fixture verifies real document generation.\n\n## Results\n- Files saved with backups\n- Commands require approval\n\n| Item | Result |\n| --- | --- |\n| Word | Native document |\n| HTML | Isolated preview |\n\n```python\nassert 2 + 2 == 4\n```'})
            raw=a.get(ws,word['id'])[1];self.assertTrue(zipfile.is_zipfile(io.BytesIO(raw)));self.assertIn('Native document',a.read_docx(raw))
            f.undo(ws,'main',first['change_id'])
            with self.assertRaises(LookupError):a.get(ws,first['id'])
        self.assertEqual(list(self.root.iterdir()),[self.root/'main.py'])
    def test_restart_reconciles_file_receipt_and_never_replays_commands(self):
        self.connect();self.run_row()
        with self.app.workspace() as ws,ws.conn:
            change=f.write(ws,'main','created.md','saved')
            ws.conn.execute("UPDATE local_file_changes SET status='prepared' WHERE id=?",(change['id'],))
        thread,result,error=self.command_thread({'command':'Write-Output never','purpose':'fixture'},approval_timeout=.1)
        thread.join(2);self.assertFalse(error);self.assertEqual(result[0]['status'],'expired')
        with self.app.workspace() as ws,ws.conn:
            ws.conn.execute("UPDATE local_commands SET status='approved'");f.recover(ws)
            self.assertEqual(f.change(ws,'main',change['id'])['status'],'applied')
            self.assertEqual(f.state(ws,'main')['commands'][0]['status'],'interrupted')
    def test_reject_approval_no_execution_and_duplicate_no_reapproval(self):
        self.connect();self.run_row()
        args={'command':"'bad' | Set-Content forbidden.txt",'purpose':'rejection fixture'}
        thread,result,error=self.command_thread(args)
        request=self.pending();self.assertFalse((self.root/'forbidden.txt').exists())
        with self.app.workspace() as ws,ws.conn:c.decide(ws,'main',request['id'],False)
        thread.join(3);self.assertFalse(error);self.assertEqual(result[0]['status'],'rejected');self.assertFalse((self.root/'forbidden.txt').exists())
        again=c.request(self.app,'main','local-run',args,lambda:None,approval_timeout=.1)
        self.assertTrue(again['reused']);self.assertEqual(again['status'],'rejected')
    def test_approved_command_actual_output_environment_and_timeout(self):
        self.connect();self.run_row()
        with patch.dict(os.environ,{'LODESTAR_TEST_API_KEY':'fixture-secret-value-12345'}):
            self.assertNotIn('LODESTAR_TEST_API_KEY',c.environment());self.assertIn('[REDACTED]',c.redact('fixture-secret-value-12345'))
            command="Write-Output (2 + 2); if ($env:LODESTAR_TEST_API_KEY) { exit 12 }" if os.name=='nt' else 'echo 4'
            thread,result,error=self.command_thread({'command':command,'purpose':'arithmetic fixture','timeout_seconds':5})
            request=self.pending()
            with self.app.workspace() as ws,ws.conn:c.decide(ws,'main',request['id'],True)
            thread.join(8);self.assertFalse(error);self.assertTrue(result);self.assertEqual(result[0]['exit_code'],0,result);self.assertIn('4',result[0]['output'])
        with self.app.workspace() as ws,ws.conn:ws.conn.execute('DELETE FROM local_commands')
        command='Start-Sleep -Seconds 20' if os.name=='nt' else 'sleep 20'
        thread,result,error=self.command_thread({'command':command,'purpose':'timeout fixture','timeout_seconds':1})
        request=self.pending()
        with self.app.workspace() as ws,ws.conn:c.decide(ws,'main',request['id'],True)
        thread.join(6);self.assertFalse(error);self.assertTrue(result);self.assertEqual(result[0]['status'],'timeout')
    def test_background_policy_and_secrets_tools(self):
        self.connect()
        with self.app.workspace() as ws:item=dict(self.app.item(ws,'main'))
        tools=assistant_tools(self.app,item,'fixture','test',lambda:None,user_authored=False)
        self.assertNotIn('edit_file',tools);self.assertNotIn('run_local_command',tools)
        blocked=assistant_tools(self.app,item,'fixture','test',lambda:None,execution_policy={'external_retrieval':'blocked'})
        self.assertNotIn('run_local_command',blocked)
        with patch.dict(os.environ,{'FIXTURE_API_TOKEN':'fixture-secret-read-value'}):
            (self.root/'main.py').write_text('value="fixture-secret-read-value"',encoding='utf-8')
            with self.assertRaises(ValueError):tools['read_file']['handler']({'path':'main.py'})

    def test_running_cancellation_cleans_up_child_processes(self):
        self.connect();self.run_row()
        # A child would write a marker after cancellation if process-tree cleanup failed.
        child=self.root/'late_child.py'
        child.write_text("import time\nfrom pathlib import Path\nPath('child_started.txt').write_text('started')\ntime.sleep(2)\nPath('child_survived.txt').write_text('bad')\n",encoding='utf-8')
        parent=self.root/'parent.py'
        parent.write_text("import subprocess,sys,time\nsubprocess.Popen([sys.executable,'late_child.py'])\ntime.sleep(15)\n",encoding='utf-8')
        command="& '"+sys.executable.replace("'","''")+"' parent.py" if os.name=='nt' else sys.executable+' parent.py'
        thread,result,error=self.command_thread({'command':command,'purpose':'process cleanup fixture','timeout_seconds':10})
        request=self.pending()
        with self.app.workspace() as ws,ws.conn:c.decide(ws,'main',request['id'],True)
        until=time.monotonic()+5
        while time.monotonic()<until and not (self.root/'child_started.txt').exists():time.sleep(.02)
        self.assertTrue((self.root/'child_started.txt').exists(),'fixture child did not start')
        with self.app.workspace() as ws,ws.conn:c.cancel(ws,'main',request['id'])
        thread.join(5);self.assertFalse(error);self.assertTrue(result);self.assertEqual(result[0]['status'],'cancelled')
        time.sleep(2.2);self.assertFalse((self.root/'child_survived.txt').exists(),'cancelled child survived')

    def test_stop_while_pending_and_permission_change_do_not_run_command(self):
        self.connect();self.run_row();stop=threading.Event();errors=[]
        def check():
            if stop.is_set():raise LLMError('stopped',code='cancelled')
        def work():
            try:c.request(self.app,'main','local-run',{'command':'Write-Output never','purpose':'pending stop fixture'},check)
            except LLMError as exc:errors.append(exc.code)
        thread=threading.Thread(target=work);thread.start();request=self.pending();stop.set();thread.join(3)
        self.assertFalse(thread.is_alive());self.assertEqual(errors,['cancelled'])
        with self.app.workspace() as ws,ws.conn:
            self.assertEqual(c.row(ws,'main',request['id'])['status'],'cancelled')
            with self.assertRaises(ValueError):c.decide(ws,'main',request['id'],True)
            with self.assertRaises(ValueError):f.configure(ws,'main',{'path':str(self.root),'mode':'read','revision':1})

class LocalHTTPTests(LocalFixture):
    def setUp(self):
        super().setUp();self.http=make_server(self.app,port=0);threading.Thread(target=self.http.serve_forever,daemon=True).start()
        self.addCleanup(self.http.server_close);self.addCleanup(self.http.shutdown)
        self.url='http://127.0.0.1:'+str(self.http.server_port)
        self.headers={'X-Lodestar-Token':self.app.token}
    def post(self,path,data):return requests.post(self.url+path,json={'item':'main',**data},headers=self.headers,timeout=4)
    def test_http_edit_auth_preview_and_receipts(self):
        self.assertNotEqual(requests.post(self.url+'/api/local-workspace',json={'path':str(self.root)}).status_code,200)
        self.assertEqual(self.post('/api/local-workspace',{'path':str(self.root),'mode':'write'}).status_code,200)
        read=requests.get(self.url+'/api/local-file',params={'item':'main','path':'main.py'},timeout=4).json()
        save=self.post('/api/local-file',{'path':'main.py','content':'value = 4\n','base_digest':read['digest']})
        self.assertEqual(save.status_code,200,save.text);self.assertEqual((self.root/'main.py').read_text(),'value = 4\n')
        self.assertNotEqual(self.post('/api/local-file',{'path':'main.py','content':'stale','base_digest':read['digest']}).status_code,200)
        with self.app.workspace() as ws,ws.conn:
            artifact=a.generate(ws,'main',{'format':'html','name':'page','content':'<h1>Fixture</h1><script>window.test=1</script>'})
            word=a.generate(ws,'main',{'format':'docx','name':'word','content':'Word preview fixture'})
        preview=requests.get(self.url+artifact['preview_url'],timeout=4)
        self.assertIn("connect-src 'none'",preview.headers['Content-Security-Policy']);self.assertIn('sandbox allow-scripts',preview.headers['Content-Security-Policy'])
        download=requests.get(self.url+artifact['download_url'],timeout=4);self.assertIn('attachment',download.headers['Content-Disposition'])
        self.assertIn('Word preview fixture',requests.get(self.url+word['preview_url'],timeout=4).text)
        for path in ['/local-work.mjs','/local-work.css']:
            self.assertEqual(requests.get(self.url+path,timeout=4).status_code,200)
    def test_older_receipt_remains_previewable_outside_recent_artifact_list(self):
        with self.app.workspace() as ws,ws.conn:
            old=a.generate(ws,'main',{'format':'md','name':'older','content':'persistent result'})
            for i in range(31):a.generate(ws,'main',{'format':'md','name':'recent'+str(i),'content':'recent'})
            self.assertNotIn(old['id'],[r['id'] for r in f.state(ws,'main')['artifacts']])
        info=requests.get(self.url+'/api/local-artifact-info',params={'id':old['id'],'item':'main'},timeout=4)
        self.assertEqual(info.status_code,200,info.text);self.assertEqual(info.json()['name'],'older.md')
        other=self.app.create('Other fixture')
        self.assertEqual(requests.get(self.url+'/api/local-artifact-info',params={'id':old['id'],'item':other},timeout=4).status_code,404)
        self.assertEqual(requests.get(self.url+old['preview_url'],timeout=4).text,'persistent result')

    def test_native_dialogue_edits_waits_for_user_executes_and_generates(self):
        self.connect();(self.root/'check.py').write_text("from main import value\nassert value == 2\nprint('fixture passed')\n",encoding='utf-8')
        counter=[0]
        def step(system,messages,tools,on_text):
            index=counter[0];counter[0]+=1
            if index==0:return calls({'tool':'read_file','path':'main.py'})
            if index==1:return calls({'tool':'edit_file','path':'main.py','old_text':'value = 1','new_text':'value = 2','base_digest':f.digest((self.root/'main.py').read_bytes())})
            if index==2:
                command="& '"+sys.executable.replace("'","''")+"' check.py" if os.name=='nt' else sys.executable+' check.py'
                return calls({'tool':'run_local_command','command':command,'purpose':'验证这次代码修改','timeout_seconds':10})
            if index==3:return calls(*[{'tool':'create_artifact','format':kind,'name':'result','content':'<h1>Fixture</h1>' if kind=='html' else '# Results\nThe isolated code check passed.'} for kind in ('md','html','docx')])
            return {'role':'assistant','content':[{'type':'text','text':'已修改代码，检查通过，三个产物已保存。'}]}
        llm=Mock();llm.dialogue_step.side_effect=step;llm.model='offline-fixture';llm.complete_json.return_value={'items':[]}
        self.app.llm_factory=lambda config:llm
        run=self.app.submit('main','修改这个本地项目并生成文件','local-e2e')
        request=self.pending(timeout=6);self.assertEqual(request['status'],'pending');self.assertEqual(counter[0],3)
        self.assertFalse((self.root/'artifacts').exists())
        decision=self.post('/api/local-command-decision',{'id':request['id'],'approve':True});self.assertEqual(decision.status_code,200,decision.text)
        until=time.monotonic()+15
        while time.monotonic()<until:
            result=self.app.events(run,0)
            if result['run']['status'] not in ('queued','running','cancelling'):break
            time.sleep(.03)
        self.assertEqual(result['run']['status'],'completed',result['run']);self.assertEqual(counter[0],5)
        self.assertEqual((self.root/'main.py').read_text(),'value = 2\n')
        with self.app.workspace() as ws:
            state=f.state(ws,'main');self.assertEqual(len(state['artifacts']),3)
            command=c.row(ws,'main',request['id']);self.assertEqual(command['exit_code'],0);self.assertIn('fixture passed',command['output'])
        receipts=self.app.state()['messages'][-1]['metadata']['action_receipts']
        self.assertEqual([r['action'] for r in receipts],['local_file','local_command','local_artifact','local_artifact','local_artifact'])

if __name__=='__main__':unittest.main()
