"""Ephemeral desktop-picked file staging for the Game Files batch injector.

All paths are validated game-relative TARGETS, never paths on the visitor's disk.
No uploaded bytes enter the permanent Exports folder or any live game file before
an explicit batch install, and the existing all-or-nothing CAK/loose installer owns
backup, verification, and rollback.
"""
import re
import tempfile
import threading
import time
import uuid
from contextlib import closing
from pathlib import Path

from engine.cak_inject import MAX_ITEM, MAX_UPLOAD
from engine.game_batch_inject import _map_targets, _BLOCKED_SUFFIXES
from engine.mod_manager import relative

_LOCK = threading.RLock()
_SESSIONS = {}
_TTL = 30 * 60
_MAX_SESSIONS = 5


def _prune():
    now = time.monotonic()
    for token, session in list(_SESSIONS.items()):
        if now - session['touched'] > _TTL:
            _SESSIONS.pop(token)['temp'].cleanup()


def matching_pc_targets(assets, files):
    """List eligible installed targets. Ambiguous filename-only selections stay unselected."""
    if not isinstance(files, list) or len(files) > 100:
        raise ValueError('Select up to 100 PC files')
    _map_targets(assets, [])  # Confirms that the index belongs to the installed game.
    with closing(assets.catalog.connect()) as db:
        all_paths = [r[0] for r in db.execute('SELECT path FROM entries UNION SELECT path FROM loose')]
    # Only compare against the catalog; never trust a user-given target or basename.
    by_basename = {}
    for path in all_paths:
        if Path(path).suffix.lower() in _BLOCKED_SUFFIXES:
            continue
        by_basename.setdefault(path.casefold().rsplit('/', 1)[-1], []).append(path)
    results = []
    matched_paths = set()
    for item in files:
        if not isinstance(item, dict):
            raise ValueError('Invalid PC file selection')
        name = item.get('name', '')
        hint = item.get('relative', '') or name
        if not isinstance(name, str) or not isinstance(hint, str):
            raise ValueError('Invalid PC filename')
        # A folder selection may include hierarchy; individual selections have only a basename.
        safe_name = relative(name)
        if '/' in safe_name or '\\' in name:
            raise ValueError('PC filename must not include directories')
        safe_hint = relative(hint)
        if safe_hint.split('/')[-1].casefold() != safe_name.casefold():
            raise ValueError('PC folder path must end in the selected filename')
        # Folder-picking APIs include the chosen top-level folder. Strip *only*
        # as many leading components as needed to match the indexed game path.
        # This retains the longest meaningful relative path for duplicate names.
        components = safe_hint.casefold().split('/')
        same_name = by_basename.get(safe_name.casefold(), [])
        choices = []
        for i in range(len(components)):
            hint_tail = '/'.join(components[i:])
            choices = [p for p in same_name if p.casefold() == hint_tail or
                       p.casefold().endswith('/'+hint_tail)]
            if choices:
                break
        matched_paths.update(choices)
        results.append({'name': safe_name, 'relative': safe_hint, '_matches': choices})
    # A single indexed mapping query for the whole picker, not one scan per PC file.
    mapped = _map_targets(assets, sorted(matched_paths)) if matched_paths else {}
    for result in results:
        ready = sorted((x for x in result.pop('_matches') if mapped[x]['status'] == 'ready'), key=str.casefold)
        result.update(targets=ready[:200], truncated=len(ready) > 200,
                      suggested=ready[0] if len(ready) == 1 else '')
    return {'rows': results}


def start_pc_batch(assets):
    _map_targets(assets, [])
    with _LOCK:
        _prune()
        if len(_SESSIONS) >= _MAX_SESSIONS:
            raise ValueError('Too many PC selections in progress; close an older injection dialog')
        token = uuid.uuid4().hex
        temp = tempfile.TemporaryDirectory(prefix='forge-pc-inject-')
        _SESSIONS[token] = dict(temp=temp, files={}, root=assets.manager.db['game_path'],
                                touched=time.monotonic(), bytes=0)
        return {'batch': token}


def _checked_session(assets, token):
    if not isinstance(token, str) or not re.fullmatch('[0-9a-f]{32}', token):
        raise ValueError('Invalid PC injection session')
    session = _SESSIONS.get(token)
    if session is None:
        raise ValueError('PC selection expired; choose the files again')
    if session['root'] != assets.manager.db['game_path']:
        raise ValueError('Game installation changed; choose the files again')
    session['touched'] = time.monotonic()
    return session


def stage_pc_file(assets, token, target, data):
    with _LOCK:
        _prune()
        session = _checked_session(assets, token)
        target = relative(target)
        if not 0 < len(data) <= MAX_ITEM:
            raise ValueError('Replacement must be 1–64 MiB')
        if target.casefold() in {p.casefold() for p in session['files']}:
            raise ValueError('This destination was already selected: ' + target)
        if len(session['files']) >= 100 or session['bytes'] + len(data) > MAX_UPLOAD:
            raise ValueError('PC batch exceeds 100 files or 96 MiB')
        mapping = _map_targets(assets, [target])
        item = mapping[target]
        if item['status'] != 'ready':
            raise ValueError(target + ': ' + item['reason'])
        root = Path(session['temp'].name).resolve()
        path = root / target
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as output:
            output.write(data)
            output.flush()
        session['files'][target] = len(data)
        session['bytes'] += len(data)
        return {'target': target, 'bytes': len(data), 'staged': len(session['files'])}


def get_pc_batch(assets, token):
    with _LOCK:
        _prune()
        session = _checked_session(assets, token)
        return Path(session['temp'].name), list(session['files'])


def discard_pc_batch(token):
    with _LOCK:
        session = _SESSIONS.pop(token, None)
        if session:
            session['temp'].cleanup()
        return {'discarded': bool(session)}
