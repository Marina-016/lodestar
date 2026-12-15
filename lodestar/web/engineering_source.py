"""Rebuild registered source files from named sections in Markdown."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import re
import zipfile

MAX_FILE_BYTES = 2_000_000
SOURCE_ROOTS = {'lodestar', 'tests', 'scripts', '.github'}
ROOT_FILES = set('AGENTS.md CHANGELOG.md CLAUDE.md LICENSE README.md package-lock.json package.json pyproject.toml requirements.txt .env.example .gitattributes .gitignore'.split())


FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})(.*)$')
SOURCE = re.compile(r'[a-zA-Z0-9_-]+ source=([.a-zA-Z0-9_/-]+)#([a-z][a-z0-9_-]*)')
PART = re.compile(r'[.a-zA-Z0-9_-]+')
RESERVED = re.compile(r'(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)', re.I)
MAX_DOCUMENT_BYTES = 240_000
RUNTIME_SUFFIXES = {'.db', '.db-shm', '.db-wal', '.sqlite', '.sqlite3', '.sqlite-wal', '.sqlite-shm',
                    '.sqlite3-wal', '.sqlite3-shm', '.pyc', '.pyo'}
AGENDA_RULES = 'lodestar/web/static/agenda-rules.json'
CONTEXT_RULES = 'lodestar/web/static/agenda-context-rules.json'
RULE_LIMITS = {
    AGENDA_RULES: {'max_interval': (1, 3660)},
    CONTEXT_RULES: {'future_days': (1, 366), 'recent_days': (1, 90),
                    'upcoming_limit': (1, 50), 'today_minimum': (1, 50), 'recent_limit': (1, 50)},
}


def source_path(name):
    if not isinstance(name, str) or not name:
        raise ValueError('源码路径无效')
    parts = PurePosixPath(name).parts
    if not parts or name != '/'.join(parts) or any(
        not PART.fullmatch(part) or part.endswith('.') or RESERVED.match(part) for part in parts
    ):
        raise ValueError(f'源码路径无效：{name}')
    if name not in ROOT_FILES and (len(parts) < 2 or parts[0] not in SOURCE_ROOTS
                                   or any(part.startswith('.') for part in parts[1:])):
        raise ValueError(f'源码路径未获登记：{name}')
    if parts[:2] == ('lodestar', 'data') or PurePosixPath(name).suffix in RUNTIME_SUFFIXES:
        raise ValueError(f'运行数据不能作为重建输入：{name}')
    return parts


def confined_file(root, parts, max_bytes):
    root = Path(root).resolve()
    path = root.joinpath(*parts)
    if not path.resolve().is_relative_to(root) or any(
        part.is_symlink() for part in [path, *path.parents] if part != root
    ):
        raise ValueError('工程文件路径越界')
    if not path.is_file() or path.stat().st_size > max_bytes:
        raise ValueError('工程文件不存在或超过大小上限')
    return path


def document_file(docs, name):
    parts = PurePosixPath(name).parts
    if (not parts or name != '/'.join(parts) or not name.endswith('.md')
            or any(not PART.fullmatch(part) or part.startswith('.') for part in parts)):
        raise ValueError(f'工程文档路径无效：{name}')
    return confined_file(docs, parts, MAX_DOCUMENT_BYTES)


def generated_paths(spec):
    if not isinstance(spec, dict):
        raise ValueError('工程文档登记须为对象')
    paths = spec.get('generated', [])
    code = spec.get('code', [])
    if (not isinstance(paths, list) or any(
        not isinstance(path, str) or not isinstance(code, list) or path not in code
        for path in paths
    ) or len({path.casefold() for path in paths}) != len(paths)):
        raise ValueError('生成源码路径须在工程索引中唯一登记，且属于该文档的实现')
    for path in paths:
        source_path(path)
    return paths


def assemble(content, spec):
    """Return complete files and their inclusive line ranges, in document order."""
    paths = generated_paths(spec)
    if not paths:
        return {}, {}
    chunks = {path: [] for path in paths}
    ranges = {path: {} for path in paths}
    fence = ''
    binding = None
    body = []
    for line in content.replace('\r\n', '\n').split('\n'):
        marker = FENCE.fullmatch(line)
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                if binding:
                    path, section = binding
                    start = 1 + sum(part.count('\n') for part in chunks[path])
                    chunks[path].append('\n'.join(body) + '\n')
                    ranges[path][section] = [start, start + len(body) - 1]
                fence, binding = '', None
            elif binding:
                body.append(line)
            continue
        if not marker:
            continue
        fence, info = marker[1], marker[2].strip()
        if ' source=' not in info:
            continue
        match = SOURCE.fullmatch(info)
        if not match or match[1] not in chunks:
            raise ValueError('源码段路径或名称无效，目标须在工程索引中登记')
        if match[2] in ranges[match[1]]:
            raise ValueError(f'源码段重复：{match[2]}')
        binding, body = match.groups(), []
    if binding:
        raise ValueError(f'源码段未闭合：{binding[1]}')
    files = {}
    for path, blocks in chunks.items():
        if not blocks:
            raise ValueError(f'缺少完整源码段：{path}')
        source = ''.join(blocks).encode('utf-8')
        if path in spec.get('no_final_newline', []):
            source = source[:-1]
        try:
            if path.endswith('.py'):
                compile(source, path, 'exec', dont_inherit=True)
            elif path.endswith('.json'):
                value = json.loads(source)
                if path in RULE_LIMITS:
                    validate_rules(path, value)
        except (SyntaxError, ValueError) as exc:
            location = getattr(exc, 'lineno', '?')
            reason = getattr(exc, 'msg', str(exc))
            raise ValueError(f'{path} 第 {location} 行无法编译或解析：{reason}') from None
        files[path] = source
    return files, ranges


def validate_rules(path, value):
    limits = RULE_LIMITS[path]
    if not isinstance(value, dict) or value.keys() != limits.keys() or any(
        type(value[key]) is not int or not low <= value[key] <= high for key, (low, high) in limits.items()
    ):
        raise ValueError('设计参数字段或范围无效')
    if path == CONTEXT_RULES and value['today_minimum'] > value['upcoming_limit']:
        raise ValueError('当天优先条数不能超过总条数')


def matching(actual, expected):
    return actual.replace(b'\r\n', b'\n') == expected.replace(b'\r\n', b'\n')


def read_source(root, path):
    target = confined_file(root, source_path(path), MAX_FILE_BYTES)
    with target.open('rb') as stream:
        raw = stream.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError(f'源码超过核对上限：{path}')
    return target, raw


def generated_owners(specs):
    owners = {}
    for document, spec in specs.items():
        for path in generated_paths(spec):
            key = path.casefold()
            if key in owners:
                raise ValueError(f'{path} 同时由 {owners[key]} 和 {document} 生成')
            owners[key] = document
    return owners


def without_fences(content):
    """Markdown links inside examples and source text are not documentation references."""
    fence = ''
    visible = []
    for line in content.split('\n'):
        marker = FENCE.fullmatch(line)
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = ''
        elif marker:
            fence = marker[1]
        else:
            visible.append(line)
    return '\n'.join(visible)


def packaged_bytes(content, spec, name):
    layout = spec.get('line_endings', {}).get(name)
    if layout == 'crlf':
        return content.replace(b'\n', b'\r\n')
    if isinstance(layout, list):
        crlf = set(layout)
        lines = content.split(b'\n')
        return b''.join(line + (b'\r\n' if index in crlf else b'\n')
                        for index, line in enumerate(lines[:-1], 1)) + lines[-1]
    return content


def load_build_index(docs):
    index = confined_file(docs, ['engineering-index.json'], MAX_FILE_BYTES)
    value = json.loads(index.read_text(encoding='utf-8'))
    if not isinstance(value, dict) or not isinstance(value.get('documents'), dict):
        raise ValueError('工程索引必须包含 documents 对象')
    return value


def read_bundle(docs, index, key, filename, *, assets=False):
    registered = index.get(key, {})
    if not registered:
        return {}
    bundle = confined_file(docs, [filename], 20_000_000)
    files = {}
    with zipfile.ZipFile(bundle) as archive:
        if len(archive.namelist()) != len(registered) or set(archive.namelist()) != set(registered):
            raise ValueError('资源包内容与工程索引不一致')
        for name, checksum in registered.items():
            source_path(name)
            if (assets and not name.startswith('lodestar/web/static/')
                    or archive.getinfo(name).file_size > (8_000_000 if assets else MAX_FILE_BYTES)):
                raise ValueError(f'资源不在允许的范围内：{name}')
            content = archive.read(name)
            if hashlib.sha256(content).hexdigest() != checksum:
                raise ValueError(f'资源摘要不匹配：{name}')
            files[name] = content
    return files


def bundle_assets(docs, index):
    return read_bundle(docs, index, 'build_assets', 'rebuild-assets.zip', assets=True)


def implementation_seed(docs, index):
    return read_bundle(docs, index, 'build_implementation', 'rebuild-implementation.zip')


def write_implementation_seed(docs, index, files):
    """Write a candidate package and its file manifest."""
    checksums = {}
    with zipfile.ZipFile(Path(docs) / 'rebuild-implementation.zip', 'w') as bundle:
        for name, payload in sorted(files.items()):
            source_path(name)
            checksums[name] = hashlib.sha256(payload).hexdigest()
            bundle.writestr(zipfile.ZipInfo(name), payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
    index['build_implementation'] = checksums
    (Path(docs) / 'engineering-index.json').write_bytes(
        (json.dumps(index, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))


def build_files(docs, specs, index=None):
    owners = generated_owners(specs)
    files = bundle_assets(docs, index or {})
    seed = implementation_seed(docs, index or {})
    registered = [name.casefold() for name in (*files, *seed, *owners)]
    if len(set(registered)) != len(registered):
        raise ValueError('资源包和生成源码不得拥有同一路径')
    files.update(seed)
    for name, spec in specs.items():
        if generated_paths(spec):
            source = document_file(docs, name)
            for path, content in assemble(source.read_text(encoding='utf-8'), spec)[0].items():
                files[path] = packaged_bytes(content, spec, path)
    if not files:
        raise ValueError('工程索引没有登记可重建的源码')
    return files


def source_inventory(root):
    root = Path(root)
    files = {name for name in ROOT_FILES if (root / name).is_file()}
    for top in SOURCE_ROOTS:
        for path in (root / top).rglob('*'):
            relative = path.relative_to(root)
            if (relative.parts[:2] != ('lodestar', 'data') and path.is_file()
                    and '__pycache__' not in relative.parts and path.suffix not in RUNTIME_SUFFIXES
                    and not any(part.startswith('.') for part in relative.parts[1:])):
                files.add(relative.as_posix())
    return files


def rebuild(docs, output, specs, *, index=None, include_docs=False):
    """Read only the document package and populate an empty source tree."""
    docs = Path(docs).resolve()
    target = Path(output).resolve()
    if target == docs or target.is_relative_to(docs):
        raise ValueError('请在文档目录外重建')
    files = build_files(docs, specs, index)
    if target.exists():
        if not target.is_dir() or any(target.iterdir()):
            raise ValueError('请选择一个空目录')
    else:
        target.mkdir(parents=True, exist_ok=False)
    if include_docs:
        originals = [document_file(docs, name) for name in specs]
        originals += [confined_file(docs, [name], limit) for name, limit in (
            ('engineering-index.json', MAX_FILE_BYTES), ('rebuild.py', MAX_DOCUMENT_BYTES))]
        if (index or {}).get('build_assets'):
            originals.append(confined_file(docs, ['rebuild-assets.zip'], 20_000_000))
        if (index or {}).get('build_implementation'):
            originals.append(confined_file(docs, ['rebuild-implementation.zip'], 20_000_000))
        for path in originals:
            destination = target / 'docs' / path.relative_to(docs)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, destination)
    for name, content in files.items():
        output_file = target / name
        output_file.parent.mkdir(parents=True, exist_ok=True)
        with output_file.open('xb') as stream:
            stream.write(content)
    return sorted(files)


def review_digest(revision, content, originals):
    parts = [revision.encode('ascii'), content.encode('utf-8')]
    parts.extend(name.encode() + b'\0' + hashlib.sha256(raw).digest() for name, raw in sorted(originals.items()))
    return hashlib.sha256(b'\0'.join(parts)).hexdigest()
