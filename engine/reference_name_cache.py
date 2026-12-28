"""Persistent decoded-name index for the verified read-only reference ENG.sdb.

The live CAK strings still take precedence. Store parsed display names only;
never stage or bake this reference file into a WWE profile.
"""
import gzip
import hashlib
import json
import os
import tempfile
from pathlib import Path

VERSION = 'wwe2k26-reference-names-v1'


def read_names(reference, data_directory, parser):
    reference = Path(reference)
    raw = reference.read_bytes()
    if len(raw) > 96 * 1024 * 1024:
        raise ValueError('Reference SDB exceeds supported size limit')
    digest = hashlib.sha256(raw).hexdigest()
    cache_dir = Path(data_directory) / 'decoded_reference_names'
    path = cache_dir / (digest + '.json.gz')
    try:
        if path.is_symlink() or path.stat().st_size > 48 * 1024 * 1024:
            raise ValueError('Unsafe reference-name cache')
        with gzip.open(path, 'rt', encoding='utf-8') as fp:
            obj = json.load(fp)
        if obj.get('version') != VERSION or obj.get('sha256') != digest:
            raise ValueError('Reference-name cache version changed')
        if not isinstance(obj.get('names'), dict) or not obj['names']:
            raise ValueError('Empty cached names')
        result = {int(k): v for k, v in obj['names'].items()
                  if isinstance(v, str) and v}
        if len(result) != len(obj['names']):
            raise ValueError('Malformed reference-name cache entry')
        return result
    except (OSError, EOFError, ValueError, TypeError, KeyError):
        pass
    parsed = parser(raw, 'sdb')
    result = {e['guid']: e['text'].strip() for e in parsed['entries']
              if e.get('text', '').strip()}
    if result:
        temp = None
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=cache_dir, prefix='.names-', delete=False) as fp:
                temp = Path(fp.name)
                with gzip.GzipFile(fileobj=fp, mode='wb', compresslevel=3) as compressor:
                    compressor.write(json.dumps({'version': VERSION, 'sha256': digest, 'names': result},
                                                separators=(',', ':')).encode('utf-8'))
            os.replace(temp, path)
        except OSError:
            pass
        finally:
            if temp is not None:temp.unlink(missing_ok=True)
    return result
