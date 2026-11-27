"""User-approved terminal execution. CWD is scoped; this is not an OS sandbox."""
import hashlib,json,os,re,signal,subprocess,sys,threading,time,uuid
from pathlib import Path
from lodestar.web import local_files as files

SECRET_NAME=re.compile(r'KEY|TOKEN|SECRET|PASSWORD|AUTH|CREDENTIAL',re.I)
def secrets():return [v for k,v in os.environ.items() if SECRET_NAME.search(k) and len(v)>=8]
def redact(text):
    for value in secrets():text=text.replace(value,'[REDACTED]')
    return re.sub(r'\b(?:sk-[A-Za-z0-9_-]{16,}|AKIA[A-Z0-9]{16})\b','[REDACTED]',text)
def environment():
    env={k:v for k,v in os.environ.items() if not SECRET_NAME.search(k) and not k.upper().startswith('LODESTAR_')
         and k.upper() not in ('PYTHONPATH','PYTHONSTARTUP','PYTHONINSPECT','BASH_ENV','ENV')}
    env.update(PYTHONIOENCODING='utf-8',PYTHONUTF8='1',NO_COLOR='1',GIT_TERMINAL_PROMPT='0',PIP_DISABLE_PIP_VERSION_CHECK='1')
    return env

class WindowsJob:
    def __init__(self,process):
        import ctypes
        from ctypes import wintypes as w
        class Basic(ctypes.Structure):
            _fields_=[('process_time',ctypes.c_longlong),('job_time',ctypes.c_longlong),('flags',w.DWORD),('min_ws',ctypes.c_size_t),('max_ws',ctypes.c_size_t),('processes',w.DWORD),('affinity',ctypes.c_size_t),('priority',w.DWORD),('scheduling',w.DWORD)]
        class IO(ctypes.Structure):_fields_=[(name,ctypes.c_ulonglong) for name in ('read_ops','write_ops','other_ops','read_bytes','write_bytes','other_bytes')]
        class Extended(ctypes.Structure):_fields_=[('basic',Basic),('io',IO),('process_memory',ctypes.c_size_t),('job_memory',ctypes.c_size_t),('peak_process',ctypes.c_size_t),('peak_job',ctypes.c_size_t)]
        api=ctypes.WinDLL('kernel32',use_last_error=True)
        api.CreateJobObjectW.argtypes=[ctypes.c_void_p,w.LPCWSTR];api.CreateJobObjectW.restype=w.HANDLE
        api.SetInformationJobObject.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD];api.SetInformationJobObject.restype=w.BOOL
        api.AssignProcessToJobObject.argtypes=[w.HANDLE,w.HANDLE];api.AssignProcessToJobObject.restype=w.BOOL
        api.CloseHandle.argtypes=[w.HANDLE];api.CloseHandle.restype=w.BOOL
        self.api=api;self.handle=api.CreateJobObjectW(None,None)
        info=Extended();info.basic.flags=0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not self.handle or not api.SetInformationJobObject(self.handle,9,ctypes.byref(info),ctypes.sizeof(info)) or not api.AssignProcessToJobObject(self.handle,w.HANDLE(int(process._handle))):
            if self.handle:api.CloseHandle(self.handle);self.handle=None
            raise OSError('无法建立命令进程树控制，命令没有启动')
    def close(self):
        if self.handle:self.api.CloseHandle(self.handle);self.handle=None

def row(ws,item_id,cid,*,output=True):
    value=ws.conn.execute('SELECT * FROM local_commands WHERE id=? AND item_id=?',(cid,item_id)).fetchone()
    if not value:raise LookupError('找不到这条命令')
    value=dict(value)
    if not output:value.pop('output',None)
    value.pop('request_key',None)
    return value
def decide(ws,item_id,cid,approve):
    if type(approve) is not bool:raise ValueError('命令确认无效')
    value=row(ws,item_id,cid)
    if value['status']!='pending':raise ValueError('命令已确认或结束，不会重复执行')
    if approve:
        work=files.require(ws,item_id,write=True)
        if work['revision']!=value['workspace_revision'] or work['root']!=value['root']:raise ValueError('目录权限已变化，请重新请求命令')
        active=ws.conn.execute("SELECT 1 FROM web_runs WHERE id=? AND item_id=? AND status='running'",(value['run_id'],item_id)).fetchone()
        if not active:raise ValueError('原任务已停止，命令不会运行')
    ws.conn.execute('UPDATE local_commands SET status=?,finished_at=? WHERE id=? AND status=?',('approved' if approve else 'rejected',None if approve else files.now(),cid,'pending'))
    return {'id':cid,'status':'approved' if approve else 'rejected'}
def cancel(ws,item_id,cid):
    value=row(ws,item_id,cid)
    if value['status'] in ('pending','approved','running'):
        ws.conn.execute("UPDATE local_commands SET status='cancelled',error='用户停止了命令',finished_at=? WHERE id=?",(files.now(),cid))
    return {'id':cid,'status':'cancelled' if value['status'] in ('pending','approved','running') else value['status']}

def execute(app,item_id,cid,check_cancel):
    with app.workspace() as ws,ws.conn:
        value=row(ws,item_id,cid);work=files.require(ws,item_id,write=True)
        if value['status']!='approved' or work['revision']!=value['workspace_revision'] or work['root']!=value['root']:raise ValueError('命令未获有效批准')
        cwd=files.target(work['root'],value['cwd'],allow_root=True)
        if not cwd.is_dir():raise ValueError('命令目录不存在')
        ws.conn.execute("UPDATE local_commands SET status='running',started_at=? WHERE id=?",(files.now(),cid))
    proc=None;job=None;parts=[];size=0;truncated=False;reader=None;stopped='';error=''
    guard=threading.Lock();bytes_seen=[0]
    try:
        check_cancel()
        worker=Path(__file__).with_name('local_command_worker.py')
        proc=subprocess.Popen([sys.executable,'-I','-u',str(worker)],cwd=cwd,env=environment(),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),start_new_session=os.name!='nt')
        if os.name=='nt':job=WindowsJob(proc)
        proc.stdin.write((json.dumps({'start':True,'command':value['command']})+'\n').encode());proc.stdin.flush();proc.stdin.close()
        def drain():
            nonlocal size,truncated
            try:
                while True:
                    block=proc.stdout.read1(4096)
                    if not block:break
                    with guard:
                        bytes_seen[0]+=len(block)
                        if size<40000:parts.append(block[:40000-size]);size+=len(parts[-1])
                        if bytes_seen[0]>40000:truncated=True
            except (OSError,ValueError):pass
        reader=threading.Thread(target=drain,daemon=True);reader.start();until=time.monotonic()+value['timeout']
        while proc.poll() is None:
            check_cancel()
            with app.workspace() as ws:status=row(ws,item_id,cid)['status']
            if status=='cancelled':stopped='cancelled';break
            if time.monotonic()>until:stopped='timeout';break
            if bytes_seen[0]>2000000:stopped='output_limit';break
            time.sleep(.05)
    except Exception as exc:
        from lodestar.llm import LLMError
        stopped='cancelled' if isinstance(exc,LLMError) and exc.code=='cancelled' else 'error'
        error='命令已停止' if stopped=='cancelled' else '命令执行器未能完成：'+type(exc).__name__
    finally:
        if job:job.close()
        elif proc:
            if os.name!='nt':
                try:os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError:pass
            elif proc.poll() is None:proc.kill()
        if proc:
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
            if reader:reader.join(timeout=3)
            if proc.stdout:proc.stdout.close()
        text=redact(b''.join(parts).decode('utf-8',errors='replace'))
        exit_code=proc.returncode if proc else None
        status=stopped or ('completed' if exit_code==0 else 'error')
        if status=='timeout':error='命令达到超时限制，已停止进程树'
        if status=='output_limit':error='命令输出超过限制，已停止进程树'
        with app.workspace() as ws,ws.conn:
            ws.conn.execute('UPDATE local_commands SET status=?,output=?,exit_code=?,truncated=?,finished_at=?,error=? WHERE id=?',(status,text,exit_code,int(truncated),files.now(),error,cid))
            app.record_action(ws,value['run_id'],{'action':'local_command','id':cid,'status':status,'exit_code':exit_code})
    check_cancel()
    with app.workspace() as ws:return row(ws,item_id,cid)

def request(app,item_id,run_id,args,check_cancel,on_progress=None,*,approval_timeout=300):
    command=args.get('command','');purpose=args.get('purpose','');timeout=args.get('timeout_seconds',60);cwd=args.get('cwd','')
    if not isinstance(command,str) or not 1<=len(command)<=4000 or '\0' in command or not isinstance(purpose,str) or not 1<=len(purpose)<=300 or type(timeout) is not int or not 1<=timeout<=120:raise ValueError('命令、说明或超时设置无效')
    if redact(command)!=command:raise ValueError('命令包含凭据内容，请使用不暴露凭据的方式')
    check_cancel()
    with app.lock,app.workspace() as ws,ws.conn:
        work=files.require(ws,item_id,write=True);directory=files.target(work['root'],cwd,allow_root=True)
        if not directory.is_dir():raise ValueError('命令目录不存在')
        latest=ws.conn.execute('SELECT id FROM local_file_changes WHERE item_id=? ORDER BY rowid DESC LIMIT 1',(item_id,)).fetchone()
        key=hashlib.sha256(json.dumps([run_id,work['revision'],command,cwd,timeout,latest[0] if latest else '',uuid.uuid4().hex if args.get('repeat') else ''],ensure_ascii=False).encode()).hexdigest()
        previous=ws.conn.execute('SELECT id,status FROM local_commands WHERE request_key=?',(key,)).fetchone()
        if previous:
            value=row(ws,item_id,previous['id'])
            if value['status'] not in ('pending','approved','running'):return {**value,'reused':True}
            cid=previous['id']
        else:
            if ws.conn.execute("SELECT 1 FROM local_commands WHERE run_id=? AND status IN ('rejected','cancelled')",(run_id,)).fetchone():raise ValueError('这轮已有命令被拒绝或停止，请等待用户下一次明确请求，不要换一种命令绕过')
            cid=uuid.uuid4().hex
            ws.conn.execute('INSERT INTO local_commands(id,item_id,run_id,workspace_revision,root,cwd,command,purpose,timeout,status,created_at,request_key) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                (cid,item_id,run_id,work['revision'],work['root'],files.relative(cwd,allow_root=True),command,purpose,timeout,'pending',files.now(),key))
    if on_progress:on_progress('await_command_approval')
    until=time.monotonic()+approval_timeout
    try:
        while time.monotonic()<until:
            check_cancel()
            with app.workspace() as ws:value=row(ws,item_id,cid)
            if value['status']=='approved':
                if on_progress:on_progress('run_local_command')
                return execute(app,item_id,cid,check_cancel)
            if value['status']!='pending':return value
            time.sleep(.1)
        with app.workspace() as ws,ws.conn:ws.conn.execute("UPDATE local_commands SET status='expired',error='等待确认超时，命令未运行',finished_at=? WHERE id=? AND status='pending'",(files.now(),cid))
        with app.workspace() as ws:return row(ws,item_id,cid)
    except Exception:
        with app.workspace() as ws,ws.conn:cancel(ws,item_id,cid)
        raise
