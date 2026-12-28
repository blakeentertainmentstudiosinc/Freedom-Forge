"""Blender to WWE 2K26 MCD conversion for Freedom Forge.

The converter splices geometry from a Blender export back into its ORIGINAL
game MCD through engine/mcd_codec.py: the source container (materials, bones,
attach points, morph tables, trailing blocks) is preserved byte-for-byte and
only the selected mesh geometry, skin and derived structures are rewritten.

Nothing here ever writes into a game installation. Output goes to the caller's
path or Forge's Exports/Models folder.

Pairing rule: the .blend must be derived from the .mcd you pass as source
(review files carry the original mesh names and materials). Meshes whose names
do not match, or that carry undecoded morph targets, are skipped and reported
rather than guessed.
"""
import json
import os
import re
import struct
import subprocess
import tempfile
from pathlib import Path

from engine import mcd_codec
from engine.workspace import BASE

BLENDER_EXPORT_SCRIPT = BASE / 'engine' / 'blender_export.py'
EXPORT_FLAG_OK = 'FORGE_MCD_EXPORT_OK'
EXPORT_FLAG_FAIL = 'FORGE_MCD_EXPORT_FAIL'
MAX_REQUEST_PATHS = 4

# Groups the low-poly reduction pipeline creates as decimation masks, not skin.
# A name is only ignored when it does NOT resolve to a source bone, so a real
# bone with an odd name is still honored.
HELPER_GROUP_NAMES = frozenset({'protect', 'protected detail'})
HELPER_GROUP_PREFIXES = ('keep ',)


class ConverterError(ValueError):
    pass


def _clean_path(value, suffixes, label):
    if not isinstance(value, str) or not value.strip():
        raise ConverterError('Select the %s first' % label)
    path = Path(value.strip().strip('"'))
    if not path.is_absolute():
        raise ConverterError('The %s path must be absolute' % label)
    if suffixes and path.suffix.lower() not in suffixes:
        raise ConverterError('%s expects a %s file' % (label, '/'.join(suffixes)))
    if not path.is_file():
        raise ConverterError('%s does not exist: %s' % (label, path))
    return path


def _registry_blender():
    try:
        import winreg
    except ImportError:
        return None
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                key = winreg.OpenKey(hive, r'SOFTWARE\BlenderFoundation', 0,
                                     winreg.KEY_READ | view)
            except OSError:
                continue
            try:
                index = 0
                while True:
                    try:
                        sub_name = winreg.EnumKey(key, index)
                    except OSError:
                        break
                    index += 1
                    try:
                        sub = winreg.OpenKey(key, sub_name, 0, winreg.KEY_READ | view)
                    except OSError:
                        continue
                    try:
                        try:
                            install, _kind = winreg.QueryValueEx(sub, 'InstallPath')
                        except OSError:
                            install = None
                    finally:
                        winreg.CloseKey(sub)
                    if install:
                        exe = Path(install) / 'blender.exe'
                        if exe.is_file():
                            return exe
            finally:
                winreg.CloseKey(key)
    return None


def find_blender(override=None):
    """Locate blender.exe: explicit override, FORGE_BLENDER, registry, known paths."""
    candidates = []
    if override:
        candidates.append((Path(override), 'configured'))
    if os.environ.get('FORGE_BLENDER'):
        candidates.append((Path(os.environ['FORGE_BLENDER']), 'environment'))
    registry = _registry_blender()
    if registry:
        candidates.append((registry, 'registry'))
    roots = [Path(r'C:/Program Files/Blender Foundation'),
             Path(r'C:/Program Files (x86)/Blender Foundation'),
             Path(os.path.expandvars(r'%LOCALAPPDATA%/Programs/Blender Foundation'))]
    known = []
    for root in roots:
        if root.is_dir():
            known.extend(sorted(root.glob('Blender */blender.exe'), reverse=True))
    for exe in known:
        candidates.append((exe, 'known'))
    for exe, origin in candidates:
        try:
            if exe.is_file():
                return {'path': str(exe), 'origin': origin}
        except OSError:
            continue
    return None


def status(manager):
    configured = manager.db.get('tools', {}).get('blender') if manager else None
    blender = find_blender(configured)
    return {
        'blender': blender,
        'export_script': str(BLENDER_EXPORT_SCRIPT),
        'default_output': str(_default_output_dir()),
        'paired_rule': 'The .blend must be the edited copy of the selected source MCD.',
        'wrapper_policy': 'CTG!/CYWASIZ! wrappers convert only with a '
                          'length- and layout-preserving edit: their wrapper '
                          'size fields and trailing morph/LOD data index the '
                          'original vertices and have no verified writer.',
    }


def set_blender(manager, value):
    if not isinstance(value, str) or not value.strip():
        raise ConverterError('Enter a blender.exe path')
    path = Path(value.strip().strip('"'))
    if not path.is_file() or path.name.lower() != 'blender.exe':
        raise ConverterError('That is not blender.exe: %s' % path)
    manager.db.setdefault('tools', {})['blender'] = str(path)
    manager.save()
    return status(manager)


def _default_output_dir():
    return BASE / 'Exports' / 'Models'


def _run_export(blender_path, blend_path):
    """Run Blender headless and return its JSON payload."""
    if not BLENDER_EXPORT_SCRIPT.is_file():
        raise ConverterError('engine/blender_export.py is missing from this Forge build')
    handle, temp_name = tempfile.mkstemp(prefix='forge-mcd-export-', suffix='.json')
    os.close(handle)
    os.unlink(temp_name)
    try:
        command = [str(blender_path), '-b', str(blend_path),
                   '--python', str(BLENDER_EXPORT_SCRIPT), '--', temp_name]
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        result = subprocess.run(command, capture_output=True, text=True,
                                encoding='utf-8', errors='replace',
                                timeout=900, creationflags=flags,
                                cwd=str(BASE))
        combined = (result.stdout or '') + (result.stderr or '')
        if EXPORT_FLAG_OK not in combined:
            tail = combined[-1200:].strip()
            if EXPORT_FLAG_FAIL not in combined and result.returncode == 0:
                tail = 'Blender produced no export marker'
            raise ConverterError('Blender export failed: %s' % tail)
        with open(temp_name, 'r', encoding='utf-8') as stream:
            payload = json.load(stream)
    except subprocess.TimeoutExpired:
        raise ConverterError('Blender export timed out after 15 minutes')
    finally:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
    if payload.get('tool') != 'forge-blender-export' or payload.get('version') != 1:
        raise ConverterError('Blender exporter produced an unknown payload')
    return payload


def _bone_table(model):
    """Bone names for a decoded model; bone i is TEXT string i (research layout)."""
    blob = model.raw_chunks.get(b'BONE')
    if not blob:
        return []
    if len(blob) < 16:
        raise mcd_codec.McdError('BONE chunk is too short')
    _sx, _sy, bone_count, jiggle_count = struct.unpack_from('<2f2I', blob, 0)
    if bone_count > mcd_codec.MAX_BONES or jiggle_count > bone_count:
        raise mcd_codec.McdError('BONE header is inconsistent')
    if bone_count > len(model.strings):
        raise mcd_codec.McdError('bone names outside TEXT table')
    return list(model.strings[:bone_count])


def _resolve_bone(name, lookup):
    """Exact name, then verified _<index> suffix, then the 55-char truncation."""
    index = lookup.get(name)
    if index is not None:
        return index
    suffix = re.match(r'^(.*)_(\d+)$', name)
    if suffix:
        base, recorded = suffix.group(1), int(suffix.group(2))
        if lookup.get(base) == recorded:
            return recorded
    for bone, index in lookup.items():
        if bone[:55] == name:
            return index
    return None


def _normalize_name(value):
    return value.strip().strip('_').casefold().replace(' ', '_')


def _match_meshes(source_meshes, export_payload):
    """Map source MCD meshes to exported Blender objects by normalized name."""
    by_name = {}
    for order, obj in enumerate(export_payload['objects']):
        for candidate in (obj.get('name', ''), obj.get('data_name', '')):
            key = _normalize_name(candidate)
            if key and key not in by_name:
                by_name[key] = (obj, order)
    mapping = []
    used = set()
    for index, mesh in enumerate(source_meshes):
        entry = {'index': index, 'name': mesh.name, 'status': 'unmatched',
                 'blend_object': None, 'blend_vertices': None}
        match = by_name.get(_normalize_name(mesh.name))
        if match and match[1] in used:
            entry['status'] = 'duplicate'
        elif match:
            obj, order = match
            used.add(order)
            entry.update(status='ready', blend_object=obj.get('name'),
                         blend_vertices=obj.get('vertices'),
                         blend_triangles=obj.get('triangles'),
                         uv_channels=len(obj.get('uvs', [])),
                         uv_seams=obj.get('uv_seams', []))
            if mesh.morphs:
                entry['status'] = 'morph'
                entry['reason'] = 'morph targets are not decoded yet'
        elif mesh.morphs:
            entry['status'] = 'morph'
            entry['reason'] = 'morph targets are not decoded yet'
        mapping.append(entry)
    return mapping, by_name


def _source_channels(model, mesh):
    return [stack for stack in mesh.stacks if stack.semantic == 'TEXCOORD']


def _material_resolver(model, mesh_index):
    used = set()
    for lod in model.lods:
        for record in lod.meshes:
            if record.mesh_id == mesh_index:
                for group in record.groups:
                    used.add(group[0])
    by_name = {}
    for index, name in enumerate(model.materials):
        by_name.setdefault(name.casefold(), index)
    return used, by_name


def inspect(body):
    """Decode source + export the blend, then report the mesh mapping."""
    source = _clean_path(body.get('source'), {'.mcd'}, 'source MCD')
    blend = _clean_path(body.get('blend'), {'.blend'}, 'Blender file')
    configured = body.get('blender') or None
    blender = find_blender(configured)
    if not blender:
        raise ConverterError('Blender was not found. Set blender.exe below first.')

    raw = source.read_bytes()
    model = mcd_codec.decode(raw)
    export_payload = _run_export(blender['path'], blend)
    mapping, _by_name = _match_meshes(model.meshes, export_payload)
    bone_names = _bone_table(model)
    return {
        'blender': blender,
        'source': {
            'path': str(source), 'bytes': len(raw),
            'container': {'wrapper': model.wrapper_tag, 'plain': model.wrapper_tag is None,
                          'trailing_bytes': len(model.trailing)},
            'materials': list(model.materials),
            'bones': len(bone_names),
            'meshes': [{'index': i, 'name': m.name, 'vertices': m.vertex_count,
                        'morphs': m.morphs,
                        'uv_channels': len(_source_channels(model, m))}
                       for i, m in enumerate(model.meshes)],
        },
        'blend': {
            'path': str(blend),
            'blender': export_payload.get('blender'),
            'groups': len(export_payload.get('group_names', [])),
            'objects': [{'name': o['name'], 'vertices': o['vertices'],
                         'triangles': o['triangles'],
                         'uv_channels': len(o.get('uvs', [])),
                         'uv_seams': o.get('uv_seams', []),
                         'materials': o.get('materials', [])}
                        for o in export_payload['objects']],
        },
        'mapping': mapping,
    }


def _resolve_output(body, source):
    requested = body.get('output')
    if requested and isinstance(requested, str) and requested.strip():
        path = Path(requested.strip().strip('"'))
        if not path.is_absolute():
            raise ConverterError('The output path must be absolute')
        if path.suffix.lower() == '.mcd':
            path.parent.mkdir(parents=True, exist_ok=True)
            return path
        path.mkdir(parents=True, exist_ok=True)
        return path / (source.stem + '.converted.mcd')
    directory = _default_output_dir()
    directory.mkdir(parents=True, exist_ok=True)
    return directory / (source.stem + '.converted.mcd')


def convert(body):
    """Convert every mapped, morph-free mesh and write one complete MCD."""
    source = _clean_path(body.get('source'), {'.mcd'}, 'source MCD')
    blend = _clean_path(body.get('blend'), {'.blend'}, 'Blender file')
    output = _resolve_output(body, source)
    configured = body.get('blender') or None
    blender = find_blender(configured)
    if not blender:
        raise ConverterError('Blender was not found. Set blender.exe first.')

    model = mcd_codec.decode(source.read_bytes())
    export_payload = _run_export(blender['path'], blend)
    mapping, _by_name = _match_meshes(model.meshes, export_payload)
    object_by_name = {obj['name']: obj for obj in export_payload['objects']}
    group_names = export_payload.get('group_names', [])
    bone_names = _bone_table(model)
    bone_lookup = {name: index for index, name in enumerate(bone_names)}

    converted, skipped = [], []
    for entry in mapping:
        index = entry['index']
        mesh = model.meshes[index]
        if entry['status'] != 'ready':
            skipped.append({'mesh': mesh.name, 'reason':
                            entry.get('reason') or 'no Blender object named like this mesh'})
            continue
        obj = object_by_name.get(entry['blend_object'])
        if obj is None:
            skipped.append({'mesh': mesh.name, 'reason': 'Blender object disappeared'})
            continue
        try:
            positions = [tuple(obj['positions'][i:i + 3])
                         for i in range(0, len(obj['positions']), 3)]
            normals = [tuple(obj['normals'][i:i + 3])
                       for i in range(0, len(obj['normals']), 3)]
            if len(normals) != len(positions):
                raise ConverterError('normal count does not match vertices')

            # UV channels: the source decides how many channels are written.
            channels = _source_channels(model, mesh)
            exported_uvs = obj.get('uvs', [])
            texcoords = []
            for channel in channels:
                flat = exported_uvs[len(texcoords)] if len(texcoords) < len(exported_uvs) else None
                if flat is None:
                    raise ConverterError('source has %d UV channels but the blend has %d'
                                         % (len(channels), len(exported_uvs)))
                texcoords.append([tuple(flat[i:i + 2]) for i in range(0, len(flat), 2)])

            faces = obj['faces']
            slot_ids = obj['face_materials']
            materials = obj['materials']
            used_materials, material_by_name = _material_resolver(model, index)
            face_materials = []
            degenerate = 0
            clean_faces = []
            for face, slot in zip(faces, slot_ids):
                a, b, c = face
                if a == b or b == c or a == c:
                    degenerate += 1
                    continue
                slot_name = (materials[slot] if 0 <= slot < len(materials) else '')
                material = material_by_name.get((slot_name or '').casefold())
                if material is None:
                    if len(used_materials) == 1:
                        material = next(iter(used_materials))
                    else:
                        raise ConverterError(
                            'face material "%s" is not in the source MCD material table'
                            % (slot_name or '(unnamed)'))
                if material not in used_materials:
                    raise ConverterError('material "%s" is not used by this source mesh'
                                         % (slot_name or '(unnamed)'))
                clean_faces.append(face)
                face_materials.append(material)
            if not clean_faces:
                raise ConverterError('the exported mesh has no usable faces')

            # Skin: resolve every Blender group to a source bone. Reduction
            # helper masks (keep/protect groups) are ignored, not skinned.
            weights = []
            influences_needed = mesh.influences > 0
            unresolved = set()
            helper_groups = set()
            coverage = 0
            for vertex_row in obj['weights']:
                row = []
                for group_index, weight in vertex_row:
                    if weight <= 0:
                        continue
                    name = group_names[group_index] if group_index < len(group_names) else None
                    bone = _resolve_bone(name, bone_lookup) if name else None
                    if bone is None:
                        lowered = (name or '').strip().casefold()
                        if (name or '').startswith(HELPER_GROUP_PREFIXES) \
                                or lowered in HELPER_GROUP_NAMES:
                            helper_groups.add(name or '(unnamed)')
                            continue
                        unresolved.add(name or '(unnamed)')
                        continue
                    row.append((bone, int(round(float(weight) * 255))))
                    coverage += 1
                weights.append(sorted(row, key=lambda pair: -pair[1])[:mesh.influences])
            if influences_needed and coverage == 0:
                raise ConverterError('source mesh uses skin weights but the blend has none')
            if unresolved and influences_needed:
                raise ConverterError('unknown bone groups: %s'
                                     % ', '.join(sorted(str(x) for x in unresolved)[:6]))

            codec_weights = weights
            same_layout = len(positions) == mesh.vertex_count
            # Count-preserving splices keep the source per-vertex order field;
            # layout changes fall back to the codec's identity check.
            mcd_codec.replace_geometry(model, index, positions, normals, texcoords,
                                       clean_faces, face_materials, codec_weights,
                                       order=(list(mesh.order) if same_layout else None))
            record = {'mesh': mesh.name, 'index': index,
                      'vertices': len(positions), 'faces': len(clean_faces),
                      'uv_seams': sum(obj.get('uv_seams', []))}
            if helper_groups:
                record['ignored_helper_groups'] = sorted(str(x) for x in helper_groups)
            if degenerate:
                record['degenerate_faces_removed'] = degenerate
            converted.append(record)
        except (mcd_codec.McdError, ConverterError, KeyError, ValueError) as error:
            skipped.append({'mesh': mesh.name, 'reason': str(error)})

    if not converted:
        raise ConverterError(
            'No mesh could be converted: %s'
            % ('; '.join('%s: %s' % (item['mesh'], item['reason']) for item in skipped[:4])
               or 'mapping found no meshes'))

    encoded = mcd_codec.encode(model)
    # Validate before touching the destination, then replace atomically.
    mcd_codec.decode(encoded)
    temporary = output.with_name(output.name + '.part')
    temporary.write_bytes(encoded)
    os.replace(temporary, output)
    return {
        'output': str(output),
        'bytes': len(encoded),
        'source': str(source),
        'blend': str(blend),
        'blender': blender['path'],
        'container': {'wrapper': model.wrapper_tag, 'plain': model.wrapper_tag is None,
                      'trailing_bytes': len(model.trailing)},
        'converted': converted,
        'skipped': skipped,
    }
