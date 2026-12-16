"""Render the shared navigation before first paint; JS only binds interactions."""
from html import escape
from time import monotonic_ns
from urllib.parse import quote, urlencode

BRAND_ICON = '/icon.svg?v=infinity-6'

GLYPHS = {
    'home': '<path d="M7.5 18.5 3.5 21V6A2.5 2.5 0 0 1 6 3.5h12A2.5 2.5 0 0 1 20.5 6v10A2.5 2.5 0 0 1 18 18.5Z"/><circle cx="8" cy="11" r=".85" fill="currentColor" stroke="none"/><circle cx="12" cy="11" r=".85" fill="currentColor" stroke="none"/><circle cx="16" cy="11" r=".85" fill="currentColor" stroke="none"/>',
    'calendar': '<rect x="3.5" y="5" width="17" height="16" rx="2.5"/><path d="M8 3v4m8-4v4M3.5 10h17M8 14h2m4 0h2m-8 3h2"/>',
    'project': '<path d="M3.5 8V6A2.5 2.5 0 0 1 6 3.5h3.5L12 6h6A2.5 2.5 0 0 1 20.5 8.5v9A2.5 2.5 0 0 1 18 20H6a2.5 2.5 0 0 1-2.5-2.5V8Zm0 1h17M8.5 16.5v-2m3.5 2v-4m3.5 4v-3"/>',
    'paper': '<path d="M14.5 3H5.75A2.25 2.25 0 0 0 3.5 5.25V17M14 5.5H9A2.5 2.5 0 0 0 6.5 8v10.5A2.5 2.5 0 0 0 9 21h9a2.5 2.5 0 0 0 2.5-2.5v-7L14 5.5Zm0 0v6h6.5M10 15h6m-6 3h4"/>',
    'memory': '<path d="M7.5 3.5h9a2 2 0 0 1 2 2v15l-6.5-4-6.5 4v-15a2 2 0 0 1 2-2Z"/><path d="m12 6.5.9 2.6 2.6.9-2.6.9-.9 2.6-.9-2.6-2.6-.9 2.6-.9Z"/>',
    'engineering': '<rect x="3.5" y="4" width="17" height="16" rx="2"/><path d="M9 4v16M12 8h5m-5 4h5m-5 4h3M6 8v8"/>',
    'inbox': '<path d="M5 11 3 16v2a2.5 2.5 0 0 0 2.5 2.5h13A2.5 2.5 0 0 0 21 18v-2l-2-5M3 15h5l1.5 3h5l1.5-3h5M12 3v9m-3-3 3 3 3-3"/>',
    'search': '<circle cx="10.5" cy="10.5" r="7"/><path d="M16 16 21 21M10.5 6.5v4l2.5 1.5"/>',
    'plus': '<path d="M12 5v14M5 12h14"/>',
    'panel': '<rect x="3.5" y="4" width="17" height="16" rx="2"/><path d="M9 4v16m6-11-3 3 3 3"/>',
    'panelOpen': '<rect x="3.5" y="4" width="17" height="16" rx="2"/><path d="M9 4v16m4-11 3 3-3 3"/>',
    'refresh': '<path d="M20 11a8 8 0 1 0 1.2 5.1M20 5v6h-6"/>',
}


def icon(name):
    return '<svg class="nav-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">' + GLYPHS[name] + '</svg>'


def render(path, items=(), current='main', *, paper_page=False):
    chat = path == '/'
    selected = '/papers' if paper_page else {
        '/engineering': '/projects', '/research': '/papers', '/history': '/?item=main',
    }.get(path, path)

    def entry(url, identifier, label, glyph, hint):
        active = selected == url
        return (f'<a class="nav-item{" active" if active else ""}"'
                + (f' id="{identifier}"' if identifier else '')
                + f' href="{url}" title="{hint}"'
                + (' aria-current="page"' if active else '')
                + f'>{icon(glyph)}<span>{label}</span></a>')

    home = (f'<button class="nav-item{" active" if current == "main" else ""}" id="home"'
            + (' aria-current="page"' if current == 'main' else '')
            + f'>{icon("home")}<span>对话</span><kbd class="shortcut" id="home-shortcut">Ctrl 1</kbd></button>') if chat else entry('/?item=main', '', '对话', 'home', '回到主对话')
    agenda = entry('/agenda', 'agenda-open', '日程', 'calendar', '查看每日日程')
    tasks = [t for t in items if t['id'] != 'main']
    visible = [t for t in tasks if t.get('status') != 'archived']
    rows = []
    for task in visible:
        identifier, name = escape(task['id'], quote=True), escape(task['name'])
        if chat:
            rows.append(f'<button class="nav-item{" active" if current == task["id"] else ""}" data-item="{identifier}"'
                        + (' aria-current="page"' if current == task['id'] else '')
                        + f'>{icon("home")}<span class="task-name">{name}</span></button>')
        else:
            rows.append(f'<a class="nav-item" href="/?item={quote(task["id"], safe="")}"><span class="task-name">{name}</span></a>')
    all_tasks = '<button type="button" class="nav-all" id="task-center">查看全部</button>' if chat else '<a class="nav-all" href="/?tasks=1">查看全部</a>'
    create = f'<button class="new-task-button" id="new-task" title="为一个研究课题建立独立任务">{icon("plus")}<span>新建任务</span></button>' if chat else f'<a class="new-task-button" href="/?new-task=1">{icon("plus")}<span>新建任务</span></a>'
    archived = sum(t.get('status') == 'archived' for t in tasks)
    empty = '已归档任务可在「查看全部」中找回' if archived and not chat else '暂无研究任务'
    archived_toggle = (f'<button class="subtle archived-toggle" id="archived-toggle" aria-expanded="false" aria-controls="task-list"'
                       + (' hidden' if not archived else '') + f'>查看已归档任务（{archived}）</button>') if chat else ''
    return f'''<aside class="sidebar" id="sidebar" aria-label="工作空间导航">
      <div class="sidebar-heading"><a class="brand" href="/"><span class="brand-mark"><img src="{BRAND_ICON}" width="26" height="26" alt="" /></span><span>Lodestar</span></a><button type="button" class="icon-button sidebar-collapse" id="sidebar-toggle" title="收起导航栏" aria-label="收起导航栏" aria-controls="sidebar" aria-expanded="true">{icon('panel')}</button></div>
      <button type="button" id="workspace-search" class="workspace-search" aria-haspopup="dialog" aria-keyshortcuts="Control+k Meta+k">{icon('search')}<span>搜索</span><kbd>Ctrl K</kbd></button>
      <nav aria-label="工作空间"><div class="nav-group nav-primary" aria-label="常用入口">{home}
        {entry('/papers', 'nav-papers', '论文', 'paper', '从 arXiv 找论文、继续学习和查看笔记')}
        {entry('/projects', 'projects' if chat else 'nav-projects', '项目', 'project', '管理项目、工作区与关联研究')}
        {entry('/memory', 'memory' if chat else 'nav-memory', '知识', 'memory', '知识点、学习记录、笔记和记忆')}
      </div><div class="nav-group nav-task-group"><div class="nav-section"><span>研究任务 <span id="task-count" class="section-count">{len(tasks)}</span></span>{all_tasks}</div>{create}
        <div class="task-collection"><div id="task-list" class="task-list">{''.join(rows)}</div><p id="tasks-empty" class="sidebar-empty"{' hidden' if visible or (chat and archived) else ''}>{empty}</p>{archived_toggle}</div>
      </div></nav>
      <div class="workspace-footer">{agenda}
        <button class="nav-item" type="button" id="workspace-settings" aria-haspopup="dialog">
          <svg class="nav-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h4m4 0h8M4 17h8m4 0h4"/><circle cx="10" cy="7" r="2.5"/><circle cx="14" cy="17" r="2.5"/></svg>设置
        </button>
      </div>
    </aside>'''


def reopen_button():
    return f'<button type="button" class="icon-button sidebar-reopen" id="sidebar-reopen" title="展开导航栏" aria-label="展开导航栏" aria-controls="sidebar" aria-expanded="true">{icon("panelOpen")}</button>'


def refresh_link(path, query):
    href = path + '?' + urlencode({**query, '_refresh': monotonic_ns()}, doseq=True)
    return (f'<a class="icon-button" id="reload-page" href="{escape(href, quote=True)}"'
            f' title="刷新页面" aria-label="刷新页面">{icon("refresh")}</a>')
