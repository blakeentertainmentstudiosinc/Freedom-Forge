"""Verified, persistent *original* WWE workshop payloads, independent of BakeMe.

Only requested JSFB/SDB/ADEF members are cached. Archive directory headers are
stored separately in CatalogStore. No game files are written or modified.
"""
import hashlib
import json
import os
import tempfile
import threading
import time
from pathlib import Path

CACHE_VERSION = 1
# Increment when the live SDB extraction/validation algorithm is corrected.
SDB_DECODER_VERSION = 'native-sdb-062'
EXTENSIONS = {'.jsfb', '.sdb', '.adefs'}
MAX_BYTES = 256 * 1024 * 1024
BAD_SDB_RETRY_SECONDS = 15 * 60


class CachedExtractionError(ValueError):
    """An unchanged archive member was previously found undecodable."""


class ExtractedAssetCache:
    def __init__(self, assets):
        self.assets = assets
        self.root = Path(assets.manager.directory) / 'extracted_game_assets'
        self.lock = threading.RLock()
        self.key_locks = {}
        self.counts = {'hits': 0, 'misses': 0, 'saved': 0, 'invalidated': 0, 'known_invalid_sdb': 0}

    def status(self):
        with self.lock:
            return dict(self.counts, location=str(self.root), mode='requested JSFB/SDB/ADEF only')

    def lock_for(self, archive, index):
        key = (self.assets.manager.db.get('game_path'), archive, index)
        with self.lock:
            if key not in self.key_locks:
                self.key_locks[key] = threading.RLock()
            return self.key_locks[key]

    def descriptor(self, archive, index):
        """A hit requires both a matching catalog entry and current CAK stat.

        This deliberately never opens or decodes the CAK directory on a hit.
        """
        if type(index) is not int or index < 0:
            return None
        game_root = self.assets.manager.db.get('game_path', '')
        if not game_root:
            return None
        row = self.assets.catalog.archive_entry(archive, index, game_root)
        if not row or not row['extractable']:
            return None
        suffix = Path(row['path'].replace('\\', '/')).suffix.casefold()
        if suffix not in EXTENSIONS or not 0 < row['bytes'] <= MAX_BYTES:
            return None
        try:
            st = self.assets.path(archive).stat()
        except (OSError, ValueError):
            return None
        if (st.st_size, st.st_mtime_ns) != (row['archive_size'], row['archive_mtime']):
            return None
        return {'version': CACHE_VERSION, 'root': str(Path(game_root).resolve()),
                'archive': archive, 'archive_size': st.st_size, 'archive_mtime': st.st_mtime_ns,
                'index': index, 'path': row['path'], 'expanded_size': row['bytes'],
                'hash': row['hash'], 'decoder': SDB_DECODER_VERSION if suffix == '.sdb' else ''}

    def paths(self, descriptor):
        root_id = hashlib.sha256(descriptor['root'].encode('utf-8')).hexdigest()[:20]
        identity = json.dumps(descriptor, sort_keys=True, separators=(',', ':')).encode('utf-8')
        key = hashlib.sha256(identity).hexdigest()
        folder = self.root / root_id
        return folder / (key + '.bin'), folder / (key + '.json'), folder / (key + '.error.json')

    def _read_metadata(self, path, descriptor):
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 4096:
                return None
            record = json.loads(path.read_text('utf-8'))
            return record if record.get('source') == descriptor else None
        except (OSError, ValueError, TypeError):
            return None

    def read(self, descriptor):
        payload_path, meta_path, error_path = self.paths(descriptor)
        problem = self._read_metadata(error_path, descriptor)
        if problem and problem.get('error'):
            # Failed decoding is not a persistent asset. A corrected game DLL,
            # helper, or extraction environment may succeed with the same CAK.
            # Legacy v0.8.60 diagnostics without a timestamp expire immediately.
            age = time.time() - problem.get('recorded_at', 0)
            if 0 <= age < BAD_SDB_RETRY_SECONDS:
                with self.lock:self.counts['known_invalid_sdb'] += 1
                raise CachedExtractionError('SDB decode retry paused temporarily: '
                                            + str(problem['error'])[:220])
            try:error_path.unlink(missing_ok=True)
            except OSError:pass
        record = self._read_metadata(meta_path, descriptor)
        if record:
            try:
                if payload_path.is_symlink():
                    raise ValueError('Linked cache payload')
                if payload_path.stat().st_size != record['bytes'] or record['bytes'] != descriptor['expanded_size']:
                    raise ValueError('Cache payload size changed')
                raw = payload_path.read_bytes()
                if hashlib.sha256(raw).hexdigest() != record['sha256']:
                    raise ValueError('Cache digest mismatch')
                with self.lock:
                    self.counts['hits'] += 1
                return raw, descriptor['path'].replace('\\', '/').rsplit('/', 1)[-1]
            except (OSError, ValueError, KeyError, TypeError):
                with self.lock:
                    self.counts['invalidated'] += 1
                for path in (payload_path, meta_path):
                    try: path.unlink(missing_ok=True)
                    except OSError: pass
        with self.lock:
            self.counts['misses'] += 1
        return None

    @staticmethod
    def _atomic_write(path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.forge-', delete=False) as out:
                temp = Path(out.name)
                out.write(content)
            os.replace(temp, path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)

    def save(self, descriptor, raw):
        if len(raw) != descriptor['expanded_size'] or not 0 < len(raw) <= MAX_BYTES:
            return False
        if descriptor['path'].replace('\\', '/').lower().endswith('.sdb'):
            from .sdb_tdb import validate_sdb_container
            validate_sdb_container(raw)
        payload_path, meta_path, error_path = self.paths(descriptor)
        try:
            self._atomic_write(payload_path, raw)
            self._atomic_write(meta_path, json.dumps({
                'source': descriptor, 'bytes': len(raw),
                'sha256': hashlib.sha256(raw).hexdigest()}, separators=(',', ':')).encode('utf-8'))
            error_path.unlink(missing_ok=True)
            with self.lock: self.counts['saved'] += 1
            return True
        except OSError:
            # Cache failure must not prevent the source from loading.
            return False

    def record_bad_sdb(self, descriptor, exception):
        if not descriptor['path'].replace('\\', '/').lower().endswith('.sdb'):
            return
        # Never memorialize missing DLLs, permission errors or helper timeouts.
        reason = str(exception)
        if ('not a valid decoded SDB' not in reason and
                'not decoded into a valid SDB container' not in reason and
                'Invalid SDB header/bounds' not in reason):
            return
        _, _, error_path = self.paths(descriptor)
        try:
            self._atomic_write(error_path, json.dumps({'source': descriptor, 'error': reason[:220],
                                                       'recorded_at': time.time()},
                                                       separators=(',', ':')).encode('utf-8'))
        except OSError:
            pass
