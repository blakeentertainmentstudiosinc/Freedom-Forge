"""Validate managed application sources and isolate per-release Python bytecode.
Profiles, BakeMe, mods, exports, settings and game catalogs are never touched.
"""
import hashlib
from pathlib import Path
import sys

def is_managed_application_file(name):
    relative=Path(name)
    return (name=='update_preflight.py' or
        name.startswith('engine/') and relative.suffix=='.py' or
        name.startswith('web/') and '/vendor/' not in name and relative.suffix in ('.js','.css','.html') or
        name=='web/props/assets/preview-bodies.json' or
        name.startswith('desktop/') and relative.suffix in ('.cs','.ps1') or
        name in ('forge.py','forge_bootstrap.py','forge_gui_entry.py',
            'Support/Refresh_Release_Manifest.py','Support/TEST_UPDATE_PREFLIGHT.py'))

def managed_application_paths(root):
    root=Path(root)
    paths={root/'update_preflight.py',root/'forge.py',root/'forge_bootstrap.py',root/'forge_gui_entry.py',
        root/'Support'/'Refresh_Release_Manifest.py',root/'Support'/'TEST_UPDATE_PREFLIGHT.py',
        root/'web'/'props'/'assets'/'preview-bodies.json'}
    paths.update((root/'engine').rglob('*.py'))
    paths.update(path for path in (root/'web').rglob('*')
        if path.is_file() and path.suffix in ('.js','.css','.html') and '/vendor/' not in path.as_posix())
    paths.update(path for path in (root/'desktop').rglob('*')
        if path.is_file() and path.suffix in ('.cs','.ps1'))
    return paths

def prepare_update_runtime(root):
    root=Path(root).resolve();manifest=root/'SHA256SUMS.txt'
    if not manifest.is_file():raise RuntimeError('Freedom Forge cannot verify this installation because SHA256SUMS.txt is missing. Close Forge, extract a complete release into a new folder, then copy its application files over this folder with overwrite. Keep user_data, Profiles, Cache, and Exports.')
    data=manifest.read_bytes();errors=[]
    for line in data.decode('utf-8').splitlines():
        if not line.strip():continue
        digest,name=line.split('  ',1);relative=Path(name)
        if relative.is_absolute() or '..' in relative.parts:raise RuntimeError('Invalid application update manifest')
        if not is_managed_application_file(name):continue
        path=root/relative
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:errors.append(name)
    listed={Path(line.split('  ',1)[1]).as_posix() for line in data.decode('utf-8').splitlines() if line.strip()}
    errors.extend(path.relative_to(root).as_posix() for path in managed_application_paths(root)
        if path.relative_to(root).as_posix() not in listed)
    if errors:raise RuntimeError('Freedom Forge detected mixed or incomplete application files: '+', '.join(errors[:8])+'. Close every Forge window. Extract a complete release into a new folder, then copy its application files over this folder with overwrite. Keep user_data, Profiles, Cache, and Exports. Start Forge again after copying.')
    # Older releases bundled a codec beside forge.py. It is not redistributed
    # anymore: remove ONLY that fingerprinted old release file. Never touch
    # game-installation files or user-provided replacement codecs.
    legacy=root/'oo2core_9_win64.dll'
    if legacy.is_file():
        try:
            if hashlib.sha256(legacy.read_bytes()).hexdigest()=='8595a4795f1e0c7f548598f3e2aa528b6be5456c6d934c665182eaecb04156c0':
                legacy.unlink()
        except OSError:
            # Read-only folders may need the owner to remove the old copy.
            pass
    cache_root=root/'Cache'/'Python';current=hashlib.sha256(data).hexdigest()[:16]
    prune_stale_bytecode(cache_root,current)
    sys.pycache_prefix=str(cache_root/current)
    return sys.pycache_prefix

def prune_stale_bytecode(cache_root,current):
    """Remove bytecode folders left by earlier manifests. Only 16-hex-digit
    folder names directly under Cache/Python are considered; anything else
    (and the current release's folder) is left alone."""
    import shutil
    try:entries=list(Path(cache_root).iterdir())
    except OSError:return
    for entry in entries:
        name=entry.name
        if name==current or len(name)!=16 or any(c not in '0123456789abcdef' for c in name):continue
        if entry.is_dir() and not entry.is_symlink():shutil.rmtree(entry,ignore_errors=True)
