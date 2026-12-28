"""Profile-scoped native PropSet staging and discovered prop-design profiles.

Only small user-authored prop profiles are read; CAK content is never cached.
"""
from pathlib import Path
import os
import re
import uuid

PROP_SET_DIR = Path('bakeMe') / 'Environment' / 'PropsSet'
PROFILE_LOCATIONS = (
    Path('PropProfiles'), Path('Props') / 'Profiles', Path('bakeMe') / 'Environment' / 'PropsSet',
)


def prop_name(name):
    if not isinstance(name, str) or not re.fullmatch(r'PropsSet_[A-Za-z0-9_-]{1,120}\.jsfb', name, re.I):
        raise ValueError('Select a valid PropsSet_*.jsfb filename')
    return name


def _propset_folder(profile_dir, bakeme=None):
    # bakeme: the active profile's BakeMe folder (ModManager.profile_bakeme()),
    # which for the Custom profile is the real BakeMe found on this PC.
    root = Path(bakeme) if bakeme is not None else Path(profile_dir) / 'bakeMe'
    return root / 'Environment' / 'PropsSet'


def stage_prop_set(profile_dir, name, data, bakeme=None):
    """Stage a validated PropSet payload under the active profile only."""
    name = prop_name(name)
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ValueError('Prop set is empty')
    dest = _propset_folder(profile_dir, bakeme)
    dest.mkdir(parents=True, exist_ok=True)
    if dest.is_symlink():
        raise ValueError('Prop set output folder cannot be a symbolic link')
    file = dest / name
    if file.is_symlink():
        raise ValueError('Prop set output cannot be a symbolic link')
    temp = dest / ('.' + name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        temp.write_bytes(data)
        os.replace(temp, file)
    finally:
        temp.unlink(missing_ok=True)
    return {'path': str(file), 'relative_path': (PROP_SET_DIR / name).as_posix(), 'bytes': len(data), 'name': name}


def staged_prop_sets(profile_dir, bakeme=None):
    folder = _propset_folder(profile_dir, bakeme)
    if not folder.is_dir() or folder.is_symlink():
        return []
    return [{'path': (PROP_SET_DIR / p.name).as_posix(), 'name': p.name, 'source': 'profile', 'bytes': p.stat().st_size}
            for p in sorted(folder.iterdir()) if p.is_file() and not p.is_symlink()
            and re.fullmatch(r'PropsSet_[A-Za-z0-9_-]{1,120}\.jsfb', p.name, re.I)]


def read_staged_prop_set(profile_dir, name, bakeme=None):
    name = prop_name(name)
    folder = _propset_folder(profile_dir, bakeme)
    path = folder / name
    if folder.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError('PropSet is not staged in the active profile')
    return path.read_bytes()


def _profile_location(profile_dir, dirname, bakeme=None):
    if bakeme is not None and Path(dirname).parts[:1] == ('bakeMe',):
        return Path(bakeme).joinpath(*Path(dirname).parts[1:])
    return Path(profile_dir) / dirname


def detected_prop_profiles(profile_dir, bakeme=None):
    """Discover user-created .propsprofile files in explicit profile directories."""
    entries = []
    for dirname in PROFILE_LOCATIONS:
        folder = _profile_location(profile_dir, dirname, bakeme)
        if not folder.is_dir() or folder.is_symlink():
            continue
        for path in sorted(folder.iterdir()):
            if len(entries) >= 300: break
            if path.is_file() and not path.is_symlink() and path.suffix.lower() == '.propsprofile' and path.stat().st_size <= 2_000_000:
                entries.append({'name':path.name, 'path':(dirname / path.name).as_posix(), 'bytes':path.stat().st_size})
    return entries


def read_prop_profile(profile_dir, relative_path, bakeme=None):
    rows = detected_prop_profiles(profile_dir, bakeme)
    if not any(item['path'] == relative_path for item in rows):
        raise ValueError('Profile file not found in the active Forge profile')
    parts = Path(relative_path)
    return (_profile_location(profile_dir, parts.parent, bakeme) / parts.name).read_bytes()
