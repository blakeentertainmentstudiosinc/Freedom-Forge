"""Load game JSFB and main ADEF from installed CAKs; then catalog clip locations."""
import threading
import time
from pathlib import Path
from engine.workspace import BASE, Workspace
from engine.install_detection import discover

class Startup:
    def __init__(self,manager,assets,animations,state,lock):
        self.manager=manager;self.assets=assets;self.animations=animations;self.state=state;self.lock=lock
        self.discovery={'phase':'pending','selected':manager.db.get('game_path',''),
                        'candidates':[],'message':'Checking for WWE 2K26 installations.'}
        self.initial_game_path=manager.db.get('game_path','')
        self.job={'phase':'loading','messages':[]}
        self.cam_generation=None
        self.manual_cam=False;self.manual_animations=False;self.assets.on_workshop_sources_ready=self._after_sources_ready;self.animations_requested=False;self.source_loading=False;self.animations.on_ready=self._after_animations_ready
        self.sources={'cam':None,'animations':None}
        self.cam_loading=False;self.assets.on_cam_source_available=self._cam_source_available
    def status(self):
        with self.lock:return dict(self.job,installation=self.discovery,sources=dict(self.sources))
    def start(self,index_animations=True):
        self.index_animations=index_animations
        self.animations_requested=bool(index_animations)
        def worker():
            try:
                # Process and Steam-library discovery can take several seconds
                # on Windows. Keep it off the path that starts the desktop UI.
                discovery=discover(self.initial_game_path)
                with self.lock:self.discovery=discovery
                if discovery['selected'] and not self.manager.db['deployment'] and \
                   self.manager.db.get('game_path','')==self.initial_game_path:
                    self.manager.set_game(discovery['selected'])
                self.load_codec(required=False)
                # The bundled CAM is already usable; background discovery must not block the UI.
                with self.lock:self.job['phase']='ready'
                if self.manager.db['game_path'] and Path(self.manager.db['game_path']).is_dir():
                    self.assets.scan()
                with self.lock:self.job['phase']='ready'
            except Exception as e:
                with self.lock:self.job.update(phase='error',error=str(e))
        threading.Thread(target=worker,daemon=True).start()
    def _cam_source_available(self,generation):
        # CAM publication is independent from ADEF and whole-archive indexing.
        with self.lock:
            if self.cam_loading or self.manual_cam or self.cam_generation==generation:return
            self.cam_loading=True
        def load_cam():
            try:self._load_cak_cam(generation,provisional=True)
            finally:
                with self.lock:self.cam_loading=False
        threading.Thread(target=load_cam,daemon=True,name='ForgeEarlyMoveLibrary').start()

    def _after_sources_ready(self,generation):
        self._after_cak_index(generation)

    def _after_animations_ready(self):
        # The installed CAM and main ADEF are loaded before associating motion
        # reference strings with the preexisting CAK directory catalog.
        with self.animations.lock:
            refs=[rec.get('clip',{}).get('clip_name') for rec in self.animations.records.values()
                  if rec['kind']=='state']
        self.assets.clip_locations.start(refs)

    def request_animations(self):
        self.animations_requested=True
        if self.animations.status()['phase']=='empty' and not self.source_loading:
            # No ADEF indexing while JSFB or ADEF preparation is running.
            if self.assets.prefetch.state['phase'] in ('ready','partial'):
                self._after_cak_index(self.assets.generation)
        return bool(self.manager.db['game_path']) and (self.source_loading or self.assets.prefetch.state['phase'] not in ('ready','partial'))

    def _after_cak_index(self, generation):
        """Prefer the real installed wwe.adefs when the native game CAK index finishes.

        Never overwrite a manually loaded source or any staged animation edits.
        """
        if self.source_loading:return
        self.source_loading=True
        def load():
            try:
                self._load_cak_cam(generation)
                if not self.animations_requested or not self.animations.status()['platform_supported']:return
                self.load_codec(required=False)
                if not self.animations.status()['codec_ready']:return
                # The included definition may still be decoding. Wait for it, then
                # avoid replacement if the user has started an edit or switched files.
                for _ in range(300):
                    with self.assets.lock:
                        if generation!=self.assets.generation:return
                    phase=self.animations.status()['phase']
                    if phase not in ('decoding','indexing'):break
                    time.sleep(.1)
                else:return
                with self.lock:
                    if self.manual_animations or self.animations.status()['changed_states']:return
                results=self.assets.game_file_search('wwe.adefs',0,'Animation definitions','all')
                options=[r for r in results['rows'] if r['path'].replace('\\','/').split('/')[-1].lower()=='wwe.adefs' and r['extractable']]
                from .move_creator import deployment_rank
                options.sort(key=lambda r:(deployment_rank(self.manager,r.get('archive','')),r.get('archive','').lower()!='bakedfile03.cak',len(r['path'])))
                for candidate in options:
                    try:
                        # The active profile's edited wwe.adefs wins over the game's.
                        content,_name,origin=self.assets.read_row(candidate)
                        import hashlib
                        if self.animations.status().get('sha256')==hashlib.sha256(content).hexdigest():
                            self.sources['animations']={'origin':origin,'name':candidate['path'],'archive':candidate.get('archive'),'sha256':hashlib.sha256(content).hexdigest()}
                            return
                        if not content.startswith(b'_rev'):continue
                        with self.lock:
                            if self.manual_animations or self.animations.status()['changed_states']:return
                            if self.animations.status()['phase'] in ('decoding','indexing'):return
                            where={'profile':'Active profile BakeMe','game-cak':'Game archive','game':'Game folder'}.get(origin,origin)
                            self.animations.open(content,'wwe.adefs',where+' › '+(candidate.get('archive')+' › ' if candidate.get('archive') and origin!='profile' else '')+candidate['path'])
                            self.sources['animations']={'origin':origin,'name':candidate['path'],'archive':candidate.get('archive'),'sha256':hashlib.sha256(content).hexdigest()}
                        return
                    except (ValueError,OSError) as exc:
                        message='Installed ADEF could not be loaded ('+candidate['path']+'): '+str(exc)
                        if message not in self.job['messages']:self.job['messages'].append(message)
                        continue
            except (ValueError,OSError) as exc:
                message='Installed animation discovery failed: '+str(exc)
                if message not in self.job['messages']:self.job['messages'].append(message)
                return
            finally:
                self.source_loading=False
        threading.Thread(target=load,daemon=True,name='ForgeInstalledADEF').start()

    def changed_root(self):
        self.discovery={'phase':'selected','selected':self.manager.db['game_path'],'candidates':[],'message':'Game folder selected'}
        return self.assets.scan()

    def load_codec(self,required=True):
        if self.animations.status()['codec_ready']:
            self.assets.codec=self.animations.codec
            return
        game=Path(self.manager.db['game_path'])/'oo2core_9_win64.dll' if self.manager.db.get('game_path') else None
        # The codec is not shipped with Forge. Verify and COPY the player's
        # installed WWE codec into user_data, never into the release folder.
        if game is not None and game.is_file():
            try:
                raw=game.read_bytes()
                self.animations.set_codec(raw)  # includes exact codec hash check
                destination=self.manager.directory/'codecs'/'oo2core_9_win64.dll'
                destination.parent.mkdir(parents=True,exist_ok=True)
                if not destination.exists() or destination.read_bytes()!=raw:
                    import os
                    from tempfile import NamedTemporaryFile
                    with NamedTemporaryFile(dir=str(destination.parent),delete=False) as temporary:
                        temporary.write(raw); staged=Path(temporary.name)
                    try:os.replace(str(staged),str(destination))
                    finally:
                        if staged.exists():staged.unlink()
                self.animations.codec=destination
                self.assets.codec=destination
                return
            except (ValueError,OSError) as exc:self.job['messages'].append(str(exc))
        if required:raise ValueError('Connect a game folder containing a compatible oo2core_9_win64.dll, or choose a codec file manually')

    def _load_cak_cam(self,generation,provisional=False):
        with self.lock:
            if self.manual_cam or self.state['workspace'].status()['changed'] or self.cam_generation==generation and (provisional or not (self.sources['cam'] or {}).get('provisional')):return
        result=self.assets.game_file_search('CAMMoveData.jsfb',0,'Game data','all')
        options=[r for r in result['rows'] if Path(r['path']).name.lower()=='cammovedata.jsfb' and r['extractable']]
        from .move_creator import deployment_rank
        options.sort(key=lambda r:(deployment_rank(self.manager,r.get('archive','')),r.get('archive','').lower()!='bakedfile03.cak',len(r['path'])))
        for row in options:
            with self.assets.lock:
                if generation!=self.assets.generation:return
            try:
                content,name,origin=self.assets.read_row(row);candidate=Workspace(content,Path(row['path']).name)
                candidate.native_path=row['path']
                with self.lock:
                    if self.manual_cam or self.state['workspace'].status()['changed'] or self.cam_generation==generation and (provisional or not (self.sources['cam'] or {}).get('provisional')):return
                    self.cam_generation=generation
                    self.state['workspace']=candidate;self.sources['cam']={'origin':origin,'name':row['path'],'archive':row.get('archive'),'provisional':provisional}
                return
            except (ValueError,OSError):continue

    def load_installed_sources(self):
        if not self.manager.db['game_path']:raise ValueError('Connect your WWE 2K26 game folder first')
        self.animations_requested=True
        self.load_codec(required=False)
        if self.assets.status()['phase']!='ready':self.assets.scan()
        elif self.assets.prefetch.state['phase'] in ('ready','partial'):self._after_cak_index(self.assets.generation)
