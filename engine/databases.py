"""Preserving SDB string and TDB texture database editing."""
import copy,hashlib,json,struct
from pathlib import Path
from engine.sdb_tdb import parse, demangle_2026
TDB_FIELDS={'asset_guid':('Q',0),'texture_magic':('H',8),'height':('H',10),'width':('I',12),'texture_guid':('Q',16),'unknown_u64':('Q',24),'decompressed_size':('I',32),'bc_format_hash':('I',36),'color_space':('B',40),'mip_count':('B',41),'unknown_u16':('H',42),'compression_level':('I',44),'tail_hash':('Q',48)}
def integer(v,fmt):
    if isinstance(v,str):v=int(v,0) if v.lower().startswith('0x') else int(v)
    if type(v) is not int:raise ValueError('Database values must be integers')
    try:struct.pack('<'+fmt,v)
    except struct.error as e:raise ValueError('Database value exceeds its stored range') from e
    return v
class DatabaseWorkspace:
    def __init__(self,data,name,kind):
        self.original=bytes(data);self.name=Path(name).name;self.kind=kind.lower();self.source=parse(data,self.kind);self.undo=[];self.redo=[]
        self.entries=[]
        for i,r in enumerate(self.source['entries']):
            if self.kind=='sdb':self.entries.append(dict(source_index=i,guid=r['guid'],**({'text':r['text']} if 'text' in r else {'raw_hex':r['raw_hex']})))
            else:self.entries.append({k:v for k,v in r.items() if k not in ('offset','raw_hex')})
        self.baseline=copy.deepcopy(self.entries)
    def status(self):return {'name':self.name,'kind':self.kind,'mangled':self.source.get('mangled',False),'changed':self.entries!=self.baseline,'count':len(self.entries),'sha256':hashlib.sha256(self.original).hexdigest(),'undo':len(self.undo),'redo':len(self.redo),'decoded_names':self.decoded_names(),'text':json.dumps(self.entries,indent=2)}
    def decoded_names(self):
        if self.kind!='sdb':return []
        from engine.sdb_tdb import demangle_2026
        result=[]
        for r in self.entries:
            if 'text' not in r and r['source_index'] is None:continue
            try:text=r['text'] if 'text' in r else demangle_2026(bytes.fromhex(r['raw_hex']),self.source['entries'][r['source_index']]['address']).decode('utf-8').rstrip('\0')
            except (ValueError,UnicodeError):continue
            result.append({'guid':r['guid'],'name':text})
        return result
    def clean(self,entries):
        if not isinstance(entries,list) or len(entries)>1000000:raise ValueError('Expected database entry list')
        if self.kind=='tdb' and len(entries)!=len(self.baseline):raise ValueError('Keep the original TDB entry count and order')
        result=[];used=set()
        for i,r in enumerate(entries):
            if not isinstance(r,dict):raise ValueError('Expected database entry')
            if self.kind=='tdb':
                if set(r)!=set(self.baseline[i]):raise ValueError('Keep the complete original TDB fields')
                result.append({k:integer(v,TDB_FIELDS[k][0]) for k,v in r.items()})
            else:
                key='raw_hex' if self.source['mangled'] and 'raw_hex' in r else 'text'
                if set(r)!={'source_index','guid',key}:raise ValueError('Expected source_index, guid and '+key)
                index=r['source_index']
                if index is not None:
                    if type(index) is not int or not 0<=index<len(self.baseline) or index in used:raise ValueError('Invalid SDB source index')
                    used.add(index)
                v=r[key]
                if not isinstance(v,str):raise ValueError('Expected SDB text or hex')
                if key=='raw_hex':v=bytes.fromhex(v).hex()
                elif '\0' in v:raise ValueError('SDB names cannot contain embedded nulls')
                result.append(dict(source_index=index,guid=integer(r['guid'],'I'),**{key:v}))
        return result
    def build(self,entries):
        if entries==self.baseline:return self.original
        if self.kind=='tdb':
            out=bytearray(self.original)
            for i,r in enumerate(entries):
                off=16+i*self.source['entry_size']
                for k,v in r.items():fmt,delta=TDB_FIELDS[k];struct.pack_into('<'+fmt,out,off+delta,v)
            return bytes(out)
        old=self.source['entries'];old_end=8+12*len(old)
        new_end=8+12*len(entries);shift=new_end-old_end
        payload=bytearray(self.original[old_end:]);header=bytearray(struct.pack('<II',self.source['tag'],len(entries)))
        for r in entries:
            index=r['source_index'];prior=old[index] if index is not None else None
            if 'text' in r:
                # Preserve the exact terminator bytes for unchanged original text.
                unchanged=prior is not None and r['text']==prior.get('text')
                plain=(demangle_2026(bytes.fromhex(prior['raw_hex']),prior['address']) if self.source['mangled'] else bytes.fromhex(prior['raw_hex'])) if unchanged else r['text'].encode('utf-8')+b'\0'
            else:
                raw=bytes.fromhex(r['raw_hex'])
                plain=demangle_2026(raw,prior['address']) if prior else None
                unchanged=prior is not None and raw==bytes.fromhex(prior['raw_hex'])
            if unchanged:
                address=prior['address']+shift;size=prior['size']
                if address<new_end:raise ValueError('SDB payload overlaps its entry table')
                if self.source['mangled'] and shift:
                    pos=prior['address']-old_end
                    payload[pos:pos+size]=demangle_2026(plain,address)
            else:
                address=new_end+len(payload)
                b=(demangle_2026(plain,address) if self.source['mangled'] else plain) if plain is not None else raw
                size=len(b);payload.extend(b)
            header.extend(struct.pack('<III',address,size,r['guid']))
        return bytes(header)+payload
    def verified(self,entries):
        data=self.build(entries);decoded=parse(data,self.kind)
        if len(decoded['entries'])!=len(entries):raise ValueError('Database entry verification failed')
        for wanted,actual in zip(entries,decoded['entries']):
            for k,v in wanted.items():
                if k=='source_index':continue
                if k=='raw_hex' and self.source.get('mangled') and wanted['source_index'] is not None:
                    original_address=self.source['entries'][wanted['source_index']]['address']
                    if demangle_2026(bytes.fromhex(v),original_address)!=demangle_2026(bytes.fromhex(actual[k]),actual['address']):
                        raise ValueError('Encoded SDB relocation verification failed')
                elif actual.get(k)!=v:raise ValueError('Database field verification failed: '+k)
        return data
    def stage(self,text):
        entries=self.clean(json.loads(text));self.verified(entries)
        if entries!=self.entries:self.undo.append(self.entries);self.undo=self.undo[-30:];self.redo.clear();self.entries=entries
        return self.status()
    def history(self,redo=False):
        source,dest=(self.redo,self.undo) if redo else (self.undo,self.redo)
        if source:dest.append(self.entries);self.entries=source.pop()
        return self.status()
    def discard(self):
        self.entries=copy.deepcopy(self.baseline)
        self.undo.clear()
        self.redo.clear()
        return self.status()

    def export(self):return self.verified(self.entries)
