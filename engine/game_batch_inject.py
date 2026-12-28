"""Batch install edited exports with member-only CAK and loose-file backups.

The game-file index is the only source of target identities: no guessing archive
names, and no basename-only matching. Each CAK is rebuilt once for the batch.
"""
import hashlib
import io
import os
import tempfile
import threading
import uuid
import zipfile
from pathlib import Path
from contextlib import closing

from engine.cak_inject import MAX_ITEM, MAX_UPLOAD
from engine.cak_deploy import (inject_and_activate, restore_prior_snapshot,
                               _make_backup, _fingerprint, _hash_file,
                               _sync_copy)
from engine.mod_loader import require_closed_game
from engine.mod_manager import relative
from engine.workspace import BASE

_lock = threading.RLock()
_BLOCKED_SUFFIXES = {'.cak','.pac','.exe','.dll','.dlp','.bat','.ps1','.com','.cmd'}


def _checked_export(base, name):
    """Only regular paths physically contained in Exports, no symlink traversal."""
    path = base / relative(name)
    if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(base):
        raise ValueError('Edited export does not exist under Exports: ' + name)
    node = path.parent
    while node != base:
        if node.is_symlink():
            raise ValueError('Export contains a symlink directory: ' + name)
        node = node.parent
    return path


def _map_targets(assets, names):
    root = str(Path(assets.manager.db['game_path']).resolve())
    if not root or not Path(root).is_dir():
        raise ValueError('Connect your WWE 2K26 game folder first')
    with assets.lock:
        if assets.job['root'] != assets.manager.db['game_path'] or assets._cak_index['phase']!='ready':
            raise ValueError('Game file locations are still indexing. Refresh and try again.')
    with closing(assets.catalog.connect()) as db:
        if db.execute("SELECT value FROM meta WHERE key='root'").fetchone() != (assets.manager.db['game_path'],):
            raise ValueError('File index is not associated with this game installation')
        targets={}
        for name in names:
            entries=db.execute('''SELECT archive,id,path,extractable FROM entries
                                  WHERE path=? COLLATE NOCASE''',(name,)).fetchall()
            loose=db.execute('SELECT path FROM loose WHERE path=? COLLATE NOCASE',(name,)).fetchall()
            total=len(entries)+len(loose)
            if total!=1:
                reason='Not indexed in the installed game' if not total else 'Ambiguous path in multiple CAKs/loose files'
                targets[name]=dict(status='unavailable',reason=reason)
            elif entries:
                archive,ident,actual,extractable=entries[0]
                if not extractable:
                    targets[name]=dict(status='unavailable',reason='External-reference CAK entries cannot be replaced')
                else:
                    targets[name]=dict(status='ready',source='cak',archive=archive,id=ident,path=actual)
            else:
                targets[name]=dict(status='ready',source='loose',path=loose[0][0])
            if Path(name).suffix.lower() in _BLOCKED_SUFFIXES:
                targets[name]=dict(status='unavailable',reason='Archive, executable and hook files require their own installer')
    return targets


def list_edited_exports(assets, export_root=None):
    """Return only paths with a direct unambiguous indexed installation target."""
    base=Path(export_root or BASE/'Exports').resolve()
    if not base.is_dir():return dict(rows=[],total=0,ready=0)
    files=[]
    # os.walk without following symlinks; never return forged symlink exports.
    for folder, dirs, names in os.walk(base, followlinks=False):
        dirs[:]=[d for d in dirs if not (Path(folder)/d).is_symlink() and not (Path(folder)==base and d.casefold()=='named')]
        for name in names:
            candidate=Path(folder)/name
            if candidate.is_symlink() or not candidate.is_file():continue
            rel=candidate.relative_to(base).as_posix()
            try:relative(rel)
            except ValueError:continue
            files.append(rel)
            if len(files)>5000:raise ValueError('Too many exports; move old export folders out of Exports')
    files.sort(key=str.casefold)
    mapping=_map_targets(assets,files) if files else {}
    rows=[]
    for name in files:
        item=mapping[name]
        if item['status']!='ready':continue
        candidate=_checked_export(base,name)
        if candidate.stat().st_size>MAX_ITEM:continue
        rows.append(dict(name=name,bytes=candidate.stat().st_size,**item))
    return dict(rows=rows,total=len(rows),ready=len(rows))


def _restore_loose(source, snapshot, original_hash):
    require_closed_game()
    staged=source.with_name('.'+source.name+'.forge-loose-recover-'+uuid.uuid4().hex)
    try:
        _sync_copy(snapshot,staged)
        if _hash_file(staged)!=original_hash:raise RuntimeError('Loose file rollback hash mismatch')
        os.replace(staged,source)
        if _hash_file(source)!=original_hash:raise RuntimeError('Loose file rollback verification failed')
    finally:
        staged.unlink(missing_ok=True)


def _install_loose(source, data, backup_root):
    """Original snapshot is durable and verified before the live file changes."""
    before=_fingerprint(source)
    original_hash=_hash_file(source)
    backup,sha=_make_backup(source,backup_root,before)
    if sha!=original_hash:raise ValueError('Loose file changed before backup')
    staged=source.with_name('.'+source.name+'.forge-loose-install-'+uuid.uuid4().hex)
    installed=False
    try:
        with staged.open('xb') as fd:
            fd.write(data);fd.flush();os.fsync(fd.fileno())
        target_hash=hashlib.sha256(data).hexdigest()
        if _hash_file(staged)!=target_hash or _fingerprint(source)!=before:
            raise ValueError('Loose file modified during staging')
        require_closed_game()
        os.replace(staged,source);installed=True
        if _hash_file(source)!=target_hash:raise ValueError('Live loose file differs from staged replacement')
    except BaseException:
        if installed:_restore_loose(source,backup,sha)
        raise
    finally:
        staged.unlink(missing_ok=True)
    return backup,sha


def inject_edited_exports(assets, names, export_root=None, backup_root=None, work_root=None,
                          pc_root=None, pc_names=None):
    """Inject selected exported files live, rolling back each prior successful write on failure."""
    pc_names = pc_names or []
    if not isinstance(names,list) or not isinstance(pc_names,list) or not 1<=len(names)+len(pc_names)<=100 or any(not isinstance(n,str) for n in names+pc_names):
        raise ValueError('Select 1–100 edited export or PC files')
    if pc_names and pc_root is None:
        raise ValueError('PC replacement files were not staged')
    if len(set(n.casefold() for n in names+pc_names))!=len(names)+len(pc_names):
        raise ValueError('Duplicate export paths are not supported')
    base=Path(export_root or BASE/'Exports').resolve()
    backup_root=Path(backup_root or BASE/'Backups').resolve()
    work_root=Path(work_root or BASE/'Exports'/'Archives').resolve()
    with _lock:
        require_closed_game()
        mapping=_map_targets(assets,names+pc_names)
        assets_by_archive={};loose=[];total=0
        for name in names+pc_names:
            item=mapping[name]
            if item['status']!='ready':raise ValueError(name+': '+item['reason'])
            file=_checked_export(Path(pc_root).resolve() if name in pc_names else base,name)
            size=file.stat().st_size
            if not 0<size<=MAX_ITEM:raise ValueError(name+': replacement must be 1–64 MiB')
            total+=size
            if total>MAX_UPLOAD:raise ValueError('Batch exceeds 96 MiB. Inject smaller batches.')
            contents=file.read_bytes()
            source=assets.path(item['archive'] if item['source']=='cak' else item['path'])
            if item['source']=='cak':
                assets_by_archive.setdefault(item['archive'],[]).append((item,contents,source))
            else:
                loose.append((item,contents,source))
        # Validate every indexed ID and game source before changing any file.
        for archive, rows in assets_by_archive.items():
            session=assets.cak_open(archive)
            for item,data,_ in rows:
                index=item['id']
                if not 0<=index<len(session['files']) or session['files'][index]['name'].casefold()!=item['path'].casefold():
                    raise ValueError(item['path']+': the installed CAK changed; refresh file locations')
        undo=[];completed=[]
        try:
            for archive,rows in assets_by_archive.items():
                with io.BytesIO() as blob:
                    with zipfile.ZipFile(blob,'w',compression=zipfile.ZIP_STORED) as z:
                        for item,data,_ in rows:z.writestr(item['path'],data)
                    result=inject_and_activate(rows[0][2],work_root,backup_root/'CAK',zip_bytes=blob.getvalue())
                undo.append(('cak',rows[0][2],Path(result['backupPath']),result['sourceSha256']))
                completed.append(dict(archive=archive,files=len(rows),backupPath=result['backupPath']))
            for item,data,source in loose:
                snapshot,sha=_install_loose(source,data,backup_root/'Loose')
                undo.append(('loose',source,snapshot,sha))
                completed.append(dict(looseFile=item['path'],backupPath=str(snapshot)))
        except BaseException as exc:
            failed=[]
            for kind,source,snapshot,sha in reversed(undo):
                try:
                    if kind=='cak':restore_prior_snapshot(source,snapshot,work_root,backup_root/'CAK')
                    else:_restore_loose(source,snapshot,sha)
                except BaseException as rollback_error:
                    failed.append(f'{source}: {rollback_error} (verified snapshot at {snapshot})')
            if failed:
                raise RuntimeError('Batch install failed AND rollback needs manual recovery: '+'; '.join(failed)) from exc
            raise
        return dict(installed=True,files=len(names)+len(pc_names),archives=len(assets_by_archive),
                    looseFiles=len(loose),backups=completed,gameLoadTested=False,
                    message='Live batch installed; original changed assets retained, not full CAK copies')
