"""Model-facing file tools. Only the user UI can grant a root or approve commands."""
import re

from lodestar.web import local_files as files,local_artifacts,local_commands,html_design

def tools(app,item,run_id,check_cancel,definition,*,user_authored=True,execution_policy=None,on_progress=None,reference_text=""):
    item_id=item['id']
    reads = {}
    stopped = False

    def stop_writes():
        nonlocal stopped
        stopped = True

    def writable():
        if stopped:
            raise ValueError('这轮的改动或验证已停止，不再写入或执行命令')

    def optimize(args):
        from lodestar.web import optimization
        writable()
        try:
            return optimization.optimize(app, item_id, run_id, args, reads, reference_text or '',
                check_cancel, on_progress, (execution_policy or {}).get('external_retrieval') == 'blocked', stop_writes)
        except OSError as exc:
            raise ValueError('本地优化中断，请核对文件改动记录：' + type(exc).__name__) from None

    def info(args):
        with app.workspace() as ws:
            result = {'workspace':files.info(ws,item_id),'artifact_formats':list(local_artifacts.FORMATS),
                'note':'User-selected root permission only. Without a root, artifacts still save in the private output directory. Tools cannot grant themselves directory access. Terminal commands need individual user approval; they are not an OS filesystem/network sandbox.'}
            rows=ws.conn.execute("SELECT id,name,kind,size FROM local_artifacts WHERE item_id=? AND status='ready' ORDER BY created_at DESC,id DESC LIMIT 11",(item_id,)).fetchall()
            result['artifacts']=[dict(row) for row in rows[:10]]
            result['artifacts_truncated']=len(rows)>10
            if args.get('artifact_format') == 'html': result['artifact_guide'] = html_design.GUIDE
            return result
    def read_artifact(args):
        check_cancel()
        with app.workspace() as ws:
            if not ws.conn.execute("SELECT 1 FROM local_artifacts WHERE id=? AND item_id=? AND status='ready'",(args['id'],item_id)).fetchone():
                raise LookupError('找不到当前对话中的这份产物')
            row,raw=local_artifacts.get(ws,args['id'])
        text=local_artifacts.read_docx(raw) if row['kind']=='docx' else raw.decode('utf-8')
        if local_commands.redact(text)!=text:raise ValueError('产物包含凭据片段，不会发送给模型')
        return {'id':row['id'],'name':row['name'],'format':row['kind'],'digest':row['digest'],
            'content':text[:60000],'truncated':len(text)>60000,
            'note':'Immutable saved source. Word extraction is text only. If truncated, do not claim to have the complete original. Create a new version to deliver revisions; this read grants no directory or command permission.'}
    def review_artifact(args):
        check_cancel()
        from lodestar.web import artifact_review
        with app.workspace() as ws:
            row,raw=local_artifacts.get(ws,args['id'])
            if row['item_id']!=item_id:raise LookupError('找不到当前对话中的这份产物')
            return {'id':row['id'],'name':row['name'],**artifact_review.inspect(row,raw)}
    def unverified_file_claims(answer):
        # Check concrete saved-file assertions against owned ready snapshots.
        # Never turn prose into actions or infer the user's intended workflow.
        prose=re.sub(r'```[^\n]*\n[\s\S]*?(?:```|$)','',answer)
        claims=re.findall(r'(?im)^\s*(?:已(?:保存|生成|创建|导出)|saved|created|generated)\s*[:：]?\s*[`"“]?([^`"”\s<>/\\]{1,120}\.(?:html|md|docx|txt|json|csv))',prose)
        if not claims:return []
        with app.workspace() as ws:
            return [name for name in set(claims) if not ws.conn.execute("SELECT 1 FROM local_artifacts WHERE item_id=? AND lower(name)=lower(?) AND status='ready'",(item_id,name)).fetchone()]
    def call(function,args,*,write=False):
        check_cancel()
        if write: writable()
        if write and not user_authored:raise ValueError('后台研究不能修改用户的本地文件')
        with app.lock,app.workspace() as ws,ws.conn:
            if app.closing:raise ValueError('服务正在关闭')
            try:result=function(ws,item_id,**args)
            except OSError as exc:raise ValueError('本地文件操作未完成，请检查权限或文件占用：'+type(exc).__name__) from None
            if write and result.get('applied'):
                app.record_action(ws,run_id,{'action':'local_file','id':result['id'],'path':result['path'],'operation':result.get('operation','modify')})
            return result
    def read(args):
        result=call(files.read,args)
        if local_commands.redact(result['content'])!=result['content']:raise ValueError('文件包含凭据片段，不会发送给模型')
        if result['editable'] and user_authored:
            key = (result['path'],result['digest'])
            chunks = reads.pop(key, [])
            chunks.append(result['content'].replace('\r\n','\n'))
            reads[key] = chunks
        return result
    def search(args):
        result=call(files.search,args)
        for match in result['matches']:match['text']=local_commands.redact(match['text'])
        return result
    def write(args):
        if local_commands.redact(args['content'])!=args['content']:raise ValueError('不要把凭据直接写入代码或聊天产物')
        return call(files.write,{**args,'run_id':run_id},write=True)
    def edit(args):
        if local_commands.redact(args['new_text'])!=args['new_text']:raise ValueError('修改内容包含凭据片段')
        return call(files.edit,{**args,'run_id':run_id},write=True)
    def remove(args):return call(files.remove,{**args,'run_id':run_id},write=True)
    def artifact(args):
        writable()
        check_cancel()
        if local_commands.redact(args['content'])!=args['content']:raise ValueError('产物内容包含凭据片段')
        with app.lock,app.workspace() as ws,ws.conn:
            if app.closing:raise ValueError('服务正在关闭')
            try:value=local_artifacts.generate(ws,item_id,args,run_id=run_id,background=not user_authored)
            except OSError as exc:raise ValueError('产物未能保存，请检查目录权限和磁盘空间：'+type(exc).__name__) from None
            app.record_action(ws,run_id,{'action':'local_artifact','id':value['id'],'name':value['name'],'format':value['format'],'path':value['path']})
            return value
    def command(args):
        writable()
        if not user_authored or (execution_policy or {}).get('external_retrieval')=='blocked':raise ValueError('这轮不能运行系统命令')
        return local_commands.request(app,item_id,run_id,args,check_cancel,on_progress)
    def command_status(args):
        with app.workspace() as ws:return local_commands.row(ws,item_id,args['id'])
    path={'type':'string','maxLength':1000,'description':'Relative to the connected root; never an absolute path or a path escaping it.'}
    sha={'type':'string','maxLength':64,'description':'The exact digest from read_file. Empty only when creating a new file.'}
    result={
        'workspace_info':definition('Inspect the user-selected local working root and permissions. Only the UI can connect/change it. Default artifacts work even without a connected root. Lists up to 10 current-chat artifacts with IDs for read_artifact. Set artifact_format=html to read the HTML design and offline delivery guide before building an HTML artifact. This does not grant permissions.',{'artifact_format':{'type':'string','enum':['html']}},info),
        'review_artifact':definition('Inspect a saved artifact from this conversation: snapshot integrity, parseability and bounded static warnings. Does not execute HTML/JS, visually render Word or validate facts. Fix actionable warnings with a new version; never call static success visual acceptance.',{'id':{'type':'string','minLength':1,'maxLength':40}},review_artifact,['id']),
        'read_artifact':definition('Read the immutable source of an existing artifact in this conversation, even without a connected directory. For revisions, read the actual source first rather than reconstructing it from prior prose. workspace_info lists recent artifact IDs. The result is bounded and reports truncation; reading grants no new permissions.',{'id':{'type':'string','minLength':1,'maxLength':40}},read_artifact,['id']),
        'create_artifact':definition('Create and save a real downloadable artifact: md, html, docx, txt, json or csv. For docx provide Markdown body (headings, paragraphs, lists, tables, code); it becomes a native Word document. Advanced equations/images or editing existing Word formatting are not supported by this basic writer. Design for the actual content, then provide a self-contained responsive HTML document with inline CSS/JS; no CDN, external fonts/images, or automatic Mermaid/LaTeX renderer is available. Use inline SVG/CSS for diagrams and MathML for equations. Check hierarchy, mobile layout and every interactive control. Returned quality_review and html_review contain actual file/parse checks and limited source warnings. Inspect and fix actionable issues before delivery; no proof of visual or factual quality. For revisions read_artifact first, preserve the existing content, and save a new version. Filenames are made unique, never silently overwritten. UI file cards provide real downloads; do not invent paths or claim creation before this succeeds. ' + html_design.BRIEF,
            {'format':{'type':'string','enum':list(local_artifacts.FORMATS)},'name':{'type':'string','minLength':1,'maxLength':120},'title':{'type':'string','maxLength':180},'content':{'type':'string','maxLength':60000}},artifact,['format','name','content'])}
    result['create_artifact']['validate_answer']=unverified_file_claims
    with app.workspace() as ws:work=files.info(ws,item_id)
    if not work:return result
    result.update({
        'list_directory':definition('List the connected directory with bounded depth. Hidden credential files, dependency/build directories, symlinks and reparse points are excluded. Listing is not reading every file.',
            {'path':path,'depth':{'type':'integer','minimum':1,'maximum':5}},lambda args:call(files.listing,args)),
        'search_local_files':definition('Literal search in eligible UTF-8 code/text files under the connected root. Returns bounded line matches; truncated results do not prove absence.',
            {'query':{'type':'string','minLength':1,'maxLength':200},'path':path},search,['query']),
        'read_file':definition('Read bounded lines of a UTF-8 file or extracted Word text from the connected root. Returns a digest for safe editing. Word text extraction does not preserve layout; do not overwrite .docx through write_file.',
            {'path':path,'start_line':{'type':'integer','minimum':1},'line_count':{'type':'integer','minimum':1,'maximum':1000}},read,['path'])})
    if work['mode']=='write' and user_authored:
        from lodestar.web import optimization
        result['optimize_code'] = optimization.definition(definition, optimize)
        result.update({
            'write_file':definition('Create or rewrite one code/text file in the user-approved root. Read existing files first and supply their digest as base_digest; empty digest creates only a missing file. Each change has a durable diff and backup. Do not overwrite from a truncated read; use edit_file for focused changes. Never write credentials.',
                {'path':path,'content':{'type':'string','maxLength':85000},'base_digest':sha},write,['path','content','base_digest']),
            'edit_file':definition('Precisely replace text in an existing code/text file using its latest digest. old_text must match exactly once unless replace_all is explicitly true. Preserve unrelated code; do not claim tests passed without a command result.',
                {'path':path,'old_text':{'type':'string','minLength':1,'maxLength':50000},'new_text':{'type':'string','maxLength':50000},'base_digest':sha,'replace_all':{'type':'boolean'}},edit,['path','old_text','new_text','base_digest']),
            'remove_file':definition('Remove one explicitly requested code/document file into recoverable backup storage. Requires its read_file digest. No recursive directory deletion. Do not remove unrelated files.',{'path':path,'base_digest':sha},remove,['path','base_digest']),
            'command_status':definition('Read an owned local command status and its bounded output. Only completed with exit_code 0 proves successful execution; no claim of test quality follows just from that.',{'id':{'type':'string','maxLength':40}},command_status,['id'])})
        if (execution_policy or {}).get('external_retrieval')!='blocked':
            result['run_local_command']=definition('Request and run a terminal command after the user approves its exact command and working directory in the UI. The tool waits for approval, executes with timeout/process-tree cleanup, then returns actual exit code/output. Shell is PowerShell on Windows, sh elsewhere. The working directory is NOT an OS sandbox; do not assume network/filesystem isolation. Never propose commands exposing secrets or overwriting unrelated files. For recursive removal/moves resolve and check exact targets first. User rejection/cancellation is not permission to try another form. Same command without file changes reuses its result; repeat=true requests a new explicit approval.',
                {'command':{'type':'string','minLength':1,'maxLength':4000},'purpose':{'type':'string','minLength':1,'maxLength':300},'cwd':path,'timeout_seconds':{'type':'integer','minimum':1,'maximum':120},'repeat':{'type':'boolean'}},command,['command','purpose'])
    return result
