"""Update the portable implementation seed after implementing and testing a spec."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lodestar.web.engineering_source import generated_owners, load_build_index, source_inventory, write_implementation_seed


def main():
    docs = ROOT / 'docs'
    index = load_build_index(docs)
    registered = set(generated_owners(index['documents'])) | {name.casefold() for name in index['build_assets']}
    files = source_inventory(ROOT)
    if (ROOT / '.git').exists():
        # Include working-tree changes without packaging ignored local files.
        listed = subprocess.check_output(['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
                                         cwd=ROOT).decode('utf-8').split('\0')
        files.intersection_update(listed)
    payloads = {name:(ROOT / name).read_bytes() for name in files if name.casefold() not in registered}
    write_implementation_seed(docs, index, payloads)
    print(f'已更新 {len(payloads)} 个实现及回归文件')


if __name__ == '__main__':
    main()
