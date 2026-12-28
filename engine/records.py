"""Atomic record operations over typed native game-data workspaces."""
import copy
import json
from engine.game_data import normalize

def ready(w):
    if w is None:raise ValueError('Open a game-data file first')
    return w
def at(obj,path):
    if not isinstance(path,list) or len(path)>24:raise ValueError('Invalid record path')
    for part in path:
        if isinstance(obj,list):
            if type(part) is not int or not 0<=part<len(obj):raise ValueError('Invalid record index')
        elif isinstance(obj,dict):
            if not isinstance(part,str) or part not in obj:raise ValueError('Unknown record field')
        else:raise ValueError('Path does not name a record')
        obj=obj[part]
    return obj
def collections(w):
    ready(w);out=[];visited=0
    def walk(value,path,typ,depth=0):
        nonlocal visited
        visited+=1
        if visited>3000 or depth>16:return
        if isinstance(value,list):
            if typ.startswith('[') and typ[1:-1] in w.schema:out.append({'path':path,'type':typ[1:-1],'count':len(value)})
            for i,v in enumerate(value[:50]):walk(v,path+[i],typ[1:-1],depth+1)
        elif isinstance(value,dict) and typ in w.schema:
            for f in w.schema[typ]:
                if value.get(f['name']) is not None:walk(value[f['name']],path+[f['name']],f['type'],depth+1)
    walk(w.root,[],'RootObject');return out
def type_at(w,path):
    typ='RootObject'
    for part in path:
        if isinstance(part,int):
            if not typ.startswith('['):raise ValueError('Invalid table path')
            typ=typ[1:-1]
        else:
            fields=w.schema.get(typ,[]);f=next((f for f in fields if f['name']==part),None)
            if not f:raise ValueError('Unknown table field')
            typ=f['type']
    return typ
def human_field(name):
    """Format schema member names for display without changing serialized keys."""
    import re
    label = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', ' ', str(name)).replace('_', ' ').strip()
    return label[:1].upper() + label[1:]


def row_identity(row, index, resolver=None):
    """Use genuine string labels where available; never concatenate unrelated values."""
    if not isinstance(row, dict):
        return 'Record ' + str(index + 1), ''
    if resolver:
        resolved=resolver.identity(row)
        if resolved:return resolved, 'Game string database'
        # CharacterMapping/CharMap stores a native wrestler ID but no string
        # reference of its own. Join it against verified profile identities,
        # rather than looking up that number in the unrelated SDB GUID space.
        # Apply the same typed-identity rule to arena, referee, belt and team IDs.
        for identifier in ('wrestler_id','superstar_id','character_id','arena_id',
                           'referee_id','belt_id','team_id'):
            value=next((v for k,v in row.items() if k.casefold().replace('_','')==
                        identifier.replace('_','')),None)
            if type(value) is not int:continue
            resolved=resolver.resolve(identifier,value)
            if resolved:return resolved, 'Verified native ID → game string'
    keys = {str(k).casefold().replace('_', ''): k for k in row}
    for field in ('displayname','movename','superstarname','arenaname','teamname','brandname',
                  'title','fullname','name','label','stringname','displaytext','text'):
        key = keys.get(field)
        value = row.get(key) if key is not None else None
        if isinstance(value, str) and value.strip() and len(value) <= 180 and value.casefold().strip() not in ('tbd','unknown','none','n/a'):
            return value.strip(), 'Native ' + human_field(key)
    # A number of native schemas keep their display name inside a profile
    # object rather than at the outer record level. Inspect one known layer
    # only; no invented name or cross-file guesswork.
    for parent, child in row.items():
        if not isinstance(child, dict):
            continue
        inner = {str(k).casefold().replace('_',''): k for k in child}
        for field in ('displayname','movename','superstarname','teamname','brandname','title','fullname','name','label'):
            key=inner.get(field)
            value=child.get(key) if key is not None else None
            if isinstance(value,str) and value.strip() and len(value)<=180 and value.strip().casefold() not in ('tbd','unknown','none','n/a'):
                return value.strip(), 'Native ' + human_field(parent) + ' / ' + human_field(key)
    for field in ('id','arenaid','beltid','refereeid','idx','moveid','wrestlerid','superstarid','teamid','index','hash','guid'):
        key = keys.get(field)
        value = row.get(key) if key is not None else None
        if isinstance(value, (int,str)) and not isinstance(value, bool):
            return human_field(key) + ' ' + str(value), 'Native identifier'
    return 'Record ' + str(index + 1), 'No native display name'


def listing(w,path,query='',offset=0):
    ready(w);rows=at(w.root,path);typ=type_at(w,path)
    if not isinstance(rows,list) or typ[1:-1] not in w.schema:raise ValueError('Choose a record collection')
    items=[];q=query.casefold()
    for i,row in enumerate(rows):
        label, provenance = row_identity(row, i, getattr(w,'name_resolver',None))
        # Permit searching the original scalar values without exposing a huge label.
        searchable = ' '.join(str(v) for v in row.values() if isinstance(v,(str,int,float)))
        if q in label.casefold() or q in searchable.casefold():
            from engine.display_names import name_reference
            items.append({'index':i,'label':label,'name_source':provenance,'name_reference':name_reference(row),'identifiers':[{'field':k,'id':v} for k,v in row.items() if k in ('id','arena_id','belt_id','idx','wrestler_id','superstar_id','team_id') and type(v) is int]})
    return {'type':typ[1:-1],'total':len(items),'rows':items[max(0,offset):max(0,offset)+100]}
def record(w,path):
    ready(w);row=at(w.root,path);typ=type_at(w,path)
    if not isinstance(row,dict) or typ not in w.schema:raise ValueError('Choose a typed record')
    display_name, name_source = row_identity(row, path[-1] if path and isinstance(path[-1],int) else 0, getattr(w,'name_resolver',None))
    from engine.display_names import name_reference
    return {'name_reference':name_reference(row),'path':path,'type':typ,'display_name':display_name,'name_source':name_source,'references':w.name_resolver.describe(row) if getattr(w,'name_resolver',None) else [],'fields':[{'resolved_name':w.name_resolver.resolve(f['name'],row[f['name']]) if getattr(w,'name_resolver',None) else None,'name':f['name'],'display_name':human_field(f['name']),'type':f['type'],'text':json.dumps(row[f['name']],ensure_ascii=False),'scalar':f['type'] not in w.schema and not f['type'].startswith('[') and f['type']!='union'} for f in w.schema[typ]],'text':json.dumps(row,ensure_ascii=False,indent=2)}
def operate(w,operation):
    ready(w);root=copy.deepcopy(w.root);path=operation.get('path',[]);target=at(root,path);kind=operation['operation']
    if kind=='edit':
        value=json.loads(operation['text']);typ=type_at(w,path);value=normalize(value,typ,w.schema)
        if path:at(root,path[:-1])[path[-1]]=value
        else:root=value
    else:
        if not isinstance(target,list):raise ValueError('Choose a record collection')
        typ=type_at(w,path)[1:-1]
        if kind=='clone':
            index=operation['index']
            if type(index) is not int or not 0<=index<len(target):raise ValueError('Choose an existing record')
            value=copy.deepcopy(target[index]);changes=json.loads(operation.get('changes','{}'))
            if not isinstance(changes,dict) or set(changes)-set(value):raise ValueError('Unknown clone field')
            value.update(changes);value=normalize(value,typ,w.schema);identity=operation.get('identity')
            if identity:
                if identity not in value:raise ValueError('Unknown identity field')
                if any(row[identity]==value[identity] for row in target):raise ValueError('That identity already exists')
            target.append(value)
        elif kind=='delete':
            indices=operation['indices']
            if not indices or any(type(i) is not int or not 0<=i<len(target) for i in indices):raise ValueError('Choose records to delete')
            for i in sorted(set(indices),reverse=True):target.pop(i)
        elif kind=='bulk':
            changes=json.loads(operation['changes']);indices=operation['indices']
            if not isinstance(changes,dict) or not changes or set(changes)-{f['name'] for f in w.schema[typ]}:raise ValueError('Unknown bulk field')
            if not indices or any(type(i) is not int or not 0<=i<len(target) for i in indices):raise ValueError('Choose records')
            for i in set(indices):target[i].update(copy.deepcopy(changes))
        elif kind=='merge':
            incoming=json.loads(operation['text']);identity=operation.get('identity');policy=operation.get('policy','reject')
            if not isinstance(incoming,list) or policy not in ('reject','keep','replace'):raise ValueError('Invalid merge')
            if identity and identity not in {f['name'] for f in w.schema[typ]}:raise ValueError('Unknown identity field')
            for value in incoming:
                value=normalize(value,typ,w.schema)
                hits=[i for i,row in enumerate(target) if identity and row[identity]==value[identity]]
                if len(hits)>1:raise ValueError('Identity is ambiguous')
                if hits:
                    if policy=='reject':raise ValueError('Merge identity conflict')
                    if policy=='replace':target[hits[0]]=value
                else:target.append(value)
        else:raise ValueError('Unknown record operation')
    return w.stage(json.dumps(root,ensure_ascii=False))
def project(w):
    ready(w);return json.dumps({'format':'ringside-forge-data-project','version':1,'family':w.family,'source_sha256':w.status()['sha256'],'root':w.root},ensure_ascii=False,indent=2).encode()
def load_project(w,data):
    ready(w);p=json.loads(data)
    if p.get('format')!='ringside-forge-data-project' or p.get('version')!=1 or p.get('family')!=w.family or p.get('source_sha256')!=w.status()['sha256']:raise ValueError('Open the identical source and family for this project')
    return w.stage(json.dumps(p['root'],ensure_ascii=False))
