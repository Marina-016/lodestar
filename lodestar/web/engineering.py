"""Developer documentation backed by repository Markdown and local revisions.

This store does not register model tools or add documents to conversation memory.
HTTP adapters serialize mutations with the existing application lock.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import difflib
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import tempfile
import uuid

from lodestar.web.memory import MemoryBusy
from lodestar.web.engineering_audit import canonical_name, load_index, verification
from lodestar.web import engineering_source

ROOT = Path(__file__).resolve().parents[2] / 'docs'
MAX_BYTES = 240_000
MAX_FILES = 300
CATEGORIES = ('系统总览', 'Harness 与工具', '记忆与上下文', '交互与界面', '验证与发布', '研究与实验', '其他文档')
DESIGN_STATES = {'review': '待核对', 'draft': '草案', 'accepted': '已采纳', 'historical': '历史方案'}
IMPLEMENTATION_STATES = {'unchecked': '待验证', 'planned': '待实现', 'partial': '部分实现', 'implemented': '已实现'}


def file_diff(path, previous, proposed):
    return '\n'.join(difflib.unified_diff(previous.splitlines(), proposed.splitlines(),
                                         fromfile='a/' + path, tofile='b/' + path, lineterm=''))


def replace_file(path, payload):
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.engineering-', delete=False) as stream:
            temp = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


class EngineeringStore:
    def __init__(self, workspace, root=None):
        self.root = Path(root or ROOT).resolve()
        self.history_db = Path(workspace) / 'engineering' / 'revisions.db'
        self.root_key = hashlib.sha256(str(self.root).encode()).hexdigest()

    def _path(self, name):
        if not isinstance(name, str) or not name or len(name) > 240 or '\\' in name:
            raise ValueError('请输入 docs 内的 Markdown 相对路径')
        parts = PurePosixPath(name).parts
        if not parts or name != '/'.join(parts) or any(
            p.startswith('.') or p.endswith((' ', '.')) or re.search(r'[:<>"|?*\x00-\x1f]', p)
            or re.fullmatch(r'(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?', p, re.I)
            for p in parts
        ) or not name.endswith('.md'):
            raise ValueError('请输入 docs 内的 Markdown 相对路径')
        path = self.root.joinpath(*parts)
        if not path.resolve().is_relative_to(self.root) or any(p.is_symlink() for p in [path, *path.parents] if p != self.root):
            raise ValueError('文档路径超出 docs 范围')
        return path

    def _read(self, name):
        path = self._path(name)
        if not path.is_file():
            raise LookupError('文档不存在')
        with path.open('rb') as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError('文档超过 240 KB，请在编辑器中处理')
        return raw, raw.decode('utf-8-sig').replace('\r\n', '\n')

    def _db(self):
        self.history_db.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.history_db, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.executescript('''
            CREATE TABLE IF NOT EXISTS engineering_revisions (
              id TEXT PRIMARY KEY, root TEXT NOT NULL, path TEXT NOT NULL,
              content TEXT NOT NULL, digest TEXT NOT NULL, metadata TEXT NOT NULL,
              kind TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS engineering_document_revisions
              ON engineering_revisions(root, path, created_at);
        ''')
        return conn

    def _index(self):
        path = self.root / 'engineering-index.json'
        if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_BYTES:
            return {}
        try:
            value = json.loads(path.read_text(encoding='utf-8'))
            documents = value.get('documents', {}) if isinstance(value, dict) else {}
            return documents if isinstance(documents, dict) else {}
        except (ValueError, OSError):
            return {}

    def canonical_path(self, name):
        self._path(name)
        try:
            index = load_index(self.root.parent)
        except FileNotFoundError:
            return name
        target = canonical_name(index, name)
        self._path(target)
        return target

    def _metadata(self, name, digest, index):
        seed = index.get(name, {})
        meta = {**(seed if isinstance(seed, dict) else {})}
        if self.history_db.is_file():
            with closing(self._db()) as conn:
                row = conn.execute('SELECT metadata,digest FROM engineering_revisions WHERE root=? AND path=? AND kind=? ORDER BY created_at DESC,rowid DESC LIMIT 1',
                                   (self.root_key, name, 'saved')).fetchone()
                if row:
                    saved = json.loads(row['metadata'])
                    meta.update({k: saved[k] for k in ('category', 'design_status', 'implementation_status') if k in saved})
                    if row['digest'] != digest:
                        meta.update(design_status='review', implementation_status='unchecked')
        if meta.get('category') not in CATEGORIES:
            meta['category'] = CATEGORIES[-1]
        if meta.get('design_status') not in DESIGN_STATES:
            meta['design_status'] = 'review'
        if meta.get('implementation_status') not in IMPLEMENTATION_STATES:
            meta['implementation_status'] = 'unchecked'
        for key in ('related', 'code'):
            values = meta.get(key, [])
            meta[key] = [p for p in values if isinstance(p, str)] if isinstance(values, list) else []
        return meta

    def detail(self, name):
        name = self.canonical_path(name)
        raw, content = self._read(name)
        digest = hashlib.sha256(raw).hexdigest()
        heading = re.search(r'^#\s+(.+?)\s*#*$', content, re.M)
        metadata = self._metadata(name, digest, self._index())
        # Directory labels/order are presentation; changing them must not stale an editor draft.
        revision_metadata = {k: v for k, v in metadata.items() if not k.startswith('nav_') and k != 'verification'}
        revision = hashlib.sha256((digest + json.dumps(revision_metadata, sort_keys=True, ensure_ascii=False)).encode()).hexdigest()
        check = verification(self.root.parent, name, metadata)
        spec_pending = check['status'] == 'unreviewed' or 'docs/' + name in check['changed']
        generation = self._generation_status(content, metadata)
        return {'path': name, 'title': heading.group(1) if heading else Path(name).stem,
                'content': content, 'digest': digest, 'size': len(raw),
                'revision': revision,
                'modified_at': datetime.fromtimestamp(self._path(name).stat().st_mtime, timezone.utc).isoformat(),
                **metadata, 'code_verification': check, 'spec_pending': spec_pending, 'generation': generation}

    def _generation_status(self, content, spec):
        try:
            files, sections = engineering_source.assemble(content, spec)
            if not files:
                return None
            changed = []
            for path, expected in files.items():
                try:
                    _, actual = engineering_source.read_source(self.root.parent, path)
                except (ValueError, OSError):
                    changed.append(path)
                else:
                    if not engineering_source.matching(actual, expected):
                        changed.append(path)
            return {'status': 'drifted' if changed else 'matched', 'sections': sections, 'changed': changed}
        except (ValueError, OSError) as exc:
            return {'status': 'invalid', 'sections': {}, 'error': str(exc)}

    def read_source(self, name, path):
        name=self.canonical_path(name)
        meta=self._index().get(name,{})
        if not isinstance(path,str) or not isinstance(meta,dict) or not any(
            isinstance(meta.get(key),list) and path in meta[key] for key in ('code','tests')
        ):
            raise LookupError('该文件不在这篇文档的关联代码中')
        parts=PurePosixPath(path).parts
        root=self.root.parent
        candidate=root.joinpath(*parts)
        generated = path in engineering_source.generated_paths(meta)
        if (path!='/'.join(parts) or any(part in ('.','..','.git') or ':' in part or '\\' in part for part in parts)
            or not candidate.resolve().is_relative_to(root) or not generated and candidate.suffix.lower() not in
            {'.py','.mjs','.cjs','.js','.ts','.html','.css','.json','.toml','.yaml','.yml','.md','.ps1','.svg','.rs','.txt'}):
            raise ValueError('该路径不能作为代码预览')
        if not candidate.is_file():
            raise LookupError('本地关联文件不存在')
        with candidate.open('rb') as stream:
            raw=stream.read(MAX_BYTES+1)
        result = {'path':path,'text':raw[:MAX_BYTES].decode('utf-8-sig',errors='replace'),
                  'truncated':len(raw)>MAX_BYTES}
        if generated:
            files, sections = engineering_source.assemble(self._read(name)[1], meta)
            if engineering_source.matching(raw, files[path]):
                result['sections'] = sections[path]
        return result

    def catalog(self, query=''):
        if not isinstance(query, str) or len(query) > 200:
            raise ValueError('搜索词过长')
        files = sorted(self.root.rglob('*.md')) if self.root.is_dir() else []
        index = self._index()
        digest_cache = {}
        documents, skipped = [], 0
        for path in files[:MAX_FILES]:
            name = path.relative_to(self.root).as_posix()
            try:
                raw, content = self._read(name)
            except (ValueError, LookupError, OSError, UnicodeError):
                skipped += 1
                continue
            seed = index.get(name, {})
            label = seed.get('nav_title', '') if isinstance(seed, dict) else ''
            if query.casefold() not in (name + '\n' + str(label) + '\n' + content).casefold():
                continue
            meta = self._metadata(name, hashlib.sha256(raw).hexdigest(), index)
            heading = re.search(r'^#\s+(.+?)\s*#*$', content, re.M)
            digest_cache['docs/' + name] = hashlib.sha256(raw.replace(b'\r\n', b'\n')).hexdigest()
            check = verification(self.root.parent, name, meta, digest_cache)
            summary = {key: meta[key] for key in ('nav_title','nav_order','nav_section','category','design_status','code')
                       if key in meta}
            documents.append({**summary, 'path': name, 'title': heading.group(1) if heading else path.stem,
                              'generation': bool(meta.get('generated')),
                              'code_verification': check,
                              'spec_pending': check['status'] == 'unreviewed' or 'docs/' + name in check['changed']})
        return {'documents': documents, 'categories': CATEGORIES, 'design_states': DESIGN_STATES,
                'implementation_states': IMPLEMENTATION_STATES, 'root': str(self.root),
                'available': self.root.is_dir(), 'skipped': skipped, 'truncated': len(files) > MAX_FILES}

    def _proposal(self, data):
        name, content = data.get('path'), data.get('content')
        path = self._path(name)
        target = self.canonical_path(name)
        if target != name:
            raise MemoryBusy('这份旧文档已归并到 ' + target + '。请保留草稿并在当前文档中合并。')
        if not isinstance(content, str) or len(content.encode('utf-8')) > MAX_BYTES or '\x00' in content:
            raise ValueError('文档必须为 240 KB 以内的 UTF-8 文本')
        creating = data.get('create') is True
        if creating:
            if path.exists():
                raise MemoryBusy('同名文档已存在，请换个路径')
            previous, original_digest = '', ''
            meta = {'related': [], 'code': []}
        else:
            current = self.detail(name)
            if data.get('digest') != current['digest'] or data.get('revision') != current['revision']:
                raise MemoryBusy('文档已在其他位置修改。草稿已保留，请重新读取后合并。')
            previous, original_digest = current['content'], current['digest']
            meta = {k: current[k] for k in ('category', 'design_status', 'implementation_status', 'related', 'code')}
        for key, allowed in [('category', CATEGORIES), ('design_status', DESIGN_STATES), ('implementation_status', IMPLEMENTATION_STATES)]:
            value = data.get(key, meta.get(key, 'draft' if key == 'design_status' else 'unchecked' if key == 'implementation_status' else CATEGORIES[-1]))
            if value not in allowed:
                raise ValueError('文档状态或分类无效')
            meta[key] = value
        # Text changes invalidate any earlier implementation verification.
        if previous != content:
            meta['implementation_status'] = 'unchecked'
        return name, path, previous, original_digest, content, meta, creating

    def preview(self, data):
        name, _, previous, _, content, meta, _ = self._proposal(data)
        raw = file_diff('docs/' + name, previous, content)
        result = {'diff': raw[:100_000], 'truncated': len(raw) > 100_000, 'metadata': meta}
        plan = self._source_plan(name, previous, content, data.get('revision'))
        if plan:
            token, originals, updates, _ = plan
            diff = '\n\n'.join(file_diff(path, originals[path].decode('utf-8'), updates[path].decode('utf-8'))
                                for path in updates if originals[path] != updates[path])
            result['generation'] = {'review': token, 'diff': diff[:100_000],
                                    'truncated': len(diff) > 100_000, 'files': list(updates)}
        return result

    def _source_plan(self, name, previous, content, revision):
        specs = self._index()
        spec = specs.get(name, {})
        if not engineering_source.generated_paths(spec):
            return None
        engineering_source.generated_owners(specs)
        old, _ = engineering_source.assemble(previous, spec)
        generated, _ = engineering_source.assemble(content, spec)
        originals, updates, targets = {}, {}, {}
        for path, proposed in generated.items():
            try:
                targets[path], raw = engineering_source.read_source(self.root.parent, path)
            except ValueError as exc:
                raise MemoryBusy(f'无法核对 {path}：{exc}') from None
            if not engineering_source.matching(raw, old[path]):
                raise MemoryBusy(f'源码已独立修改：{path}。请先将改动合并到文档，再重新核对。')
            originals[path] = raw
            if engineering_source.matching(raw, proposed):
                updates[path] = raw
            else:
                updates[path] = engineering_source.packaged_bytes(proposed, spec, path)
        token = engineering_source.review_digest(revision, content, originals)
        return token, originals, updates, targets

    def _save_generated(self, name, path, previous, original_digest, content, meta, data, plan):
        token, originals, updates, targets = plan
        if data.get('source_review') != token:
            raise MemoryBusy('文档与源码组合已变化，请重新预览差异。')
        old_doc, _ = self._read(name)
        if hashlib.sha256(old_doc).hexdigest() != original_digest:
            raise MemoryBusy('文档已变化，请重新读取后合并。')
        payload = old_doc if content == previous else content.encode('utf-8')
        writes = [(targets[key], originals[key], updates[key]) for key in updates
                  if originals[key] != updates[key]]
        if payload != old_doc:
            writes.append((path, old_doc, payload))
        current = self.detail(name)
        before = {key: current[key] for key in meta}
        with closing(self._db()) as conn, conn:
            self._record(conn, name, previous, original_digest, before, 'before')
        changed = []
        try:
            for key, target in targets.items():
                if target.read_bytes() != originals[key]:
                    raise MemoryBusy(f'预览后源码已变化：{key}。请重新核对。')
            for target, original, updated in writes:
                if target.read_bytes() != original:
                    raise MemoryBusy('预览后文件已变化，请重新核对。')
                replace_file(target, updated)
                changed.append((target, original, updated))
            with closing(self._db()) as conn, conn:
                self._record(conn, name, content, hashlib.sha256(payload).hexdigest(), meta, 'saved')
        except BaseException:
            for target, original, updated in reversed(changed):
                if target.read_bytes() == updated:
                    replace_file(target, original)
            raise
        return {**self.detail(name), 'updated_source_count': sum(originals[key] != updates[key] for key in updates)}

    def _record(self, conn, name, content, digest, metadata, kind):
        conn.execute('INSERT INTO engineering_revisions VALUES(?,?,?,?,?,?,?,?)',
                     (uuid.uuid4().hex, self.root_key, name, content, digest,
                      json.dumps(metadata, ensure_ascii=False), kind, datetime.now(timezone.utc).isoformat()))

    def save(self, data):
        name, path, previous, original_digest, content, meta, creating = self._proposal(data)
        if not self.root.is_dir():
            raise ValueError('当前安装没有仓库 docs 目录')
        plan = self._source_plan(name, previous, content, data.get('revision'))
        if plan:
            return self._save_generated(name, path, previous, original_digest, content, meta, data, plan)
        # Persist the recoverable pre-image before touching the repository file.
        with closing(self._db()) as conn, conn:
            if not creating:
                old = self.detail(name)
                old_meta = {k: old[k] for k in ('category', 'design_status', 'implementation_status', 'related', 'code')}
                self._record(conn, name, previous, original_digest, old_meta, 'before')
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = content.encode('utf-8') if creating or previous != content else self._read(name)[0]
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.engineering-', delete=False) as stream:
                temp = Path(stream.name)
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            # Recheck after durable snapshot creation; never silently overwrite an external edit.
            if creating:
                # Exclusive creation also handles a second editor creating this path.
                with path.open('xb') as stream:
                    stream.write(payload)
            else:
                current, _ = self._read(name)
                if hashlib.sha256(current).hexdigest() != original_digest:
                    raise MemoryBusy('文档已变化，未覆盖。请保留草稿并重新读取。')
                os.replace(temp, path)
                temp = None
            with closing(self._db()) as conn, conn:
                self._record(conn, name, content, hashlib.sha256(payload).hexdigest(), meta, 'saved')
        except FileExistsError:
            raise MemoryBusy('同名文档已存在，请换个路径') from None
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
        return self.detail(name)

    def history(self, name, revision=''):
        self._path(name)
        if not self.history_db.is_file():
            if revision:
                raise LookupError('修订不存在')
            return {'revisions': []}
        with closing(self._db()) as conn:
            if revision:
                row = conn.execute('SELECT id,content,metadata,created_at FROM engineering_revisions WHERE id=? AND root=? AND path=?',
                                   (revision, self.root_key, name)).fetchone()
                if not row:
                    raise LookupError('修订不存在')
                return {**dict(row), 'metadata': json.loads(row['metadata'])}
            rows = conn.execute('SELECT id,kind,created_at,digest FROM engineering_revisions WHERE root=? AND path=? ORDER BY created_at DESC,rowid DESC LIMIT 50',
                                (self.root_key, name)).fetchall()
            return {'revisions': [dict(row) for row in rows]}
