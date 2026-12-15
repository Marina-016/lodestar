"""Explicit per-conversation workspaces and recoverable local file changes."""
from __future__ import annotations
import difflib,hashlib,os,re,stat,tempfile,uuid
from datetime import datetime,timezone
from pathlib import Path,PurePosixPath

SCHEMA='''
CREATE TABLE IF NOT EXISTS local_workspaces(item_id TEXT PRIMARY KEY,root TEXT NOT NULL,mode TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS local_file_changes(
 id TEXT PRIMARY KEY,item_id TEXT NOT NULL,run_id TEXT,root TEXT NOT NULL,path TEXT NOT NULL,
 operation TEXT NOT NULL,before_hash TEXT NOT NULL,after_hash TEXT NOT NULL,backup TEXT,
 diff TEXT NOT NULL DEFAULT '',status TEXT NOT NULL,created_at TEXT NOT NULL,error TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS local_changes_item ON local_file_changes(item_id,created_at);
CREATE TABLE IF NOT EXISTS local_artifacts(
 id TEXT PRIMARY KEY,item_id TEXT NOT NULL,run_id TEXT,name TEXT NOT NULL,kind TEXT NOT NULL,
 path TEXT NOT NULL,snapshot TEXT NOT NULL,digest TEXT NOT NULL,size INTEGER NOT NULL,
 change_id TEXT,status TEXT NOT NULL DEFAULT 'ready',created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS local_commands(
 id TEXT PRIMARY KEY,item_id TEXT NOT NULL,run_id TEXT NOT NULL,workspace_revision INTEGER NOT NULL,
 root TEXT NOT NULL,cwd TEXT NOT NULL,command TEXT NOT NULL,purpose TEXT NOT NULL,timeout INTEGER NOT NULL,
 status TEXT NOT NULL,output TEXT NOT NULL DEFAULT '',exit_code INTEGER,truncated INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL,started_at TEXT,finished_at TEXT,error TEXT NOT NULL DEFAULT '',request_key TEXT NOT NULL UNIQUE);
'''
MAX_TEXT=256000
EXCLUDED={'.git','.hg','.svn','.venv','venv','node_modules','__pycache__','.aws','.ssh','.azure','.kube','.codex','.agents','.cache','dist','build','.next','vault-backups'}
SAFE_DOT={'.github','.gitignore','.gitattributes','.editorconfig','.prettierrc','.prettierignore','.eslintrc','.npmrc.example','.vscode'}
SECRET=re.compile(r'(^\.env($|\.)|credentials?|secrets?|private[_-]?key|id_rsa|id_ed25519|\.pem$|\.p12$|\.pfx$|\.key$)',re.I)
RESERVED={'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}
TEXT_EXT={'.txt','.md','.markdown','.html','.htm','.css','.scss','.sass','.less','.js','.mjs','.cjs','.jsx','.ts','.tsx','.json','.jsonc','.yml','.yaml','.toml','.ini','.cfg','.conf','.xml','.svg','.py','.pyi','.ps1','.bat','.cmd','.sh','.bash','.zsh','.sql','.rs','.go','.java','.kt','.c','.h','.cpp','.hpp','.cs','.vue','.svelte','.csv','.tsv','.r','.rb','.php','.tex','.ipynb','.gitignore','.gitattributes'}

def now():return datetime.now(timezone.utc).isoformat(timespec='seconds')
def digest(data):return hashlib.sha256(data).hexdigest()
def initialize(ws):ws.conn.executescript(SCHEMA)
def linked(path):
    return path.is_symlink() or bool(getattr(path.lstat(),'st_file_attributes',0)&0x400)
def root_path(value):
    if not isinstance(value,str) or not value.strip() or len(value)>1000:raise ValueError('请选择本地工作目录')
    path=Path(value).expanduser()
    if not path.is_absolute() or str(path).startswith('\\\\') or path==Path(path.anchor) or not path.is_dir():raise ValueError('请选择一个已存在的本地目录，不能使用磁盘根目录或网络路径')
    if any(linked(p) for p in (path,*path.parents)):raise ValueError('工作目录不能经过符号链接或重解析点')
    return path.resolve()
def relative(value,*,allow_root=False):
    if not isinstance(value,str) or len(value)>1000 or any(ord(c)<32 for c in value) or ':' in value:raise ValueError('文件路径无效')
    value=value.replace('\\','/')
    if allow_root and value in ('','.'):return ''
    parts=value.split('/')
    if not value or value.startswith('/') or any(p in ('','.', '..') or p.endswith((' ','.')) for p in parts):raise ValueError('请使用工作目录内的相对路径')
    if any(p.split('.')[0].upper() in RESERVED or any(c in p for c in '<>"|?*') for p in parts):raise ValueError('路径包含不支持的文件名')
    if any(p.lower() in EXCLUDED or SECRET.search(p) or (p.startswith('.') and p.lower() not in SAFE_DOT) for p in parts):raise ValueError('该路径包含私密文件或排除目录')
    return '/'.join(parts)
def target(root,path,*,allow_root=False):
    path=relative(path,allow_root=allow_root);root=Path(root)
    if not root.is_dir() or any(linked(p) for p in (root,*root.parents)):raise ValueError('工作目录已变化，请重新连接')
    result=root/path
    cursor=root
    for part in PurePosixPath(path).parts:
        cursor=cursor/part
        if cursor.exists() or cursor.is_symlink():
            if linked(cursor):raise ValueError('不访问符号链接或重解析点')
    if not result.resolve().is_relative_to(root.resolve()):raise ValueError('文件超出工作目录')
    return result
def require(ws,item_id,*,write=False):
    row=ws.conn.execute('SELECT * FROM local_workspaces WHERE item_id=?',(item_id,)).fetchone()
    if not row:raise ValueError('请先在对话的“工作目录”中连接本地目录')
    row=dict(row)
    if write and row['mode']!='write':raise ValueError('当前目录为只读，请先允许修改文件')
    root_path(row['root'])
    return row
def configure(ws,item_id,data):
    if not ws.conn.execute("SELECT 1 FROM web_items WHERE id=? AND owner='local'",(item_id,)).fetchone():raise LookupError('找不到对话')
    if ws.conn.execute("SELECT 1 FROM web_runs WHERE item_id=? AND status IN ('queued','running','cancelling')",(item_id,)).fetchone():raise ValueError('请先停止当前回答，再更换工作目录或权限')
    old=ws.conn.execute('SELECT * FROM local_workspaces WHERE item_id=?',(item_id,)).fetchone()
    if old and data.get('revision')!=old['revision']:raise ValueError('目录设置已变化，请刷新后重试')
    if data.get('action')=='disconnect':
        ws.conn.execute('DELETE FROM local_workspaces WHERE item_id=?',(item_id,))
        return None
    root=root_path(data.get('path',''));mode=data.get('mode','read')
    if mode not in ('read','write'):raise ValueError('目录权限无效')
    revision=old['revision']+1 if old else 1
    ws.conn.execute('INSERT INTO local_workspaces VALUES(?,?,?,?) ON CONFLICT(item_id) DO UPDATE SET root=excluded.root,mode=excluded.mode,revision=excluded.revision',(item_id,str(root),mode,revision))
    return {'root':str(root),'mode':mode,'revision':revision}
def info(ws,item_id):
    row=ws.conn.execute('SELECT root,mode,revision FROM local_workspaces WHERE item_id=?',(item_id,)).fetchone()
    return dict(row) if row else None
def text_file(path):return path.suffix.lower() in TEXT_EXT or path.name in ('Dockerfile','Makefile','LICENSE','README','.editorconfig','.prettierrc')
def read_bytes(file,limit=MAX_TEXT):
    if not file.is_file() or file.stat().st_size>limit or file.stat().st_nlink>1:raise ValueError('文件不是普通文件或超过大小限制')
    with file.open('rb') as stream:data=stream.read(limit+1)
    if len(data)>limit:raise ValueError('文件超过大小限制')
    return data
def decode(data):
    if b'\0' in data:raise ValueError('该文件是二进制文件')
    try:return data.decode('utf-8-sig')
    except UnicodeDecodeError:raise ValueError('目前只编辑 UTF-8 文本文件') from None
def read(ws,item_id,path,*,start_line=1,line_count=200):
    if type(start_line) is not int or start_line<1 or type(line_count) is not int or not 1<=line_count<=1000:raise ValueError('行范围无效')
    work=require(ws,item_id);file=target(work['root'],path)
    if file.suffix.lower()=='.docx':
        from lodestar.web.local_artifacts import read_docx
        data=read_bytes(file,2000000);text=read_docx(data)
    else:
        if not text_file(file):raise ValueError('这个文件类型暂不支持文本读取')
        data=read_bytes(file);text=decode(data)
    lines=text.splitlines(keepends=True);content=''.join(lines[start_line-1:start_line-1+line_count]);truncated=len(content)>40000
    return {'path':relative(path),'digest':digest(data),'content':content[:40000],'start_line':start_line,'total_lines':len(lines),'truncated':truncated or start_line-1+line_count<len(lines),'editable':text_file(file)}
def walk(root,path='',depth=2):
    directory=target(root,path,allow_root=True)
    if not directory.is_dir():raise ValueError('这不是一个目录')
    seen=0
    for base,dirs,files in os.walk(directory,followlinks=False):
        base=Path(base);level=len(base.relative_to(directory).parts)
        allowed=[]
        for name in sorted(dirs):
            try:
                rel=(base/name).relative_to(root).as_posix();target(root,rel)
                allowed.append(name)
            except (ValueError,OSError):continue
        dirs[:]=allowed if level<depth-1 else []
        for name in [*allowed,*sorted(files)]:
            seen+=1
            if seen>3000:return
            try:
                file=target(root,(base/name).relative_to(root).as_posix());yield file
            except (ValueError,OSError):continue
def listing(ws,item_id,path='',depth=2):
    if type(depth) is not int or not 1<=depth<=5:raise ValueError('目录深度应为 1–5')
    work=require(ws,item_id);root=Path(work['root']);rows=[];truncated=False
    for file in walk(root,path,depth):
        if len(rows)>=200:truncated=True;break
        rows.append({'path':file.relative_to(root).as_posix(),'kind':'directory' if file.is_dir() else 'file','size':file.stat().st_size if file.is_file() else None})
    return {'entries':rows,'truncated':truncated,'root':str(root)}
def search(ws,item_id,query,path=''):
    if not isinstance(query,str) or not 1<=len(query)<=200:raise ValueError('搜索词应为 1–200 字')
    work=require(ws,item_id);root=Path(work['root']);matches=[];scanned=0;budget=8000000;truncated=False
    needle=query.casefold()
    for file in walk(root,path,32):
        if not file.is_file() or not text_file(file):continue
        if scanned>=1000 or budget<=0 or len(matches)>=60:truncated=True;break
        scanned+=1
        try:data=read_bytes(file,min(MAX_TEXT,budget));text=decode(data)
        except (ValueError,OSError):continue
        budget-=len(data)
        for i,line in enumerate(text.splitlines(),1):
            if needle in line.casefold():
                matches.append({'path':file.relative_to(root).as_posix(),'line':i,'text':line[:400]})
                if len(matches)>=60:truncated=True;break
    return {'matches':matches,'scanned_files':scanned,'truncated':truncated}
def private_dir(ws,name):
    path=ws.config.workspace_dir/'local-work'/name;path.mkdir(parents=True,exist_ok=True);return path
def managed_output(ws,item_id):
    path=private_dir(ws,'outputs')/item_id;path.mkdir(exist_ok=True);return path.resolve()
def write(ws,item_id,path,content,*,base_digest='',run_id=None,root_override=None,binary=False):
    work={'root':str(root_override)} if root_override else require(ws,item_id,write=True)
    file=target(work['root'],path)
    if not binary and not text_file(file):raise ValueError('该类型不支持文本修改；文档请用 create_artifact')
    if binary:
        if not isinstance(content,bytes) or len(content)>2000000:raise ValueError('产物内容过大')
        data=content
    else:
        if not isinstance(content,str) or len(content.encode('utf-8'))>MAX_TEXT or '\0' in content:raise ValueError('内容应为 256KB 以内的 UTF-8 文本')
        data=content.encode('utf-8')
    old=read_bytes(file,2000000 if binary else MAX_TEXT) if file.exists() else None
    before=digest(old) if old is not None else ''
    if before!=base_digest:raise ValueError('文件已变化，请重新读取；不会覆盖最新内容')
    if old is not None and old.startswith(b'\xef\xbb\xbf') and not binary:data=b'\xef\xbb\xbf'+data
    after=digest(data)
    if before==after:return {'path':relative(path),'digest':after,'unchanged':True,'applied':False}
    cid=uuid.uuid4().hex;backup=None
    if old is not None:
        backup=private_dir(ws,'backups')/cid;backup.write_bytes(old)
    diff='' if binary else ''.join(difflib.unified_diff(decode(old).splitlines(keepends=True) if old is not None else [],content.splitlines(keepends=True),fromfile=path,tofile=path))[:50000]
    ws.conn.execute('INSERT INTO local_file_changes(id,item_id,run_id,root,path,operation,before_hash,after_hash,backup,diff,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
        (cid,item_id,run_id,work['root'],relative(path),'modify' if old is not None else 'create',before,after,str(backup) if backup else None,diff,'prepared',now()))
    ws.conn.commit()
    file.parent.mkdir(parents=True,exist_ok=True);temporary=None
    try:
        fd,name=tempfile.mkstemp(prefix='.lodestar-',suffix='.tmp',dir=file.parent);temporary=Path(name)
        with os.fdopen(fd,'wb') as stream:stream.write(data);stream.flush();os.fsync(stream.fileno())
        if old is not None:os.chmod(temporary,stat.S_IMODE(file.stat().st_mode))
        target(work['root'],path)
        actual=digest(read_bytes(file,2000000)) if file.exists() else ''
        if actual!=before:raise ValueError('保存前检测到文件变化，未覆盖')
        os.replace(temporary,file)
        ws.conn.execute("UPDATE local_file_changes SET status='applied' WHERE id=?",(cid,));ws.conn.commit()
    except Exception:
        # A prepared record survives crashes; startup reconciles its actual hash.
        ws.conn.commit();raise
    finally:
        if temporary:temporary.unlink(missing_ok=True)
    return {'id':cid,'path':relative(path),'digest':after,'applied':True,'operation':'modify' if old is not None else 'create','diff_url':'/api/local-change?id='+cid}
def edit(ws,item_id,path,old_text,new_text,base_digest,*,run_id=None,replace_all=False):
    if not isinstance(old_text,str) or not old_text or not isinstance(new_text,str):raise ValueError('替换内容无效')
    work=require(ws,item_id,write=True);file=target(work['root'],path)
    if not text_file(file):raise ValueError('只支持 UTF-8 文本文件')
    data=read_bytes(file)
    if digest(data)!=base_digest:raise ValueError('文件已变化，请重新读取')
    text=decode(data);count=text.count(old_text)
    if not count or (count!=1 and not replace_all):raise ValueError('待替换文字没有唯一匹配；请读取精确片段或明确 replace_all')
    return write(ws,item_id,path,text.replace(old_text,new_text),base_digest=base_digest,run_id=run_id)
def change(ws,item_id,cid):
    row=ws.conn.execute('SELECT * FROM local_file_changes WHERE id=? AND item_id=?',(cid,item_id)).fetchone()
    if not row:raise LookupError('找不到改动记录')
    return {k:row[k] for k in ('id','path','operation','before_hash','after_hash','diff','status','created_at','error')}
def remove(ws,item_id,path,base_digest,*,run_id=None,root_override=None):
    work={'root':str(root_override)} if root_override else require(ws,item_id,write=True)
    file=target(work['root'],path)
    if not text_file(file) and file.suffix.lower()!='.docx':raise ValueError('只移动支持的文档或代码文件到备份区')
    data=read_bytes(file,2000000)
    if digest(data)!=base_digest:raise ValueError('文件已变化，未移除')
    cid=uuid.uuid4().hex;backup=private_dir(ws,'backups')/cid;backup.write_bytes(data)
    ws.conn.execute('INSERT INTO local_file_changes(id,item_id,run_id,root,path,operation,before_hash,after_hash,backup,diff,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
        (cid,item_id,run_id,work['root'],relative(path),'remove',base_digest,'',str(backup),'','prepared',now()));ws.conn.commit()
    target(work['root'],path)
    if digest(read_bytes(file,2000000))!=base_digest:raise ValueError('移除前文件已变化')
    file.unlink();ws.conn.execute("UPDATE local_file_changes SET status='applied' WHERE id=?",(cid,));ws.conn.commit()
    return {'id':cid,'path':relative(path),'applied':True,'operation':'remove','recoverable':True}
def undo(ws,item_id,cid):
    row=ws.conn.execute('SELECT * FROM local_file_changes WHERE id=? AND item_id=?',(cid,item_id)).fetchone()
    if not row or row['status']!='applied':raise ValueError('这条改动不能撤销')
    work={'root':str(managed_output(ws,item_id))} if Path(row['root'])==managed_output(ws,item_id) else require(ws,item_id,write=True)
    if Path(work['root'])!=Path(row['root']):raise ValueError('请先连接原工作目录')
    file=target(work['root'],row['path'])
    actual=digest(read_bytes(file,2000000)) if file.exists() else ''
    if actual!=row['after_hash']:raise ValueError('文件已在其他地方修改，不能直接撤销')
    if row['backup']:
        data=Path(row['backup']).read_bytes()
        result=write(ws,item_id,row['path'],data,base_digest=actual,binary=True,root_override=work['root'])
    else:
        result=remove(ws,item_id,row['path'],actual,root_override=work['root'])
    ws.conn.execute("UPDATE local_file_changes SET status='reverted' WHERE id=?",(cid,))
    ws.conn.execute("UPDATE local_artifacts SET status='reverted' WHERE change_id=?",(cid,))
    return result
def recover(ws):
    for row in ws.conn.execute("SELECT * FROM local_file_changes WHERE status='prepared'").fetchall():
        try:
            file=target(row['root'],row['path']);actual=digest(read_bytes(file,2000000)) if file.exists() else ''
            status='applied' if actual==row['after_hash'] else 'error' if actual==row['before_hash'] else 'uncertain'
        except (ValueError,OSError):status='uncertain'
        ws.conn.execute('UPDATE local_file_changes SET status=?,error=? WHERE id=?',(status,'' if status=='applied' else '上次操作未完整结束，请查看实际文件',row['id']))
    ws.conn.execute("UPDATE local_commands SET status='interrupted',error='服务已重启，命令不会自动重放',finished_at=? WHERE status IN ('pending','approved','running')",(now(),))
def state(ws,item_id):
    return {'workspace':info(ws,item_id),
        'changes':[dict(r) for r in ws.conn.execute('SELECT id,path,operation,status,created_at,run_id FROM local_file_changes WHERE item_id=? ORDER BY created_at DESC,rowid DESC LIMIT 30',(item_id,))],
        'artifacts':[dict(r) for r in ws.conn.execute("SELECT id,name,kind,size,path,digest,status,created_at FROM local_artifacts WHERE item_id=? ORDER BY rowid DESC LIMIT 30",(item_id,))],
        'commands':[dict(r) for r in ws.conn.execute('SELECT id,command,purpose,root,cwd,timeout,status,exit_code,truncated,created_at,error FROM local_commands WHERE item_id=? ORDER BY rowid DESC LIMIT 12',(item_id,))]}
