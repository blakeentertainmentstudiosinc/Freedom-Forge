"""Headless Blender exporter: .blend meshes to JSON for engine/mcd_converter.py.

Run BY Blender's bundled Python, never imported by Forge:

    blender -b input.blend --python engine/blender_export.py -- output.json

Coordinate convention: the review pipelines build meshes directly from MCD
coordinates and rotate the object by Rotation(-90 degrees, X) for display.
World positions are mapped back through the inverse of that rotation, so an
untouched review file exports in its source MCD space, while ordinary Blender
object edits travel through the object transform.

Output contract (version 1), consumed by engine/mcd_converter.py:
    {"tool": "forge-blender-export", "version": 1, "objects": [
        {"name", "vertices", "triangles", "flip_winding",
         "positions": [x,y,z,...], "normals": [x,y,z,...],
         "uvs": [[u,v,...] per channel], "uv_seams": [int per channel],
         "faces": [[a,b,c],...], "face_materials": [slot, ...],
         "materials": ["name", ...],
         "group_names": [...], "weights": [[group,weight], ... per vertex]}
    ]}
"""
import json
import math
import sys
import traceback


def _args_after_double_dash(argv):
    if '--' not in argv:
        raise SystemExit('FORGE_MCD_EXPORT_FAIL: missing -- output.json argument')
    return argv[argv.index('--') + 1:]


def _vertex_normals(mesh, corner_count):
    """Average per-corner normals into one normal per vertex."""
    normals = [[0.0, 0.0, 0.0] for _ in range(len(mesh.vertices))]
    corner = None
    if hasattr(mesh, 'calc_normals_split'):
        try:
            mesh.calc_normals_split()
        except Exception:
            pass
    try:
        corner = mesh.corner_normals
        if len(corner) != corner_count:
            corner = None
    except Exception:
        corner = None
    if corner is None:
        per_loop = [None] * corner_count
        for polygon in mesh.polygons:
            normal = tuple(polygon.normal)
            for loop in range(polygon.loop_start, polygon.loop_start + polygon.loop_total):
                if loop < corner_count:
                    per_loop[loop] = normal
        vectors = per_loop
    else:
        vectors = [tuple(item.vector) for item in corner]
    for index, loop in enumerate(mesh.loops):
        if index >= corner_count:
            break
        vector = vectors[index]
        if vector is None:
            continue
        target = normals[loop.vertex_index]
        target[0] += vector[0]
        target[1] += vector[1]
        target[2] += vector[2]
    for target in normals:
        length = math.sqrt(target[0] ** 2 + target[1] ** 2 + target[2] ** 2)
        if length > 1e-12:
            target[0] /= length
            target[1] /= length
            target[2] /= length
        else:
            target[0], target[1], target[2] = 0.0, 0.0, 1.0
    return normals


def _channel_uv(mesh, layer, vertex_count):
    """Per-vertex UVs; seams are reported because MCD stores one UV per vertex."""
    values = [None] * vertex_count
    seams = 0
    for loop in mesh.loops:
        uv = layer.data[loop.index].uv
        pair = (float(uv[0]), float(uv[1]))
        index = loop.vertex_index
        previous = values[index]
        if previous is None:
            values[index] = pair
        elif abs(previous[0] - pair[0]) > 1e-5 or abs(previous[1] - pair[1]) > 1e-5:
            seams += 1
    for index in range(vertex_count):
        if values[index] is None:
            values[index] = (0.0, 0.0)
    flattened = []
    for pair in values:
        flattened.append(pair[0])
        flattened.append(pair[1])
    return flattened, seams


def main():
    output_path = _args_after_double_dash(sys.argv)[0]
    import bpy
    from mathutils import Matrix, Vector

    rotation = Matrix.Rotation(-math.pi / 2, 4, 'X')
    rotation_inverse = rotation.inverted()

    objects = []
    group_names = []
    group_index = {}
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        mesh = obj.data
        vertex_count = len(mesh.vertices)
        if vertex_count == 0:
            continue
        mesh.calc_loop_triangles()
        triangles = mesh.loop_triangles
        if len(triangles) == 0:
            continue

        transform = rotation_inverse @ obj.matrix_world
        determinant = transform.to_3x3().determinant()
        flip_winding = determinant < 0.0
        normal_matrix = transform.to_3x3().inverted().transposed()

        positions = []
        for vertex in mesh.vertices:
            world = transform @ vertex.co
            positions.append(world.x)
            positions.append(world.y)
            positions.append(world.z)

        source_normals = _vertex_normals(mesh, len(mesh.loops))
        normals = []
        for vector in source_normals:
            world = normal_matrix @ Vector((vector[0], vector[1], vector[2]))
            length = math.sqrt(world.x ** 2 + world.y ** 2 + world.z ** 2)
            if length > 1e-12:
                normals.extend((world.x / length, world.y / length, world.z / length))
            else:
                normals.extend((0.0, 0.0, 1.0))

        uvs, seams = [], []
        for layer in mesh.uv_layers:
            channel, channel_seams = _channel_uv(mesh, layer, vertex_count)
            uvs.append(channel)
            seams.append(channel_seams)

        faces, face_materials = [], []
        for triangle in triangles:
            a, b, c = (int(value) for value in triangle.vertices)
            if flip_winding:
                a, c = c, a
            faces.append([a, b, c])
            face_materials.append(int(triangle.material_index))

        materials = []
        for slot in obj.material_slots:
            materials.append(slot.material.name if slot.material else '')

        weights = [[] for _ in range(vertex_count)]
        for vertex in mesh.vertices:
            row = []
            for entry in vertex.groups:
                group = obj.vertex_groups[entry.group]
                name = group.name
                index = group_index.get(name)
                if index is None:
                    index = len(group_names)
                    group_index[name] = index
                    group_names.append(name)
                row.append([index, round(float(entry.weight), 4)])
            weights[vertex.index] = row

        objects.append({
            'name': obj.name,
            'data_name': mesh.name,
            'hidden': bool(obj.hide_viewport or obj.hide_render),
            'vertices': vertex_count,
            'triangles': len(triangles),
            'flip_winding': flip_winding,
            'positions': positions,
            'normals': normals,
            'uvs': uvs,
            'uv_seams': seams,
            'faces': faces,
            'face_materials': face_materials,
            'materials': materials,
            'weights': weights,
        })

    payload = {
        'tool': 'forge-blender-export',
        'version': 1,
        'blender': bpy.app.version_string,
        'group_names': group_names,
        'objects': objects,
    }
    with open(output_path, 'w', encoding='utf-8') as stream:
        json.dump(payload, stream, separators=(',', ':'))
    print('FORGE_MCD_EXPORT_OK objects=%d groups=%d' % (len(objects), len(group_names)))


if __name__ == '__main__':
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        print('FORGE_MCD_EXPORT_FAIL')
        raise SystemExit(1)
