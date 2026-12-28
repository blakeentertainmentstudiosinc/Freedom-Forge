"""Optionally remove old generated asset payload caches, never user-authored data.

Run: python Support/Clean_Obsolete_Caches.py [--yes]
"""
import argparse
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ('source_cache', 'adef_cache', 'data_cache')


def eligible(root, label):
    root = Path(root)
    candidate = root / label
    if root.is_symlink() or candidate.is_symlink() or not root.is_dir():
        return None
    if not candidate.exists():
        return None
    if not candidate.is_dir() or candidate.resolve().parent != root.resolve():
        raise ValueError('Unexpected location for obsolete cache: ' + str(candidate))
    # Refuse recursive deletion if a directory or file inside is a symlink.
    for directory, dirs, files in os.walk(candidate, followlinks=False):
        for name in dirs + files:
            if (Path(directory) / name).is_symlink():
                raise ValueError('Symbolic link inside cache; inspect manually: ' + str(candidate))
    return candidate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--yes', action='store_true', help='Confirm deletion of obsolete generated caches')
    args = parser.parse_args()
    user_data = ROOT / 'user_data'
    targets = [directory for name in TARGETS if (directory := eligible(user_data, name))]
    if not targets:
        print('No obsolete generated asset caches found.')
        return 0
    sizes=[]
    for directory in targets:
        total=sum(path.stat().st_size for path in directory.rglob('*') if path.is_file())
        sizes.append(total)
        print(f'{directory}: {total / (1024**2):,.1f} MiB')
    print(f'Total: {sum(sizes) / (1024**3):,.2f} GiB')
    print('Profiles, bakeMe, original-source backups, clip exports, and mod packages will be preserved.')
    if not args.yes:
        response=input('Delete these three classes of generated caches? [y/N] ').strip().lower()
        if response not in {'y', 'yes'}:
            print('Cancelled; no files changed.')
            return 0
    for directory in targets:
        shutil.rmtree(directory)
        print('Removed:',directory)
    return 0


if __name__ == '__main__':
    sys.exit(main())
