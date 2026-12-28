#!/usr/bin/env python3
"""CMov FlatBuffer reader/rebuilder using the schema recovered from TRIBUTE 26.

Absent fields are None; explicit zero and empty vectors remain present.
JSON ulong values require an integer-safe consumer (Python), not JS Number.
"""
import argparse, collections, csv, hashlib, json, struct
from pathlib import Path

SCHEMA_PATH=Path(__file__).resolve().parent/'schemas'/'cam.json'
SCALARS={'ubyte':('B',1,'Uint8'),'ushort':('H',2,'Uint16'),'uint':('I',4,'Uint32'),'ulong':('Q',8,'Uint64'),'float':('f',4,'Float32')}

class Cam:
    def __init__(self,data,schema=None):
        self.data=data;self.schema=schema or json.loads(SCHEMA_PATH.read_text());self.tables=collections.Counter();self.fields=collections.Counter()
        if data[4:8]!=b'CMov':raise ValueError('Expected CMov file identifier')
    def read(self,p,n):
        if p<0 or p+n>len(self.data):raise ValueError(f'Out of bounds {p:#x}+{n}')
        return self.data[p:p+n]
    def scalar(self,p,fmt):return struct.unpack('<'+fmt,self.read(p,struct.calcsize('<'+fmt)))[0]
    def indirect(self,p):return p+self.scalar(p,'I')
    def field_positions(self,p,table):
        vt=p-self.scalar(p,'i');size=self.scalar(vt,'H');obj=self.scalar(vt+2,'H')
        if size<4 or size%2:raise ValueError('Bad vtable size')
        self.read(vt,size);self.read(p,obj)
        schema=self.schema[table];known={f['field_index'] for f in schema};positions={}
        for i in range((size-4)//2):
            delta=self.scalar(vt+4+2*i,'H')
            if delta:
                if i not in known:raise ValueError(f'Unknown present field {table}[{i}] at {p:#x}')
                if delta>=obj:raise ValueError('Invalid table field offset')
                positions[i]=p+delta
        return positions
    def table(self,p,table,depth=0):
        if depth>32:raise ValueError('Excessive nesting')
        positions=self.field_positions(p,table);out={};self.tables[table]+=1
        for f in self.schema[table]:
            name,typ=f['name'],f['type'];q=positions.get(f['field_index']);self.fields[table+'.'+name]+=q is not None
            if q is None:out[name]=None
            elif typ in SCALARS:out[name]=self.scalar(q,SCALARS[typ][0])
            elif typ=='string':
                s=self.indirect(q);n=self.scalar(s,'I');out[name]=self.read(s+4,n).decode('utf-8')
                if self.read(s+4+n,1)!=b'\0':raise ValueError('Missing string terminator')
            elif typ.startswith('['):
                inner=typ[1:-1];s=self.indirect(q);n=self.scalar(s,'I');arr=[]
                if n>1000000:raise ValueError('Vector too large')
                if inner in SCALARS:
                    fmt,width,_=SCALARS[inner];self.read(s+4,n*width);arr=[self.scalar(s+4+j*width,fmt) for j in range(n)]
                else:
                    self.read(s+4,n*4);arr=[self.table(self.indirect(s+4+j*4),inner,depth+1) for j in range(n)]
                out[name]=arr
            else:out[name]=self.table(self.indirect(q),typ,depth+1)
        return out
    def decode(self):return self.table(self.scalar(0,'I'),'RootObject')
    def metadata(self):return {'bytes':len(self.data),'sha256':hashlib.sha256(self.data).hexdigest(),'table_counts':dict(self.tables),'present_fields':dict(self.fields)}

def build(root,schema=None):
    import flatbuffers
    schema=schema or json.loads(SCHEMA_PATH.read_text());b=flatbuffers.Builder(1024*1024);b.ForceDefaults(True)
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
                    vals=[table(val,inner) for val in v];b.StartVector(4,len(vals),4)
                    for val in reversed(vals):b.PrependUOffsetTRelative(val)
                refs[name]=b.EndVector()
            else:refs[name]=table(v,ft)
        b.StartObject(max(f['field_index'] for f in schema[typ])+1)
        for f in reversed(schema[typ]):
            name,ft,idx=f['name'],f['type'],f['field_index'];v=obj[name]
            if v is None:continue
            if ft in SCALARS:getattr(b,'Prepend'+SCALARS[ft][2]+'Slot')(idx,v,0)
            else:b.PrependUOffsetTRelativeSlot(idx,refs[name],0)
        return b.EndObject()
    r=table(root,'RootObject');b.Finish(r,file_identifier=b'CMov');return bytes(b.Output())

def main():
    ap=argparse.ArgumentParser(description=__doc__);sub=ap.add_subparsers(dest='mode',required=True)
    dec=sub.add_parser('decode');dec.add_argument('input');dec.add_argument('--out',required=True)
    enc=sub.add_parser('build');enc.add_argument('json');enc.add_argument('output')
    test=sub.add_parser('roundtrip');test.add_argument('input');test.add_argument('--report',required=True)
    a=ap.parse_args()
    if a.mode=='build':Path(a.output).write_bytes(build(json.loads(Path(a.json).read_text())));return
    data=Path(a.input).read_bytes();reader=Cam(data);root=reader.decode();meta=reader.metadata();meta['moves']=len(root['data'])
    if a.mode=='roundtrip':
        rebuilt=build(root);new=Cam(rebuilt);decoded=new.decode()
        if decoded!=root:raise ValueError('Semantic roundtrip mismatch')
        meta.update({'rebuilt_bytes':len(rebuilt),'rebuilt_sha256':hashlib.sha256(rebuilt).hexdigest(),'all_fields_and_presence_equal':True,'byte_identical':rebuilt==data})
        Path(a.report).write_text(json.dumps(meta,indent=2));print(json.dumps(meta));return
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    (out/'cam.json').write_text(json.dumps(root,separators=(',',':')))
    with (out/'moves.csv').open('w',newline='') as f:
        fields=['vector_index','id','name','anim_node_hash_hex','categories_flag','reach_reference']
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
        for idx,row in enumerate(root['data']):
            writer.writerow({'vector_index':idx,'id':row['id'],'name':row['name'],'anim_node_hash_hex':f"{row['anim_node_hash']:016x}" if row['anim_node_hash'] is not None else '', 'categories_flag':json.dumps(row['categories_flag']), 'reach_reference':(row['unk32'] or {}).get('unk1')})
    (out/'summary.json').write_text(json.dumps(meta,indent=2));print(json.dumps(meta))
if __name__=='__main__':main()
