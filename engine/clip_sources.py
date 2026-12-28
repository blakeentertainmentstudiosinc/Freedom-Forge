"""Source-aware WWE clip reference matching and CAK header diagnostics.

This module deliberately does NOT manufacture 2K26 FDIR 9.9 directory
entries or decode animations. Its purpose is to connect actual ADEF
clip references to actual loose/extracted assets, and collect small,
reproducible CAK format evidence without reading whole game archives.
"""
from pathlib import Path
import hashlib
import re

CLIP_EXTENSIONS = {'.clip', '.clips', '.anm', '.anms'}
TOKEN_IN_BRACKETS = re.compile(r'\[\s*([0-9a-fA-F]+)\s*\]')
MOTION_AREA = re.compile(r'MotionArea_(\d+)_(\d+)\.clips$', re.I)


def reference_ids(clip_name):
    """Resolve identity hypotheses; the real member header must confirm each hash."""
    from .skel_native import bone_hash
    reference=str(clip_name or '').replace('\\','/').strip().strip('\0')
    if not reference or reference.casefold() in ('none','0'):
        return []
    token=re.sub(r'\.clips?$', '',reference.rsplit('/',1)[-1],flags=re.I)
    result=[]
    try:
        if token.startswith('0x'):result.append(int(token,16))
        elif len(token)==16 and all(c in '0123456789abcdefABCDEF' for c in token):result.append(int(token,16))
        elif token.isdecimal() and len(token)>=17:result.append(int(token))
    except ValueError:pass
    # Native clip names such as 14100a080 use the same case-sensitive FNV hash
    # as the game loader. Name/path variants are accepted only on a header hit.
    result.extend(bone_hash(s) for s in dict.fromkeys([reference,token]))
    return [f'{x:016x}' for x in dict.fromkeys(result) if 0<=x<2**64]


def canonical(value):
    if not isinstance(value, (str, int)):
        return ''
    return str(value).replace('\\', '/').strip().strip('\0').casefold()


def candidate_clips(clip_name, files, limit=50):
    """Match source clip references, never equate a numeric range with a file.

    `files` is from the game-root scan; only loose/extracted files may be used.
    ADEF strings that match a hash inside a `Clip #.. [hash].clip`
    source receive the stronger `embedded-id` confidence. Numeric motion
    area ranges are presented as suggestions, never as verified references.
    """
    reference = canonical(clip_name)
    if not reference or reference in ('none', '0'):
        return {'reference': clip_name, 'total': 0, 'rows': [], 'status': 'no clip reference'}
    filename = reference.rsplit('/', 1)[-1]
    token = filename.removesuffix('.clip').removesuffix('.clips')
    matches = []
    for row in files:
        path = canonical(row.get('path', ''))
        if Path(path).suffix not in CLIP_EXTENSIONS:
            continue
        base = path.rsplit('/', 1)[-1]
        strength, rank = None, 100
        if '/' in reference and (path == reference or path.endswith('/' + reference)):
            strength, rank = 'exact-path', 0
        elif base == filename:
            strength, rank = 'exact-filename', 1
        elif token and TOKEN_IN_BRACKETS.search(base) and TOKEN_IN_BRACKETS.search(base).group(1).casefold() == token:
            strength, rank = 'embedded-id', 2
        else:
            area = MOTION_AREA.fullmatch(base)
            if area and token.isdecimal() and int(area.group(1)) <= int(token) <= int(area.group(2)):
                strength, rank = 'range-candidate', 9
        if strength:
            matches.append((rank, path, {'path': row['path'], 'bytes': row.get('bytes', 0),
                                         'match': strength, 'verified': rank <= 2}))
    matches.sort(key=lambda item: (item[0], item[1]))
    return {'reference': clip_name, 'total': len(matches), 'rows': [m[2] for m in matches[:limit]],
            'status': ('verified-name-match' if matches and matches[0][0] <= 2
                       else 'candidates-only' if matches else 'not-found'),
            'note': ('A filename or embedded ID match identifies a source candidate, not a validated bone animation. '
                     'A range match does not prove the selected motion exists in that collection.')}


def cak_probe(path):
    """Inspect a CAK without loading the archive or guessing encrypted entries."""
    from engine.cak_registry import inspect_cak
    return inspect_cak(path)
