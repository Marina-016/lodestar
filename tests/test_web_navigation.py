"""The initial HTTP document is the navigation, without a replacement shell."""
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup
import requests

from lodestar.config import Config
from lodestar.web.navigation import BRAND_ICON, render, reopen_button
from lodestar.web.server import WebApp, make_server


class NavigationTest(unittest.TestCase):
    def test_one_current_destination_on_every_page_and_legacy_paper_alias(self):
        for path, label, alias in [('/', '对话', False),('/agenda','日程',False),('/projects','项目',False),('/papers','论文',False),
                                   ('/memory','知识',False),('/research','论文',False),
                                   ('/history','对话',False),('/engineering','项目',False),('/memory','论文',True)]:
            with self.subTest(path=path, alias=alias):
                page=BeautifulSoup(render(path,paper_page=alias),'html.parser')
                current=page.select('[aria-current="page"]')
                self.assertEqual(len(current),1)
                self.assertIn(label,current[0].get_text())
                self.assertEqual(page.select_one('.nav-item.active'),current[0])
                self.assertEqual(len(page.select('.nav-primary .nav-item')),4)
                self.assertIsNotNone(page.select_one('#workspace-search'))
                self.assertIsNotNone(page.select_one('.workspace-footer #workspace-settings'))

    def test_initial_task_counts_match_visible_rows_without_exposing_archived_names(self):
        tasks=[{'id':'main','name':'主对话','status':'active'},
               {'id':'a" onclick="bad','name':'<script>unsafe</script>','status':'active'},
               {'id':'b','name':'ARCHIVED','status':'archived'}]
        page=BeautifulSoup(render('/engineering',tasks),'html.parser')
        self.assertEqual(page.select_one('#task-count').get_text(),'2')
        self.assertEqual(len(page.select('#task-list .nav-item')),1)
        self.assertFalse(page.select('script,[onclick]'))
        self.assertNotIn('ARCHIVED',str(page))
        self.assertIn('归档',page.select_one('#tasks-empty').get_text())
        archived=BeautifulSoup(render('/',[tasks[0],tasks[2]]),'html.parser')
        self.assertTrue(archived.select_one('#tasks-empty').has_attr('hidden'))
        self.assertIsNotNone(archived.select_one('.task-collection > #archived-toggle:not([hidden])'))
        chat=BeautifulSoup(render('/',tasks,current=tasks[1]['id']),'html.parser')
        self.assertEqual(len(chat.select('[aria-current="page"]')),1)
        self.assertEqual(chat.select_one('[aria-current="page"]')['data-item'],tasks[1]['id'])
        self.assertIsNotNone(chat.select_one('#home-shortcut'))
        self.assertIsNotNone(chat.select_one('#projects'))
        self.assertIsNotNone(chat.select_one('#memory'))
        self.assertEqual(chat.select_one('a#agenda-open')['href'], '/agenda')

    def test_all_routes_ship_complete_navigation_before_javascript(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            app=WebApp(Config(llm_mode='mock',search_mode='mock',db_path=root/'web.db',workspace_dir=root))
            app.create('可见任务')
            server=make_server(app,0)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                for path in ['/','/agenda?day=2026-12-10','/projects','/papers','/memory','/research','/history','/engineering',
                             '/memory?tab=papers','/papers?paper=17','/engineering?doc=data-design.md']:
                    response=requests.get(f'http://127.0.0.1:{server.server_port}'+path,timeout=5)
                    self.assertEqual(response.status_code,200,path)
                    page=BeautifulSoup(response.text,'html.parser')
                    self.assertEqual(len(page.select('#sidebar')),1,path)
                    self.assertEqual(len(page.select('#settings-dialog')),1,path)
                    tabs = page.select('#settings-dialog [role="tab"]')
                    self.assertEqual([t['data-pane'] for t in tabs],['theme','chat','model','lolo'])
                    for tab in tabs:
                        panel=page.find(id=tab['aria-controls'])
                        self.assertEqual(panel['aria-labelledby'],tab['id'])
                    self.assertEqual(page.select_one('.pref-brand img')['src'],BRAND_ICON)
                    self.assertEqual(len(page.select('#settings-form')),1)
                    location = urlsplit(path)
                    self.assertIsNotNone(page.select_one('.app > #sidebar'))
                    self.assertNotIn('本地 · 私人',page.select_one('#sidebar').get_text(),path)
                    self.assertEqual(page.select_one('#nav-papers').get_text(strip=True),'论文',path)
                    self.assertEqual(len(page.select('#sidebar-reopen')),1,path)
                    self.assertEqual(len(page.select('[aria-current="page"]')),1,path)
                    self.assertEqual(page.select_one('#task-count').get_text(),'1',path)
                    self.assertNotIn('__NAVIGATION__',response.text)
                    self.assertNotIn('__SIDEBAR_REOPEN__',response.text)
                    self.assertNotIn('__BRAND_ICON__',response.text)
                    self.assertIn('知识',page.select_one('#sidebar').get_text())
                    self.assertEqual(page.select_one('link[rel="icon"]')['href'],BRAND_ICON)
                    self.assertEqual(page.select_one('.brand-mark img')['src'],BRAND_ICON)
                    refresh = page.select('header.topbar a#reload-page[href]')
                    self.assertEqual(len(refresh),1,path)
                    target=urlsplit(refresh[0]['href'])
                    params=parse_qs(target.query)
                    self.assertTrue(params.pop('_refresh')[0].isdigit(),path)
                    self.assertEqual(target.path,location.path,path)
                    self.assertEqual(params,parse_qs(location.query),path)
                base=f'http://127.0.0.1:{server.server_port}'
                legacy=requests.get(base+'/?agenda=1&day=2026-12-10',timeout=5)
                self.assertEqual(legacy.url,base+'/agenda?day=2026-12-10')
                calendar=BeautifulSoup(legacy.text,'html.parser')
                self.assertIsNotNone(calendar.select_one('main #agenda-layout[data-view="month"] #agenda-days'))
                self.assertIsNotNone(calendar.select_one('button[data-agenda-view="week"]'))
                self.assertIsNone(calendar.select_one('#agenda-dialog'))
                self.assertEqual(requests.get(base+'/agenda-page.mjs',timeout=5).status_code,200)
                fallback=requests.get(base+'/favicon.ico',timeout=5)
                icon=requests.get(base+BRAND_ICON,timeout=5)
                self.assertEqual(fallback.url,icon.url)
                self.assertEqual(icon.headers['Content-Type'],'image/svg+xml; charset=utf-8')
                self.assertEqual(fallback.content,icon.content)
                asset=requests.get(f'http://127.0.0.1:{server.server_port}/paper-detail.mjs',timeout=5)
                self.assertEqual(asset.status_code,200)
                self.assertIn('javascript',asset.headers['Content-Type'])
            finally:
                server.shutdown();thread.join(5);server.server_close();app.close()
