"""Native WWE2K26 FDIR 9.9 CAK directory indexing and safe extraction.

The 9.9 header/section algorithm and filename dictionary are adapted from
Aurora CAK Foundry v1.7.5 (MIT-licensed app package, © respective authors).
Archive parsing is read-only; separate opt-in deployment can replace an
installed CAK only after verified backup. Unverified payload codecs are
rejected instead of returning corrupted game data.
"""
import json
import os
import struct
import threading
from pathlib import Path

MASK = 0xffffffff
KNOWN_KEYS = {
 'bakedfile00.cak':0xff7bf7bf,'bakedfile01.cak':0xf6e2c825,'bakedfile02.cak':0xf9728728,
 'bakedfile03.cak':0xff049eb2,'bakedfile50.cak':0xf2089e83,'bakedfile51.cak':0xf2926925,
 'bakedfile52.cak':0xf638207c,'bakedfile56.cak':0xf790c507,'bakedfile57.cak':0xfbbe93ee,
 'bakedfile58.cak':0xf5b5db57,'bakedfile60.cak':0xf03b63b9,'bakedfile100.cak':0xfeae10db,
}
PATHS_FILE=Path(__file__).resolve().parent.parent/'catalogs'/'cak_known_paths.json'
_paths=None
_path_lock=threading.Lock()

def known_paths():
 global _paths
 with _path_lock:
  if _paths is None:
   _paths=json.loads(PATHS_FILE.read_text('utf8')) if PATHS_FILE.is_file() else {}
 return _paths

def rol(v,n):
 n &=31
 return ((v<<n)|(v>>(32-n)))&MASK if n else v&MASK

def decode_pairs(data,key):
 """Aurora FDIR 9.9 reversible catalog transform, on bounded section bytes."""
 out=bytearray(len(data));cursor=0;counter=state_a=state_b=previous=0
 for _ in range(len(data)//8):
  key=(key^state_b)&MASK
  if state_a:
   state_b=(state_b+0xc2b2ae35)&MASK
   key=(rol(key^state_a,11)+0x165667b1)&MASK
  x=((key^counter^0xa3c59ac3)*0x85ebca6b)&MASK
  x=rol(x,7);x^=x>>16
  x=(x*0xc2b2ae35)&MASK;x^=x>>13
  v=struct.unpack_from('<I',data,cursor)[0]
  struct.pack_into('<I',out,cursor,(v^x)&MASK);cursor+=4
  state_a=(v^previous)&MASK
  if key:
   state_a=(rol(state_a^key,7)-0x7a143595)&MASK
   previous=(previous+0x9e3779b9)&MASK
  x=((counter-0x61c88647)&MASK)^state_a^0x1b873593
  counter=(counter+0x3c6ef372)&MASK
  x=(x*0x85ebca6b)&MASK;x=rol(x,7);x^=x>>16;x=(x*0xc2b2ae35)&MASK;x^=x>>13
  v=struct.unpack_from('<I',data,cursor)[0]
  key=v
  struct.pack_into('<I',out,cursor,(v^x)&MASK);cursor+=4
 tail_start=(len(data)//8)*8
 for i in range(len(data)-tail_start):
  absolute=tail_start+i
  mix=(absolute*0x27d4eb2d+0x7f4a7c15)&MASK
  state_b=(state_b^key)&MASK
  rot=(state_a^key)&15
  if i==0:rot=11
  state_a=(rol(state_a^state_b,rot)-(0xe9a9984f if i==0 else 0x7a143595))&MASK
  x=state_a^mix;x^=x>>15;x=(x*0x85ebca6b)&MASK
  v=data[tail_start+i]
  out[tail_start+i]=v^(x&255)^((x>>13)&255)
  key=v;state_b=(absolute*0x9e3779b9)&MASK
 return bytes(out)

def _read(stream,offset,n,length):
 if n<0 or n>134217728 or offset<0 or offset+n>length: raise ValueError('CAK section outside archive or larger than 128 MB')
 stream.seek(offset);b=stream.read(n)
 if len(b)!=n:raise ValueError('CAK unexpectedly truncated')
 return b

def _header_ok(w,length):
 if len(w)!=21 or w[0]>2000000 or w[1]>1000000:return False
 if w[3]!=w[1]*12 or w[6]!=w[0]*12:return False
 sz=[w[i] for i in (3,6,9,12,15)];offs=[w[i] for i in (5,8,11,14,17)]
 return offs[0]>=92 and all(offs[i]+sz[i]==offs[i+1] for i in range(4)) and offs[4]+sz[4]<=length and w[20]<=length

def _unpack_words(raw,key):return struct.unpack('<21I',decode_pairs(raw,key))

def _inverse_odd(v):
 inv=v
 for _ in range(5):inv=(inv*(2-v*inv))&MASK
 return inv

def _undo_xor(v,shift):
 result=v
 for width in range(shift,32,shift):result^=v>>width
 return result&MASK

def _ror(v,n):return ((v>>n)|(v<<(32-n)))&MASK

def _key_from_first_mask(mask):
 x=_undo_xor(mask,13);x=(x*_inverse_odd(0xc2b2ae35))&MASK
 x=_undo_xor(x,16);x=_ror(x,7);x=(x*_inverse_odd(0x85ebca6b))&MASK
 return x^0xa3c59ac3

def _recover_key(raw,length):
 # Optional slow fallback for arbitrary custom CAK filenames; typical game archives use known keys.
 cipher=struct.unpack_from('<I',raw)[0]
 for count in range(2000001):
  key=_key_from_first_mask(cipher^count)
  w=_unpack_words(raw,key)
  if w[0]==count and _header_ok(w,length):return key,w
 raise ValueError('Unsupported FDIR 9.9 catalog or unknown archive key')

def _parse_hashes(buf,count):
 if len(buf)!=count*12:raise ValueError('Corrupt CAK hash section')
 return [(f'{h:016x}',idx) for h,idx in struct.iter_unpack('<Qi',buf)]

def _parse_files(buf,n,string_size,folder_count,length,payload_start):
 files=[];pos=0
 for idx in range(n):
  if pos+34>len(buf):raise ValueError('CAK file-table record truncated')
  string_offset,folder,stored=struct.unpack_from('<III',buf,pos)
  raw_type=buf[pos+12:pos+16]
  offset=struct.unpack_from('<Q',buf,pos+16)[0]
  expanded=struct.unpack_from('<I',buf,pos+24)[0]
  chunks=struct.unpack_from('<H',buf,pos+28)[0]
  size=34+chunks*5
  if pos+size>len(buf):raise ValueError('CAK file-table chunks truncated')
  in_archive=offset>=payload_start and offset+stored<=length
  if string_offset>=string_size or folder>=max(1,folder_count) or not(in_archive or offset==0):
   raise ValueError(f'CAK file record {idx} has unsafe offsets')
  typ=raw_type.decode('ascii','replace').strip('\x00 ').lower()
  if any(not(32<=c<=126 or c==0) for c in raw_type):typ=''
  files.append(dict(id=idx,stringOffset=string_offset,folderIndex=folder,storedSize=stored,
    expandedSize=expanded,offset=offset,type=typ,chunkCount=chunks,
    chunkEnds=list(struct.unpack_from('<'+'I'*chunks,buf,pos+34)) if chunks else [],
    chunkFlags=list(buf[pos+34+chunks*4:pos+size]),
    compressed=buf[pos+30]==1,protected=buf[pos+31]==1,
    flags=list(buf[pos+30:pos+34]),extractable=in_archive))
  pos+=size
 return files

def _parse_folders(buf,n):
 folders=[];pos=0
 for idx in range(n):
  if pos+20>len(buf):raise ValueError('CAK folder table truncated')
  unknown,string_offset,child_count,file_count=struct.unpack_from('<QIII',buf,pos)
  size=20+(child_count+file_count)*4
  if pos+size>len(buf) or child_count>n:raise ValueError('Invalid CAK folder record')
  child_ids=list(struct.unpack_from('<'+'i'*child_count,buf,pos+20)) if child_count else []
  file_ids=list(struct.unpack_from('<'+'i'*file_count,buf,pos+20+child_count*4)) if file_count else []
  folders.append(dict(id=idx,unknown=unknown,stringOffset=string_offset,children=child_ids,files=file_ids))
  pos+=size
 return folders

def _decode_string_table(data):
    """Inverse CAK 9.9 string-table transform for original filenames."""
    out=bytearray(data);cursor=1;processed=0
    while cursor+1<len(out):
        cursor+=1
        length=out[cursor];cursor+=1
        if cursor+length>len(out):raise ValueError('CAK string record truncated')
        record=processed+2
        for index in range(length):
            state=(((index*(-0x61c8864680b583eb))&U64)^(((record<<32)^record)&U64))&U64
            mask=((state^(state>>33))*0xc2b2ae3d27d4eb4f)&U64
            rotation=index&63
            if rotation:mask=((mask<<rotation)|(mask>>(64-rotation)))&U64
            mask=((mask^(mask>>29))*0x165667b19e3779f9)&U64
            mask^=mask>>32
            out[cursor]=((out[cursor]-((mask>>24)&255))&255)^(mask&255)
            cursor+=1
        processed+=2+length
    return bytes(out)

def _path_from_string_table(decoded,files,folders):
    raw=_decode_string_table(decoded)
    def leaf(offset):
        if offset<0 or offset>=len(raw):return ''
        n=raw[offset]
        if offset+1+n>=len(raw):return ''
        return raw[offset+1:offset+1+n].decode('utf8',errors='replace')
    directory_names={0:''}
    # Folder hierarchy is explicitly encoded in the child's index lists.
    queue=[0]
    for _ in range(len(folders)):
        if not queue:break
        parent=queue.pop(0)
        pfx=directory_names[parent]
        for child in folders[parent]['children']:
            if not 0<=child<len(folders) or child in directory_names:continue
            sub=leaf(folders[child]['stringOffset'])
            # CakeView stores full relative folder paths; older Forge archives
            # store only the final component.
            name=sub if '/' in sub else (pfx+'/'+sub if pfx else sub)
            if safe_name(name):directory_names[child]=name;queue.append(child)
    names={}
    for f in files:
        fname=leaf(f['stringOffset'])
        parent=directory_names.get(f['folderIndex'])
        if parent is None:continue
        name=(parent+'/'+fname if parent else fname)
        if safe_name(name):names[f['id']]=name
    return names

def safe_name(value):
 if not isinstance(value,str) or not value or '\\' in value:return False
 path=Path(value)
 return not path.is_absolute() and all(c not in ('..','.','') for c in path.parts) and ':' not in value

def open_archive(path, with_names=True):
 src=Path(path)
 if src.suffix.lower()!='.cak' or not src.is_file() or src.is_symlink():raise ValueError('Choose an existing regular .cak archive')
 length=src.stat().st_size
 with src.open('rb') as fd:
  hdr=_read(fd,0,92,length)
  if hdr[:6]!=b'FDIR\x09\x09':raise ValueError('Only FDIR 9.9 archives are supported')
  raw=hdr[8:92];key=KNOWN_KEYS.get(src.name.lower());recovered=False
  if key is None:
   from engine.cak_v99_key import derive_archive_key
   key=derive_archive_key(src.name)
  if key is not None:
   w=_unpack_words(raw,key)
   if not _header_ok(w,length):key=None
  if key is None:
   key,w=_recover_key(raw,length);recovered=True
  sections=[(w[i],w[i+2]) for i in (3,6,9,12,15)]
  decoded=[decode_pairs(_read(fd,offset,size,length),key) for size,offset in sections]
  folder_hashes=_parse_hashes(decoded[0],w[1]);file_hashes=_parse_hashes(decoded[1],w[0])
  files=_parse_files(decoded[2],w[0],w[15],w[1],length,w[20]);folders=_parse_folders(decoded[3],w[1])
  for h,idx in file_hashes:
   if 0<=idx<len(files):files[idx]['hash']=h
  for h,idx in folder_hashes:
   if 0<=idx<len(folders):folders[idx]['hash']=h
  names=known_paths() if with_names else {}
  try:table_names=_path_from_string_table(decoded[4],files,folders)
  except (ValueError,UnicodeError):table_names={}
  for f in files:
   name=names.get(f.get('hash','')) or table_names.get(f['id'])
   f['nameResolved']=bool(name and safe_name(name))
   f['name']=name if f['nameResolved'] else f"Unresolved/{src.stem}/file_{f['id']:06d}_{f.get('hash','nohash')}.{f['type'] or 'bin'}"
   f['availability']='ready' if f['extractable'] and f['nameResolved'] else 'raw-hash' if f['extractable'] else 'external-reference'
  return dict(archivePath=str(src.resolve()),archiveName=src.name,archiveSize=length,
    fileCount=len(files),folderCount=len(folders),payloadStart=w[20],key=key,
    keyRecovered=recovered,files=files,folders=folders,header=list(w),
    resolvedNames=sum(f['nameResolved'] for f in files),
    extractableCount=sum(f['extractable'] for f in files))

def _cached_folder_tree(session):
 """One-time directory map for CAK explorer navigation, no payload reads.

 The default (unfiltered) folder view must not walk every member on *every*
 click. This index is bound to the archive session, and rebuilt automatically
 if a changed CAK causes the caller to replace that session.
 """
 tree=session.get('_browse_tree')
 if tree is not None:return tree
 from collections import defaultdict
 files=defaultdict(list);folders=defaultdict(dict)
 for item in session['files']:
  name=item['name'].replace('\\','/').lstrip('/')
  parent,sep,_=name.rpartition('/')
  files[parent].append(item)
  pieces=name.split('/')[:-1]
  for i,part in enumerate(pieces):
   folder='/'.join(pieces[:i])
   path='/'.join(pieces[:i+1])
   child=folders[folder].get(part)
   if child is None:
    child={'name':part,'path':path,'count':0}
    folders[folder][part]=child
   child['count']+=1
 for entries in files.values():entries.sort(key=lambda f:(f['name'].casefold(),f['id']))
 tree=(dict(files),{k:sorted(v.values(),key=lambda x:x['name'].casefold()) for k,v in folders.items()})
 session['_browse_tree']=tree
 return tree

def browse_archive(session,folder='',query='',offset=0,limit=100,category=''):
 """Browse one CAK as a virtual directory without reading or caching file payloads."""
 if not isinstance(folder,str) or not isinstance(query,str) or len(folder)>1024 or len(query)>256:
  raise ValueError('Invalid CAK browser path')
 if type(offset) is not int or offset<0 or type(limit)!=int or not 1<=limit<=250:
  raise ValueError('Invalid CAK browser offset')
 if category not in ('','Motion','Animation definitions','Game data','Model','Texture','Archive','Other'):
  raise ValueError('Invalid CAK file filter')
 folder=folder.replace('\\','/').strip('/')
 if any(part in ('.','..') for part in folder.split('/')):raise ValueError('Invalid CAK browser folder')
 prefix=folder+'/' if folder else ''
 q=query.casefold().strip()
 if not q and not category:
  immediate,children=_cached_folder_tree(session)
  files=immediate.get(folder,())
  return {'folder':folder,'query':query,'folders':children.get(folder,[]),
          'total':len(files),'offset':offset,
          'rows':[{k:v for k,v in f.items() if k not in ('chunkFlags','chunkEnds')}
                  for f in files[offset:offset+limit]],
          'archive':session['archiveName']}
 folders={};files=[]
 for original in session['files']:
  name=original['name'].replace('\\','/').lstrip('/')
  # Apply category filtering *before* grouping folders, so the directory
  # tree, page count and files all agree in the unified Game Files browser.
  suffix=Path(name).suffix.lower()
  kinds={'Motion':{'.clip','.clips','.anm','.anms'},
         'Animation definitions':{'.adefs'},'Game data':{'.jsfb'},
         'Model':{'.mdl','.mcd','.glb'},'Texture':{'.tex','.dds'},
         'Archive':{'.cak'}}
  if category and ((suffix not in kinds[category]) if category in kinds
                   else suffix in {'.clip','.clips','.anm','.anms','.adefs','.jsfb'}):continue
  if not name.startswith(prefix):continue
  relative=name[len(prefix):]
  if not relative:continue
  # A search covers descendants, but a normal folder view lists only direct children.
  if q:
   if q not in relative.casefold() and q not in str(original.get('hash','')).casefold():continue
  elif '/' in relative:
   child=relative.split('/',1)[0]
   if child not in folders:folders[child]={'name':child,'path':prefix+child,'count':0}
   folders[child]['count']+=1
   continue
  files.append({k:v for k,v in original.items() if k not in ('chunkFlags','chunkEnds')})
 files.sort(key=lambda f:(f['name'].casefold(),f['id']))
 return {'folder':folder,'query':query,'folders':sorted(folders.values(),key=lambda f:f['name'].casefold()),
         'total':len(files),'offset':offset,'rows':files[offset:offset+limit],
         'archive':session['archiveName']}

def search_archive(session,query='',offset=0,limit=100,scope='all'):
 if not isinstance(query,str) or len(query)>256 or type(offset)!=int or offset<0 or type(limit)!=int or not 1<=limit<=250:
  raise ValueError('Invalid CAK catalog query')
 q=query.lower()
 found=[f for f in session['files'] if (scope=='all' or (scope=='resolved')==f['nameResolved']) and
    (not q or q in f['name'].lower() or q in f.get('hash','') or q==f['type'])]
 return dict(total=len(found),offset=offset,rows=[{k:v for k,v in f.items() if k not in ('chunkFlags','chunkEnds')} for f in found[offset:offset+limit]],
   archive=session['archiveName'],folderCount=session['folderCount'])


U64=(1<<64)-1

def _fnv_signed_byte(seed,byte):
 v=byte&255
 if v&128:v|=(U64 ^ 255)
 return ((seed^(v&U64))*0x100000001b3)&U64

def _crc32c_word(seed,value):
 crc=seed&MASK
 for b in struct.pack('<I',value&MASK):
  crc^=b
  for _ in range(8):crc=(crc>>1)^(0x82f63b78 if crc&1 else 0)
 return crc&MASK

def _signed32_64(v):
 v&=MASK
 return (v if v<0x80000000 else v-(1<<32))&U64

def _bytes_64(v):return v.to_bytes(8,'little',signed=False)

def derive_payload_key(archive_key,stored_size,offset):
 key=archive_key&MASK;size=stored_size&MASK;offset&=U64
 mixed_offset=(key^offset)&U64
 h=0xcbf29ce484222325
 for b in key.to_bytes(4,'little'):h=_fnv_signed_byte(h,b)
 inverted_size=(~size)&MASK
 for b in inverted_size.to_bytes(4,'little'):h=_fnv_signed_byte(h,b)
 for b in _bytes_64(mixed_offset)[:4]:h=_fnv_signed_byte(h,b)
 signed_mixed=mixed_offset if mixed_offset<(1<<63) else mixed_offset-(1<<64)
 second= ((signed_mixed>>32)&U64)^h
 for _ in range(4):second=_fnv_signed_byte(second,0)
 for b in _bytes_64(_signed32_64(inverted_size))[:4]:second=_fnv_signed_byte(second,b)
 for b in _bytes_64(_signed32_64(key))[:4]:second=_fnv_signed_byte(second,b)
 first_crc=_signed32_64(_crc32c_word(inverted_size,key))
 for b in _bytes_64(first_crc)[:4]:second=_fnv_signed_byte(second,b)
 second_crc=_signed32_64(_crc32c_word(mixed_offset&MASK,(signed_mixed>>32)&MASK))
 for b in _bytes_64(second_crc)[:4]:second=_fnv_signed_byte(second,b)
 b=_bytes_64(second)
 folded=((b[1]+(b[0]<<4))<<4)&MASK
 for i in (2,3,4):folded=((folded+b[i])<<4)&MASK
 folded=(folded+b[5])&MASK
 high=(folded>>24)&0xf0
 nxt=(((folded^high)<<4)+b[6])&MASK
 high=(nxt>>24)&0xf0
 last=(((nxt^high)<<4)+b[7])&MASK
 high=(last>>24)&0xf0
 low=((~(high<<24)&MASK) & (last^high)) ^ (second&MASK)
 return ((~(second>>32))^low)&MASK

def _rol8(v,n):
 n&=7
 return ((v<<n)|(v>>(8-n)))&255 if n else v&255

def _ror8(v,n):
 n&=7
 return ((v>>n)|(v<<(8-n)))&255 if n else v&255

def recover_payload(raw,key):
 data=bytearray(raw);inverted=(~key)&MASK
 for i in range(min(256,len(data))):
  rotated=_ror8(data[i],~(i+1))
  mask=(((inverted>>(((i-1)&3)*8))&255)+1+i)&255
  data[i]=_rol8(mask^rotated,(i-1)&7)
 return bytes(data)


def _oodle_decode(source,expected,library_path):
 """Use only the real WWE 2K26 Oodle DLL from the connected game install."""
 import ctypes
 if os.name!='nt':raise ValueError('Oodle decode requires the game DLL on Windows')
 dll=Path(library_path)
 if dll.name.lower()!='oo2core_9_win64.dll' or not dll.is_file():
  raise ValueError('Could not find WWE 2K26 oo2core_9_win64.dll in the connected game folder')
 if not 0<expected<=96*1024*1024 or not 0<len(source)<=96*1024*1024:
  raise ValueError('CAK compressed file is outside safe size limits')
 lib=ctypes.WinDLL(str(dll.resolve()))
 dec=lib.OodleLZ_Decompress
 dec.argtypes=[ctypes.c_void_p,ctypes.c_int64,ctypes.c_void_p,ctypes.c_int64,
   ctypes.c_int32,ctypes.c_int32,ctypes.c_int32,ctypes.c_void_p,ctypes.c_int64,
   ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_int64,ctypes.c_int32]
 dec.restype=ctypes.c_int64
 src=ctypes.create_string_buffer(source);dst=ctypes.create_string_buffer(expected)
 got=dec(src,len(source),dst,expected,1,0,0,None,0,None,None,None,0,3)
 if got!=expected:raise ValueError(f'Oodle returned {got} bytes, expected {expected}')
 return dst.raw

def oodle_compress(raw,library_path):
 """Compress one payload with the game Oodle codec (Kraken, level 1).

 Mirrors _oodle_decode's trust rules: only the real WWE 2K26
 oo2core_9_win64.dll on Windows, inside the same safe size limits.
 """
 import ctypes
 if os.name!='nt':raise ValueError('Oodle compression requires the game DLL on Windows')
 dll=Path(library_path)
 if dll.name.lower()!='oo2core_9_win64.dll' or not dll.is_file():
  raise ValueError('Could not find WWE 2K26 oo2core_9_win64.dll in the connected game folder')
 if not 0<len(raw)<=96*1024*1024:
  raise ValueError('CAK compressible file is outside safe size limits')
 lib=ctypes.WinDLL(str(dll.resolve()))
 enc=lib.OodleLZ_Compress
 ptr,i64,i32=ctypes.c_void_p,ctypes.c_int64,ctypes.c_int32
 enc.argtypes=[i32,ptr,i64,ptr,i32,ptr,ptr,ptr,ptr,i64]
 enc.restype=i64
 src=ctypes.create_string_buffer(raw);dst=ctypes.create_string_buffer(len(raw)*2+1048576)
 got=enc(8,src,len(raw),dst,1,None,None,None,None,0)
 if not 0<got<=len(dst):raise ValueError(f'Oodle compression failed ({got})')
 return dst.raw[:got]

def extract_entry(session,index,max_bytes=96*1024*1024,oodle_path=None):
 """Read original archive, recover protection, and decode its whole Oodle stream."""
 if type(index)!=int or not 0<=index<len(session['files']):raise ValueError('Unknown CAK entry ID')
 f=session['files'][index]
 if not f['extractable']:raise ValueError('This CAK entry references another archive')
 if max(f['storedSize'],f['expandedSize'])>max_bytes:raise ValueError('CAK entry exceeds single-export size limit')
 with open(session['archivePath'],'rb') as fd:
  fd.seek(f['offset']);data=fd.read(f['storedSize'])
 if len(data)!=f['storedSize']:raise ValueError('CAK file changed while reading')
 if f['protected']:
  key=derive_payload_key(session['key'],f['storedSize'],f['offset'])
  data=recover_payload(data,key)
 if f['compressed']:
  if not oodle_path:raise ValueError('Compressed CAK entry needs the game Oodle DLL on Windows')
  # The complete recovered payload is passed to Oodle. The FDIR
  # chunk index is archive metadata, not independent Oodle input streams.
  data=_oodle_decode(data,f['expandedSize'],oodle_path)
  if len(data)!=f['expandedSize']:raise ValueError('Wrong CAK expanded length')
 elif len(data)!=f['expandedSize']:
  raise ValueError('Uncompressed CAK entry size mismatch')
 return data,Path(f['name']).name
