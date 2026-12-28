"""Verified game-source backups, separate from editable profile staging."""
import hashlib
import json
import os
import uuid
from pathlib import Path
from .mod_manager import digest, relative


def original_location(path):
    parts = str(path).replace('\\', '/').casefold().split('/')
    return not set(parts).intersection({'mods', 'plugins', 'profiles', 'bakeme', 'backups', 'user_data'})


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or any(p.is_symlink() for p in path.parents):
        raise ValueError('Source destination cannot contain a symbolic link')
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class OriginalSources:
    def __init__(self, manager, base):
        self.manager = manager
        self.base = Path(base)

    def folder(self):
        game = self.manager.db.get('game_path')
        if not game:
            return None
        key = hashlib.sha256(str(Path(game).resolve()).encode()).hexdigest()[:24]
        return self.base / 'Cache' / 'OriginalSources' / key

    def manifest(self):
        folder = self.folder()
        if folder is None or not (folder / 'manifest.json').exists():
            return {'game_path': self.manager.db.get('game_path', ''), 'files': {}}
        result = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
        if result['game_path'] != self.manager.db['game_path']:
            raise ValueError('Original-source backup belongs to a different game installation')
        return result

    def register(self, row, raw, game_path):
        if game_path != self.manager.db.get('game_path'):
            raise ValueError('Game folder changed during extraction; retry the workshop cache')
        if not original_location(row.get('archive', row['path'])) or not original_location(row['path']):
            return False
        name = relative(str(row['path']).replace('\\', '/'))
        if row.get('source')=='loose' and name.casefold() in self.manager.db.get('deployment',{}):
            return False  # A deployed loose override is never a default.
        if Path(name).suffix.casefold() not in {'.jsfb', '.adefs'}:
            return False
        manifest = self.manifest()
        key = name.casefold()
        identity = [row.get('source', 'cak'), row.get('archive', ''), row.get('id', -1)]
        sha = hashlib.sha256(raw).hexdigest()
        old = manifest['files'].get(key)
        if old and old['sha256'] != sha and old['source'] != identity:
            raise ValueError('Different original sources share this native path: ' + name)
        target_name = old['path'] if old else name
        folder = self.folder()
        # Keep original payloads by content hash. Profile edits never write here.
        blob = folder / 'payloads' / (sha + '.bin')
        if digest(blob) != sha:
            write_atomic(blob, raw)
        manifest['files'][key] = {'path': target_name, 'sha256': sha, 'bytes': len(raw), 'source': identity}
        write_atomic(folder / 'manifest.json', json.dumps(manifest, indent=2).encode())
        return True

    def verified_files(self, files=None):
        folder = self.folder()
        for item in (self.manifest()['files'] if files is None else files).values():
            name = relative(item['path'])
            sha = item['sha256']
            if len(sha) != 64 or any(c not in '0123456789abcdef' for c in sha):
                raise ValueError('Invalid original-source backup hash')
            source = folder / 'payloads' / (sha + '.bin')
            if digest(source) != sha:
                raise ValueError('Original-source backup failed verification: ' + name + '; retry workshop cache')
            yield name, source, sha

    def seed(self, profile, folder=None, copy_files=True):
        # folder: the profile's BakeMe (may be a linked game BakeMe). For a
        # linked folder copy_files is False: originals are recorded so edits
        # can be told apart, but never copied into the user's real BakeMe.
        folder = Path(folder) if folder is not None else profile / 'bakeMe'
        folder.mkdir(parents=True, exist_ok=True)
        state_path = profile / 'originals.json'
        state = json.loads(state_path.read_text()) if state_path.exists() else {'game_path': self.manager.db.get('game_path', ''), 'files': {}}
        if state['game_path'] and state['game_path'] != self.manager.db.get('game_path', ''):
            raise ValueError('This profile uses another game installation; create a new profile')
        state['game_path']=self.manager.db.get('game_path','')
        copied = 0
        for name, source, sha in self.verified_files():
            key = name.casefold()
            prior = state['files'].get(key)
            if prior:
                continue  # Existing profile files, edits and deletions remain independent.
            target = folder / name
            if copy_files and not target.exists():
                write_atomic(target, source.read_bytes())
                copied += 1
            state['files'][key] = {'path': name, 'sha256': sha}
        write_atomic(state_path, json.dumps(state, indent=2).encode())
        return {'folder': str(folder), 'originals': len(state['files']), 'seeded': copied}
