"""Read game assets from the same installation root used by mod profiles."""
import copy
import os
import struct
import threading
import time
from pathlib import Path
from engine.mod_manager import relative
from engine.workspace import BASE
from engine import native_clips
from engine.cak_catalog_store import CatalogStore

CATEGORIES={'.clip':'Motion clip','.clips':'Motion collection','.cak':'Archive','.pac':'Archive','.anm':'Motion candidate','.anms':'Motion candidate',
            '.adefs':'Animation definitions','.jsfb':'Game data','.mdl':'Model','.mcd':'Model','.obj':'Model','.fbx':'Model','.gltf':'Model','.glb':'Model',
            '.spdt':'Model','.speedtree':'Model','.mtl':'Material','.mtls':'Material',
            '.tex':'Texture','.dds':'Texture','.sdb':'Asset database','.tdb':'Asset database',
            '.bk2':'Video','.mp4':'Video','.webm':'Video','.dlp':'Plugin'}


class GameAssets:
    def __init__(self,manager):
        self.manager=manager;self.lock=threading.RLock();self.rows=[];self.generation=0
        self.job={'phase':'empty','root':'','visited':0,'assets':0,'warnings':[]}
        self._collection_cache={}
        from engine.motion_payload_cache import MotionPayloadCache
        self.motion_payloads=MotionPayloadCache()
        self._cak_cache={}
        self._cak_browse_cache={} # Small, signature-checked directory-only views
        self._cak_index={'phase':'idle','archives':0,'indexed':0,'files':0,'errors':[]}
        self._cak_index_rows=[]
        self.catalog=CatalogStore(manager.directory if hasattr(manager,"directory") else __import__("tempfile").mkdtemp(prefix="forge-cak-test-"))
        from engine.extracted_asset_cache import ExtractedAssetCache
        self.extracted_cache=ExtractedAssetCache(self)
        from engine.motion_index import MotionIndex
        self.motion_index=MotionIndex(self)
        from engine.clip_location_catalog import ClipLocationCatalog
        self.clip_locations=ClipLocationCatalog(self)
        from engine.clip_access import ClipAccess
        self.clip_access=ClipAccess(self)
        from .asset_prefetch import AssetPrefetch
        self.prefetch=AssetPrefetch(self)
        self.on_cak_index_ready=None
        self.on_workshop_sources_ready=None
        self.codec=None

    def oodle_path(self):
        game=Path(self.manager.db['game_path'])/'oo2core_9_win64.dll' if self.manager.db.get('game_path') else None
        private_codec=self.manager.directory/'codecs'/'oo2core_9_win64.dll'
        for path in (self.codec,private_codec,game):
            if path is not None and Path(path).is_file():return Path(path)
        return None

    def status(self,query='',category=''):
        with self.lock:
            root=self.manager.db['game_path']
            matches=[r for r in self.rows if query.casefold() in r['path'].casefold() and (not category or r['category']==category)] if root==self.job['root'] else []
            return dict(copy.deepcopy(self.job),configured_root=root,total=len(matches),rows=matches[:200],
                        categories=sorted(set(CATEGORIES.values())),
                        skeletons=self.available_skeletons())

    def scan(self):
        root=Path(self.manager.db['game_path'])
        if not self.manager.db['game_path'] or not root.is_dir():raise ValueError('Connect your WWE 2K26 root folder first')
        with self.lock:
            if self.job['phase']=='scanning' and self.job['root']==str(root):return self.status()
            self.generation+=1;generation=self.generation
            self.rows=[];self._collection_cache.clear();self._cak_cache.clear();self._cak_browse_cache.clear();self._cak_index={'phase':'idle','archives':0,'indexed':0,'files':0,'errors':[]};self._cak_index_rows=[];self.job={'phase':'scanning','root':str(root),'visited':0,'assets':0,'warnings':[],'elapsed_seconds':0}
            self.motion_index.reset()
            self.clip_locations.reset()
            self.motion_payloads.clear()
            self.prefetch.serial+=1
            self.prefetch.state={'phase':'idle','completed':0,'total':0,'reused':0,'errors':[]}
        def worker():
            started=time.perf_counter()
            rows=[];warnings=[];visited=0
            try:
                def unreadable(exc):warnings.append(str(exc))
                for folder,dirs,files in os.walk(root,followlinks=False,onerror=unreadable):
                    with self.lock:
                        if generation!=self.generation:return
                    dirs[:]=[d for d in dirs if not (Path(folder)/d).is_symlink() and d not in ('user_data','.git')]
                    for name in files:
                        p=Path(folder)/name
                        if p.is_symlink():continue
                        visited+=1
                        if visited>200000:
                            warnings.append('Scan limited to 200,000 files; narrow the source folder for more.');break
                        category=CATEGORIES.get(p.suffix.lower())
                        if category:
                            try:rows.append({'path':p.relative_to(root).as_posix(),'category':category,'bytes':p.stat().st_size})
                            except OSError as exc:warnings.append(str(exc))
                    with self.lock:
                        if generation!=self.generation:return
                        self.job.update(visited=visited,assets=len(rows))
                    if visited>200000:break
                with self.lock:
                    if generation!=self.generation:return
                    self.rows=sorted(rows,key=lambda r:r['path'].casefold())
                    self.catalog.update_loose(str(root),rows)
                    self._cak_index['phase']='pending'
                    self.job.update(phase='ready',visited=visited,assets=len(rows),warnings=warnings[:20],elapsed_seconds=round(time.perf_counter()-started,3),
                                    game_executable_found=any(root.glob('*2K26*.exe')) or any(root.glob('*2k26*.exe')))
                # The installation catalog is indexed automatically, off the UI thread.
                # Both the catalog and the loose-file index live outside the game folder.
                callback=getattr(self,'on_cam_source_available',None)
                if callable(callback):callback(generation)
                self.cak_index_start()
            except Exception as exc:
                with self.lock:
                    if generation==self.generation:self.job.update(phase='error',error=str(exc),elapsed_seconds=round(time.perf_counter()-started,3))
        threading.Thread(target=worker,daemon=True).start()
        return self.status()

    def motion_assets(self,query='',offset=0):
        """Never claim to enumerate encrypted/packed CAK contents."""
        if type(offset) is not int or offset<0 or offset>10000000:
            raise ValueError('Invalid asset page')
        if not isinstance(query,str) or len(query)>256:
            raise ValueError('Invalid asset query')
        with self.lock:
            valid=self.job['root']==self.manager.db['game_path']
            motion={'.clip','.clips','.anm','.anms'}
            rows=[r for r in self.rows if Path(r['path']).suffix.lower() in motion
                  and query.casefold() in r['path'].casefold()] if valid else []
            caks=sum(1 for r in self.rows if r['path'].lower().endswith('.cak')) if valid else 0
            return {'total':len(rows),'offset':offset,'rows':copy.deepcopy(rows[offset:offset+100]),
                    'cak_archives':caks,'scan_phase':self.job['phase'],
                    'cak_contents_indexed':False,'note':'Loose motion files only; CAK-contained clips are not enumerated or decoded.'}

    def collection_info(self,name):
        p=self.path(name)
        if p.suffix.lower()!='.clips':raise ValueError('Choose an extracted .clips collection')
        return {'path':name, 'kind':'WWE extracted .clips collection',
                'entries':len(rows:=native_clips.header_index(p)),
                'bytes':p.stat().st_size,'rows':rows,
                'lossless_extraction':True, 'motion_decoded':False,
                'note':'Read-only directory extracted from game .clips file. Individual original .clip payloads can be saved without modification.'}

    def extract_collection_clip(self,name,index):
        p=self.path(name)
        if p.suffix.lower()!='.clips':raise ValueError('Choose a .clips collection')
        rows=native_clips.header_index(p)
        if type(index) is not int or not 0<=index<len(rows):raise ValueError('Unknown collection entry')
        row=rows[index]
        with p.open('rb') as stream:
            stream.seek(row['offset']);payload=stream.read(row['bytes'])
        if len(payload)!=row['bytes'] or int.from_bytes(payload[:8],'little')!=int(row['clip_id'],16):
            raise ValueError('Clip changed during extraction')
        return payload, f"Clip_{row['index']}_{row['clip_id']}.clip"

    def linked_clips(self, clip_name):
        from engine.clip_sources import candidate_clips, reference_ids
        with self.lock:
            if self.job['root'] != self.manager.db['game_path']:
                return candidate_clips(clip_name, [])
            result=candidate_clips(clip_name, self.rows)
            token=str(clip_name or '').replace('\\','/').rsplit('/',1)[-1].lower().removesuffix('.clip').removesuffix('.clips')
            # Only actual 64-bit identifiers are collision-resistant enough
            # to associate a *particular* embedded clip with an ADEF string.
            identifiers=set(reference_ids(clip_name))
            if not identifiers:return result
            extra=[]
            for row in self.rows:
                if len(extra)>=30:break
                if not row['path'].lower().endswith('.clips') or row['bytes']>native_clips.MAX_SIZE:continue
                try:
                    path=self.path(row['path']);signature=(str(path),path.stat().st_size,path.stat().st_mtime_ns)
                    if signature not in self._collection_cache:
                        if len(self._collection_cache)>64:self._collection_cache.clear()
                        self._collection_cache[signature]=native_clips.header_index(path)
                    matches=[r for r in self._collection_cache[signature] if r['clip_id'] in identifiers]
                    for found in matches:
                        extra.append({'path':row['path'],'bytes':found['bytes'],'index':found['index'],
                                      'clip_id':found['clip_id'],'match':'collection-clip-id',
                                      'verified':True})
                except (OSError,ValueError):pass
            if extra:
                # Strong exact hash matches precede unproven filename/range guesses.
                result['rows']=(extra+result['rows'])[:50];result['total']+=len(extra)
                result['status']='verified-collection-member'
                result['note']='Exact embedded clip ID confirmed from the native ADEF clip reference.'
            return result

    def linked_native_motion(self, clip_name):
        """Resolve the real member ID across all native motion sources.

        Indexing continues in the background; the preview retries automatically
        while a scan is pending. Collection names and page limits do not decide
        which clips can be found.
        """
        from .clip_sources import candidate_clips,reference_ids
        if clip_name is not None and (not isinstance(clip_name,str) or len(clip_name)>256):
            raise ValueError('Invalid native clip reference')
        with self.lock:
            current=self.job['root']==self.manager.db['game_path']
            result=candidate_clips(clip_name,self.rows if current else [])
        identities=set(reference_ids(clip_name))
        if identities:self.motion_index.start(clip_name)
        hits=self.motion_index.matches(identities,reference=clip_name)
        if hits:
            rows=[];seen=set()
            for row in hits+result['rows']:
                key=(row.get('source','loose'),row.get('archive',''),row.get('id',-1),row['path'],row.get('index'))
                if key not in seen:rows.append(row);seen.add(key)
            # Retain a representative for every confirmed identity even if the
            # same payload appears in many archives or loose exports.
            representatives={}
            for row in rows:
                if row.get('verified') and row.get('clip_id'):representatives.setdefault(row['clip_id'],row)
            first=list(representatives.values())
            result['rows']=(first+[r for r in rows if r not in first])[:50];result['total']=len(rows)
            result['status']='verified-collection-member'
            result['note']='Native clip reference confirmed against the original motion member header.'
        result['motion_index']=self.motion_index.status(clip_name)
        result['confirmed_clip_ids']=sorted({r['clip_id'] for r in hits+result['rows'] if r.get('verified') and r.get('clip_id')})
        result['configured_root']=self.manager.db['game_path']
        result['pending']=bool(identities) and result['motion_index']['phase'] in ('waiting','running') and bool(self.manager.db['game_path'])
        return result

    def cak_archives(self, query='', offset=0):
        if not isinstance(query, str) or len(query)>256 or type(offset) is not int or not 0<=offset<=1000000:
            raise ValueError('Invalid archive search')
        with self.lock:
            rows=[dict(r) for r in self.rows if r['path'].casefold().endswith('.cak')
                  and query.casefold() in r['path'].casefold()] if self.job['root']==self.manager.db['game_path'] else []
        return {'total':len(rows),'offset':offset,'rows':rows[offset:offset+100],
                'extraction_ready':True,
                'note':'Native FDIR 9.9 directory browsing is supported. Uncompressed payloads can be extracted; compressed payloads require the game Oodle library on Windows. Supported native clips play on matching WWE skeletons.'}

    def cak_open(self,name):
        """Verified WWE2K26 CAK catalog read from the connected game root."""
        from engine.cak_native import open_archive
        p=self.path(name)
        if p.suffix.lower()!='.cak':raise ValueError('Choose a .cak archive')
        st=p.stat();sig=(st.st_size,st.st_mtime_ns)
        with self.lock:
            cached=self._cak_cache.get(name)
            if cached and cached[0]==sig:return cached[1]
        decoded=open_archive(p)
        with self.lock:
            if len(self._cak_cache)>16:self._cak_cache.clear()
            self._cak_cache[name]=(sig,decoded)
        return decoded

    def cak_catalog(self,name,query='',offset=0):
        from engine.cak_native import search_archive
        session=self.cak_open(name)
        data=search_archive(session,query,offset)
        data.update(path=name,version='9.9',contents_indexed=True,
                    resolvedNames=session['resolvedNames'],
                    fileCount=session['fileCount'],extractableCount=session['extractableCount'],
                    motion_playback=False)
        return data

    def cak_browser(self,name,folder='',query='',offset=0,category=''):
        from engine.cak_native import browse_archive
        # Browsing should be as light as CakeView's directory-only tree: the
        # persistent index already knows file names, IDs and folder paths.
        # Validate the live CAK before trusting a cached directory. Never use
        # this lightweight view for payload extraction or write-back.
        path=self.path(name)
        if path.suffix.lower()!='.cak':raise ValueError('Choose a .cak archive')
        st=path.stat();signature=(st.st_size,st.st_mtime_ns)
        # Some lightweight consumers construct GameAssets without __init__.
        browse_cache=getattr(self,'_cak_browse_cache',None)
        if browse_cache is None:
            browse_cache=self._cak_browse_cache={}
        with self.lock:
            existing=browse_cache.get(name)
            if existing and existing[0]==signature:
                session=existing[1]
            else:
                session=None
        catalog=getattr(self,'catalog',None)
        if session is None and catalog is not None and catalog.signature_matches(name,*signature):
            session=catalog.lightweight_archive(name)
            if session is not None:
                with self.lock:
                    if len(self._cak_browse_cache)>=4:
                        self._cak_browse_cache.pop(next(iter(self._cak_browse_cache)))
                    self._cak_browse_cache[name]=(signature,session)
        # An unindexed/newly modified CAK must still work. Native decode is
        # required only for that first, stale or noncataloged archive.
        if session is None:
            session=self.cak_open(name)
        return browse_archive(session,folder,query,offset,category=category)

    def cak_download_entry(self,name,index):
        root=self.manager.db['game_path']
        row=self.catalog.archive_entry(name,index,root)
        if row and Path(row['path']).suffix.lower() in ('.clip','.clips'):
            st=self.path(name).stat()
            if (st.st_size,st.st_mtime_ns)==(row['archive_size'],row['archive_mtime']):
                codec=self.oodle_path();cs=codec.stat() if codec else None
                key=(root,name,index,row['path'],row['hash'],st.st_size,st.st_mtime_ns,
                     (str(codec),cs.st_size,cs.st_mtime_ns) if cs else None)
                def load():
                    result=self._cak_download_entry(name,index)
                    after=self.path(name).stat()
                    if (after.st_size,after.st_mtime_ns)!=(st.st_size,st.st_mtime_ns):raise ValueError('Motion archive changed while loading; retry the selected clip')
                    return result
                return self.motion_payloads.read(key,load)
        return self._cak_download_entry(name,index)

    def _cak_download_entry(self,name,index):
        """Reuse original workshop payloads without reopening a matching CAK.

        Cache identity combines the connected root, native member, archive
        size/mtime and the SDB decoder revision. Other assets (especially
        motion clips) preserve their existing on-demand extraction policy.
        """
        from engine.cak_native import extract_entry
        from contextlib import nullcontext
        cache=getattr(self,'extracted_cache',None)
        with cache.lock_for(name,index) if cache is not None else nullcontext():
            descriptor=cache.descriptor(name,index) if cache is not None else None
            if descriptor is not None:
                hit=cache.read(descriptor)
                if hit is not None:return hit
            s=self.cak_open(name)
            if type(index)!=int or not 0<=index<len(s['files']):raise ValueError('Invalid CAK entry')
            cached=self.clip_access.cached(name,index,s['files'][index]['name'])
            if cached is not None:return cached
            oodle=self.oodle_path()
            try:
                # Native, in-process FDIR protection + game Oodle pipeline.
                # SDB is decoded here just like JSFB/ADEF, then structurally
                # verified before it is exposed to callers or cached.
                data,filename=extract_entry(s,index,oodle_path=str(oodle) if oodle else None)
                if Path(filename).suffix.lower()=='.sdb':
                    from engine.sdb_tdb import validate_sdb_container
                    try:
                        validate_sdb_container(data)
                    except (ValueError,UnicodeError) as exc:
                        raise ValueError('Live CAK SDB is not decoded into a valid SDB container: '
                                         + str(exc)) from exc
                # Validate the identity again, in case a game/mod archive was
                # replaced during extraction. Never persist stale payloads.
                if descriptor is not None and descriptor==cache.descriptor(name,index):
                    try:cache.save(descriptor,data)
                    except (ValueError,UnicodeError) as exc:
                        cache.record_bad_sdb(descriptor,exc)
                        raise
                return data,filename
            except (ValueError,UnicodeError) as exc:
                if descriptor is not None:cache.record_bad_sdb(descriptor,exc)
                raise

    def cak_motion_details(self,name,index):
        session=self.cak_open(name)
        if type(index)!=int or not 0<=index<len(session['files']):raise ValueError('Invalid CAK clip entry')
        entry=session['files'][index]
        suffix=Path(entry['name']).suffix.lower()
        if suffix not in ('.clip','.clips'):raise ValueError('Choose a .clip or .clips CAK member')
        data,_=self.cak_download_entry(name,index)
        if suffix=='.clips':
            return dict(native_clips.collection_info(data),archive=name,id=index,
                        displayName=entry['name'],kind='CAK .clips collection')
        return dict(native_clips.clip_info(data),archive=name,id=index,
                    displayName=entry['name'],kind='CAK .clip')

    def _bone_binding(self,clip_data, rig_name):
        if not rig_name:return {}
        if not isinstance(rig_name,str) or Path(rig_name).name!=rig_name or not rig_name.endswith('.jsfb'):
            raise ValueError('Choose a game skeleton rig')
        rig_bytes=self._rig_bytes(rig_name)
        from engine.skel_native import bind_clip, parse_skeleton
        from engine.clip_motion import optional_playback
        return {'binding':bind_clip(clip_data,rig_bytes),
                'native_playback':optional_playback(clip_data,parse_skeleton(rig_bytes))}

    def available_skeletons(self):
        result={}
        for row in self.rows if self.job['root']==self.manager.db['game_path'] else []:
            name=Path(row['path']).name
            if name.lower().startswith('skel_') and name.lower().endswith('.jsfb'):result[name]={'name':name,'bytes':row['bytes'],'source':'game'}
        if self.manager.db['game_path'] and self.job['root']==self.manager.db['game_path']:
            for row in self.catalog.search('skel_',0,category='Game data')['rows']:
                name=Path(row['path']).name
                if name.lower().startswith('skel_') and name.lower().endswith('.jsfb'):result.setdefault(name,{'name':name,'bytes':row['bytes'],'source':'game'})
        # Development source trees may retain fixtures; consumer releases exclude them.
        for path in (BASE/'project_sources/skeletons').glob('*.jsfb'):result.setdefault(path.name,{'name':path.name,'bytes':path.stat().st_size,'source':'included'})
        return sorted(result.values(),key=lambda r:r['name'])

    def _rig_bytes(self,name):
        if not isinstance(name,str) or Path(name).name!=name or not name.endswith('.jsfb'):raise ValueError('Choose a game skeleton file')
        with self.lock:
            loose=[r['path'] for r in self.rows if Path(r['path']).name.casefold()==name.casefold()] if self.job['root']==self.manager.db['game_path'] else []
        if len(loose)==1:return self.read(loose[0])[0]
        if self.manager.db['game_path'] and self.job['root']==self.manager.db['game_path']:
            found=self.game_file_search(name,0,'Game data','cak')['rows']
            found=[r for r in found if Path(r['path']).name.casefold()==name.casefold() and r['extractable']]
            found.sort(key=lambda r:len(r['path']))
            for row in found:
                try:return self.cak_download_entry(row['archive'],row['id'])[0]
                except (OSError,ValueError):continue
        path=BASE/'project_sources/skeletons'/name
        if path.is_file():return path.read_bytes()
        raise ValueError('Game skeleton not found. Connect your game folder and wait for its asset scan to finish')

    def skeleton_rig(self,name):
        if not isinstance(name,str) or Path(name).name!=name or not name.endswith('.jsfb'):
            raise ValueError('Choose a game skeleton rig')
        rig_bytes=self._rig_bytes(name)
        from engine.skel_native import parse_skeleton
        return parse_skeleton(rig_bytes,include_attachments=True)

    def cak_bone_map(self,name,index,member=-1,rig_name="skel_male_std.jsfb"):
        """On-demand bone identity map from original CAK clip bytes (read-only)."""
        session=self.cak_open(name)
        if type(index)!=int or not 0<=index<len(session['files']):
            raise ValueError('Invalid CAK clip index')
        suffix=Path(session['files'][index]['name']).suffix.lower()
        if suffix not in ('.clip','.clips'):raise ValueError('Choose a clip asset')
        data,_=self.cak_download_entry(name,index)
        if suffix=='.clips':
            if type(member)!=int or member<0:raise ValueError('Choose a collection member')
            data=native_clips.extract_clip(data,member)
        elif member!=-1:raise ValueError('Standalone clip has no collection members')
        from engine.clip_motion_layout import optional_layout
        return dict(native_clips.skeleton_map(data),motion_layout=optional_layout(data),archive=name,entry=index,member=member,
                    clip=native_clips.clip_info(data)['clip_id'],
                    **self._bone_binding(data,rig_name))

    def loose_bone_map(self,name,member=-1,rig_name="skel_male_std.jsfb"):
        """Read only selected clip, or one selected member of a loose collection."""
        p=self.path(name)
        if p.suffix.lower() not in ('.clip','.clips'):
            raise ValueError('Choose a clip or collection')
        if p.stat().st_size>native_clips.MAX_SIZE:raise ValueError('Motion file too large')
        if p.suffix.lower()=='.clips':
            if type(member)!=int or member<0:raise ValueError('Choose a collection member')
            raw=native_clips.read_collection_member(p,member)
        else:
            if member!=-1:raise ValueError('Standalone clip has no collection members')
            raw=p.read_bytes()
        from engine.clip_motion_layout import optional_layout
        return dict(native_clips.skeleton_map(raw),motion_layout=optional_layout(raw),path=name,member=member,
                    clip=native_clips.clip_info(raw)['clip_id'],
                    **self._bone_binding(raw,rig_name))

    def cak_motion_extract(self,name,index,member):
        session=self.cak_open(name)
        if type(index)!=int or not 0<=index<len(session['files']):raise ValueError('Invalid CAK entry')
        if not session['files'][index]['name'].lower().endswith('.clips'):
            raise ValueError('Choose a .clips collection')
        data,_=self.cak_download_entry(name,index)
        result=native_clips.extract_clip(data,member)
        return result,f'Clip_{member}_{int.from_bytes(result[:8],"little"):016x}.clip'

    def cak_index_start(self, force=False):
        """Automatically index all game CAKs, reusing unchanged catalogs across launches.

        This reads original archives and writes ONLY to Forge's local SQLite cache.
        """
        with self.lock:
            if self._cak_index['phase']=='running':return copy.deepcopy(self._cak_index)
            if self.job['root']!=self.manager.db['game_path'] or self.job['phase']!='ready':
                raise ValueError('Connect a game folder before indexing its CAKs')
            root=Path(self.job['root'])
            archives=sorted((r for r in self.rows if r['path'].lower().endswith('.cak')),key=lambda r:(r['bytes'],r['path']))
            self._cak_index={'phase':'running','archives':len(archives),'indexed':0,
                'files':self.catalog.count(),'errors':[],'automatic':True,'cached':0}
            generation=self.generation
            self.motion_index.reset()
        def work():
            try:
                self.catalog.forget_absent({r['path'] for r in archives})
                for row in archives:
                    with self.lock:
                        if generation!=self.generation:return
                    name=row['path'];cam_available=False
                    try:
                        path=self.path(name)
                        stat=path.stat()
                        if not force and self.catalog.signature_matches(name,stat.st_size,stat.st_mtime_ns):
                            with self.lock:self._cak_index['cached']+=1
                        else:
                            session=self.cak_open(name)
                            with self.lock:
                                if generation!=self.generation:return
                                self.catalog.save_archive(name,stat.st_size,stat.st_mtime_ns,session['files'])
                            cam_available=any(Path(item['name'].replace('\\','/')).name.lower()=='cammovedata.jsfb' for item in session['files'])
                    except (ValueError,OSError,OverflowError) as exc:
                        with self.lock:
                            if len(self._cak_index['errors'])<80:
                                self._cak_index['errors'].append({'archive':name,'error':str(exc)[:200]})
                        try:
                            with self.lock:
                                if generation!=self.generation:return
                                self.catalog.save_error(name,row['bytes'],0,str(exc))
                        except Exception:pass
                    with self.lock:
                        if generation!=self.generation:return
                        self._cak_index['indexed']+=1
                        # Count once at finish, not for every archive (hundreds of files).
                    if cam_available:
                        callback=getattr(self,'on_cam_source_available',None)
                        if callable(callback):callback(generation)
                with self.lock:
                    if generation==self.generation:
                        self._cak_index['files']=self.catalog.count()
                        self._cak_index['phase']='ready'
                self.prefetch.start()
                callback=self.on_cak_index_ready
                if callable(callback):callback(generation)
            except Exception as exc:
                with self.lock:
                    if generation==self.generation:self._cak_index.update(phase='error',errors=[{'archive':'index','error':str(exc)[:200]}])
        threading.Thread(target=work,daemon=True,name='ForgeAutomaticCAKIndex').start()
        with self.lock:return copy.deepcopy(self._cak_index)

    def cak_index_search(self,query='',offset=0,category=''):
        # Read rows and completion status together: the index may finish between them.
        with self.lock:
            result=self.catalog.search(query,offset,category=category,source='cak')
            status=copy.deepcopy(self._cak_index)
        return dict(status=status,total=result['total'],offset=offset,rows=result['rows'])

    def game_file_search(self,query='',offset=0,category='',source='all'):
        """All game assets, CAK-contained or loose, in one paginated catalog."""
        with self.lock:
            current=self.job['root']==self.manager.db['game_path']
            job=copy.deepcopy(self.job)
            status=copy.deepcopy(self._cak_index)
        if not current:
            return dict(total=0,offset=offset,rows=[],status=status,scan=job)
        result=self.catalog.search(query,offset,category=category,source=source)
        return dict(result,status=status,scan=job,motion_index=self.motion_index.status())

    def game_file_browse(self,folder='',query='',offset=0,category='',source='all',archive=''):
        """Browse the game files or one CAK, without extracting file payloads.

        The optional archive scope keeps an opened CAK in the same file browser.
        Its paths and entry IDs always come from the verified native directory.
        """
        with self.lock:
            current=self.job['root']==self.manager.db['game_path']
            job=copy.deepcopy(self.job)
            status=copy.deepcopy(self._cak_index)
        if not current:
            return dict(folder=folder,query=query,folders=[],total=0,offset=offset,rows=[],status=status,scan=job)
        if archive:
            if not isinstance(archive,str) or len(archive)>1024:
                raise ValueError('Invalid archive path')
            # cak_open calls self.path, enforcing in-root and no-symlink rules.
            # This also allows CAKs stored under the installed mods directory.
            view=self.cak_browser(archive,folder,query,offset,category)
            rows=[]
            for item in view['rows']:
                rows.append({'path':item['name'],'archive':archive,'id':item['id'],
                             'type':item['type'],'bytes':item['expandedSize'],
                             'hash':item.get('hash',''),
                             'extractable':item['extractable'],
                             'compressed':item['compressed'],'source':'cak'})
            return dict(view,rows=rows,status=status,scan=job,inside_archive=True,
                        archive=archive)
        result=self.catalog.browse_directory(folder,query,offset,category=category,source=source)
        return dict(result,status=status,scan=job,inside_archive=False)

    def cak_inventory(self, query='', limit=2000):
        """Read-only archive header inventory: never invent contents or payload offsets.

        Bounded to the already scanned game root. This is a reproducible header
        report, not a decoded file catalog or a writable CAK registry.
        """
        if not isinstance(query, str) or len(query)>256 or type(limit) is not int or not 1<=limit<=2000:
            raise ValueError('Invalid CAK inventory request')
        from engine.cak_registry import inspect_cak
        with self.lock:
            is_current=self.job['root']==self.manager.db['game_path']
            rows=[dict(row) for row in self.rows if row['path'].casefold().endswith('.cak')
                  and query.casefold() in row['path'].casefold()] if is_current else []
        probes=[];errors=[]
        for row in rows[:limit]:
            try:
                p=self.path(row['path']); d=inspect_cak(p)
                probes.append({k:d[k] for k in ('name','bytes','version','raw_flags','archive_type',
                                               'header_encrypted','status','supported_extraction',
                                               'supported_baking','contents_indexed','clip_count')})
                probes[-1]['path']=row['path']
            except (ValueError,OSError) as exc:
                errors.append({'path':row['path'],'error':str(exc)[:300]})
        from collections import Counter
        return {'format':'ringside-forge-cak-inventory-v1',
                'root':self.manager.db['game_path'] if is_current else '',
                'total':len(rows),'listed':len(probes),'limited':len(rows)>limit,
                'statuses':dict(Counter(x['status'] for x in probes)),
                'archives':probes,'errors':errors,
                'extraction_ready':False,'baking_ready':False,
                'note':'These are verified FDIR headers only. Encrypted v9.9 directory entries, '
                       'contained assets, and clip bytes have not been decoded. Game files unchanged.'}

    def cak_probe(self,name):
        from engine.clip_sources import cak_probe
        p=self.path(name)
        if p.suffix.lower()!='.cak':raise ValueError('Choose a CAK archive')
        return dict(cak_probe(p), path=name)

    def path(self,name):
        if not self.manager.db['game_path']:raise ValueError('Connect your game root first')
        root=Path(self.manager.db['game_path']).resolve();p=root/relative(name)
        if not p.resolve().is_relative_to(root) or not p.is_file():raise ValueError('Asset must be inside the connected game root')
        q=p
        while q!=root:
            if q.is_symlink():raise ValueError('Symbolic-link assets are not supported')
            q=q.parent
        if p.suffix.lower() not in CATEGORIES:raise ValueError('Choose a supported game asset')
        return p

    def read(self,name):
        p=self.path(name)
        if p.stat().st_size>512*1024**2:raise ValueError('This asset exceeds the supported 512 MB file size')
        return p.read_bytes(),p.name

    def profile_version(self,row):
        """The active profile's edited copy of a catalog row's game file, or None.

        Workshops open this instead of the game original, so files you edited
        in your profile's BakeMe are what you see. Rows that are themselves
        loose files under BakeMe/ or mods/ are left as they are.
        """
        path=str(row.get('path','')).replace('\\','/').lstrip('/')
        if not path or path.split('/')[0].casefold() in ('bakeme','mods'):return None
        found=self.manager.profile_file(path)
        if found is None:return None
        if found.stat().st_size>512*1024**2:raise ValueError('This profile file exceeds the supported 512 MB file size')
        return found

    def read_row(self,row):
        """Read a catalog row, preferring the active profile's copy.

        Returns (bytes, filename, origin) where origin is 'profile' when the
        profile's BakeMe supplied the file, otherwise 'game' or 'game-cak'.
        """
        if row.get('source')=='loaded':
            # A file inside the CAK loaded with Edit mod (Forge's mod store).
            from engine.cak_native import open_archive,extract_entry
            from engine.cak_baker import find_oodle_codec
            pref=self.manager.source_preference()
            if not pref.get('package') or 'package:'+pref['package'][0]!=row.get('archive'):
                raise ValueError('That mod is no longer the one being edited. Refresh the workshop sources.')
            codec=find_oodle_codec()
            parsed=open_archive(pref['package'][1])
            raw,_=extract_entry(parsed,row['id'],oodle_path=str(codec) if codec else None)
            return raw,row['path'].rsplit('/',1)[-1],'loaded-cak'
        # Your BakeMe edits win, except over the CAK you are editing.
        found=None if row.get('origin')=='editing' else self.profile_version(row)
        if found is not None:return found.read_bytes(),found.name,'profile'
        if row.get('source')=='cak':
            raw,name=self.cak_download_entry(row['archive'],row['id']);return raw,name,'game-cak'
        raw,name=self.read(row['path']);return raw,name,'game'

    def inspect(self,name):
        p=self.path(name)
        with p.open('rb') as f:head=f.read(128)
        result={'path':name,'bytes':p.stat().st_size,'category':CATEGORIES[p.suffix.lower()],
                'identifier':head[4:8].decode('ascii',errors='replace') if p.suffix.lower()=='.jsfb' else None,
                'header_hex':head.hex(' '),'motion_decoded':False,
                'note':'Game motion playback is not available yet. Supported extracted data opens in its workshop.'}
        if p.suffix.lower() in ('.sdb','.tdb') and p.stat().st_size<=16*1024**2:
            from engine.sdb_tdb import parse
            from engine.workspace import safe_json
            try:
                decoded=parse(p.read_bytes(),p.suffix[1:].lower());entries=decoded.pop('entries')
                result['database']=safe_json(dict(decoded,entry_count=len(entries),entries=entries[:200]))
                result['note']='Database preview; first 200 entries shown. Open this file in Asset databases to edit it.'
            except (ValueError,struct.error,UnicodeError) as exc:result['database_error']=str(exc)
        if p.suffix.lower()=='.clips' and p.stat().st_size<=native_clips.MAX_SIZE:
            try:
                contents=self.collection_info(name)
                result['collection']={k:v for k,v in contents.items() if k!='rows'}
                result['collection']['rows']=contents['rows'][:200]
                result['note']='Extracted .clips directory: inspect or export individual raw clips; joint decoding remains unverified.'
            except ValueError as exc:result['collection_error']=str(exc)
        elif p.suffix.lower()=='.clip' and p.stat().st_size<=native_clips.MAX_SIZE:
            try:
                with p.open('rb') as stream:raw=stream.read()
                result['clip']=native_clips.clip_info(raw)
                result['note']='Native .clip header inspected. Open the bone map to decode and preview its skeletal tracks.'
            except ValueError as exc:result['clip_error']=str(exc)
        return result

    def skeleton(self,name):
        if Path(name).name!=name:raise ValueError('Choose a game skeleton')
        b=self._rig_bytes(name)
        import hashlib
        root=struct.unpack_from('<I',b)[0];vt=root-struct.unpack_from('<i',b,root)[0]
        size=struct.unpack_from('<H',b,vt)[0]
        return {'name':name,'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest(),'identifier':b[4:8].decode(),
                'root_offset':root,'root_field_offsets':[struct.unpack_from('<H',b,vt+4+i*2)[0] for i in range((size-4)//2)],
                'note':'Original source preserved. Full bone hierarchy, bind transforms and motion-channel mapping still require validation.'}


def inspect_upload(data, name):
    """Read-only inspection; never interprets undocumented motion values as poses."""
    from pathlib import PurePath
    file=PurePath(str(name).replace('\\','/')).name
    ext=Path(file).suffix.lower()
    if ext not in {'.clip','.clips','.anm','.anms','.cak'}:
        raise ValueError('Choose a .clip, .clips, .anm, .anms or .cak file')
    if not data or len(data)>128*1024**2:
        raise ValueError('Choose a nonempty source under 128 MB')
    h=data[:256]
    result={'name':file,'category':CATEGORIES[ext],'bytes':len(data),
            'hex':h.hex(' '),'magic_ascii':h[:8].decode('ascii','replace'),
            'first_words_le':[int.from_bytes(h[i:i+4],'little') for i in range(0,min(len(h)//4*4,64),4)],
            'is_wwe_motion_playable':False,
            'note':'Header inspection only. Open a supported clip on a matching game skeleton for native playback.'}

    if ext=='.clips':
        try:
            result['collection']=native_clips.collection_info(data)
            result['note']='Native .clips directory indexed: all contained .clip records can be exported unchanged.'
        except ValueError as exc:result['collection_error']=str(exc)
    elif ext=='.clip':
        try:
            result['clip']=native_clips.clip_info(data)
            result['note']='Native .clip header inspected; select its bone map for skeletal playback.'
        except ValueError as exc:result['clip_error']=str(exc)
    return result
