"""Verified WWE 2K26 extracted motion *container* operations.

The .clips directory is validated against actual 2K26 fixtures. This module
never interprets proprietary joint/pose payloads, and does not open CAKs.
"""
import hashlib
import io
import math
import struct
from pathlib import Path
from zipfile import ZipFile, BadZipFile

MAX_SIZE = 128 * 1024 * 1024
MAX_ENTRIES = 8192
MAX_BONE_IDENTIFIERS = 4096
BONE_ID_TABLE_OFFSET = 0xA0
HEADER_SIZE = 24
ENTRY_SIZE = 16


def clip_info(data):
    """Describe observed fields without inventing joint decode semantics."""
    if not isinstance(data, (bytes, bytearray, memoryview)) or len(data) < 160:
        raise ValueError('Truncated .clip: expected at least 160 bytes')
    data=bytes(data)
    clip_id, numeric_code, sampling = struct.unpack_from('<QIf', data, 0)
    channel_a,channel_b=struct.unpack_from('<II',data,32)
    if not math.isfinite(sampling) or sampling<=0 or sampling>1000:
        raise ValueError('Unsupported .clip sampling metadata')
    bone_count=struct.unpack_from('<I', data, 0x20)[0]
    mapped=(0<bone_count<=MAX_BONE_IDENTIFIERS and len(data)>=BONE_ID_TABLE_OFFSET+8*bone_count)
    return {'observed_joint_count':bone_count, 'joint_id_table_present':mapped,
            'clip_id':f'{clip_id:016x}', 'clip_id_decimal':str(clip_id),
            'numeric_code':numeric_code,'sampling_value':sampling,
            'field_0x20':channel_a,'field_0x24':channel_b,
            'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),
            'motion_decoded':False,
            'note':'Container/header metadata only. The native motion engine decodes the selected clip tracks separately.'}


def skeleton_map(data):
    """Read the independently observed, ordered 64-bit animation joint ID table.

    WWE 2K26 fixtures show the count twice at 0x20/0x24 and an array of
    64-bit identities at 0xA0. This is an *identity map* only: no hierarchy,
    bind matrices, transforms, or keyframe curves have been decoded.
    """
    if not isinstance(data, (bytes, bytearray, memoryview)) or len(data)<BONE_ID_TABLE_OFFSET:
        raise ValueError('Truncated .clip joint ID header')
    data=memoryview(data)
    bone_count, duplicate_count=struct.unpack_from('<II',data,0x20)
    if bone_count!=duplicate_count or not 1<=bone_count<=MAX_BONE_IDENTIFIERS:
        raise ValueError('Invalid/unsupported joint ID count in clip header')
    last=BONE_ID_TABLE_OFFSET + bone_count*8
    if last>len(data):
        raise ValueError('Truncated .clip ordered joint ID table')
    ids=struct.unpack_from('<'+str(bone_count)+'Q',data,BONE_ID_TABLE_OFFSET)
    if not all(ids) or len(set(ids))!=bone_count:
        raise ValueError('Empty or repeated joint IDs in clip table')
    raw=data[BONE_ID_TABLE_OFFSET:last]
    return {
        'bone_count':bone_count,
        'table_offset':BONE_ID_TABLE_OFFSET,
        'table_end':last,
        'table_sha256':hashlib.sha256(raw).hexdigest(),
        'ids':[f'{n:016x}' for n in ids],
        'bone_hierarchy_decoded':False,
        'bind_pose_decoded':False,
        'motion_curves_decoded':False,
        'playback_ready':False,
        'note':'Ordered native joint IDs. Selected Skel binding and native motion results provide hierarchy and evaluated tracks separately.'
    }


def skeleton_comparison(left, right):
    """Compare decoded ID sets without inferring a compatible skeleton rig."""
    a=skeleton_map(left);b=skeleton_map(right)
    ai=a['ids'];bi=b['ids'];sa=set(ai);sb=set(bi)
    if ai==bi:relationship='identical_ordered_ids'
    elif sa==sb:relationship='same_ids_different_order'
    elif sa<sb:relationship='first_is_subset'
    elif sb<sa:relationship='second_is_subset'
    elif sa.isdisjoint(sb):relationship='disjoint'
    else:relationship='partial_overlap'
    return {
        'relationship':relationship,
        'a_count':len(ai),'b_count':len(bi),
        'shared_count':len(sa&sb),
        'a_only_count':len(sa-sb),'b_only_count':len(sb-sa),
        'same_ordered_id_table':ai==bi,
        'same_joint_hierarchy_verified':False,
        'shared_ids':[x for x in ai if x in sb],
        'note':'Matching hash IDs do not establish hierarchy, bind pose, bone names, or retargeting correctness.'
    }


def _table(data):
    if not isinstance(data,(bytes,bytearray,memoryview)) or len(data)<48 or len(data)>MAX_SIZE:
        raise ValueError('Expected a .clips collection under 128 MB')
    if bytes(data[:16])!=b'\0'*16:
        raise ValueError('Unsupported .clips header prefix')
    count1,count2=struct.unpack_from('<II',data,16)
    if count1!=count2 or not 1<=count1<=MAX_ENTRIES:
        raise ValueError('Unsupported .clips entry counts')
    directory_end=HEADER_SIZE+ENTRY_SIZE*count1
    start=directory_end+8  # both tested WWE collections have eight reserved zero bytes
    if start>len(data) or bytes(data[directory_end:start])!=b'\0'*8:
        raise ValueError('Invalid .clips directory footer')
    records=[];end=start;seen=set()
    for index in range(count1):
        h,n,off=struct.unpack_from('<QII',data,HEADER_SIZE+index*ENTRY_SIZE)
        if h in seen or not n or n%8 or off!=end or off%8 or off+n>len(data):
            raise ValueError(f'Invalid .clips directory entry {index}')
        if n<160 or struct.unpack_from('<Q',data,off)[0]!=h:
            raise ValueError(f'Embedded .clip ID mismatch at entry {index}')
        seen.add(h);end=off+n
        records.append({'index':index,'clip_id':f'{h:016x}','clip_id_decimal':str(h),
                        'offset':off,'bytes':n})
    if end!=len(data):
        raise ValueError('Unexpected trailing .clips data')
    return records


def collection_info(data, *, include_clip_fields=True):
    rows=_table(data)
    result=[]
    for r in rows:
        m=dict(r)
        if include_clip_fields:
            f=clip_info(data[r['offset']:r['offset']+r['bytes']]);
            m.update({k:f[k] for k in ('numeric_code','sampling_value','field_0x20','field_0x24','observed_joint_count','joint_id_table_present')})
        result.append(m)
    return {'kind':'WWE extracted .clips collection', 'entries':len(rows),
            'bytes':len(data), 'rows':result,
            'sha256':hashlib.sha256(data).hexdigest(),
            'lossless_extraction':True, 'motion_decoded':False,
            'note':'Verified 16-byte directory and byte-identical extraction. Selected member tracks are evaluated by the native motion engine.'}


def extract_clip(data,index):
    rows=_table(data)
    if type(index) is not int or not 0<=index<len(rows):
        raise ValueError('Unknown .clips entry index')
    r=rows[index]
    return bytes(data[r['offset']:r['offset']+r['bytes']])


def build_collection(clips):
    """Create valid directory/offsets from original or independently edited .clip bytes."""
    if not isinstance(clips,(tuple,list)) or not 1<=len(clips)<=MAX_ENTRIES:
        raise ValueError('Add between 1 and 8192 .clip files')
    header=bytearray(b'\0'*16+struct.pack('<II',len(clips),len(clips)))
    offset=HEADER_SIZE+len(clips)*ENTRY_SIZE+8
    packed=[];ids=set()
    for i,data in enumerate(clips):
        m=clip_info(data)
        if len(data)%8:
            raise ValueError(f'Clip {i} must be aligned to eight bytes')
        hash_value=int(m['clip_id'],16)
        if hash_value in ids:
            raise ValueError('Duplicate clip IDs cannot be packed')
        ids.add(hash_value)
        header.extend(struct.pack('<QII',hash_value,len(data),offset))
        offset+=len(data)
        if offset>MAX_SIZE:raise ValueError('Collection exceeds 128 MB')
        packed.append(bytes(data))
    header.extend(b'\0'*8)
    out=bytes(header)+b''.join(packed)
    assert len(out)==offset
    _table(out)
    return out


def collection_from_zip(raw):
    """A ZIP of original .clip files becomes a lossless .clips collection.

    Bounded member and total size, no paths, duplicates, or non-clip entries.
    """
    if not isinstance(raw,bytes) or len(raw)>MAX_SIZE:raise ValueError('ZIP exceeds size limit')
    try:
        with ZipFile(io.BytesIO(raw)) as archive:
            files=archive.infolist()
            if not 1<=len(files)<=MAX_ENTRIES:raise ValueError('ZIP must contain .clip files')
            total=0; clips=[]
            for item in files:
                name=item.filename
                if (item.is_dir() or not name.lower().endswith('.clip') or
                    Path(name).name!=name or name.startswith('.') or
                    item.file_size<160 or item.file_size>MAX_SIZE):
                    raise ValueError('ZIP must contain only root-level .clip files')
                total+=item.file_size
                if total>MAX_SIZE:raise ValueError('Clip ZIP is too large when extracted')
                clips.append(archive.read(item))
            return build_collection(clips)
    except (BadZipFile, EOFError) as exc:
        raise ValueError('Invalid clip ZIP') from exc


def header_index(path):
    """Index a collection without loading motion data into memory.

    For installed-game assets only; validates table boundary and header IDs.
    """
    p=Path(path)
    size=p.stat().st_size
    if size<48 or size>MAX_SIZE:raise ValueError('Collection size outside supported range')
    with p.open('rb') as f:
        head=f.read(24)
        if head[:16]!=b'\0'*16:raise ValueError('Unsupported .clips header')
        n,m=struct.unpack_from('<II',head,16)
        if n!=m or not 1<=n<=MAX_ENTRIES:raise ValueError('Invalid .clips counts')
        directory=f.read(16*n+8)
        if len(directory)!=16*n+8 or directory[-8:]!=b'\0'*8:raise ValueError('Invalid .clips table')
        next_offset=24+16*n+8;result=[];ids=set()
        for i in range(n):
            cid,length,offset=struct.unpack_from('<QII',directory,i*16)
            if (cid in ids or offset!=next_offset or offset%8 or length<160 or length%8
                or offset+length>size):raise ValueError('Invalid .clips table')
            ids.add(cid);next_offset+=length
            result.append({'index':i,'clip_id':f'{cid:016x}',
                           'clip_id_decimal':str(cid),'offset':offset,'bytes':length})
        if next_offset!=size:raise ValueError('Unexpected .clips trailing bytes')
        for row in result:
            f.seek(row['offset'])
            if len(b:=f.read(8))!=8 or int.from_bytes(b,'little')!=int(row['clip_id'],16):
                raise ValueError('Invalid embedded clip ID')
    return result


def read_collection_member(path, index):
    """Read a single member of a loose .clips without materializing the container.

    The directory and native embedded IDs are verified before seeking to the
    selected entry. Only that member's payload is returned.
    """
    rows=header_index(path)
    if type(index) is not int or not 0<=index<len(rows):
        raise ValueError('Unknown .clips entry index')
    row=rows[index]
    with Path(path).open('rb') as stream:
        stream.seek(row['offset'])
        payload=stream.read(row['bytes'])
    if len(payload)!=row['bytes'] or int.from_bytes(payload[:8],'little')!=int(row['clip_id'],16):
        raise ValueError('Selected .clips member changed during read')
    return payload
