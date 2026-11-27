"""Offline HTML delivery: guide retrieval, native receipts and bounded diagnostics."""
import json
import time
import unittest
from unittest.mock import Mock
from tests.test_local_work import LocalFixture, calls
from lodestar.web import html_design, local_artifacts
from lodestar.web.tools import assistant_tools

PAGE = '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>研究笔记</title><style>body{font-family:system-ui;max-width:42rem;margin:auto}
a:focus-visible{outline:2px solid blue}</style></head><body>
<nav aria-label="章节"><a href="#mechanism">机制</a></nav>
<main><h1>研究笔记</h1><section id="mechanism"><h2>机制</h2>
<svg role="img" aria-label="从输入到输出" viewBox="0 0 100 40"><text x="4" y="20">输入 → 输出</text></svg>
<p><a href="https://arxiv.org/">论文来源</a></p></section></main></body></html>'''


class HTMLSourceTests(unittest.TestCase):
    def test_offline_svg_and_source_links_are_not_network_resources(self):
        source = PAGE.replace('</head>', '<link rel="canonical" href="https://example.org/note"></head>')
        self.assertEqual(html_design.review(source)['warnings'], [])
        self.assertEqual(html_design.review(source.replace('</style>', 'i{background:url(data:image/png;base64,AAAA)}</style>'))['warnings'], [])

    def test_flags_unrendered_diagram_dependencies_and_dead_navigation(self):
        source = '''<html><head><link rel="stylesheet" href="https://cdn.example/style.css">
        <style>@import "https://fonts.example/font";</style></head><body>
        <a href="#missing">目录</a><div class="mermaid"><pre>flowchart LR
        A --&gt; B</pre></div></body></html>'''
        codes = {w['code'] for w in html_design.review(source)['warnings']}
        self.assertEqual(codes, {'blocked_resources', 'diagram_source', 'missing_viewport', 'broken_anchor'})
        self.assertIn('blocked_resources', [w['code'] for w in html_design.review(PAGE.replace('</style>', 'i{background:url(/image.png)}</style>'))['warnings']])

    def test_malformed_markup_returns_bounded_hints(self):
        review = html_design.review('<![broken]>')
        self.assertIn('invalid_markup', [w['code'] for w in review['warnings']])
        self.assertLess(len(json.dumps(review)), 1500)


class HTMLToolTests(LocalFixture):
    def test_bad_html_is_saved_unchanged_with_honest_review(self):
        source = '<html><body><div class="mermaid">flowchart LR; A--&gt;B</div></body></html>'
        with self.app.workspace() as ws:
            item = dict(self.app.item(ws, 'main'))
        tools = assistant_tools(self.app, item, None, '生成笔记', lambda: None)
        self.assertNotIn('artifact_guide', tools['workspace_info']['handler']({}))
        first = tools['create_artifact']['handler']({'format': 'html', 'name': 'note', 'content': source})
        second = tools['create_artifact']['handler']({'format': 'html', 'name': 'note', 'content': PAGE})
        self.assertIn('diagram_source', [w['code'] for w in first['html_review']['warnings']])
        self.assertEqual(second['html_review']['warnings'], [])
        self.assertNotEqual(first['path'], second['path'])
        with self.app.workspace() as ws:
            self.assertEqual(local_artifacts.get(ws, first['id'])[1].decode('utf-8'), source)
        self.assertIn('未运行页面', second['html_review']['note'])

    def test_saved_source_can_be_read_without_a_directory_but_not_across_chats(self):
        with self.app.workspace() as ws:
            original=local_artifacts.generate(ws,'main',{'format':'html','name':'note','content':PAGE})
            item=dict(self.app.item(ws,'main'))
        tools=assistant_tools(self.app,item,None,'继续修改笔记',lambda:None)
        listing=tools['workspace_info']['handler']({})
        self.assertIsNone(listing['workspace'])
        self.assertEqual(listing['artifacts'][0]['id'],original['id'])
        source=tools['read_artifact']['handler']({'id':original['id']})
        self.assertEqual(source['content'],PAGE)
        self.assertFalse(source['truncated'])
        other=self.app.create('Other isolated chat')
        with self.app.workspace() as ws:
            other_item=dict(self.app.item(ws,other))
        other_tools=assistant_tools(self.app,other_item,None,'read',lambda:None)
        with self.assertRaises(LookupError):other_tools['read_artifact']['handler']({'id':original['id']})
        with self.app.workspace() as ws,ws.conn:
            ws.conn.execute("UPDATE local_artifacts SET status='revoked' WHERE id=?",(original['id'],))
        with self.assertRaises(LookupError):tools['read_artifact']['handler']({'id':original['id']})

    def test_saved_file_claim_requires_owned_ready_artifact(self):
        with self.app.workspace() as ws:
            item=dict(self.app.item(ws,'main'))
        validate=assistant_tools(self.app,item,None,'file',lambda:None)['create_artifact']['validate_answer']
        self.assertEqual(validate('已保存 `fiction.html`。'),['fiction.html'])
        self.assertEqual(validate('示例：已保存 `fiction.html`。'),[])
        self.assertEqual(validate('```text\n已保存 fiction.html\n```'),[])
        with self.app.workspace() as ws:
            local_artifacts.generate(ws,'main',{'format':'html','name':'real','content':PAGE})
        self.assertEqual(validate('已保存 `real.html`。'),[])
        llm=Mock();llm.model='offline-fixture';llm.complete_json.return_value={'items':[]}
        llm.dialogue_step.return_value={'role':'assistant','content':[{'type':'text','text':'已保存 `fiction.html`。'}]}
        self.app.llm_factory=lambda config:llm
        run=self.app.submit('main','生成文件','claim-check')
        end=time.monotonic()+10
        while time.monotonic()<end:
            result=self.app.events(run,0)
            if result['run']['status'] not in ('queued','running','cancelling'):break
            time.sleep(.03)
        self.assertEqual(result['run']['status'],'error',result['run'])
        self.assertEqual(llm.dialogue_step.call_count,1)
        with self.app.workspace() as ws:
            self.assertEqual(ws.conn.execute("SELECT count(*) FROM local_artifacts WHERE name='fiction.html'").fetchone()[0],0)

    def test_native_dialogue_reads_guide_then_creates_offline_artifact(self):
        counter = [0]
        def step(system, messages, tools, on_text):
            index = counter[0]; counter[0] += 1
            if index == 0:
                return calls({'tool': 'workspace_info', 'artifact_format': 'html'})
            if index == 1:
                transcript = json.dumps(messages, ensure_ascii=False)
                self.assertIn('# HTML 产物设计', transcript)
                self.assertIn('390px', transcript)
                return calls({'tool': 'create_artifact', 'format': 'html', 'name': 'note', 'content': PAGE})
            self.assertIn('html_review', json.dumps(messages))
            return {'role': 'assistant', 'content': [{'type': 'text', 'text': '笔记已保存。'}]}
        llm = Mock(); llm.model = 'offline-fixture'
        llm.dialogue_step.side_effect = step; llm.complete_json.return_value = {'items': []}
        self.app.llm_factory = lambda config: llm
        run = self.app.submit('main', '生成一份可离线阅读的 HTML 研究笔记', 'html-guide-fixture')
        until = time.monotonic() + 10
        while time.monotonic() < until:
            result = self.app.events(run, 0)
            if result['run']['status'] not in ('queued', 'running', 'cancelling'): break
            time.sleep(.03)
        self.assertEqual(result['run']['status'], 'completed', result['run'])
        self.assertEqual(counter[0], 3)
        with self.app.workspace() as ws:
            rows = ws.conn.execute("SELECT id FROM local_artifacts WHERE item_id='main'").fetchall()
            self.assertEqual(len(rows), 1)
            self.assertEqual(local_artifacts.get(ws, rows[0]['id'])[1].decode('utf-8'), PAGE)
