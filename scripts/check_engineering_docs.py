"""离线检查工程文档；--record 仅用于人工核对及回归后的基线登记。"""
from pathlib import Path
import argparse
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lodestar.web.engineering_audit import check_repository, pending_specifications


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--record', action='store_true', help='人工核对后登记当前摘要；不证明语义一致或测试通过')
    mode.add_argument('--pending', action='store_true', help='列出自上次对齐后正文新增、修改或移除的规格')
    parser.add_argument('--doc', action='append', metavar='PATH', help='和 --record 一起使用，只登记这份 docs 相对路径，可重复')
    parser.add_argument('--expect', metavar='SHA256', help='登记单篇时核对本次实施依据的正文摘要')
    args = parser.parse_args()
    if args.doc and not args.record:
        parser.error('--doc 需要与 --record 一起使用')
    if args.expect is not None and (not args.record or not args.doc or len(args.doc) != 1):
        parser.error('--expect 需要与 --record 和一个 --doc 一起使用')
    try:
        if args.pending:
            pending = pending_specifications(ROOT)
            rows = [f'{status}  docs/{name}' + (f'  {digest}' if digest else '')
                    for name, (status, digest) in pending.items()]
            print('\n'.join(rows) or '没有待对齐的文档正文。')
            return 0
        errors = check_repository(ROOT, record=args.record, documents=args.doc, expected_digest=args.expect)
    except (ValueError, OSError) as exc:
        errors = [str(exc)]
    if errors:
        print('\n'.join(errors))
        return 1
    print('已登记核对基线。' if args.record else '文档目录、链接、实现映射及核对基线检查通过。')
    print('摘要一致不代表语义正确或回归通过；本检查未调用模型。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
