"""Profile-owned authored drafts, stored atomically without duplicating blobs.

These are editable project snapshots, never a cache of browsed CAK/clip data.
The source baseline is retained so validation and undo semantics survive restart.
"""
import hashlib
import json
import os
from pathlib import Path
from .custom_content import CustomContent
from .mod_manager import relative

MAX_BLOB=256*1024*1024
class ContentStore:
    def __init__(self,profile):
        self.folder=Path(profile)/'CustomContent';self.manifest=self.folder/'draft.json'
    def _put(self,raw):
        if len(raw)>MAX_BLOB:raise ValueError('Custom project component exceeds 256 MiB')
        key=hashlib.sha256(raw).hexdigest();dest=self.folder/'blobs'/key
        dest.parent.mkdir(parents=True,exist_ok=True)
        if not dest.is_file():
            temp=dest.with_suffix('.tmp');temp.write_bytes(raw);os.replace(temp,dest)
        return key
    def _get(self,key):
        if not isinstance(key,str) or len(key)!=64 or any(c not in '0123456789abcdef' for c in key):raise ValueError('Invalid project blob identity')
        p=self.folder/'blobs'/key
        if p.is_symlink() or p.stat().st_size>MAX_BLOB:raise ValueError('Invalid project component')
        raw=p.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=key:raise ValueError('Saved content project component failed verification')
        return raw
    def save(self,session):
        if self.folder.is_symlink():raise ValueError('Project folder cannot be a symbolic link')
        rows=[]
        for origin,workspaces in [('destination',session.sources),('donor',session.donors)]:
            for family,w in workspaces.items():
                raw=w.original_bytes if family=='CAM' else w.original
                root=w.entries if family=='SDB' else w.root
                rows.append(dict(origin=origin,family=family,name=w.source_name if family=='CAM' else w.name,
                    target=session.targets.get(family) if origin=='destination' else None,
                    baseline=self._put(raw),root=self._put(json.dumps(root,ensure_ascii=False,separators=(',',':')).encode())))
        assets=[dict(target=target,blob=self._put(raw)) for target,raw in session.asset_files.items()]
        data=dict(format='forge-content-draft-v1',revision=session.revision,rows=rows,assets=assets)
        self.folder.mkdir(parents=True,exist_ok=True);temp=self.manifest.with_suffix('.tmp');temp.write_text(json.dumps(data,indent=2));os.replace(temp,self.manifest)
        # Keep only data referenced by this complete, committed draft. Old
        # authored versions remain in the session undo stack while it is open.
        live={r[k] for r in rows for k in ('baseline','root')}|{a['blob'] for a in assets}
        for path in (self.folder/'blobs').glob('*'):
            if path.is_file() and path.name not in live:path.unlink()
        session.saved_revision=session.revision;session.save_error=''
    def load(self):
        candidate=CustomContent()
        if self.manifest.exists():
            if self.manifest.stat().st_size>2*1024*1024:raise ValueError('Content draft manifest is too large')
            data=json.loads(self.manifest.read_text())
            if data.get('format')!='forge-content-draft-v1' or len(data.get('rows',[]))>256 or len(data.get('assets',[]))>20000:raise ValueError('Unsupported content project')
            seen=set()
            for row in data['rows']:
                key=(row['origin'],row['family'])
                if key in seen:raise ValueError('Duplicate saved source family')
                seen.add(key);raw=self._get(row['baseline']);root=json.loads(self._get(row['root']))
                if row['origin']=='destination':
                    candidate.load(row['family'],raw,row['name'],relative(row['target']))
                    # Encoding must pass before any restored project is exposed.
                    candidate.encode(row['family'],root)
                    if row['family']=='SDB':candidate.sources[row['family']].entries=root
                    else:candidate.sources[row['family']].root=root
                elif row['origin']=='donor':candidate.load_donor(row['family'],raw,row['name'])
                else:raise ValueError('Unknown saved content source origin')
            for asset in data['assets']:candidate.asset_files[relative(asset['target'])]=self._get(asset['blob'])
            candidate.revision=max(candidate.revision,int(data.get('revision',0)));candidate.saved_revision=candidate.revision
        candidate.on_change=self.save
        return candidate
