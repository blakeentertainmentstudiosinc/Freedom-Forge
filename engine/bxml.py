#!/usr/bin/env python3
"""Verified BX version-1 reader/writer from the supplied AnimEditor parser."""
import struct

class Reader:
    def __init__(self,data,offset=0): self.data=data; self.pos=offset
    def read(self,n):
        if n<0 or self.pos+n>len(self.data):raise ValueError(f'Out of bounds at {self.pos:#x}, size={n}')
        v=self.data[self.pos:self.pos+n];self.pos+=n;return v
    def unpack(self,fmt):return struct.unpack('<'+fmt,self.read(struct.calcsize('<'+fmt)))
    def scalar(self,fmt):return self.unpack(fmt)[0]
    def string(self,n):
        s=self.read(n)
        if self.read(1)!=b'\0':raise ValueError(f'Expected NUL at {self.pos-1:#x}')
        return s.decode('utf-8')
    def node(self):
        st=self.pos;tag,kind=self.unpack('HB')
        out={'tag':tag,'type':kind,'offset':st}
        if kind==1:
            n,nchild,nattr=self.unpack('BHB');out['name']=self.string(n)
            out['children']=[self.node() for _ in range(nchild)]
            out['attributes']=[self.node() for _ in range(nattr)]
        elif kind==4:
            nc,n=self.unpack('BH');out['value']=self.string(n)
            out['children']=[self.node() for _ in range(nc)]
        elif kind==5:
            n=self.scalar('B');out['name']=self.string(n);out['value']=self.node()
        else:raise ValueError(f'Unknown BX node {kind} at {st:#x}')
        out['end']=self.pos;return out
    def document(self):
        if self.read(4)!=b'BX\1\0':raise ValueError('Unsupported BXML header')
        return self.node()

def encode_node(n):
    out=struct.pack('<HB',n['tag'],n['type']);kind=n['type']
    if kind==1:
        s=n['name'].encode();kids=n['children'];attrs=n['attributes']
        out+=struct.pack('<BHB',len(s),len(kids),len(attrs))+s+b'\0'
        out+=b''.join(encode_node(x) for x in kids+attrs)
    elif kind==4:
        s=n['value'].encode();kids=n['children']
        out+=struct.pack('<BH',len(kids),len(s))+s+b'\0'+b''.join(encode_node(x) for x in kids)
    elif kind==5:
        s=n['name'].encode();out+=struct.pack('<B',len(s))+s+b'\0'+encode_node(n['value'])
    else:raise ValueError('Unknown BXML node type')
    return out

def encode_document(n):return b'BX\1\0'+encode_node(n)
def attributes(n):return {x['name']:x['value']['value'] for x in n.get('attributes',[])}
def catalog(root):
    return [dict(attributes(c),arguments=[dict(attributes(a),children=a.get('children',[])) for a in c['children']]) for c in root['children']]
def fnv1a64(s):
    h=0xcbf29ce484222325
    for x in s.encode('utf-8'):h=((h^x)*0x100000001b3)&0xffffffffffffffff
    return h
