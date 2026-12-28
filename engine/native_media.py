"""Freedom Forge built-in texture codec and conservative CAK identification.

No CakeView/Tribute process and no downloaded dependency is involved.
Supported formats are deliberately enumerated; unsupported compressed formats
are rejected rather than returning corrupted pixels.
"""
import io
import struct
import zlib
from pathlib import PurePath

LIMIT = 96 * 1024 * 1024
MAX_PIXELS = 4096 * 4096
PNG_MAGIC = b'\x89PNG\r\n\x1a\n'

def _dimensions(w, h):
    if not (0 < w <= 4096 and 0 < h <= 4096 and w*h <= MAX_PIXELS):
        raise ValueError('Texture dimensions must be between 1 and 4096')

def _chunk(typ, data):
    return struct.pack('>I',len(data))+typ+data+struct.pack('>I',zlib.crc32(typ+data))

def make_png(width,height,rgba):
    _dimensions(width,height)
    if len(rgba)!=width*height*4:raise ValueError('RGBA buffer size mismatch')
    raw=b''.join(b'\0'+rgba[i:i+width*4] for i in range(0,len(rgba),width*4))
    return PNG_MAGIC+_chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,6,0,0,0))+_chunk(b'IDAT',zlib.compress(raw,6))+_chunk(b'IEND',b'')

def png_pixels(data):
    if len(data)>LIMIT or not data.startswith(PNG_MAGIC):raise ValueError('Expected a PNG file smaller than 96 MB')
    offset=8; idat=[];ihdr=None;ended=False
    while offset<len(data):
        if offset+12>len(data):raise ValueError('Truncated PNG chunk')
        n=struct.unpack_from('>I',data,offset)[0]
        if n>LIMIT or offset+12+n>len(data):raise ValueError('Invalid PNG chunk size')
        typ=data[offset+4:offset+8];chunk=data[offset+8:offset+8+n]
        if zlib.crc32(typ+chunk)!=struct.unpack_from('>I',data,offset+8+n)[0]:raise ValueError('PNG CRC check failed')
        offset+=12+n
        if typ==b'IHDR':
            if ihdr is not None or n!=13:raise ValueError('Invalid PNG header')
            w,h,depth,color,comp,flt,interlace=struct.unpack('>IIBBBBB',chunk)
            _dimensions(w,h)
            if depth!=8 or color not in (2,6) or comp or flt or interlace:
                raise ValueError('Only 8-bit RGB/RGBA, non-interlaced PNG is supported')
            ihdr=(w,h,3 if color==2 else 4)
        elif typ==b'IDAT':
            if ihdr is None:raise ValueError('Missing PNG header')
            idat.append(chunk)
        elif typ==b'IEND':ended=True;break
        elif typ[0]&32==0 and typ not in (b'sRGB',b'gAMA',b'cHRM',b'PLTE'):
            raise ValueError('Unsupported critical PNG chunk')
    if not ihdr or not ended:raise ValueError('Incomplete PNG')
    w,h,bpp=ihdr;stride=w*bpp; expected=(stride+1)*h
    comp=b''.join(idat)
    decomp=zlib.decompressobj();raw=decomp.decompress(comp,expected+1)
    if len(raw)!=expected or not decomp.eof or decomp.unconsumed_tail or decomp.unused_data:
        raise ValueError('PNG scanline length mismatch')
    prev=bytearray(stride);out=bytearray(w*h*4);pos=0
    for y in range(h):
        fl=raw[pos];pos+=1;row=bytearray(raw[pos:pos+stride]);pos+=stride
        if fl>4:raise ValueError('Unsupported PNG filter')
        for i in range(stride):
            a=row[i-bpp] if i>=bpp else 0;b=prev[i];c=prev[i-bpp] if i>=bpp else 0
            if fl==1:row[i]=(row[i]+a)&255
            elif fl==2:row[i]=(row[i]+b)&255
            elif fl==3:row[i]=(row[i]+((a+b)//2))&255
            elif fl==4:
                p=a+b-c;pa=abs(p-a);pb=abs(p-b);pc=abs(p-c)
                row[i]=(row[i]+(a if pa<=pb and pa<=pc else b if pb<=pc else c))&255
        for x in range(w):
            a=x*bpp;b=(y*w+x)*4;out[b:b+3]=row[a:a+3];out[b+3]=row[a+3] if bpp==4 else 255
        prev=row
    return w,h,bytes(out)

def png_to_dds(data):
    """Encode a PNG as a standard uncompressed 32-bit BGRA DDS with alpha."""
    w,h,rgba=png_pixels(data)
    header=bytearray(128);header[:4]=b'DDS '
    struct.pack_into('<7I',header,4,124,0x100F,h,w,w*4,0,0)
    struct.pack_into('<I',header,12,h);struct.pack_into('<I',header,16,w)
    struct.pack_into('<I',header,76,32) # pixel format structure size
    struct.pack_into('<I',header,80,0x41) # DDPF_RGB | ALPHAPIXELS
    struct.pack_into('<I',header,88,32)
    struct.pack_into('<4I',header,92,0x00ff0000,0x0000ff00,0x000000ff,0xff000000)
    struct.pack_into('<I',header,108,0x1000) # DDSCAPS_TEXTURE
    return bytes(header)+bytes(q for i in range(0,len(rgba),4) for q in (rgba[i+2],rgba[i+1],rgba[i],rgba[i+3]))

def dds_header(data):
    if len(data)<128 or data[:4]!=b'DDS ' or struct.unpack_from('<I',data,4)[0]!=124:
        raise ValueError('Expected a DDS texture')
    h,w=struct.unpack_from('<II',data,12);_dimensions(w,h)
    if struct.unpack_from('<I',data,76)[0]!=32:raise ValueError('Invalid DDS pixel format')
    flags=struct.unpack_from('<I',data,80)[0];fourcc=data[84:88]
    kind=fourcc.decode('ascii','replace') if flags&4 else 'RGBA32'
    if fourcc==b'DX10' and len(data)>=148:
        dxgi=struct.unpack_from('<I',data,128)[0];kind='DX10 (DXGI '+str(dxgi)+')'
    return {'width':w,'height':h,'format':kind,'bytes':len(data),'mipmaps':max(1,struct.unpack_from('<I',data,28)[0]),'convertible':kind in ('DXT1','DXT3','DXT5','ATI1','ATI2','BC4U','BC5U','RGBA32')}

def _rgb565(c):
    r=(c>>11)&31;g=(c>>5)&63;b=c&31
    return (r*255//31,g*255//63,b*255//31,255)

def _bc1(block, forced_four=False):
    c0,c1,bits=struct.unpack('<HHI',block)
    a=_rgb565(c0);b=_rgb565(c1)
    if c0>c1 or forced_four:
        pal=(a,b,tuple((2*a[i]+b[i])//3 for i in range(3))+(255,),tuple((a[i]+2*b[i])//3 for i in range(3))+(255,))
    else:
        pal=(a,b,tuple((a[i]+b[i])//2 for i in range(3))+(255,),(0,0,0,0))
    return [pal[(bits>>(i*2))&3] for i in range(16)]

def _alpha_bc4(block):
    a,b=block[:2];v=int.from_bytes(block[2:],'little')
    if a>b:pal=[a,b]+[((7-i)*a+i*b)//7 for i in range(1,7)]
    else:pal=[a,b]+[((5-i)*a+i*b)//5 for i in range(1,5)]+[0,255]
    return [pal[(v>>(3*i))&7] for i in range(16)]

def dds_to_png(data):
    info=dds_header(data);w,h=info['width'],info['height'];fmt=info['format']
    if fmt=='RGBA32':
        flags=struct.unpack_from('<I',data,80)[0];bits=struct.unpack_from('<I',data,88)[0]
        masks=struct.unpack_from('<4I',data,92)
        if not(flags&0x40) or bits!=32:raise ValueError('Only 32-bit noncompressed DDS can be exported')
        if len(data)<128+w*h*4:raise ValueError('Truncated DDS pixel data')
        px=data[128:128+w*h*4];out=bytearray(len(px))
        for i in range(0,len(px),4):
            value=int.from_bytes(px[i:i+4],'little')
            for ch,mask in enumerate(masks):
                if not mask:out[i+ch]=255 if ch==3 else 0;continue
                shift=(mask&-mask).bit_length()-1;v=(value&mask)>>shift;maximum=mask>>shift
                out[i+ch]=v*255//maximum
        return make_png(w,h,out)
    formats={'DXT1':8,'DXT3':16,'DXT5':16,'ATI1':8,'BC4U':8,'ATI2':16,'BC5U':16}
    if fmt not in formats:raise ValueError('DDS format '+fmt+' is not implemented; original data was not changed')
    stride=formats[fmt];cols=(w+3)//4;rows=(h+3)//4
    if len(data)<128+cols*rows*stride:raise ValueError('Truncated DDS block data')
    out=bytearray(w*h*4);base=128
    for by in range(rows):
        for bx in range(cols):
            block=data[base:base+stride];base+=stride
            if fmt=='DXT1':px=_bc1(block)
            elif fmt=='DXT3':
                px=_bc1(block[8:],True)
                px=[p[:3]+((((int.from_bytes(block[:8],'little')>>(4*i))&15)*17),) for i,p in enumerate(px)]
            elif fmt=='DXT5':
                px=_bc1(block[8:],True);alphas=_alpha_bc4(block[:8]);px=[p[:3]+(alphas[i],) for i,p in enumerate(px)]
            elif fmt in ('ATI1','BC4U'):
                vals=_alpha_bc4(block);px=[(v,v,v,255) for v in vals]
            else:
                r=_alpha_bc4(block[:8]);g=_alpha_bc4(block[8:]);px=[(r[i],g[i],255,255) for i in range(16)]
            for y in range(4):
                for x in range(4):
                    xx=bx*4+x;yy=by*4+y
                    if xx<w and yy<h:out[(yy*w+xx)*4:(yy*w+xx+1)*4]=bytes(px[y*4+x])
    return make_png(w,h,out)

def texture_info(data, name):
    suffix=PurePath(str(name).replace('\\','/')).suffix.lower()
    if suffix=='.png':
        w,h,_=png_pixels(data)
        return {'format':'PNG RGB/RGBA 8-bit','width':w,'height':h,'bytes':len(data),'convertible':True,'export':'.dds','note':'Native DDS encoding uses uncompressed BGRA8.'}
    if suffix=='.dds':
        return dict(dds_header(data),export='.png',note='Only supported texture block formats decode to PNG. Original texture remains unchanged.')
    raise ValueError('Choose a .png or .dds texture')

def cak_info(data, name):
    """Safe read-only identification, not an unverified protected FDIR parser."""
    if not name.lower().endswith('.cak') or not data:raise ValueError('Choose a CAK archive')
    head=data[:128]
    return {'name':PurePath(name).name,'bytes':len(data),'magic':head[:4].decode('ascii','replace'),
            'header_hex':head.hex(' '),'supported_extraction':False,'supported_baking':False,
            'note':'CAK FDIR 9.9 metadata and filename-bound protection are not decoded. Native extraction/baking is disabled until verified against real archives.'}
