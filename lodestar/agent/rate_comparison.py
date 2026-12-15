"""Compare percentage-valued experiments within each evaluation setting."""
from decimal import Decimal
from itertools import combinations
import re


RATE_TOOL = 'compare_rate_groups'
_RATE_REQUEST = re.compile(r'错误率|误差率|错误百分率|百分点|准确率|错误比例|error rates?|accuracy|percentage points?', re.I)
_REF = re.compile(r'\[\[rate:(\d{1,2})(?::(\d{1,2}):(\d{1,2})(:r)?)?\]\]')
_UNCHECKED = re.compile(r'\d+(?:\.\d+)?\s*(?:[%％]|个百分点|个点|\b(?:pp|pt)\b)|^\s*\|'
                        r'|(?:top[- ]?[15]|准确率|错误率).{0,24}\d+\.\d+', re.M | re.I)
_VERDICT = re.compile(r'更(?:低|高|好|差)|优于|劣于|超过|领先|落后|不如|升高|升了|下降|降了|减(?:少|低)|增(?:加|长)|升至|降至|反超|胜出|胜过|更优|均优|有优势|(?:两项|各项).{0,8}都', re.I)
_PERCENT_SUFFIX = re.compile(r'\s*[(（]\s*[%％]\s*[)）]\s*$')
_PLACEHOLDER = re.compile(r'^(?:name|model|label|unnamed|unknown|模型|方案|名称|未知|—|-)$', re.I)
_AXIS_RANGE = re.compile(r'(?:从|由|\bfrom)\s*(\d{1,5})(?!\d)[^，。；\n]{0,18}?(?:到|至|→|\bto\b)\s*(\d{1,5})(?!\d)', re.I)
_COHORT_SUFFIX = re.compile(r'\s*[（(](?:\d+\s*层\s*)?(?:深度对照|层数对照|捷径消融|外部模型对照|残差对照)[^（）()\n]*[）)]\s*$')
_PROTOCOL_LABEL = re.compile(r'crop|数据集|训练集|测试集|分辨率|单尺度|多尺度|单模型|集成|协议|口径', re.I)
_DEPTH_SUFFIX = re.compile(r'\s+(?:\d{1,4}\s*(?:层|[- ]?layers?)|(?:层|layers?)\s*\d{1,4})\s*$', re.I)

EXTRACT_RATES = (
    '\n本题要核对的是百分率。只调用一次 compare_rate_groups。把本题涉及的每种评测设置分别录入，'
    '同样的验证集和测试方式只建一组，组名写评测口径。同组里放深度、消融和外部基线的全部模型行，不要按每个比较对象拆组。'
    '切换测试方式才另开一组。setting 只写数据集及评测方式，层数和架构写在模型行。重复出现的同一模型与设置合在一行。'
    '每行填写资料里的完整模型或方案名和百分率原值，缺失填空串。focus 填用户关心的全部组内比较，每对用从 1 开始的行号 [基线, 对照]。'
    '同层加组件、同构加深、逐项消融和外部模型是不同的比较。只抄原值，本机会计算同组的每对结果。')

RATE_OUTPUT = (
    '\n回答排版由你选择。所有涉及这批实验的数值、提升或退步、以及多指标胜负都必须用本机返回的引用表达。'
    '直接写 [[rate:1:2:3]]，它会替换为第 1 组第 2 行作基线、第 3 行作对照的完整比较句，涵盖每个共同指标和实际升降。'
    '需要相对变化时用 [[rate:1:2:3:r]]。想用表格时另起一行写 [[rate:1]]。实际组号及行号见工具结果。'
    '覆盖工具记录的 focus 比较。引用已经带上比较对象、指标及方向，前后不要自行写百分数或添加优劣判断。'
    '其它文字可解释对照控制了什么、结果能适用到哪里，或为什么应把不同测试设置分开。')


def wants_rate_groups(question):
    return bool(_RATE_REQUEST.search(question))


def include_requested_axes(report, question):
    """Include matched variants when the request names both axis values."""
    for start, end in _AXIS_RANGE.findall(question):
        from_value, to_value = (re.compile(r'(?<!\d)' + value + r'(?!\d)(?:[ -]*(?:层|layers?))?', re.I)
                                for value in (start, end))
        for group in report['rate_groups']:
            targets = {_row_key(to_value.sub('', row['name'], count=1)): index for index, row in enumerate(group['rows'], 1)
                       if to_value.search(row['name'])}
            for index, row in enumerate(group['rows'], 1):
                if not from_value.search(row['name']):
                    continue
                match = targets.get(_row_key(from_value.sub('', row['name'], count=1)))
                pair = (index, match)
                if match and ':'.join(map(str, sorted(pair))) in group['deltas_pp'] and pair not in group['focus']:
                    group['focus'].append(pair)


def rate_output_policy(report):
    markers = [f'[[rate:{group}:{baseline}:{candidate}]]'
               for group, entry in enumerate(report['rate_groups'], 1) for baseline, candidate in entry['focus']]
    return (RATE_OUTPUT + '\n必核对的引用为：' + ' '.join(markers)
            + '。在相关小节直接写出这些字面引用。可将任一引用加 :r 以显示相对变化。'
            '例如 `加深的结果如下。\n\n- [[rate:1:2:3:r]]。`，保留引用本身，宿主会替换成自然语言。')


def _percent(raw):
    raw = raw.strip().removesuffix('%').removesuffix('％').strip()
    if raw in ('', '—', '–', '-'):
        return None
    if re.fullmatch(r'\d{1,3}(?:\.\d{1,8})?', raw) and Decimal(raw) <= 100:
        return raw
    raise ValueError('Rate values must be 0–100, or blank for missing data')


def _row_key(text):
    return re.sub(r'[^\w]|_', '', re.sub(r'网络$|模型$', '', text.casefold()))


def _merge_named_cohorts(groups):
    merged = {}
    for group in groups:
        setting = group['setting']
        suffix = _COHORT_SUFFIX.search(setting)
        if suffix and not _PROTOCOL_LABEL.search(suffix[0]):
            setting = setting[:suffix.start()].strip()
        depth = _DEPTH_SUFFIX.search(setting)
        if depth and _PROTOCOL_LABEL.search(setting[:depth.start()]):
            setting = setting[:depth.start()].strip()
        key = re.sub(r'[\s-]+', '', setting).casefold()
        protocol = merged.setdefault(key, {'setting': setting, 'metrics': {}, 'rows': {}, 'focus': []})
        metrics = [_PERCENT_SUFFIX.sub('', metric) for metric in group['metrics']]
        keys = [_row_key(metric) for metric in metrics]
        if any(not key for key in keys) or len(set(keys)) != len(keys):
            raise ValueError('Use distinct metric names')
        protocol['metrics'].update(zip(keys, metrics))
        names = []
        for row in group['rows']:
            name = row['name'].strip()
            model = _row_key(name)
            if not model or _PLACEHOLDER.fullmatch(name) or model in names:
                raise ValueError('Each row needs a distinct model label from the evidence')
            if len(row['values']) != len(metrics):
                raise ValueError('Every row must align with all metric columns')
            names.append(model)
            cells = protocol['rows'].setdefault(model, {'name': name, 'values': {}})['values']
            for metric, raw in zip(keys, row['values']):
                value = _percent(raw)
                if value is not None and metric in cells and Decimal(cells[metric]) != Decimal(value):
                    raise ValueError('The same model and metric have conflicting values within an evaluation setting')
                if value is not None:
                    cells[metric] = value
        if any(len(pair) != 2 or not all(1 <= index <= len(names) for index in pair) for pair in group['focus']):
            raise ValueError('A focus comparison refers to an unknown row')
        protocol['focus'].extend((names[baseline-1], names[candidate-1]) for baseline, candidate in group['focus'])
    for protocol in merged.values():
        indexes = {model: index for index, model in enumerate(protocol['rows'], 1)}
        yield {'setting': protocol['setting'], 'metrics': list(protocol['metrics'].values()),
               'rows': [{'name': row['name'], 'values': [row['values'].get(metric) for metric in protocol['metrics']]}
                        for row in protocol['rows'].values()],
               'focus': [(indexes[baseline], indexes[candidate]) for baseline, candidate in protocol['focus']]}


def compare_rate_groups(arguments):
    protocols = list(_merge_named_cohorts(arguments['groups']))
    if sum(len(g['rows']) * (len(g['rows']) - 1) // 2 for g in protocols) > 200:
        raise ValueError('Too many pairwise comparisons in one report')
    groups = []
    for group in protocols:
        rows = group['rows']
        pairs = {}
        for baseline, candidate in combinations(range(len(rows)), 2):
            differences = [None if a is None or b is None else str(Decimal(b) - Decimal(a))
                           for a, b in zip(rows[baseline]['values'], rows[candidate]['values'])]
            if any(difference is not None for difference in differences):
                pairs[f'{baseline+1}:{candidate+1}'] = differences
        focus = list(dict.fromkeys(tuple(pair) for pair in group['focus']))
        if not pairs or any(len(pair) != 2 or ':'.join(map(str, sorted(pair))) not in pairs for pair in focus):
            raise ValueError('Focus comparisons must use two valid rows with shared measurements')
        groups.append({**group, 'focus': focus, 'deltas_pp': pairs})
    return {'rate_groups': groups}


def _label(text):
    return ' '.join(text.split()).replace('\\', '\\\\').replace('|', '\\|')


def _table(group):
    headers = ['模型或设置', *(f'{_label(metric)}（%）' for metric in group['metrics'])]
    lines = [headers, ['---'] * len(headers)]
    lines.extend([_label(row['name']), *(value if value is not None else '—' for value in row['values'])]
                 for row in group['rows'])
    return '\n'.join('| ' + ' | '.join(row) + ' |' for row in lines)


def _comparison(group, baseline, candidate, relative):
    lo, hi = sorted((baseline, candidate))
    values = group['deltas_pp'][f'{lo}:{hi}']
    start, end = (group['rows'][index-1] for index in (baseline, candidate))
    clauses = []
    for index, (metric, value) in enumerate(zip(group['metrics'], values)):
        if value is None:
            continue
        change = Decimal(value) * (1 if baseline == lo else -1)
        before, after = start['values'][index], end['values'][index]
        verb = '上升' if change > 0 else '下降' if change < 0 else '持平'
        clause = f'{_label(metric)} {before}% → {after}%，{verb}'
        if change:
            clause += f' {abs(change):f} 个百分点'
            if relative and Decimal(before):
                amount = abs(change) / Decimal(before) * 100
                clause += f'（相对{verb}约 {amount:.2f}%）'
        clauses.append(clause)
    return f'{_label(end["name"])} 相比 {_label(start["name"])}，' + '；'.join(clauses)


def render_rate_answer(draft, report):
    groups = report['rate_groups']
    seen = set()
    names = {row['name'] for group in groups for row in group['rows'] if len(row['name']) >= 2}
    filtered = []
    for line in draft.splitlines():
        raw = _REF.sub('', line)
        if (_UNCHECKED.search(raw) or ('都' in raw and re.search(r'两项|三项|各项', raw) and _VERDICT.search(raw))
                or (any(name in raw for name in names) and _VERDICT.search(raw))):
            refs = [ref[0] for ref in _REF.finditer(line)]
            if refs:
                filtered.extend(f'- {ref}' if ref.count(':') >= 3 else ref for ref in dict.fromkeys(refs))
        else:
            filtered.append(line)

    def resolve(match):
        number, baseline, candidate, relative = match.groups()
        group_index = int(number)
        if not 1 <= group_index <= len(groups):
            raise ValueError('Unknown evaluation setting')
        group = groups[group_index-1]
        if baseline is None:
            return f'\n{_label(group["setting"])}\n\n{_table(group)}\n'
        pair = int(baseline), int(candidate)
        seen.add((group_index, *sorted(pair)))
        return _comparison(group, *pair, relative)

    try:
        rendered = _REF.sub(resolve, '\n'.join(filtered)).strip()
    except (IndexError, KeyError, ValueError):
        return None
    wanted = {(index, *sorted(pair)) for index, group in enumerate(groups, 1) for pair in group['focus']}
    return rendered if seen and wanted <= seen and '[[rate:' not in rendered else None


def rate_fallback(report):
    blocks = ['以下按各自的评测设置列出原值和组内差值。']
    for group in report['rate_groups']:
        blocks.extend((f'## {_label(group["setting"])}', _table(group)))
        blocks.extend(f'- {_comparison(group, *pair, relative=True)}。' for pair in group['focus'])
    return '\n\n'.join(blocks)


def _list(items, minimum, maximum):
    return {'type': 'array', 'items': items, 'minItems': minimum, 'maxItems': maximum}


def _object(**properties):
    return {'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False}


_TEXT = {'type': 'string', 'minLength': 1, 'maxLength': 120}
TOOL = {
    'description': 'Compute absolute percentage-point differences for all pairs of rows sharing each evaluation setting. '
                   'Use one group per protocol, percentages from the evidence, and blank strings for missing metrics. '
                   'Focus includes every pair the question asks to compare, using 1-based row indices.',
    'input_schema': _object(groups=_list(_object(
        setting=_TEXT, metrics=_list(_TEXT, 1, 5),
        rows=_list(_object(name=_TEXT, values=_list({'type': 'string', 'maxLength': 16}, 1, 5)), 2, 16),
        focus=_list(_list({'type': 'integer', 'minimum': 1, 'maximum': 16}, 2, 2), 1, 24)), 1, 10)),
    'handler': compare_rate_groups,
}
