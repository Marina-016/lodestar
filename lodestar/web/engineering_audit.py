"""工程文档的离线核对基线；摘要一致不等于语义或测试通过。"""
from __future__ import annotations

from datetime import date
import hashlib
import json
from pathlib import Path, PurePosixPath
import re

MAX_FILE_BYTES = 2_000_000
ROOT_FILES = {'README.md', 'AGENTS.md', 'CLAUDE.md', 'CHANGELOG.md', 'pyproject.toml', 'package.json',
              'package-lock.json', 'requirements.txt', 'LICENSE', '.env.example', '.gitignore', '.gitattributes'}
SOURCE_DIRS = {'lodestar', 'scripts', 'tests', '.github'}
REFERENCE_ROW = re.compile(r'^\|[ \t]*(实现|回归)[ \t]*\|([^\n]*)\|[ \t]*$', re.M)


def safe_file(root, name, *, document=False):
    """只读取明确的仓库源码和文档，不触及凭据或用户运行目录。"""
    if not isinstance(name, str) or not name or '\\' in name:
        raise ValueError('文件路径无效')
    parts = PurePosixPath(name).parts
    if name != '/'.join(parts) or any(p in ('.', '..') or ':' in p for p in parts):
        raise ValueError('文件路径无效')
    if document:
        allowed = parts[0] == 'docs' and name.endswith('.md')
    else:
        allowed = name in ROOT_FILES or (len(parts) > 1 and parts[0] in SOURCE_DIRS)
    if not allowed or (name not in ROOT_FILES and any(p.startswith('.') and p != '.github' for p in parts)):
        raise ValueError('路径不在工程核对范围内')
    root = Path(root).resolve()
    path = root.joinpath(*parts)
    if not path.resolve().is_relative_to(root) or any(p.is_symlink() for p in [path, *path.parents] if p != root):
        raise ValueError('工程文件路径越界')
    if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError('工程文件不存在或超过核对上限')
    return path


def digest_file(path):
    # Git 在 Windows 与 CI 上可能采用不同换行，核对内容而非换行形式。
    raw = Path(path).read_bytes()
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError('工程文件超过核对上限')
    return hashlib.sha256(raw.replace(b'\r\n', b'\n')).hexdigest()


def load_index(root):
    path = Path(root) / 'docs' / 'engineering-index.json'
    if path.is_symlink() or path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError('工程索引无效')
    result = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(result, dict) or not isinstance(result.get('documents'), dict):
        raise ValueError('工程索引必须包含 documents 对象')
    return result


def canonical_name(index, name):
    aliases = index.get('aliases', {})
    if not isinstance(aliases, dict):
        raise ValueError('文档别名无效')
    seen = set()
    while name in aliases:
        if name in seen or len(seen) >= 30:
            raise ValueError('文档别名存在循环')
        seen.add(name)
        name = aliases[name]
        if not isinstance(name, str):
            raise ValueError('文档别名目标无效')
    return name


def verification(root, name, spec, digest_cache=None):
    baseline = spec.get('verification')
    if not isinstance(baseline, dict):
        return {'status': 'unreviewed', 'changed': [], 'reviewed_at': None}
    files = ['docs/' + name, *spec.get('code', []), *spec.get('tests', [])]
    recorded = baseline.get('files', {})
    if not isinstance(recorded, dict):
        recorded = {}
    changed = []
    current = {} if digest_cache is None else digest_cache
    for relative in dict.fromkeys(files):
        if relative not in current:
            try:
                path = safe_file(root, relative, document=relative.startswith('docs/'))
                current[relative] = digest_file(path)
            except (ValueError, OSError):
                current[relative] = None
        if current[relative] is None or recorded.get(relative) != current[relative]:
            changed.append(relative)
    if set(recorded) != set(files):
        changed.extend(sorted(set(recorded) - set(files)))
    return {'status': 'changed' if changed else 'matched', 'changed': changed,
            'reviewed_at': baseline.get('reviewed_at')}


def pending_specifications(root):
    """List Markdown changes independently of changes to mapped implementation files."""
    root = Path(root).resolve()
    specs = load_index(root)['documents']
    paths = {p.relative_to(root/'docs').as_posix() for p in (root/'docs').rglob('*.md')}
    pending = {}
    for name in sorted(paths | set(specs)):
        if name not in paths:
            pending[name] = ('已移除', None)
            continue
        path = safe_file(root, 'docs/' + name, document=True)
        spec = specs.get(name, {})
        baseline = spec.get('verification') if isinstance(spec, dict) else None
        files = baseline.get('files') if isinstance(baseline, dict) else None
        recorded = files.get('docs/' + name) if isinstance(files, dict) else None
        current = digest_file(path)
        if not recorded:
            pending[name] = ('无对齐基线', current)
        elif current != recorded:
            pending[name] = ('正文已修改', current)
    return pending


def check_repository(root, *, record=False, documents=None, expected_digest=None):
    """检查结构及漂移；record 只登记，调用者必须先完成人工核对。"""
    from lodestar.web import engineering_source

    root = Path(root).resolve()
    index = load_index(root)
    specs, errors = index['documents'], []
    if expected_digest is not None and (not record or not documents or len(documents) != 1):
        raise ValueError('指定正文摘要时必须登记一份文档')
    if documents is not None:
        if not record or not documents:
            raise ValueError('指定文档仅适用于登记核对')
        missing = set(documents) - set(specs)
        if missing:
            return ['核对文档未登记：' + ', '.join(sorted(missing))]
    files = {p.relative_to(root / 'docs').as_posix() for p in (root / 'docs').rglob('*.md')}
    try:
        engineering_source.generated_owners(specs)
    except ValueError as exc:
        errors.append(str(exc))
    if files != set(specs):
        errors.append('目录与索引不一致：' + ', '.join(sorted(files ^ set(specs))))
    aliases = index.get('aliases', {})
    if not isinstance(aliases, dict):
        return ['文档别名必须是对象']
    for old in aliases:
        try:
            # 别名本身已退休，但路径仍必须是规范 Markdown 路径。
            parts = PurePosixPath(old).parts
            if not parts or old != '/'.join(parts) or '\\' in old or any(p.startswith('.') or ':' in p for p in parts) or not old.endswith('.md'):
                raise ValueError('别名路径无效')
            target = canonical_name(index, old)
            if old in files or target not in specs:
                raise ValueError('别名与当前文档冲突或目标不存在')
        except (TypeError, ValueError) as exc:
            errors.append(f'{old}：{exc}')
    for name, spec in specs.items():
        try:
            path = safe_file(root, 'docs/' + name, document=True)
            content = path.read_text(encoding='utf-8')
            if not re.search(r'^# .*?[\u4e00-\u9fff]', content, re.M):
                raise ValueError('需要中文标题')
            if not isinstance(spec, dict) or not spec.get('code') or not spec.get('tests'):
                raise ValueError('缺少实现或验证入口')
            generated, _ = engineering_source.assemble(content, spec)
            for relative, expected in generated.items():
                _, actual = engineering_source.read_source(root, relative)
                if not engineering_source.matching(actual, expected):
                    errors.append(f'{name}：生成源码与文档不一致 {relative}')
            references = engineering_source.without_fences(content).partition('\n## 对应实现与验证\n')[2].split('\n## ', 1)[0]
            for label, entries in REFERENCE_ROW.findall(references):
                mapped = spec['code' if label == '实现' else 'tests']
                missing = [entry for entry in re.findall(r'`([^`]+)`', entries) if entry not in mapped]
                if missing:
                    errors.append(f'{name}：{label}入口未登记 ' + ', '.join(missing))
            for related in spec.get('related', []):
                if related not in specs:
                    raise ValueError('关联文档不存在：' + related)
            tracked = ['docs/' + name, *spec['code'], *spec['tests']]
            hashes = {p: digest_file(safe_file(root, p, document=p.startswith('docs/'))) for p in tracked}
            if record and (documents is None or name in documents):
                if expected_digest is not None and hashes['docs/' + name] != expected_digest:
                    raise ValueError('正文已更新，请核对最新改动后再登记')
                spec['verification'] = {'reviewed_at': date.today().isoformat(), 'files': hashes}
            elif not record:
                state = verification(root, name, spec)
                if state['status'] != 'matched':
                    errors.append(f'{name}：' + ('尚无核对基线' if state['status'] == 'unreviewed' else '需复核 ' + ', '.join(state['changed'])))
        except (OSError, TypeError, ValueError) as exc:
            errors.append(f'{name}：{exc}')
    # 检查当前文档和根目录入口，不对运行 Prompt 或许可文本施加格式约束。
    pages = [root / 'docs' / p for p in files] + [root / p for p in ('README.md', 'AGENTS.md', 'CLAUDE.md', 'CHANGELOG.md') if (root / p).is_file()]
    for page in pages:
        content = engineering_source.without_fences(page.read_text(encoding='utf-8'))
        for target in re.findall(r'\[[^\]\n]+\]\(([^\s)]+)\)', content):
            if re.match(r'^[a-z]+:', target, re.I) or target.startswith('#'):
                continue
            target = target.split('#')[0]
            resolved = (page.parent / target).resolve()
            if not resolved.is_relative_to(root) or not resolved.is_file():
                errors.append(f'{page.relative_to(root).as_posix()}：链接不存在 {target}')
    if index.get('bootstrap') or index.get('build_implementation'):
        try:
            assets = engineering_source.bundle_assets(root / 'docs', index)
            seed = engineering_source.implementation_seed(root / 'docs', index)
            registered = set(engineering_source.generated_owners(specs)) | {name.casefold() for name in (*assets, *seed)}
            if index.get('build_implementation'):
                for name, spec in specs.items():
                    content = engineering_source.document_file(root / 'docs', name).read_text(encoding='utf-8')
                    if '\n## 行为验收\n' not in content or not spec.get('tests'):
                        errors.append(f'{name}：缺少行为验收与回归映射')
            inventory = {name.casefold() for name in engineering_source.source_inventory(root)}
            if registered != inventory:
                errors.append('源码与文档包覆盖不一致：' + ', '.join(sorted(registered ^ inventory)))
            for name, payload in assets.items():
                path = engineering_source.confined_file(root, engineering_source.source_path(name), 8_000_000)
                if path.read_bytes() != payload:
                    errors.append(f'文档包资源与运行文件不一致：{name}')
        except (OSError, ValueError) as exc:
            errors.append(f'重建资源校验失败：{exc}')
    if record and not errors:
        (root / 'docs' / 'engineering-index.json').write_text(json.dumps(index, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return errors
