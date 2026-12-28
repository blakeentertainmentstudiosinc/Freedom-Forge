"""Native numeric ADEF variants and matching a/b cast clip references."""
import re
STATE=re.compile(r'^(\d+)_(\d+)_(\d+)_(\d+)$')
CLIP=re.compile(r'^(\d+)([a-z])(\d+)$',re.I)
def actor_key(record, edits=None):
    if record['kind']!='state':return None
    state=STATE.fullmatch(record['name']);clip=(edits or {}).get(record['offset'],{}).get('clip',record.get('clip',{}))
    reference=CLIP.fullmatch(clip.get('clip_name') or '')
    if not state or not reference:return None
    code,variant,cast,branch=map(int,state.groups())
    if int(reference[1])!=code or ord(reference[2].lower())-ord('a')!=cast:return None
    return code,variant,branch,reference[3],cast

def actor_role(record,edits=None):
    key=actor_key(record,edits)
    return 'attacker' if key and key[-1]==0 else 'defender' if key and key[-1]==1 else 'other'

def paired_records(library,record):
    key=actor_key(record,library.edits)
    if key is None:return [record]
    cachekey=(id(library.payload),tuple((o,d.get('clip',{}).get('clip_name')) for o,d in library.edits.items()))
    cache=getattr(library,'_actor_cache',None)
    if not cache or cache[0]!=cachekey:
        groups={}
        for r in library.records.values():
            k=actor_key(r,library.edits)
            if k:groups.setdefault(k[:-1],[]).append(r)
        library._actor_cache=(cachekey,groups)
    candidates=library._actor_cache[1].get(key[:-1],[])
    # Ambiguous cast records must not choose an arbitrary pairing.
    counts={}
    for r in candidates:
        role=actor_role(r,library.edits);counts[role]=counts.get(role,0)+1
    if counts.get('attacker',0)!=1 or counts.get('defender',0)!=1:return [record]
    result=[]
    for r in candidates:
        if actor_role(r,library.edits) not in ('attacker','defender'):continue
        result.append(r)
    return sorted(result,key=lambda r:actor_key(r,library.edits)[-1])
