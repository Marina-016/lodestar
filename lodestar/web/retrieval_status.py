"""Local observations and a bounded, explicitly requested startup probe."""
from datetime import datetime, timezone
from contextlib import closing
import json
import sqlite3
import time
import threading
from requests import RequestException

from lodestar.tools.arxiv_client import ArxivClient, cache_path, PROBE_FRESH_SECONDS, PROBE_FAILURE_SECONDS

FRESH_SECONDS = 900


class ArxivProbe:
    """One background check per service; SQLite also coalesces other processes."""
    def __init__(self, path=None):
        self.path = path
        self.lock = threading.Lock()
        self.worker = None
        self.checking = False
        self.error = None
        self.closed = False

    def start(self, *, enabled):
        if not enabled: return
        with self.lock:
            if self.closed or self.checking: return
            self.error = None
            path = self.path or cache_path()
            now = time.time()
            value = arxiv_status(path, now)
            age = now-(value.get('observed_at') or 0)
            fresh = PROBE_FRESH_SECONDS if value['state']=='healthy' else PROBE_FAILURE_SECONDS
            if value['state']=='cooldown' or (value.get('observed_at') and 0<=age<fresh): return
            self.checking = True
            self.error = None
            self.worker = threading.Thread(target=self._run, args=(path,), daemon=True, name='arxiv-startup-probe')
            try: self.worker.start()
            except RuntimeError:
                self.checking = False
                self.error = '检测未能启动，稍后重新打开页面再试'

    def _run(self, path):
        try: ArxivClient(path).probe()
        except (RequestException, ValueError): pass  # Actual request outcome is already recorded.
        except Exception:
            with self.lock: self.error = '检测未能完成，尚未确认接口状态'
        finally:
            with self.lock: self.checking = False

    def annotate(self, result):
        with self.lock:
            checking, error = self.checking, self.error
        for value in result['providers']:
            if value['id']!='arxiv' or value['state']=='mock': continue
            if checking: value.update(state='checking', detail='正在后台检测 arXiv，不影响输入和对话')
            elif error and value['state'] in ('unknown','stale'): value.update(state='unknown', detail=error)
        return result

    def close(self):
        with self.lock:
            self.closed = True
            worker = self.worker
        if worker and worker is not threading.current_thread(): worker.join()


def entry(identifier, name, state='unknown', *, observed_at=None, detail='尚无实际请求记录', **extra):
    return {'id': identifier, 'name': name, 'state': state, 'observed_at': observed_at,
            'detail': detail, **extra}


def arxiv_status(path, now):
    result = entry('arxiv', 'arXiv')
    if not path.is_file(): return result
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=.15)) as db:
            db.row_factory = sqlite3.Row
            rows = [dict(r) for r in db.execute('SELECT started,elapsed,status,outcome FROM requests ORDER BY id DESC LIMIT 40')]
            gate = db.execute('SELECT cooldown,kind FROM state WHERE id=1').fetchone()
    except (sqlite3.Error, OSError):
        return entry('arxiv', 'arXiv', detail='本地请求记录暂不可读')
    if not rows: return result
    last = rows[0]
    observed = last['started'] + last['elapsed']
    result.update(observed_at=observed, elapsed_ms=round(last['elapsed']*1000),
        http_status=last['status'], stats={'requests':len(rows),
        'successes':sum(r['outcome']=='ok' for r in rows),
        'rate_limited':sum(r['status']==429 for r in rows),
        'no_response':sum(r['status'] is None for r in rows)})
    if last['outcome']=='ok':
        result.update(state='healthy' if now-observed<=FRESH_SECONDS else 'stale',
                      detail='最近一次接口请求成功' if now-observed<=FRESH_SECONDS else '上次请求成功，记录已超过 15 分钟；尚未重新验证')
        return result
    state, detail = ('timeout','最近一次请求超时') if last['outcome']=='timeout' else (
        ('connection','最近一次请求连接失败') if last['outcome']=='connection_error' else
        ('rate_limited','最近一次返回 HTTP 429，接口限流或服务容量受限') if last['status']==429 else
        ('unavailable','最近一次返回 HTTP '+str(last['status'])) if last['status'] and last['status']>=400 else
        ('error','最近一次连接、读取或响应解析失败'))
    result.update(state=state, detail=detail, last_result=state)
    if gate and gate['cooldown']>now:
        result.update(state='cooldown', retry_at=gate['cooldown'])
    elif gate and gate['cooldown']>=observed:
        result.update(state='can_retry', detail=detail+'；冷却已结束，尚未再次成功')
    return result


def web_status(ws, now):
    backend=ws.config.web_search_backend
    provider='duckduckgo' if backend=='duckduckgo' else 'aliyun_websearch_mcp'
    result=entry('web','网页',provider=provider)
    # Completed/failed runs are the existing audit source. No extra telemetry DB.
    rows=ws.conn.execute("SELECT created_at,result FROM web_runs WHERE result LIKE '%\"search_web\"%' ORDER BY rowid DESC LIMIT 12")
    for row in rows:
        try: data=json.loads(row['result'] or '{}')
        except (ValueError, TypeError): continue
        if not isinstance(data,dict): continue
        for event in reversed(data.get('dialogue_events') or []):
            if not isinstance(event,dict): continue
            if event.get('action')!='search_web' or event.get('recovered') or event.get('executed') is False: continue
            value=event.get('result') or {}
            if not isinstance(value,dict): continue
            observed_provider=value.get('provider') or ('duckduckgo' if backend=='duckduckgo' else None)
            if observed_provider!=provider: continue
            try:
                stamp=datetime.fromisoformat(row['created_at']).replace(tzinfo=timezone.utc).timestamp()
                stamp+=float((data.get('timing') or {}).get('response_ms') or 0)/1000
            except (ValueError, TypeError): stamp=None
            result.update(observed_at=stamp)
            if not value.get('error'):
                result.update(state='healthy' if stamp and now-stamp<=FRESH_SECONDS else 'stale',
                    detail='最近一次网页请求成功；搜索摘要不等于正文')
                return result
            cause=value.get('error_type')
            state, detail={
                'human_verification':('verification','DuckDuckGo 返回人机验证；本轮不重复请求此入口'),
                'timeout':('timeout','最近一次网页请求超时'),
                'connection':('connection','最近一次网页连接失败'),
                'rate_limit':('rate_limited','最近一次网页请求触发限流'),
                'tls_error':('error','最近一次安全连接校验失败'),
                'unrecognized_response':('error','最近一次响应没有可识别的搜索结果'),
            }.get(cause,('unavailable','最近一次网页请求失败，尚未再次成功'))
            if value.get('failure_kind')=='free_quota_unverified':
                state,detail='unavailable','搜索额度未核实，未连接收费服务'
            result.update(state=state,detail=detail)
            return result
    return result


def snapshot(ws, *, now=None, arxiv_path=None):
    now=time.time() if now is None else now
    if ws.config.search_mode=='mock':
        providers=[entry('arxiv','arXiv','mock',detail='当前使用离线夹具'),entry('web','网页','mock',detail='当前使用离线夹具')]
    else:
        if arxiv_path is None:
            arxiv_path=cache_path()
        providers=[arxiv_status(arxiv_path,now),web_status(ws,now)]
    return {'observed_at':now,'passive':True,'providers':providers}
