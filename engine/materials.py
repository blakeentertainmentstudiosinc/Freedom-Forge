"""Native preserving MTLs v6 editor, recovered from supplied MtlSync IL.

MTL! blocks 3/4 only. All writes patch validated existing value slots; no
layout guessing, new properties, conversion, or external executable calls.
"""
import copy
import json
import math
import struct
from pathlib import Path
from engine.bxml import fnv1a64

LIMIT=64*1024*1024
TYPES={0:'Int',1:'Bool',2:'Float',3:'Vec2',4:'Vec3',5:'Vec4',6:'String',7:'Hash'}

def align(n,a=4):return (n+a-1)//a*a

def parse(data):
    if len(data)>LIMIT:raise ValueError('Material file exceeds 64 MiB')
    def require(pos,size,end=None):
        if pos<0 or size<0 or pos+size>(len(data) if end is None else end):raise ValueError('Truncated or invalid material bounds')
    def read(fmt,pos,end=None):
        require(pos,struct.calcsize('<'+fmt),end);return struct.unpack_from('<'+fmt,data,pos)
    def string(start,size,offset):
        require(start,size)
        if not 0<=offset<size:raise ValueError('Material string offset out of bounds')
        stop=data.find(b'\0',start+offset,start+size)
        if stop<0:raise ValueError('Unterminated material string')
        try:value=data[start+offset:stop].decode('ascii')
        except UnicodeError as e:raise ValueError('Unsupported non-ASCII material string') from e
        return value,(start+offset,stop-start-offset+1)
    magic,version,ssize=read('4sII',0)
    if magic!=b'MTLs' or version!=6:raise ValueError('Open a decoded MTLs version 6 file; compressed containers and older versions are not supported')
    require(12,ssize);pos=align(12+ssize);count=read('I',pos)[0];pos+=4
    if count>65536:raise ValueError('Too many materials')
    require(pos,count*10)
    hashes=read(str(count)+'Q',pos) if count else ();pos+=count*8
    names=read(str(count)+'H',pos) if count else ();pos=align(pos+count*2)
    materials=[];slots=[]
    for i in range(count):
        name,_=string(12,ssize,names[i])
        bm,bv,lsize=read('4sII',pos);pos+=12
        if bm!=b'MTL!' or bv not in (3,4):raise ValueError('Only MTL! block versions 3 and 4 are supported')
        ls=pos;require(ls,lsize);shader,_=string(ls,lsize,0);template,_=string(ls,lsize,len(shader)+1)
        pos=align(pos+lsize);require(pos,11)
        # Preserve shader/template indices and reserved bytes; expose known flags.
        flagpos=pos+4
        flags=dict(zip(('alpha_blend','alpha_test','standard_lighting','vertex_shader_option'),read('4B',flagpos)))
        pos=align(pos+11);n,size=read('II',pos);pos+=8;base=pos;end=base+size;require(base,size)
        if n>65536 or n*9>size:raise ValueError('Invalid material property count')
        name_offsets=read(str(n)+'I',base,end) if n else ()
        name_hashes=read(str(n)+'I',base+4*n,end) if n else ()
        kinds=read(str(n)+'B',base+8*n,end) if n else ()
        if any(k not in TYPES for k in kinds):raise ValueError('Unknown material property type')
        pointed=sum({3:8,4:12,5:16,7:8}.get(k,0) for k in kinds)
        values=base+align(n*9,16)+pointed
        if n:require(values,4*n,end)
        props=[];pslots=[]
        for j,k in enumerate(kinds):
            pname,_=string(ls,lsize,name_offsets[j]);vp=values+4*j
            if k in (0,1):value=read('i',vp,end)[0];slot=(vp,'i',4)
            elif k==2:value=read('f',vp,end)[0];slot=(vp,'f',4)
            elif k==6:
                offset=read('i',vp,end)[0];value,(sp,capacity)=string(ls,lsize,offset);slot=(sp,'s',capacity)
            else:
                offset=read('i',vp,end)[0];fmt={3:'2f',4:'3f',5:'4f',7:'Q'}[k];length=struct.calcsize('<'+fmt);ptr=base+offset
                if ptr<base+align(9*n,16) or ptr+length>values:raise ValueError('Material value pointer outside its data section')
                v=read(fmt,ptr,end);value=f'0x{v[0]:016x}' if k==7 else list(v);slot=(ptr,fmt,length)
            nums=value if isinstance(value,list) else [value]
            if any(isinstance(v,float) and not math.isfinite(v) for v in nums):raise ValueError('Non-finite material value')
            props.append(dict(name=pname,type=TYPES[k],name_hash=f'0x{name_hashes[j]:08x}',value=value));pslots.append(slot)
        materials.append(dict(name=name,hash=f'0x{hashes[i]:016x}',block_version=bv,shader=shader,template=template,flags=flags,properties=props))
        slots.append(dict(flags=flagpos,properties=pslots));pos=align(end)
    require(pos,0)
    return dict(version=version,materials=materials,trailing_bytes=len(data)-pos),slots

def texture_asset_hash(path):
    if not isinstance(path,str) or not path.strip() or '\0' in path:raise ValueError('Enter a game-relative texture path')
    path=path.replace(chr(92),'/').strip()
    if path.startswith('/') or ':' in path or any(p in ('','..','.') for p in path.split('/')):raise ValueError('Use a game-relative texture path without parent traversal')
    if not path.isascii():raise ValueError('Texture hash paths currently require ASCII')
    path=path.lower()
    path=path[:-4]+'.tex' if path.endswith('.dds') else path if path.endswith('.tex') else path+'.tex'
    return fnv1a64(path)

class MaterialWorkspace:
    def __init__(self,data,name):
        self.original=bytes(data);self.name=Path(name).name;self.source,self.slots=parse(self.original)
        self.baseline=self.source['materials'];self.entries=copy.deepcopy(self.baseline);self.undo=[];self.redo=[]
    def status(self):
        return dict(name=self.name,count=len(self.entries),changed=self.entries!=self.baseline,undo=len(self.undo),redo=len(self.redo),version=6,text=json.dumps(self.entries,indent=2),trailing_bytes=self.source['trailing_bytes'])
    def build(self,entries):
        if not isinstance(entries,list) or len(entries)!=len(self.baseline):raise ValueError('Keep the original material count and order')
        out=bytearray(self.original)
        for original,row,slots in zip(self.baseline,entries,self.slots):
            if not isinstance(row,dict) or set(row)!=set(original):raise ValueError('Keep all material fields')
            for key in ('name','hash','block_version','shader','template'):
                if row[key]!=original[key]:raise ValueError('Material '+key+' is read-only in preserving mode')
            flags=row['flags']
            if not isinstance(flags,dict) or set(flags)!=set(original['flags']):raise ValueError('Keep the known material flags')
            for j,key in enumerate(original['flags']):
                if type(flags[key]) is not int or not 0<=flags[key]<=255:raise ValueError('Material flags require a byte value')
                out[slots['flags']+j]=flags[key]
            if not isinstance(row['properties'],list) or len(row['properties'])!=len(original['properties']):raise ValueError('Keep the original properties')
            for prior,prop,(pos,fmt,size) in zip(original['properties'],row['properties'],slots['properties']):
                if not isinstance(prop,dict) or set(prop)!=set(prior) or any(prop[k]!=prior[k] for k in ('name','type','name_hash')):raise ValueError('Property identity and type are read-only')
                value=prop['value']
                if value==prior['value']:continue
                try:
                    if fmt=='s':
                        if not isinstance(value,str) or '\0' in value:raise ValueError('Expected material text without nulls')
                        raw=value.encode('ascii')+b'\0'
                        if len(raw)>size:raise ValueError('Material text must fit the original string slot')
                        out[pos:pos+size]=raw.ljust(size,b'\0')
                    elif fmt=='Q':
                        if not isinstance(value,str):raise ValueError('Texture hashes must be quoted decimal or hexadecimal strings')
                        struct.pack_into('<Q',out,pos,int(value,0) if value.lower().startswith('0x') else int(value))
                    elif fmt=='i':
                        if type(value) is not int:raise ValueError('Expected an integer material value')
                        struct.pack_into('<i',out,pos,value)
                    else:
                        vals=value if isinstance(value,list) else [value]
                        if len(vals)!=(int(fmt[:-1]) if fmt[:-1] else 1) or any(type(v) not in (int,float) or not math.isfinite(v) for v in vals):raise ValueError('Expected finite float components')
                        struct.pack_into('<'+fmt,out,pos,*vals)
                except (struct.error,OverflowError,UnicodeError) as e:raise ValueError('Material value exceeds its stored range') from e
        return bytes(out)
    def verified(self,entries):
        data=self.build(entries);actual,_=parse(data)
        # Float edits are normalized to their stored float32 value. Everything
        # else must reparse exactly, catching shared string/value alias edits.
        expected=copy.deepcopy(entries)
        for row in expected:
            for prop in row['properties']:
                if prop['type'] in ('Float','Vec2','Vec3','Vec4'):
                    vals=prop['value'] if isinstance(prop['value'],list) else [prop['value']]
                    vals=[struct.unpack('<f',struct.pack('<f',v))[0] for v in vals]
                    prop['value']=vals if isinstance(prop['value'],list) else vals[0]
                elif prop['type']=='Hash':
                    v=prop['value'];prop['value']=f'0x{int(v,0) if v.lower().startswith("0x") else int(v):016x}'
        if actual['materials']!=expected:raise ValueError('Material verification failed: a shared value or string affected another field')
        return data,actual['materials']
    def stage(self,text):
        entries=json.loads(text);_,entries=self.verified(entries)
        if entries!=self.entries:self.undo.append(self.entries);self.undo=self.undo[-30:];self.redo.clear();self.entries=entries
        return self.status()
    def history(self,redo=False):
        source,dest=(self.redo,self.undo) if redo else (self.undo,self.redo)
        if source:dest.append(self.entries);self.entries=source.pop()
        return self.status()
    def discard(self):
        self.entries=copy.deepcopy(self.baseline);self.undo.clear();self.redo.clear();return self.status()
    def export(self):return self.verified(self.entries)[0]
    def texture_path(self,material,prop,path):
        if type(material) is not int or type(prop) is not int or not 0<=material<len(self.entries) or not 0<=prop<len(self.entries[material]['properties']):raise ValueError('Choose a material property')
        if not isinstance(path,str) or not path.strip() or '\0' in path:raise ValueError('Enter a texture asset path')
        root=copy.deepcopy(self.entries);p=root[material]['properties'][prop]
        if p['type']!='Hash':raise ValueError('Choose a Hash property for a texture reference')
        p['value']=f'0x{texture_asset_hash(path):016x}'
        return self.stage(json.dumps(root))
