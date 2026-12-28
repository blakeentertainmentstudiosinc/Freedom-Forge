"""Persistent mod packages, ordered profiles, conflict review, and rollback."""
import copy
import hashlib
import io
import json
import os
import shutil
import stat
import tempfile
import threading
import time
import uuid
from pathlib import Path, PurePosixPath
from zipfile import ZipFile
from engine.workspace import BASE
from engine.export_limits import MAX_EXPORT_BYTES, EXPORT_CHUNK_BYTES, check_export_size


def digest(path):
    if not path.is_file():return None
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()


def relative(name):
    name=str(name).replace('\\','/')
    p=PurePosixPath(name)
    if not name or p.is_absolute() or any(x in ('','..','.') for x in name.split('/')) or ':' in name or '\x00' in name:
        raise ValueError('Unsafe package path: '+name)
    for part in p.parts:
        if part.rstrip(' .')!=part or part.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*[f'COM{i}' for i in range(1,10)],*[f'LPT{i}' for i in range(1,10)]}:
            raise ValueError('Invalid Windows package path: '+name)
    return p.as_posix()


def data_directory():
    explicit=os.environ.get('FREEDOM_FORGE_DATA') or os.environ.get('RINGSIDE_FORGE_DATA')
    if explicit:return Path(explicit)
    destination=BASE/'user_data'
    if not (destination/'manager.json').exists() and os.name=='nt':
        old=Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'AppData/Local')))/'FreedomForge'
        if (old/'manager.json').is_file():
            destination.mkdir(parents=True,exist_ok=True)
            db=json.loads((old/'manager.json').read_text())
            for package in db.get('packages',{}).values():
                folder=Path(package['folder'])
                if not folder.is_absolute():folder=old/folder
                package['folder']=str(folder.resolve())
            db.setdefault('legacy_clip_libraries',[]).append(str(old/'clip_library'))
            (destination/'manager.json').write_text(json.dumps(db,indent=2))
    return destination


class ModManager:
    def __init__(self,directory=None):
        self.directory=Path(directory or data_directory()).resolve()
        self.directory.mkdir(parents=True,exist_ok=True)
        self.lock=threading.RLock();self.db_path=self.directory/'manager.json'
        self.bake_job={'phase':'idle','done':0,'total':0,'progress':0}
        self.db=json.loads(self.db_path.read_text()) if self.db_path.exists() else {
            'version':1,'packages':{},'profiles':{'default':{'name':'Default','enabled':[]}},
            'active':'default','game_path':'','tools':{},'deployment':{}}
        from .original_sources import OriginalSources
        self.original_sources=OriginalSources(self,BASE)
        # Existing installations may have been configured before automatic
        # bakeMe profile detection was introduced. Upgrade that state once,
        # without reselecting Custom after the user changes profiles.
        with self.lock:
            changed=False
            if 'default' not in self.db.setdefault('profiles',{}):
                self.db['profiles']['default']={'name':'Default','enabled':[]}
                changed=True
            existing=Path(self.db.get('game_path') or '')
            if self.db.get('game_path') and existing.is_dir():
                changed=self._discover_bakeme_profile(existing) or changed
            # Older installs copied the game BakeMe into Profiles/ once, and the
            # copy drifted from the real folder. Link those Custom profiles to
            # the BakeMe they were discovered from. The old copy stays on disk.
            for record in self.db['profiles'].values():
                source=record.get('source_bakeme')
                if source and not record.get('bakeme_path'):
                    folder=Path(source)
                    if folder.is_dir() and not folder.is_symlink():
                        record['bakeme_path']=str(folder);changed=True
            if changed:self.save()

    @staticmethod
    def _game_bakeme_folder(game):
        # Windows ignores letter case. Keep discovery consistent in tests and
        # on non-Windows file systems; never follow a linked directory.
        for entry in Path(game).iterdir():
            if entry.name.casefold()=='bakeme' and entry.is_dir() and not entry.is_symlink():
                return entry
        return None

    def _discover_bakeme_profile(self, game, source_directory=None):
        """Use an existing BakeMe folder on this PC as the Custom profile.

        The Custom profile works on that folder directly (no copy), so Forge
        has one BakeMe and cannot lose track of which is current. The folder
        itself is never moved, renamed, swapped or deleted; Forge only writes
        individual files in it. Discovery runs once per game, so later
        Default selections and manual profile changes are never overridden.
        """
        game=Path(game).resolve()
        source=Path(source_directory).expanduser().resolve() if source_directory is not None else self._game_bakeme_folder(game)
        if source is None:return False
        if source_directory is not None and (not source.is_dir() or source.name.casefold()!='bakeme' or source.is_symlink()):
            raise ValueError('Choose an existing folder named bakeMe (not a shortcut).')
        marker=str(game).casefold()
        seen=self.db.setdefault('bakeme_discovery',{})
        # Explicit user selection is allowed even after an earlier Skip.
        if marker in seen and not (source_directory is not None and seen[marker]=='skipped'):
            return False
        profiles=self.db.setdefault('profiles',{})
        profile_id='custom'
        if profile_id in profiles:
            profile_id='custom_'+hashlib.sha256(marker.encode('utf-8')).hexdigest()[:10]
            while profile_id in profiles:profile_id='custom_'+uuid.uuid4().hex[:10]
        directory='Custom_'+profile_id
        if any(child.is_symlink() for child in source.rglob('*')):
            raise ValueError('The BakeMe folder contains a symbolic link; Forge cannot safely use it')
        # Profiles/<dir> still holds this profile's Forge metadata
        # (profile.json, staging state); its files live in the linked BakeMe.
        (BASE/'Profiles'/relative(directory)).mkdir(parents=True,exist_ok=True)
        profiles[profile_id]={'name':'Custom','enabled':[],
                              'directory':directory,'source_bakeme':str(source),
                              'bakeme_path':str(source)}
        seen[marker]=profile_id
        self.db['active']=profile_id
        return True

    def save(self):
        p=self.db_path.with_suffix('.tmp');p.write_text(json.dumps(self.db,indent=2),encoding='utf-8');os.replace(p,self.db_path)

    def status(self):
        with self.lock:
            result=copy.deepcopy(self.db)
            result['forge_root']=str(BASE)
            originals=self.original_sources.manifest()
            result['original_sources']={'files':len(originals['files']),
                'folder':str(self.original_sources.folder() or ''),
                'bakeMe':''}
            linked=self.db['profiles'][relative(self.db['active'])].get('bakeme_path')
            try:
                bakeme_path=str(self.profile_bakeme(create=False));missing=False
            except ValueError:
                bakeme_path=str(linked);missing=True
            result['original_sources']['bakeMe']=bakeme_path
            result['profile_bakeme']={'path':bakeme_path,'linked':bool(linked),'missing':missing}
            root=Path(self.db['game_path']) if self.db.get('game_path') else None
            marker=str(root.resolve()).casefold() if root is not None and root.is_dir() else None
            result['needs_bakeme_prompt']=bool(marker and
                marker not in self.db.get('bakeme_discovery',{}) and
                self._game_bakeme_folder(root) is None)
            try:result['mods_inventory']=self.mods_inventory()
            except OSError:result['mods_inventory']=[]
            result['loaded_pending']=self.pending_loaded_mods()
            result['edit_queue']=self.edit_queue()
            return result

    def set_game(self,path):
        p=Path(path).expanduser().resolve()
        if not p.is_dir() or p==Path(p.anchor):raise ValueError('Choose the existing WWE 2K26 game folder')
        with self.lock:
            if self.db['deployment'] and str(p)!=self.db['game_path']:raise ValueError('Restore the current deployment before changing game folders')
            previous=self.db['game_path']
            old_active=self.db['active']
            self.db['game_path']=str(p)
            # A new game root always starts with a clean, selectable Default
            # unless its existing bakeMe is imported as Custom.
            if str(p)!=previous:self.db['active']='default'
            try:self._discover_bakeme_profile(p)
            except Exception:
                self.db['game_path']=previous
                self.db['active']=old_active
                raise
            self.save()
            return self.status()

    def import_bakeme(self,path):
        """User-selected external bakeMe, copied into an independent Custom profile."""
        with self.lock:
            if not self.db.get('game_path'):raise ValueError('Connect your WWE 2K26 folder first')
            game=Path(self.db['game_path']).resolve()
            changed=self._discover_bakeme_profile(game,source_directory=path)
            if changed:self.save()
            return self.status()

    def skip_bakeme(self):
        """Only skip once per game root; Default stays available and selected."""
        with self.lock:
            if not self.db.get('game_path'):raise ValueError('Connect your WWE 2K26 folder first')
            game=Path(self.db['game_path']).resolve()
            marker=str(game).casefold()
            if marker not in self.db.setdefault('bakeme_discovery',{}):
                self.db['bakeme_discovery'][marker]='skipped'
                self.db['active']='default'
                self.save()
            return self.status()

    def import_zip(self,data,filename):
        if not data:raise ValueError('Empty mod package')
        with ZipFile(io.BytesIO(data)) as z:
            members={}
            folded=set()
            for info in z.infolist():
                if info.is_dir() or info.filename.startswith('__MACOSX/'):continue
                name=relative(info.filename)
                if stat.S_ISLNK(info.external_attr>>16):raise ValueError('Packages cannot contain symbolic links')
                if name.casefold() in folded:raise ValueError('Duplicate package path')
                folded.add(name.casefold())
                members[name]=info
            if len(members)>20000 or sum(i.file_size for i in members.values())>2*1024**3 or any(i.file_size>1024**3 for i in members.values()):raise ValueError('Package exceeds the supported size limits (1 GB per file, 2 GB total)')
            meta=json.loads(z.read(members['forge-mod.json'])) if 'forge-mod.json' in members else {}
            mappings=meta.get('files') or [{'source':n,'target':n} for n in members if n!='forge-mod.json']
            if not isinstance(mappings,list) or not mappings:raise ValueError('Package has no files')
            package_id=uuid.uuid4().hex[:12];folder=self.directory/'packages'/package_id;folder.mkdir(parents=True)
            files=[];seen=set()
            try:
                for mapping in mappings:
                    source,target=relative(mapping['source']),relative(mapping['target'])
                    if target.lower().endswith('.cak'):target='mods/'+Path(target).name
                    if source not in members:raise ValueError('Missing package source '+source)
                    if target.casefold() in seen:raise ValueError('Duplicate target '+target)
                    if Path(target).suffix.lower()=='.exe':raise ValueError('Game executable replacements are not supported by the mod manager')
                    seen.add(target.casefold());local=folder/source;local.parent.mkdir(parents=True,exist_ok=True)
                    with z.open(members[source]) as src,local.open('wb') as dst:shutil.copyfileobj(src,dst)
                    files.append({'source':source,'target':target,'sha256':digest(local),'bytes':local.stat().st_size})
                package={'id':package_id,'name':str(meta.get('name') or Path(filename).stem),'version':str(meta.get('version','1.0')),
                         'requires':meta.get('requires',[]),'files':files,'folder':str(folder)}
                if not isinstance(package['requires'],list) or any(not isinstance(r,str) for r in package['requires']):raise ValueError('Invalid package dependencies')
                with self.lock:self.db['packages'][package_id]=package;self.save()
            except Exception:
                shutil.rmtree(folder,ignore_errors=True);raise
        return package

    def artifact(self,data,target,name):
        target=relative(target);buff=io.BytesIO()
        from zipfile import ZIP_DEFLATED
        with ZipFile(buff,'w',ZIP_DEFLATED) as z:
            z.writestr(target,data);z.writestr('forge-mod.json',json.dumps({'name':name,'files':[{'source':target,'target':target}]}))
        return self.import_zip(buff.getvalue(),name+'.zip')

    def profile(self,name,enabled,profile_id=None):
        if not isinstance(enabled,list) or len(enabled)!=len(set(enabled)) or any(k not in self.db['packages'] for k in enabled):raise ValueError('Invalid profile package list')
        with self.lock:
            profile_id=profile_id or uuid.uuid4().hex[:8]
            if not str(name).strip():raise ValueError('Name this profile')
            prior=self.db['profiles'].get(profile_id,{})
            self.db['profiles'][profile_id]=dict(prior,name=str(name),enabled=enabled)
            self.db['active']=profile_id;self.save()
            self.persist_profile()
        return self.status()

    def active(self,profile_id):
        with self.lock:
            if profile_id not in self.db['profiles']:raise ValueError('Unknown profile')
            old=self.db['active']
            self.db['active']=profile_id
            try:
                if self.db['game_path']:
                    self.bake_all_enabled()
                    self.deploy()
                self.save()
            except Exception:
                self.db['active']=old;self.save();raise
            return self.status()

    def winners(self, sources=False):
        # sources=False (deploy): a baked mod contributes its own overlay CAK plus
        #   any direct-deploy files (.cak/.dll/.dlp/plugins). Loose source files are
        #   never deployed; they live inside the mod's CAK.
        # sources=True (staging/legacy): expose loose source targets directly.
        enabled=self.db['profiles'][self.db['active']]['enabled'];winners={};all_files={}
        overlay={};unbaked=[]
        for package_id in enabled:
            package=self.db['packages'][package_id]
            if package.get('stage_only') and not sources:continue
            for dependency in package['requires']:
                if dependency not in enabled:raise ValueError(package['name']+' requires package '+dependency)
            if sources:
                for file in package['files']:
                    key=file['target'].casefold();item=dict(file,package=package_id,name=package['name'])
                    winners[key]=item;all_files.setdefault(key,[]).append(item)
                continue
            baked=package.get('baked')
            if baked:
                key=baked['target'].casefold()
                winners[key]={'target':baked['target'],'source':'baked/'+baked['cak'],
                              'sha256':baked['sha256'],'package':package_id,'name':package['name']}
                for source_target in baked.get('targets',[]):
                    overlay.setdefault(source_target,[]).append(package['name'])
            elif self._source_package_files(package):
                unbaked.append({'package':package_id,'name':package['name']})
            for file in package['files']:
                target=file['target'].casefold()
                if target.endswith(('.cak','.dll','.dlp')) or target.startswith('plugins/'):
                    item=dict(file,package=package_id,name=package['name'])
                    winners[target]=item;all_files.setdefault(target,[]).append(item)
        loader=self.db.get('loader_package')
        if loader and not sources and not getattr(self,'_restore_loader',False):
            package=self.db['packages'][loader]
            for file in package['files']:winners[file['target'].casefold()]=dict(file,package=loader,name=package['name'])
        conflicts=[{'target':items[-1]['target'],'winner':items[-1]['name'],'packages':[x['name'] for x in items]} for items in all_files.values() if len(items)>1]
        overlay_conflicts=[{'target':target,'packages':names} for target,names in overlay.items() if len(names)>1]
        return winners,conflicts,overlay_conflicts,unbaked

    def target(self,relative_path):
        root=Path(self.db['game_path']).resolve()
        if not self.db['game_path'] or not root.is_dir():raise ValueError('Set your existing game folder first')
        p=root/relative(relative_path)
        if not p.resolve().is_relative_to(root):raise ValueError('Target escapes the game directory')
        check=p
        while check!=root:
            if check.is_symlink():raise ValueError('Deployment target uses a symbolic link')
            check=check.parent
        if p.exists() and not p.is_file():raise ValueError('Target is not a regular file')
        return p

    def plan(self):
        with self.lock:
            winners,conflicts,overlay,unbaked=self.winners();old=self.db['deployment'];actions=[];blocked=[]
            for key in sorted(set(winners)|set(old)):
                item=winners.get(key);prior=old.get(key);name=prior['target'] if prior else item['target'];p=self.target(name);current=digest(p)
                if prior and current!=prior['installed_hash']:blocked.append({'target':name,'reason':'File changed outside Forge; deployment paused','expected':prior['installed_hash'],'current':current})
                if prior and prior.get('backup') and digest(Path(prior['backup']))!=prior.get('backup_hash'):blocked.append({'target':name,'reason':'Original backup is missing or changed'})
                if item:
                    source=Path(self.db['packages'][item['package']]['folder'])/item['source']
                    if digest(source)!=item['sha256']:blocked.append({'target':name,'reason':'Imported package content changed'})
                    action='keep' if prior and current==item['sha256'] else 'install'
                else:action='restore' if prior.get('backup') else 'remove'
                actions.append({'target':name,'action':action,'package':item['name'] if item else None})
            return {'profile':self.db['profiles'][self.db['active']]['name'],'game_path':self.db['game_path'],
                    'actions':actions,'conflicts':conflicts,'blocked':blocked,
                    'overlay':overlay,'unbaked':unbaked,'model':'per-mod'}

    def deploy(self):
        from engine.mod_loader import require_closed_game
        require_closed_game()
        with self.lock:
            plan=self.plan()
            if plan['blocked']:raise ValueError('Deployment blocked: '+plan['blocked'][0]['reason']+' ('+plan['blocked'][0]['target']+')')
            winners,_,_,_=self.winners();old=copy.deepcopy(self.db['deployment']);updated={};changes=[];temps=[]
            rollback=Path(tempfile.mkdtemp(prefix='rollback_',dir=self.directory))
            try:
                for key in sorted(set(winners)|set(old)):
                    item=winners.get(key);prior=old.get(key);name=prior['target'] if prior else item['target'];target=self.target(name)
                    saved=rollback/str(len(changes))
                    if target.exists():shutil.copy2(target,saved)
                    changes.append((target,saved if saved.exists() else None))
                    if item:
                        backup=prior.get('backup') if prior else None
                        if not prior and target.exists():
                            backup=str(self.directory/'backups'/uuid.uuid4().hex);Path(backup).parent.mkdir(exist_ok=True);shutil.copy2(target,backup)
                        source=Path(self.db['packages'][item['package']]['folder'])/item['source']
                        target.parent.mkdir(parents=True,exist_ok=True);temp=target.with_name(target.name+'.forge-tmp-'+uuid.uuid4().hex[:8])
                        temps.append(temp);shutil.copy2(source,temp);os.replace(temp,target)
                        updated[key]={'target':name,'installed_hash':item['sha256'],'package':item['package'],'backup':backup,'backup_hash':digest(Path(backup)) if backup else None}
                    elif prior.get('backup'):
                        shutil.copy2(prior['backup'],target)
                    elif target.exists():target.unlink()
                self.db['deployment']=updated;self.save()
            except Exception:
                for target,saved in reversed(changes):
                    if saved:shutil.copy2(saved,target)
                    elif target.exists():target.unlink()
                self.db['deployment']=old;raise
            finally:
                for temp in temps:
                    if temp.exists():temp.unlink()
                shutil.rmtree(rollback,ignore_errors=True)
            return self.plan()

    def restore_all(self):
        with self.lock:
            active=self.db['active'];profile=self.db['profiles'][active];enabled=profile['enabled'];profile['enabled']=[]
            self._restore_loader=True
            try:result=self.deploy()
            finally:
                self._restore_loader=False
                profile['enabled']=enabled
                self.save()
            return result

    def profile_directory(self):
        # Stable IDs keep renamed profiles in the same folder.
        import re
        ident=relative(self.db['active'])
        name=re.sub(r'[^a-zA-Z0-9 _-]+','_',self.db['profiles'][ident]['name']).strip(' ._') or 'Profile'
        recorded=self.db['profiles'][ident].get('directory')
        if not recorded:
            recorded=name[:64]+'_'+ident
            self.db['profiles'][ident]['directory']=recorded
        folder=BASE/'Profiles'/relative(recorded);folder.mkdir(parents=True,exist_ok=True)
        return folder

    def profile_bakeme_linked(self):
        return bool(self.db['profiles'][relative(self.db['active'])].get('bakeme_path'))

    def profile_bakeme(self,create=True):
        """The ONE place that says where the active profile's BakeMe is.

        A Custom profile discovered on this PC uses that BakeMe folder
        directly; every other profile uses Profiles/<profile>/bakeMe.
        Everything that reads or writes profile files goes through here.
        """
        linked=self.db['profiles'][relative(self.db['active'])].get('bakeme_path')
        if linked:
            folder=Path(linked)
            if folder.is_symlink() or not folder.is_dir():
                raise ValueError('The Custom profile BakeMe folder is missing: '+str(folder)+
                                 '. Restore it, or reconnect it from Mod Profiles.')
            return folder
        folder=self.profile_directory()/'bakeMe'
        if create:folder.mkdir(parents=True,exist_ok=True)
        return folder

    def profile_file(self,native_path):
        """The active profile's copy of a game file, or None if it has none.

        native_path is a game-relative path such as props/x/y.jsfb. Matching
        ignores letter case, as Windows and the game do.
        """
        try:
            name=relative(str(native_path).replace('\\','/').lstrip('/'))
            folder=self.profile_bakeme(create=False)
        except ValueError:
            return None
        if not folder.is_dir():return None
        current=folder
        for part in name.split('/'):
            match=None
            try:
                for entry in current.iterdir():
                    if entry.name.casefold()==part.casefold():match=entry;break
            except OSError:
                return None
            if match is None or match.is_symlink():return None
            current=match
        return current if current.is_file() else None

    def write_profile_file(self,native_path,data):
        """Write one game file into the active profile's BakeMe, atomically.

        Only that file is replaced; folders are created as needed but never
        moved or deleted. An existing file with different letter case is
        replaced in place rather than duplicated.
        """
        if not isinstance(data,(bytes,bytearray)) or not data:raise ValueError('Nothing to save')
        name=relative(str(native_path).replace('\\','/').lstrip('/'))
        with self.lock:
            folder=self.profile_bakeme()
            existing=self.profile_file(name)
            target=existing if existing is not None else folder/name
            inside=[target]+[p for p in target.parents if p.is_relative_to(folder)]
            if any(p.is_symlink() for p in inside):
                raise ValueError('Profile files cannot be written through a symbolic link')
            target.parent.mkdir(parents=True,exist_ok=True)
            temporary=target.with_name('.'+target.name+'.forge-'+uuid.uuid4().hex[:8]+'.tmp')
            try:
                temporary.write_bytes(bytes(data));os.replace(temporary,target)
            finally:
                temporary.unlink(missing_ok=True)
            return {'path':str(target),'native_path':name,'bytes':len(data),
                    'profile':self.db['active'],'profile_name':self.db['profiles'][self.db['active']]['name']}

    def persist_profile(self):
        folder=self.profile_directory()
        temporary=folder/'profile.json.tmp'
        temporary.write_text(json.dumps(dict(self.db['profiles'][self.db['active']],id=self.db['active']),indent=2),encoding='utf-8')
        os.replace(temporary,folder/'profile.json')
        self.save()

    def seed_defaults(self):
        with self.lock:
            return self.original_sources.seed(self.profile_directory(),self.profile_bakeme(),
                copy_files=not self.profile_bakeme_linked())

    def register_original(self,row,raw,game_path,seed=True):
        with self.lock:
            if self.original_sources.register(row,raw,game_path):
                if seed:self.seed_defaults()

    def disabled_mods_root(self):
        # Mods switched off are moved here, out of the game's mods folder, so
        # the game does not load them; switching on moves them back.
        return BASE/'Disabled_Mods'

    def mods_inventory(self):
        if not self.db['game_path']:return []
        root=Path(self.db['game_path'])/'mods'
        tracked=self.db['deployment']
        rows=[]
        hidden=self.hidden_mod_archives()
        if root.is_dir():
            # A hidden mod is the same CAK renamed to .hidden, so the game
            # skips it; it is listed under its .cak name.
            found={}
            for p in sorted(list(root.rglob('*.cak'))+list(root.rglob('*.hidden')),key=lambda x:x.as_posix().casefold()):
                if not p.is_file() or p.is_symlink():continue
                rel=p.relative_to(root).as_posix()
                if p.suffix.casefold()=='.hidden':rel=rel[:-len('.hidden')]+'.cak'
                if rel.casefold() in found and p.suffix.casefold()=='.hidden':continue
                found[rel.casefold()]=p
            for rel_key,p in sorted(found.items()):
                rel=p.relative_to(root).as_posix()
                if p.suffix.casefold()=='.hidden':rel=rel[:-len('.hidden')]+'.cak'
                owner=tracked.get(('mods/'+rel).casefold())
                package=self.db['packages'].get(owner['package']) if owner else None
                rows.append({'path':rel,'bytes':p.stat().st_size,'enabled':True,'managed':bool(owner),
                             'package':owner['package'] if owner else None,
                             'name':(package or {}).get('name') or self.db.get('mod_labels',{}).get(rel.casefold()) or Path(rel).stem,
                             'loaded':bool(package and package.get('loaded')),
                             'hidden':('mods/'+rel).casefold() in hidden or p.suffix.casefold()=='.hidden'})
        off=self.disabled_mods_root()
        if off.is_dir():
            on={r['path'].casefold() for r in rows}
            rows+=[{'path':p.relative_to(off).as_posix(),'bytes':p.stat().st_size,'enabled':False,'managed':False}
                   for p in sorted(off.rglob('*.cak')) if p.is_file() and not p.is_symlink()
                   and p.relative_to(off).as_posix().casefold() not in on]
        return rows

    def hidden_mod_archives(self):
        # Mods the user hid from Forge's source detection ('mods/x.cak', folded).
        return {('mods/'+relative(p)).casefold() for p in self.db.get('hidden_mods',[])}

    def set_mod_hidden(self,path,hidden):
        """Hide or show one mods-folder CAK in Forge's mod detection only.
        The file stays in the mods folder; the game still loads it."""
        rel=relative(path)
        if not rel.lower().endswith('.cak'):raise ValueError('Only CAK mods can be hidden')
        with self.lock:
            listed=[p for p in self.db.setdefault('hidden_mods',[]) if p.casefold()!=rel.casefold()]
            if hidden:listed.append(rel)
            if self.db.get('game_path'):
                self._rename_hidden(Path(self.db['game_path'])/'mods'/rel,hidden)
            self.db['hidden_mods']=listed;self.save()
        return {'path':rel,'hidden':bool(hidden)}

    @staticmethod
    def hidden_path(path):
        path=Path(path);return path.with_name(path.name[:-len(path.suffix)]+'.hidden') if path.suffix.casefold()=='.cak' else path

    def mod_disk_path(self,rel):
        """Where a mods-folder CAK is on disk now: x.cak, or x.hidden when hidden."""
        path=Path(self.db['game_path'])/'mods'/relative(rel)
        if not path.is_file() and self.hidden_path(path).is_file():return self.hidden_path(path)
        return path

    def _rename_hidden(self,path,hidden):
        """Hidden mods are renamed from .cak to .hidden so the game skips
        them; showing renames them back."""
        path=Path(path);other=self.hidden_path(path)
        src,dst=(path,other) if hidden else (other,path)
        if not src.is_file():
            if dst.is_file():return
            raise ValueError('Mod file not found: '+path.name)
        if dst.exists():raise ValueError('Both '+path.name+' and '+other.name+' are in the mods folder. Remove one, then try again.')
        try:os.replace(src,dst)
        except PermissionError:raise ValueError('Close WWE 2K26, then try again: the game is using '+src.name)
        try:self._set_file_hidden(dst,False)
        except ValueError:pass

    @staticmethod
    def _set_file_hidden(path,hidden):
        """Mark a file hidden (or not) in Windows, like Properties > Hidden."""
        if os.name!='nt' or not Path(path).is_file():return False
        import ctypes
        kernel=ctypes.windll.kernel32
        kernel.GetFileAttributesW.restype=ctypes.c_uint32
        attrs=kernel.GetFileAttributesW(str(path))
        if attrs==0xFFFFFFFF:return False
        HIDDEN=0x2
        wanted=(attrs|HIDDEN) if hidden else (attrs&~HIDDEN)
        if wanted==attrs:return True
        if wanted==0:wanted=0x80  # FILE_ATTRIBUTE_NORMAL
        if not kernel.SetFileAttributesW(str(path),wanted):raise ValueError('Windows would not change the hidden setting of '+Path(path).name)
        return True

    def label_mod(self,path,name,package=None):
        """Rename a mod as it is shown in Forge (a loaded mod renames its package)."""
        name=str(name or '').strip()[:80]
        if package:
            with self.lock:
                if package not in self.db['packages']:raise ValueError('Unknown mod')
                if not name:raise ValueError('Enter a name')
                self.db['packages'][package]['name']=name;self.save()
            return {'package':package,'name':name}
        rel=relative(path)
        profile=self.db['profiles'][self.db['active']]
        if (profile.get('bakeme_bake') or {}).get('cak','').casefold()==rel.casefold():
            return self._rename_modpack(rel,name)
        with self.lock:
            owner=self.db['deployment'].get(('mods/'+rel).casefold())
            if owner and owner['package'] in self.db['packages']:
                if not name:raise ValueError('Enter a name')
                self.db['packages'][owner['package']]['name']=name
            else:
                labels=self.db.setdefault('mod_labels',{})
                if name:labels[rel.casefold()]=name
                else:labels.pop(rel.casefold(),None)
            self.save()
        return {'path':rel,'name':name}

    def _rename_modpack(self,rel,name):
        """Renaming the profile's modpack renames its CAK in the mods folder,
        and later bakes keep that name."""
        import re
        from engine.mod_loader import require_closed_game
        clean=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',name).strip(' .')[:80]
        if not clean:raise ValueError('Enter a name')
        require_closed_game()
        with self.lock:
            profile=self.db['profiles'][self.db['active']];bake=profile['bakeme_bake']
            mods=Path(self.db['game_path'])/'mods';old=self.mod_disk_path(rel)
            new=mods/(clean+('.hidden' if old.suffix.casefold()=='.hidden' else '.cak'))
            if not old.is_file():raise ValueError('Your modpack is no longer in the mods folder: '+rel)
            if new.exists() and new.resolve()!=old.resolve():raise ValueError('A mod named '+new.name+' is already in the mods folder.')
            if new.name!=old.name:
                if new.name.casefold()==old.name.casefold():
                    step=old.with_name(old.name+'.forge-rename');os.replace(old,step);os.replace(step,new)
                else:os.replace(old,new)
            logical=clean+'.cak'
            bake['cak']=logical;bake['target']='mods/'+logical
            # Renaming leaves the contents alone. If the file was changed
            # outside Forge, take it as it is now so later bakes replace it.
            bake['sha256']=digest(new);bake['bytes']=new.stat().st_size
            profile['modpack_name']=clean
            self.db.setdefault('mod_labels',{}).pop(rel.casefold(),None)
            self.db['hidden_mods']=[(logical if p.casefold()==rel.casefold() else p) for p in self.db.get('hidden_mods',[])]
            self.save()
        return {'path':logical,'name':clean,'renamed_file':True}

    def load_mod(self,data,filename):
        """Load a ZIP, CAK or native file as a mod: every file is identified
        and mapped to its game path (the source each system reads), stored as a
        Forge mod, and shown with a Rebake button until it is baked in."""
        from engine import import_wizard
        review=import_wizard.inspect(data,filename,None,self)
        result=import_wizard.install(data,filename,review['sha256'],manager=self,
                                     confirm_new_paths=True,confirm_conflicts=True)
        with self.lock:
            package=self.db['packages'][result['package_id']]
            package['loaded']=True;package['profile']=self.db['active']
            package['edit_queue']=self._edit_plan(package)
            # A freshly loaded mod takes the loaded-mod slot.
            self.db['profiles'][self.db['active']]['loaded_mod']='package:'+result['package_id']
            self.save()
        return dict(result,categories=review['categories'],warnings=review['warnings'],
                    edit_queue=[dict(item,package=result['package_id'],mod=package['name']) for item in package['edit_queue']])

    @staticmethod
    def _edit_plan(package):
        """Which workshop edits each file of a loaded mod. JSFB records go to
        their record workshop; other file types have no editing workshop yet."""
        from engine import workshops
        titles={f:t for f,t,_,_ in workshops.ROWS}
        plan=[]
        for file in package.get('files',[]):
            target=file['target']
            if target.casefold().endswith('.cak'):continue
            family=next((f for f in workshops.matching_families(target) if f in titles),None)
            plan.append({'target':target,'family':family,'title':titles.get(family) if family else None,
                         'tool':('tool-record-'+family.lower()) if family else None,'status':'todo' if family else 'none'})
        return plan

    def edit_queue(self):
        """Files of the active profile's loaded mods waiting to be edited."""
        out=[]
        for pid,pkg in self.db['packages'].items():
            if not pkg.get('loaded') or pkg.get('profile',self.db['active'])!=self.db['active']:continue
            for item in pkg.get('edit_queue',[]):
                if item.get('status') in ('todo','open','draft'):out.append(dict(item,package=pid,mod=pkg['name']))
        return out

    def mark_edit(self,target,status,package=None):
        key=str(target or '').replace('\\','/').casefold().lstrip('/')
        with self.lock:
            changed=False
            for pid,pkg in self.db['packages'].items():
                if package and pid!=package:continue
                if pkg.get('profile',self.db['active'])!=self.db['active']:continue
                for item in pkg.get('edit_queue',[]):
                    if item['target'].casefold()==key and item.get('status')!='none':
                        item['status']=status;changed=True
            if changed:self.save()
        return changed

    def loaded_mod_file(self,package_id,target):
        """Bytes of one file of a loaded mod, by its game path."""
        with self.lock:
            pkg=self.db['packages'].get(package_id)
            if not pkg or not pkg.get('loaded'):raise ValueError('Unknown mod')
            for file in pkg.get('files',[]):
                if file['target'].casefold()==str(target).casefold():
                    return (Path(pkg['folder'])/relative(file['source'])).read_bytes(),file['target']
        raise ValueError('That file is not part of this mod')

    def source_preference(self):
        """Where workshops take their sources from, for the active profile.

        The CAK being edited (if any) first, then the profile's modpack,
        then native game files.
        Returns {'editing': 'mods/x.cak' | None, 'package': (id, Path) | None,
        'modpack': 'mods/y.cak' | None}."""
        with self.lock:
            profile=self.db['profiles'][self.db['active']]
            key=profile.get('loaded_mod') or ''
            modpack=(profile.get('bakeme_bake') or {}).get('cak')
            result={'editing':None,'package':None,'modpack':('mods/'+modpack) if modpack else None}
            if key.startswith('file:') and key.casefold().endswith('.cak'):
                result['editing']='mods/'+relative(key[5:])
            elif key.startswith('package:'):
                pid=key[8:];pkg=self.db['packages'].get(pid)
                deployed=[k for k,v in self.db['deployment'].items() if v['package']==pid and k.endswith('.cak')]
                if deployed:result['editing']=self.db['deployment'][deployed[0]]['target']
                elif pkg:
                    caks=[f for f in pkg.get('files',[]) if f['target'].casefold().endswith('.cak')]
                    if caks:result['package']=(pid,Path(pkg['folder'])/relative(caks[0]['source']))
            if result['editing'] and result['modpack'] and result['editing'].casefold()==result['modpack'].casefold():
                result['editing']=None
            return result

    def _mod_reader(self,key):
        """(entries, read) for a mod by its Active mods key. entries is a
        list of {'path','bytes'}; read(path) returns that file's bytes."""
        from engine.cak_native import open_archive,extract_entry
        from engine.cak_baker import find_oodle_codec
        key=str(key or '')
        def from_cak(path):
            parsed=open_archive(path);codec=find_oodle_codec()
            named={e['name'].replace('\\','/'):e for e in parsed['files'] if e.get('nameResolved') and e.get('name')}
            entries=[{'path':n,'bytes':e.get('expandedSize',0)} for n,e in sorted(named.items(),key=lambda x:x[0].casefold())
                     if n.casefold()!='_textures.tdb']
            def read(n):return extract_entry(parsed,named[n]['id'],oodle_path=str(codec) if codec else None)[0]
            return entries,read
        with self.lock:
            if key.startswith('file:'):
                if not self.db.get('game_path'):raise ValueError('Connect the game folder first')
                path=self.mod_disk_path(key[5:])
                if not path.is_file():raise ValueError('That mod is no longer in the mods folder')
                return from_cak(path)
            if key.startswith('package:'):
                pkg=self.db['packages'].get(key[8:])
                if not pkg:raise ValueError('Unknown mod')
                folder=Path(pkg['folder']);files=pkg.get('files',[])
                caks=[f for f in files if f['target'].casefold().endswith('.cak')]
                if caks and len(files)==1:return from_cak(folder/relative(caks[0]['source']))
                plain={f['target']:folder/relative(f['source']) for f in files if not f['target'].casefold().endswith(('.cak','.dll','.dlp'))}
                entries=[{'path':t,'bytes':p.stat().st_size} for t,p in sorted(plain.items(),key=lambda x:x[0].casefold())]
                return entries,lambda n:plain[n].read_bytes()
        raise ValueError('Choose a mod to extract from')

    def mod_files(self,key):
        entries,_=self._mod_reader(key)
        for e in entries:e['in_bakeme']=self.profile_file(e['path']) is not None
        return {'files':entries}

    def extract_to_profile(self,key,paths=None,replace=False):
        """Copy a mod's files (all, or the chosen ones) into the active
        profile's BakeMe, so the next Bake modpack puts them in its modpack."""
        entries,read=self._mod_reader(key)
        known={e['path'] for e in entries}
        chosen=[p for p in (paths if paths is not None else known) if p in known]
        if not chosen:raise ValueError('Choose at least one file')
        written=0;skipped=[]
        for name in sorted(chosen,key=str.casefold):
            if not replace and self.profile_file(name) is not None:skipped.append(name);continue
            self.write_profile_file(name,read(name));written+=1
        return {'written':written,'skipped':skipped}

    def drafts_root(self):
        return self.directory/'Drafts'

    def save_draft(self,native_path,data):
        """Keep a work-in-progress copy in Forge's Drafts folder (per profile),
        outside BakeMe so it is never baked."""
        import re
        if not isinstance(data,(bytes,bytearray)) or not data:raise ValueError('Nothing to save')
        name=relative(str(native_path).replace('\\','/').lstrip('/'))
        profile=self.db['profiles'][self.db['active']].get('name') or 'Profile'
        folder=self.drafts_root()/(re.sub(r'[^a-zA-Z0-9 _-]+','_',profile).strip(' ._') or 'Profile')
        target=folder/name
        target.parent.mkdir(parents=True,exist_ok=True)
        temporary=target.with_name(target.name+'.tmp');temporary.write_bytes(bytes(data));os.replace(temporary,target)
        return {'path':str(target),'native_path':name,'profile_name':profile}

    def set_loaded_mod(self,key):
        """Put one mod in the active profile's loaded-mod slot. key is
        'file:<mods path>' or 'package:<id>'; empty means the profile's own
        modpack, which is the default."""
        key=str(key or '')
        if key and not (key.startswith('file:') or key.startswith('package:')):raise ValueError('Unknown mod')
        if key.startswith('file:'):key='file:'+relative(key[5:])
        with self.lock:
            if key.startswith('package:') and key[8:] not in self.db['packages']:raise ValueError('Unknown mod')
            profile=self.db['profiles'][self.db['active']]
            if key:profile['loaded_mod']=key
            else:profile.pop('loaded_mod',None)
            self.save()
        return {'loaded_mod':key}

    def rebake_mod(self,package_id):
        """Bake one loaded mod again and put it in the game's mods folder."""
        from engine.mod_loader import require_closed_game
        require_closed_game()
        with self.lock:
            if package_id not in self.db['packages']:raise ValueError('Unknown mod')
            if self._source_package_files(self.db['packages'][package_id]):
                self.bake_package(package_id,force=True)
        return self.set_enabled(package_id,True)

    def pending_loaded_mods(self):
        # Loaded mods not yet baked into the mods folder.
        deployed={item['package'] for item in self.db['deployment'].values()}
        modpack=(self.db['profiles'][self.db['active']].get('bakeme_bake') or {}).get('cak')
        return [{'package':pid,'name':pkg['name'],'files':len(pkg.get('files',[])),
                 'in_modpack':bool(modpack and pkg.get('baked_into')==modpack)}
                for pid,pkg in self.db['packages'].items() if pkg.get('loaded') and pid not in deployed
                and pkg.get('profile',self.db['active'])==self.db['active']]

    def _loaded_mod_payloads(self,profile_id):
        """Files of the mods loaded into this profile, for its modpack:
        [(game path, bytes)], plus the package ids used. A loaded CAK is
        unpacked entry by entry; entries without a known name are skipped."""
        from engine.cak_native import open_archive,extract_entry
        from engine.cak_baker import find_oodle_codec
        out=[];used=[];skipped=0;codec=None
        for pid,pkg in sorted(self.db['packages'].items()):
            if not pkg.get('loaded') or pkg.get('profile',profile_id)!=profile_id:continue
            folder=Path(pkg['folder']);used.append(pid)
            for file in pkg.get('files',[]):
                target=file['target'];source=folder/relative(file['source'])
                if target.casefold().endswith('.cak'):
                    if codec is None:codec=find_oodle_codec() or ''
                    parsed=open_archive(source)
                    for entry in parsed['files']:
                        name=entry.get('name') if entry.get('nameResolved') else None
                        if not name:skipped+=1;continue
                        payload,_=extract_entry(parsed,entry['id'],oodle_path=str(codec) if codec else None)
                        out.append((relative(name.replace('\\','/')),payload))
                elif target.casefold().endswith(('.dll','.dlp')) or target.casefold().startswith('plugins/'):
                    continue
                else:
                    out.append((relative(target),source.read_bytes()))
        return out,used,skipped

    def set_mod_file_enabled(self,path,enabled):
        """Switch a CAK in the game's mods folder on or off (moved aside)."""
        if not self.db['game_path']:raise ValueError('Connect the game folder first')
        rel=relative(path)
        if not rel.lower().endswith('.cak'):raise ValueError('Only CAK mods can be switched')
        mods=Path(self.db['game_path'])/'mods';off=self.disabled_mods_root()
        src,dst=(off/rel,mods/rel) if enabled else (mods/rel,off/rel)
        with self.lock:
            if not enabled and ('mods/'+rel).casefold() in self.db['deployment']:
                raise ValueError('This CAK belongs to a Forge mod: switch that mod off instead')
            if not src.is_file():raise ValueError('Mod file not found: '+rel)
            if dst.exists():raise ValueError('A file with that name is already there: '+str(dst))
            dst.parent.mkdir(parents=True,exist_ok=True)
            try:shutil.move(str(src),str(dst))
            except PermissionError:raise ValueError('The mod file is in use: close WWE 2K26 and try again')
        return {'path':rel,'enabled':bool(enabled)}

    def _export_destination(self, filename, source_path=None):
        # Preserve the exact game-relative destination when available.
        filename = relative(Path(filename.replace('\\', '/')).name)
        if source_path is not None:
            path = BASE / 'Exports' / relative(source_path)
        else:
            suffix = Path(filename).suffix.lower()
            kind = ('Projects' if suffix in ('.json', '.propsprofile', '.ffmotion') or 'project' in filename.lower()
                    else 'Archives' if suffix in ('.cak', '.zip')
                    else 'Sources' if suffix in ('.adefs', '.jsfb', '.clips', '.clip') else 'Reports')
            path = BASE / 'Exports' / kind / filename
        root = (BASE / 'Exports').resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.resolve().is_relative_to(root):
            raise ValueError('Export destination must be inside the Forge Exports directory')
        return path

    def save_export(self, data, filename, source_path=None):
        """Save generated bytes (generated native records generally stay small)."""
        import io
        check_export_size(len(data))
        return self.save_export_stream(io.BytesIO(data), len(data), filename, source_path)

    def save_export_file(self, source, filename=None, source_path=None):
        """Copy large existing game files in chunks instead of materializing bytes."""
        source = Path(source)
        size = check_export_size(source.stat().st_size)
        with source.open('rb') as stream:
            return self.save_export_stream(stream, size, filename or source.name, source_path)

    def save_export_stream(self, stream, size, filename, source_path=None):
        """Atomically save at most 10 GiB, with no large memory or manager lock."""
        check_export_size(size)
        path = self._export_destination(filename, source_path)
        tmp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
        digest_new = hashlib.sha256()
        try:
            # Only the short final rename needs the manager lock. A long export
            # must not freeze unrelated workshop/profile requests.
            with tmp.open('xb') as dst:
                left = size
                while left:
                    chunk = stream.read(min(left, EXPORT_CHUNK_BYTES))
                    if not chunk:
                        raise ValueError('Export source ended before its declared size')
                    if len(chunk) > left:
                        raise ValueError('Export stream exceeded its declared size')
                    dst.write(chunk)
                    digest_new.update(chunk)
                    left -= len(chunk)
            with self.lock:
                if path.exists() and digest(path) != digest_new.hexdigest():
                    path = path.with_name(path.stem + '_' + uuid.uuid4().hex[:8] + path.suffix)
                if not path.resolve().is_relative_to((BASE / 'Exports').resolve()):
                    raise ValueError('Export destination changed to an unsafe location')
                os.replace(tmp, path)
                return str(path)
        finally:
            if tmp.exists():
                tmp.unlink()

    def _source_package_files(self, package):
        # Files that replace game sources and therefore must live inside a mod CAK.
        # Loader files (dll/dlp/plugins) and prebuilt .cak targets deploy as-is.
        out=[]
        for file in package['files']:
            target=file['target'].casefold()
            if target.endswith(('.cak','.dll','.dlp')) or target.startswith('plugins/'):
                continue
            out.append(file)
        return out

    def bake_package(self,package_id,force=False):
        # Bake ONE mod into its own overlay CAK containing only that mod's changed
        # files (the loader layers it over the game's own archives). Cached by a
        # content fingerprint so re-baking is skipped unless the mod actually changed.
        import io,re
        from zipfile import ZipFile,ZIP_DEFLATED
        from engine.cak_baker import bake_zip
        with self.lock:
            package=self.db['packages'].get(package_id)
            if not package:raise ValueError('Unknown mod package')
            sources=self._source_package_files(package)
            if not sources:
                package.pop('baked',None);self.save()
                return {'package':package_id,'name':package['name'],'baked':False,'files':0}
            fingerprint=hashlib.sha256()
            for file in sorted(sources,key=lambda x:x['target'].casefold()):
                fingerprint.update(file['target'].casefold().encode());fingerprint.update(bytes.fromhex(file['sha256']))
            fingerprint=fingerprint.hexdigest()
            slug=re.sub(r'[^a-zA-Z0-9]+','_',package['name']).strip('_')[:48] or 'Mod'
            cak_name='Forge_'+slug+'_'+package_id+'.cak'
            folder=Path(package['folder']);baked_dir=folder/'baked';baked_dir.mkdir(exist_ok=True)
            cak_path=baked_dir/cak_name
            prior=package.get('baked')
            if not force and prior and prior.get('fingerprint')==fingerprint and digest(cak_path)==prior.get('sha256'):
                return {'package':package_id,'name':package['name'],'baked':True,'cached':True,
                        'cak':cak_name,'files':len(sources),'bytes':prior.get('bytes',0)}
            buf=io.BytesIO()
            with ZipFile(buf,'w',ZIP_DEFLATED) as z:
                for file in sorted(sources,key=lambda x:x['target'].casefold()):
                    data=(folder/file['source']).read_bytes()
                    if hashlib.sha256(data).hexdigest()!=file['sha256']:
                        raise ValueError('Package content changed: '+file['source'])
                    z.writestr(file['target'],data)
            raw,report=bake_zip(buf.getvalue(),cak_name)
            temporary=cak_path.with_name(cak_name+'.tmp');temporary.write_bytes(raw);os.replace(temporary,cak_path)
            package['baked']={'target':'mods/'+cak_name,'cak':cak_name,'sha256':digest(cak_path),
                              'fingerprint':fingerprint,'files':len(sources),'bytes':cak_path.stat().st_size,
                              'targets':sorted(f['target'].casefold() for f in sources)}
            self.save()
            return dict(report,package=package_id,name=package['name'],baked=True,cached=False,cak=cak_name)

    def bake_all_enabled(self):
        results=[]
        with self.lock:
            for package_id in self.db['profiles'][self.db['active']]['enabled']:
                package=self.db['packages'].get(package_id)
                if package and self._source_package_files(package):
                    results.append(self.bake_package(package_id))
        return results

    def reviewed_install(self, package_id, token=None):
        """Bake to the package cache, preview the active profile, then deploy that exact review."""
        with self.lock:
            package = self.db['packages'].get(package_id)
            if not package:
                raise ValueError('This package is no longer available')
            game = Path(self.db['game_path']) if self.db['game_path'] else None
            if not game or not (game / 'WWE2K26_x64.exe').is_file():
                raise ValueError('Connect the game folder containing WWE2K26_x64.exe, then check again.')
            if not self.db.get('loader_package') and not all((game / path).is_file() for path in ('dinput8.dll', 'plugins/cakehook.dlp')):
                raise ValueError('Open Mod profiles and choose Install game loader, then check again.')
            if self._source_package_files(package):
                self.bake_package(package_id)
            active = self.db['active']
            profile = self.db['profiles'][active]
            previous = list(profile['enabled'])
            ordered = list(previous)
            if package_id not in ordered:
                ordered.append(package_id)
            profile['enabled'] = ordered
            try:
                review = self.plan()
                review['package'] = package['name']
                review['profile_id'] = active
                review['enabled'] = ordered
                review['package_id'] = package_id
                review['target_hashes'] = {action['target']: digest(self.target(action['target'])) for action in review['actions']}
                winners,_,_,_ = self.winners()
                review['source_hashes'] = {target:item['sha256'] for target,item in winners.items()}
                unrelated = [a for a in review['actions'] if a['action'] != 'keep' and winners.get(a['target'].casefold(),{}).get('package') != package_id]
                if unrelated:
                    review['blocked'].append({'reason':'Other profile changes are pending. Review them in Mod profiles first.'})
                if review['conflicts'] or review['overlay']:
                    review['blocked'].append({'reason':'Packages overlap. Review their order and contents in Mod profiles.'})
                if review['unbaked']:
                    review['blocked'].append({'reason':'An existing enabled package needs baking. Open Mod profiles to finish it.'})
                identity = hashlib.sha256(json.dumps(review,sort_keys=True).encode()).hexdigest()
                if token is None:
                    return dict(review,token=identity)
                if token != identity:
                    raise ValueError('The profile or game files changed. Review the installation again.')
                if review['blocked']:
                    raise ValueError(review['blocked'][0]['reason'])
                # deploy performs the closed-game check and rolls back failed file copies.
                self.deploy()
            finally:
                profile['enabled'] = previous
            profile['enabled'] = ordered
            self.persist_profile()
            return {'installed':True,'package':package['name'],'profile':profile['name']}

    def set_enabled(self,package_id,enabled):
        # One-click enable/disable: toggle the package in the active profile, bake
        # it once if needed, and redeploy. Existing bakes are reused, so toggling is
        # fast after the first bake.
        from engine.mod_loader import require_closed_game
        require_closed_game()
        with self.lock:
            if package_id not in self.db['packages']:raise ValueError('Unknown mod package')
            profile=self.db['profiles'][self.db['active']]
            listed=package_id in profile['enabled']
            if enabled and not listed:profile['enabled'].append(package_id)
            elif not enabled and listed:profile['enabled'].remove(package_id)
            if enabled and self._source_package_files(self.db['packages'][package_id]):
                self.bake_package(package_id)
            if self.db['game_path']:self.deploy()
            self.persist_profile()
        return self.status()

    def bake_sources(self):
        with self.lock:
            winners,conflicts,_,_=self.winners(sources=True)
            # Only game payloads belong inside the CAK, never plugins or existing archives.
            winners={k:v for k,v in winners.items() if not k.endswith(('.cak','.dll','.dlp'))}
            profile=self.profile_directory();folder=self.profile_bakeme()
            self.seed_defaults()
            staging_path=profile/'staging.json'
            previous_state=json.loads(staging_path.read_text()) if staging_path.exists() else {'files':{}}
            original_state=json.loads((profile/'originals.json').read_text())['files']
            if self.profile_bakeme_linked():
                return self._stage_linked_bakeme(folder,winners,conflicts,previous_state,staging_path)
            temporary=profile/('bakeMe.tmp-'+uuid.uuid4().hex[:8]);temporary.mkdir()
            try:
                next_state={'files':{}}
                # Rebuild managed overlays from pristine originals, retaining local edits.
                for name,source,sha in self.original_sources.verified_files(original_state):
                    target=temporary/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
                for existing in folder.rglob('*'):
                    if existing.is_symlink():raise ValueError('bakeMe cannot contain symbolic links')
                    if not existing.is_file():continue
                    name=relative(existing.relative_to(folder).as_posix());key=name.casefold()
                    old=previous_state['files'].get(key)
                    original=original_state.get(key)
                    known_hash=old.get('package_sha256',old['sha256']) if old else original['sha256'] if original else None
                    if not old and key in winners and digest(existing)==winners[key]['sha256']:continue
                    if digest(existing)!=known_hash:
                        target=temporary/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(existing,target)
                        if key in winners:
                            item=winners[key]
                            if not old or old.get('package_sha256')!=item['sha256']:
                                raise ValueError('Local bakeMe edit conflicts with an enabled package: '+name)
                            next_state['files'][key]=dict(old,sha256=digest(existing))
                for item in winners.values():
                    key=item['target'].casefold()
                    if key in next_state['files']:continue
                    source=Path(self.db['packages'][item['package']]['folder'])/item['source']
                    if digest(source)!=item['sha256']:raise ValueError('Package content changed')
                    target_name=original_state.get(key,{}).get('path',item['target'])
                    target=temporary/relative(target_name);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
                    next_state['files'][key]={'path':target_name,'sha256':item['sha256'],'package_sha256':item['sha256']}
                count=sum(p.is_file() for p in temporary.rglob('*'))
                previous=profile/'bakeMe.previous'
                if previous.exists():shutil.rmtree(previous)
                if folder.exists():os.replace(folder,previous)
                try:os.replace(temporary,folder)
                except Exception:
                    if previous.exists():os.replace(previous,folder)
                    raise
                if previous.exists():shutil.rmtree(previous)
                from .original_sources import write_atomic
                write_atomic(staging_path,json.dumps(next_state,indent=2).encode())
                self.persist_profile()
            finally:
                if temporary.exists():shutil.rmtree(temporary)
            return {'folder':str(folder),'files':count,'originals':len(self.original_sources.manifest()['files']),'conflicts':conflicts}

    def _stage_linked_bakeme(self,folder,winners,conflicts,previous_state,staging_path):
        """Stage enabled packages into a linked (real, on-PC) BakeMe in place.

        Unlike Forge-owned profile folders, the linked folder is never rebuilt,
        swapped or deleted. Only package files are written, one at a time; a
        file Forge staged earlier is removed again only if it is still exactly
        the package's version. Files the user put there are never overwritten.
        """
        from .original_sources import write_atomic
        next_state={'files':{}};written=0;removed=0
        for item in winners.values():
            key=item['target'].casefold();name=relative(item['target'])
            source=Path(self.db['packages'][item['package']]['folder'])/item['source']
            if digest(source)!=item['sha256']:raise ValueError('Package content changed')
            old=previous_state['files'].get(key)
            existing=self.profile_file(name)
            target=existing if existing is not None else folder/name
            current=digest(target) if existing is not None else None
            if current is not None and current!=item['sha256']:
                staged_by_forge=old is not None and current==old.get('package_sha256')
                if not staged_by_forge:
                    if old is not None and old.get('package_sha256')==item['sha256']:
                        # The user edited Forge's staged copy: keep their edit.
                        next_state['files'][key]=dict(old,sha256=current);continue
                    raise ValueError('Your BakeMe already has '+name+', which an enabled package also provides. '
                                     'Move your file or disable that package, then try again.')
            if current!=item['sha256']:
                target.parent.mkdir(parents=True,exist_ok=True)
                temporary=target.with_name('.'+target.name+'.forge-'+uuid.uuid4().hex[:8]+'.tmp')
                try:shutil.copy2(source,temporary);os.replace(temporary,target)
                finally:temporary.unlink(missing_ok=True)
                written+=1
            next_state['files'][key]={'path':name,'sha256':item['sha256'],'package_sha256':item['sha256']}
        for key,old in previous_state['files'].items():
            if key in next_state['files'] or not old.get('package_sha256'):continue
            existing=self.profile_file(old['path'])
            # Remove only Forge's own, unmodified staged copy of a package file
            # that is no longer enabled; an edited copy stays as the user's file.
            if existing is not None and digest(existing)==old['package_sha256']:
                existing.unlink();removed+=1
        write_atomic(staging_path,json.dumps(next_state,indent=2).encode())
        self.persist_profile()
        count=sum(1 for p in folder.rglob('*') if p.is_file())
        return {'folder':str(folder),'files':count,'linked':True,'written':written,'removed':removed,
                'originals':len(self.original_sources.manifest()['files']),'conflicts':conflicts}

    def bake_manual_edits(self):
        # Preserve the bakeMe hand-edit workflow under the per-mod model: any staged
        # file that differs from its verified original and is NOT owned by an enabled
        # package is a manual edit. Those bake into one overlay CAK so hand-edits
        # still deploy, and remain toggleable like any other mod.
        from engine.cak_baker import bake_zip
        from zipfile import ZipFile,ZIP_DEFLATED
        import io
        with self.lock:
            self.bake_sources()
            profile=self.db['active'];profile_dir=self.profile_directory();folder=self.profile_bakeme()
            original_state=json.loads((profile_dir/'originals.json').read_text())['files']
            source_winners,_,_,_=self.winners(sources=True)
            source_winners={k:v for k,v in source_winners.items() if not k.endswith(('.cak','.dll','.dlp'))}
            edits=[]
            if folder.exists():
                for existing in sorted(folder.rglob('*')):
                    if not existing.is_file() or existing.is_symlink():continue
                    name=relative(existing.relative_to(folder).as_posix());key=name.casefold()
                    if key in source_winners:continue
                    if digest(existing)!=original_state.get(key,{}).get('sha256'):edits.append((name,existing))
            pkg_id='manual_edits_'+profile;pkg_folder=self.directory/'packages'/pkg_id
            enabled=self.db['profiles'][profile]['enabled']
            if not edits:
                if pkg_id in self.db['packages']:
                    self.db['packages'].pop(pkg_id);self.save()
                if pkg_id in enabled:enabled.remove(pkg_id);self.save()
                return None
            baked_dir=pkg_folder/'baked';baked_dir.mkdir(parents=True,exist_ok=True)
            cak_name='Forge_ManualEdits_'+profile+'.cak'
            buf=io.BytesIO()
            with ZipFile(buf,'w',ZIP_DEFLATED) as z:
                for name,path in edits:z.writestr(name,path.read_bytes())
            raw,report=bake_zip(buf.getvalue(),cak_name)
            cak_path=baked_dir/cak_name;cak_path.write_bytes(raw)
            sha=digest(cak_path)
            self.db['packages'][pkg_id]={'id':pkg_id,'name':'Manual bakeMe edits','version':'1.0','requires':[],
                'files':[{'source':'baked/'+cak_name,'target':'mods/'+cak_name,'sha256':sha,'bytes':cak_path.stat().st_size}],
                'folder':str(pkg_folder),
                'baked':{'target':'mods/'+cak_name,'cak':cak_name,'sha256':sha,'fingerprint':'manual',
                         'files':len(edits),'bytes':cak_path.stat().st_size,'targets':[]}}
            if pkg_id not in enabled:enabled.append(pkg_id)
            self.save()
            return {'package':pkg_id,'name':'Manual bakeMe edits','baked':True,'cached':False,
                    'cak':cak_name,'files':len(edits),'bytes':cak_path.stat().st_size}

    def bake_bakeme(self, backup=False, expected_profile=None):
        """Bake only the active profile's BakeMe folder into a CAK under game/mods.

        The profile's BakeMe comes from profile_bakeme(): for the Custom
        profile that is the real BakeMe folder found on this PC.
        This standalone bake does not seed/inspect game originals, read enabled
        packages, require a loader, or deploy/replace any game files. Oodle
        payloads are round-trip verified before the archive is installed.
        """
        import io,re
        from zipfile import ZipFile,ZIP_DEFLATED
        from engine.cak_baker import bake_zip,MAX_ARCHIVE_BYTES,MAX_FILES,MAX_FILE_BYTES,EMPTY_TDB,find_oodle_codec
        from engine.cak_native import open_archive,extract_entry
        from engine.mod_loader import require_closed_game
        require_closed_game()
        with self.lock:
            profile_id=self.db['active'];profile=self.db['profiles'][profile_id]
            if expected_profile is not None and expected_profile!=profile_id:
                raise ValueError('The active profile changed. Please confirm the bake again.')
            source=self.profile_bakeme(create=False)
            loaded_files,loaded_ids,loaded_skipped=self._loaded_mod_payloads(profile_id)
            if (not source.is_dir() or source.is_symlink()) and not loaded_files:
                raise ValueError('The active profile has no BakeMe folder. Add files to its BakeMe folder, then bake again.')
            game_value=self.db.get('game_path')
            if not game_value:raise ValueError('Connect the game folder to choose its mods folder.')
            game=Path(game_value).resolve()
            if not game.is_dir():raise ValueError('The connected game folder is unavailable.')
            mods=game/'mods'
            if mods.is_symlink():raise ValueError('The game mods folder cannot be a symbolic link.')
            files=[];directories=[];total_bytes=0
            self.bake_job={'phase':'scanning','done':0,'total':0,'progress':0,'message':'Scanning active profile BakeMe'}
            bakeme_paths=sorted(source.rglob('*'),key=lambda p:p.as_posix().casefold()) if source.is_dir() and not source.is_symlink() else []
            for path in bakeme_paths:
                if path.is_symlink():raise ValueError('BakeMe cannot contain symbolic links: '+str(path.relative_to(source)))
                relative_name=relative(path.relative_to(source).as_posix())
                if path.is_dir():
                    directories.append(relative_name)
                    continue
                if not path.is_file():continue
                size=path.stat().st_size
                if size>MAX_FILE_BYTES or total_bytes+size>MAX_ARCHIVE_BYTES or len(files)>=MAX_FILES:
                    raise ValueError('BakeMe exceeds safe bake limits (20,000 files, 1 GB per file, 2 GB total).')
                files.append((relative_name,path,size));total_bytes+=size
                self.bake_job={'phase':'scanning','done':len(files),'total':0,'progress':0,'message':'Scanning BakeMe files'}
            # Loaded mods go in too; a BakeMe file of the same path wins.
            taken={name.casefold() for name,_,_ in files}
            for name,payload in loaded_files:
                if name.casefold() in taken:continue
                if len(payload)>MAX_FILE_BYTES or total_bytes+len(payload)>MAX_ARCHIVE_BYTES or len(files)>=MAX_FILES:
                    raise ValueError('BakeMe and loaded mods exceed safe bake limits (20,000 files, 1 GB per file, 2 GB total).')
                taken.add(name.casefold());files.append((name,payload,len(payload)));total_bytes+=len(payload)
                parent=name.rsplit('/',1)[0] if '/' in name else ''
                while parent and parent not in directories:
                    directories.append(parent);parent=parent.rsplit('/',1)[0] if '/' in parent else ''
            if not files:raise ValueError('The active profile BakeMe folder is empty; add files before baking.')
            self.bake_job={'phase':'packaging','done':0,'total':len(files),'progress':0,'message':'Packaging only active profile BakeMe files'}
            buffer=io.BytesIO()
            with ZipFile(buffer,'w',ZIP_DEFLATED) as archive:
                for name in directories:
                    archive.writestr(name+'/',b'')
                for index,(name,path,_) in enumerate(files,1):
                    if isinstance(path,bytes):archive.writestr(name,path)
                    else:archive.write(path,name)
                    self.bake_job={'phase':'packaging','done':index,'total':len(files),'progress':min(35, int(index*35/len(files))),'message':'Packaging BakeMe files','current':name}
            from datetime import datetime
            safe_name=re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(profile.get('name') or 'Profile')).strip(' .')[:80] or 'Profile'
            stem=safe_name+'-Modpack-'+datetime.now().strftime('%Y-%m-%d')
            # A modpack renamed in Forge keeps its name on every bake.
            chosen=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',str(profile.get('modpack_name') or '')).strip(' .')[:80]
            if chosen:stem=chosen
            filename=stem+'.cak'
            profile_bake=profile.get('bakeme_bake') or {}
            changed_outside_backup=None
            prior=profile_bake.get('cak')
            prior_path=None
            reusable=False
            prior_hidden=False
            if prior and Path(prior).name==prior and profile_bake.get('target')=='mods/'+prior:
                prior_path=mods/prior
                if not prior_path.exists() and self.hidden_path(prior_path).is_file():
                    prior_path=self.hidden_path(prior_path);prior_hidden=True
                if prior_path.exists() and (prior_path.is_symlink() or not prior_path.is_file()):
                    raise ValueError('The previous Forge modpack is not a normal file. Move it before baking again: '+str(prior_path))
                if prior_path.is_file() and digest(prior_path)!=profile_bake.get('sha256'):
                    # Changed outside Forge: keep a verified copy in Backups,
                    # then bake over it as usual.
                    current=digest(prior_path)
                    safe_dir=BASE/'Backups'/'Previous Modpacks'/('changed-outside-forge-'+uuid.uuid4().hex[:10])
                    safe_dir.mkdir(parents=True)
                    safe_copy=safe_dir/prior_path.name
                    shutil.copy2(prior_path,safe_copy)
                    if digest(safe_copy)!=current:raise ValueError('Could not back up the changed modpack; nothing was replaced.')
                    self._set_file_hidden(safe_copy,False)
                    profile_bake=dict(profile_bake,sha256=current)
                    changed_outside_backup=str(safe_copy)
                if prior==filename and prior_path.is_file():
                    reusable=True
            mods.mkdir(parents=True,exist_ok=True)
            if mods.is_symlink() or not mods.resolve().is_relative_to(game):
                raise ValueError('The game mods folder must be a normal folder inside the connected game folder.')
            candidate=mods/filename;counter=2
            while candidate.exists() and not reusable:
                filename=stem+'-'+str(counter)+'.cak';candidate=mods/filename;counter+=1
            if candidate.is_symlink() or candidate.exists() and not candidate.is_file():
                raise ValueError('The selected CAK output path is not a regular file.')
            self.bake_job={'phase':'encoding','done':0,'total':len(files)+1,'progress':35,'message':'Building CAK directory and encoding file payloads'}
            def progress(_phase,done,total,current=''):
                self.bake_job={'phase':'encoding','done':done,'total':total,
                               'progress':35+int(55*done/max(1,total)),
                               'message':'Encoding BakeMe payloads',
                               'current':current}
            raw,report=bake_zip(buffer.getvalue(),filename,progress=progress,use_oodle=True,add_texture_db=True,force_oodle=True)
            self.bake_job={'phase':'validating','done':0,'total':len(files),'progress':90,'message':'Validating CAK directory and Oodle payloads'}
            temporary_dir=mods/('.forge-bake-'+uuid.uuid4().hex[:10]);temporary_dir.mkdir()
            temporary=temporary_dir/filename
            # The CAK stores known names in the game's own casing (for example
            # animsystem/... becomes AnimSystem/...), so compare ignoring case.
            expected={name.casefold():path for name,path,_ in files}
            if '_textures.tdb' not in expected:expected['_textures.tdb']=EMPTY_TDB
            backup_path=None
            try:
                temporary.write_bytes(raw)
                parsed=open_archive(temporary)
                if parsed['fileCount']!=len(expected):raise ValueError('Baked CAK entry count does not match its BakeMe input.')
                codec=find_oodle_codec()
                for index,entry in enumerate(parsed['files'],1):
                    name=entry.get('name') if entry.get('nameResolved') else None
                    if not name or name.casefold() not in expected:raise ValueError('Baked CAK contains an unresolved or unexpected entry; output was not installed.')
                    payload,_=extract_entry(parsed,entry['id'],oodle_path=str(codec) if codec else None)
                    source=expected[name.casefold()]
                    expected_payload=source.read_bytes() if isinstance(source,Path) else source
                    if isinstance(expected_payload,str):expected_payload=expected_payload.encode()
                    if payload!=expected_payload:raise ValueError('Baked CAK payload validation failed for '+name+'; output was not installed.')
                    self.bake_job={'phase':'validating','done':index,'total':len(expected),'progress':90+int(8*index/max(1,len(expected))),'message':'Validating CAK payload','current':name}
                self.bake_job={'phase':'writing','done':0,'total':0,'progress':99,'message':'Writing modpack to the mods folder'}
                backup_root=BASE/'Backups'
                if backup and prior_path and prior_path.is_file():
                    if backup_root.is_symlink():raise ValueError('The Freedom Forge Backups folder cannot be a symbolic link.')
                    backup_root.mkdir(parents=True,exist_ok=True)
                    if digest(prior_path)!=profile_bake.get('sha256'):
                        raise ValueError('The previous Forge modpack changed during baking; it was not replaced.')
                    previous_root=backup_root/'Previous Modpacks'
                    if previous_root.is_symlink():raise ValueError('The previous modpack backup folder cannot be a symbolic link.')
                    previous_dir=previous_root/uuid.uuid4().hex
                    previous_dir.mkdir(parents=True)
                    backup_path=previous_dir/prior_path.name
                    shutil.copy2(prior_path,backup_path)
                    if digest(backup_path)!=profile_bake.get('sha256'):
                        raise ValueError('Could not verify the previous modpack backup; it was not replaced.')
                os.replace(temporary,candidate)
                if prior_path and prior_path.is_file() and prior_path!=candidate:
                    if digest(prior_path)!=profile_bake.get('sha256'):
                        raise ValueError('The previous modpack changed during installation and remains in mods: '+str(prior_path))
                    prior_path.unlink()
            finally:
                if temporary_dir.exists():shutil.rmtree(temporary_dir,ignore_errors=True)
            item={'cak':filename,'target':'mods/'+filename,'sha256':digest(candidate),
                  'files':len(files),'source_bytes':total_bytes,'bytes':candidate.stat().st_size}
            if prior_hidden or filename.casefold() in {p.casefold() for p in self.db.get('hidden_mods',[])}:
                # The modpack was hidden: keep the new one hidden too.
                hidden_file=self.hidden_path(candidate)
                if hidden_file.exists():hidden_file.unlink()
                os.replace(candidate,hidden_file);candidate=hidden_file
                self.db['hidden_mods']=[p for p in self.db.get('hidden_mods',[]) if p.casefold()!=filename.casefold()]+[filename]
            profile['bakeme_bake']=item
            for pid in loaded_ids:self.db['packages'][pid]['baked_into']=filename
            self.save()
            self.bake_job={'phase':'complete','done':len(files),'total':len(files),'progress':100,
                           'message':f'BakeMe CAK complete · {len(files)} files · {candidate.stat().st_size:,} bytes · {candidate}',
                           'cak':filename,'path':str(candidate),'completed_at':time.time()}
            return dict(report,baked=True,cak=filename,path=str(candidate),target=item['target'],
                        files=len(files),source_bytes=total_bytes,bytes=candidate.stat().st_size,
                        output=str(candidate),compression='Oodle',backup=str(backup_path) if backup_path else changed_outside_backup,
                        loaded_mods=len(loaded_ids),loaded_files=len(loaded_files),loaded_skipped=loaded_skipped)

    def bake_profile(self):
        # Per-mod baking: each enabled source package bakes into its own overlay CAK
        # (cached by content). No monolithic archive and no re-copy of game originals,
        # so bakes are fast and stay small. Then deploy the enabled set.
        from engine.mod_loader import require_closed_game
        require_closed_game()
        with self.lock:
            enabled=self.db['profiles'][self.db['active']]['enabled']
            results=self.bake_all_enabled() if enabled else []
            manual=self.bake_manual_edits()
            if manual:results=results+[manual]
            if not enabled and not manual:raise ValueError('Enable at least one mod before baking')
            deployment=self.deploy()
            archives=[{'package':r['package'],'name':r['name'],'cak':r.get('cak'),
                       'bytes':r.get('bytes',0),'files':r.get('files',0),'cached':r.get('cached',False)}
                      for r in results if r.get('baked')]
            return {'model':'per-mod','baked':len(archives),'archives':archives,
                    'deployment':deployment,'game_load_tested':False}
