"""Calculate paper comparisons from aligned values supplied by the model."""
from decimal import Decimal
import re


_COMPARISON = re.compile(r'相比|对比|对照|比较|差异|差距|差多少|消融|versus|\bvs\b|compar\w*|differences?|ablations?', re.I)
_METRIC = re.compile(r'参数量|耗时|延迟|掉分|降幅|得分|分数|准确率|错误率|误差率|百分点|\b(?:parameter count|runtime|latency|inference time|scores?|accuracy|error rates?|percentage points?|reductions?)\b', re.I)
_RETAINED_AMOUNT = (r'(?:约[ \t]*)?(\d{1,3}(?:\.\d{1,6})?)[ \t]*[%％][ \t]*的[ \t]*'
                    r'((?:模型)?参数(?:量)?|(?:推理)?(?:耗时|用时|时间))'
                    r'(?!量|压缩率|减少率|降幅|缩减率)')
_RETAINED_CLAUSE = re.compile(r'(?:使用|用|仅需|只需|保留)[ \t]*' + _RETAINED_AMOUNT
                              + r'(?:[ \t]*(?:以及|和|、)[ \t]*' + _RETAINED_AMOUNT + r')?')
_AMOUNT = re.compile(_RETAINED_AMOUNT)
_CROSS_MODEL_MAXIMUM = re.compile(r'(?:这是)?(?:三者|这三个模型|三个模型)(?:之间)?(?:的)?(?:差距|分差|差异)最大(?:的(?:单项|一项|任务))?')


def has_comparison_evidence(context):
    question = context.get('message', '')
    if not (_COMPARISON.search(question) and _METRIC.search(question)):
        return False
    evidence = [context.get('reference_text', '')]
    evidence.extend(paper.get('content') or paper.get('abstract') or '' for paper in context.get('papers', []))
    return len(re.findall(r'\d+(?:\.\d+)?', '\n'.join(evidence))) >= 4


def compare_measurements(arguments):
    rows, score_drops = [], []
    for item in arguments['measurements']:
        baseline, candidate = (Decimal(str(item[key])) for key in ('baseline', 'candidate'))
        difference = candidate - baseline
        kind = item['kind']
        row = {**item, 'candidate_minus_baseline': format(difference, '.9g')}
        if kind == 'score' and difference < 0:
            score_drops.append((abs(difference), item['metric']))
        if kind in ('quantity', 'duration'):
            if baseline < 0 or candidate < 0:
                raise ValueError('Quantity and duration values must be nonnegative')
            if baseline > 0:
                row['reduction_percent'] = format(-difference * 100 / baseline, '.9g')
                row['relative_to_baseline_percent'] = format(candidate * 100 / baseline, '.9g')
            if kind == 'duration' and baseline > 0 and candidate > 0:
                row['speedup_factor'] = format(baseline / candidate, '.9g')
        rows.append(row)
    largest = max((points for points, _ in score_drops), default=Decimal(0))
    return {'baseline_model': arguments['baseline_model'],
            'candidate_model': arguments['candidate_model'], 'measurements': rows,
            'largest_score_drop': {'points': format(largest, '.9g'),
                                   'metrics': [name for points, name in score_drops if points == largest]}}


def reconcile_measurement_prose(text, events):
    """Keep explicit remaining ratios and ranking claims within the comparison."""
    comparisons = {(result['baseline_model'], result['candidate_model']): result
                   for event in events if event['action'] == 'compare_measurements'
                   and event.get('executed', True) and 'measurements' in (result := event['result'])}
    if not comparisons:
        return text

    def correct_clause(match, line):
        subject = re.split(r'[。；;！？!?]', line[:match.start()])[-1]
        matches = [result for (_, candidate), result in comparisons.items() if candidate in subject]
        if not matches and len(comparisons) == 1:
            matches = list(comparisons.values())
        if len(matches) > 1:
            matches = [result for result in matches if result['baseline_model'] in subject]
        if len(matches) != 1:
            return match[0]
        rows = matches[0]['measurements']
        return _AMOUNT.sub(lambda amount: correct_amount(amount, rows), match[0])

    def correct_amount(match, rows):
        number, metric = match.groups()
        kind = 'quantity' if '参数' in metric else 'duration'
        relevant = [row for row in rows if row['kind'] == kind and 'relative_to_baseline_percent' in row]
        if len(relevant) != 1:
            return match[0]
        value = Decimal(number)
        precision = Decimal(1).scaleb(value.as_tuple().exponent)
        reduction = Decimal(relevant[0]['reduction_percent'])
        remaining = Decimal(relevant[0]['relative_to_baseline_percent'])
        if 0 < reduction < 100 and value == reduction.quantize(precision):
            start, end = match.span(1)
            offset = match.start()
            return f'{match[0][:start-offset]}{remaining.quantize(precision):f}{match[0][end-offset:]}'
        return match[0]

    lines = []
    fence = ''
    for line in text.splitlines(keepends=True):
        block = line.lstrip()
        if block.startswith(('```', '~~~')):
            if not fence or block.startswith(fence):
                fence = '' if fence else block[:3]
        elif not fence and not block.startswith(('>', '|', '“', '「')):
            line = _RETAINED_CLAUSE.sub(lambda clause: correct_clause(clause, line), line)
            ranked = [result for result in comparisons.values() if _reports_maximum(line, result)] if _CROSS_MODEL_MAXIMUM.search(line) else []
            if len(ranked) == 1:
                baseline, candidate = (ranked[0][key] for key in ('baseline_model', 'candidate_model'))
                line = _CROSS_MODEL_MAXIMUM.sub(
                    lambda _: f'这是所列任务中 {candidate} 相比 {baseline} 掉分最多的一项', line)
        lines.append(line)
    return ''.join(lines)


def _reports_maximum(line, comparison):
    largest = comparison['largest_score_drop']
    return any(name in line for name in largest['metrics']) and bool(
        re.search(r'(?<![\d.])' + re.escape(largest['points']) + r'(?![\d.])', line))


_LABEL = {'type': 'string', 'minLength': 1, 'maxLength': 80}
_VALUE = {'type': 'number', 'minimum': -1e15, 'maximum': 1e15}
TOOL = {
    'description': 'Calculate experiment comparisons locally before writing a summary. Use one baseline/candidate pair, '
                   'the same units, and all task scores in the comparison scope. Use score for individual task points, '
                   'aggregate for averages or overall scores, percentage for rates on a 0–100 scale, quantity for counts, '
                   'duration for elapsed time. Returns signed differences, largest supplied task score drop, reductions, '
                   'remaining percentages and duration speedup. Copy values from evidence.',
    'input_schema': {'type': 'object', 'additionalProperties': False,
                     'required': ['baseline_model', 'candidate_model', 'measurements'], 'properties': {
        'baseline_model': _LABEL,
        'candidate_model': _LABEL,
        'measurements': {'type': 'array', 'minItems': 1, 'maxItems': 24, 'items': {
            'type': 'object', 'additionalProperties': False,
            'required': ['metric', 'kind', 'baseline', 'candidate'], 'properties': {
                'metric': _LABEL, 'kind': {'type': 'string', 'enum': ['score', 'aggregate', 'percentage', 'quantity', 'duration']},
                'baseline': _VALUE, 'candidate': _VALUE}}}}},
    'handler': compare_measurements,
}
