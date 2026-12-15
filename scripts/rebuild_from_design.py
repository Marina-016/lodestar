"""从工程文档和文档索引重建已登记的源码。"""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lodestar.web.engineering_source import load_build_index, rebuild


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--docs', type=Path, default=ROOT / 'docs', help='包含工程索引的 docs 目录')
    parser.add_argument('--out', type=Path, required=True, help='空目录')
    args = parser.parse_args()
    try:
        docs = args.docs.resolve()
        index = load_build_index(docs)
        files = rebuild(docs, args.out, index['documents'], index=index,
                        include_docs=bool(index.get('build_implementation') or index.get('bootstrap')))
    except (ValueError, OSError) as exc:
        parser.exit(1, f'{exc}\n')
    print(f'已重建 {len(files)} 个文件')


if __name__ == '__main__':
    main()
