"""WWE2K26 v9.9 filename key derivation, ported from MIT-licensed
Aurora CAK Foundry v1.7.5's electron/cak-v99-key.js.
"""
import struct
from engine.cak_native import rol, MASK, U64


def crc_byte(seed,v):
 x=(seed^(v&255))&MASK
 for _ in range(8):x=(x>>1)^(0x82f63b78 if x&1 else 0)
 return x&MASK

def crc_buffer(buf):
 x=0xffffffff
 for b in buf:x=crc_byte(x,b)
 return (~x)&MASK

def crc_word64(seed,v):
 for i in range(8):seed=crc_byte(seed,(v>>(i*8))&255)
 return seed

class SFMT19937:
 def __init__(self,seed):
  s=[0]*624;s[0]=seed&MASK
  for i in range(1,624):s[i]=(1812433253*(s[i-1]^(s[i-1]>>30))+i)&MASK
  parity=[1,0,0,0x13c9e684];inner=0
  for i in range(4):inner^=s[i]&parity[i]
  for shift in (16,8,4,2,1):inner^=inner>>shift
  if not(inner&1):
   done=False
   for i in range(4):
    for bit in range(32):
     mask=1<<bit
     if mask&parity[i]:s[i]^=mask;done=True;break
    if done:break
  self.s=s;self.index=624
 def generate(self):
  p=self.s;a=0;b=488;c=616;d=620
  while a<624:
   p[a+3]=(p[a+3]^(p[a+3]<<8)^(p[a+2]>>24)^(p[c+3]>>8)^((p[b+3]>>11)&0xbffffff6)^(p[d+3]<<18))&MASK
   p[a+2]=(p[a+2]^(p[a+2]<<8)^(p[a+1]>>24)^(p[c+3]<<24)^(p[c+2]>>8)^((p[b+2]>>11)&0xbffaffff)^(p[d+2]<<18))&MASK
   p[a+1]=(p[a+1]^(p[a+1]<<8)^(p[a]>>24)^(p[c+2]<<24)^(p[c+1]>>8)^((p[b+1]>>11)&0xddfecb7f)^(p[d+1]<<18))&MASK
   p[a]=(p[a]^(p[a]<<8)^(p[c+1]<<24)^(p[c]>>8)^((p[b]>>11)&0xdfffffef)^(p[d]<<18))&MASK
   c=d;d=a;a+=4;b+=4
   if b>=624:b=0
 def next(self):
  if self.index>=624:self.generate();self.index=0
  v=self.s[self.index];self.index+=1
  return v

def _r64(v,n):
 return ((v<<n)|(v>>(64-n)))&U64

def chacha32(input_buf):
 key=b'G7MGM-k_BB-iw4Y%ftP%2Rg2;-Rrp[RK'
 iv=b'\0'*4+b'hrA*WPe$'; sigma=b'a_42W0*X{W1+@N%x'
 state=list(struct.unpack('<4I',sigma))+list(struct.unpack('<8I',key))+[0]+list(struct.unpack('<3I',iv))
 x=state.copy()
 def quarter(a,b,c,d):
  x[a]=(x[a]+x[b])&MASK;x[d]=rol(x[d]^x[a],16)
  x[c]=(x[c]+x[d])&MASK;x[b]=rol(x[b]^x[c],12)
  x[a]=(x[a]+x[b])&MASK;x[d]=rol(x[d]^x[a],8)
  x[c]=(x[c]+x[d])&MASK;x[b]=rol(x[b]^x[c],7)
 for _ in range(10):
  quarter(0,4,8,12);quarter(1,5,9,13);quarter(2,6,10,14);quarter(3,7,11,15)
  quarter(0,5,10,15);quarter(1,6,11,12);quarter(2,7,8,13);quarter(3,4,9,14)
 stream=struct.pack('<16I',*[(a+b)&MASK for a,b in zip(x,state)])
 return bytes(a^b for a,b in zip(input_buf,stream))

def _v99_hash32(data,seed):
 assert len(data)==32
 constants=[0x85ebca77c2b2ae63,0x165667b19e3779f9,0xc2b2ae3d27d4eb4f,0x9e3779b185ebca87]
 mult=[0x4f6cdd1d,0x133111eb,0x963ee407,0x6659fd93]
 lanes=[(seed+constants[0])&U64,((~seed)*constants[1])&U64,seed^constants[2],(seed*constants[3])&U64]
 for i in range(4):
  mixed=(constants[i]^lanes[i]^struct.unpack_from('<Q',data,i*8)[0])&U64
  mixed=(mixed+(mixed&MASK)*mult[i])&U64
  lanes[i]=_r64(mixed,32)
 tail=[constants[i]^lanes[i] for i in range(4)]
 result=((tail[0]*0xd6e8feb86659fd93)&U64)^((tail[3]*0x2545f4914f6cdd1d)&U64)^((tail[1]*0xa24baed4963ee407)&U64)^((tail[2]*0x94d049bb133111eb)&U64)^32^seed
 result=((result^(result>>33))*0xff51afd7ed558ccd)&U64
 result=((result^(result>>33))*0xc4ceb9fe1a85ec53)&U64
 return result^(result>>33)

def _scramble(buf):
 value=0
 for b in buf:
  value=(value*16+b)&MASK
  value=((value^((value&0xf0000000)>>24))&0x0fffffff)
 return value

def _fold(value):
 b=struct.pack('<Q',value&U64);folded=0
 for i in range(6):folded=((folded+b[i])*16)&MASK
 folded=(folded+b[6])&MASK
 folded=(b[7]+(((folded^((folded&0xf0000000)>>24))*16)&MASK))&MASK
 folded^=(folded&0xf0000000)>>24
 folded=((~(folded&0xf0000000))&folded)&MASK
 b0,b1,b2,b3=struct.pack('<I',folded)
 lo=(((b0*16+b1)*16+b2)*16+b3)&MASK
 return ((~lo)^folded)&MASK

def derive_archive_key(name):
 h=0xcbf29ce484222325
 for c in name:
  h=((h^(ord(c.lower())&255))*0x100000001b3)&U64
 rng=SFMT19937(h&MASK)
 major=crc_byte(0xffffffff,9);minor=crc_byte(0xffffffff,9)
 seed_text=(format((~h)&U64,'016x')+format(((~major)&MASK)^((rng.next()+1)&MASK),'08x')+format(((rng.next()+1)&MASK)^minor,'08x'))
 plain=seed_text.encode('ascii');encrypted=chacha32(plain)
 crc=crc_buffer(plain);scrambled=_scramble(plain)
 rolling=(scrambled^crc)&MASK
 for _ in range(rng.next()%13+1):
  rolling=crc_word64(rolling,ord(seed_text[rng.next()%23]))
 combined=((((rng.next()+1)&MASK)^rolling)<<32|rolling)&U64
 h1=_v99_hash32(encrypted,combined)
 a=rng.next();b=rng.next()
 seed2=(combined^h1^(((~b)&MASK)|(a<<13&MASK)))&U64
 h2=_v99_hash32(plain,seed2)
 return _fold(((~h2)&U64)^combined^h1)
