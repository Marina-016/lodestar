"""Review a grounded patch in the live conversation, then measure the same check twice."""
from __future__ import annotations

import difflib
import json
import math
import re
import threading
import time
import uuid

from lodestar.web import local_commands as commands, local_files as files


def text(limit, description=''):
    return {'type': 'string', 'minLength': 1, 'maxLength': limit, 'description': description}


def definition(define, handler):
    return define(
        'Apply a technique or optimize existing project code. First read the implementation and tests. '
        'Provide precise, disjoint edits to ONE file against that read. Host shows the actual diff, '
        'waits for approval and writes only that version. Prefer a repeatable project check or benchmark '
        'when available: separate approvals before and after. Do not bypass rejection with direct tools. '
        'A successful write is not proof of improvement.',
        {'path': text(1000), 'base_digest': text(64, 'Optional, defaults to the latest read_file digest for this path in this turn'),
         'edits': {'type': 'array', 'minItems': 1, 'maxItems': 12, 'items': {
             'type': 'object', 'additionalProperties': False, 'required': ['old_text', 'new_text'],
             'properties': {'old_text': text(12000, 'Unique literal in the original read'),
                            'new_text': {'type': 'string', 'maxLength': 12000}}}},
         'reason': text(600, 'In the user’s language: evidence, bottleneck, change and trade-off. Distinguish hypotheses.'),
         'check': text(400, 'Acceptance criteria, invariants and regression risks, in the user’s language'),
         'quote': text(300, 'Optional exact supporting excerpt from current reference_text, never invent a citation'),
         'check_command': text(1500, 'Optional repeatable local test or benchmark from project root. '
                               'No installation, writes or network. Last stdout line may be a flat JSON object of numeric metrics.')},
        handler, ['path', 'edits', 'reason', 'check'])


def normalized(value):
    return value.replace('\r\n', '\n')


def candidate(root, args, reads):
    path = files.relative(args['path'])
    file = files.target(root, path)
    if not files.text_file(file):
        raise ValueError('只能优化已读取的文本代码')
    raw = files.read_bytes(file)
    digest = files.digest(raw)
    if digest != args['base_digest']:
        raise ValueError('代码版本已变化，请重新读取')
    before = files.decode(raw)
    supplied = json.dumps(args, ensure_ascii=False)
    if commands.redact(before) != before or commands.redact(supplied) != supplied:
        raise ValueError('检测到凭据片段，已停止生成改动')
    chunks = reads.get((path, digest), ())
    spans = []
    for edit in args['edits']:
        old = normalized(edit['old_text'])
        if not old.strip() or not any(old in chunk for chunk in chunks):
            raise ValueError('请先用 read_file 读取要替换的完整片段')
        # Match against the original version only, avoiding chained replacements.
        newline = '\r\n' if '\r\n' in before else '\n'
        literal = old.replace('\n', newline)
        start = before.find(literal)
        if start < 0 or before.find(literal, start + 1) != -1:
            raise ValueError('原文片段无法唯一定位，请补足上下文')
        spans.append((start, start + len(literal), normalized(edit['new_text']).replace('\n', newline)))
    after, boundary = before, len(before)
    for start, end, replacement in sorted(spans, reverse=True):
        if end > boundary:
            raise ValueError('多处替换范围重叠，请合并后重试')
        after, boundary = after[:start] + replacement + after[end:], start
    if not after.strip() or before == after or '\0' in after or len(after.encode()) + (3 if raw.startswith(b'\xef\xbb\xbf') else 0) > files.MAX_TEXT:
        raise ValueError('改动为空、无变化或文件过大')
    if commands.redact(after) != after:
        raise ValueError('候选内容包含凭据片段')
    if re.search(r'[\u202a-\u202e\u2066-\u2069]', after):
        raise ValueError('代码中存在双向文本控制字符，请先人工核对')
    syntax = ''
    try:
        if file.suffix.lower() in ('.py', '.pyi'):
            compile(after, path, 'exec', dont_inherit=True)
            syntax = 'Python 编译检查通过'
        elif file.suffix.lower() == '.json':
            json.loads(after)
            syntax = 'JSON 解析通过'
    except (SyntaxError, ValueError, RecursionError) as error:
        raise ValueError(f'候选代码解析失败，第 {getattr(error, "lineno", "?")} 行，请修正后再提交') from None
    diff = ''.join(line if line.endswith('\n') else line + '\n\\ 文件末尾无换行\n'
                   for line in difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                                    fromfile=path, tofile=path))
    if len(diff) > 48000 or diff.count('\n') > 1200:
        raise ValueError('差异过长，请拆成可独立审阅的小改动')
    return after, diff, syntax


def metrics(before, after):
    """Only compare numeric keys from two successful, complete command outputs."""
    def parse(run):
        if not run or run['status'] != 'completed' or run['exit_code'] != 0 or run['truncated']:
            return {}
        try:
            data = json.loads(run['output'].strip().splitlines()[-1])
        except (IndexError, ValueError, RecursionError):
            return {}
        if not isinstance(data, dict):
            return {}
        return {k: v for k, v in data.items() if re.fullmatch(r'[\w.%/-]{1,48}', k)
                and type(v) in (float, int) and abs(v) <= 2**53 - 1 and math.isfinite(v)}
    left, right = parse(before), parse(after)
    return [{'name': k, 'before': v, 'after': right[k]} for k, v in left.items() if k in right][:12]


def live(ws, item_id, run_id, work):
    running = ws.conn.execute("SELECT 1 FROM web_runs WHERE item_id=? AND id=? AND status='running'",
                              (item_id, run_id)).fetchone()
    if not running or files.require(ws, item_id, write=True) != work:
        raise ValueError('任务已停止或目录权限发生变化')


def decide(app, ws, item_id, review_id, approve):
    # Called under the same lock as review registration and removal.
    review = app.code_reviews.get(item_id)
    if not review or review['view']['id'] != review_id or review['signal'].is_set() or type(approve) is not bool:
        raise ValueError('改动已处理或过期，请刷新对话')
    if approve:
        live(ws, item_id, review['run'], review['work'])
    review['approved'] = approve
    review['signal'].set()
    return {'accepted': True}


def optimize(app, item_id, run_id, args, reads, reference, check_cancel, progress, blocked, stop_writes,
             approval_timeout=300):
    check_cancel()
    quote = args.get('quote', '')
    if quote and (not quote.strip() or normalized(quote) not in normalized(reference)):
        raise ValueError('引用与这轮参考文本不符，请逐字核对，或省略引用并标明推测')
    command = args.get('check_command')
    if command and blocked:
        raise ValueError('本轮不允许运行命令，请省略命令并标注未实测')
    with app.lock, app.workspace() as ws:
        work = files.require(ws, item_id, write=True)
        live(ws, item_id, run_id, work)
    path = files.relative(args['path'])
    if 'base_digest' not in args:
        latest = next((digest for name, digest in reversed(reads) if name == path), None)
        if not latest:
            raise ValueError('请先用 read_file 读取当前文件')
        args = {**args, 'base_digest': latest}
    after, diff, syntax = candidate(work['root'], args, reads)
    review = {'view': {'id': uuid.uuid4().hex, 'path': path, 'root': work['root'],
                       'reason': args['reason'], 'check': args['check'], 'syntax': syntax,
                       'quote': quote, 'diff': diff, 'command': command},
              'run': run_id, 'work': work, 'signal': threading.Event(), 'approved': False}
    with app.lock:
        if item_id in app.code_reviews:
            raise ValueError('请先处理上一份差异')
        app.code_reviews[item_id] = review
    try:
        if progress:
            progress('await_code_review')
        deadline = time.monotonic() + approval_timeout
        while not review['signal'].wait(.15):
            check_cancel()
            if time.monotonic() >= deadline:
                stop_writes()
                return {'status': 'expired', 'applied': False}
        if not review['approved']:
            stop_writes()
            return {'status': 'rejected', 'applied': False}
    finally:
        with app.lock:
            app.code_reviews.pop(item_id, None)

    def run_check(phase):
        return commands.request(app, item_id, run_id, {'command': command, 'repeat': True,
            'purpose': phase + ' · ' + args['check'][:260]}, check_cancel, progress)

    def brief(run):
        return {k: run[k] for k in ('id', 'status', 'exit_code', 'truncated')} | {'output_tail': run['output'][-1800:]}

    baseline = run_check('改动前的基线') if command else None
    if baseline and baseline['status'] != 'completed':
        stop_writes()
        return {'status': 'baseline_incomplete', 'applied': False, 'baseline': brief(baseline)}
    with app.lock, app.workspace() as ws, ws.conn:
        check_cancel()
        live(ws, item_id, run_id, work)
        result = files.write(ws, item_id, path, after, base_digest=args['base_digest'], run_id=run_id)
        app.record_action(ws, run_id, {'action': 'local_file', 'operation': 'modify',
                                      'id': result['id'], 'path': path})
    check_cancel()
    trial = run_check('改动后的验证') if command else None
    status, observed = 'unchecked', []
    if trial:
        status = 'completed' if trial['status'] == 'completed' and trial['exit_code'] == 0 else trial['status']
        if status in ('rejected', 'cancelled', 'expired'):
            stop_writes()
        try:
            current = files.read_bytes(files.target(work['root'], path))
            if files.digest(current) != result['digest']:
                status = 'changed'
        except (OSError, ValueError):
            status = 'changed'
        if status == 'completed':
            observed = metrics(baseline, trial)
    receipt = {'action': 'optimization', 'id': result['id'], 'path': path,
               'status': status, 'metrics': observed, 'syntax': syntax,
               'baseline_id': baseline['id'] if baseline else None, 'trial_id': trial['id'] if trial else None}
    with app.lock, app.workspace() as ws, ws.conn:
        app.record_action(ws, run_id, receipt)
    return {**receipt, 'applied': True, 'digest': result['digest'],
            'baseline': brief(baseline) if baseline else None, 'trial': brief(trial) if trial else None,
            'note': 'Only observed values. No improvement or accuracy claim without comparable measurements.'}
