"""Read-only WWE 2K26 Skel (JSFB FlatBuffer) rig and bind-transform records.

Verified against bundled standard male/female, wide and belt samples.
The bone hierarchy references parent bone names with FNV-1a 64-bit hashes.
No claims are made about WWE's rotation order or clip keyframe encoding.
"""
from __future__ import annotations

import math
import struct
from pathlib import Path

MAX_SKELETON_BYTES = 8 * 1024 * 1024
MAX_BONES = 4096


def bone_hash(name: str) -> int:
    """Game's case-sensitive FNV-1a 64-bit hashing of UTF-8 bone names."""
    value = 0xcbf29ce484222325
    for x in name.encode('utf8'):
        value = ((value ^ x) * 0x100000001b3) & 0xffffffffffffffff
    return value


class FB:
    def __init__(self, data):
        self.b = memoryview(data)
        if not 32 <= len(data) <= MAX_SKELETON_BYTES or bytes(self.b[4:8]) != b'Skel':
            raise ValueError('Not a supported Skel FlatBuffer')
        self.root = self.u32(0)
        self.vtable(self.root)

    def check(self, off, width=4):
        if type(off) is not int or not 0 <= off <= len(self.b)-width:
            raise ValueError('Skeleton FlatBuffer pointer out of bounds')

    def u32(self, off):
        self.check(off)
        return struct.unpack_from('<I', self.b, off)[0]

    def i32(self, off):
        self.check(off)
        return struct.unpack_from('<i', self.b, off)[0]

    def u64(self, off):
        self.check(off, 8)
        return struct.unpack_from('<Q', self.b, off)[0]

    def vtable(self, off):
        self.check(off)
        at = off - self.i32(off)
        self.check(at)
        self.check(at, 4)
        n, objsize = struct.unpack_from('<HH', self.b, at)
        if n < 4 or n%2 or n>128 or objsize<4 or objsize>256:
            raise ValueError('Invalid skeleton FlatBuffer table')
        self.check(at, n)
        fields = struct.unpack_from('<'+'H'*((n-4)//2), self.b, at+4)
        if any(i >= objsize for i in fields if i):
            raise ValueError('Skeleton field outside table')
        return fields

    def field(self, off, index):
        fields=self.vtable(off)
        return off+fields[index] if index < len(fields) and fields[index] else None

    def indirect(self, address):
        if address is None:return None
        ptr = address + self.u32(address)
        self.check(ptr)
        return ptr

    def text(self, ptr):
        if ptr is None: return None
        n = self.u32(ptr)
        if not n or n>4096:raise ValueError('Invalid skeleton bone name')
        self.check(ptr+4,n)
        return bytes(self.b[ptr+4:ptr+4+n]).decode('utf8')

    def vector(self, ptr):
        if ptr is None: return []
        n = self.u32(ptr)
        if n > MAX_BONES:raise ValueError('Skeleton has too many bone entries')
        self.check(ptr+4,n*4)
        return [self.indirect(ptr+4+i*4) for i in range(n)]

    def vector3(self, ptr):
        if ptr is None:return [0.,0.,0.]
        values=[]
        for i in range(3):
            field=self.field(ptr,i)
            self.check(field,4) if field is not None else None
            value=struct.unpack_from('<f',self.b,field)[0] if field is not None else 0.0
            if not math.isfinite(value) or abs(value)>1e6:
                raise ValueError('Nonfinite or unreasonable skeleton vector')
            values.append(value)
        return values


def parse_skeleton(data, *, include_attachments=False):
    fb=FB(data)
    name=fb.text(fb.indirect(fb.field(fb.root,0)))
    ptr=fb.indirect(fb.field(fb.root,4))
    if ptr is None:raise ValueError('Missing Skel bone table')
    items=fb.vector(ptr)
    if not items:raise ValueError('Empty Skel bone table')
    bones=[]
    for i,item in enumerate(items):
        if item is None:raise ValueError('Missing bone record')
        nm=fb.text(fb.indirect(fb.field(item,0)))
        pf=fb.field(item,1)
        parent_hash=fb.u64(pf) if pf is not None else None
        bones.append(dict(index=i,name=nm,hash=f'{bone_hash(nm):016x}',
                 parent_hash=f'{parent_hash:016x}' if parent_hash is not None else None,
                 local_translation=fb.vector3(fb.indirect(fb.field(item,2))),
                 local_euler_degrees=fb.vector3(fb.indirect(fb.field(item,3)))))
    lookup={int(x['hash'],16):x['index'] for x in bones}
    if len(lookup)!=len(bones):raise ValueError('Duplicate bone identifiers')
    for bone in bones:
        key=int(bone['parent_hash'],16) if bone['parent_hash'] is not None else None
        bone['parent_index']=lookup.get(key) if key is not None else None
        if key is not None and bone['parent_index'] is None:
            raise ValueError('Unresolved parent hash for bone '+bone['name'])
        if bone['parent_index']==bone['index']:
            raise ValueError('Self-parented skeleton bone')
    for bone in bones:
        visited=set();j=bone['index']
        while j is not None:
            if j in visited:raise ValueError('Bone parent cycle')
            visited.add(j);j=bones[j]['parent_index']
    result={'name':name,'bone_count':len(bones),'bones':bones,
            'parent_links_valid':True,'hash_algorithm':'FNV-1a 64 (case-sensitive UTF-8)',
            'bind_translation_decoded':True,
            'bind_rotation_euler_candidates':True,
            'rotation_order_verified':False,
            'clip_keyframes_decoded':False,
            'note':'Real Skel bone names, FNV-1a identities, parent links and local transform vectors. The rotation values appear Euler-like; playback rotation order is unverified.'}
    if include_attachments:
        ptr=fb.indirect(fb.field(fb.root,7))
        attachments=[]
        for idx, item in enumerate(fb.vector(ptr)):
            name2=fb.text(fb.indirect(fb.field(item,0)))
            parent=fb.field(item,1)
            parentid=fb.u64(parent) if parent is not None else None
            attachments.append({'index':idx,'name':name2,
              'parent_hash':f'{parentid:016x}' if parentid is not None else None,
              'local_translation':fb.vector3(fb.indirect(fb.field(item,2)))})
        result['attachments']=attachments
    return result


def bind_clip(clip_bytes, skeleton_bytes):
    """Resolve each clip channel ID to actual skeleton bone name/index."""
    from .native_clips import skeleton_map
    clip=skeleton_map(clip_bytes)
    rig=parse_skeleton(skeleton_bytes)
    hashes={x['hash']:x for x in rig['bones']}
    channels=[]
    for i,code in enumerate(clip['ids']):
        bone=hashes.get(code)
        channels.append({'channel':i,'hash':code,'bone_index':bone['index'] if bone else None,
                         'bone_name':bone['name'] if bone else None,
                         'parent_name':rig['bones'][bone['parent_index']]['name'] if bone and bone['parent_index'] is not None else None,
                         'local_translation':bone['local_translation'] if bone else None,
                         'local_euler_degrees':bone['local_euler_degrees'] if bone else None})
    matched=sum(x['bone_name'] is not None for x in channels)
    return {'clip_bone_count':clip['bone_count'],'skeleton_name':rig['name'],
            'skeleton_bone_count':rig['bone_count'], 'matched':matched,
            'unmatched':len(channels)-matched,'channels':channels,
            'bone_hierarchy_available':True,'pose_tracks_available':False,
            'note':'Name/hash binding is verified. Motion curve encoding and transform evaluation remain undecoded.'}
