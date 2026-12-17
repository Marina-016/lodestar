"""Deterministic project profile and evidence pairs. No network or inference."""
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import PurePosixPath
import re

from lodestar.web import memory, project_files, study_reader
from lodestar.memory import papers

SCHEMA = """
CREATE TABLE IF NOT EXISTS project_briefs(
 project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
 revision INTEGER NOT NULL, fields TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS project_module_index(
 project_id INTEGER NOT NULL, path TEXT NOT NULL, digest TEXT NOT NULL, analysis TEXT NOT NULL,
 PRIMARY KEY(project_id,path));
CREATE TRIGGER IF NOT EXISTS invalidate_module AFTER DELETE ON web_project_files
 BEGIN DELETE FROM project_module_index WHERE project_id=OLD.project_id AND path=OLD.path; END;
CREATE TABLE IF NOT EXISTS project_suggestion_reviews(
 project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
 evidence TEXT NOT NULL, state TEXT NOT NULL, updated_at TEXT NOT NULL,
 PRIMARY KEY(project_id,evidence));
"""
FIELDS = ('goal','architecture','flow','metrics','issues','constraints','decisions')
STATES = ('pending','adopted','deferred','ignored')
LANG = {'py':'Python','js':'JavaScript','mjs':'JavaScript','jsx':'React','ts':'TypeScript',
        'tsx':'TypeScript','java':'Java','go':'Go','rs':'Rust'}
# Labels identify places to investigate, never a measured gain.
TOPICS = [
    ('重排序',r're\s?rank(?:er|ing|ers)?|cross encoder|重排(?:序)?','排序质量与尾延迟','中'),
    ('混合检索',r'hybrid (?:search|retrieval)|混合检索','召回率与查询延迟','中'),
    ('检索',r'retriev(?:e|es|ing|al|er|ers)|bm25|检索','Recall@K 与查询延迟','中'),
    ('注意力',r'(?:self |multi head )?attention|注意力','任务质量、显存与吞吐','中'),
    ('缓存',r'cache(?:s|d)?|caching|缓存','命中率、内存与响应时间','低'),
    ('推荐排序',r'recommend(?:er|ation|ations)?|推荐系统','NDCG 与覆盖率','中'),
    ('用户仿真',r'user (?:simulation|simulator|behavior|modelling|modeling)|用户(?:行为|仿真)','行为分布偏差与留出集误差','高'),
    ('强化学习',r'reinforcement learning|policy gradient|强化学习','离线收益与策略稳定性','高'),
    ('量化',r'quantiz(?:e|ed|er|ation)|量化','精度损失与峰值内存','中'),
    ('蒸馏',r'distill(?:ation|ed|ing)?|蒸馏','留出集质量与推理耗时','高'),
    ('向量表示',r'embeddings?|向量表示','检索质量、索引大小与耗时','中'),
    ('批处理',r'batching|mini batch|batch size|批处理','吞吐与尾延迟','低'),
    ('去重',r'dedup(?:licate|lication|licating)?|去重','重复率、误删率与处理时间','低'),
    ('聚类',r'clustering|k means|聚类','簇内一致性与耗时','中'),
    ('预测',r'forecast(?:ing|er)?|时间序列预测','时间切分误差与稳定性','中'),
]
RULES = {name:(re.compile(r'(?<![a-z0-9])(?:'+expr+r')(?![a-z0-9])'),metric,cost)
         for name,expr,metric,cost in TOPICS}


def normalized(text):
    return re.sub(r'[\s_.-]+',' ',re.sub(r'([a-z])([A-Z])',r'\1 \2',text).lower())


def analyze(path, text):
    file = PurePosixPath(path)
    language = LANG.get(file.suffix[1:])
    tests = bool(re.search(r'(^|/)(tests?/|test_)|[._](?:spec|test)\.',path.lower()))
    imports, symbols, calls, topics = set(), [], set(), {}
    if language:
        for n, line in enumerate(text.splitlines(),1):
            line = line.strip()
            if not line or line.startswith(('#','//','/*','*')):
                continue
            dep = re.match(r'(?:from|import|use)\s+([\w.]+)',line)
            js = re.search(r"""(?:from\s+|require\()["']([^"']+)""",line)
            if js or dep:
                imports.add((js or dep)[1][:90])
            symbol = re.match(r'(?:(?:export|public|async|default)\s+)*(?:def|class|fn|func|function|const)\s+(\w+)',line)
            if symbol:
                symbols.append({'name':symbol[1][:72],'line':n})
            calls.update(re.findall(r'\b(\w{3,60})\s*\(',line))
            if tests:
                continue
            value = normalized(line)
            for name,(rule,_,_) in RULES.items():
                if name not in topics and rule.search(value):
                    topics[name] = n
    return dict(language=language,tests=tests,imports=sorted(imports)[:30],symbols=symbols[:24],
                calls=sorted(calls)[:60],topics=topics)


def modules(ws, pid):
    conn = ws.conn
    rows = [dict(r) for r in conn.execute('''SELECT f.path,f.digest,f.commit_sha,i.digest AS previous,i.analysis
        FROM web_project_files f LEFT JOIN project_module_index i USING(project_id,path)
        WHERE f.project_id=? AND f.approved=1 ORDER BY f.path''',(pid,))]
    output, invalid, writes = [], [], []
    checkout = None
    if rows and rows[0]['commit_sha'] != 'local':
        git = project_files.git
        try:
            base = project_files.root(ws,pid)
            tracked = set(git._run(base,'ls-files','-z','--',*[r['path'] for r in rows]).split('\0'))
            checkout = (base,tracked,git._run(base,'rev-parse','HEAD').strip())
        except (OSError,ValueError,LookupError,git.RepositoryError):
            return [], [r['path'] for r in rows], 0
    for row in rows:
        path = row['path']
        try:
            file = project_files.preview(ws,pid,path,checkout=checkout)
        except (OSError,ValueError,LookupError,project_files.git.RepositoryError):
            invalid.append(path)
            continue
        if (file['digest'], file['commit_sha']) != (row['digest'], row['commit_sha']):
            invalid.append(path)
            continue
        if row['previous'] == row['digest']:
            analysis = json.loads(row['analysis'])
        else:
            analysis = analyze(path,file['content'])
            writes.append((pid,path,row['digest'],json.dumps(analysis,ensure_ascii=False)))
        output.append(dict(analysis,path=path,commit=file['commit_sha'],digest=file['digest'],
                           truncated=file['truncated'],lines=file['content'].splitlines()))
    if checkout and git._run(base,'rev-parse','HEAD').strip()!=checkout[2]:
        raise memory.MemoryBusy('Git 版本变化，请重新分析')
    if writes:
        conn.executemany('''INSERT OR REPLACE INTO project_module_index
            SELECT ?,?,?,? WHERE EXISTS (SELECT 1 FROM web_project_files
            WHERE project_id=? AND path=? AND digest=? AND approved=1)''',[(*w,*w[:3]) for w in writes])
    by_symbol = defaultdict(set)
    for module in output:
        for symbol in module['symbols']:
            by_symbol[symbol['name']].add(module['path'])
    for module in output:
        module['links'] = sorted({p for name in module.pop('calls') for p in by_symbol[name]
                                  if p != module['path']})[:10]
    return output, invalid, len(writes)


def brief(conn,pid):
    row = conn.execute('SELECT * FROM project_briefs WHERE project_id=?',(pid,)).fetchone()
    return dict(fields=json.loads(row['fields']),revision=row['revision'],updated=row['updated_at']) if row else dict(fields={},revision=0)


def save_brief(conn,pid,data):
    fields, revision = data.get('fields'), data.get('revision')
    if type(revision) is not int or not isinstance(fields,dict) or set(fields)-set(FIELDS):
        raise ValueError('项目档案参数无效')
    if any(not isinstance(v,str) or len(v)>1200 for v in fields.values()):
        raise ValueError('每项最多 1200 字')
    conn.execute('BEGIN IMMEDIATE')
    old = brief(conn,pid)
    if old['revision'] != revision:
        raise memory.MemoryBusy('项目档案已更新，请刷新后合并改动')
    conn.execute('INSERT OR REPLACE INTO project_briefs VALUES(?,?,?,?)',
                 (pid,revision+1,json.dumps({**old['fields'],**fields},ensure_ascii=False),papers._now()))
    return brief(conn,pid)


def matches(snapshot, files, fields):
    packet = snapshot['packet']
    if packet['source']=='摘要':
        return []
    wanted = {topic for f in files for topic in f['topics']}
    if '检索' in wanted:
        wanted.update(('重排序','混合检索'))
    if not wanted:
        return []
    passages = {}
    for c in packet['chunks']:
        if c['kind']=='reference' or 'references' in c['section'].lower():
            continue
        section = c['section'].lower()
        weight = 2 if re.search('method|architecture|approach|experiment|implementation',section) else 1
        for sentence in re.split(r'(?<=[.!?])\s+|(?<=。)',c['text']):
            if len(sentence)<30:
                continue
            value = normalized(sentence)
            for name in wanted:
                rule = RULES[name][0]
                if name in passages and passages[name][0]>=weight:
                    continue
                if rule.search(value):
                    # Quotes are actual contiguous substrings, never reconstructed translations.
                    if len(sentence)>550:
                        continue
                    passages[name]=(weight,c,sentence)
    results = []
    for f in files:
        candidates = dict(f['topics'])
        if '检索' in candidates:
            for extra in ('重排序','混合检索'):
                candidates.setdefault(extra,candidates['检索'])
        for name,n in candidates.items():
            if name not in passages:
                continue
            _, c, quote = passages[name]
            rule, metric, cost = RULES[name]
            line = f['lines'][n-1].strip()
            if len(line)>400:
                continue
            key = [snapshot['digest'], f['path'], f['digest'], f['commit'], n, name, c['id'], quote]
            evidence = sha256(json.dumps(key).encode()).hexdigest()
            issue = bool(rule.search(normalized(fields.get('issues',''))))
            results.append(dict(key=evidence,topic=name,similar=name in f['topics'],path=f['path'],line=n,code=line[:400],
                commit=f['commit'],digest=f['digest'][:12],paper_id=snapshot['paper_id'],
                title=packet['title'],ident=packet['ident'],section=c['section'],page=c.get('page'),
                anchor=c.get('anchor',''),source=packet['source'],quote=quote,chunk=c['id'],
                metric=metric,cost=cost,issue=issue))
    return sorted(results,key=lambda x:not x['issue'])[:8]


def attach(conn,pid,paper_id):
    conn.execute('''INSERT OR IGNORE INTO library_paper_projects
        (paper_id,project_id,created_at,updated_at) VALUES(?,?,?,?)''',(paper_id,pid,papers._now(),papers._now()))


def inspect_project(ws,pid,data):
    conn = ws.conn
    project = conn.execute('SELECT id,name,description FROM projects WHERE id=?',(pid,)).fetchone()
    if not project:
        raise ValueError('项目不存在')
    action = data.get('action','inspect')
    if action == 'save':
        return save_brief(conn,pid,data)
    if action not in ('inspect','review','link'):
        raise ValueError('未知档案操作')
    paper_id = data.get('paper_id')
    if paper_id is not None and (type(paper_id) is not int or not 0 < paper_id < 2**63):
        raise ValueError('论文编号无效')
    revision = conn.execute('SELECT revision FROM web_project_revisions WHERE project_id=?',(pid,)).fetchone()
    profile = brief(conn,pid)
    files, invalid, updated = modules(ws,pid)
    if not ws.conn.in_transaction:
        conn.execute('BEGIN IMMEDIATE' if action!='inspect' else 'BEGIN')
    if action == 'link' and not paper_id:
        raise ValueError('请选择要关联的论文')
    if action == 'review':
        if data.get('state') not in STATES or not paper_id:
            raise ValueError('请选择建议状态')
    if paper_id:
        ids = [paper_id]
    else:
        ids = [r[0] for r in conn.execute('''SELECT p.paper_id FROM library_paper_projects p
            JOIN study_snapshots s ON p.paper_id=s.paper_id WHERE p.project_id=?
            GROUP BY p.paper_id ORDER BY max(s.fetched_at) DESC LIMIT 31''',(pid,))]
    suggestions = []
    papers_read = 0
    for key in ids[:30]:
        snapshot = study_reader.read(conn,key,data.get('version') if paper_id else None)
        if not snapshot.get('packet'):
            if paper_id:
                raise ValueError('请先提取论文正文')
            continue
        if action == 'link':
            attach(conn,pid,key)
        if snapshot['packet']['source'] != '摘要':
            papers_read += 1
        suggestions.extend(matches(snapshot,files,profile['fields']))
    if revision != conn.execute('SELECT revision FROM web_project_revisions WHERE project_id=?',(pid,)).fetchone():
        raise memory.MemoryBusy('项目资料刚刚更新，请重新分析')
    if action == 'review':
        target = next((s for s in suggestions if s['key']==data.get('key')),None)
        if not target:
            raise memory.MemoryBusy('证据已变化，请刷新建议并重新核对')
        attach(conn,pid,paper_id)
        old = conn.execute('SELECT state FROM project_suggestion_reviews WHERE project_id=? AND evidence=?',
                           (pid,target['key'])).fetchone()
        if (old[0] if old else 'pending') != data.get('previous'):
            raise memory.MemoryBusy('建议状态已变化，请重新打开')
        conn.execute('INSERT OR REPLACE INTO project_suggestion_reviews VALUES(?,?,?,?)',
                     (pid,target['key'],data['state'],papers._now()))
    reviews = dict(conn.execute('SELECT evidence,state FROM project_suggestion_reviews WHERE project_id=?',(pid,)))
    for s in suggestions:
        s['state'] = reviews.get(s['key'],'pending')
    for file in files:
        file.pop('lines')
    linked = [r[0] for r in conn.execute('SELECT paper_id FROM library_paper_projects WHERE project_id=?',(pid,))]
    return dict(project=dict(project),brief=profile,modules=files,invalid=invalid,updated=updated,
                suggestions=sorted(suggestions,key=lambda s:not s['issue']),linked=linked,
                papers=papers_read,limited=len(ids)>30)


def handle(app,data):
    with app.workspace() as ws, ws.conn:
        pid = data.get('project_id')
        if pid is None and data.get('action')=='inspect' and data.get('paper_id'):
            pid = app.item(ws,data.get('item') or 'main')['project_id']
            if not pid:
                return {'project':None}
        if type(pid) is not int or not 0 < pid < 2**63:
            raise ValueError('项目编号无效')
        return inspect_project(ws,pid,data)
