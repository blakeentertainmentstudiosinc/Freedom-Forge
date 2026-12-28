"""User-approved clip exports; originals stay read-only, copies accelerate access."""
import copy
import hashlib
import json
import os
import re
import threading
from pathlib import Path
from . import native_clips

class ClipAccess:
    def __init__(self, assets):
        self.assets=assets
        self.lock=threading.RLock()
        self.state={'phase':'idle','completed':0,'total':0,'errors':[]}
        self.active_root=''
        self.manifest={}
        self._manifest_cache={};self._verified={};self._rows_cache=None;self._coverage_cache=None

    def folder(self, root=None):
        root=root or self.assets.manager.db['game_path']
        key=hashlib.sha256(str(Path(root).resolve()).encode()).hexdigest()[:16]
        return Path(getattr(self.assets.manager,'directory',self.assets.catalog.path.parent))/'clip_library'/key

    def rows(self):
        key=(self.assets.generation,self.assets._cak_index.get('phase'),self.assets._cak_index.get('files'))
        if self._rows_cache and self._rows_cache[0]==key:return self._rows_cache[1]
        rows=[r for r in self.assets.catalog.search('',0,10000000,'Motion','cak')['rows'] if Path(r['path']).suffix.lower() in ('.clip','.clips')]
        self._rows_cache=(key,rows);return rows

    def folders(self):
        current=self.folder();folders=[current]
        for base in self.assets.manager.db.get('legacy_clip_libraries',[]):
            path=Path(base)
            if path.is_dir():folders.extend(p for p in path.iterdir() if p.is_dir())
        return list(dict.fromkeys(folders))

    def _manifest(self,folder):
        path=folder/'manifest.json'
        try:
            stat=path.stat();signature=(stat.st_size,stat.st_mtime_ns)
            with self.lock:
                previous=self._manifest_cache.get(str(path))
                if not previous or previous[0]!=signature:
                    previous=(signature,json.loads(path.read_text()));self._manifest_cache[str(path)]=previous
                return previous[1]
        except (OSError,ValueError):return {}

    def exported(self,row):
        key=row['archive']+'\n'+str(row['id'])
        for folder in self.folders():
            item=self._manifest(folder).get(key)
            if not item or item.get('source')!=row['path']:continue
            try:
                if self.assets.motion_index.signature(row)!=item['signature']:continue
                path=(folder/item['file']).resolve()
                if not path.is_relative_to(folder.resolve()):continue
                stat=path.stat()
                if stat.st_size==item['bytes']:return path,item
            except (OSError,ValueError,KeyError,TypeError):continue
        return None

    def status(self):
        a=self.assets;root=a.manager.db['game_path']
        with self.lock:
            result=copy.deepcopy(self.state)
            if self.active_root and self.active_root!=root:result={'phase':'idle','completed':0,'total':0,'errors':[]}
        ready=bool(root) and a.job['root']==root and a.job['phase']=='ready' and a._cak_index['phase']=='ready'
        rows=self.rows() if ready else []
        preference=a.manager.db.get('clip_export_preferences',{}).get(root,'')
        archive_stamps=[]
        for archive in sorted({r['archive'] for r in rows}):
            try:
                st=a.path(archive).stat();archive_stamps.append((archive,st.st_size,st.st_mtime_ns))
            except OSError:archive_stamps.append((archive,None))
        folder_stamps=[]
        for folder in self.folders():
            try:
                st=(folder/'manifest.json').stat();folder_stamps.append((str(folder),st.st_size,st.st_mtime_ns,folder.stat().st_mtime_ns))
            except OSError:pass
        coverage_key=(a.generation,tuple(archive_stamps),tuple(folder_stamps),a.motion_index.state.get('phase'),a.motion_index.state.get('indexed'),result['phase'])
        if self._coverage_cache and self._coverage_cache[0]==coverage_key:covered=self._coverage_cache[1]
        else:
            exported={ (row['archive'],row['id']) for row in rows if self.exported(row) is not None}
            existing=set()
            if ready and len(exported)<len(rows) and a.motion_index.state['phase']=='ready':
                with a.catalog.connect() as db:
                    matches={(archive,index) for archive,index,total,matched in db.execute("SELECT m.archive,m.entry_id,COUNT(*),SUM(EXISTS(SELECT 1 FROM motion_members l WHERE l.source='loose' AND l.clip_id=m.clip_id)) FROM motion_members m WHERE m.source='cak' GROUP BY m.archive,m.entry_id") if total and matched==total}
                    signatures={(archive,index):signature for archive,index,signature in db.execute("SELECT archive,entry_id,signature FROM motion_sources WHERE source='cak'")}
                for row in rows:
                    key=(row['archive'],row['id'])
                    if key in matches and signatures.get(key)==a.motion_index.signature(row):existing.add(key)
            covered=len(exported|existing);self._coverage_cache=(coverage_key,covered)
        if ready and rows and covered==len(rows) and result['phase']=='idle':
            result.update(phase='ready',completed=covered,total=len(rows),reused=True)
        return dict(result,ready=ready,discovered=len(rows),bytes=sum(r['bytes'] for r in rows),root=root,
                    folder=str(self.folder(root)) if root else '',offer=ready and a.motion_index.state['phase']=='ready' and bool(rows) and covered<len(rows) and not preference and result['phase']=='idle',preference=preference,existing_exports=covered,
                    discovery_errors=copy.deepcopy(a._cak_index.get('errors',[])))

    def decide(self, decision):
        if decision not in ('later','skip','export'):raise ValueError('Invalid clip export choice')
        if decision=='later':return self.status()
        if decision=='export':return self.start()
        m=self.assets.manager
        with m.lock:
            m.db.setdefault('clip_export_preferences',{})[m.db['game_path']]='skip';m.save()
        return self.status()

    def start(self):
        status=self.status()
        if not status['ready']:raise ValueError('Wait for game archives to finish indexing')
        with self.lock:
            if self.state['phase']=='running':return self.status()
            root=status['root'];generation=self.assets.generation;rows=sorted(self.rows(),key=lambda r:(r['bytes'],r['path']));folder=self.folder(root)
            self.active_root=root;self.state={'phase':'running','completed':0,'total':len(rows),'errors':[]}
        def worker():
            manifest={}
            try:
                folder.mkdir(parents=True,exist_ok=True)
                for row in rows:
                    if generation!=self.assets.generation or root!=self.assets.manager.db['game_path']:raise ValueError('Game folder changed; export stopped')
                    try:
                        signature=self.assets.motion_index.signature(row)
                        raw,name=self.assets.cak_download_entry(row['archive'],row['id'])
                        if Path(row['path']).suffix.lower()=='.clips':native_clips.collection_info(raw,include_clip_fields=False)
                        else:native_clips.clip_info(raw)
                        key=row['archive']+'\n'+str(row['id'])
                        stem=re.sub(r'[^A-Za-z0-9_.-]+','_',Path(row['path']).stem)[:70]
                        filename=stem+'_'+hashlib.sha256(key.encode()).hexdigest()[:12]+Path(row['path']).suffix.lower()
                        target=folder/filename;temporary=target.with_suffix(target.suffix+'.tmp')
                        temporary.write_bytes(raw);os.replace(temporary,target)
                        manifest[key]={'file':filename,'signature':signature,'name':name,'source':row['path'],'compressed':row['compressed'], 'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
                    except Exception as exc:
                        with self.lock:self.state['errors'].append({'source':row['path'],'error':str(exc)})
                    with self.lock:self.state['completed']+=1
                if generation!=self.assets.generation or root!=self.assets.manager.db['game_path']:raise ValueError('Game folder changed; export stopped')
                temporary=folder/'manifest.json.tmp';temporary.write_text(json.dumps(manifest,indent=2));os.replace(temporary,folder/'manifest.json')
                with self.lock:self.manifest={};self.state['phase']='ready' if not self.state['errors'] else 'partial'
                m=self.assets.manager
                with m.lock:
                    m.db.setdefault('clip_export_preferences',{})[root]='exported';m.save()
            except Exception as exc:
                with self.lock:self.state['phase']='error';self.state['errors'].append({'error':str(exc)})
        threading.Thread(target=worker,daemon=True).start()
        return self.status()

    def cached(self, archive, index, name):
        row={'source':'cak','archive':archive,'id':index,'path':name,'compressed':False}
        # The manifest records compression so its signature is checked correctly.
        for folder in self.folders():
            item=self._manifest(folder).get(archive+'\n'+str(index))
            if item:row['compressed']=item.get('compressed',False);break
        found=self.exported(row)
        if not found:return None
        path,item=found
        try:
            stat=path.stat();stamp=(stat.st_size,stat.st_mtime_ns,item['sha256']);raw=path.read_bytes()
            with self.lock:
                if self._verified.get(str(path))!=stamp:
                    if hashlib.sha256(raw).hexdigest()!=item['sha256']:return None
                    self._verified[str(path)]=stamp
            return raw,name
        except (OSError,ValueError,KeyError,TypeError):return None
