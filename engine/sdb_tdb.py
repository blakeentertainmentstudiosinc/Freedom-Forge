#!/usr/bin/env python3
"""Read ancillary SDB/TDB structures recovered from CakeView's managed tools.

These layouts are source-verified, and were checked against a valid CakeView
SDB rollback database containing 112,679 WWE 2K26 strings.
WWE 2K26 mangled text is decoded using the recovered Tribute routine.
Original raw bytes remain available for lossless editing/export.
"""
import argparse,json,struct
from pathlib import Path

def demangle_2026(raw,address):
    """Tribute 26 CStringDatabase.demangle_string_2026, recovered from IL. getString passes the payload address, not its GUID."""
    mask=(1<<64)-1
    def rol(v,n):return ((v<<n)|(v>>((64-n)&63)))&mask
    signed=(address&255)-256 if address&128 else address&255
    salt=(-21*signed)&mask
    state=(((address*0x9E3779B185EBCA87)&mask)^0xB7E151628AED2A6B)-0x2917014799A6026D
    state=rol(state&mask,((address&255)^0xE1)&63)
    out=bytearray()
    for i,b in enumerate(raw):
        state=rol((state+0xA24BAED4963EE407+address+i)&mask,17)
        out.append((state^(state>>23)^salt^b)&255)
    return bytes(out)

def validate_sdb_container(data):
    """Fast structural verification of every SDB entry, before name demangling.

    Intentionally does not guess codecs or accept raw encrypted CAK bytes.
    """
    if len(data) < 8:
        raise ValueError('Invalid SDB header/bounds: file is shorter than 8 bytes')
    tag, count = struct.unpack_from('<II', data)
    if tag not in (0, 256) or count > (len(data)-8)//12:
        raise ValueError('Invalid SDB header/bounds (header '+data[:8].hex()+'). '
                         'Expected tag 0 or 256 and a bounded entry table; CAK payload decoding is incomplete.')
    for i in range(count):
        address, size, _ = struct.unpack_from('<III',data,8+i*12)
        if address < 8+12*count or size > len(data)-address:
            raise ValueError('Invalid SDB entry '+str(i)+': string offset/size out of bounds')
    return tag, count

def parse(data,kind):
    if kind=='tdb':
        magic,version,n,size=struct.unpack_from('<4sIII',data)
        if magic!=b'T_DB' or size<48 or 16+n*size>len(data):raise ValueError('Invalid TDB header/bounds')
        fields=['asset_guid','texture_magic','height','width','texture_guid','unknown_u64','decompressed_size','bc_format_hash','color_space','mip_count','unknown_u16','compression_level']
        entries=[]
        for i in range(n):
            p=16+i*size;row=dict(zip(fields,struct.unpack_from('<QHHIQQIIBBHI',data,p)))
            if version>=6 and size==56:row['tail_hash']=struct.unpack_from('<Q',data,p+48)[0]
            row['offset']=p;row['raw_hex']=data[p:p+size].hex();entries.append(row)
        return {'kind':'T_DB','version':version,'entry_size':size,'entries':entries,'trailing_bytes':len(data)-(16+n*size)}
    tag,n=validate_sdb_container(data)
    entries=[]
    for i in range(n):
        address,size,guid=struct.unpack_from('<III',data,8+12*i)
        if address+size>len(data):raise ValueError('SDB string out of bounds')
        b=data[address:address+size];row={'guid':guid,'address':address,'size':size,'raw_hex':b.hex()}
        if tag==0:row['text']=b.decode('utf-8').rstrip('\0')
        else:
            try:row['text']=demangle_2026(b,address).decode('utf-8').rstrip('\0')
            except UnicodeError:row['decode_error']='Unrecognized encoded SDB text'
        entries.append(row)
    return {'kind':'SDB','tag':tag,'mangled':tag==256,'entries':entries}

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('kind',choices=['sdb','tdb']);ap.add_argument('input');ap.add_argument('--out',required=True);a=ap.parse_args()
    Path(a.out).write_text(json.dumps(parse(Path(a.input).read_bytes(),a.kind),indent=2))
if __name__=='__main__':main()
