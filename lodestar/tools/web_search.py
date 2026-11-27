"""Web search with explicit provider failures and an opt-in official MCP backend."""
from __future__ import annotations

import re
import time

import requests
from bs4 import BeautifulSoup

from lodestar.config import Config
from lodestar.tools.registry import register

LITE_URL = "https://lite.duckduckgo.com/lite/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"


class _VerificationRequired(ValueError):
    pass


def _normalize_url(url: str) -> str:
    url = (url or "").strip()
    if url.startswith("//"):
        url = "https:" + url
    return url


def _search_duckduckgo(query: str, max_results: int, timeout: int) -> tuple[list[dict], str]:
    # Bound public-engine latency; challenge pages must not become empty success.
    resp = requests.post(LITE_URL, data={"q": query}, timeout=min(timeout, 8),
                         headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    if resp.status_code == 202 or soup.select_one('#challenge-form, .anomaly-modal'):
        raise _VerificationRequired('DuckDuckGo 要求人工验证，当前请求无法取得搜索结果')
    links = soup.select("a.result-link")
    if not links and 'no results found' not in soup.get_text(' ', strip=True).lower():
        raise ValueError('DuckDuckGo 返回的页面不包含可识别的搜索结果')
    snippets = soup.select("td.result-snippet")
    sources = []
    seen = set()
    for i, a in enumerate(links):
        url = _normalize_url(a.get("href"))
        title = re.sub(r"\s+", " ", a.get_text(" ", strip=True))
        snippet = re.sub(r"\s+", " ", snippets[i].get_text(" ", strip=True)) if i < len(snippets) else ""
        if not url.startswith(("https://", "http://")) or not title or url in seen:
            continue
        seen.add(url)
        sources.append({
            "source_type": "web",
            "title": title[:300],
            "url": url,
            "authors": [],
            "date": "",
            "snippet": snippet[:600],
            "dedup_key": _dedup_key(title),
            "provider": "duckduckgo",
            "query": query,
        })
        if len(sources) >= max_results:
            break
    note = f"DuckDuckGo 返回 {len(sources)} 条（query={query!r}）"
    if not sources:
        note += "。没有找到匹配结果。"
    return sources, note


def _dedup_key(title: str) -> str:
    return "title:" + re.sub(r"[^a-z0-9]+", "", title.lower())[:80]


def tool_search_web(ws, query: str, max_results: int | None = None):
    cfg: Config = ws.config
    if not isinstance(query, str) or not query.strip():
        return {"sources": [], "error": "请输入有效的搜索词"}
    max_results = cfg.web_results_per_query if max_results is None else max_results
    if not isinstance(max_results, int) or not 1 <= max_results <= 20:
        return {"sources": [], "error": "max_results 应为 1–20"}
    if cfg.search_mode == "mock":
        from lodestar.fixtures import topic_from_text, web_for
        sources = web_for(topic_from_text(query))
        return {"sources": [{**w, "query": query} for w in sources][:max_results],
                "note": f"mock 离线检索（query={query!r}）"}
    if cfg.web_search_backend == "aliyun_mcp":
        from lodestar.providers.aliyun_search import SearchUnavailable, normalize, request
        from lodestar.providers.search_quota import QuotaUnavailable
        try:
            result = request(query, quota_path=cfg.workspace_dir / 'search' / 'free-quota.db',
                             timeout=cfg.tool_timeout_s, max_results=max_results)
            return normalize(result, query, max_results)
        except QuotaUnavailable as error:
            return {'sources': [], 'query': query, 'error': str(error),
                    'failure_kind': 'free_quota_unverified', 'provider': 'aliyun_websearch_mcp'}
        except SearchUnavailable as error:
            return {'sources': [], 'query': query, 'error': str(error),
                    'failure_kind': 'provider_unavailable', 'provider': 'aliyun_websearch_mcp'}
    if cfg.web_search_backend != "duckduckgo":
        return {"sources": [], "error": f"不支持 web_search_backend={cfg.web_search_backend!r}（支持 duckduckgo / aliyun_mcp）"}
    deadline=time.monotonic()+cfg.tool_timeout_s
    attempts=0
    error_type='timeout'
    for _ in range(2):
        if getattr(ws,'cancelled',lambda:False)():
            return {'sources':[],'query':query,'error':'搜索已取消，未继续重试。','failure_kind':'cancelled','attempts':attempts}
        remaining=deadline-time.monotonic()
        if remaining<=0:break
        attempts+=1
        transient=False
        try:
            sources,note=_search_duckduckgo(query,max_results,remaining)
            return {"sources":sources,"note":note,"query":query,"attempts":attempts}
        except _VerificationRequired:
            error_type='human_verification'
        except requests.Timeout:
            error_type='timeout';transient=True
        except requests.exceptions.SSLError:
            error_type='tls_error'
        except requests.ConnectionError:
            error_type='connection';transient=True
        except requests.HTTPError as error:
            status=getattr(error.response,'status_code',None)
            transient=status in (408,500,502,503,504)
            error_type='rate_limit' if status==429 else 'http_transient' if transient else 'http_error'
        except requests.RequestException:
            error_type='transport_error'
        except ValueError:
            error_type='unrecognized_response'
        if not transient:break
    detail={'timeout':'网络请求超时','connection':'网络连接失败','http_transient':'搜索服务暂时异常',
            'human_verification':'搜索入口要求人机验证','rate_limit':'搜索入口触发限流',
            'http_error':'搜索入口拒绝请求','transport_error':'网络请求失败','tls_error':'安全连接校验失败',
            'unrecognized_response':'搜索入口返回了无法识别的页面'}[error_type]
    return {"sources":[],"query":query,"error":"网页搜索暂不可用："+detail+('；已自动重试一次。' if attempts==2 else '。'),
            "failure_kind":"provider_unavailable","provider":"duckduckgo","error_type":error_type,"attempts":attempts,
            "automatic_retry_exhausted":attempts==2,
            "recovery":"本轮不要再重复请求这个入口。可选择已知官方页面用 read_webpage 读取，或明确说明证据缺口；不能用无关结果顶替。"}


register(
    name="search_web",
    description="按 query 检索网页，返回 {sources:[{title,url,snippet,dedup_key}]}",
    fn=tool_search_web,
    parameters={"query": {"type": "string", "required": True}, "max_results": {"type": "integer"}},
)
