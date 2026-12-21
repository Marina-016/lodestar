"""Small per-turn paper discovery policy; history is an exclusion index, not evidence."""
import json
import re

from lodestar.agent.handoff import lookup_text


def normalize_arxiv_url(value):
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r'https://arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5}(?:v[1-9]\d*)?)(?:\.pdf)?', value)
    return 'https://arxiv.org/abs/' + match[1] if match else None


# Match only complete URLs supplied by the current user, never links in model text.
_USER_URL = re.compile(r"https://[^\s<>()[\]{}（）【】《》，。；、！？：\"'`]+")


def user_papers(message, reference_text='', *, limit=32):
    papers = {}
    # The paper page's Continue Learning action sends this metadata block.
    lines = reference_text.splitlines()
    if (len(lines) >= 3 and lines[0] == '论文资料（用户明确引用；以下是元数据，不代表已经阅读全文）'
            and lines[1].startswith('标题：') and lines[2].startswith('链接：')):
        url = normalize_arxiv_url(lines[2][3:].strip())
        if url:
            papers[url] = {'url':url, 'title':lines[1][3:].strip()[:300],
                           'source_type':'paper', 'read_depth':'metadata',
                           'coverage':'user_provided_url_only', 'evidence_origin':'current_user_url'}
    for match in _USER_URL.finditer(message):
        url = normalize_arxiv_url(match[0].rstrip('.,;!?:'))
        if url:
            papers.setdefault(url, {'url':url, 'source_type':'paper', 'read_depth':'metadata',
                                    'coverage':'user_provided_url_only', 'evidence_origin':'current_user_url'})
        if len(papers) >= limit:
            break
    return list(papers.values())


def paper_key(url):
    match = re.search(r'arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})(?:v\d+)?', str(url), re.I)
    return 'arxiv:' + match[1] if match else str(url).rstrip('/')


def paper_link_request(message):
    """Use the direct response only for a standalone request for a known link."""
    text = re.sub(r'\s+', ' ', message.strip()).rstrip('？?。！!. ')
    return bool(re.fullmatch(
        r'(?:我说(?:的是)?[，, ]*)?(?:请|麻烦|能不能)?(?:给我|发我|发一下|给一下|提供|我想要|要)? *'
        r'(?:刚才(?:那篇)?|刚刚那篇|上一篇|上篇|这篇|那篇|它|这个|那个)?(?:论文|文章)?的? *'
        r'(?:原文|全文|arxiv|pdf)? *(?:链接|网址|url|link)(?:呢|吗|吧|一下)?'
        r'|(?:please )?(?:send me |give me |show me )?(?:the )?(?:paper (?:link|url)|(?:link|url) (?:to|for) (?:the|this|that|previous) paper)(?: please)?',
        text, re.I))


def named_paper_lookup(message):
    """Extract a named target for an explicit paper lookup, not a research topic."""
    text = lookup_text(message).strip(' 。！？?!')
    before = re.fullmatch(r'(.{3,120}?)\s*(?:lolo)?(?:你|帮我|给我|请)?(?:去)?(?:找|搜|查)(?:一下|下)?(?:关于(?:他|它|该)[的]?)?(?:这篇|那篇)?论文', text, re.I)
    after = re.fullmatch(r'(?:请|帮我|给我)?(?:查找|找|搜|查)(?:一下|下)?\s*[《“]?(.{3,120}?)[》”]?(这篇(?:论文)?|的论文|的原文)', text, re.I)
    if after and after[2]=='的论文' and not re.search(r'[A-Z0-9]',after[1]):
        after = None
    match = before or after
    if not match:
        return ''
    title = match[1].strip(' ，,：:《》“”')
    return title if re.search(r'[A-Za-z]{2}|\d{4}\.\d{4,5}', title) and not re.search(r'相关|关于|几篇|一些', title) else ''


def match_named_paper(title, sources):
    def normalized(text):
        return re.sub(r'[\W_]+', ' ', text.casefold()).strip()
    needle = normalized(title)
    if not needle:
        return None
    identifier = 'arxiv:'+title if re.fullmatch(r'\d{4}\.\d{4,5}', title) else ''
    matches = {}
    for source in sources:
        url = source.get('url') or ''
        title = source.get('title') or ''
        name = normalized(title)
        if not url.startswith('https://') or (source.get('source_type') != 'paper' and not normalize_arxiv_url(url)):
            continue
        short_name = normalized(re.split(r'[:：–—]', title, maxsplit=1)[0])
        if name == needle or short_name == needle or paper_key(url) == identifier:
            matches[paper_key(url)] = source
    return next(iter(matches.values())) if len(matches) == 1 else None


def paper_activity(message, target, named=False):
    """Classify evidence for a paper write separately from the model's tool route."""
    text = message.strip()
    if re.match(r'^(?:我)?(?:这篇|那篇|这个|那个)?(?:也)?不(?:想|打算)(?:再)?(?:读|看|学)', text):
        return 'declined'
    if not target:
        return ''
    if named or re.search(r'(?:这篇|那篇|上一篇|本文).{0,20}(?:机制|方法|讲|读|看|学|实验|结果|局限)', text):
        return 'study'
    if re.search(r'(?:继续讲|再讲|讲解|复习).{0,10}(?:这篇|那篇|上一篇|论文)', text):
        return 'study'
    if re.match(r'^(?:它|这篇|那篇|这里)(?:具体|到底|主要)?(?:是|怎么|如何|为什么|有什么|用了|的)', text):
        return 'study'
    if re.match(r'^(?:我)?(?:已经)?(?:看完|读完|以后再学|接着读|继续读|复习)(?:了|这篇|那篇|这|$)', text):
        return 'study'
    return ''


def notebook_declined(message):
    return bool(re.search(
        r'(?:不要|不必|不用|无需|别|不要再|不想|不需要|先不|不做|不写|不记|不存|禁止).{0,9}(?:笔记|记录|写入|保存|记下|记住|整理)'
        r'|(?:只在聊天里|仅在聊天中|(?:不要|不用|别|无需|不必)(?:再|自动)?记(?:了|吧|[，。！\s]|$))|(?:do not|don.t|no need to) (?:take|save|make) notes', message, re.I))


def study_followup(message, previous, focus):
    """Resolve a learning question only against the immediately preceding answer."""
    if not previous or previous['role'] != 'assistant' or previous['kind'] in ('cancelled','error'):
        return None
    text = message.strip()
    if notebook_declined(text) or re.search(r'换一篇|推荐|找.{0,6}论文|搜|检索|链接|翻译|日程|提醒我|不想读', text):
        return None
    prior = previous['content']
    metadata = json.loads(previous['metadata'] or '{}')
    if not isinstance(metadata, dict):
        return None
    refs = metadata.get('referenced_papers') or []
    # The last concrete paper in a single invitation may differ from the first
    # citation in a long answer. Never pick one from an ambiguous list.
    expansion = len(text) <= 40 and re.fullmatch(
        r'(?:可以|行|好[的啊呀]?|嗯嗯?|那|你|请|帮我|再|就|继续|接着|具体|详细|深入|展开|讲|讲解|解释|说|分析|一下|下|吧|呀|啊|ok|[\s，,。!！~～])+',
        text, re.I)
    if expansion:
        offer = prior.strip().split('\n')[-1]
        invitation = re.search(r'展开|讲讲|讲解|详解|细讲|拆解|精读|详细介绍', offer)
        if not re.search(r'展开|讲|解释|分析|说说|详细|具体', text) and not invitation:
            return None
        if re.search(r'搜|查找|再找|推荐', offer):
            return None
        if invitation:
            offered = mentioned_papers(offer, refs) or mentioned_papers(
                '\n'.join(prior.strip().rsplit('\n\n', 2)[-2:]), refs)
            if len(offered) == 1:
                return _paper_pointer(offered[0])
        return focus if len(refs) <= 1 else None
    if not focus or (len(refs) > 1 and (metadata.get('paper_activity') or {}).get('kind') != 'study'):
        return None
    if re.search(r'这篇|那篇|文中|论文里|上面|刚才|你说的|这里|这个方法|这个机制', text) and re.search(
            r'懂|理解|区别|原理|为什么|怎么|什么|讲|解释|笔记|例子|应用|用处|跟进', text):
        return focus
    if re.match(r'^(?:所以|也就是|那它|那他|换句话说|是不是说)', text) and re.search(
            r'对吧|对吗|是吗|用处|理解|方法|模型|用来|可以用|作用|原理|能用|可以当', text):
        return focus
    # A term in the question must have appeared in the previous explanation.
    if not re.search(r'为什么|怎么|如何|什么|是啥|不懂|不太懂|区别|对比|能否|[?？]|对吧|举例|理解', text):
        return None
    terms = {term.casefold() for term in re.findall(r'[a-zA-Z][a-zA-Z0-9_-]+', text)
             if len(term) >= 3 or term.isupper()}
    if terms.intersection(re.findall(r'[a-z][a-z0-9_-]+', prior.casefold())):
        return focus
    clean = re.sub(r'什么是|有什么|是什么|怎么做|为什么|怎么理解|这个问题', ' ', prior)
    chunks = set(re.findall(r'(?=([\u4e00-\u9fff]{4}))', clean))
    if chunks.intersection(re.findall(r'(?=([\u4e00-\u9fff]{4}))', text)):
        return focus
    return None


def mentioned_papers(text, sources):
    """Identify named/cited papers, never infer a citation from an unused hit."""
    matched = {}
    plain = text.casefold().replace('**', '')
    for source in sources:
        if not isinstance(source, dict):
            continue
        url, title = source.get('url', ''), source.get('title', '')
        if not url or ('arxiv.org/' not in url and source.get('source_type') != 'paper'):
            continue
        name = title.split(':', 1)[0].strip().casefold()
        identifier = paper_key(url)
        positions = [plain.find(url.casefold())]
        if len(name) >= 4 and name in plain and (match := re.search(r'(?<![a-z0-9])' + re.escape(name) + r'(?![a-z0-9])', plain)):
            positions.append(match.start())
        if identifier.startswith('arxiv:') and identifier[6:] in plain:
            match = re.search(r'(?<![\d.])' + re.escape(identifier[6:]) + r'(?!\d)', plain)
            if match:
                positions.append(match.start())
        position = min((offset for offset in positions if offset >= 0), default=-1)
        if position >= 0:
            matched[identifier] = (position, source)
    return [source for _, source in sorted(matched.values(), key=lambda item: item[0])]


def _paper_pointer(source):
    return {key: source[key] for key in ('url', 'title', 'date', 'source_type', 'read_depth', 'record_url', 'message_id')
            if key in source}


def paper_focus(conn, conversation_id, before, after=0, query=''):
    """Reconstruct the paper in focus, ignoring mistaken URL-only follow-ups."""
    if paper_link_request(query):
        # A bare link request has no title to resolve against older search results.
        # Modern replies record their focus explicitly. Fall back for legacy rows.
        rows = conn.execute("""SELECT
            CASE WHEN json_valid(m.metadata) THEN json_type(m.metadata,'$.paper_focus') END AS focus_type,
            CASE WHEN json_valid(m.metadata) THEN json_extract(m.metadata,'$.paper_focus') END AS focus,
            CASE WHEN json_valid(m.metadata) THEN json_array_length(m.metadata,'$.referenced_papers') END AS paper_count,
            (SELECT u.content FROM messages u WHERE u.conversation_id=m.conversation_id
             AND u.role='user' AND u.id>? AND u.id<m.id AND u.kind NOT IN ('superseded','deleted')
             ORDER BY u.id DESC LIMIT 1) AS request
            FROM messages m WHERE m.conversation_id=? AND m.id>? AND m.id<? AND m.role='assistant'
            AND m.kind NOT IN ('error','cancelled','superseded','deleted') ORDER BY m.id DESC LIMIT 16""",
            (after, conversation_id, after, before))
        for row in rows:
            if paper_link_request(row['request'] or ''):
                continue
            if row['focus_type'] not in ('object', 'null'):
                break
            if row['focus_type'] == 'object' and (stored := json.loads(row['focus'])).get('url'):
                return _paper_pointer(stored)
            if (row['paper_count'] or 0) > 1:
                return None
    focus, known, request = None, {}, ''
    for row in conn.execute('SELECT id,role,kind,content,metadata FROM messages WHERE conversation_id=? '
                            'AND id>? AND id<? ORDER BY id', (conversation_id, after, before)):
        if row['role'] == 'user':
            if row['kind'] not in ('superseded', 'deleted'):
                request = row['content']
            continue
        if row['role'] != 'assistant' or row['kind'] in ('error', 'cancelled', 'superseded', 'deleted'):
            continue
        try:
            metadata = json.loads(row['metadata'] or '{}')
        except ValueError:
            continue
        if not isinstance(metadata, dict):
            continue
        for source in metadata.get('source_details', []) + metadata.get('candidates', []):
            if isinstance(source, dict) and source.get('url'):
                known[paper_key(source['url'])] = source
        if paper_link_request(request):
            continue
        explicit = metadata.get('paper_focus')
        if isinstance(explicit, dict) and explicit.get('url'):
            focus = explicit
        elif 'paper_focus' not in metadata:
            matches = mentioned_papers(row['content'], known.values())
            if len(matches) == 1 or (matches and re.search(r'介绍|讲解|这篇|那篇', request)):
                focus = {**matches[0], 'message_id': row['id']}
        if len(metadata.get('referenced_papers') or []) > 1 and not explicit:
            focus = None
    named = mentioned_papers(query, known.values())
    selected = (named[0] if len(named) == 1 else None) if named else focus
    return _paper_pointer(selected) if selected else None


def discovery_request(message, reference_text='', known=()):
    if reference_text or re.search(r'https?://|\d{4}\.\d{4,5}|《|这篇|那篇|之前|刚才|继续|复习', message):
        return False
    request = lookup_text(message)
    if not re.search(r'论文|\bpapers?\b', request, re.I):
        return False
    if not re.search(r'推荐|介绍|找|挑|选|换|\b(?:recommend|suggest|find|introduce)\b', request, re.I):
        return False
    for source in known:
        title = source.get('title', '')
        name = title.split(':', 1)[0].strip()
        if len(name) >= 4 and name.casefold() in message.casefold():
            return False
    return True


def introduced_papers(conn, conversation_id, before, after=0):
    """Use only papers actually named/cited in completed replies, not search hits."""
    known = {}
    for row in conn.execute("SELECT content,metadata FROM messages WHERE conversation_id=? AND role='assistant' "
                            "AND kind NOT IN ('error','cancelled','superseded','deleted') AND id>? AND id<? ORDER BY id",
                            (conversation_id, after, before)):
        try:
            metadata = json.loads(row['metadata'] or '{}')
        except ValueError:
            continue
        if isinstance(metadata, dict):
            for source in mentioned_papers(row['content'], metadata.get('source_details', [])):
                known[paper_key(source['url'])] = {'url': source['url'], 'title': source.get('title', '')}
    return list(known.values())
