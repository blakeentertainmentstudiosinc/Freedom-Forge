"""Read-only, bounded CAK/FDIR header inspection for Freedom Forge.

FDIR v9.9 game CAK headers are encrypted. This module intentionally does not
claim to enumerate, decrypt, decompress, or play the archive's contents.
Unverified offsets/crypto must not be exposed as valid game assets.
"""
from pathlib import Path
from hashlib import sha256
import struct

HEADER_SAMPLE = 256
FDIR_V9_HEADER_SIZE = 0x5c


def inspect_cak(path):
    file = Path(path)
    if file.suffix.casefold() != '.cak' or not file.is_file() or file.is_symlink():
        raise ValueError('Choose a regular .cak archive')
    size = file.stat().st_size
    if size < 8:
        raise ValueError('CAK file is truncated before its FDIR header')
    with file.open('rb') as f:
        head = f.read(HEADER_SAMPLE)
        f.seek(max(0, size - HEADER_SAMPLE))
        tail = f.read(HEADER_SAMPLE)
    magic = head[:4].decode('ascii', errors='replace')
    major, minor, flags = struct.unpack_from('<BBH', head, 4)
    is_fdir = head[:4] == b'FDIR'
    version = f'{major}.{minor}' if is_fdir else None
    newer = (major,minor) >= (8,7)
    header_protected = bool(flags & 0x8000) if newer and is_fdir else None
    archive_type = (flags >> 8) & 0x7f if newer and is_fdir else None
    minimum = FDIR_V9_HEADER_SIZE if major >= 9 else 0x58
    valid_length = size >= minimum
    supported = is_fdir and valid_length and (major,minor)==(9,9)
    if not is_fdir:
        state = 'invalid-signature'
        note = 'Not an FDIR archive. No CAK entries have been read.'
    elif not valid_length:
        state = 'truncated-header'
        note = f'FDIR header is shorter than the expected {minimum} bytes. File may be incomplete.'
    elif supported and header_protected:
        state = 'protected-v9.9'
        note = ('Verified FDIR v9.9 header with directory encryption enabled. '
                'Forge cannot yet decrypt its catalog or extract contained clips; '
                'raw archive bytes are not motion tracks. No game file was modified.')
    elif supported:
        state = 'v9.9-unverified-directory'
        note = 'FDIR v9.9 container identified. Directory decoding is not verified; no clip entries are claimed.'
    else:
        state = 'unimplemented-version'
        note = f'FDIR v{version} identified, but this version has no verified native directory decoder.'
    return {
        'name':file.name,'bytes':size,'magic':magic,'fdir_header':is_fdir,
        'version':version,'version_major':major if is_fdir else None,
        'version_minor':minor if is_fdir else None,
        'raw_flags':f'0x{flags:04X}' if is_fdir else None,
        'header_encrypted':header_protected,
        'archive_type':archive_type,'expected_header_bytes':minimum if is_fdir else None,
        'valid_header_length':valid_length if is_fdir else False,
        'status':state,'header_hex':head.hex(' '),'tail_hex':tail.hex(' '),
        'header_sha256':sha256(head).hexdigest(),
        'tail_sha256':sha256(tail).hexdigest(),
        'supported_extraction':False,'supported_baking':False,
        'contents_indexed':False,'motion_playback':False,'clip_count':None,
        'note':note,
    }
