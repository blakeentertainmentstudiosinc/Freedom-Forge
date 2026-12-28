"""Live CAK installation with *member-only* durable original-file backups.

A complete CAK is necessarily rebuilt in a disposable workspace for FDIR 9.9,
but only the touched original members and a restoration manifest are retained.
A temporary same-volume hard link (or rename fallback) protects activation; it
is removed immediately and is never a retained multi-gigabyte backup.
"""
import hashlib
import io
import json
import os
import shutil
import tempfile
import threading
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from engine.cak_inject import inject_archive, read_injection_zip, _good_path
from engine.cak_native import extract_entry, open_archive
from engine.mod_loader import require_closed_game

_install_lock = threading.RLock()


def _hash_file(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as fd:
        while chunk := fd.read(4 * 1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _sync_copy(source, target):
    with Path(source).open('rb') as read, Path(target).open('xb') as write:
        shutil.copyfileobj(read, write, 4 * 1024 * 1024)
        write.flush()
        os.fsync(write.fileno())


def _fingerprint(source):
    stat = source.stat()
    return (stat.st_size, stat.st_mtime_ns, stat.st_ino)


def _backup_directory(source, backup_root):
    path_id = hashlib.sha256(os.fsencode(source.resolve())).hexdigest()[:24]
    return Path(backup_root).resolve() / path_id


def _backups(source, backup_root):
    """Legacy full-CAK snapshots: readable for migration, NEVER created anew."""
    folder = _backup_directory(source, backup_root)
    if not folder.exists():
        return []
    result = []
    for meta in sorted(folder.glob('*.json')):
        try:
            record = json.loads(meta.read_text('utf-8'))
            candidate = folder / record['backupFile']
            if (record.get('source') == str(source.resolve()) and
                    candidate.is_file() and not candidate.is_symlink() and
                    candidate.parent == folder and candidate.name.endswith('.backup')):
                result.append((record, candidate))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return result


def _make_backup(source, backup_root, fingerprint):
    """Retained for loose-file installs. Do NOT call with CAK sources."""
    if Path(source).suffix.lower() == '.cak':
        raise ValueError('Full-CAK backup creation is disabled; use member backups')
    folder = _backup_directory(source, backup_root)
    folder.mkdir(parents=True, exist_ok=True)
    name = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '_' + uuid.uuid4().hex[:8]
    backed = folder / (name + '.backup')
    info = folder / (name + '.json')
    try:
        _sync_copy(source, backed)
        sha = _hash_file(backed)
        if _fingerprint(source) != fingerprint or sha != _hash_file(source):
            raise ValueError('The loose game file changed during backup')
        record = dict(source=str(Path(source).resolve()), backupFile=backed.name,
                      sha256=sha, bytes=backed.stat().st_size, createdUTC=name)
        _save_manifest(info, record)
        return backed, sha
    except BaseException:
        backed.unlink(missing_ok=True)
        raise


def _save_manifest(path, record):
    temp = path.with_name(path.name + '.tmp-' + uuid.uuid4().hex)
    try:
        with temp.open('x', encoding='utf-8') as out:
            json.dump(record, out, indent=2)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _member_backups(source, backup_root):
    """Committed per-injection manifests, in installation order."""
    folder = _backup_directory(source, backup_root)
    if not folder.exists():
        return []
    result = []
    for manifest in sorted(folder.glob('*/manifest.json')):
        try:
            record = json.loads(manifest.read_text('utf-8'))
            if (not manifest.is_symlink() and record.get('format') == 'forge-cak-assets-v1'
                    and record.get('source') == str(source.resolve())
                    and record.get('status') == 'installed'
                    and isinstance(record.get('entries'), list)):
                result.append((record, manifest))
        except (OSError, ValueError, TypeError):
            continue
    return result


def backup_status(source, backup_root):
    source = Path(source).resolve(strict=True)
    members = _member_backups(source, backup_root)
    old = _backups(source, backup_root)
    return dict(hasBackup=bool(members or old), backupCount=len(members) + len(old),
                originalBackup=str(members[0][1] if members else old[0][1]) if (members or old) else None,
                memberBackupCount=len(members), legacyFullCAKBackups=len(old))


def _oodle_dll(source):
    # The decoder refuses any other filename and only runs on Windows.
    for folder in (source.parent, *list(source.parents)[1:6]):
        dll = folder / 'oo2core_9_win64.dll'
        if dll.is_file():
            return dll
    return None


def _changed_names(source, replacement_id, zip_bytes):
    session = open_archive(source)
    if replacement_id is not None:
        if type(replacement_id) != int or not 0 <= replacement_id < len(session['files']):
            raise ValueError('Select a valid CAK member ID')
        item = session['files'][replacement_id]
        if not item.get('nameResolved') or not _good_path(item['name']):
            raise ValueError('Cannot safely identify the original CAK member path')
        return [item['name']]
    return [name for name, data in read_injection_zip(zip_bytes).values()]


def _capture_members(source, backup_root, names, fingerprint, *, before_sha):
    """Export only the currently live members that this injection will modify."""
    source = Path(source).resolve(strict=True)
    session = open_archive(source)
    existing = {f['name'].casefold(): f for f in session['files'] if f.get('nameResolved')}
    if len(existing) != sum(1 for f in session['files'] if f.get('nameResolved')):
        raise ValueError('CAK names are ambiguous; cannot create reliable member backups')
    if not names or any(not _good_path(n) for n in names) or len({n.casefold() for n in names}) != len(names):
        raise ValueError('Unsafe or duplicate changed CAK member paths')
    folder = _backup_directory(source, backup_root)
    folder.mkdir(parents=True, exist_ok=True)
    label = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '_' + uuid.uuid4().hex[:8]
    target = folder / label
    target.mkdir()
    record = dict(format='forge-cak-assets-v1', source=str(source), createdUTC=label,
                  archiveSha256Before=before_sha, status='prepared', entries=[])
    try:
        for name in names:
            old = existing.get(name.casefold())
            item = dict(path=old['name'] if old else name, present=old is not None)
            if old:
                if not old['extractable']:
                    raise ValueError('Cannot back up an external-reference CAK member')
                original, _ = extract_entry(session, old['id'], oodle_path=_oodle_dll(source))
                # Keep the relative directory structure, with a different leaf name.
                relative = Path(*old['name'].split('/'))
                backup_rel = relative.with_name(relative.name + '.forge-original')
                destination = target / backup_rel
                destination.parent.mkdir(parents=True, exist_ok=True)
                with destination.open('xb') as out:
                    out.write(original)
                    out.flush()
                    os.fsync(out.fileno())
                item.update(backupFile=backup_rel.as_posix(), bytes=len(original),
                            sha256=hashlib.sha256(original).hexdigest())
            record['entries'].append(item)
        if _fingerprint(source) != fingerprint or _hash_file(source) != before_sha:
            raise ValueError('CAK changed while exporting member backups; nothing was installed')
        manifest = target / 'manifest.json'
        _save_manifest(manifest, record)
        return manifest, record
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise


def _set_status(manifest, record, status):
    record['status'] = status
    _save_manifest(manifest, record)


def _verify_installed(source, expected_sha, expected_files):
    if _hash_file(source) != expected_sha:
        raise ValueError('Installed CAK differs from the verified rebuild')
    session = open_archive(source, with_names=False)
    if session['fileCount'] != expected_files:
        raise ValueError('Installed CAK directory verification failed')


def _activate(source, verified, expected_files, fingerprint, prepared_sha, *, backup_sha):
    """Atomic activation with zero-copy temporary rollback link (never retained)."""
    source = Path(source)
    if _fingerprint(source) != fingerprint or _hash_file(source) != backup_sha:
        raise ValueError('CAK changed during rebuild; no installation attempted')
    staged = source.with_name('.' + source.name + '.forge-install-' + uuid.uuid4().hex + '.tmp')
    recovery = source.with_name('.' + source.name + '.forge-recover-' + uuid.uuid4().hex + '.tmp')
    swapped = False
    moved = False
    safe_recovery_cleanup = True
    try:
        _sync_copy(verified, staged)
        if _hash_file(staged) != prepared_sha:
            raise ValueError('Staged CAK copy failed its SHA-256 check')
        if _fingerprint(source) != fingerprint:
            raise ValueError('Game CAK changed before activation')
        require_closed_game()
        try:
            os.link(source, recovery)  # NTFS hardlink shares the same bytes; no copy.
        except OSError:
            # On filesystems without hardlinks, retain the original by *move*.
            # The recovery file is temporary and the old bytes are not duplicated.
            os.replace(source, recovery)
            moved = True
        os.replace(staged, source)
        swapped = True
        _verify_installed(source, prepared_sha, expected_files)
    except BaseException:
        if moved or swapped:
            try:
                if _hash_file(recovery) != backup_sha:
                    raise ValueError('Temporary original CAK recovery failed verification')
                os.replace(recovery, source)
                if _hash_file(source) != backup_sha:
                    raise ValueError('Original CAK recovery verification failed')
            except BaseException as recovery_exc:
                safe_recovery_cleanup = False
                raise RuntimeError('CAK activation failed AND rollback failed; temporary original at: '
                                   + str(recovery)) from recovery_exc
        raise
    finally:
        staged.unlink(missing_ok=True)
        # Only remove the recovery file if the installed CAK is present.
        if safe_recovery_cleanup and source.is_file():
            recovery.unlink(missing_ok=True)


def _install_new(source, work, backup_root, *, replacement_id=None, payload=None,
                 zip_bytes=None, remove_names=None, names=None):
    source = Path(source).resolve(strict=True)
    before = _fingerprint(source)
    original_sha = _hash_file(source)
    with tempfile.TemporaryDirectory(prefix='.forge-cak-stage-', dir=work) as scratch:
        result = inject_archive(source, scratch, replacement_id=replacement_id,
                                payload=payload, zip_bytes=zip_bytes,
                                remove_names=remove_names, output_name=source.name)
        prepared = Path(result['path'])
        prepared_sha = _hash_file(prepared)
        changed = names or _changed_names(source, replacement_id, zip_bytes)
        if remove_names:
            changed = list(dict.fromkeys([*changed, *remove_names]))
        manifest, record = _capture_members(source, backup_root, changed, before,
                                            before_sha=original_sha)
        # Publish the small restorable backup *before* activation, so a power
        # loss between the atomic swap and return cannot strand a live mod.
        try:
            _set_status(manifest, record, 'installed')
            _activate(source, prepared, result['entryCount'], before, prepared_sha,
                      backup_sha=original_sha)
        except BaseException:
            # If automatic recovery itself failed, retain the member-backup
            # manifest so a repair attempt can use it; otherwise discard the
            # unsuccessful transaction from the restore history.
            if source.is_file() and _hash_file(source) == original_sha:
                _set_status(manifest, record, 'aborted')
            raise
    return dict(result, path=str(source), backupPath=str(manifest),
                backedUpFiles=len(record['entries']),
                backedUpBytes=sum(x.get('bytes', 0) for x in record['entries']),
                sourceSha256=original_sha, installedSha256=prepared_sha,
                sourceUnchanged=False, gameLoadTested=False, installed=True,
                mode='changed-member backups + verified live CAK activation',
                **backup_status(source, backup_root))


def inject_and_activate(source, working_dir, backup_root, *, replacement_id=None,
                        payload=None, zip_bytes=None):
    source = Path(source).resolve(strict=True)
    if not source.is_file() or source.suffix.casefold() != '.cak' or source.is_symlink():
        raise ValueError('Choose a regular installed CAK')
    with _install_lock:
        require_closed_game()
        work = Path(working_dir).resolve()
        work.mkdir(parents=True, exist_ok=True)
        return _install_new(source, work, backup_root, replacement_id=replacement_id,
                            payload=payload, zip_bytes=zip_bytes)


def _read_backup_members(manifest, record):
    entries = record['entries']
    if not entries:
        raise ValueError('Empty CAK asset-backup manifest')
    data = {}
    removed = []
    for item in entries:
        name = item['path']
        if not _good_path(name):
            raise ValueError('Unsafe CAK backup asset path')
        if item['present']:
            relative = item['backupFile']
            if not _good_path(relative) or not relative.endswith('.forge-original'):
                raise ValueError('Unsafe original asset backup path')
            candidate = (manifest.parent / relative).resolve()
            if (not candidate.is_relative_to(manifest.parent.resolve()) or not candidate.is_file()
                    or candidate.is_symlink()):
                raise ValueError('Original CAK member backup not found')
            blob = candidate.read_bytes()
            if hashlib.sha256(blob).hexdigest() != item['sha256'] or len(blob) != item['bytes']:
                raise ValueError('Original CAK member backup failed SHA-256 verification')
            data[name] = blob
        else:
            removed.append(name)
    return data, removed


def _restore_entries(source, record, manifest, work, backup_root):
    data, remove = _read_backup_members(manifest, record)
    session = open_archive(source)
    live = {f['name'].casefold(): f for f in session['files'] if f.get('nameResolved')}
    remove = [name for name in remove if name.casefold() in live]
    # Replace only what differs; members that already match are left alone.
    keep = {}
    for name, content in data.items():
        file = live.get(name.casefold())
        if file and file['expandedSize'] == len(content):
            # No decoding of unrelated Oodle entries is required.
            try:
                current, _ = extract_entry(session, file['id'], oodle_path=_oodle_dll(source))
                if current == content:
                    continue
            except ValueError:
                pass
        keep[name] = content
    if not keep and not remove:
        return dict(restored=True, unchanged=True, path=str(source), backupPath=str(manifest))
    buf = io.BytesIO()
    if keep:
        with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_STORED) as z:
            for name, blob in keep.items():
                z.writestr(name, blob)
    # All-added change sets use empty bytes with remove_names, not an empty ZIP.
    return _install_new(source, work, backup_root, zip_bytes=buf.getvalue(),
                        remove_names=remove, names=[*keep, *remove])


def restore_prior_snapshot(source, snapshot, working_dir, backup_root):
    """Revert exactly one batch, including removing members that were additions."""
    source = Path(source).resolve(strict=True)
    snapshot = Path(snapshot).resolve(strict=True)
    with _install_lock:
        require_closed_game()
        work = Path(working_dir).resolve()
        work.mkdir(parents=True, exist_ok=True)
        for record, manifest in _member_backups(source, backup_root):
            if snapshot == manifest.resolve():
                restored = _restore_entries(source, record, manifest, work, backup_root)
                return dict(restored, restored=True, path=str(source))
        # Existing v0.8.71 full-CAK backups remain recoverable; no new ones made.
        old = {p.resolve(): r for r, p in _backups(source, backup_root)}
        if snapshot not in old:
            raise ValueError('Rollback snapshot is not registered for this CAK')
        record = old[snapshot]
        if _hash_file(snapshot) != record['sha256']:
            raise ValueError('Legacy CAK backup failed SHA-256 verification')
        with tempfile.TemporaryDirectory(prefix='.forge-legacy-rollback-', dir=work) as scratch:
            rebuilt = Path(scratch) / source.name
            _sync_copy(snapshot, rebuilt)
            session = open_archive(rebuilt, with_names=False)
            _activate(source, rebuilt, session['fileCount'], _fingerprint(source),
                      record['sha256'], backup_sha=_hash_file(source))
        return dict(restored=True, path=str(source), sha256=record['sha256'])


def restore_original_archive(source, working_dir, backup_root):
    """Return all backed-up paths to their *earliest* originals, not whole CAKs."""
    source = Path(source).resolve(strict=True)
    if not source.is_file() or source.is_symlink() or source.suffix.casefold() != '.cak':
        raise ValueError('Choose a regular installed CAK')
    with _install_lock:
        require_closed_game()
        history = _member_backups(source, backup_root)
        legacy = _backups(source, backup_root)
        work = Path(working_dir).resolve()
        work.mkdir(parents=True, exist_ok=True)
        if legacy:
            restored = restore_prior_snapshot(source, legacy[0][1], work, backup_root)
            return dict(restored, **backup_status(source, backup_root))
        if not history:
            raise ValueError('No original member backups exist for this CAK')
        earliest = {}
        for record, manifest in history:
            for entry in record['entries']:
                earliest.setdefault(entry['path'].casefold(), (entry, manifest))
        members = []
        with tempfile.TemporaryDirectory(prefix='.forge-cak-restore-members-', dir=work) as temp:
            aggregate = Path(temp) / 'manifest.json'
            combined = dict(entries=[])
            # Save the verified original members in a temporary tree; source
            # manifests remain the permanent user-owned backups.
            for entry, src_manifest in earliest.values():
                if entry['present']:
                    content, _ = _read_backup_members(src_manifest, {'entries': [entry]})
                    name = entry['path']
                    relative = Path(*name.split('/')).with_name(Path(name).name + '.forge-original')
                    dest = aggregate.parent / relative
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(content[name])
                    members.append(dict(entry, backupFile=relative.as_posix()))
                else:
                    members.append(entry)
            combined['entries'] = members
            restored = _restore_entries(source, combined, aggregate, work, backup_root)
        return dict(restored, restored=True, path=str(source),
                    **backup_status(source, backup_root))
