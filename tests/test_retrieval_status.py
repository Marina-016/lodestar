import json,sqlite3,tempfile,threading,unittest
from pathlib import Path
from types import SimpleNamespace
from dataclasses import replace
from unittest.mock import patch
import requests
from lodestar.config import Config
from lodestar.tools.arxiv_client import ArxivClient,ArxivUnavailable
from lodestar.web.retrieval_status import snapshot,arxiv_status,web_status,ArxivProbe
from tests.test_arxiv_client import Clock,response
from tests.test_local_work import LocalFixture
from lodestar.web.server import make_server


class RetrievalStatusTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'cache/metadata.sqlite'
        self.conn=sqlite3.connect(':memory:');self.addCleanup(self.conn.close);self.conn.row_factory=sqlite3.Row
        self.conn.execute('create table web_runs(created_at text,result text)')
        self.ws=SimpleNamespace(config=Config(search_mode='live'),conn=self.conn)
    def run_result(self,events,created='2026-11-25 08:00:00'):
        self.conn.execute('insert into web_runs values(?,?)',(created,json.dumps({'dialogue_events':events})));self.conn.commit()
    def web(self,**result):return {'action':'search_web','executed':True,'result':result}
    def test_display_never_creates_cache_or_contacts_providers(self):
        with patch('requests.get') as get,patch('requests.post') as post:
            result=snapshot(self.ws,now=1000,arxiv_path=self.path)
        self.assertEqual([p['state'] for p in result['providers']],['unknown','unknown'])
        self.assertTrue(result['passive']);self.assertFalse(self.path.parent.exists())
        get.assert_not_called();post.assert_not_called()
    def test_cooldown_expiry_and_cache_hits_do_not_claim_recovery(self):
        clock=Clock();client=ArxivClient(self.path,clock=clock.time,sleep=clock.sleep)
        with patch('lodestar.tools.arxiv_client.requests.get',return_value=response()):client.query({'q':'cached'})
        clock.now+=4
        with patch('lodestar.tools.arxiv_client.requests.get',side_effect=requests.ReadTimeout()):
            with self.assertRaises(ArxivUnavailable):client.query({'q':'failure'})
        state=arxiv_status(self.path,clock.now)
        self.assertEqual(state['state'],'cooldown');self.assertEqual(state['last_result'],'timeout')
        with patch('lodestar.tools.arxiv_client.requests.get') as get:self.assertTrue(client.query({'q':'cached'}).cache_hit)
        get.assert_not_called();self.assertEqual(arxiv_status(self.path,clock.now)['state'],'cooldown')
        clock.now+=11;self.assertEqual(arxiv_status(self.path,clock.now)['state'],'can_retry')
        with patch('lodestar.tools.arxiv_client.requests.get',return_value=response()):client.query({'q':'recovered'})
        self.assertEqual(arxiv_status(self.path,clock.now)['state'],'healthy')
        clock.now+=901;self.assertEqual(arxiv_status(self.path,clock.now)['state'],'stale')
    def test_rate_limit_is_separate_from_no_http_response(self):
        clock=Clock();client=ArxivClient(self.path,clock=clock.time,sleep=clock.sleep)
        with patch('lodestar.tools.arxiv_client.requests.get',return_value=response(429,headers={'Retry-After':'60'})):
            with self.assertRaises(ArxivUnavailable):client.query({'q':'rate-limited'})
        result=arxiv_status(self.path,clock.now)
        self.assertEqual(result['last_result'],'rate_limited');self.assertEqual(result['http_status'],429)
        self.assertEqual(result['stats'],{'requests':1,'successes':0,'rate_limited':1,'no_response':0})
    def test_latest_actual_web_observation_replaces_challenge(self):
        self.run_result([self.web(provider='duckduckgo',error='challenge',error_type='human_verification')])
        self.assertEqual(web_status(self.ws,1795594000)['state'],'verification')
        inherited={**self.web(error='old challenge',error_type='human_verification'),'recovered':True}
        self.run_result([inherited,self.web(provider='duckduckgo',sources=[])])
        state=web_status(self.ws,1795594000)
        self.assertNotEqual(state['state'],'verification');self.assertIn('成功',state['detail'])
        self.assertNotIn('query',state)
    def test_backend_change_and_mock_mode_do_not_inherit_old_provider_state(self):
        self.run_result([self.web(provider='duckduckgo',error='challenge',error_type='human_verification')])
        self.ws.config=replace(self.ws.config,web_search_backend='aliyun_mcp')
        self.assertEqual(web_status(self.ws,1000)['state'],'unknown')
        self.ws.config=replace(self.ws.config,search_mode='mock')
        self.assertEqual([p['state'] for p in snapshot(self.ws,arxiv_path=self.path)['providers']],['mock','mock'])

    def test_probe_runs_once_in_background_then_publishes_real_success(self):
        probe=ArxivProbe(self.path);self.addCleanup(probe.close)
        entered,release=threading.Event(),threading.Event()
        def get(*args,**kwargs):
            entered.set();self.assertTrue(release.wait(3));return response()
        with patch('lodestar.tools.arxiv_client.requests.get',side_effect=get) as request:
            try:
                probe.start(enabled=True)
                self.assertTrue(entered.wait(2))
                for _ in range(3):probe.start(enabled=True)
                self.assertEqual(probe.annotate(snapshot(self.ws,arxiv_path=self.path))['providers'][0]['state'],'checking')
                self.assertEqual(request.call_count,1)
            finally:release.set();probe.close()
        self.assertEqual(probe.annotate(snapshot(self.ws,arxiv_path=self.path))['providers'][0]['state'],'healthy')

    def test_probe_skips_offline_and_recent_results(self):
        probe=ArxivProbe(self.path);self.addCleanup(probe.close)
        with patch('lodestar.tools.arxiv_client.requests.get') as get:
            probe.start(enabled=False);get.assert_not_called()
        with patch('lodestar.tools.arxiv_client.requests.get',return_value=response()):ArxivClient(self.path).probe()
        with patch('lodestar.tools.arxiv_client.requests.get') as get:
            probe.start(enabled=True)
            self.assertIsNone(probe.worker);get.assert_not_called()

    def test_probe_failure_is_visible_and_does_not_claim_recovery(self):
        probe=ArxivProbe(self.path);self.addCleanup(probe.close)
        with patch('lodestar.tools.arxiv_client.requests.get',side_effect=requests.ReadTimeout()):
            probe.start(enabled=True);probe.worker.join(3)
        value=probe.annotate(snapshot(self.ws,arxiv_path=self.path))['providers'][0]
        self.assertEqual(value['state'],'cooldown');self.assertEqual(value['last_result'],'timeout')


class RetrievalStatusHTTPTests(LocalFixture):
    def test_status_endpoint_and_shared_asset_are_passive(self):
        http=make_server(self.app,port=0);threading.Thread(target=http.serve_forever,daemon=True).start()
        self.addCleanup(http.server_close);self.addCleanup(http.shutdown)
        session=requests.Session();session.trust_env=False;base='http://127.0.0.1:'+str(http.server_port)
        result=session.get(base+'/api/retrieval-status',timeout=4)
        self.assertEqual(result.status_code,200);self.assertTrue(result.json()['passive'])
        self.assertEqual([p['state'] for p in result.json()['providers']],['mock','mock'])
        self.assertEqual(session.get(base+'/retrieval-status.mjs',timeout=4).status_code,200)
        self.app.llm_factory.assert_not_called()

    def test_authenticated_startup_probe_is_async_and_mock_mode_never_connects(self):
        http=make_server(self.app,port=0);threading.Thread(target=http.serve_forever,daemon=True).start()
        self.addCleanup(http.server_close);self.addCleanup(http.shutdown)
        session=requests.Session();session.trust_env=False;base='http://127.0.0.1:'+str(http.server_port)
        with patch('lodestar.tools.arxiv_client.requests.get') as get:
            self.assertEqual(session.post(base+'/api/retrieval-probe',json={},timeout=3).status_code,403)
            result=session.post(base+'/api/retrieval-probe',json={},headers={'X-Lodestar-Token':self.app.token},timeout=3)
            self.assertEqual(result.status_code,202)
            self.assertEqual(result.json()['providers'][0]['state'],'mock');get.assert_not_called()
        self.app.config=replace(self.app.config,search_mode='live')
        self.app.retrieval_probe.path=self.base/'probe.sqlite'
        entered,release=threading.Event(),threading.Event()
        def request(*args,**kwargs):entered.set();self.assertTrue(release.wait(3));return response()
        with patch('lodestar.tools.arxiv_client.requests.get',side_effect=request) as get:
            try:
                result=session.post(base+'/api/retrieval-probe',json={},headers={'X-Lodestar-Token':self.app.token},timeout=2)
                self.assertEqual(result.status_code,202);self.assertTrue(entered.wait(2))
                self.assertEqual(result.json()['providers'][0]['state'],'checking')
                self.assertEqual(session.get(base+'/api/retrieval-status',timeout=2).json()['providers'][0]['state'],'checking')
                session.post(base+'/api/retrieval-probe',json={},headers={'X-Lodestar-Token':self.app.token},timeout=2)
                self.assertEqual(get.call_count,1)
            finally:release.set();self.app.retrieval_probe.close()
        self.assertEqual(session.get(base+'/api/retrieval-status',timeout=2).json()['providers'][0]['state'],'healthy')
        self.app.llm_factory.assert_not_called()
