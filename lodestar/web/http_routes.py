"""HTTP resources and thin API adapters; application state stays in WebApp."""
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlencode
import hashlib
from functools import lru_cache
import os
import threading

from lodestar.chat_settings import configure
from lodestar.providers.capabilities import reasoning_choices
from lodestar.memory import learning, repo
from lodestar.web import memory, projects
from lodestar.web.navigation import BRAND_ICON, refresh_link, render, reopen_button

Conflict = memory.MemoryBusy
STATIC = Path(__file__).parent / 'static'
PAGES = {'/':'index.html', '/agenda':'agenda.html', '/memory':'library.html', '/papers':'library.html',
         '/projects':'library.html', '/engineering':'engineering.html', '/research':'workbench.html', '/history':'history.html'}

# An explicit allowlist prevents arbitrary files from becoming HTTP resources.
ASSETS = (
    '/appearance.js',
    '/engineering.css',
    '/engineering.mjs',
    '/engineering-view.mjs',
    '/engineering-handoff.mjs',
    '/database-schema.mjs',
    '/math.mjs',
    '/math.bundle.mjs',
    '/math-notices.txt',
    '/composer.mjs',
    '/drafts.mjs',
    '/ui.mjs',
    '/model-settings.mjs',
    '/context-panel.mjs',
    '/message-view.mjs',
    '/actions.mjs',
    '/agenda.mjs',
    '/agenda-page.mjs',
    '/agenda.css',
    '/app.mjs',
    '/companion.mjs',
    '/diagram-frame.css',
    '/diagram-frame.js',
    '/diagram.html',
    '/diagrams.mjs',
    '/followups.mjs',
    '/history.mjs',
    '/icon.svg',
    '/impact.mjs',
    '/library-views.mjs',
    '/library.css',
    '/library.mjs',
    '/local-work.css',
    '/arxiv-picker.mjs',
    '/study-reader.mjs',
    '/project-insights.mjs',
    '/local-work.mjs',
    '/lolo-avatar.png',
    '/lolo-companion.png',
    '/lolo-pajamas.png',
    '/markdown.mjs',
    '/mermaid-notices.txt',
    '/mermaid.bundle.js',
    '/mermaid.bundle.js.LEGAL.txt',
    '/models.mjs',
    '/navigation.mjs',
    '/retrieval-status.mjs',
    '/paper-study.mjs',
    '/paper-note-editor.mjs',
    '/paper-detail.mjs',
    '/paper-excerpts.mjs',
    '/quote.mjs',
    '/response-ui.mjs',
    '/sources.mjs',
    '/stream.mjs',
    '/style.css',
    '/settings.css',
    '/term-glossary.mjs',
    '/term-help.css',
    '/term-help.mjs',
    '/timeline.mjs',
    '/workbench.mjs',
    '/workspace.mjs',
)

@lru_cache(maxsize=96)
def asset_version(path, modified_ns, size):
    # Hash once per file version. The cache key changes on a local rebuild.
    body = path.read_bytes()
    return body, '"' + hashlib.sha256(body).hexdigest() + '"'


def asset_mime(path):
    if path.endswith('.png'):
        return 'image/png'
    suffix = Path(path).suffix
    kind = {'.html':'text/html', '.css':'text/css', '.txt':'text/plain',
            '.svg':'image/svg+xml'}.get(suffix, 'text/javascript')
    return kind + '; charset=utf-8'

ASSET_MIMES = {path: asset_mime(path) for path in ASSETS}

def get(handler, path, query):
    app = handler.server.app
    if path == '/' and 'agenda' in query:
        params = {key: query[key][0] for key in ('item', 'day', 'entry', 'new') if key in query}
        target = '/agenda' + ('?' + urlencode(params) if params else '')
        return handler.respond(b'', 302, headers={'Location':target})
    if path in PAGES:
        page = (STATIC/PAGES[path]).read_text(encoding='utf-8').replace('__TOKEN__', app.token)
        page = page.replace('__PAGE_REFRESH__', refresh_link(path, query))
        with app.workspace() as ws:
            items = app.task_list(ws)
        page = page.replace('__NAVIGATION__', render(path, items, query.get('item', ['main'])[0],
                    paper_page=path == '/memory' and query.get('tab', [''])[0] == 'papers'))
        page = page.replace('__SIDEBAR_REOPEN__', reopen_button())
        page = page.replace('</head>', '<link rel="stylesheet" href="/settings.css"></head>')
        page = page.replace('</body>', (STATIC/'settings.html').read_text(encoding='utf-8') + '</body>')
        page = page.replace('__BRAND_ICON__', BRAND_ICON)
        return handler.respond(page.encode(), mime='text/html; charset=utf-8')
    if path == '/favicon.ico':
        return handler.respond(b'',302,mime='image/svg+xml',headers={'Location':BRAND_ICON})
    if path in ASSET_MIMES:
        file = STATIC/path[1:]
        stat = file.stat()
        body, etag = asset_version(file, stat.st_mtime_ns, stat.st_size)
        unchanged = handler.headers.get('If-None-Match') == etag
        return handler.respond(b'' if unchanged else body, 304 if unchanged else 200,
                               mime=ASSET_MIMES[path], headers={'ETag':etag})
    if path in ('/api/local-work','/api/local-files','/api/local-file','/api/local-search','/api/local-change','/api/local-command'):
        try:
            from lodestar.web import local_files,local_commands
            item_id=query.get('item',['main'])[0]
            with app.lock,app.workspace() as ws:
                app.item(ws,item_id)
                if path.endswith('work'):
                    value=local_files.state(ws,item_id)
                    review=app.code_reviews.get(item_id)
                    if review and not review['signal'].is_set():
                        value['review']=review['view']
                elif path.endswith('files'):value=local_files.listing(ws,item_id,query.get('path',[''])[0],int(query.get('depth',['2'])[0]))
                elif path.endswith('file'):value=local_files.read(ws,item_id,query.get('path',[''])[0],start_line=int(query.get('start',['1'])[0]),line_count=int(query.get('lines',['1000'])[0]))
                elif path.endswith('search'):value=local_files.search(ws,item_id,query.get('query',[''])[0],query.get('path',[''])[0])
                elif path.endswith('change'):value=local_files.change(ws,item_id,query.get('id',[''])[0])
                else:value=local_commands.row(ws,item_id,query.get('id',[''])[0])
                return handler.respond(value)
        except ValueError as exc:
            return handler.respond({'error':str(exc)},400)
        except OSError:
            return handler.respond({'error':'无法访问本地文件，请检查目录权限、文件占用和磁盘空间'},400)
    if path == '/api/local-artifact-info':
        from lodestar.web import local_artifacts
        item_id=query.get('item',['main'])[0]
        with app.workspace() as ws:
            app.item(ws,item_id)
            artifact,raw=local_artifacts.get(ws,query.get('id',[''])[0])
            if artifact['item_id']!=item_id:raise LookupError('找不到这份产物')
            return handler.respond({k:artifact[k] for k in ('id','name','kind','path','status','size')})
    if path in ('/api/local-artifact','/local-preview'):
        try:
            from lodestar.web import local_artifacts
            from urllib.parse import quote
            with app.workspace() as ws:artifact,raw=local_artifacts.get(ws,query.get('id',[''])[0])
            mime=local_artifacts.FORMATS[artifact['kind']][0]
            if path=='/api/local-artifact':
                return handler.respond(raw,mime=mime,headers={'Content-Disposition':"attachment; filename=artifact"+local_artifacts.FORMATS[artifact['kind']][1]+"; filename*=UTF-8''"+quote(artifact['name'],safe='')})
            csp="sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'"
            if artifact['kind']=='docx':raw=local_artifacts.read_docx(raw).encode('utf-8')
            return handler.respond(raw,mime='text/html; charset=utf-8' if artifact['kind']=='html' else 'text/plain; charset=utf-8',csp=csp)
        except ValueError as exc:
            return handler.respond({'error':str(exc)},400)
        except OSError:
            return handler.respond({'error':'无法访问本地文件，请检查目录权限、文件占用和磁盘空间'},400)
    if path == '/api/engineering-schema':
        from lodestar.web import database_schema
        from lodestar.web.engineering import EngineeringStore
        return handler.respond(database_schema.snapshot(
            app.config.db_path, EngineeringStore(app.config.workspace_dir).history_db))
    if path in ('/api/engineering', '/api/engineering-document', '/api/engineering-history',
                '/api/engineering-source', '/api/engineering-alignment'):
        from lodestar.web.engineering import EngineeringStore
        store = EngineeringStore(app.config.workspace_dir)
        try:
            if path.endswith('alignment'):
                name = query.get('path', [''])[0]
                store._path(name)
                return handler.respond(app.engineering_alignment.status(store, name) or {})
            with app.lock:
                if path == '/api/engineering': value = store.catalog(query.get('query', [''])[0])
                elif path.endswith('-source'): value = store.read_source(query.get('doc',[''])[0],query.get('path',[''])[0])
                elif path.endswith('history'): value = store.history(query.get('path', [''])[0], query.get('revision', [''])[0])
                else: value = store.detail(query.get('path', [''])[0])
            return handler.respond(value)
        except (ValueError, UnicodeError) as exc:
            return handler.respond({'error': str(exc)}, 400)
        except OSError:
            return handler.respond({'error': '无法读取工程文档，请检查本地目录权限'}, 400)
    if path == '/api/term-explanation':
        return handler.respond(app.term_help.get(query.get('item',['main'])[0],query.get('id',[''])[0]))
    if path == '/api/agenda':
        from lodestar.web import agenda
        with app.workspace() as ws,ws.conn:
            ws.conn.execute('BEGIN')
            if query.get('context')==['1']:return handler.respond(agenda.context(ws))
            return handler.respond(agenda.catalog(ws,status=query.get('status',['open'])[0],query=query.get('query',[''])[0],
                from_date=query.get('from',[None])[0],until_date=query.get('to',[None])[0],
                offset=int(query.get('offset',['0'])[0]),previews=query.get('previews')==['1']))
    if path == '/api/artifact-review':
        from lodestar.web import local_artifacts, artifact_review
        with app.workspace() as ws:
            item_id=query.get('item',['main'])[0]
            app.item(ws,item_id)
            row,raw=local_artifacts.get(ws,query.get('id',[''])[0])
            if row['item_id']!=item_id:raise LookupError('找不到当前对话中的这份产物')
            return handler.respond(artifact_review.inspect(row,raw))
    if path == '/api/service':
        return handler.respond({'instance_id':app.instance_id,'pid':os.getpid()})
    if path == '/api/retrieval-status':
        from lodestar.web.retrieval_status import snapshot
        with app.workspace() as ws:return handler.respond(app.retrieval_probe.annotate(snapshot(ws,arxiv_path=app.retrieval_probe.path)))
    if path == '/api/companion/status':
        from lodestar.desktop import status
        with app.workspace() as ws:return handler.respond(status(ws.conn))
    if path == '/api/background':
        from lodestar.web.background import view
        with app.workspace() as ws:return handler.respond(view(ws))
    if path == '/api/state':
        return handler.respond(app.state(query.get('item',['main'])[0], compact=True))
    if path == '/api/message-inspection':
        return handler.respond(app.message_inspection(query.get('item',['main'])[0],
                                                     int(query.get('message',['0'])[0])))
    if path in ('/api/conversation-search','/api/conversation-context'):
        from lodestar.web import conversation_search
        with app.workspace() as ws,ws.conn:
            if path.endswith('context'):
                return handler.respond(conversation_search.context(ws,query.get('item',['main'])[0],int(query.get('message',['0'])[0])))
            return handler.respond(conversation_search.search(ws,query=query.get('query',[''])[0],project_id=query.get('project',[None])[0],
                item_id=query.get('item',[''])[0],role=query.get('role',[''])[0],days=query.get('days',[''])[0],page=int(query.get('page',['1'])[0])))
    if path == '/api/paper-notebook-status':
        from lodestar.web.chat_runs import notebook_status
        ids=[int(value) for value in query.get('messages',[''])[0].split(',') if value]
        if not 1<=len(ids)<=12 or any(value<1 for value in ids):
            raise ValueError('消息范围无效')
        with app.lock, app.workspace() as ws:
            return handler.respond(notebook_status(app,ws,app.item(ws,query.get('item',['main'])[0]),ids))
    if path == '/api/paper-discussions':
        from lodestar.web import paper_notes, paper_hub
        with app.lock,app.workspace() as ws:
            paper_id=int(query.get('paper',['0'])[0])
            if query.get('topic'):
                return handler.respond(paper_notes.topic(ws,paper_id,int(query['topic'][0])))
            paper_hub.detail(ws,paper_id)
            return handler.respond(paper_notes.catalog(ws,paper_id,before=int(query['before'][0]) if query.get('before') else None))
    if path == '/api/paper-excerpt-targets':
        from lodestar.web import paper_hub
        with app.workspace() as ws:
            return handler.respond({'choices':paper_hub.excerpt_choices(ws,query.get('query',[''])[0])})
    if path == '/api/paper-excerpt':
        from lodestar.web import paper_clips
        with app.workspace() as ws:
            return handler.respond(paper_clips.get(ws.conn,int(query.get('id',['0'])[0])))
    if path == '/api/papers':
        from lodestar.web import paper_hub
        with app.lock,app.workspace() as ws,ws.conn:
            paper_hub.sync(ws)
            if query.get('id'):
                return handler.respond(paper_hub.detail(ws,int(query['id'][0]),int(query['project'][0]) if query.get('project') else None,
                    topic_id=int(query['topic'][0]) if query.get('topic') else None))
            return handler.respond(paper_hub.catalog(ws,query=query.get('query',[''])[0],status=query.get('status',[''])[0],mastery=query.get('mastery',[''])[0],
                project_id=query.get('project',[None])[0],page=int(query.get('page',['1'])[0]),
                view=query.get('view',[''])[0], learned_only=query.get('view',[''])[0] in ('','study'),
                sort=query.get('sort',['study'])[0],questioned=query.get('questioned',[''])[0]=='1'))
    if path in ('/api/history','/api/history-message'):
        from lodestar.web import history
        with app.workspace() as ws,ws.conn:
            ws.conn.execute('BEGIN')
            if path.endswith('message'):return handler.respond(history.message(ws,query.get('item',['main'])[0],int(query.get('message',['0'])[0])))
            return handler.respond(history.search(ws,query.get('query',[''])[0],project_id=int(query['project'][0]) if query.get('project') else None,
                item_id=query.get('item',[None])[0],page=int(query.get('page',['1'])[0])))
    if path in ('/api/research','/api/research-paper'):
        from lodestar.web import research
        with app.workspace() as ws,ws.conn:
            project_id=int(query.get('project',['0'])[0]);research.project(ws,project_id)
            return handler.respond(research.detail(ws,project_id,int(query.get('paper',['0'])[0])) if path.endswith('paper') else
                research.catalog(ws,project_id,query.get('state',[''])[0],int(query.get('page',['1'])[0])))
    if path in ('/api/vault-notes','/api/vault-note'):
        from lodestar.web import vaults
        with app.lock,app.workspace() as ws:
            project_id=int(query.get('id',['0'])[0]);projects.detail(ws,project_id)
            return handler.respond(vaults.catalog(ws,project_id,query.get('q',[''])[0]) if path.endswith('notes') else vaults.read(ws,project_id,query.get('path',[''])[0]))
    if path == '/api/workspace-search':
        from lodestar.web import conversation_search
        with app.workspace() as ws:
            return handler.respond(conversation_search.workspace_search(ws,query.get('query',[''])[0]))
    if path == '/api/library':
        return handler.respond(app.library())
    if path == '/api/paper-library':
        from lodestar.memory import papers
        with app.workspace() as ws:
            if query.get('id'):
                return handler.respond(papers.detail(ws.conn, int(query['id'][0]),
                                                  int(query['project'][0]) if query.get('project') else None))
            return handler.respond(papers.catalog(ws.conn, query=query.get('query',[''])[0],
                                              project_id=query.get('project',[None])[0],
                                              status=query.get('status',[''])[0],
                                              priority=query.get('priority',[''])[0],
                                              page=int(query.get('page',['1'])[0])))
    if path == '/api/project':
        with app.workspace() as ws:
            return handler.respond(projects.detail(ws,int(query.get('id',['0'])[0])))
    if path in ('/api/project-files','/api/project-file-preview'):
        from lodestar.web import project_files
        with app.lock, app.workspace() as ws:
            project_id=int(query.get('id',['0'])[0])
            if not repo.get_project(ws.conn,project_id): raise LookupError('找不到项目')
            return handler.respond(project_files.catalog(ws,project_id) if path.endswith('files') else
                project_files.preview(ws,project_id,query.get('path',[''])[0]))
    if path == '/api/memory-library':
        with app.workspace() as ws, ws.conn:
            return handler.respond(memory.catalog(ws,query=query.get('query',[''])[0],
                scope=query.get('scope',[''])[0],status=query.get('status',[''])[0],
                project_id=int(query['project'][0]) if query.get('project') else None,
                page=int(query.get('page',['1'])[0])))
    if path == '/api/memory-history':
        with app.workspace() as ws:
            return handler.respond(memory.history(ws,query.get('id',[''])[0]))
    if path == '/api/learning-library':
        text = query.get('query',[''])[0]
        if len(text)>200:
            raise ValueError('查询过长')
        with app.workspace() as ws, ws.conn:
            return handler.respond(learning.retrieve(ws.conn,user_id=memory.USER,query=text or None,limit=20))
    if path == '/api/tasks':
        with app.workspace() as ws:
            return handler.respond({'items': app.task_list(ws)})
    if path == '/api/events':
        return handler.respond(app.events(query.get('run',[''])[0],int(query.get('after',['0'])[0]),
                                          int(query.get('thinking',['0'])[0])))
    return handler.respond({'error':'页面不存在'},404)


def post(handler, path, data):
    app = handler.server.app
    if path == '/api/project-insights':
        from lodestar.web import project_insights
        return handler.respond(project_insights.handle(app,data))
    if path == '/api/study-reader':
        from lodestar.web import study_reader
        return handler.respond(study_reader.handle(app, data))
    if path == '/api/arxiv-papers':
        from lodestar.web.arxiv_picker import lookup
        result = lookup(app.config, data.get('query'), allow_fallback=data.get('allow_fallback') is True)
        return handler.respond(result, 503 if result.get('error') else 200)
    if path == '/api/retrieval-probe':
        from lodestar.web.retrieval_status import snapshot
        with app.lock:
            if app.closing: raise Conflict('服务正在关闭')
            app.retrieval_probe.start(enabled=app.config.search_mode!='mock')
        with app.workspace() as ws:return handler.respond(app.retrieval_probe.annotate(snapshot(ws,arxiv_path=app.retrieval_probe.path)),202)
    if path in ('/api/engineering-document', '/api/engineering-preview', '/api/engineering-alignment'):
        from lodestar.web.engineering import EngineeringStore
        store = EngineeringStore(app.config.workspace_dir)
        try:
            with app.lock:
                if app.closing: raise Conflict('服务正在关闭')
                if path.endswith('preview'):
                    value = store.preview(data)
                elif path.endswith('alignment'):
                    doc = store.detail(data.get('path'))
                    active = app.engineering_alignment.status(store, doc['path'])
                    if active and active['status'] in ('queued','planning','testing'):
                        return handler.respond(active)
                    value = app.engineering_alignment.enqueue(store, doc) or {}
                else:
                    previous = None if data.get('create') else store.detail(data.get('path'))
                    value = store.save(data)
                    if previous and previous['content'] != value['content']:
                        try:
                            state = app.engineering_alignment.enqueue(store, value, previous)
                        except OSError:
                            state = {'status':'failed','path':value['path'],'digest':value['digest'],
                                     'message':'文档已保存，无法写入自动对齐任务，请检查本地目录后重试。'}
                        if state:
                            value['alignment'] = state
            return handler.respond(value)
        except Conflict:
            raise
        except ValueError as exc:
            return handler.respond({'error': str(exc)}, 400)
        except OSError:
            return handler.respond({'error': '文档保存未能完成。请保留草稿并重新读取文件，核对已写入的内容。'}, 400)
    if path == '/api/agenda':
        from lodestar.web import agenda
        with app.lock,app.workspace() as ws,ws.conn:
            if app.closing:raise Conflict('服务正在关闭')
            item=app.item(ws,data.get('source_item','main'))
            saved=agenda.save(ws,data,source_item=item['id'])
        return handler.respond(saved)
    if path == '/api/companion/desktop':
        from lodestar.desktop import launch
        action = data.pop('action', 'show')
        if action not in ('show','stop'):
            raise ValueError('无效的桌面操作')
        return handler.respond(launch(app.config.workspace_dir,port=handler.server.server_port,
            settings=data or None,stop=action=='stop'))
    if path == '/api/service-stop':
        if data.get('instance_id')!=app.instance_id:raise ValueError('实例标识不匹配')
        handler.respond({'stopping':True})
        threading.Thread(target=handler.server.shutdown,daemon=True).start()
        return
    if path == '/api/background':
        if type(data.get('enabled')) is not bool:raise ValueError('后台状态无效')
        with app.lock,app.workspace() as ws,ws.conn:
            if app.closing:raise Conflict('服务正在关闭')
            ws.conn.execute('UPDATE web_background_settings SET enabled=? WHERE id=1',(int(data['enabled']),))
        if data['enabled']:
            try:app.start_scheduler()
            except RuntimeError:
                with app.workspace() as ws,ws.conn:ws.conn.execute('UPDATE web_background_settings SET enabled=0 WHERE id=1')
                raise Conflict('后台线程未能启动，开关已关闭；没有自动重试') from None
        return handler.respond({'ok':True})
    if path == '/api/notification-read':
        with app.workspace() as ws,ws.conn:
            if type(data.get('id')) is not int:raise ValueError('通知标识无效')
            ws.conn.execute('UPDATE web_notifications SET seen=1 WHERE id=?',(data['id'],))
        return handler.respond({'ok':True})
    if path == '/api/research-job':return handler.respond({'id':app.research_job(data)},202)
    if path in ('/api/research-save','/api/research-state','/api/research-watch','/api/plan-note'):
        from lodestar.web import research
        with app.lock,app.workspace() as ws,ws.conn:
            project_id=data.get('project_id');research.project(ws,project_id)
            if app.closing or f'project:{project_id}' in app.project_operations:raise Conflict('项目操作中，请稍后')
            if path.endswith('save'):return handler.respond({'id':research.save_paper(ws,project_id,data)})
            if path.endswith('state'):
                research.update_state(ws,project_id,data.get('paper_id'),data.get('state'));return handler.respond({'ok':True})
            if path.endswith('note'):return handler.respond(research.plan_note(ws,project_id,data))
            if data.get('watch_id'):
                if type(data.get('enabled')) is not bool:raise ValueError('订阅状态无效')
                changed=ws.conn.execute('UPDATE paper_watches SET enabled=? WHERE id=? AND project_id=?',(int(data['enabled']),data['watch_id'],project_id)).rowcount
                if not changed:raise LookupError('订阅不属于此项目')
                return handler.respond({'ok':True})
            from lodestar.agent.watch import subscribe
            if not isinstance(data.get('query'),str) or not isinstance(data.get('terms'),list) or not all(isinstance(t,str) for t in data['terms']) or type(data.get('interval_hours')) is not int:raise ValueError('订阅参数无效')
            return handler.respond(subscribe(ws,project_id,data['query'],data['terms'],data['interval_hours']))
    if path == '/api/items':
        return handler.respond({'id':app.create(data.get('name',''), data.get('project_id'))},201)
    if path == '/api/projects':
        return handler.respond({'id': app.project(data)},201)
    if path == '/api/project-save':
        return handler.respond({'id':app.save_project(data)})
    if path == '/api/project-file':
        from lodestar.web import project_files
        with app.lock, app.workspace() as ws, ws.conn:
            project_id=data.get('id')
            projects.check_revision(ws,project_id,data.get('revision'))
            if f'project:{project_id}' in app.project_operations: raise Conflict('项目同步中，请稍后再修改许可')
            return handler.respond(project_files.save(ws,project_id,data))
    if path in ('/api/project-local','/api/vault-note'):
        from lodestar.web import vaults
        with app.lock,app.workspace() as ws,ws.conn:
            if app.closing:raise Conflict('服务正在关闭')
            if path.endswith('project-local'):return handler.respond({'id':vaults.connect(ws,data)},201)
            project_id=data.get('id');projects.detail(ws,project_id)
            return handler.respond(vaults.save(ws,project_id,data))
    if path in ('/api/term-explanation','/api/term-explanation-cancel'):
        try:
            if path.endswith('-cancel'):return handler.respond(app.term_help.cancel(data.get('item','main'),data.get('id')))
            return handler.respond(app.term_help.submit(data),202)
        except ValueError as exc:
            return handler.respond({'error':str(exc)},400)
    if path in ('/api/local-workspace','/api/local-file','/api/local-undo','/api/local-command-decision','/api/local-command-cancel','/api/local-review'):
        try:
            from lodestar.web import local_files,local_commands
            item_id=data.get('item','main')
            with app.lock,app.workspace() as ws,ws.conn:
                if app.closing:raise Conflict('服务正在关闭')
                app.item(ws,item_id)
                if path.endswith('workspace'):value=local_files.configure(ws,item_id,data)
                elif path.endswith('file'):value=local_files.write(ws,item_id,data.get('path'),data.get('content'),base_digest=data.get('base_digest',''))
                elif path.endswith('undo'):value=local_files.undo(ws,item_id,data.get('id'))
                elif path.endswith('review'):
                    from lodestar.web import optimization
                    value=optimization.decide(app,ws,item_id,data.get('id'),data.get('approve'))
                elif path.endswith('decision'):value=local_commands.decide(ws,item_id,data.get('id'),data.get('approve'))
                else:value=local_commands.cancel(ws,item_id,data.get('id'))
                return handler.respond(value)
        except ValueError as exc:
            return handler.respond({'error':str(exc)},400)
        except OSError:
            return handler.respond({'error':'无法访问本地文件，请检查目录权限、文件占用和磁盘空间'},400)
    if path == '/api/project-import':
        return handler.respond({'id':app.import_project(data)})
    if path == '/api/paper-favorite':
        from lodestar.web import paper_hub
        with app.lock,app.workspace() as ws,ws.conn:
            return handler.respond(paper_hub.set_favorite(ws,data))
    if path == '/api/paper-study':
        from lodestar.web import paper_hub
        with app.lock,app.workspace() as ws,ws.conn:
            return handler.respond(paper_hub.update(ws,data))
    if path == '/api/paper-excerpt':
        from lodestar.web import paper_clips
        try:
            with app.lock,app.workspace() as ws,ws.conn:
                if app.closing:raise Conflict('LOLO 正在关闭，请稍后再试')
                ws.conn.execute('BEGIN IMMEDIATE')
                action=data.get('action','save')
                if action not in ('save','retry','edit'):raise ValueError('操作无效')
                result=paper_clips.edit(ws.conn,data) if action=='edit' else paper_clips.submit(
                    app,ws,app.item(ws,data.get('item','main')) if action=='save' else None,data)
        except Conflict:
            raise
        except ValueError as exc:
            return handler.respond({'error':str(exc)},400)
        return handler.respond(result)
    if path == '/api/paper-notebook-retry':
        from lodestar.web.chat_runs import retry_notebook
        return handler.respond(retry_notebook(app,data.get('item','main'),data.get('message_id')),202)
    if path == '/api/paper-discussions':
        from lodestar.web import paper_notes
        try:
            with app.lock,app.workspace() as ws,ws.conn:
                if app.closing:raise Conflict('服务正在关闭')
                ws.conn.execute('BEGIN IMMEDIATE')
                result=paper_notes.edit(ws,data)
        except paper_notes.NoteConflict as exc:
            return handler.respond({'error':str(exc)},409)
        return handler.respond(result)
    if path == '/api/paper-library':
        return handler.respond(app.paper_library(data))
    item_id = data.get('item','main')
    if not isinstance(item_id,str):
        raise ValueError('空间标识无效')
    if path == '/api/interrupt':
        from lodestar.web.interruptions import accept
        return handler.respond(accept(app,item_id,data.get('message'),data.get('key'),data.get('reference',''),data.get('run')),202)
    if path == '/api/item-settings':
        if 'settings' in data:
            app.update(item_id, {'settings': data['settings']})
        return handler.respond(app.item_settings(item_id))
    if path == '/api/models':
        return handler.respond(app.models(item_id))
    if path == '/api/model-restore':
        app.restore_model(item_id, data.get('model'))
        return handler.respond({'ok': True})
    if path == '/api/model-default':
        return handler.respond(app.select_model_default(item_id))
    if path == '/api/reasoning':
        model = data.get('model', '')
        if not isinstance(model, str):
            raise ValueError('模型无效')
        cfg = configure(app.config, model=model)
        return handler.respond(reasoning_choices(replace(cfg, llm_thinking=False, llm_thinking_mode='default')))
    if path == '/api/item':
        app.update(item_id,data)
        return handler.respond(app.state(item_id))
    elif path == '/api/notes':
        app.note(item_id,data)
    elif path == '/api/learning':
        app.learning(data)
    elif path == '/api/cancel':
        return handler.respond({'status':app.cancel(item_id,data.get('run'))})
    elif path == '/api/retry':
        return handler.respond({'id':app.retry(item_id,data.get('message_id'),data.get('key'))},202)
    elif path == '/api/continue':
        return handler.respond({'id':app.continue_answer(item_id,data.get('message_id'),data.get('key'))},202)
    elif path == '/api/delete-message':
        return handler.respond(app.delete_message(item_id,data.get('message_id')))
    elif path == '/api/send':
        return handler.respond({'id':app.submit(item_id,data.get('message'),data.get('key'),
                                               reference_text=data.get('reference',''))},202)
    else:
        return handler.respond({'error':'接口不存在'},404)
    return handler.respond({'ok':True})
