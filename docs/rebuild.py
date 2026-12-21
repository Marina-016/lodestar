"""Rebuild a runnable LOLO tree and optionally verify its documented behavior."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from zipfile import BadZipFile, ZipFile

COMPILER = 'lodestar/web/engineering_source.py'


def verify(output):
    subprocess.run([sys.executable, '-B', '-X', 'utf8', '-m', 'unittest', 'discover', '-s', 'tests', '-q'],
                   cwd=output, check=True)
    browser_tests = [path.relative_to(output).as_posix() for path in (output / 'tests').glob('web_*.test.mjs')]
    subprocess.run(['node', '--test', *sorted(browser_tests), 'tests/local_work_ui.test.mjs'],
                   cwd=output, check=True)


def main():
    parser = argparse.ArgumentParser(description='依工程设计文档与实现基底重建 LOLO')
    parser.add_argument('--docs', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--verify', action='store_true', help='重建后运行 Python 和 Node 全量回归')
    args = parser.parse_args()
    try:
        docs = args.docs.resolve()
        index = json.loads((docs / 'engineering-index.json').read_text(encoding='utf-8'))
        seed = docs / 'rebuild-implementation.zip'
        if seed.is_symlink() or seed.stat().st_size > 20_000_000:
            raise ValueError('实现基底文件无效')
        with ZipFile(seed) as archive:
            if archive.getinfo(COMPILER).file_size > 200_000:
                raise ValueError('生成器源码超过大小上限')
            source = archive.read(COMPILER)
        if hashlib.sha256(source).hexdigest() != index['build_implementation'][COMPILER]:
            raise ValueError('生成器摘要不匹配')
        namespace = {'__name__': 'lolo_rebuild_engine'}
        exec(compile(source, COMPILER, 'exec'), namespace)
        output = args.out.resolve()
        files = namespace['rebuild'](docs, output, index['documents'], index=index, include_docs=True)
        print(f'已重建 {len(files)} 个文件到 {output}', flush=True)
        if args.verify:
            verify(output)
    except (BadZipFile, KeyError, OSError, SyntaxError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'重建或验收失败：{exc}\n')


if __name__ == '__main__':
    # Isolated Python ignores PYTHONIOENCODING. Windows pipes can default to
    # a legacy code page even when the console supports Chinese.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and not stream.isatty():
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    main()
