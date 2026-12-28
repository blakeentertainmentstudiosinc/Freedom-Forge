"""Read-only PE metadata and string clues for a connected WWE 2K26 executable.

This is NOT a decompiler or a memory layout database. Static strings, sections,
and registered ADEF callbacks are clues, not verified gameplay addresses.
"""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

GAME_EXECUTABLE = 'WWE2K26_x64.exe'
TERMS = (b'stamina', b'reversal', b'exhaust', b'fatigue', b'grapple',
         b'ragdoll', b'damage', b'collision', b'hknpragdoll')
MAX_FILE_BYTES = 4 * 1024 ** 3
SCAN_BUDGET_BYTES = 80 * 1024 * 1024


def source_exe(game_root):
    if not game_root:
        return None
    root = Path(game_root)
    if not root.is_dir():
        return None
    candidate = root / GAME_EXECUTABLE
    return candidate if candidate.is_file() else None


def _pe_info(file):
    file.seek(0)
    header = file.read(4096)
    if len(header) < 256 or header[:2] != b'MZ':
        raise ValueError('The selected game executable is not a Windows PE file.')
    pe = struct.unpack_from('<I', header, 0x3c)[0]
    if pe < 64 or pe > 2048 or pe + 24 > len(header) or header[pe:pe+4] != b'PE\x00\x00':
        raise ValueError('The game executable has an invalid PE header.')
    machine, sections = struct.unpack_from('<HH', header, pe + 4)
    optional_size = struct.unpack_from('<H', header, pe + 20)[0]
    opt = pe + 24
    if machine != 0x8664 or struct.unpack_from('<H', header, opt)[0] != 0x20b:
        raise ValueError('Expected the 64-bit WWE 2K26 Windows executable.')
    if not (1 <= sections <= 96) or opt + optional_size + 40 * sections > len(header):
        raise ValueError('The executable section table is unavailable.')
    image_base = struct.unpack_from('<Q', header, opt+24)[0]
    image_size = struct.unpack_from('<I', header, opt+56)[0]
    table = []
    for i in range(sections):
        start = opt + optional_size + 40 * i
        name = header[start:start+8].split(b'\x00')[0].decode('ascii', errors='replace')
        virtual_size, rva, raw_size, offset = struct.unpack_from('<IIII', header, start+8)
        table.append({'name':name, 'rva':f'0x{rva:x}', 'virtual_bytes':virtual_size,
                      'file_offset':offset,'file_bytes':raw_size})
    return {'architecture':'x86-64', 'image_base':f'0x{image_base:x}',
            'image_size':image_size,'sections':table}


def registered_handlers():
    loc = Path(__file__).with_name('forge_adef_event_map.json')
    if not loc.is_file():
        return []
    data = json.loads(loc.read_text(encoding='utf8'))
    entries = data.get('return_addresses',{})
    terms = ('stamina', 'reversal','damage', 'ragdoll','collision')
    return [{'name':v['name'], 'callback_rva':v.get('callback_rva'),
             'classification':'ADEF event callback map',
             'verification':'static callback association only; not a memory variable or confirmed runtime execution'}
            for address,v in sorted(entries.items())
            if v.get('name') and any(t in v['name'].casefold() for t in terms)]


def analyze(game_root, max_scan_bytes=SCAN_BUDGET_BYTES):
    source = source_exe(game_root)
    if not source:
        raise ValueError('Connect your WWE 2K26 game folder in Mod Profiles first; WWE2K26_x64.exe was not found.')
    size = source.stat().st_size
    if not 256 <= size <= MAX_FILE_BYTES:
        raise ValueError('Unexpected game EXE size; analysis stopped.')
    budget = min(int(max_scan_bytes), SCAN_BUDGET_BYTES)
    if budget < 1024:
        raise ValueError('Invalid analysis scan budget.')
    counts = {t.decode():0 for t in TERMS}
    examples = []
    with source.open('rb') as f:
        pe = _pe_info(f)
        # Read only non-executable PE regions up to a total fixed budget. Game
        # binaries can contain hundreds of MiB of opaque/obfuscated data.
        sections = sorted(pe['sections'], key=lambda s: (s['name'].lower() not in ('.debug$p','.rdata','.data','.arch'), s['file_offset']))
        left = budget
        for sec in sections:
            if left <= 0:
                break
            offset = sec['file_offset']
            n = min(sec['file_bytes'], left, size-offset)
            if offset < 0 or n <= 0:
                continue
            f.seek(offset)
            read = 0
            tail = b''
            while read < n:
                block = f.read(min(2*1024*1024, n-read))
                if not block:break
                joined = tail+block
                low = joined.lower()
                for term in TERMS:
                    position = 0
                    while True:
                        i = low.find(term,position)
                        if i < 0:break
                        position = i+len(term)
                        # Ignore matches wholly contained in the boundary overlap.
                        if i < len(tail) and i+len(term) <= len(tail):continue
                        counts[term.decode()] += 1
                        if len(examples) < 60:
                            text = joined[max(0,i-24):min(len(joined),i+len(term)+40)]
                            visible = ''.join(chr(b) if 32 <= b < 127 else '.' for b in text)
                            examples.append({'term':term.decode(), 'section':sec['name'],
                                             'file_offset':offset+read-len(tail)+i,
                                             'context':visible})
                tail = joined[-48:]
                read += len(block)
            left -= read
        f.seek(0)
        digest = hashlib.sha256()
        while block := f.read(4*1024*1024):
            digest.update(block)
    reference=json.loads(Path(__file__).with_name('forge_adef_event_map.json').read_text(encoding='utf8'))
    reference_match=(digest.hexdigest()==reference.get('reference_executable_sha256'))
    return {'source':str(source),'bytes':size,'sha256':digest.hexdigest(),
            'callback_map_reference_matches':reference_match,
            'pe':pe,'scanned_bytes':budget-left, 'keywords':counts,
            'examples':examples,'adef_event_candidates':registered_handlers(),
            'confidence':'PE sections and matching ASCII bytes are observed; gameplay meanings, offsets, and live values are unverified.',
            'next_step':'Run read-only live scans during offline gameplay and confirm candidates through repeatable stamina consumption and recovery.'}
