"""Manage opt-in local/offline WWE 2K26 ADEF trace instrumentation.

The native recorder is experimental. The engine keeps the observer separate from
profile deployments; it never modifies CAKs or the game executable on disk.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from .workspace import BASE
from .mod_loader import require_closed_game, validate_dll
from .forge_adef_trace_decode import HEADER, RECORD, decode, write

NAME = 'forge_adef_trace.dlp'
STATUS = 'forge_adef_trace_status.txt'
CAPTURE = 'forge_adef_trace.bin'
MAX_CAPTURE_BYTES = 40 * 1024 * 1024
NATIVE = BASE / 'resources' / 'mod_loader' / NAME
MAP = BASE / 'engine' / 'forge_adef_event_map.json'


def _root(manager):
    path = manager.db.get('game_path') or ''
    if not path:
        raise ValueError('Connect your WWE 2K26 game folder first.')
    root = Path(path).resolve()
    if not (root / 'WWE2K26_x64.exe').is_file():
        raise ValueError('The configured game folder is missing WWE2K26_x64.exe.')
    return root


def _plugin_paths(manager):
    root = _root(manager)
    plugins = root / 'plugins'
    if plugins.is_symlink():
        raise ValueError('The game plugins directory cannot be a symbolic link.')
    for name in (NAME, STATUS, CAPTURE):
        if (plugins / name).is_symlink():
            raise ValueError('A trace file is a symbolic link; refusing to follow it.')
    return root, plugins


def _sha(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b''):
            h.update(chunk)
    return h.hexdigest()


def _running():
    if os.name != 'nt':
        return None
    import subprocess
    try:
        result = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq WWE2K26_x64.exe', '/FO', 'CSV', '/NH'],
                                capture_output=True, text=True, timeout=8, creationflags=0x08000000)
        return 'wwe2k26_x64.exe' in result.stdout.casefold() if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _status_text(path):
    if not path.is_file():
        return ''
    return path.read_text(encoding='utf-8', errors='replace')[-4096:]


def _capture_details(path):
    if not path.is_file():
        return {'available': False, 'bytes': 0, 'complete_records': 0, 'partial_bytes': 0}
    size = path.stat().st_size
    ok = False
    if HEADER.size <= size <= MAX_CAPTURE_BYTES:
        with path.open('rb') as f:
            header = f.read(HEADER.size)
        try:
            magic, ver, rec_size, *_ = HEADER.unpack(header)
            ok = magic == b'FADEFT01' and ver == 1 and rec_size == RECORD.size
        except (ValueError, TypeError):
            pass
    return {'available': True, 'valid': ok, 'bytes': size,
            'complete_records': (size - HEADER.size)//RECORD.size if ok else 0,
            'partial_bytes': (size - HEADER.size)%RECORD.size if ok else 0}



# 0.8.74: Resolve recorded state hashes against the EXACT ADEF source currently
# loaded by the Animation workshop. Catalog association is not playback proof.
LADDER_FALL_KEY = '0xa0c3c7cba043ebb1'


def resolve_state(animations, requested_key):
    """Return authoritative ADEF state/group names without touching live memory.

    No fallback to a built-in guessed name: an unmatched hash remains unresolved.
    Groups expose a bounded preview of their member states and their CLIP refs.
    """
    from .bxml import fnv1a64
    if not isinstance(requested_key, str):
        raise ValueError('State hash must be a hexadecimal string')
    try:
        key = requested_key.strip().lower()
        if not key.startswith('0x') or not 1 <= len(key[2:]) <= 16 or any(c not in '0123456789abcdef' for c in key[2:]):
            raise ValueError()
        value = int(key, 16)
    except ValueError:
        raise ValueError('Enter a 64-bit hexadecimal state hash, for example 0xa0c3c7cba043ebb1')
    normalized = f'0x{value:016x}'
    snapshot = animations.status()
    if snapshot['phase'] != 'ready':
        return {'hash': normalized, 'status': 'adef_not_loaded', 'source_status': snapshot['phase'],
                'source': snapshot.get('source'), 'matches': [],
                'note': 'Open or load your installed wwe.adefs in Forge first. No name was inferred.'}
    with animations.lock:
        matches = list(animations.index.get(value, []))
        result = []
        for match in matches[:25]:
            # Check string/hash coherence before presenting a catalog identity.
            name = match['name']
            if fnv1a64(name) != value:
                continue
            member_clips = []
            if match['kind'] == 'group':
                pending = [match['offset']]
                visited = set()
                while pending and len(member_clips) < 24 and len(visited) < 128:
                    off = pending.pop(0)
                    if off in visited:
                        continue
                    visited.add(off)
                    r = animations.records.get(off)
                    if r is None:
                        continue
                    if r['kind'] == 'state':
                        clip = animations.edits.get(off, {}).get('clip', r.get('clip', {}))
                        member_clips.append({'name': r['name'], 'clip_name': clip.get('clip_name'),
                                             'framecount': clip.get('framecount'), 'definition': r['definition']})
                    else:
                        for member in animations.group_members.get(off, ()):
                            # The group stores its members as the same 64-bit state keys.
                            pending.extend(child['offset'] for child in animations.index.get(member, []))
            clip = animations.edits.get(match['offset'], {}).get('clip', match.get('clip', {}))
            result.append({'name': name, 'kind': match['kind'], 'definition': match['definition'],
                           'offset': match['offset'], 'clip_name': clip.get('clip_name'),
                           'framecount': clip.get('framecount'), 'member_clips': member_clips})
        # A runtime hash can be referenced by a named group even when no state
        # with that hash exists in this source. Expose those incoming routes
        # without inventing an identity for the unresolved target.
        incoming_groups = []
        for off, members in animations.group_members.items():
            if value in members:
                r = animations.records.get(off)
                if r is not None and r['kind'] == 'group':
                    incoming_groups.append({'name': r['name'], 'offset': off,
                                            'definition': r['definition']})
            if len(incoming_groups) >= 100:
                break
        return {'hash': normalized, 'status': 'matched' if result else 'not_in_loaded_adef',
                'matches': result, 'inbound_groups': incoming_groups,
                'source_status': 'ready', 'source': snapshot.get('source'),
                'source_sha256': snapshot.get('sha256'), 'truncated': len(matches) > len(result),
                'note': 'A catalog association is NOT confirmation that a CLIP actually played.' if result else
                        'No name in the currently loaded ADEF hashes to this key; the live game might use a different ADEF source or another execution path.'}


def _resolve_recorded_events(decoded, animations):
    """Enrich a decoded capture with exact loaded-ADEF catalog matches.

    Always keep every raw observed key; unknowns are never invented or dropped.
    """
    distinct = sorted({e['requested_state_key'] for e in decoded['events'] if e.get('requested_state_key')})
    resolved = {key: resolve_state(animations, key) for key in distinct}
    for ev in decoded['events']:
        key = ev.get('requested_state_key')
        if not key:
            continue
        info = resolved[key]
        hits = info['matches']
        ev['catalog_resolution_status'] = info['status']
        ev['catalog_state_name'] = hits[0]['name'] if len(hits) == 1 else None
        ev['catalog_clip_name'] = hits[0]['clip_name'] if len(hits) == 1 else None
        ev['catalog_framecount'] = hits[0]['framecount'] if len(hits) == 1 else None
        ev['active_clip_confirmed'] = False
    decoded['catalog_resolutions'] = resolved
    decoded['catalog_note'] = 'Resolved catalog definitions are NOT verified active CLIP playback or successful animation transitions.'
    return resolved


def status(manager):
    if not manager.db.get('game_path'):
        return {'connected': False, 'installed': False, 'running': _running(),
                'message': 'Connect the WWE 2K26 folder first.'}
    root, plugins = _plugin_paths(manager)
    installed = (plugins/NAME).is_file()
    ours = installed and _sha(plugins/NAME) == _sha(NATIVE)
    log = _status_text(plugins/STATUS)
    return {'connected': True, 'game_path': str(root),
            'installed': installed, 'matches_bundled': bool(ours), 'running': _running(),
            'loader_ready': (root/'dinput8.dll').is_file() and (plugins/'cakehook.dlp').is_file(),
            'status_text': log, 'state_hook_ok': 'PLAYSTATE_HOOK_OK' in log,
            'event_hook_ok': 'EVENT_HELPER_HOOK_OK' in log,
            'capture': _capture_details(plugins/CAPTURE),
            'output_folder': str((BASE/'Exports'/'Reports'/'ADEF_Trace').resolve()),
            'limitations': 'Hook checks observe requests/context checks, not guaranteed events or active CLIP IDs. Offline-only instrumentation.'}


def install(manager):
    require_closed_game()
    root, plugins = _plugin_paths(manager)
    if not (root/'dinput8.dll').is_file() or not (plugins/'cakehook.dlp').is_file():
        raise ValueError('Install the CakeHook game loader from Mod profiles first.')
    if not NATIVE.is_file():
        raise ValueError('Bundled ADEF trace plugin is missing.')
    validate_dll(NATIVE.read_bytes())
    plugins.mkdir(parents=True,exist_ok=True)
    dest = plugins/NAME
    if dest.exists():
        if not dest.is_file() or _sha(dest)!=_sha(NATIVE):
            raise ValueError('An unfamiliar ADEF trace plugin is already installed. It was not overwritten.')
        return status(manager)
    tmp = plugins/(NAME + '.forge-install-' + uuid.uuid4().hex[:8])
    try:
        shutil.copyfile(NATIVE,tmp)
        if _sha(tmp)!=_sha(NATIVE):
            raise ValueError('ADEF trace plugin copy verification failed.')
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return status(manager)


def remove(manager):
    require_closed_game()
    _, plugins = _plugin_paths(manager)
    dest=plugins/NAME
    if dest.exists():
        if not dest.is_file() or _sha(dest)!=_sha(NATIVE):
            raise ValueError('Installed observer differs from this Forge build; it was not removed.')
        dest.unlink()
    # Preserve recordings and status until the user explicitly exports/deletes them.
    return status(manager)


def recent(manager, limit=80, animations=None):
    limit=max(1,min(int(limit),250))
    _,plugins=_plugin_paths(manager)
    path=plugins/CAPTURE
    detail=_capture_details(path)
    if not detail.get('valid'):
        return {'events': [], 'capture': detail, 'warning': 'No valid capture is available yet.'}
    count=detail['complete_records']
    if not count:
        return {'events': [], 'capture': detail}
    mapping=json.loads(MAP.read_text(encoding='utf-8'))['return_addresses']
    with path.open('rb') as f:
        header=f.read(HEADER.size)
        magic, version, rec_size, base, state_rva, guard_rva=HEADER.unpack(header)
        start=max(0, count-limit)
        f.seek(HEADER.size + start * RECORD.size)
        rows=[]
        for _ in range(start, count):
            raw=f.read(RECORD.size)
            if len(raw)!=RECORD.size:
                break
            seq,qpc,tick,ret,obj,key,actor,kind,passed,tid,_=RECORD.unpack(raw)
            rva=ret-base if ret>=base else 0
            match=mapping.get(f'{rva:x}') if kind==2 else None
            rows.append({'sequence':seq,'time_ms':tick,
                'event_kind':'PLAYSTATE_REQUEST' if kind==1 else 'HANDLER_CONTEXT_CHECK' if kind==2 else 'UNKNOWN',
                'registered_handler':match['name'] if match else None,
                'handler_check_passed':bool(passed) if kind==2 else None,
                'actor_index':actor if kind==1 and actor!=0xffffffff else None,
                'requested_state_key':f'0x{key:x}' if kind==1 else None,
                'return_rva':f'0x{rva:x}', 'thread_id':tid})
    if animations is not None and animations.status()['phase'] == 'ready':
        names = {}
        for row in rows:
            key = row.get('requested_state_key')
            if not key:
                continue
            if key not in names:
                names[key] = resolve_state(animations, key)
            hits = names[key]['matches']
            row['catalog_state_name'] = hits[0]['name'] if len(hits) == 1 else None
            row['catalog_clip_name'] = hits[0]['clip_name'] if len(hits) == 1 else None
            row['catalog_resolution_status'] = names[key]['status']
    return {'events':rows,'capture':detail,'note':'Entries are observations, not verified effects or active CLIP IDs.',
            'catalog_ready': bool(animations and animations.status()['phase'] == 'ready')}


def export(manager, animations=None):
    _,plugins=_plugin_paths(manager)
    source=plugins/CAPTURE
    detail=_capture_details(source)
    if not detail.get('valid'):
        raise ValueError('No valid ADEF recording has been created yet. Start an offline match with the observer installed.')
    # Close the game before a final, consistent export; a running logger may
    # otherwise add records while the decoder reads the input file.
    require_closed_game()
    target_root=(BASE/'Exports'/'Reports'/'ADEF_Trace').resolve()
    target_root.mkdir(parents=True,exist_ok=True)
    now=datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
    dest=target_root/(now+'_'+uuid.uuid4().hex[:6])
    dest.mkdir()
    archive=target_root/(dest.name+'.zip')
    try:
        raw_dest=dest/CAPTURE
        shutil.copyfile(source,raw_dest)
        parsed=decode(raw_dest)
        resolutions=_resolve_recorded_events(parsed, animations) if animations is not None else {}
        # A focused investigator report is included even if the target remains unknown.
        target = resolutions.get(LADDER_FALL_KEY) or (resolve_state(animations,LADDER_FALL_KEY) if animations is not None else {'status':'adef_not_loaded','matches':[]})
        ladder_rows=[{'elapsed_ms': ev['elapsed_ms'], 'sequence': ev['sequence'],
                      'actor_index': ev['actor_index'], 'return_rva': ev['return_rva']}
                     for ev in parsed['events'] if (ev.get('requested_state_key') or '').lower()==LADDER_FALL_KEY]
        (dest/'Ladder_Fall_State_Resolution.json').write_text(json.dumps({
            'target':target,'observed_requests':ladder_rows,
            'warning':'ADEF catalog association only; active CLIP execution requires a validated playback-binding observer.'},indent=2),encoding='utf-8')
        out=dest/'Forge_ADEF_Timeline.json'
        csv=write(parsed,out)
        report={'capture_records':parsed['records'], 'sequence_gaps':parsed['sequence_gaps'],
                'state_requests':sum(1 for ev in parsed['events'] if ev['event_kind']=='PLAYSTATE_REQUEST'),
                'handler_context_checks':sum(1 for ev in parsed['events'] if ev['event_kind']=='HANDLER_CONTEXT_CHECK'),
                'hook_status':_status_text(plugins/STATUS),'limitations':parsed['limitations'],
                'recorded_file_sha256':_sha(raw_dest),
                'resolved_state_keys':sum(1 for r in resolutions.values() if r['status']=='matched'),
                'unresolved_state_keys':sum(1 for r in resolutions.values() if r['status']!='matched'),
                'ladder_fall_resolution':target['status'],
                'catalog_source':animations.status().get('source') if animations is not None else None}
        (dest/'Trace_Summary.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for file in sorted(dest.iterdir()):
                z.write(file,arcname=file.name)
        return {'exported':True,'zip_path':str(archive),'folder':str(dest),**report}
    except Exception:
        archive.unlink(missing_ok=True)
        shutil.rmtree(dest,ignore_errors=True)
        raise
