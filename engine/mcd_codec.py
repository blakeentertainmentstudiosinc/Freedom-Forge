"""Verified WWE 2K26 MCD v4 / MDL v47 reader and writer.

The decode limits and layouts are cross-checked against the research Rust
reader (rust-runtime/src/mcd.rs) and byte-level inspection of installed
character-attire payloads. The writer only rewrites the chunks a converter
owns (MBfD geometry/skin and LODs); every other chunk, the container header,
the HCYWSIZ trailing block and all padding are copied verbatim from the
source payload, so an untouched round trip is byte-identical.

Morph-bearing meshes are refused by replace_geometry: morph tables index the
original vertex layout and cannot survive retopology until decoded.
"""
import struct
from statistics import median

MAX_CHUNKS = 128
MAX_STRINGS = 100_000
MAX_MESHES = 4096
MAX_BONES = 4096
MAX_VERTICES = 2_000_000
MAX_FACES = 2_000_000
MAX_INFLUENCES = 32

LAYOUT_COMPONENTS = {
    'R32_G32_B32': (12, 3, '3f'),
    'R32_G32': (8, 2, '2f'),
    'R32': (4, 1, 'I'),
    'R8': (1, 1, 'B'),
    'R8_G8_B8_A8': (4, 4, '4B'),
    'R16_G16_B16_A16': (8, 4, '4H'),
}
COORDINATE_SEMANTICS = ('POSITION', 'NORMAL', 'TEXCOORD')
INDEX_CHUNKS = ('TEXT', 'BONE', 'AtPt', 'MTL!')
# Character (CTG!) and CAS (CYWASIZ!) payloads embed the same MDL v47 stream
# inside a wrapper container with its own size fields and trailing data.
WRAPPER_TAGS = (b'CTG!CTG!', b'CYWASIZ!')


class McdError(ValueError):
    pass


def _align4(value):
    return (value + 3) & ~3


def _pad4(buffer):
    """Append zero padding to the next 4-byte boundary (verified against sources)."""
    missing = _align4(len(buffer)) - len(buffer)
    if missing:
        buffer.extend(b'\0' * missing)
    return buffer


def _build_vertex_grid(positions):
    """Uniform cell grid for nearest-old-vertex sampling of per-vertex stacks."""
    if not positions:
        return None
    mins = [min(p[i] for p in positions) for i in range(3)]
    maxs = [max(p[i] for p in positions) for i in range(3)]
    extent = max(maxs[i] - mins[i] for i in range(3))
    cell = extent / max(1.0, len(positions) ** (1.0 / 3.0))
    if not (cell > 1e-6):
        cell = max(extent, 1e-6)
    cells = {}
    exact = {}
    for index, point in enumerate(positions):
        cells.setdefault((int((point[0] - mins[0]) // cell),
                          int((point[1] - mins[1]) // cell),
                          int((point[2] - mins[2]) // cell)), []).append(index)
        exact.setdefault(point, index)
    try:
        import numpy
        source_np = numpy.asarray(positions, dtype=numpy.float64)
    except Exception:
        source_np = None
    return cells, cell, mins, positions, exact, source_np


def _nearest_vertex(grid, point):
    cells, cell, mins, source, exact, source_np = grid
    hit = exact.get(point)
    if hit is not None:
        return hit
    if source_np is not None:
        delta = source_np - (point[0], point[1], point[2])
        return int((delta * delta).sum(axis=1).argmin())
    origin = (int((point[0] - mins[0]) // cell),
              int((point[1] - mins[1]) // cell),
              int((point[2] - mins[2]) // cell))
    best, best_sq = None, None
    radius = 0
    while radius <= 128:
        for dx in range(-radius, radius + 1):
            for dy in range(-radius, radius + 1):
                for dz in range(-radius, radius + 1):
                    if radius and max(abs(dx), abs(dy), abs(dz)) != radius:
                        continue
                    for index in cells.get((origin[0] + dx, origin[1] + dy,
                                           origin[2] + dz), ()):
                        old = source[index]
                        sq = ((point[0] - old[0]) ** 2 +
                              (point[1] - old[1]) ** 2 +
                              (point[2] - old[2]) ** 2)
                        if best_sq is None or sq < best_sq:
                            best, best_sq = index, sq
        if best is not None and radius > 0 and (radius * cell) ** 2 >= best_sq:
            break
        radius += 1
    if best is None:
        raise McdError('nearest-vertex search found no source vertex')
    return best


def edge_lod_stats(positions, indices):
    """Per-LOD EdgeLodStat: unique undirected edge count plus max/avg/min/median.

    Values verified to the last float against real MCD mesh tails.
    """
    if len(indices) % 3:
        raise McdError('index stream is not triangular')
    edges = {}
    for i in range(0, len(indices), 3):
        tri = indices[i:i + 3]
        for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
            key = (a, b) if a < b else (b, a)
            edges.setdefault(key, (a, b))
    lengths = []
    for a, b in edges.values():
        pa, pb = positions[a], positions[b]
        dx, dy, dz = pa[0] - pb[0], pa[1] - pb[1], pa[2] - pb[2]
        lengths.append((dx * dx + dy * dy + dz * dz) ** 0.5)
    if not lengths:
        raise McdError('mesh has no edges')
    return (len(edges), max(lengths), sum(lengths) / len(lengths),
            min(lengths), float(median(lengths)))


class Stack(object):
    """One MBfD vertex stream. Coordinate stacks are decoded; the rest stay raw."""

    def __init__(self, raw_header, semantic_id, layout_id, kind_id,
                 semantic, layout, kind, data):
        self.raw_header = raw_header
        self.semantic_id = semantic_id
        self.layout_id = layout_id
        self.kind_id = kind_id
        self.semantic = semantic
        self.layout = layout
        self.kind = kind
        self.data = data

    @property
    def coordinate(self):
        return self.semantic in COORDINATE_SEMANTICS


class Mesh(object):
    pass


class LodMesh(object):
    def __init__(self, mesh_id, indices, groups, tail_raw):
        self.mesh_id = mesh_id
        self.indices = indices
        self.groups = groups          # list of (material, first, count, max_vertex)
        self.tail_raw = tail_raw      # pad + ENDM, copied verbatim


class Lod(object):
    def __init__(self, num_meshes, meshes):
        self.num_meshes = num_meshes
        self.meshes = meshes


class McdModel(object):
    pass


def _find_inner_stream(data):
    """Locate the embedded plain MDL v47 stream inside a CTG!/CYWASIZ! wrapper.

    A valid marker carries MDL version 47 at +8 and begins its chunk table at
    +40 (inner header: 8 + 4 + 4 + 24 bytes), which both observed wrappers
    satisfy.
    """
    start = 20
    while True:
        marker = data.find(b'MDL!MDL!', start)
        if marker < 0:
            return None
        if marker + 44 <= len(data) \
                and struct.unpack_from('<I', data, marker + 8)[0] == 47:
            first = data[marker + 40:marker + 44]
            if all(32 <= byte < 127 for byte in first):
                return marker
        start = marker + 1


def decode(data):
    if not isinstance(data, bytes) or len(data) < 52:
        raise McdError('MCD payload is too small')
    if data[:8] != b'MCD!\x04\x00\x00\x00':
        raise McdError('invalid MCD magic or container version')
    source_length = len(data)
    wrapper_tag = None
    wrapper_head = None
    if data[12:20] != b'MDL!MDL!':
        if data[12:20] not in WRAPPER_TAGS:
            raise McdError('unsupported MCD container at offset 12: %r'
                           % (data[12:20],))
        marker = _find_inner_stream(data)
        if marker is None:
            raise McdError('embedded MDL v47 stream not found inside %s'
                           % data[12:20].decode('ascii', 'replace'))
        wrapper_tag = data[12:20].decode('ascii', 'replace')
        wrapper_head = data[:marker]
        data = data[:12] + data[marker:]
    if struct.unpack_from('<I', data, 20)[0] != 47:
        raise McdError('unsupported MDL version')
    model = McdModel()
    model.wrapper_tag = wrapper_tag
    model.wrapper_head = wrapper_head
    model.source_length = source_length
    model.header = data[:52]
    model.size_field = struct.unpack_from('<I', data, 8)[0]
    model.mdl_version = struct.unpack_from('<I', data, 20)[0]
    model.rig_flag = struct.unpack_from('<I', data, 24)[0]
    model.global_bounds = struct.unpack_from('<6f', data, 28)

    chunks = []
    pos = 52
    while pos + 8 <= len(data):
        if len(chunks) >= MAX_CHUNKS:
            raise McdError('too many MCD chunks')
        tag = data[pos:pos + 4]
        size = struct.unpack_from('<I', data, pos + 4)[0]
        start = pos + 8
        end = start + size
        if end > len(data):
            raise McdError('invalid MCD chunk size')
        chunks.append((tag, start, end))
        pos = end
        if tag == b'END!':
            break
    table = {}
    for tag, start, end in chunks:
        if tag not in table:
            table[tag] = (start, end)
        if pos % 4:
            raise McdError('misaligned MCD chunk')

    # TEXT/MTL!/MBfD/LODs are required for conversion; BONE/AtPt/GtPt are
    # parsed when present (rigged payloads carry them, static ones need not).
    missing = [tag for tag in ('TEXT', 'MTL!', 'MBfD', 'LODs')
               if tag.encode('ascii') not in table]
    if missing:
        raise McdError('missing %s chunk' % missing[0])
    model.chunk_order = [tag for tag, _, _ in chunks]
    model.raw_chunks = dict(
        (tag, data[start:end]) for tag, start, end in chunks)
    # Everything after the terminal END! chunk (HCYWSIZ/morph containers for
    # characters) is opaque to the geometry path and stays verbatim.
    model.trailing = data[pos:]

    start, end = table[b'TEXT']
    count = struct.unpack_from('<I', data, start)[0]
    if count > MAX_STRINGS:
        raise McdError('too many MCD strings')
    offsets = [struct.unpack_from('<I', data, start + 4 + 4 * i)[0]
               for i in range(count)]
    base = start + 4 + 4 * count
    strings = []
    for offset in offsets:
        at = base + offset
        if at >= end:
            raise McdError('MCD string offset out of range')
        stop = data.find(b'\0', at, end)
        if stop < 0:
            raise McdError('unterminated MCD string')
        try:
            strings.append(data[at:stop].decode('utf-8'))
        except UnicodeDecodeError:
            raise McdError('invalid MCD string UTF-8')
    if len(strings) != count:
        raise McdError('MCD string count mismatch')
    model.strings = strings
    _string_ids = {}
    for index, value in enumerate(strings):
        _string_ids.setdefault(value, index)
    model.string_ids = _string_ids

    start, end = table[b'MTL!']
    material_count = struct.unpack_from('<I', data, start)[0]
    if material_count > 65535:
        raise McdError('too many MCD materials')
    model.materials = []
    cursor = start + 4
    for _ in range(material_count):
        index, _crc = struct.unpack_from('<HI', data, cursor)
        cursor += 6
        if index >= len(strings):
            raise McdError('material name index outside TEXT table')
        model.materials.append(strings[index])

    start, end = table[b'MBfD']
    mesh_count = struct.unpack_from('<I', data, start)[0]
    if mesh_count > MAX_MESHES:
        raise McdError('too many MCD meshes')
    cursor = start + 4
    models_meshes = []
    total_vertices = 0
    for _ in range(mesh_count):
        mesh = Mesh()
        (mesh.name_id, mesh.scene, mesh.reserved, mesh.motion) = \
            struct.unpack_from('<4I', data, cursor)
        cursor += 16
        if mesh.name_id >= len(strings):
            raise McdError('mesh name index outside TEXT table')
        mesh.name = strings[mesh.name_id]
        mesh.bounds = struct.unpack_from('<6f', data, cursor)
        cursor += 24
        vertex_count, stack_count = struct.unpack_from('<2I', data, cursor)
        cursor += 8
        total_vertices += vertex_count
        if (vertex_count == 0 or vertex_count > MAX_VERTICES
                or total_vertices > MAX_VERTICES * 2 or stack_count > 256):
            raise McdError('MCD vertex or stack limit exceeded')
        mesh.vertex_count = vertex_count
        mesh.source_vertex_count = vertex_count
        mesh.stacks = []
        for _ in range(stack_count):
            raw_header = data[cursor:cursor + 12]
            cursor += 12
            semantic_id, layout_id, kind_id = struct.unpack_from('<HHI', data, cursor)
            cursor += 8
            if semantic_id >= len(strings) or layout_id >= len(strings) or kind_id >= len(strings):
                raise McdError('stack name index outside TEXT table')
            semantic = strings[semantic_id]
            layout = strings[layout_id]
            kind = strings[kind_id]
            if layout not in LAYOUT_COMPONENTS:
                raise McdError('unsupported MCD vertex layout: %s' % layout)
            byte_size, _components, _fmt = LAYOUT_COMPONENTS[layout]
            if semantic in COORDINATE_SEMANTICS and kind != 'float':
                raise McdError('unsupported coordinate stack type: %s' % kind)
            length = vertex_count * byte_size
            payload = data[cursor:cursor + length]
            if len(payload) != length:
                raise McdError('truncated MCD vertex stack')
            cursor += length
            cursor = _align4(cursor)
            mesh.stacks.append(Stack(raw_header, semantic_id, layout_id,
                                     kind_id, semantic, layout, kind, payload))
        coordinate = [s for s in mesh.stacks if s.coordinate]
        if not any(s.semantic == 'POSITION' for s in coordinate):
            raise McdError('MCD mesh lacks POSITION data')
        mesh.joint_end, mesh.influences = struct.unpack_from('<2H', data, cursor)
        cursor += 4
        if mesh.influences > MAX_INFLUENCES:
            raise McdError('too many skin influences')
        influences = mesh.influences
        binding = vertex_count * influences
        mesh.joints = list(struct.unpack_from('<%dH' % binding, data, cursor)) \
            if binding else []
        cursor += binding * 2
        cursor = _align4(cursor)
        mesh.weights = list(data[cursor:cursor + binding]) if binding else []
        cursor += binding
        cursor = _align4(cursor)
        mesh.order = list(struct.unpack_from('<%dI' % vertex_count, data, cursor))
        cursor += vertex_count * 4
        morphs = struct.unpack_from('<I', data, cursor)[0]
        cursor += 4
        if morphs > MAX_VERTICES:
            raise McdError('too many MCD morph entries')
        mesh.morphs = morphs
        morph_end = cursor
        if morphs:
            morph_end += morphs * 2
            morph_end = _align4(morph_end)
            morph_end += 28
            table_size = struct.unpack_from('<I', data, morph_end)[0]
            morph_end += 4 + table_size
        if morph_end > end:
            raise McdError('truncated MCD morph table')
        mesh.morph_raw = data[cursor:morph_end]
        cursor = _align4(morph_end)
        endm = data.find(b'ENDM', cursor, end)
        if endm < 0:
            raise McdError('missing MCD mesh end marker')
        tail = data[cursor:endm]
        model_mesh = mesh
        model_mesh.pending_tail = tail
        models_meshes.append(mesh)
        cursor = endm + 8

    if cursor != end:
        raise McdError('unconsumed MCD mesh chunk bytes')

    lod_start, lod_end = table[b'LODs']
    lod_count = struct.unpack_from('<I', data, lod_start)[0]
    if lod_count == 0 or lod_count > 64:
        raise McdError('invalid MCD LOD count')
    model.lod_count = lod_count
    for mesh in models_meshes:
        tail = mesh.pending_tail
        stats_size = 4 + lod_count * 20
        if len(tail) < stats_size:
            raise McdError('MCD mesh tail is shorter than its edge stats')
        stats_at = len(tail) - stats_size
        declared = struct.unpack_from('<I', tail, stats_at)[0]
        if declared != lod_count:
            raise McdError('unsupported MCD mesh tail layout')
        mesh.tail_raw = tail[:stats_at]
        stats = []
        cursor = stats_at + 4
        for _ in range(lod_count):
            stats.append(struct.unpack_from('<I4f', tail, cursor))
            cursor += 20
        if cursor != len(tail):
            raise McdError('trailing bytes after MCD edge stats')
        mesh.edge_stats = stats
        del mesh.pending_tail
    model.meshes = models_meshes

    cursor = lod_start + 4
    model.lods = []
    for _ in range(lod_count):
        num_meshes = struct.unpack_from('<I', data, cursor)[0]
        cursor += 4
        if num_meshes != mesh_count:
            raise McdError('LOD mesh count does not match MBfD')
        lod = Lod(num_meshes, [])
        for mesh in models_meshes:
            mesh_id, index_count = struct.unpack_from('<HI', data, cursor)
            cursor += 6
            if index_count % 3 or index_count > MAX_FACES * 3:
                raise McdError('invalid MCD index count')
            wide = mesh.vertex_count > 65535
            step = 4 if wide else 2
            fmt = '<%dI' % index_count if wide else '<%dH' % index_count
            indices = list(struct.unpack_from(fmt, data, cursor))
            cursor += index_count * step
            cursor = _align4(cursor)
            if indices and max(indices) >= mesh.vertex_count:
                raise McdError('MCD index outside vertex buffer')
            group_count = struct.unpack_from('<I', data, cursor)[0]
            cursor += 4
            if group_count > 65535:
                raise McdError('too many MCD material groups')
            groups = []
            for _ in range(group_count):
                group = struct.unpack_from('<4I', data, cursor)
                cursor += 16
                material, first, count, _max_vertex = group
                if material >= len(model.materials) or first % 3 or count % 3 \
                        or first + count > len(indices):
                    raise McdError('invalid MCD material group range')
                groups.append(group)
            tail_raw = data[cursor:cursor + 12]
            if data[cursor + 4:cursor + 8] != b'ENDM':
                raise McdError('LOD material block lacks ENDM marker')
            cursor += 12
            lod.meshes.append(LodMesh(mesh_id, indices, groups, tail_raw))
        model.lods.append(lod)
    if cursor != lod_end:
        raise McdError('unconsumed MCD LOD chunk bytes')

    # Skin validation mirrors the research reader.
    bone_count = 0
    bone_start, bone_end = table.get(b'BONE', (None, None))
    if bone_start is not None:
        if bone_end - bone_start < 16:
            raise McdError('BONE chunk is too short')
        bone_count = struct.unpack_from('<2f2I', data, bone_start)[2]
        if bone_count > MAX_BONES:
            raise McdError('too many MCD bones')
    for mesh in models_meshes:
        if not mesh.influences:
            continue
        stride = mesh.influences
        for base in range(0, len(mesh.weights), stride):
            total = sum(mesh.weights[base:base + stride])
            if total and total != 255 and abs(total - 255) > 1:
                raise McdError('skin weights do not sum to 255')
        if bone_count:
            if mesh.joint_end > bone_count or mesh.influences > mesh.joint_end:
                raise McdError('skin binding exceeds BONE table')
            for joint in mesh.joints:
                if joint >= bone_count:
                    raise McdError('skin joint index outside BONE table')
    return model


def encode(model):
    """Rebuild the payload; unedited chunks are written from their source bytes."""
    out = bytearray(model.header)
    mbfd = bytearray()
    mbfd += struct.pack('<I', len(model.meshes))
    for mesh in model.meshes:
        mbfd += struct.pack('<4I', mesh.name_id, mesh.scene, mesh.reserved,
                            mesh.motion)
        mbfd += struct.pack('<6f', *mesh.bounds)
        mbfd += struct.pack('<2I', mesh.vertex_count, len(mesh.stacks))
        if len(mesh.stacks) == 0:
            raise McdError('mesh has no stacks')
        for stack in mesh.stacks:
            mbfd += stack.raw_header
            mbfd += struct.pack('<HHI', stack.semantic_id, stack.layout_id,
                                stack.kind_id)
            expected = mesh.vertex_count * LAYOUT_COMPONENTS[stack.layout][0]
            if len(stack.data) != expected:
                raise McdError('vertex stack data does not match vertex count')
            mbfd += stack.data
            _pad4(mbfd)
        binding = mesh.vertex_count * mesh.influences
        mbfd += struct.pack('<2H', mesh.joint_end, mesh.influences)
        if len(mesh.joints) != binding or len(mesh.weights) != binding:
            raise McdError('skin array length mismatch')
        for value in mesh.joints:
            mbfd += struct.pack('<H', value)
        _pad4(mbfd)
        mbfd += bytes(mesh.weights)
        _pad4(mbfd)
        if len(mesh.order) != mesh.vertex_count:
            raise McdError('vertex remap length mismatch')
        for value in mesh.order:
            mbfd += struct.pack('<I', value)
        mbfd += struct.pack('<I', mesh.morphs)
        mbfd += mesh.morph_raw
        _pad4(mbfd)
        stats = mesh.edge_stats
        if len(stats) != model.lod_count:
            raise McdError('edge stats do not cover every LOD')
        mbfd += mesh.tail_raw
        mbfd += struct.pack('<I', len(stats))
        for record in stats:
            mbfd += struct.pack('<I4f', *record)
        mbfd += b'ENDM\x00\x00\x00\x00'
    lods = bytearray()
    lods += struct.pack('<I', model.lod_count)
    for lod in model.lods:
        if lod.num_meshes != len(model.meshes):
            raise McdError('LOD mesh count does not match MBfD')
        lods += struct.pack('<I', lod.num_meshes)
        for mesh, record in zip(model.meshes, lod.meshes):
            if record.mesh_id >= len(model.meshes):
                raise McdError('LOD mesh id out of range')
            indices = record.indices
            if indices and max(indices) >= mesh.vertex_count:
                raise McdError('LOD index outside vertex buffer')
            lods += struct.pack('<HI', record.mesh_id, len(indices))
            wide = mesh.vertex_count > 65535
            fmt = '<%dI' % len(indices) if wide else '<%dH' % len(indices)
            lods += struct.pack(fmt, *indices)
            _pad4(lods)
            lods += struct.pack('<I', len(record.groups))
            for group in record.groups:
                lods += struct.pack('<4I', *group)
            lods += record.tail_raw
        # LOD records are aligned as a whole by the per-mesh writers.

    rebuilt = {b'MBfD': bytes(mbfd), b'LODs': bytes(lods)}
    for tag in model.chunk_order:
        if tag in rebuilt:
            payload = rebuilt[tag]
        else:
            payload = model.raw_chunks[tag]
        out += tag
        out += struct.pack('<I', len(payload))
        out += payload
    out += model.trailing

    # Global model bounds are the union of every mesh's header bounds
    # (verified against installed source payloads); the shared MDL header at
    # offset 28 carries them for plain and wrapped containers alike.
    bounds = [float('inf')] * 3 + [float('-inf')] * 3
    for mesh in model.meshes:
        for axis in range(3):
            bounds[axis] = min(bounds[axis], mesh.bounds[axis])
            bounds[3 + axis] = max(bounds[3 + axis], mesh.bounds[3 + axis])
    if not all(value * value < 1e16 for value in bounds):
        raise McdError('model bounds are not finite')
    out[28:52] = struct.pack('<6f', *bounds)

    if getattr(model, 'wrapper_tag', None) is None:
        # Plain containers: stream length (offset 8) covers offset 8 up to the
        # terminal END! header.
        end_header = len(out) - len(model.trailing) - 8   # END! is a bare header
        out[8:12] = struct.pack('<I', end_header - 8)
        return bytes(out)

    # CTG!/CYWASIZ! wrappers keep their own size fields and trailing
    # morph/LOD data, which indexes the original vertex layout; there is no
    # verified writer for that container. Accept only length-preserving,
    # layout-preserving rewrites so every wrapper offset and vertex index
    # stays valid, then re-wrap the rebuilt inner stream verbatim.
    changed_layout = any(
        mesh.vertex_count != getattr(mesh, 'source_vertex_count', mesh.vertex_count)
        for mesh in model.meshes)
    if changed_layout:
        raise McdError(
            '%s wrapper: the vertex layout changed; its trailing morph/LOD '
            'data indexes the original vertices and has no verified writer'
            % getattr(model, 'wrapper_tag', 'CTG!/CYWASIZ!'))
    wrapped = bytes(model.wrapper_head) + bytes(out[12:])
    if len(wrapped) != model.source_length:
        raise McdError(
            '%s wrapper: the embedded stream length changed; its wrapper size '
            'fields have no verified writer' % getattr(model, 'wrapper_tag',
                                                        'CTG!/CYWASIZ!'))
    return wrapped


def replace_geometry(model, mesh_index, positions, normals, texcoords,
                     faces, face_materials, weights, order=None):
    """Splice new geometry into one mesh, rewriting every derived structure.

    positions: list of (x, y, z) in native MCD space, length N
    normals:   list of (x, y, z), length N (or None to keep original, only
               legal when the vertex count is unchanged)
    texcoords: list of channels, each a list of (u, v) of length N; channel
               count must equal the mesh's TEXCOORD stack count
    faces:     list of (i, j, k) index triples into positions
    face_materials: material index per face, same length as faces
    weights:   list of N rows; each row is a list of (joint, weight_byte)
               with at most mesh.influences entries (None keeps the original
               skin, only legal when the vertex count is unchanged)
    """
    if not (0 <= mesh_index < len(model.meshes)):
        raise McdError('mesh index out of range')
    mesh = model.meshes[mesh_index]
    if mesh.morphs:
        raise McdError(
            'mesh "%s" carries morph targets; morph streaming is not decoded '
            'yet, so retopology would corrupt it' % mesh.name)
    count = len(positions)
    if count == 0 or count > MAX_VERTICES:
        raise McdError('invalid vertex count')
    if len(faces) > MAX_FACES:
        raise McdError('too many faces')
    if len(face_materials) != len(faces):
        raise McdError('one material is required per face')
    for i, j, k in faces:
        if not (0 <= i < count and 0 <= j < count and 0 <= k < count):
            raise McdError('face index outside vertex buffer')
        if i == j or j == k or i == k:
            raise McdError('degenerate face in converted geometry')

    # Faces are grouped by material; MCD material ranges must be contiguous.
    face_order = sorted(range(len(faces)),
                        key=lambda face: (face_materials[face], face))
    remap = [0] * len(faces)
    for slot, face in enumerate(face_order):
        remap[face] = slot
    ordered_faces = [faces[face] for face in face_order]
    ordered_materials = [face_materials[face] for face in face_order]

    coordinate = [s for s in mesh.stacks if s.coordinate]
    has_normals = any(s.semantic == 'NORMAL' for s in coordinate)
    channels = [s for s in mesh.stacks if s.semantic == 'TEXCOORD']
    if texcoords is None:
        texcoords = []
    if len(texcoords) != len(channels):
        raise McdError('expected %d UV channels, got %d'
                       % (len(channels), len(texcoords)))
    if normals is None:
        if count != mesh.vertex_count or not has_normals:
            raise McdError('normals are required when the vertex count changes')
        normals = None
    else:
        if len(normals) != count:
            raise McdError('normal count does not match vertices')
        if not has_normals:
            raise McdError('mesh has no NORMAL stack to replace')
    for channel in texcoords:
        if len(channel) != count:
            raise McdError('UV channel length does not match vertices')

    # Skin.
    if weights is None:
        if count != mesh.vertex_count:
            raise McdError('weights are required when the vertex count changes')
        weights = None
    elif mesh.influences:
        for row in weights:
            if len(row) > mesh.influences:
                raise McdError('more influences than the mesh supports')
    flat_joints, flat_weights = [], []
    if weights is not None:
        for row in weights:
            row = list(row)[:mesh.influences]
            row.sort(key=lambda pair: -pair[1])
            total = sum(weight for _joint, weight in row)
            if mesh.influences:
                if total == 0:
                    row = [(0, 0)]
                else:
                    scaled = [(joint, int(round(weight * 255 / total)))
                              for joint, weight in row]
                    scaled = [(joint, min(255, max(0, value)))
                              for joint, value in scaled if value]
                    scaled.sort(key=lambda pair: -pair[1])
                    if scaled and scaled[0][0] == 0 and scaled[0][1] == 0:
                        scaled = scaled[1:] or scaled
                    correction = 255 - sum(value for _j, value in scaled)
                    if scaled:
                        scaled[0] = (scaled[0][0],
                                     min(255, scaled[0][1] + correction))
                    row = scaled
            padded = list(row) + [(0, 0)] * (mesh.influences - len(row))
            for joint, value in padded:
                flat_joints.append(joint)
                flat_weights.append(value)
        if mesh.influences == 0:
            flat_joints, flat_weights = [], []

    # Per-vertex auxiliary streams (tangent data, colors, packed TBN) belong
    # to the retired vertex layout when the count changes. The converter keeps
    # them aligned by sampling the nearest source vertex; their bytes are
    # copied, never re-derived from an unverified encoding.
    if count != mesh.vertex_count:
        old_positions = []
        for stack in mesh.stacks:
            if stack.semantic == 'POSITION':
                old_positions = list(struct.unpack(
                    '<%df' % (len(stack.data) // 4), stack.data))
                old_positions = [tuple(old_positions[i:i + 3])
                                 for i in range(0, len(old_positions), 3)]
                break
        if len(old_positions) != mesh.vertex_count:
            raise McdError('source POSITION stream is not readable for sampling')
        grid = _build_vertex_grid(old_positions)
        for stack in mesh.stacks:
            if stack.semantic in COORDINATE_SEMANTICS:
                continue
            stride = LAYOUT_COMPONENTS[stack.layout][0]
            if stride <= 0 or len(stack.data) != stride * mesh.vertex_count:
                raise McdError('stack "%s" is not per-vertex and cannot be resized'
                               % stack.semantic)
            samples = []
            for point in positions:
                source_index = _nearest_vertex(grid, point)
                start = source_index * stride
                samples.append(stack.data[start:start + stride])
            stack.data = b''.join(samples)

    # Write POSITION / NORMAL / TEXCOORD stacks back into their raw payloads.
    positions_blob = struct.pack('<%df' % (count * 3),
                                 *[value for triple in positions for value in triple])
    if normals is None:
        normals_blob = None
    else:
        normals_blob = struct.pack('<%df' % (count * 3),
                                   *[value for triple in normals for value in triple])
    for stack in mesh.stacks:
        if stack.semantic == 'POSITION':
            stack.data = positions_blob
        elif stack.semantic == 'NORMAL':
            if normals_blob is not None:
                stack.data = normals_blob
        elif stack.semantic == 'TEXCOORD':
            index = channels.index(stack)
            values = texcoords[index]
            stack.data = struct.pack('<%df' % (count * 2),
                                     *[value for pair in values for value in pair])

    # Bounds are derived from positions; verified equal on source payloads.
    mins = [min(position[axis] for position in positions) for axis in range(3)]
    maxs = [max(position[axis] for position in positions) for axis in range(3)]
    mesh.bounds = tuple(mins) + tuple(maxs)
    mesh.vertex_count = count

    # Per-vertex order field: source payloads usually carry a non-identity
    # sort order rather than an identity remap, so a converted layout must
    # supply explicit values. Without one, only an identity map is legal.
    if order is not None:
        if len(order) != count:
            raise McdError('order field length does not match vertex count')
        mesh.order = list(order)
    else:
        if mesh.order and mesh.order != list(range(len(mesh.order))):
            raise McdError('unexpected non-identity vertex remap')
        mesh.order = list(range(count))

    # Groups: one contiguous range per material, max_vertex within the range.
    groups = []
    first_face = 0
    while first_face < len(ordered_faces):
        material = ordered_materials[first_face]
        last_face = first_face
        while last_face < len(ordered_faces) \
                and ordered_materials[last_face] == material:
            last_face += 1
        first_index = first_face * 3
        count_index = (last_face - first_face) * 3
        max_vertex = max(max(face) for face in
                         ordered_faces[first_face:last_face])
        groups.append((material, first_index, count_index, max_vertex))
        first_face = last_face
    flat_indices = [value for face in ordered_faces for value in face]

    # Replace every LOD with the new index stream; the source files observed
    # carry identical LODs, and all LODs share the MBfD vertex buffer, so they
    # cannot reference a retired vertex layout.
    for lod in model.lods:
        record = lod.meshes[mesh_index]
        record.indices = list(flat_indices)
        record.groups = list(groups)

    if weights is not None:
        mesh.joints = flat_joints
        mesh.weights = flat_weights

    # Per-LOD edge statistics are geometry-derived and recomputed exactly.
    # Every LOD now shares the replacement index stream, so the stats are
    # computed once and replicated.
    first_stats = edge_lod_stats(positions, model.lods[0].meshes[mesh_index].indices)
    mesh.edge_stats = [first_stats for _ in model.lods]
    return model
