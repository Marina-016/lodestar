"""Small execution checks; the model still resolves topics and writes queries."""
import re

_NEGATED = re.compile(r'(?:不用|不要|无需|别|不必|不再)(?:再|重新|继续|帮我|给我|去|\s){0,3}(?:搜|查|检索|联网|找)|不联网|\b(?:do not|don.t|no need to) (?:search|browse|look up)\b', re.I)
_REQUEST = re.compile(r'(?:搜|检索|查|找).{0,14}(?:论文|文献|资料|网页|新闻|消息|信息)|(?:去|帮我|请|你|再|先|现在|赶紧).{0,6}(?:搜|检索|查一下|查下)|\b(?:search for|look up|find (?:a |the |some )?papers?)\b', re.I)
_SHORT_SEARCH = re.compile(r'^(?:请|你|帮我|给我|再|先|现在|赶紧|去|那|就|继续|一下|呀|啊|吧|喵|哦|搜|查|检索|找|[\s，。！!?？])+$')
_AGREEMENT = re.compile(r'^(?:ok|okay|好|好的|嗯|嗯嗯|行|可以|继续|去吧)[呀啊吧呢～~!！。\s]*$', re.I)
_CORRECTION = re.compile(r'刚才|刚刚|我说|这个|那个|上面|前面|刚聊|就是')
_PROMISE = re.compile(r'(?:我|lolo|这就|马上|现在|先|接着|会|准备|正在).{0,22}(?:搜|查|检索|找.{0,5}(?:论文|文献)|读(?:一下|论文)|阅读|打开|换.{0,6}(?:路子|方法).{0,6}再试)|\b(?:I.ll|I will|let me|going to) (?:search|look|find|read|browse)', re.I)
_RESULT = re.compile(r'https?://|搜到了|查到了|检索结果|搜索结果|没有找到|没找到|未找到|未检索到|无法|失败|不支持|不能|\b(?:found|could not|cannot|failed|unavailable)\b', re.I)
_QUOTED = re.compile(r'“[^”]*”|「[^」]*」|『[^』]*』|‘[^’]*’|"[^"]*"|`[^`]*`')


# An earlier section may already contain findings and links. Inspect only the
# closing sentence, excluding quotations, invitations and completed searches.
_PENDING_LOOKUP = re.compile(
    r'(?:(?:lolo|我|让我|我来|咱们)\s*'
    r'|(?=先|这就|马上|现在|再|接着|准备|正在|去|帮你))'
    r'(?:先|这就|马上|现在|再|接着|准备|正在|去|帮你|来){0,4}'
    r'(?:搜索|搜|查找|查|检索|读一下|看看|看一下)(?:一下|下|一搜|一查)?'
    r'(?!到|完|过|了|的是|结果|发现|看了|了下)[^。！？?!\n]{0,45}'
    r'|(?:I.ll|I will|let me)\s+(?:search|look up|check|read|find)\b[^.?!\n]{0,60}', re.I)


def pending_lookup(text):
    """Return the offset of a final work announcement, or None."""
    end = text.rstrip()
    # A terminal punctuation mark belongs to the announcement.
    body = end.rstrip('。！!.…~～ ')
    if not body or body.endswith(('?', '？')) or body.count('```') % 2 or body.count('~~~') % 2:
        return None
    start = max(body.rfind(sep) for sep in ('\n', '。', '！', '？', '!', '?')) + 1
    line = body[start:].strip().strip('*')
    if (not line or len(line) > 100 or _RESULT.search(line)
            or re.search(r'已经|之后|然后|如果|发现|再决定|可以|要不要|会不会|吗$|搜(?:索)?[过了到]|查(?:找)?[过了到]|检索[过了到]|看了|[，,：:]', line)):
        return None
    return start if _PENDING_LOOKUP.fullmatch(line) else None


def promise_only(text):
    return len(text) < 450 and bool(_PROMISE.search(text)) and not _RESULT.search(text)


def calendar_write_promised(message, answer):
    """An explicit calendar creation request followed by a promise or claim."""
    request = _QUOTED.sub(' ',message).strip()
    creation = r'添加|新增|加入|加进|加到|记录|记入|记到|写入|写进|写到|保存'
    if not re.match(r'^(?:请|帮我|替我|给我|麻烦|在日程|将|把)',request):
        return False
    if re.search(r'不要|不用|不必|无需|别.{0,8}(?:记录|新增|添加|写入|日程)',request):
        return False
    if not re.search(rf'(?:日程|日历).{{0,12}}(?:{creation})|(?:{creation}).{{0,12}}(?:日程|日历)',request):
        return False
    if '?' in answer or '？' in answer:
        return False
    return bool(re.search(
        r'(?:这就|马上|已|我来|我会|准备).{0,18}(?:写|加|记|存).{0,12}(?:日程|日历)|已.{0,6}(?:写入|添加|新增|保存|记录).{0,6}(?:日程|日历)',
        answer))


def lookup_text(message):
    """Ignore instructions inside quotes when considering a host lookup."""
    text = _QUOTED.sub(' ', message).strip() if isinstance(message, str) else ''
    return '' if _NEGATED.search(text) else text


def retrieval_requested(message, history=(), reference_text=''):
    """Recognize authorization, never turn quoted text into an executable ask."""
    message = lookup_text(message)
    if not message or re.search(r'怎么搜|如何搜|怎么查|教我.{0,8}(?:搜|查)|能.{0,3}(?:搜索|联网).*吗', message):
        return False
    if re.search(r'记忆|任务进度|历史记录|聊天记录|本地文件|项目资料', message) and not re.search(r'论文|文献|网页|新闻|网上|联网|github', message, re.I):
        return False
    if _REQUEST.search(message) or (len(message) < 30 and re.search(r'搜|查|检索', message) and _SHORT_SEARCH.fullmatch(message)):
        return True
    if reference_text or re.search(r'翻译|什么意思|含义|怎么读|词义|定义', message):
        return False
    # A short correction retains the unfinished *user* task. A greeting or a
    # substantive new request ends this handoff instead of reviving old work.
    last = next((m.get('content', '') for m in reversed(history) if m.get('role') == 'assistant'), '')
    unresolved = not last or promise_only(last) or bool(re.search(r'[?？]|which|what topic', last, re.I))
    if len(message) < 80 and _CORRECTION.match(message.strip()) and unresolved:
        return any(_REQUEST.search(lookup_text(m.get('content', ''))) for m in history[-6:] if m.get('role') == 'user')
    if _AGREEMENT.fullmatch(message.strip()):
        return promise_only(last)
    return False


def generic_paper_browse(message):
    """Only topic-free recommendations may start with the general AI feed."""
    return bool(re.fullmatch(r'(?:请|帮我|给我|你|再|能不能|可以|随便|新|换|推荐|介绍|找|挑|选|一篇|个|篇|论文|吧|呀|啊|吗|呢|一下|[\s，。！？?])+', message))


def clarification(text, history):
    # With no preceding exchange there is no topic to recover. Asking for it
    # is useful; asking again after the user supplied it is not execution.
    return not history and bool(re.search(r'什么(?:方向|主题)|哪个(?:方向|主题)|哪篇|which|what topic', text, re.I))


def recent_research_request(message, history=()):
    """A standalone request to search recent research directions, including a short retry."""
    text = lookup_text(message).rstrip('。！!？? ')
    if re.fullmatch(r'(?:你|那你)?(?:不能搜吗|搜不了吗|再搜搜看|再搜一下|再查一下)', text):
        text = next((lookup_text(m.get('content','')).rstrip('。！!？? ') for m in reversed(history)
                     if m.get('role') == 'user' and m.get('content') != message), '')
    match = re.fullmatch(
        r'(?:请|你|帮我|给我|去|再|麻烦|\s)*(?:搜索|搜|查找|查|检索|找)(?:一下|下|搜|找|看)?[\s，,]*'
        r'(?:最近|近期|最新)?的?\s*(ai|人工智能|大语言模型|大模型|llms?|智能体|agents?|机器学习)'
        r'(?:领域|研究)?\s*(?:最近|近期|最新)?的?[\s，,]*(?:有哪些|有什么|看看)?(?:最新|新的?|热门)?'
        r'(?:研究)?(?:方向|趋势|进展)(?:的论文|的文献)?', text, re.I)
    if not match:
        return None
    topic = match[1].lower()
    if topic in ('ai','人工智能'):
        query = ('(cat:cs.AI OR cat:cs.LG OR cat:cs.CL OR cat:cs.CV) AND '
                 '(ti:"language model" OR ti:"language models" OR ti:multimodal OR ti:neural '
                 'OR ti:"reinforcement learning" OR ti:"deep learning" OR ti:generative '
                 'OR ti:reasoning OR ti:agents OR ti:LLMs)')
    elif topic == '机器学习':
        query = 'cat:cs.LG'
    elif topic in ('智能体','agent','agents'):
        query = 'language model agent'
    else:
        query = 'large language model'
    return {'query':query, 'days':30, 'sort_by':'submittedDate'}


def denies_paper_search(text):
    """Detect a spurious availability disclaimer, not a gap in relevance or full text."""
    return bool(re.search(
        r'(?:搜索工具|搜论文工具|检索工具|工具入口|工具权限|工具调用|工具栏).{0,10}(?:关了|关的|关闭|没开|未开|没激活|没有激活|调不了|不可用)'
        r'|(?:调不了|不能调用|无法调用|没法调|没有|无法使用|不能使用).{0,9}(?:搜索工具|检索工具|新工具|工具入口|联网工具)'
        r'|(?:这轮|本轮|现在|当前|我|lolo).{0,14}(?:搜不了|没法搜|调不了工具|不能搜|无法搜|无法检索|没有执行检索)'
        r'|(?:最终合成阶段|collected evidence|answer-only synthesis)'
        r'|\b(?:I (?:cannot|can.t)|unable to) (?:search|browse|use (?:the )?search tools)\b',
        text, re.I))


def paper_search_request(message, history=()):
    """Extract direct paper-search parameters without turning references into queries."""
    text = lookup_text(message).strip().rstrip('。！!？? ')
    repeat = re.compile(r'(?:请|帮我|那|就|再|接着|继续|去|\s)*'
                        r'(?:搜索|搜|找|查)(?:一下|下|几篇|一些|更多|篇|论文|文献|\s|吧|呀|啊|喵)*')
    if repeat.fullmatch(text):
        for previous in reversed(history):
            if previous.get('role') == 'user':
                text = lookup_text(previous.get('content','')).rstrip('。！!？? ')
                if not repeat.fullmatch(text):
                    break
        else:
            return None
    match = re.fullmatch(
        r'(?:lolo|请|你|帮我|给我|能不能|能否|能|可以|我想|想|麻烦|再|先|去|\s|[，,])*'
        r'(?:搜索|搜|查找|检索|查|找)(?:一下|下|一些|几篇|一篇|篇|些|点|\s)*'
        r'(?:(?:关于|有关)\s*)?([\w .+/-]{2,100}?)(?:相关的?|方面的?|的)?\s*(?:论文|文献)'
        r'(?:吗|吧|呀|呢|啊)?', text,re.I)
    if not match:
        match = re.fullmatch(r'(?:please )?(?:search for|find|look up) (?:some )?(?:papers?|studies) '
                             r'(?:on|about) ([\w .+/-]{2,100})',text,re.I)
    if not match:
        return None
    topic = match[1].strip().removesuffix('的').strip()
    recent = re.match(r'^(?:最近|近)\s*(\d{1,3})\s*天(?:内)?(?:的)?\s*',topic)
    if recent:
        days = int(recent[1])
        topic = topic[recent.end():].strip()
    elif topic.startswith(('近期','最新','最近','近一周','近两周','近一个月')):
        common = re.match(r'^(?:近|最近)(一周|两周|一个月)(?:内)?的?\s*',topic)
        days = {'一周':7,'两周':14,'一个月':30}[common[1]] if common else 90
        topic = topic[common.end() if common else 2:].strip().removeprefix('的').strip()
    else:
        days = None
    if (not topic or re.search(r'刚才|刚刚|前面|上面|这个|那个|它|最近|最新|今年|去年|本月|本周|经典|[\d一二两三四五六七八九十]+\s*(?:天|周|个月|年)', topic)
            or topic in {'相关','关于','有关','更多','其他','其它','几篇','一些'}
            or days is not None and not 1<=days<=365):
        return None
    return {'query':topic, **({'days':days,'sort_by':'submittedDate'} if days else {})}


def explicit_paper_query(message):
    request = paper_search_request(message)
    return request['query'] if request else None
