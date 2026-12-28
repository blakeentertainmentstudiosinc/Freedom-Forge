"""Reviewed import of already-native WWE 2K26 files and complete mod packages.

A package import is a reversible *profile package*, not direct game injection.
Never infer native geometry/animation conversion from a filename. The exact
input SHA-256 binds preview to apply, without caching large uploads in RAM.
"""
import hashlib
import io
import json
import re
import struct
import stat
from collections import Counter
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED, BadZipFile

from engine.mod_manager import relative
from engine.workspace import BASE
from engine.workshops import matching_families

MAX_PACKAGE = 256 * 1024 * 1024
MAX_FILES = 10000
MAX_UNPACKED = 1024 * 1024 * 1024
# Every non-archive file has to retain its exact native extension.
NATIVE_EXT = {'.adefs', '.jsfb', '.clip', '.clips', '.mdl', '.mcd', '.mtls',
              '.tex', '.dds', '.hkx', '.ycl', '.ycd', '.yft', '.ytd',
              '.bk2', '.wem', '.bnk', '.sdb', '.tdb', '.msh', '.mtrl',
              '.mskinfo', '.vfx', '.dat', '.xml', '.json', '.ptcl', '.skel',
              '.vtx', '.w2a', '.bin', '.bxml', '.mot', '.wav'}
# Unknown filenames under a native folder are allowed only after review.
NATIVE_ROOTS = {'AnimSystem','Animation','MoveData','Characters','CAS','Belts',
                'Arena','Environment','Props','Movies','Features','Audio',
                'sound','Logo','UI','MaterialLibrary','Cutscene','StateMachine',
                'Havok','Audience','CreateShow','GMMode','Global','Particle',
                'LightShow','MSC','Pedestrians','Gameplay','Camera'}

@lru_cache(maxsize=1)
def _native_paths():
    paths = json.loads((BASE/'catalogs/cak_known_paths.json').read_text(encoding='utf-8'))
    entries = {v.casefold():v for v in paths.values() if isinstance(v,str)}
    by_name={}
    for val in entries.values():by_name.setdefault(Path(val).name.casefold(),[]).append(val)
    return entries,by_name


def category(path):
    p=path.replace('\\','/')
    lead=p.split('/')[0].casefold()
    name=Path(p).name.casefold()
    if p.lower().endswith('.cak'):return 'Archive (CAK)'
    if name=='cammovedata.jsfb' or lead in ('animation','animsystem','movedata'):
        return 'Moves / animations'
    if lead=='characters' or name in ('charprofiletable.jsfb','charpro25.jsfb','charmapping.jsfb','bdata25.jsfb','playerdefaultroster.jsfb'):
        return 'Characters / movesets'
    if lead=='belts' or 'belt' in name and name.endswith('.jsfb'):return 'Belts / championships'
    if lead=='cas':return 'CAS clothing / assets'
    if lead in ('props','environment'):return 'Props / environments'
    if lead=='arena':return 'Arenas'
    if lead in ('movies','audio','sound'):return 'Media / entrances'
    return 'Other native assets'


def _validate_target(path):
    target=relative(path)
    ext=Path(target).suffix.casefold()
    if ext=='.cak':
        # The only live archive destination supported by ModManager is mods/.
        if '/' in target and not target.casefold().startswith('mods/'):
            raise ValueError('CAK targets must be placed under mods/')
        if target.count('/')>1:raise ValueError('CAK must be a direct member of mods/')
        return target if '/' in target else 'mods/'+target
    if ext not in NATIVE_EXT:raise ValueError('Not a supported native asset extension: '+target)
    if target.split('/')[0].casefold() not in {s.casefold() for s in NATIVE_ROOTS}:
        raise ValueError('Unknown game destination root: '+target)
    return _native_paths()[0].get(target.casefold(),target)


def _from_single(filename, target):
    if not target and Path(filename).suffix.casefold()=='.cak':
        target='mods/'+filename
    if not target:
        _,byname=_native_paths()
        candidates=byname.get(Path(filename).name.casefold(),[])
        # Only unique native original filenames can be unambiguously resolved.
        if len(candidates)!=1:
            raise ValueError('Enter an exact game-relative destination path (this filename has '+str(len(candidates))+' known matches)')
        target=candidates[0]
    return [{'source':filename,'target':_validate_target(target),'bytes':None}],False


def _members(zipfile):
    members={};folded=set();unpacked=0
    for info in zipfile.infolist():
        if info.is_dir() or info.filename.startswith('__MACOSX/'):continue
        source=relative(info.filename)
        if stat.S_ISLNK(info.external_attr>>16):raise ValueError('Symbolic links are not supported')
        if source.casefold() in folded:raise ValueError('Duplicated ZIP entry: '+source)
        if info.flag_bits & 0x1:raise ValueError('Encrypted ZIP entries are not supported')
        folded.add(source.casefold());members[source]=info;unpacked+=info.file_size
        if len(members)>MAX_FILES or unpacked>MAX_UNPACKED or info.file_size>MAX_PACKAGE:
            raise ValueError('Archive exceeds review limits')
    return members


def _mapping(zipfile,members):
    manifest='forge-mod.json'
    if manifest in members:
        if members[manifest].file_size>262144:raise ValueError('Package manifest is too large')
        meta=json.loads(zipfile.read(manifest))
        mappings=meta.get('files')
        if not isinstance(mappings,list) or not mappings:raise ValueError('Package manifest has no file mappings')
        choices=[]
        for record in mappings:
            if not isinstance(record,dict):raise ValueError('Invalid package file mapping')
            source=relative(record.get('source',''));target=_validate_target(record.get('target',''))
            if source not in members:raise ValueError('Missing mapped ZIP source: '+source)
            choices.append({'source':source,'target':target,'bytes':members[source].file_size})
        return choices,True
    choices=[]
    for source,info in members.items():
        if source.startswith('BakeMe/'):
            target=source[7:]
        elif source.startswith('bakeMe/'):
            target=source[7:]
        elif source.startswith('mods/') or source.split('/')[0] in NATIVE_ROOTS:
            target=source
        else:
            # An arbitrary mod-name root cannot be assumed to be game-relative.
            raise ValueError('Unknown ZIP folder '+source+'. Use native game paths or a forge-mod.json mapping.')
        choices.append({'source':source,'target':_validate_target(target),'bytes':info.file_size})
    return choices,False


def _header_check(path, head, size):
    # Only claim header verification for a format with a known native header.
    if Path(path).suffix.lower()=='.adefs':
        if size<24 or head[:4]!=b'_rev' or head[8:12]!=b'czis' or head[16:20]!=b'uzis':
            raise ValueError('Invalid revision-6 ADEF header: '+path)
        version,compressed,unpacked=struct.unpack_from('<I',head,4)[0],struct.unpack_from('<I',head,12)[0],struct.unpack_from('<I',head,20)[0]
        if version!=6 or compressed!=size-24 or not 0<unpacked<=512*1024*1024:
            raise ValueError('Unsupported ADEF revision or compressed size: '+path)
        return 'Revision-6 ADEF container header matches (payload not decompressed)'
    return 'Opaque native file: not structurally verified'


def inspect(data,filename,target=None,manager=None):
    if not isinstance(data,bytes) or not 0<len(data)<=MAX_PACKAGE:
        raise ValueError('Choose a native file or ZIP under 256 MB')
    name=relative(Path(str(filename).replace('\\','/')).name)
    zipped=name.lower().endswith('.zip')
    mapping=[];manifest=False
    header_status={}
    if zipped:
        try:
            with ZipFile(io.BytesIO(data)) as z:
                members=_members(z);mapping,manifest=_mapping(z,members)
                # Check ZIP CRC for each mapped native file before offering install.
                for row in mapping:
                    with z.open(row['source']) as src:
                        header=src.read(32)
                        while src.read(1024*1024):pass
                    header_status[row['source']]=_header_check(row['target'],header,row['bytes'])
        except (BadZipFile,RuntimeError) as exc:
            raise ValueError('Native package ZIP is corrupt or unsupported') from exc
    else:
        if Path(name).suffix.casefold() not in NATIVE_EXT|{'.cak'}:
            raise ValueError('Choose an original native game file or a ZIP')
        mapping,manifest=_from_single(name,target)
        mapping[0]['bytes']=len(data)
        header_status[name]=_header_check(mapping[0]['target'],data[:32],len(data))
    if not mapping:raise ValueError('No native game files found in this import')
    if len(mapping)>MAX_FILES:raise ValueError('Too many imported files')
    entries,byname=_native_paths()
    seen=set();rows=[];counts=Counter();unknown=[];conflicts=[];opaque=[]
    existing={}
    if manager is not None:
        for pkg in manager.db['packages'].values():
            for record in pkg.get('files',[]):existing.setdefault(record['target'].casefold(),[]).append(pkg['name'])
    for r in mapping:
        key=r['target'].casefold()
        if key in seen:raise ValueError('Multiple files write the same target: '+r['target'])
        seen.add(key)
        recognized=key in entries
        if not recognized and not r['target'].casefold().startswith('mods/'):
            unknown.append(r['target'])
        others=sorted(set(existing.get(key,[])))
        if others:conflicts.append(r['target'])
        family=matching_families(r['target']) if Path(r['target']).suffix.lower()=='.jsfb' else []
        if Path(r['target']).suffix.lower() in ('.mdl','.mcd','.adefs','.clip','.clips'):
            opaque.append(r['target'])
        kind=category(r['target']);counts[kind]+=1
        rows.append({'source':r['source'],'target':r['target'],'bytes':r['bytes'],
                     'header_check':header_status[r['source']],
                     'type':kind,'known_game_path':recognized,'native_record_families':family,
                     'overwrites_package':others,'unverified_binary':r['target'] in opaque})
    warnings=['Import stores native files in an inactive mod package; activate and bake it in Mod profiles after review.']
    if unknown:warnings.append(str(len(unknown))+' target(s) are not in the bundled WWE 2K26 path dictionary. Confirm these are intentional new assets.')
    if conflicts:warnings.append(str(len(conflicts))+' destination(s) overlap existing packages. Review mod load order before enabling.')
    if opaque:warnings.append('Native model, ADEF and clip payloads are preserved byte-for-byte, not converted or guaranteed compatible with the current game patch.')
    if any('Moves / animations'==r['type'] for r in rows):warnings.append('Move packs can replace CAM/ADEF/CLIPS data; combine overlapping move packs before deployment.')
    return {'format':'forge-import-review-v1','filename':name,'sha256':hashlib.sha256(data).hexdigest(),
            'file_count':len(rows),'bytes':sum(r['bytes'] for r in rows),'manifest':manifest,
            'categories':dict(counts),'rows':rows[:250], 'more_rows':max(0,len(rows)-250),
            'unverified_targets':unknown,'conflicts':conflicts,'opaque_native_count':len(opaque),
            'requires_new_path_confirmation':bool(unknown),'requires_conflict_confirmation':bool(conflicts),
            'warnings':warnings,'game_compatibility_verified':False}


def install(data,filename,expected_sha256,*,target=None,manager,
            confirm_new_paths=False,confirm_conflicts=False):
    preview=inspect(data,filename,target,manager)
    if not re.fullmatch(r'[a-f0-9]{64}',str(expected_sha256 or '')) or preview['sha256']!=expected_sha256:
        raise ValueError('The uploaded package changed after review; review it again')
    if preview['requires_new_path_confirmation'] and confirm_new_paths is not True:
        raise ValueError('Confirm unverified destination paths before importing')
    if preview['requires_conflict_confirmation'] and confirm_conflicts is not True:
        raise ValueError('Confirm package destination conflicts before importing')
    # Build an explicit mapping manifest so an unwrapped ZIP has no implicit
    # path rewrites when it enters ModManager. Never put these names in targets.
    name=preview['filename']
    if name.casefold().endswith('.zip'):
        with ZipFile(io.BytesIO(data)) as z:
            members=_members(z);mappings,_=_mapping(z,members)
            out=io.BytesIO()
            with ZipFile(out,'w',ZIP_DEFLATED,compresslevel=2) as dest:
                files=[]
                for i,item in enumerate(mappings):
                    # Stable internal names, preserving original extension.
                    inner='Import/'+str(i).zfill(6)+Path(item['source']).suffix
                    dest.writestr(inner,z.read(item['source']))
                    files.append({'source':inner,'target':item['target']})
                dest.writestr('forge-mod.json',json.dumps({'name':Path(name).stem,'version':'1.0',
                    'files':files,'source_sha256':expected_sha256}))
            packaged=out.getvalue()
    else:
        path=preview['rows'][0]['target'];out=io.BytesIO()
        with ZipFile(out,'w',ZIP_DEFLATED) as dest:
            inner='Import/000000'+Path(name).suffix
            dest.writestr(inner,data)
            dest.writestr('forge-mod.json',json.dumps({'name':Path(name).stem,
                'files':[{'source':inner,'target':path}], 'source_sha256':expected_sha256}))
        packaged=out.getvalue()
    result=manager.import_zip(packaged,name)
    return {'package_id':result['id'],'name':result['name'],'files':len(result['files']),
            'sha256':expected_sha256,'next':'Open Mod profiles, enable this package, review conflicts, and bake. Game compatibility remains unverified.'}


def destination_choices(filename):
    """Exact basename candidates only; never infer a new game's native path."""
    name=Path(str(filename).replace('\\','/')).name
    if Path(name).suffix.casefold() in ('.zip','.cak'):return {'paths':[]}
    return {'paths':sorted(set(_native_paths()[1].get(name.casefold(),[])))}
