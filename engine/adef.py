#!/usr/bin/env python3
"""Read-only revision-6 decoded ADEF parser. Codec bridge handles compression.

Parses all definitions including recursive data trees, events, frames and pools.
Unknown names stay numeric; offsets are in the DECODED payload, not .adefs.
"""
import argparse, collections, hashlib, json, struct
from pathlib import Path
try:
    from .bxml import Reader, catalog, fnv1a64
except ImportError:  # Standalone parser entry point.
    from bxml import Reader, catalog, fnv1a64

KV_BOOL={0x0a2e3af4,0x0c3f823a,0x48de1308,0x6782648b,0x46c0c6bf,0x4d245f2b,0x5d651eef,0x60c09dc4,0xa6d0a4eb,0xa8fa930e,0xc248bcf4}
KV_INT={0x4425dada,0x654680ed,0x78d548c7,0x8ae38afe}
KV_HASH={0x73edde33,0x8e0b4bdf}
KV_FLOAT={0x19981a6f,0x4c980dcf,0xc8b22c04,0xe39d3da5}
KV_STRING={0x45991d01,0x9e3f108c,0xbe83f7fd}

class Adef(Reader):
    def count(self):
        n=self.scalar('I')
        if n>1000000:raise ValueError(f'Unexpected count {n} at {self.pos-4:#x}')
        return n
    def header(self):return self.read(4),self.count()
    def cstr(self):
        n=self.count();b=self.read(n)
        if not b or b[-1]!=0:raise ValueError(f'Non-terminated string at {self.pos-n:#x}')
        return b[:-1].decode('utf-8')
    def kv(self,compact=False):
        tag,n=self.header();out=[]
        if tag!=b'__vk':raise ValueError(f'Expected __vk at {self.pos-8:#x}, got {tag!r}')
        for _ in range(n):
            st=self.pos;k=int.from_bytes(self.read(4),'big')
            if k==0xdf4b0b8e:v=self.scalar('Q') if compact else self.cstr()
            elif k in KV_STRING:v=self.cstr()
            else:
                fmt='B' if k in KV_BOOL else 'I' if k in KV_INT else 'Q' if k in KV_HASH else 'f' if k in KV_FLOAT else None
                if not fmt:raise ValueError(f'Unknown KV {k:08x} at {st:#x}')
                v=self.scalar(fmt)
            out.append({'id':f'{k:08x}','value':v,'offset':st,'end':self.pos})
        return out
    def desc(self):
        tag,n=self.header()
        if tag!=b'csed':raise ValueError(f'Expected csed at {self.pos-8:#x}, got {tag!r}')
        return [self.cstr() for _ in range(n)]
    def sync(self):
        tag,n=self.header();v=[self.unpack('QQB') for _ in range(n)];return {'tag':tag.decode(),'values':v,'tail':self.scalar('Q')}
    def trans(self):
        tag,n=self.header();return {'tag':tag.decode(),'values':[self.kv() for _ in range(n)]}
    def barg(self):
        st=self.pos;kind=int.from_bytes(self.read(4),'big');tag,n=self.header();bargs=[self.unpack('QB') for _ in range(n)]
        tag2,n2=self.header();candidates=[list(self.unpack('QB')) for _ in range(n2)]
        if kind==0x4bff8647:
            extra=[self.scalar('f') for _ in range(n2)];tail=self.scalar('B')
        elif kind==0x2f05210f:
            extra=[self.unpack('Hff') for _ in range(n2)];tail=self.unpack('QB')
        elif kind==0x76a50fdc:extra=[];tail=self.unpack('QB')
        elif kind==0x1a8aecaf:extra=[self.scalar('H') for _ in range(n2)];tail=self.unpack('QB')
        elif kind==0xeb7ad409:extra=[self.unpack('ff') for _ in range(n2)];tail=self.scalar('I')
        elif kind==0xf342c816:extra=[];tail=None
        else:raise ValueError(f'Unknown barg {kind:08x} at {st:#x}')
        return {'kind':f'{kind:08x}','bargs_tag':tag.decode(),'candidates_tag':tag2.decode(),'bargs':bargs,'candidates':candidates,'extra':extra,'tail':tail,'offset':st,'end':self.pos}
    def data_node(self,depth=0,tagged=True):
        if depth>200:raise ValueError('Tree nesting limit')
        st=self.pos
        if tagged:
            tag,kind=self.header()
            if tag!=b'edon':raise ValueError(f'Expected edon at {st:#x}, got {tag!r}')
        else:kind=self.count()
        if kind not in (1,2):raise ValueError(f'Unknown data node {kind} at {st:#x}')
        flag=self.scalar('B' if kind==1 else 'I');kv=self.kv(True);out={'type':kind,'flag':flag,'kv':kv,'offset':st}
        if kind==2:
            out['hash'],out['value']=self.unpack('Qf');childtag,n=self.header();children=[]
            for _ in range(n):
                h,v=self.unpack('Qf');children.append({'hash':h,'value':v,'node':self.data_node(depth+1,False)})
            out['children_tag']=childtag.decode();out['children']=children
        out['end']=self.pos;return out
    def events(self):
        tag,n=self.header()
        if tag!=b'tnve':raise ValueError(f'Expected tnve at {self.pos-8:#x}, got {tag!r}')
        out=[]
        for _ in range(n):
            st=self.pos;h,event_id,flag=self.unpack('QIB');e={'hash':h,'id':event_id,'flag':flag,'offset':st}
            if not flag:e['value3'],e['value4']=self.unpack('IQ')
            trigger_tag,nt=self.header();e['triggers']=[self.unpack('Qf') for _ in range(nt)]
            args_tag,nf=self.header();e['arg_indices']=[self.scalar('H') for _ in range(nf)]
            e['end']=self.pos;out.append(e)
        return out
    def state(self):
        st=self.pos;kv=self.kv();sync=self.sync();t0=self.trans();t1=self.trans();data=self.data_node();descs=self.desc();events=self.events()
        name=next((x['value'] for x in kv if x['id']=='df4b0b8e'),None)
        return {'name':name,'kv':kv,'sync':sync,'trans0':t0,'trans1':t1,'data':data,'descriptors':descs,'events':events,'offset':st,'end':self.pos}
    def group(self):
        st=self.pos;name=self.cstr();descs=self.desc();tag,n=self.header();members=[self.scalar('Q') for _ in range(n)];members_tag=tag.decode();barg=self.barg();tag,n=self.header();sels=[self.barg() for _ in range(n)]
        return {'name':name,'descriptors':descs,'members_tag':members_tag,'selectors_tag':tag.decode(),'members':members,'barg':barg,'selectors':sels,'offset':st,'end':self.pos}
    def prefix(self):
        tag,version=self.header()
        if tag!=b'epyt' or version!=0:raise ValueError('Unknown payload type')
        self.xml_chunks=[]
        while self.data[self.pos+8:self.pos+12]==b'BX\1\0':
            st=self.pos;tag,n=self.header();roots=[self.document() for _ in range(n)]
            self.xml_chunks.append({'tag':tag.decode(),'roots':roots,'offset':st,'end':self.pos})
        tag,n=self.header()
        if tag!=b'sgra':raise ValueError('Missing args pool')
        self.args=[]
        for _ in range(n):
            st=self.pos;h,kind=self.unpack('QB')
            fmt={1:'B',2:'i',3:'f',5:'Q'}.get(kind)
            v=self.cstr() if kind==4 else self.scalar(fmt) if fmt else None
            if kind not in (1,2,3,4,5):raise ValueError('Unknown pool type')
            self.args.append({'hash':h,'type':kind,'value':v,'offset':st,'end':self.pos})
        tag,n=self.header()
        if tag!=b'sdmc':raise ValueError('Missing commands pool')
        self.cmds=[self.scalar('Q') for _ in range(n)]
        tag,n=self.header()
        if tag!=b'rmts' or n!=1:raise ValueError('Missing state mirror')
        self.mirror=[]
        for size in (16,4,16,5):
            m=self.count();st=self.pos;raw=self.read(m*size);self.mirror.append({'count':m,'offset':st,'entry_bytes':size,'raw_hex':raw.hex()})
        tag,self.definition_count=self.header()
        if tag!=b'feda':raise ValueError(f'Missing definitions at {self.pos-8:#x}: {tag!r}')
    def definitions(self):
        for index in range(self.definition_count):
            st=self.pos;tag,ns=self.header()
            if tag!=b'tats':raise ValueError(f'Expected tats for def {index} at {st:#x}, got {tag!r}')
            states=[self.state() for _ in range(ns)];tag,ng=self.header()
            if tag!=b'_prg':raise ValueError(f'Expected _prg for def {index} at {self.pos-8:#x}: {tag!r}')
            groups=[self.group() for _ in range(ng)]
            yield {'index':index,'states':states,'groups':groups,'offset':st,'end':self.pos}

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('payload');ap.add_argument('--out',required=True);ap.add_argument('--limit',type=int,default=0)
    a=ap.parse_args();data=Path(a.payload).read_bytes();r=Adef(data);r.prefix();out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    stats=collections.Counter();rows=[]
    with (out/'definitions.ndjson').open('w') as f:
        for d in r.definitions():
            f.write(json.dumps(d,separators=(',',':'))+'\n');stats['definitions']+=1;stats['states']+=len(d['states']);stats['groups']+=len(d['groups'])
            for s in d['states']:stats['events']+=len(s['events'])
            if a.limit and stats['definitions']>=a.limit:break
    (out/'prefix.json').write_text(json.dumps({'xml_chunks':r.xml_chunks,'args':r.args,'cmds':r.cmds,'mirror':r.mirror,'definition_count':r.definition_count},indent=2))
    meta={'payload_sha256':hashlib.sha256(data).hexdigest(),'payload_bytes':len(data),'parsed_bytes':r.pos,'trailing_bytes':len(data)-r.pos,'stats':dict(stats)}
    (out/'summary.json').write_text(json.dumps(meta,indent=2));print(json.dumps(meta))
if __name__=='__main__':main()
