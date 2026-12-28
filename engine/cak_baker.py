"""Separate mod CAK creation from supplied assets; NEVER patch existing game CAKs.

Ported from publicly distributed MIT-licensed Aurora CAK Foundry v1.7.5
archive-repackager.js. Output round-trips our read-only native catalog reader
and verified original payload protection. Game loading still needs on-PC tests.
"""
import io
import json
import os
import struct
import zipfile
from pathlib import Path, PurePosixPath
from engine.cak_native import MASK, U64, rol, derive_payload_key, open_archive, recover_payload
from engine.cak_v99_key import derive_archive_key, crc_buffer

ROOT_HASH='d727c35cfb2bb5da'
EMPTY_TDB=bytes.fromhex('545f4442060000000000000038000000')
# Forge safety ceilings for a single baked mod archive. These are NOT format
# limits: the FDIR header stores payload offsets as uint32, so the true ceiling
# is ~4 GB; per-file expandedSize is also uint32. 2 GB / 1 GB keeps comfortable
# headroom while catching accidental runaway inputs. Baking builds in memory, so
# a mod near the archive ceiling needs proportional RAM.
MAX_ARCHIVE_BYTES=2*1024**3
MAX_FILE_BYTES=1024**3
MAX_FILES=20000
# Single-entry Oodle ceiling shared with the safe decoder in cak_native, so
# every compressed member we write can be round-trip verified before shipping.
MAX_COMPRESS_BYTES=96*1024*1024
# CakeView's bake settings ("Max Bake Threads": 32, files handed out 5 at a time).
CAKEVIEW_BAKE_THREADS=32
CAKEVIEW_BATCH=5

def hash_name(value):
 h=0xcbf29ce484222325
 for c in value.lower():h=((h^(ord(c)&255))*0x100000001b3)&U64
 return f'{h:016x}'

def encode_pairs(data,key):
 out=bytearray(len(data));cursor=0;counter=state_a=state_b=previous=0
 for _ in range(len(data)//8):
  key=(key^state_b)&MASK
  if state_a:
   state_b=(state_b+0xc2b2ae35)&MASK
   key=(rol(key^state_a,11)+0x165667b1)&MASK
  x=((key^counter^0xa3c59ac3)*0x85ebca6b)&MASK
  x=rol(x,7);x^=x>>16;x=(x*0xc2b2ae35)&MASK;x^=x>>13
  v=struct.unpack_from('<I',data,cursor)[0]
  cipher=(v^x)&MASK;struct.pack_into('<I',out,cursor,cipher);cursor+=4
  state_a=(cipher^previous)&MASK
  if key:
   state_a=(rol(state_a^key,7)-0x7a143595)&MASK
   previous=(previous+0x9e3779b9)&MASK
  x=((counter-0x61c88647)&MASK)^state_a^0x1b873593
  counter=(counter+0x3c6ef372)&MASK
  x=(x*0x85ebca6b)&MASK;x=rol(x,7);x^=x>>16;x=(x*0xc2b2ae35)&MASK;x^=x>>13
  v=struct.unpack_from('<I',data,cursor)[0]
  cipher=(v^x)&MASK;key=cipher;struct.pack_into('<I',out,cursor,cipher);cursor+=4
 base=len(data)&~7
 for i in range(len(data)&7):
  absolute=base+i;mix=(absolute*0x27d4eb2d+0x7f4a7c15)&MASK
  state_b=(state_b^key)&MASK
  rotation=(state_a^key)&15
  if i==0:rotation=11
  state_a=(rol(state_a^state_b,rotation)-(0xe9a9984f if i==0 else 0x7a143595))&MASK
  x=state_a^mix;x^=x>>15;x=(x*0x85ebca6b)&MASK
  cipher=data[base+i]^ (x&255)^((x>>13)&255)
  out[base+i]=cipher;key=cipher;state_b=(absolute*0x9e3779b9)&MASK
 return bytes(out)

def protect_payload(data,key):
 out=bytearray(data);inv=(~key)&MASK
 for i in range(min(256,len(out))):
  shift=(i-1)&7
  rot=((out[i]>>shift)|(out[i]<<(8-shift)))&255 if shift else out[i]
  mask=(((inv>>(((i-1)&3)*8))&255)+1+i)&255
  shift2=(~(i+1))&7
  v=mask^rot
  out[i]=((v<<shift2)|(v>>(8-shift2)))&255 if shift2 else v
 return bytes(out)

def string_record(name):
 b=name.encode('utf8')
 if len(b)>255:raise ValueError('CAK basename exceeds 255 bytes')
 return bytes([len(b)])+b+b'\0'

def encode_strings(data):
 out=bytearray(data);cursor=1;processed=0
 while cursor+1<len(out):
  cursor+=1
  length=out[cursor];cursor+=1
  if cursor+length>len(out):raise ValueError('Invalid CAK string table')
  record=processed+2
  for i in range(length):
   state=(((i*(-0x61c8864680b583eb))&U64)^(((record<<32)^record)&U64))&U64
   mask=((state^(state>>33))*0xc2b2ae3d27d4eb4f)&U64
   rot=i&63
   if rot:mask=((mask<<rot)|(mask>>(64-rot)))&U64
   mask=((mask^(mask>>29))*0x165667b19e3779f9)&U64
   mask^=mask>>32
   out[cursor]=(((mask&255)^out[cursor])+((mask>>24)&255))&255
   cursor+=1
  processed+=2+length
 return bytes(out)

def hash_table(items):
 pairs=sorted(enumerate(items),key=lambda x:(int(x[1]['hash'],16),x[0]))
 return b''.join(struct.pack('<Qi',int(x['hash'],16),i) for i,x in pairs)

def crc_section(buf):return crc_buffer(buf)

def _type4(name):
 extension=name.rsplit('.',1)[-1].lower() if '.' in name else ''
 known={'mcd':'MCD!','ycl':'YCL!','tex':'TEX!','dds':'TEX!','mtls':'MTLS','jsfb':'JSFB','jmtl':'JSFB','clip':'','clips':'CLIP'}
 ext=known.get(extension,extension.upper() if len(extension)==4 else '')
 return ext.encode('ascii','ignore')[:4].ljust(4,b'\0')

def find_oodle_codec(explicit=None):
 """Locate oo2core_9_win64.dll like the app does: caller choice first, then
 the verified private copy in user_data/codecs, then the connected game folder."""
 from engine.mod_manager import data_directory
 candidates=[Path(explicit)] if explicit else []
 root=data_directory()
 candidates.append(root/'codecs'/'oo2core_9_win64.dll')
 try:game=json.loads((root/'manager.json').read_text('utf8')).get('game_path')
 except (OSError,ValueError):game=None
 if game:candidates.append(Path(game)/'oo2core_9_win64.dll')
 for candidate in candidates:
  if candidate and Path(candidate).is_file():return Path(candidate)
 return None

def pack_payload(data,codec,force=False):
 """Oodle-compress one payload and prove it decodes back byte-identical.
 Returns None when optional compression cannot shrink the member; force=True
 requires a non-empty Oodle stream even when that stream is larger."""
 from engine.cak_native import _oodle_decode,oodle_compress
 if not data:
  if force:raise ValueError('Oodle cannot compress an empty BakeMe file')
  return None
 if len(data)>MAX_COMPRESS_BYTES:
  if force:raise ValueError('Oodle BakeMe compression supports files up to 96 MB each: '+str(len(data)))
  return None
 packed=oodle_compress(data,str(codec))
 if _oodle_decode(packed,len(data),str(codec))!=data:
  raise ValueError('Oodle payload did not round-trip; refusing to bake unverified data')
 return packed if force or len(packed)<len(data) else None

def _scan_zip(raw, hash_overrides=None, add_texture_db=True):
 if len(raw)>MAX_ARCHIVE_BYTES:raise ValueError('Source archive too large (2 GB maximum)')
 folders=[dict(relative='',leaf='',parent=-1,children=[],files=[],hash=ROOT_HASH)]
 folder_ids={'':0};files=[];seen=set();total=0
 with zipfile.ZipFile(io.BytesIO(raw)) as z:
  candidates=[]
  for item in z.infolist():
   is_dir=item.is_dir()
   name=item.filename.replace('\\','/')
   if is_dir:name=name.rstrip('/')
   parts=PurePosixPath(name).parts
   if not name or name.startswith('/') or '\\' in item.filename or ':' in name or any(p in ('.','..','') for p in parts) or len(parts)>32:
    raise ValueError('Unsafe path in mod ZIP')
   if (item.external_attr>>16)&0o170000==0o120000:raise ValueError('Symlink entries are not supported')
   if name.casefold() in seen:raise ValueError('Duplicate mod ZIP target')
   seen.add(name.casefold())
   if not is_dir:
    total+=item.file_size
    if item.file_size>MAX_FILE_BYTES or total>MAX_ARCHIVE_BYTES or len(candidates)>=MAX_FILES:raise ValueError('Mod ZIP exceeds safe file/size limits (1 GB per file, 2 GB total)')
   candidates.append((name,item,is_dir))
  bake_me=any(n.casefold().startswith('bakeme/') for n,_,_ in candidates)
  if bake_me:
   if any(not n.casefold().startswith('bakeme/') and n.casefold()!='forge-bakeme-manifest.json' for n,_,is_dir in candidates if not is_dir):
    raise ValueError('Mixed BakeMe and other source paths in ZIP')
   candidates=[(n.split('/',1)[1],item,is_dir) for n,item,is_dir in candidates if n.casefold().startswith('bakeme/')]
  for name,item,is_dir in sorted(candidates,key=lambda x:(x[0].casefold(),not x[2])):
   if not name:continue
   pieces=name.split('/');parent=0;rel=''
   for leaf in pieces[:-1] if not is_dir else pieces:
    rel=rel+'/'+leaf if rel else leaf
    if rel not in folder_ids:
     idx=len(folders);folder_ids[rel]=idx
     folders.append(dict(relative=rel,leaf=leaf,parent=parent,children=[],files=[],hash=hash_name(rel)))
     folders[parent]['children'].append(idx)
    parent=folder_ids[rel]
   if is_dir:continue
   data=z.read(item)
   override=(hash_overrides or {}).get(name.casefold())
   files.append(dict(relative=name,leaf=pieces[-1],folderId=parent,
     hash=override if override else hash_name(name),
     content=data,storedSize=len(data),expandedSize=len(data),compressed=False))
   folders[parent]['files'].append(len(files)-1)
 if not files:raise ValueError('The mod ZIP contains no files')
 if add_texture_db and not any(f['relative'].lower()=='_textures.tdb' for f in files):
  files.insert(0,dict(relative='_textures.tdb',leaf='_textures.tdb',folderId=0,
    hash=hash_name('_textures.tdb'),content=EMPTY_TDB,storedSize=len(EMPTY_TDB),expandedSize=len(EMPTY_TDB),compressed=False,generated=True))
  for folder in folders:folder['files']=[n+1 for n in folder['files']]
  folders[0]['files'].insert(0,0)
 return folders,files

def bake_zip(raw,filename='Ringside_Mod.cak',hash_overrides=None,oodle_path=None,progress=None,use_oodle=True,add_texture_db=True,force_oodle=False):
 """Write a brand-new mod archive in memory; never overwrite any game file.

 Eligible payloads are Oodle-compressed when that shrinks them. Animation
 clips, ADEFs and Havok files are stored raw, matching CakeView's bake.
 force_oodle requires the codec, but does not force larger compressed data."""
 if PurePosixPath(filename).name!=filename or not filename.lower().endswith('.cak'):
  raise ValueError('Choose a filename ending in .cak')
 def report(phase,done=0,total=0,current=''):
  if progress:
   try:progress(phase,done,total,current)
   except Exception:pass
 folders,files=_scan_zip(raw,hash_overrides,add_texture_db=add_texture_db)
 report('encoding',0,len(files))
 codec=find_oodle_codec(oodle_path) if use_oodle else None
 if force_oodle and not codec:raise ValueError('Oodle compression is required, but oo2core_9_win64.dll was not found. Put the WWE 2K26 codec in user_data/codecs or in the connected game folder.')
 raw_bytes=sum(f['storedSize'] for f in files)
 def encode(f):
  # CakeView stores individual animation clips, ADEFs and Havok files raw.
  # Compressible resource containers (including .clips) may use Oodle.
  raw_type=PurePosixPath(f['relative']).suffix.lower() in ('.clip','.adefs','.hkt')
  if codec and not f.get('generated',False) and not raw_type:
   packed=pack_payload(f['content'],codec,force=False)
   if packed is not None:
    f['content']=packed;f['storedSize']=len(packed);f['compressed']=True
 # Bake like CakeView: worker threads take files in batches of 5, and each
 # folder lists its files (and its subfolders) in the order the batches finish.
 from concurrent.futures import ThreadPoolExecutor,as_completed
 workers=max(1,min(CAKEVIEW_BAKE_THREADS,os.cpu_count() or 1))
 def batches(count):return [range(s,min(s+CAKEVIEW_BATCH,count)) for s in range(0,count,CAKEVIEW_BATCH)]
 def run_file_batch(ids):
  for i in ids:encode(files[i])
  return ids
 for folder in folders:folder['files']=[];folder['children']=[]
 done=0
 with ThreadPoolExecutor(max_workers=workers) as pool:
  for job in as_completed([pool.submit(run_file_batch,ids) for ids in batches(len(files))]):
   ids=job.result()
   for i in ids:folders[files[i]['folderId']]['files'].append(i)
   done+=len(ids);report('encoding',done,len(files),files[ids[-1]].get('relative',''))
  for job in as_completed([pool.submit(lambda ids:ids,range(s.start+1,s.stop+1)) for s in batches(len(folders)-1)]):
   for i in job.result():folders[folders[i]['parent']]['children'].append(i)
 compressed_files=sum(1 for f in files if f['compressed'])
 stored_bytes=sum(f['storedSize'] for f in files)
 parts=[b'\0\0'];offset=2
 for item in [*folders,*files]:
  item['stringOffset']=offset;piece=string_record(item['relative'] if 'children' in item else item['leaf']);parts.append(piece);offset+=len(piece)
 strings=b''.join(parts);encoded_strings=encode_strings(strings)
 folder_hashes=hash_table(folders);file_hashes=hash_table(files)
 folder_table=bytearray()
 for f in folders:
  folder_table.extend(struct.pack('<QIII',int(f['hash'],16),f['stringOffset'],len(f['children']),len(f['files'])))
  folder_table.extend(b''.join(struct.pack('<i',v) for v in f['children']+f['files']))
 folder_table=bytes(folder_table)
 fhashoff=92;filehashoff=fhashoff+len(folder_hashes);ftoff=filehashoff+len(file_hashes)
 folderoff=ftoff+39*len(files);stroff=folderoff+len(folder_table);payloadstart=stroff+len(strings)
 filetable=bytearray();ptr=payloadstart
 for f in files:
  f['offset']=ptr
  filetable.extend(struct.pack('<III4sQIH4BIB',f['stringOffset'],f['folderId'],f['storedSize'],_type4(f['leaf']),ptr,f['expandedSize'],1,1 if f['compressed'] else 0,1,0,4,f['storedSize'],0))
  ptr+=f['storedSize']
 # `struct` above yields 40 bytes if the H/B descriptor is wrong; the canonical file entry is 39 bytes.
 filetable=bytes(filetable)
 if len(filetable)!=39*len(files):raise AssertionError('Incorrect FDIR file record length')
 sections=[folder_hashes,file_hashes,filetable,folder_table,encoded_strings]
 w=[len(files),len(folders),len(files),len(folder_hashes),crc_section(folder_hashes),fhashoff,len(file_hashes),crc_section(file_hashes),filehashoff,len(filetable),crc_section(filetable),ftoff,len(folder_table),crc_section(folder_table),folderoff,len(strings),crc_section(encoded_strings),stroff,0,0,payloadstart]
 key=derive_archive_key(filename)
 if not key:raise ValueError('Invalid CAK archive encryption key')
 stream=io.BytesIO();stream.write(b'FDIR'+bytes([9,9,0,0x81])+encode_pairs(struct.pack('<21I',*w),key))
 for s in sections:stream.write(encode_pairs(s,key))
 for f in files:stream.write(protect_payload(f['content'],derive_payload_key(key,f['storedSize'],f['offset'])))
 return stream.getvalue(),dict(archiveName=filename,fileCount=len(files),folderCount=len(folders),bytes=stream.tell(),
  compressedFiles=compressed_files,storedBytes=stored_bytes,expandedBytes=raw_bytes,
  compression='oodle' if compressed_files else 'raw',codec=str(codec) if codec else None,
  protected=True,game_load_tested=False)
