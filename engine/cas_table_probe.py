"""Bounded, read-only native CAS FlatBuffer metadata structure inspection.

Native 2K26 CAS field semantics are NOT recovered. This tool records structural
facts (root slots, candidate vectors/tables) without guessing item IDs, category
IDs, unlock flags, or selectable clothing identities.
"""
import hashlib
import struct
from pathlib import Path

NATIVE_TABLE_FILES = {
    'casitemdata.jsfb', 'caspartcategories.jsfb',
    'casparttags.jsfb', 'licenseditemtable.jsfb',
}
MAX_SIZE = 128 * 1024 * 1024


def _unsigned(data, position, size=4):
    if position < 0 or position + size > len(data):
        raise ValueError('FlatBuffer offset exceeds the input bounds')
    return int.from_bytes(data[position:position + size], 'little')


def _table(data, position):
    if position % 4 or position < 4 or position + 4 > len(data):
        raise ValueError('Invalid FlatBuffer table alignment or location')
    offset = struct.unpack_from('<i', data, position)[0]
    vtable = position - offset
    if vtable < 0 or vtable + 4 > len(data):
        raise ValueError('Invalid FlatBuffer vtable pointer')
    vt_size = _unsigned(data, vtable, 2)
    object_size = _unsigned(data, vtable + 2, 2)
    if vt_size < 4 or vt_size > 512 or vt_size % 2 or object_size < 4 or position + object_size > len(data) or vtable + vt_size > len(data):
        raise ValueError('Invalid FlatBuffer vtable or object size')
    present = []
    for slot in range((vt_size - 4)//2):
        rel = _unsigned(data, vtable + 4 + 2*slot, 2)
        if rel:
            if rel < 4 or rel >= object_size:
                raise ValueError('FlatBuffer field lies outside its table')
            p = position + rel
            present.append({'slot':slot, 'offset':p, 'raw_hex':data[p:min(p+8,position+object_size)].hex(),
                            'raw_u32':_unsigned(data,p) if p+4 <=position+object_size else None})
    return {'offset':position,'vtable_offset':vtable, 'size':object_size,
            'declared_slots':(vt_size-4)//2, 'present_fields':present}


def _pointer_candidate(data, position):
    if position + 4 > len(data):return None
    step=_unsigned(data,position)
    target=position+step
    if step<4 or target>=len(data) or target%4:return None
    return target


def _vector_candidate(data,position):
    target=_pointer_candidate(data,position)
    if target is None or target + 4 > len(data):return None
    size=_unsigned(data,target)
    if size>1_000_000 or target + 4 + 4*size>len(data):return None
    # A viable vector of pointers requires all probed references to point to
    # structurally valid tables. It is still only a candidate, not a schema.
    sample=[]
    for i in range(min(size,4)):
        entry=target+4+i*4
        child=_pointer_candidate(data,entry)
        if child is None:return None
        try:structural=_table(data,child)
        except ValueError:return None
        sample.append({'index':i,'offset':child,'present_slots':[x['slot'] for x in structural['present_fields']]})
    if not sample:return None
    return {'vector_offset':target,'candidate_count':size,'sample_tables':sample}


def inspect(data,filename):
    filename=Path(str(filename).replace('\\','/')).name
    if filename.casefold() not in NATIVE_TABLE_FILES:
        raise ValueError('Select CASItemData.jsfb, CASPartCategories.jsfb, CASPartTags.jsfb or LicensedItemTable.jsfb')
    if not isinstance(data,(bytes,bytearray)) or not 8<=len(data)<=MAX_SIZE:
        raise ValueError('CAS metadata source must be 8 bytes to 128 MiB')
    data=bytes(data)
    position=_unsigned(data,0)
    root=_table(data,position)
    candidates=[]
    for field in root['present_fields']:
        if field['offset']+4>position+root['size']:continue
        vector=_vector_candidate(data,field['offset'])
        if vector:candidates.append({'root_slot':field['slot'],**vector})
    return {'filename':filename,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),
            'file_identifier_ascii':''.join(chr(c) if 32<=c<127 else '.' for c in data[4:8]),
            'root':root,'candidate_record_vectors':candidates,'native_table_structure_valid':True,
            'decoded_native_item_metadata':False,'verified_cas_selection_ids':[],
            'note':'Read-only structural inspection. Candidate vectors are not confirmed CAS items; the game-specific field schema and sample values are required to identify actual selectable item IDs, categories, unlocks and tags.'}
