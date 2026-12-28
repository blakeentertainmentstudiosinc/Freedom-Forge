"""Read-only indexed libraries for installed or extracted assets from other games.

Every library owns its location/header metadata. A shared bounded RAM cache is
used for requested motion payloads; the source game is never a deployment target.
"""
import hashlib
import json
import os
import threading
import struct
import time
from pathlib import Path
from types import SimpleNamespace
from .game_assets import GameAssets
from . import native_clips
from .clip_motion import decode_clip,optional_playback
from .skel_native import parse_skeleton
from .motion_catalog import read_reference

class SourceLibraries:
    def __init__(self,directory,shared_motion_cache=None):
        self.directory=Path(directory)/'source_libraries';self.registry=self.directory/'libraries.json'
        self.lock=threading.RLock();self.assets={};self.shared_motion_cache=shared_motion_cache
        self.rows=json.loads(self.registry.read_text()) if self.registry.is_file() else []
        if not isinstance(self.rows,list) or len(self.rows)>16:raise ValueError('Invalid source-library registry')
    def _save(self):
        self.directory.mkdir(parents=True,exist_ok=True);tmp=self.registry.with_suffix('.tmp');tmp.write_text(json.dumps(self.rows,indent=2));os.replace(tmp,self.registry)
    def add(self,path,title):
        root=Path(path).expanduser().resolve()
        if not root.is_dir() or root==Path(root.anchor):raise ValueError('Choose an existing game or extracted-assets folder')
        if not isinstance(title,str) or not title.strip() or len(title)>100:raise ValueError('Name this source library')
        ident=hashlib.sha256(os.path.normcase(str(root)).encode()).hexdigest()[:20]
        with self.lock:
            row=next((r for r in self.rows if r['id']==ident),None)
            if row:row['title']=title.strip()
            else:
                if len(self.rows)>=16:raise ValueError('Up to 16 source libraries are supported')
                self.rows.append(dict(id=ident,title=title.strip(),root=str(root)))
            self._save();asset=self.open(ident);asset.scan()
        return self.status()
    def open(self,ident):
        with self.lock:
            row=next((r for r in self.rows if r['id']==ident),None)
            if row is None:raise ValueError('Choose a registered source library')
            if not Path(row['root']).is_dir():raise ValueError('Source folder is unavailable; reconnect its drive')
            if ident not in self.assets:
                m=SimpleNamespace(directory=self.directory/ident,db={'game_path':row['root'],'active':'reference'},lock=threading.RLock(),save=lambda:None)
                self.assets[ident]=GameAssets(m)
                # Reference discovery reads directories only. Destination startup
                # prefetching is not appropriate for a donor installation.
                self.assets[ident].prefetch.start=lambda: {'phase':'disabled','reason':'read-only source library'}
                if self.shared_motion_cache:self.assets[ident].motion_payloads=self.shared_motion_cache
            return self.assets[ident]
    def status(self):
        result=[]
        with self.lock:
            for row in self.rows:
                a=self.assets.get(row['id'])
                result.append(dict(row,scan=dict(a.job) if a else {'phase':'idle'},archives=dict(a._cak_index) if a else {'phase':'idle'},read_only=True))
        return dict(rows=result)
    def scan(self,ident):return self.open(ident).scan()
    def browse(self,ident,query='',offset=0,category=''):
        a=self.open(ident)
        if a.job['phase']=='empty':a.scan()
        result=a.catalog.search(query,offset,100,category)
        return dict(result,scan=dict(a.job),archives=dict(a._cak_index),library=ident)
    def _selection(self,ident,selection):
        if not isinstance(selection,dict):raise ValueError('Choose a cataloged source file')
        a=self.open(ident);path=selection.get('path');origin=selection.get('source')
        if origin=='cak':
            row=a.catalog.archive_entry(selection.get('archive'),selection.get('id'),a.manager.db['game_path'])
            if not row or row['path']!=path:raise ValueError('The source selection changed; refresh the catalog')
            before=a.path(selection['archive']).stat()
            signature=(before.st_size,before.st_mtime_ns)
            if signature!=(row['archive_size'],row['archive_mtime']):
                raise ValueError('The source archive changed; rescan this library before selecting a member')
            raw,name=a.cak_download_entry(selection['archive'],selection['id'])
            after=a.path(selection['archive']).stat()
            if (after.st_size,after.st_mtime_ns)!=signature:
                raise ValueError('The source archive changed while loading; rescan this library')
        elif origin=='loose':
            rows=a.catalog.search(path,0,100,source='loose')['rows']
            if not any(r['path']==path for r in rows):raise ValueError('This file is not in the source catalog')
            before=a.path(path).stat();raw,name=a.read(path);after=a.path(path).stat()
            if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
                raise ValueError('The source file changed while loading; retry this file')
        else:raise ValueError('Unknown source origin')
        return a,raw,name
    def read(self,ident,selection,member=None):
        a,raw,name=self._selection(ident,selection)
        if member is not None:
            if not name.lower().endswith('.clips'):raise ValueError('Choose a native clip collection')
            raw=native_clips.extract_clip(raw,member);name=Path(name).stem+'_'+str(member)+'.clip'
        return raw,name
    def inspect(self,ident,selection,member=None,fallback_rig=None):
        a,raw,name=self._selection(ident,selection);suffix=Path(name).suffix.lower()
        if suffix=='.clips' and member is None:
            return dict(kind='collection',name=name,collection=native_clips.collection_info(raw,include_clip_fields=False))
        if suffix=='.clips':raw=native_clips.extract_clip(raw,member);suffix='.clip'
        if suffix!='.clip':return dict(kind='file',name=name,bytes=len(raw),conversion='Use its typed record/model importer to validate format compatibility')
        try:decoded=decode_clip(raw)
        except (ValueError,OverflowError,struct.error) as exc:
            return dict(kind='clip',name=name,compatible_layout=False,native_playback=None,note='Native motion layout is not compatible with the current decoder: '+str(exc)+'. Lossless original export remains available.')
        rig=None;rig_source=''
        try:rig=parse_skeleton(a._rig_bytes('skel_male_std.jsfb'));rig_source='source-game'
        except (OSError,ValueError):
            if fallback_rig:rig=fallback_rig;rig_source='destination-game'
        playback=optional_playback(raw,rig) if rig else None
        return dict(kind='clip',name=name,info=native_clips.clip_info(raw),native_playback=playback,
                    rig_source=rig_source,compatible_layout=True,
                    note='The clip layout is decoded; target skeleton/rig compatibility is reported separately.')
    def reference(self,ident,reference):
        a=self.open(ident)
        if a.job['phase']=='empty':a.scan()
        deadline=time.monotonic()+20
        while a.job['phase']=='scanning' and time.monotonic()<deadline:time.sleep(.05)
        return read_reference(a,reference)
