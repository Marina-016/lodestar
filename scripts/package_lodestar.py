"""Create a clean install ZIP from the verified design implementation package."""
from argparse import ArgumentParser
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]


def package(destination):
    destination = Path(destination).resolve()
    with tempfile.TemporaryDirectory() as temp:
        install = Path(temp) / 'Lodestar'
        subprocess.run([sys.executable, '-I', '-S', str(ROOT / 'docs/rebuild.py'),
                        '--out', str(install)], check=True, cwd=temp)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(destination, 'x', compression=ZIP_DEFLATED) as archive:
            for path in sorted(install.rglob('*')):
                if not path.is_file():
                    continue
                relative = path.relative_to(install)
                if (relative.parts[0] in {'workspace', 'experiments'}
                        or relative.parts[:2] == ('lodestar', 'data')
                        or any(part in {'.env', '.env.local', '__pycache__'} for part in relative.parts)
                        or path.suffix in {'.db', '.sqlite', '.sqlite3', '.db-wal', '.db-shm'}):
                    raise ValueError(f'Unexpected runtime file in the rebuilt tree: {relative}')
                archive.write(path, Path('Lodestar') / relative)
    return destination


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path, help='Path to a new ZIP file')
    args = parser.parse_args()
    print(package(args.destination))


if __name__ == '__main__':
    main()
