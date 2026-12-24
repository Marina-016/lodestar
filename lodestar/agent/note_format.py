"""Compile structured note fields into editable Markdown before storing a note."""
from collections import Counter, defaultdict
import re


NOTE_FORMAT = """笔记正文只写一句关键结论和必要的限制、公式，不重复标题或图表。每条笔记同时填写 table 和 flowchart，二者可以同时非空，即使来源只有纯文字。程序会用同一份分支数据生成正文中的判断规则和流程图，不要在正文和表格中另写一遍分支条件。
- 有两种以上方法或条件对照时，table 为 Markdown 表格的二维字符串数组，首行表头，每行等宽。无对照填 []。
- 有分支或至少三个连续步骤时，flowchart 为对象 {"steps":["第一步","第二步"],"decision":"判断依据","branches":[["条件一","操作甲"],["条件二","操作乙","后续动作"]]}。steps 是按执行顺序排列的公共步骤，最后一步接判断节点。每条分支数组第一项逐字摘取来源中的条件，保留等号，其余项依次写这条路径的实际步骤，直到输出。节点用简短名称，不要写箭头或 Mermaid 源码。纯顺序流程仅填 steps。没有流程填 null。
- 严格保留来源的条件、数字和不确定性，不添加无依据的步骤或效果，不照搬示例。
"""

# Compare strict and inclusive forms only at the same bound and direction.
_OPERATORS = {
    '≥': ('≥','>=','大于等于','大于或等于','不低于','不少于','至少','达到'),
    '≤': ('≤','<=','小于等于','小于或等于','不高于','不超过','至多'),
    '>': ('>','＞','大于','高于','超过'),
    '<': ('<','＜','小于','低于','不足','未达到'),
}
_SYMBOL = {word: op for op, words in _OPERATORS.items() for word in words}
_BOUND = re.compile(r'(?<![不未])('+'|'.join(map(re.escape, _SYMBOL))+
                    r')[ \t]*(阈值|门限|[0-9]+(?:\.[0-9]+)?[%％]?)')
_DIRECTION = {'≥':'>', '≤':'<', '>':'>', '<':'<'}


def _align_conditions(source):
    """Return a local normalizer. Never infer a missing opposite branch."""
    bounds=defaultdict(set)
    for word, target in _BOUND.findall(source):
        op=_SYMBOL[word]
        bounds[(_DIRECTION[op],target)].add(op)

    def replace(match):
        word,target=match.groups()
        op=_SYMBOL[word]
        options=bounds.get((_DIRECTION[op],target),set())
        if len(options)!=1 or op in options:
            return match[0]
        actual=next(iter(options))
        if word[0].isascii() or word in '≥≤＞＜':
            return actual+target
        return {'≥':'不低于','≤':'不高于','>':'高于','<':'低于'}[actual]+target

    return lambda text: _BOUND.sub(replace,text)


def _comparisons(text):
    return frozenset((_SYMBOL[word],target) for word,target in _BOUND.findall(text))


def _valid(value):
    return isinstance(value,str) and len(value)<=120 and not any(c in value for c in '\r\n')


def _table(rows,align):
    if not isinstance(rows,list) or not 2<=len(rows)<=12 or not isinstance(rows[0],list):
        return ''
    width=len(rows[0])
    if not 2<=width<=6 or not all(isinstance(row,list) and len(row)==width
                                  and all(map(_valid,row)) for row in rows):
        return ''
    if not all(cell.strip() for cell in rows[0]):
        return ''
    def render(row):
        return '| '+' | '.join(align(cell.strip()).replace('\\','\\\\').replace('|','\\|') for cell in row)+' |'
    return '\n'.join([render(rows[0]),render(['---']*width),*map(render,rows[1:])])


def _path(values,minimum):
    return (isinstance(values,list) and minimum<=len(values)<=16
            and all(_valid(value) and value.strip() for value in values))


def _ordered_flow(flow,align):
    """Use positions as identity. Repeated action labels need distinct nodes."""
    steps=flow.get('steps',[])
    decision=flow.get('decision','')
    branches=flow.get('branches',[])
    if not _path(steps,0) or not isinstance(branches,list):
        return None
    if branches:
        if (not _valid(decision) or not decision.strip() or not 2<=len(branches)<=6
                or not all(_path(path,2) for path in branches)):
            return None
    elif len(steps)<2 or decision:
        return None

    labels=[align(step.strip()) for step in steps]
    if branches:
        question=align(decision.strip())
        # Models sometimes include the question as both the final step and
        # the decision. Keep a single diamond, without merging repeated actions.
        if labels:
            last=labels[-1]
            subject=last.removeprefix('判断')
            if last==question or ('是否' in subject and len(subject)>=6 and question.endswith(subject)):
                labels.pop()
        labels.append(question)
    edges=[(i,'',i+1) for i in range(len(labels)-1)]
    fork=len(labels)-1
    rules=[]
    conditions=set()
    for path in branches:
        condition=align(path[0].strip())
        key=_comparisons(condition) or condition
        if key in conditions:
            return None
        conditions.add(key)
        actions=[align(step.strip()) for step in path[1:]]
        rules.append('- **'+condition+'**，'+' → '.join(actions))
        parent=fork
        for i,action in enumerate(actions):
            edges.append((parent,condition if i==0 else '',len(labels)))
            parent=len(labels)
            labels.append(action)
    return labels,edges,rules


def _edge_flow(rows,align):
    """Accept older edge replies only when one start can reach every node."""
    if not 1<=len(rows)<=15:
        return None
    ids={}
    edges=[]
    for row in rows:
        if not isinstance(row,list) or len(row)!=3 or not all(map(_valid,row)):
            return None
        start,condition,end=(align(value.strip()) for value in row)
        if not start or not end:
            return None
        edges.append((ids.setdefault(start,len(ids)),condition,ids.setdefault(end,len(ids))))
    seen=set(ids.values())-{end for _,_,end in edges}
    if len(seen)!=1:
        return None
    for _ in ids:
        seen.update(end for start,_,end in edges if start in seen)
    if len(seen)!=len(ids):
        return None
    return list(ids),edges,[]


_SYMBOLS=str.maketrans('"&<>|`#%', '＂＆＜＞｜｀＃％')


def _diagram(flow):
    labels,edges,_=flow
    if len(edges)>15:
        return ''
    def label(text):
        return text.replace('>=','≥').replace('<=','≤').translate(_SYMBOLS)
    starts=Counter(start for start,_,_ in edges)
    lines=['```mermaid','flowchart TD']
    for i,name in enumerate(labels):
        shape='{"%s"}' if starts[i]>1 else '["%s"]'
        lines.append(f'  N{i}'+shape%label(name))
    for start,condition,end in edges:
        branch=f'|"{label(condition)}"|' if condition else ''
        lines.append(f'  N{start} -->{branch} N{end}')
    return '\n'.join([*lines,'```'])


def formatted_note(note, field='summary', limit=1200, *, source=''):
    text=note.get(field)
    if not isinstance(text,str) or not text.strip() or len(text)>limit:
        return text
    flow=note.get('flowchart')
    if not flow and not note.get('table'):
        return text
    align=_align_conditions(source)
    table='' if re.search(r'(?m)^ *\|',text) else _table(note.get('table'),align)
    graph=None
    if '```mermaid' not in text.lower():
        if isinstance(flow,dict):
            graph=_ordered_flow(flow,align)
        elif isinstance(flow,list):
            graph=_edge_flow(flow,align)
    if not table and not graph:
        return text
    text=align(text)
    diagram=_diagram(graph) if graph else ''
    rules='\n'.join(graph[2]) if graph else ''
    if rules:
        # If prose already spells out both conditions, avoid repeating them
        # below the diagram. Otherwise render the exact same paths as bullets.
        described=_comparisons(text)
        if all(condition in text or (checks:=_comparisons(condition)) and checks<=described
               for _,condition,_ in graph[1] if condition):
            rules=''
    parts=[text]
    remaining=limit-len(text)
    for block in (table,diagram):
        if block and len(block)+2<=remaining:
            parts.append(block)
            remaining-=len(block)+2
    if rules and len(rules)+2<=remaining:
        parts.insert(1,rules)
    return '\n\n'.join(parts)
