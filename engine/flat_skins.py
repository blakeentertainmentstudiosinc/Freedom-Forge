"""Flat-color replacement textures for converted low-poly models.

The low-poly MCDs keep their original material names and UV channels, so the
game resolves the original per-character `<material>_color.tex` payloads. This
tool rebuilds those color maps as solid fills of their own average color:

- Scans `Profiles/<profile>/bakeMe/Characters/*/*/*.mcd` for material names.
- Resolves each material's color texture by searching the install CAKs
  directly in the recovered loader search order (first archive wins).
- Extracts the headerless BC1 payload, decodes every block, averages the
  opaque texels, and re-encodes a full-length flat payload (same block format
  and byte count, so the game's dimension/mip bookkeeping stays valid).
- Bakes the replacements into one overlay CAK for the game's `mods/` folder.

Normal maps (`_nrm`/`_normal`, BC5) are left untouched by default: they still
follow the preserved UVs. Textures that actually use 1-bit alpha (BC1 blocks
with the transparent palette index) are also left untouched by default, since
a solid fill cannot keep their cut-outs.
"""
import argparse
import io
import json
import re
import struct
import sys
import uuid
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

DEFAULT_CAK = 'Forge_FlatSkins.cak'
INSTALL_ARCHIVE_ORDER = [0, 1, 2, 3, 50, 60, 61, 51, 52, 56, 57, 58, 100, 80, 90]


def decode_bc1_block(block):
    """Decode one 8-byte BC1 block into 16 texels: (r, g, b) or None (transparent)."""
    c0, c1 = struct.unpack_from('<HH', block, 0)
    indices = struct.unpack_from('<I', block, 4)[0]

    def expand(value):
        r = (value >> 11) & 31
        g = (value >> 5) & 63
        b = value & 31
        return (r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2)

    a, b = expand(c0), expand(c1)
    if c0 > c1:
        c2 = tuple((x * 2 + y) // 3 for x, y in zip(a, b))
        c3 = tuple((x + y * 2) // 3 for x, y in zip(a, b))
        palette = (a, b, c2, c3)
    else:
        c2 = tuple((x + y) // 2 for x, y in zip(a, b))
        palette = (a, b, c2, None)
    return [palette[(indices >> (2 * i)) & 3] for i in range(16)]


def encode_565(rgb):
    r = min(31, round(rgb[0] * 31 / 255))
    g = min(63, round(rgb[1] * 63 / 255))
    b = min(31, round(rgb[2] * 31 / 255))
    return r << 11 | g << 5 | b


def flat_bc1_payload(data):
    """Return (payload, info): rebuild a BC1 payload as one flat color."""
    if not data or len(data) % 8:
        return None, {'reason': 'not a multiple of 8-byte BC1 blocks'}
    total = [0, 0, 0]
    opaque = 0
    transparent = 0
    blocks = len(data) // 8
    for i in range(blocks):
        for texel in decode_bc1_block(data[i * 8:i * 8 + 8]):
            if texel is None:
                transparent += 1
            else:
                total[0] += texel[0]; total[1] += texel[1]; total[2] += texel[2]
                opaque += 1
    if not opaque:
        return None, {'reason': 'fully transparent BC1 payload'}
    average = tuple(value / opaque for value in total)
    color = encode_565(average)
    flat = struct.pack('<HH', color, color) + b'\0' * 4
    return flat * blocks, {'blocks': blocks, 'average': [round(v) for v in average],
                           'transparent_texels': transparent}


def mcd_material_names(data):
    """Read just the TEXT/MTL! material names; tolerates imperfect payloads."""
    from engine import mcd_codec
    if data[:8] != b'MCD!\x04\x00\x00\x00':
        raise ValueError('invalid MCD magic')
    if data[12:20] != b'MDL!MDL!' and data[12:20] in mcd_codec.WRAPPER_TAGS:
        marker = mcd_codec._find_inner_stream(data)
        if marker is None:
            raise ValueError('embedded MDL stream not found')
        data = data[:12] + data[marker:]
    pos = 52
    text = table = None
    while pos + 8 <= len(data):
        tag = data[pos:pos + 4]
        size = struct.unpack_from('<I', data, pos + 4)[0]
        start, end = pos + 8, pos + 8 + size
        if end > len(data):
            break
        if tag == b'TEXT' and text is None:
            text = (start, end)
        elif tag == b'MTL!' and table is None:
            table = (start, end)
        pos = end
        if tag == b'END!':
            break
    if not text or not table:
        raise ValueError('MCD lacks TEXT or MTL! chunk')
    start, end = text
    count = struct.unpack_from('<I', data, start)[0]
    offsets = [struct.unpack_from('<I', data, start + 4 + 4 * i)[0] for i in range(count)]
    base = start + 4 + 4 * count
    strings = []
    for offset in offsets:
        at = base + offset
        stop = data.find(b'\0', at, end)
        if stop < 0:
            raise ValueError('unterminated MCD string')
        strings.append(data[at:stop].decode('utf-8'))
    names = []
    start, end = table
    count = struct.unpack_from('<I', data, start)[0]
    cursor = start + 4
    for _ in range(min(count, 65535)):
        index = struct.unpack_from('<H', data, cursor)[0]
        cursor += 6
        if 0 <= index < len(strings) and strings[index] not in names:
            names.append(strings[index])
    return names


class ArchiveSet:
    """Open the install CAKs once and resolve paths in loader search order."""

    def __init__(self, game, oodle):
        from engine import cak_native
        self._cak_native = cak_native
        self._oodle = str(oodle)
        self.order = []
        self.sessions = {}
        self.leaves = {}
        for number in INSTALL_ARCHIVE_ORDER:
            path = game / ('bakedfile%02d.cak' % number)
            if not path.is_file():
                continue
            try:
                session = cak_native.open_archive(path, with_names=True)
            except Exception as error:
                print('skip %s: %s' % (path.name, error), file=sys.stderr)
                continue
            hashes = {}
            for item in session['files']:
                member_hash = item.get('hash')
                if member_hash:
                    hashes.setdefault(member_hash.lower(), item)
            self.sessions[number] = session
            self.leaves[number] = hashes
            self.order.append(number)

    def texture_path(self, character, outfit, leaf):
        return 'Characters/%s/%s/Textures/%s' % (character, outfit, leaf)

    def find_hash(self, path):
        """Resolve a texture by its asset hash (fnv1a64 of the lowercase .tex
        path) in loader search order. Returns (archive number, entry, hash)."""
        from engine.bxml import fnv1a64
        member_hash = '%016x' % fnv1a64(path.lower())
        for number in self.order:
            entry = self.leaves[number].get(member_hash)
            if entry is not None:
                return number, entry, member_hash
        return None, None, member_hash

    def extract(self, number, entry):
        out = self._cak_native.extract_entry(self.sessions[number], entry['id'],
                                             oodle_path=self._oodle)
        return out[0] if isinstance(out, tuple) else out


def bake_me_profiles():
    profiles = BASE / 'Profiles'
    found = {path for path in profiles.glob('*/bakeMe/Characters') if path.is_dir()}
    # A Custom profile may use the real BakeMe found on this PC (bakeme_path).
    try:
        import json
        db = json.loads((BASE / 'user_data' / 'manager.json').read_text(encoding='utf-8'))
        for record in db.get('profiles', {}).values():
            linked = record.get('bakeme_path')
            if linked and (Path(linked) / 'Characters').is_dir():
                found.add(Path(linked) / 'Characters')
    except (OSError, ValueError):
        pass
    return sorted(found)


def mcd_files(characters_root):
    return sorted(path for path in characters_root.rglob('*.mcd') if path.is_file())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--game', default=None, help='game install root (default: auto-detect via mods folder)')
    parser.add_argument('--profile', default=None, help='profile name under Profiles/ (default: every bakeMe profile)')
    parser.add_argument('--out', default=None, help='output CAK path (default: <game>/mods/Forge_FlatSkins.cak)')
    parser.add_argument('--include-detail', action='store_true',
                        help='also flatten non-color BC1 maps (_flush/_flow/_rai)')
    parser.add_argument('--include-alpha', action='store_true',
                        help='also flatten textures whose BC1 blocks use the transparent index')
    parser.add_argument('--dry-run', action='store_true', help='report only; write nothing')
    options = parser.parse_args(argv)

    from engine import cak_baker, mcd_codec  # noqa: F401  (mcd_codec via helper)

    game = Path(options.game) if options.game else None
    if game is None:
        # Default to the WWE 2K26 install used by this workspace.
        candidate = Path(r'C:/Program Files (x86)/Steam/steamapps/common/WWE 2K26')
        if not candidate.is_dir():
            raise SystemExit('Pass --game with the WWE 2K26 install root')
        game = candidate
    archives = ArchiveSet(game, game / 'oo2core_9_win64.dll')
    if not archives.order:
        raise SystemExit('No readable bakedfile CAKs under ' + str(game))

    profiles = ([BASE / 'Profiles' / options.profile / 'bakeMe' / 'Characters']
                if options.profile else bake_me_profiles())
    profiles = [path for path in profiles if path.is_dir()]
    if not profiles:
        raise SystemExit('No bakeMe character profiles found under Profiles/')

    targets = {}            # tex path -> payload bytes
    report = {'textures': [], 'skipped': [], 'models': []}
    seen_paths = set()

    for characters_root in profiles:
        for mcd_path in mcd_files(characters_root):
            try:
                names = mcd_material_names(mcd_path.read_bytes())
            except Exception as error:
                report['skipped'].append({'mcd': str(mcd_path), 'reason': str(error)})
                continue
            names = [name.split(':', 1)[0] for name in names]
            wanted = {name.lower() for name in names if name}
            character = mcd_path.parent.parent.name
            outfit = mcd_path.parent.name
            report['models'].append({'mcd': str(mcd_path), 'character': character,
                                     'outfit': outfit, 'materials': names})
            # The game nests the attire directory a second time for material
            # and texture assets (Characters/.../<outfit>/Characters/.../Textures/).
            for suffix in ('color', 'flush', 'flow', 'rai'):
                if suffix != 'color' and not options.include_detail:
                    continue
                for name in sorted(wanted):
                    leaf = '%s_%s.tex' % (name, suffix)
                    path = archives.texture_path(character, outfit, leaf)
                    number, entry, member_hash = archives.find_hash(path)
                    if number is None:
                        continue
                    if member_hash in seen_paths:
                        continue
                    seen_paths.add(member_hash)
                    archive_name = 'bakedfile%02d.cak' % number
                    data = archives.extract(number, entry)
                    payload, info = flat_bc1_payload(data)
                    if payload is None:
                        report['skipped'].append({'path': path, 'archive': archive_name,
                                                  'reason': info['reason']})
                        continue
                    if info['transparent_texels'] and not options.include_alpha:
                        report['skipped'].append({'path': path, 'archive': archive_name,
                                                  'reason': 'uses 1-bit alpha; solid fill would lose cut-outs'})
                        continue
                    targets[path] = payload
                    report['textures'].append({'path': path, 'archive': archive_name,
                                               'bytes': len(payload), **info})

    if not targets:
        report['note'] = 'nothing to flatten'
        print(json.dumps(report, indent=2))
        return
    if options.dry_run:
        print(json.dumps(report, indent=2))
        return

    buffer = io.BytesIO()
    with ZipFile(buffer, 'w', ZIP_DEFLATED) as archive_zip:
        for path, payload in sorted(targets.items()):
            archive_zip.writestr(path, payload)
    raw, bake_report = cak_baker.bake_zip(buffer.getvalue(), DEFAULT_CAK)
    destination = Path(options.out) if options.out else game / 'mods' / DEFAULT_CAK
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + '.tmp-' + uuid.uuid4().hex[:6])
    temporary.write_bytes(raw)
    temporary.replace(destination)
    report['baked'] = {'cak': str(destination), 'bytes': len(raw), **bake_report}
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
