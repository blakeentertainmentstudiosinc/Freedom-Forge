"""Typed FlatBuffer workspaces for the recovered Tribute data families."""
import copy
import hashlib
import json
import math
import struct
from pathlib import Path
from engine.workspace import BASE
from engine.cam import Cam, SCALARS

SCALARS.update({'bool':('?',1,'Bool'),'byte':('b',1,'Int8'),'short':('h',2,'Int16'),
                'int':('i',4,'Int32'),'long':('q',8,'Int64'),'double':('d',8,'Float64')})
SCHEMAS=json.loads((BASE/'engine/schemas/game_data.json').read_text())


class TypedReader(Cam):
    def __init__(self,data,schema,allow_extensions=False):
        import collections
        if len(data)<8:raise ValueError('FlatBuffer is too short')
        self.data=data;self.schema=schema;self.tables=collections.Counter();self.fields=collections.Counter()
        self.allow_extensions=allow_extensions;self.unknown_fields=[]

    def field_positions(self,p,table):
        # A newer game update can add vtable slots without changing the fields
        # already known to Forge. Retain and validate those unknown slots.
        vt=p-self.scalar(p,'i')
        size=self.scalar(vt,'H');obj=self.scalar(vt+2,'H')
        if size<4 or size%2 or obj<4:raise ValueError('Invalid FlatBuffer table or vtable size')
        self.read(vt,size);self.read(p,obj)
        known={f['field_index'] for f in self.schema[table]};positions={}
        for i in range((size-4)//2):
            delta=self.scalar(vt+4+2*i,'H')
            if not delta:continue
            if delta<4 or delta>=obj:raise ValueError(f'Invalid field offset at {table}[{i}]')
            if i not in known:
                if not self.allow_extensions:raise ValueError(f'Unrecognized FlatBuffer field {table}[{i}] at {p:#x}')
                self.unknown_fields.append({'table':table,'field_index':i,'offset':p+delta})
            else:positions[i]=p+delta
        return positions

    def table(self,p,table,depth=0):
        if depth>32:raise ValueError('Excessive nesting')
        positions=self.field_positions(p,table);out={};self.tables[table]+=1
        def value(q,typ):
            if typ in SCALARS:return self.scalar(q,SCALARS[typ][0])
            ptr=self.indirect(q)
            if typ=='string':
                n=self.scalar(ptr,'I');raw=self.read(ptr+4,n)
                if self.read(ptr+4+n,1)!=b'\0':raise ValueError('Missing string terminator')
                return raw.decode('utf-8')
            return self.table(ptr,typ,depth+1)
        for f in self.schema[table]:
            name,typ=f['name'],f['type'];q=positions.get(f['field_index']);self.fields[table+'.'+name]+=q is not None
            if typ=='union':
                d=next(v for v in self.schema[table] if v['name']==f['discriminator']);dq=positions.get(d['field_index']);tag=self.scalar(dq,SCALARS[d['type']][0]) if dq else 0
                target=f['variants'].get(str(tag))
                if tag and not target:raise ValueError('Unknown active arena payload '+str(tag))
                if bool(q)!=bool(tag):raise ValueError('Payload and discriminator disagree')
                out[name]=value(q,target) if q else None
            elif q is None:out[name]=None
            elif typ.startswith('['):
                inner=typ[1:-1];ptr=self.indirect(q);n=self.scalar(ptr,'I')
                if n>1000000:raise ValueError('Vector too large')
                width=SCALARS[inner][1] if inner in SCALARS else 4;self.read(ptr+4,n*width)
                out[name]=[value(ptr+4+j*width,inner) for j in range(n)]
            else:out[name]=value(q,typ)
        return out


def normalize(obj,typ,schema):
    if not isinstance(obj,dict) or set(obj)!={f['name'] for f in schema[typ]}:
        raise ValueError('Expected the complete '+typ+' table, including absent fields')
    result={}
    for f in schema[typ]:
        value,ft=obj[f['name']],f['type']
        if value is None:result[f['name']]=None;continue
        def scalar(v,t):
            if t=='bool':
                if type(v) is not bool:raise ValueError(f['name']+' must be true or false')
                return v
            if t in ('float','double'):
                if type(v) not in (int,float) or not math.isfinite(v):raise ValueError('Invalid floating-point value')
                try:return struct.unpack('<'+SCALARS[t][0],struct.pack('<'+SCALARS[t][0],v))[0]
                except (struct.error,OverflowError) as e:raise ValueError('Floating-point value exceeds its stored range') from e
            if isinstance(v,str):v=int(v,0) if v.lower().startswith(('0x','-0x')) else int(v)
            if type(v) is not int:raise ValueError(f['name']+' must be an integer')
            try:struct.pack('<'+SCALARS[t][0],v)
            except struct.error as e:raise ValueError(f['name']+' exceeds its stored range') from e
            return v
        if ft in SCALARS:result[f['name']]=scalar(value,ft)
        elif ft=='string':
            if not isinstance(value,str):raise ValueError('Expected a string')
            result[f['name']]=value
        elif ft=='union':
            tag=result.get(f['discriminator'],obj[f['discriminator']]);target=f['variants'].get(str(tag))
            if not target:raise ValueError('Unknown active payload')
            result[f['name']]=normalize(value,target,schema)
        elif ft.startswith('['):
            if not isinstance(value,list) or len(value)>1000000:raise ValueError('Invalid vector')
            inner=ft[1:-1];result[f['name']]=[scalar(v,inner) if inner in SCALARS else v if inner=='string' and isinstance(v,str) else normalize(v,inner,schema) for v in value]
        else:result[f['name']]=normalize(value,ft,schema)
    for f in schema[typ]:
        if f['type']=='union':
            tag=result[f['discriminator']] or 0
            if bool(tag)!=(result[f['name']] is not None):raise ValueError('Payload and discriminator disagree')
            if tag and str(tag) not in f['variants']:raise ValueError('Unknown active payload')
    return result


def build_buffer(root,schema,identifier):
    import flatbuffers
    b=flatbuffers.Builder(1024*1024);b.ForceDefaults(True)
    def table(obj,typ):
        refs={}
        for f in schema[typ]:
            name,ft=f['name'],f['type'];v=obj[name]
            if v is None or ft in SCALARS:continue
            if ft=='string':refs[name]=b.CreateString(v)
            elif ft.startswith('['):
                inner=ft[1:-1]
                if inner in SCALARS:
                    _,width,method=SCALARS[inner];b.StartVector(width,len(v),width)
                    for val in reversed(v):getattr(b,'Prepend'+method)(val)
                else:
                    vals=[b.CreateString(val) if inner=='string' else table(val,inner) for val in v];b.StartVector(4,len(vals),4)
                    for val in reversed(vals):b.PrependUOffsetTRelative(val)
                refs[name]=b.EndVector()
            elif ft=='union':refs[name]=table(v,f['variants'][str(obj[f['discriminator']])])
            else:refs[name]=table(v,ft)
        b.StartObject(max((f['field_index'] for f in schema[typ]),default=-1)+1)
        for f in reversed(schema[typ]):
            name,ft,i=f['name'],f['type'],f['field_index'];v=obj[name]
            if v is None:continue
            if ft in SCALARS:getattr(b,'Prepend'+SCALARS[ft][2]+'Slot')(i,v,False if ft=='bool' else 0)
            else:b.PrependUOffsetTRelativeSlot(i,refs[name],0)
        return b.EndObject()
    r=table(root,'RootObject');b.Finish(r,file_identifier=identifier);return bytes(b.Output())


def patch_known_fields_in_place(original,old,new,schema):
    """Update known fields WITHOUT rebuilding tables with unrecognized slots.

    A forward-compatible JSFB remains binary-identical outside the edited
    fields. Only already-present scalars and byte-length-preserving strings
    may be edited. Pointers, collections and their sizes are never changed.
    """
    result=bytearray(original)
    reader=TypedReader(original,schema,allow_extensions=True)
    modified=[]
    def place(offset,data):
        reader.read(offset,len(data))
        result[offset:offset+len(data)]=data
        modified.append((offset,len(data)))
    def table(p,typ,before,after,depth=0):
        if depth>32:raise ValueError('Too many nested JSFB tables')
        if before is None or after is None:
            if before!=after:raise ValueError('Cannot change the presence of an unknown-schema table')
            return
        pos=reader.field_positions(p,typ)
        for field in schema[typ]:
            key=field['name'];kind=field['type'];was=before[key];now=after[key]
            if was==now:continue
            q=pos.get(field['field_index'])
            if q is None:raise ValueError(f'Cannot add absent field {key} to an extended-schema JSFB')
            if kind in SCALARS:
                if now is None:raise ValueError('Cannot remove a native scalar field')
                try:val=struct.pack('<'+SCALARS[kind][0],now)
                except (ValueError,OverflowError,struct.error) as exc:raise ValueError(f'Invalid native scalar {key}') from exc
                place(q,val)
            elif kind=='string':
                if not isinstance(was,str) or not isinstance(now,str):raise ValueError('Cannot change string presence')
                dest=reader.indirect(q);n=reader.scalar(dest,'I')
                val=now.encode('utf-8')
                if len(val)!=n:raise ValueError(f'{key}: changing a string length requires its full native schema; edit to the same UTF-8 byte length or supply the updated schema')
                place(dest+4,val)
            elif kind.startswith('['):
                if not isinstance(was,list) or not isinstance(now,list) or len(was)!=len(now):
                    raise ValueError(f'{key}: changing a vector length requires its full native schema')
                inner=kind[1:-1];vec=reader.indirect(q)
                if reader.scalar(vec,'I')!=len(now):raise ValueError('Native vector size does not match decoded data')
                width=SCALARS[inner][1] if inner in SCALARS else 4
                reader.read(vec+4,len(now)*width)
                for j,(old_item,new_item) in enumerate(zip(was,now)):
                    if old_item==new_item:continue
                    at=vec+4+j*width
                    if inner in SCALARS:place(at,struct.pack('<'+SCALARS[inner][0],new_item))
                    elif inner=='string':
                        start=reader.indirect(at);length=reader.scalar(start,'I');utf8=new_item.encode('utf-8')
                        if len(utf8)!=length:raise ValueError(f'{key}[{j}]: string size change is not safe')
                        place(start+4,utf8)
                    else:table(reader.indirect(at),inner,old_item,new_item,depth+1)
            elif kind=='union':
                discriminator=field['discriminator']
                if before[discriminator]!=after[discriminator]:raise ValueError('Cannot change a union variant with unknown native fields')
                target=field['variants'].get(str(before[discriminator]))
                if not target:raise ValueError('Unknown union variant')
                table(reader.indirect(q),target,was,now,depth+1)
            else:table(reader.indirect(q),kind,was,now,depth+1)
    table(reader.scalar(0,'I'),'RootObject',old,new)
    verifier=TypedReader(bytes(result),schema,allow_extensions=True)
    if verifier.decode()!=new:raise ValueError('Updated native JSFB did not verify exactly')
    return bytes(result)


class GameDataWorkspace:
    def __init__(self,data,name,family,cache_directory=None):
        self.schema=SCHEMAS[family];self.family=family;self.original=bytes(data);self.name=Path(name).name
        self.identifier=data[4:8];self.cache_hit=False;self.root=None;self.schema_extensions=[]
        target=None
        if cache_directory:
            import gzip
            schema_key=hashlib.sha256(json.dumps(self.schema,sort_keys=True).encode()).hexdigest()
            key=hashlib.sha256(bytes(data)+family.encode()+schema_key.encode()+b'typed-v1').hexdigest()
            target=Path(cache_directory)/(key+'.json.gz')
            try:
                metadata=json.loads(gzip.decompress(target.read_bytes()));root=metadata['root']
                if metadata['key']==key and hashlib.sha256(json.dumps(root,sort_keys=True).encode()).hexdigest()==metadata['root_sha256'] and normalize(root,'RootObject',self.schema)==root:self.root=root;self.cache_hit=True
            except (OSError,ValueError,KeyError,TypeError,EOFError):pass
        if self.root is None:
            try:self.root=TypedReader(data,self.schema).decode()
            except ValueError as error:
                if 'Unrecognized FlatBuffer field' not in str(error):raise
                reader=TypedReader(data,self.schema,allow_extensions=True)
                self.root=reader.decode();self.schema_extensions=reader.unknown_fields
            if target:
                try:
                    import gzip,os
                    target.parent.mkdir(parents=True,exist_ok=True);temporary=target.with_name(target.name+'.tmp')
                    temporary.write_bytes(gzip.compress(json.dumps({'key':key,'root':self.root,'root_sha256':hashlib.sha256(json.dumps(self.root,sort_keys=True).encode()).hexdigest()},separators=(',',':')).encode(),compresslevel=1));os.replace(temporary,target)
                except OSError:pass
        self.baseline=copy.deepcopy(self.root)
        self.undo=[];self.redo=[]

    def status(self):
        return {'cache_hit':self.cache_hit,'name':self.name,'family':self.family,'identifier_hex':self.identifier.hex(),
                'sha256':hashlib.sha256(self.original).hexdigest(),'changed':self.root!=self.baseline,
                'undo':len(self.undo),'redo':len(self.redo),
                'limited_edit':bool(self.schema_extensions),
                'schema_extensions':self.schema_extensions[:40],
                'decode_note':('Newer native fields are present. Existing scalar values and same-length names can be edited safely; structural edits require additional schema recovery.' if self.schema_extensions else ''),
                'text':json.dumps(self.root,ensure_ascii=False,indent=2)}

    def stage(self,text):
        root=normalize(json.loads(text),'RootObject',self.schema)
        if self.schema_extensions:patch_known_fields_in_place(self.original,self.baseline,root,self.schema)
        if root!=self.root:
            self.undo.append(self.root);self.undo=self.undo[-30:];self.redo.clear();self.root=root
        return self.status()

    def history(self,redo=False):
        source,dest=(self.redo,self.undo) if redo else (self.undo,self.redo)
        if source:dest.append(self.root);self.root=source.pop()
        return self.status()

    def discard(self):
        self.root=copy.deepcopy(self.baseline)
        self.undo.clear()
        self.redo.clear()
        return self.status()

    def export(self):
        if self.root==self.baseline:return self.original
        if self.schema_extensions:
            return patch_known_fields_in_place(self.original,self.baseline,self.root,self.schema)
        data=build_buffer(self.root,self.schema,self.identifier)
        if TypedReader(data,self.schema).decode()!=self.root:raise ValueError('Typed FlatBuffer verification failed')
        return data
