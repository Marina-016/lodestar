"""工程文档的离线核对基线；摘要一致不等于语义或测试通过。"""
from __future__ import annotations

from datetime import date
import hashlib
import json
from pathlib import Path, PurePosixPath
import re

MAX_FILE_BYTES = 2_000_000
ROOT_FILES = {'README.md', 'CLAUDE.md', 'CHANGELOG.md', 'pyproject.toml', 'package.json', 'requirements.txt'}
SOURCE_DIRS = {'lodestar', 'scripts', 'tests', '.github'}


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
    if not allowed or any(p.startswith('.') and p != '.github' for p in parts):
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


def verification(root, name, spec):
    baseline = spec.get('verification')
    if not isinstance(baseline, dict):
        return {'status': 'unreviewed', 'changed': [], 'reviewed_at': None}
    files = ['docs/' + name, *spec.get('code', []), *spec.get('tests', [])]
    recorded = baseline.get('files', {})
    if not isinstance(recorded, dict):
        recorded = {}
    changed = []
    for relative in dict.fromkeys(files):
        try:
            path = safe_file(root, relative, document=relative.startswith('docs/'))
            same = recorded.get(relative) == digest_file(path)
        except (ValueError, OSError):
            same = False
        if not same:
            changed.append(relative)
    if set(recorded) != set(files):
        changed.extend(sorted(set(recorded) - set(files)))
    return {'status': 'changed' if changed else 'matched', 'changed': changed,
            'reviewed_at': baseline.get('reviewed_at')}


def check_repository(root, *, record=False):
    """检查结构及漂移；record 只登记，调用者必须先完成人工核对。"""
    root = Path(root).resolve()
    index = load_index(root)
    specs, errors = index['documents'], []
    files = {p.relative_to(root / 'docs').as_posix() for p in (root / 'docs').rglob('*.md')}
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
            for related in spec.get('related', []):
                if related not in specs:
                    raise ValueError('关联文档不存在：' + related)
            tracked = ['docs/' + name, *spec['code'], *spec['tests']]
            hashes = {p: digest_file(safe_file(root, p, document=p.startswith('docs/'))) for p in tracked}
            if record:
                spec['verification'] = {'reviewed_at': date.today().isoformat(), 'files': hashes}
            else:
                state = verification(root, name, spec)
                if state['status'] != 'matched':
                    errors.append(f'{name}：' + ('尚无核对基线' if state['status'] == 'unreviewed' else '需复核 ' + ', '.join(state['changed'])))
        except (OSError, TypeError, ValueError) as exc:
            errors.append(f'{name}：{exc}')
    # 检查当前文档和三个根目录入口，不对运行 Prompt 或许可文本施加格式约束。
    pages = [root / 'docs' / p for p in files] + [root / p for p in ('README.md', 'CLAUDE.md', 'CHANGELOG.md') if (root / p).is_file()]
    for page in pages:
        for target in re.findall(r'\[[^\]\n]+\]\(([^\s)]+)\)', page.read_text(encoding='utf-8')):
            if re.match(r'^[a-z]+:', target, re.I) or target.startswith('#'):
                continue
            target = target.split('#')[0]
            resolved = (page.parent / target).resolve()
            if not resolved.is_relative_to(root) or not resolved.is_file():
                errors.append(f'{page.relative_to(root).as_posix()}：链接不存在 {target}')
    if record and not errors:
        (root / 'docs' / 'engineering-index.json').write_text(json.dumps(index, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return errors
