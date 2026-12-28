"""Interactive paper selection. Never fetch a supplied URL."""
import math
import re
from types import SimpleNamespace
from xml.etree.ElementTree import ParseError

import requests

from lodestar.agent.paper_recommendations import normalize_arxiv_url
from lodestar.tools import arxiv_search, paper_read
from lodestar.tools.arxiv_client import ArxivUnavailable


def lookup(config, query, *, allow_fallback=False):
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 240:
        raise ValueError('请输入 1 到 240 个字符的论文标题、关键词或 arXiv 编号。')
    query = ' '.join(query.split())
    url = normalize_arxiv_url(query)
    if not url and re.fullmatch(r'(?:arxiv:\s*)?\d{4}\.\d{4,5}(?:v[1-9]\d*)?', query, re.I):
        url = 'https://arxiv.org/abs/' + query.split(':')[-1].strip().lower()
    if not url and re.search(r'://|arxiv\.org/|^arxiv:', query, re.I):
        raise ValueError('请检查 arXiv 编号，或使用 arxiv.org 的论文链接。')
    title = query.strip('"').casefold()
    mock = config.search_mode == 'mock'
    fallback = None
    try:
        if mock:
            ws = SimpleNamespace(config=config)
            sources = arxiv_search.tool_search_papers(ws, query)['sources']
            if url:
                sources = [s for s in sources if s['url'] == url]
        elif url:
            meta = paper_read._fetch_abstract(url.rsplit('/', 1)[1], config.tool_timeout_s)
            resolved = normalize_arxiv_url('https://arxiv.org/abs/' + meta.get('arxiv_id', ''))
            if resolved and resolved.split('/abs/')[1].split('v')[0] == url.split('/abs/')[1].split('v')[0]:
                url = resolved
            sources = [dict(meta, url=url)]
        else:
            # Title words are often absent from the abstract. Search across fields.
            fallback_query = None
            if not re.search(r'\b(?:all|abs|ti|au|cat|id|submittedDate):', query):
                query = re.sub(r'[():\[\]]', ' ', query).strip()
                terms = arxiv_search.build_query(query, 'all')
                if allow_fallback is True:
                    fallback_query = query.strip('"')
                if ' ' in query and '"' not in query:
                    query = f'ti:"{query}" OR ({terms})'
            sources,fallback = arxiv_search.search_with_fallback(query, fallback_query=fallback_query,
                max_results=8,timeout=config.tool_timeout_s, field='all')
    except ArxivUnavailable as exc:
        wait = max(1, math.ceil(exc.retry_after))
        return {'error': f'arXiv 暂时无法连接，请在 {wait} 秒后重试。', 'retry_after':wait}
    except (requests.RequestException, ParseError, OSError):
        return {'error':'未能获取 arXiv 的回复，请稍后重试。'}
    except ValueError as exc:
        if str(exc).startswith('arXiv 无此论文'):
            return {'papers':[], 'mock':mock}
        raise ValueError('请检查关键词和引号，或直接输入 arXiv 编号。') from exc
    # Prefer the latest revision of each work. Keep feed order on ties.
    unique = {}
    for source in sources:
        canonical = normalize_arxiv_url(source.get('url'))
        if not canonical or not source.get('title'):
            continue
        base, _, rev = canonical.rsplit('/', 1)[1].partition('v')
        if len(rev) > 9:
            continue
        if base not in unique or int(rev or 0) > unique[base][0]:
            unique[base] = int(rev or 0), source
    words = set(re.findall(r'\w+', title))
    def score(source):
        name = source['title'].casefold()
        return (name == title, title in name, len(words.intersection(re.findall(r'\w+', name))))
    sources = sorted((pair[1] for pair in unique.values()), key=score, reverse=True)
    papers = []
    for source in sources:
        canonical = normalize_arxiv_url(source.get('url'))
        if canonical and source.get('title'):
            papers.append({'url':canonical, 'title':source['title'][:400],
                'abstract':(source.get('abstract') or source.get('snippet') or '')[:6000],
                'authors':source.get('authors', [])[:5], 'date':source.get('date',''),
                'cached':bool(source.get('cache_hit'))})
    return {'papers':papers, 'mock':mock, **({'fallback':fallback} if fallback else {})}
