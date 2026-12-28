"""Lossless member replacement/addition to a *new* WWE2K26 FDIR 9.9 CAK.

Game sources are strictly read-only. Unchanged payload streams are copied as
stored (including Oodle compression); only their first 256 protection bytes
need re-keying after offsets or the archive basename change. The output is
verified with the native reader before it is published to Exports/Archives.
"""
import hashlib
import io
import os
import shutil
import struct
import uuid
import zipfile
from pathlib import Path

from engine.cak_native import (decode_pairs, derive_payload_key, open_archive,
                               recover_payload, safe_name)
from engine.cak_baker import (ROOT_HASH, encode_pairs, encode_strings,
                              find_oodle_codec, hash_name, hash_table,
                              pack_payload, protect_payload, string_record,
                              _type4)
from engine.cak_v99_key import derive_archive_key, crc_buffer

MAX_UPLOAD=96*1024*1024
MAX_ITEM=64*1024*1024


def _good_path(name):
    return (isinstance(name,str) and 0<len(name)<=1024 and safe_name(name) and
            not name.startswith('/') and not name.endswith('/') and
            all(p not in ('','.','..') for p in name.split('/')) and
            len(name.split('/'))<=32)


def read_injection_zip(raw):
    """Read only safe, bounded game-relative replacement/addition paths."""
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_UPLOAD:
        raise ValueError('Choose a ZIP under 96 MiB')
    items={}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        members=[m for m in z.infolist() if not m.is_dir()]
        if not members or len(members)>3000:
            raise ValueError('Choose a ZIP with 1–3000 assets')
        staged=[];total=0
        for member in members:
            name=member.filename
            if '\\' in name or not _good_path(name):
                raise ValueError('Unsafe path in injection ZIP')
            if ((member.external_attr>>16)&0o170000)==0o120000:
                raise ValueError('Symlink entries are not supported')
            if member.file_size>MAX_ITEM:
                raise ValueError('Single CAK injection exceeds 64 MiB')
            total+=member.file_size
            if total>MAX_UPLOAD:raise ValueError('ZIP assets exceed 96 MiB uncompressed')
            staged.append((name,member))
        has_bakeme=any(n.casefold().startswith('bakeme/') for n,_ in staged)
        if has_bakeme:
            if any(not n.casefold().startswith('bakeme/') and n.casefold()!='forge-bakeme-manifest.json' for n,_ in staged):
                raise ValueError('ZIP mixes bakeMe and non-bakeMe assets')
            staged=[(n.split('/',1)[1],m) for n,m in staged if n.casefold().startswith('bakeme/')]
        for name,member in staged:
            if not _good_path(name):raise ValueError('Invalid injected asset path')
            key=name.casefold()
            if key in items:raise ValueError('Duplicate injection target: '+name)
            data=z.read(member)
            if not data:raise ValueError('Empty injection asset: '+name)
            items[key]=(name,data)
    if not items:raise ValueError('No game asset files in ZIP')
    return items


def _directory_names(folders,strings):
    """Resolve original folder hierarchy, independently of filename dictionaries."""
    def leaf(offset):
        if not 0<=offset<len(strings):raise ValueError('CAK folder string offset invalid')
        size=strings[offset]
        if offset+size+2>len(strings):raise ValueError('CAK folder string truncated')
        return strings[offset+1:offset+1+size].decode('utf8')
    paths={0:''};queue=[0]
    while queue:
        parent=queue.pop(0)
        for child in folders[parent]['children']:
            if not 0<=child<len(folders) or child in paths:
                raise ValueError('CAK folder graph is invalid')
            name=leaf(folders[child]['stringOffset'])
            path=name if '/' in name else (paths[parent]+'/'+name if paths[parent] else name)
            if not _good_path(path):raise ValueError('Unsupported CAK folder name')
            paths[child]=path;queue.append(child)
    if len(paths)!=len(folders):raise ValueError('CAK has an unlinked folder')
    return paths


def _original_sections(path,session):
    h=session['header']
    with Path(path).open('rb') as fd:
        fd.seek(h[11]);file_table=decode_pairs(fd.read(h[9]),session['key'])
        fd.seek(h[17]);strings=decode_pairs(fd.read(h[15]),session['key'])
    if len(file_table)!=h[9] or len(strings)!=h[15]:
        raise ValueError('Source archive metadata truncated')
    from engine.cak_native import _decode_string_table
    decoded=_decode_string_table(strings)
    return file_table,decoded


def _file_records(session,table):
    records=[];cursor=0
    for item in session['files']:
        n=34+item['chunkCount']*5
        record=table[cursor:cursor+n]
        if len(record)!=n:raise ValueError('Source file table is truncated')
        if struct.unpack_from('<Q',record,16)[0]!=item['offset']:
            raise ValueError('Source file-table offsets disagree')
        records.append(record);cursor+=n
    if cursor!=len(table):raise ValueError('Unexpected bytes in source file table')
    return records


def _copy_original(source,target,file,offset,new_key,old_key):
    remaining=file['storedSize'];source.seek(file['offset'])
    first=source.read(min(256,remaining))
    if len(first)!=min(256,remaining):raise ValueError('Truncated source payload')
    if file['protected']:
        plain=recover_payload(first,derive_payload_key(old_key,remaining,file['offset']))
        first=protect_payload(plain,derive_payload_key(new_key,remaining,offset))
    target.write(first);remaining-=len(first)
    while remaining:
        block=source.read(min(2*1024*1024,remaining))
        if not block:raise ValueError('Source CAK changed during repack')
        target.write(block);remaining-=len(block)


def _unique_export_path(directory,filename):
    directory=Path(directory).resolve();directory.mkdir(parents=True,exist_ok=True)
    if directory.is_symlink():raise ValueError('Cannot export to a symlink directory')
    for i in range(200):
        candidate=directory/(filename if i==0 else Path(filename).stem+'_'+uuid.uuid4().hex[:8]+'.cak')
        if not candidate.exists():return candidate
    raise ValueError('Could not select a unique CAK export filename')


def inject_archive(source,output_dir,*,replacement_id=None,payload=None,zip_bytes=None,
                   output_name=None, remove_names=None):
    """Return report with path to a new, verified CAK, never editing `source`.

    Exactly one of replacement_id+payload and zip_bytes must be supplied.
    Replacements are Oodle-compressed whenever the game codec is available and
    compression actually shrinks them (raw otherwise); original untouched
    entries retain compression, protection, hash, order, and original
    directory metadata.
    """
    source=Path(source).resolve(strict=True)
    if source.suffix.lower()!='.cak' or not source.is_file() or source.is_symlink():
        raise ValueError('Select an existing CAK file')
    export=Path(output_dir).resolve()
    if export==source.parent or export in source.parents or source.is_relative_to(export):
        raise ValueError('CAK exports must be separate from game sources')
    if output_name is None:
        output_name='Forge_Injected_'+source.stem+'.cak'
    if (not isinstance(output_name,str) or not output_name.lower().endswith('.cak')
            or output_name!=Path(output_name).name or '\\' in output_name or ':' in output_name):
        raise ValueError('Output must be a simple .cak filename')
    if zip_bytes == b'' and not remove_names:
        raise ValueError('An empty replacement batch requires members to remove')
    if not ((replacement_id is not None and isinstance(payload,bytes) and zip_bytes is None) or
            (replacement_id is None and payload is None and isinstance(zip_bytes,bytes))):
        raise ValueError('Choose a single member or a ZIP of assets')
    original=open_archive(source)
    files=[dict(f) for f in original['files']]
    folders=[dict(f,children=list(f['children']),files=list(f['files'])) for f in original['folders']]
    if not all(f['extractable'] and f['offset']>=original['payloadStart'] for f in files):
        raise ValueError('External-reference CAK entries cannot yet be repacked safely')
    file_table,strings=_original_sections(source,original)
    records=_file_records(original,file_table)
    folder_paths=_directory_names(folders,strings)
    mapped={}
    for f in files:
        if f['nameResolved']:
            key=f['name'].casefold()
            if key in mapped:raise ValueError('Ambiguous archive filenames')
            mapped[key]=f['id']
    changes={};added=[]
    if zip_bytes is not None:
        uploads=read_injection_zip(zip_bytes) if zip_bytes else {}
        for key,(name,data) in uploads.items():
            if key in mapped:changes[mapped[key]]=data
            else:added.append((name,data))
    else:
        if type(replacement_id)!=int or not 0<=replacement_id<len(files):
            raise ValueError('Select a valid CAK member ID')
        if not 0<len(payload)<=MAX_ITEM:raise ValueError('Replacement must be 1–64 MiB')
        changes[replacement_id]=payload
    # Restore operations may need to remove newly injected members. Rebuild the
    # file table and folder references rather than leaving a zero-length asset.
    remove_names = remove_names or []
    if not isinstance(remove_names, (tuple, list)) or any(not _good_path(n) for n in remove_names):
        raise ValueError('Invalid CAK members to remove')
    remove_ids = set()
    for name in remove_names:
        key = name.casefold()
        if key not in mapped or mapped[key] in changes or any(n.casefold() == key for n, _ in added):
            raise ValueError('Removed CAK member is missing or also being replaced: ' + name)
        remove_ids.add(mapped[key])
    if len(remove_ids) != len(remove_names):
        raise ValueError('Duplicate CAK member removal')
    if remove_ids:
        positions = {old: new for new, old in enumerate(i for i in range(len(files)) if i not in remove_ids)}
        files = [dict(files[old], id=new) for old, new in positions.items()]
        records = [records[old] for old in positions]
        changes = {positions[i]: value for i, value in changes.items()}
        for folder in folders:
            folder['files'] = [positions[i] for i in folder['files'] if i in positions]
    # Never silently create a duplicate entry whose original path is unresolved.
    for name,_ in added:
        if name.casefold() in mapped:raise ValueError('Duplicate archive asset')
    offsets=[]
    for name,data in added:
        path_parts=name.split('/')
        parent=0;current=''
        for part in path_parts[:-1]:
            current=current+'/'+part if current else part
            paths_by_name={p.casefold():i for i,p in folder_paths.items()}
            if current.casefold() not in paths_by_name:
                index=len(folders);record=string_record(current);strings+=record
                folders.append(dict(id=index,unknown=int(hash_name(current),16),hash=hash_name(current),stringOffset=len(strings)-len(record),children=[],files=[]))
                folders[parent]['children'].append(index)
                folder_paths[index]=current;parent=index
            else:parent=paths_by_name[current.casefold()]
        filename=path_parts[-1]
        string_offset=len(strings);strings+=string_record(filename)
        ident=len(files)
        files.append(dict(id=ident,stringOffset=string_offset,folderIndex=parent,
                          storedSize=len(data),expandedSize=len(data),offset=0,
                          type=_type4(filename).rstrip(b'\x00').decode('ascii','ignore').lower(),
                          hash=hash_name(name),compressed=False,protected=True,
                          extractable=True,chunkCount=1))
        folders[parent]['files'].append(ident)
        changes[ident]=data;records.append(None)
    if len(strings)>128*1024*1024:raise ValueError('CAK string table is too large')
    codec=find_oodle_codec()
    stored={}
    for i,data in changes.items():
        packed=pack_payload(data,codec) if codec else None
        stored[i]=packed if packed is not None else data
    dir_hashes=hash_table(folders)
    file_hashes=hash_table(files)
    strings_enc=encode_strings(strings)
    folder_table=bytearray()
    for folder in folders:
        children=folder['children'];members=folder['files']
        folder_table+=struct.pack('<QIII',folder['unknown'],folder['stringOffset'],len(children),len(members))
        folder_table+=b''.join(struct.pack('<i',i) for i in children+members)
    folder_table=bytes(folder_table)
    file_records=[]
    for i,f in enumerate(files):
        if i not in changes:
            file_records.append(bytearray(records[i]));continue
        data=changes[i];packed=stored[i]
        old=records[i]
        string_off=struct.unpack_from('<I',old,0)[0] if old else f['stringOffset']
        parent=struct.unpack_from('<I',old,4)[0] if old else f['folderIndex']
        typ=old[12:16] if old else _type4(f['name'] if 'name' in f else f['type'])
        rec=struct.pack('<III4sQIH4BIB',string_off,parent,len(packed),typ,0,len(data),1,1 if len(packed)<len(data) else 0,1,0,4,len(packed),0)
        if len(rec)!=39:raise AssertionError('Invalid native CAK record size')
        file_records.append(bytearray(rec))
    file_table_len=sum(map(len,file_records))
    folderoff=92+len(dir_hashes)+len(file_hashes)+file_table_len
    stroff=folderoff+len(folder_table)
    payload_start=stroff+len(strings)
    cursor=payload_start
    for i,rec in enumerate(file_records):
        offsets.append(cursor)
        struct.pack_into('<Q',rec,16,cursor)
        cursor+=len(stored[i]) if i in changes else files[i]['storedSize']
    for size in (len(dir_hashes),len(file_hashes),file_table_len,len(folder_table),len(strings)):
        if size>0xffffffff:raise ValueError('Native CAK directory exceeds 32-bit limits')
    if payload_start>0xffffffff:raise ValueError('Native CAK header exceeds 32-bit offsets')
    file_table=b''.join(file_records)
    sections=[dir_hashes,file_hashes,file_table,folder_table,strings_enc]
    at=92;words=[len(files),len(folders),len(files)]
    for block in sections:
        words.extend([len(block),crc_buffer(block),at]);at+=len(block)
    words.extend(original['header'][18:20]);words.append(payload_start)
    if len(words)!=21:raise AssertionError('Incorrect CAK header word count')
    new_key=derive_archive_key(output_name)
    if not new_key:raise ValueError('Cannot generate a CAK key from output name')
    export.mkdir(parents=True,exist_ok=True)
    output=_unique_export_path(export,output_name)
    # Filename-dependent CAK keys require the chosen output filename to be final
    # BEFORE the archive header/payload streams are encoded.
    if output.name!=output_name:
        new_key=derive_archive_key(output.name)
        if not new_key:raise ValueError('Invalid unique CAK output key')
    temp=output.with_name(output.name+'.tmp-'+uuid.uuid4().hex[:8])
    try:
        original_stat=source.stat()
        with source.open('rb') as read, temp.open('xb') as write:
            write.write(b'FDIR'+bytes([9,9,0,0x81]))
            write.write(encode_pairs(struct.pack('<21I',*words),new_key))
            for block in sections:write.write(encode_pairs(block,new_key))
            for i,f in enumerate(files):
                if i in changes:
                    data=stored[i]
                    write.write(protect_payload(data,derive_payload_key(new_key,len(data),offsets[i])))
                else:
                    _copy_original(read,write,f,offsets[i],new_key,original['key'])
            write.flush();os.fsync(write.fileno())
        if (source.stat().st_size,source.stat().st_mtime_ns)!=(original_stat.st_size,original_stat.st_mtime_ns):
            raise ValueError('Original CAK changed during injection; output discarded')
        verify_path=temp.with_name(output.name) # basename needed for decryption
        # Verify with final basename via private temporary folder, avoiding an
        # overwrite of any published archive during validation.
        check_dir=export/('.check-'+uuid.uuid4().hex[:12]);check_dir.mkdir()
        try:
            check=check_dir/output.name
            os.replace(temp,check)
            rebuilt=open_archive(check,with_names=False)
            if rebuilt['fileCount']!=len(files) or rebuilt['folderCount']!=len(folders):
                raise ValueError('Injected CAK catalog does not round-trip')
            from engine.cak_native import extract_entry
            for i,data in changes.items():
                actual,_=extract_entry(rebuilt,i,oodle_path=str(codec) if codec else None)
                if actual!=data:raise ValueError('CAK payload verification failed for member '+str(i))
            # Confirm untouched stored payload re-keying using at least the first
            # available original entry (without requiring Oodle on this machine).
            for i,f in enumerate(original['files']):
                if i not in changes and not f['compressed'] and f['expandedSize']<=MAX_ITEM:
                    old,_=extract_entry(original,i)
                    fresh,_=extract_entry(rebuilt,i)
                    if old!=fresh:raise ValueError('Unchanged CAK payload was modified')
                    break
            os.replace(check,output)
        finally:
            shutil.rmtree(check_dir,ignore_errors=True)
    except Exception:
        temp.unlink(missing_ok=True)
        raise
    return dict(path=str(output),source=str(source),sourceSha256=None,
                outputBytes=output.stat().st_size,entryCount=len(files),
                replaced=len(changes)-len(added),added=len(added),removed=len(remove_ids),
                mode='non-destructive native CAK rebuild',verified=True,
                gameLoadTested=False,sourceUnchanged=True)
