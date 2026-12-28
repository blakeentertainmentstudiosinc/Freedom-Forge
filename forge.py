#!/usr/bin/env python3
"""Local desktop launcher for Freedom Forge. No account or network service."""
# Resolve local modules independently of the working directory and embedded-Python ._pth.
# This stays ahead of third-party import hooks and never searches an installed game.
import sys as _forge_sys
from pathlib import Path as _forge_Path
_forge_root = _forge_Path(__file__).resolve().parent
if not (_forge_root / 'engine' / 'workspace.py').is_file():
    raise RuntimeError('Freedom Forge is incomplete: engine/workspace.py is missing. Re-extract the entire ZIP.')
if str(_forge_root) not in _forge_sys.path:
    _forge_sys.path.insert(0, str(_forge_root))
del _forge_sys, _forge_Path, _forge_root

import argparse
import base64
import json
import hashlib
import secrets
import socket
import os
import subprocess
import threading
import mimetypes
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, quote
from engine.workspace import Workspace, BASE, safe_json
from engine.export_limits import MAX_EXPORT_BYTES, check_export_size, EXPORT_CHUNK_BYTES
from engine.animations import AnimationLibrary
from engine.game_data import GameDataWorkspace, SCHEMAS
from engine.mod_manager import ModManager
from engine.game_assets import GameAssets, inspect_upload
from engine.startup import Startup
from engine.desktop_window import open_window
from engine import records, workshops, cas_registry, cas_table_probe, native_model_probe, native_media, native_workflows, native_clips, import_wizard, data_tools, prop_workshop, adef_trace, exe_intelligence, mcd_converter
from engine.script_extender import ScriptExtender
from engine.databases import DatabaseWorkspace
from engine.custom_content import CustomContent, KINDS as CONTENT_KINDS
from engine.materials import MaterialWorkspace, texture_asset_hash
from engine.bxml import fnv1a64
from engine.export_names import adef_copy_name, descriptive_filename
from engine.animation_names import labels as resolved_animation_labels, record_label as resolved_animation_label


# Optional art must never be part of launch/preflight dependencies.
# This 1x1 placeholder is only served for missing preview images, never JS/CSS/HTML.
OPTIONAL_IMAGE_PLACEHOLDER=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+pXdIAAAAASUVORK5CYII=')

UI_RESOURCES=frozenset(('', 'app.js','live-systems.js','animation-addon.js','hub.js','records-ui.js','props-ui.js','creator-ui.js','workshop-nav.js','window-loading.js','window-session.js','workshop-windows.js','universe-ui.js','ui-ready.js','activity.js','pane-layout.js','user-messages.js','display-names.js','custom-content.js','guided-content.js','import-wizard.js','foreign-ui.js','source-library-ui.js','mcd-converter.js','scroll-effects.js','style.css','bake-fire.svg','bake-fire-forge.svg','bake-fire-ember.svg'))

class ForgeHTTPServer(ThreadingHTTPServer):
    # WebView requests UI modules concurrently; the default backlog of five
    # can reject module connections during startup bursts.
    request_queue_size=128
    allow_reuse_address=False

    def server_bind(self):
        if os.name=='nt' and hasattr(socket,'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        super().server_bind()

def bind_server(handler,manager,port=0):
    saved=manager.db.get('desktop_port',0)
    if not isinstance(saved,int) or not 0<=saved<=65535:saved=0
    try:
        server=ForgeHTTPServer(('127.0.0.1',port or saved),handler)
    except OSError:
        if port or not saved:
            raise
        # A prior Forge process may have exited without clearing its saved
        # port, or another application may now own it. Ask the OS for a free
        # loopback port so the desktop can still start.
        server=ForgeHTTPServer(('127.0.0.1',0),handler)
    if not port:
        with manager.lock:manager.db['desktop_port']=server.server_port;manager.save()
    return server


def run(initial=None, open_browser=True, port=0, index_animations=False):
    token = secrets.token_urlsafe(24)
    if initial is not None:
        source=Path(initial)
        workspace=Workspace(source.read_bytes(),source.name)
    else:
        # No game JSFB is distributed with Forge. Connect the installed CAKs.
        from engine.cam import build
        workspace=Workspace(build({'data':[]}),'Connect WWE 2K26 to load native moves')
    state={'workspace':workspace}
    lock = threading.RLock()
    manager=ModManager()
    script_extender=ScriptExtender(BASE/'resources'/'script_extender')
    content_context={'key':None,'session':None}
    def content_session():
        from engine.content_store import ContentStore
        profile=manager.profile_directory()
        key=(str(profile),manager.db.get('game_path',''))
        if content_context['key']!=key:
            # A profile and game root own separate editable source graphs.
            root_key=__import__('hashlib').sha256(key[1].encode()).hexdigest()[:12]
            session=ContentStore(profile/root_key).load()
            content_context.update(key=key,session=session)
        return content_context['session']
    animations = AnimationLibrary(manager.directory/'adef_cache')
    from engine.motion_parts import MotionParts
    motion_parts=MotionParts(manager.directory)
    from engine.universe import UniverseStore
    universe=UniverseStore(manager.directory.parent/'Universe')
    assets=GameAssets(manager)
    from engine.source_libraries import SourceLibraries
    source_libraries=SourceLibraries(manager.directory,assets.motion_payloads)
    state['data']=None;state['database']=None;state['material']=None;state['foreign']=None;state['foreign_template']=None;state['foreign_rig']=None
    from engine.window_state import WindowStates
    window_states=WindowStates(state)
    from engine.display_names import DisplayNames
    display_names=DisplayNames(assets)
    def open_data(content,name,family):
        candidate=GameDataWorkspace(content,name,family);candidate.name_resolver=display_names
        display_names.refresh();display_names.ingest_workspace(candidate);return candidate
    startup=Startup(manager,assets,animations,state,lock)
    names_source_callback=assets.on_workshop_sources_ready
    def sources_ready_with_names(generation):
        if callable(names_source_callback):names_source_callback(generation)
        display_names.next_refresh=0;display_names.refresh()
    assets.on_workshop_sources_ready=sources_ready_with_names
    startup.manual_cam=initial is not None
    startup.start(index_animations)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, data, mime='application/json', filename=None, status=200, export_path=None):
            # Static .json files are already serialized bytes. Do not serialize a
            # binary payload into JSON (bytes would raise TypeError and return 400).
            if mime == 'application/json' and not isinstance(data, (bytes, bytearray)):
                data = json.dumps(data, ensure_ascii=False).encode('utf-8')
            saved_export=None
            if filename and status==200:
                check_export_size(len(data))
                saved_export=manager.save_export(bytes(data),filename,source_path=export_path)
                # Keep the original game-facing filename/path for baking. Every
                # standalone native binary gets a separate inspection filename
                # even where no single verified native definition ID exists.
                if (mime=='application/octet-stream' and '[' not in filename
                        and Path(filename).suffix.lower() in ('.jsfb','.sdb','.tdb','.mtls','.jmtl','.mdl','.mcd','.clip','.clips','.tex','.dds')):
                    from engine.export_names import descriptive_filename, path_display_name
                    labeled=descriptive_filename(filename,content_digest=hashlib.sha256(data).hexdigest(),
                                                 human_name=path_display_name(filename))
                    manager.save_export(bytes(data),labeled,source_path='Named/Standalone/'+labeled)
                    filename=labeled
                if self.headers.get('X-Forge-Save-Only') == '1':
                    # Forge has already saved the export. The WebView does not need
                    # to allocate another potentially multi-gigabyte ArrayBuffer.
                    self.send({'path':saved_export,'bytes':len(data)})
                    return
            self.send_response(status)
            self.send_header('Content-Type', mime)
            if saved_export:self.send_header('X-Forge-Saved-Path',quote(saved_export))
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            policy="default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; frame-src 'self'; frame-ancestors 'self'"
            if getattr(self,'props_document',False):policy="default-src 'self'; connect-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; img-src 'self' data: blob:; media-src 'self' blob:; worker-src 'self' blob:; frame-ancestors 'self'"
            self.send_header('Content-Security-Policy',policy)
            if filename:
                self.send_header('Content-Disposition', "attachment; filename*=UTF-8''" + quote(filename))
            self.end_headers()
            self.wfile.write(data)

        def send_export_file(self, source, filename, export_path=None):
            """Stream a loose game asset to Exports, then optionally to HTTP."""
            saved = manager.save_export_file(source, filename, source_path=export_path)
            size = Path(saved).stat().st_size
            if self.headers.get('X-Forge-Save-Only') == '1':
                self.send({'path':saved,'bytes':size})
                return
            self.send_response(200)
            self.send_header('Content-Type','application/octet-stream')
            self.send_header('Content-Length',str(size))
            self.send_header('X-Forge-Saved-Path',quote(saved))
            self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+quote(filename))
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.end_headers()
            with Path(saved).open('rb') as stream:
                while chunk := stream.read(EXPORT_CHUNK_BYTES):
                    self.wfile.write(chunk)

        def route(self):
            split = urlsplit(self.path)
            prefix = '/' + token + '/'
            if not split.path.startswith(prefix):
                self.send({'error': 'Open the app using its launcher URL.'}, status=403)
                return
            host = self.headers.get('Host', '')
            expected_host = '127.0.0.1:' + str(self.server.server_port)
            if host != expected_host:
                self.send({'error': 'Invalid local host.'}, status=403)
                return
            origin = self.headers.get('Origin')
            if origin and origin != 'http://' + expected_host:
                self.send({'error': 'Only the local app can send requests.'}, status=403)
                return
            route = split.path[len(prefix):]
            qs = parse_qs(split.query)
            get = lambda k, default='': qs.get(k, [default])[0]
            try:
                # Baking holds the main request lock; this lightweight status
                # must remain readable while the bake request is running.
                if self.command=='GET' and route=='api/bake-status':
                    self.send(dict(manager.bake_job));return
                with lock:state=window_states.for_window(self.headers.get('X-Forge-Window',''))
                if self.command=='GET' and route=='api/display-names':
                    display_names.refresh()
                    requests=json.loads(get('items','[]'))
                    if not isinstance(requests,list) or len(requests)>500:raise ValueError('Request at most 500 names')
                    self.send({'status':display_names.status(),'names':[display_names.resolve(item.get('field',''),item.get('id')) for item in requests]});return
                if self.command=='GET' and route=='api/extender-status':
                    self.send(script_extender.status(manager.db.get('game_path')));return
                if self.command=='GET' and route=='api/extender-catalog':
                    self.send(script_extender.catalog());return
                if self.command=='GET' and route=='api/extender-options':
                    self.send(script_extender.option_values());return
                if self.command=='GET' and route=='api/adef-trace-status':
                    self.send(adef_trace.status(manager));return
                if self.command=='GET' and route=='api/adef-trace-recent':
                    self.send(adef_trace.recent(manager,int(get('limit','80')),animations));return
                if self.command=='GET' and route=='api/adef-trace-resolve':
                    self.send(adef_trace.resolve_state(animations,get('hash','')));return
                if self.command=='GET' and route=='api/activity-status':
                    # Background feedback stays available independently of editor work.
                    self.send({'startup':dict(startup.job),
                               'animations':dict(animations.job),'assets':dict(assets.job),
                               'archives':dict(assets._cak_index),'motion':dict(assets.motion_index.state),
                               'clip_catalog':assets.clip_locations.status(),
                               'bake':dict(manager.bake_job),
                               'export':dict(assets.clip_access.state),'prefetch':dict(assets.prefetch.state),
                               'extracted_asset_cache':assets.extracted_cache.status()})
                    return
                # Pane dimensions are app-wide settings; never scoped to mod profiles.
                if route=='api/layout-preferences' and self.command=='GET':
                    from engine.layout_preferences import load
                    self.send(load(manager.directory));return
                if route=='api/layout-preferences' and self.command=='POST':
                    from engine.layout_preferences import save
                    size=int(self.headers.get('Content-Length','0'))
                    if not 1<=size<=4096:raise ValueError('Invalid layout settings payload')
                    self.send(save(manager.directory,json.loads(self.rfile.read(size))));return
                # Module/mesh requests must not queue behind archive extraction or
                # skeletal decoding. Independent asset readers own their own locks.
                if self.command=='GET' and (route.startswith('props/') or route in UI_RESOURCES):
                    if route.startswith('props/'):
                        base=(BASE/'web/props').resolve();file=(base/(route[6:] or 'index.html')).resolve()
                        if not file.is_relative_to(base):raise ValueError('Unknown designer resource')
                        if not file.is_file():
                            if file.suffix.casefold() in ('.png','.jpeg','.jpg'):
                                self.send(OPTIONAL_IMAGE_PLACEHOLDER,'image/png');return
                            raise ValueError('Unknown designer resource')
                        self.props_document=file.suffix=='.html'
                    else:file=BASE/'web'/(route or 'index.html')
                    mime=mimetypes.guess_type(file.name)[0] or 'application/octet-stream'
                    if file.suffix in ('.js','.mjs'):mime='text/javascript; charset=utf-8'
                    if file.suffix=='.wasm':mime='application/wasm'
                    self.send(file.read_bytes(),mime);return
                if route.startswith('api/source-library'):
                    # Directory scans and native source reads own independent
                    # locks, so the main editor stays responsive during I/O.
                    if self.command=='GET':
                        if route=='api/source-library':self.send(source_libraries.status())
                        elif route=='api/source-library-browse':self.send(source_libraries.browse(get('library'),get('q'),int(get('offset','0')),get('category')))
                        elif route=='api/source-library-download':
                            selection=json.loads(get('selection'));member=int(get('member')) if get('member') else None
                            raw,name=source_libraries.read(get('library'),selection,member);self.send(raw,'application/octet-stream',name)
                        elif route=='api/source-library-reference':
                            raw,name=source_libraries.reference(get('library'),get('reference'));self.send(raw,'application/octet-stream',name)
                        else:raise ValueError('Unknown source-library action')
                    else:
                        size=int(self.headers.get('Content-Length','0'))
                        if not 1<=size<=65536:raise ValueError('Source-library request is too large')
                        body=json.loads(self.rfile.read(size));ident=body.get('library')
                        if route=='api/source-library-add':self.send(source_libraries.add(body.get('path'),body.get('title')))
                        elif route=='api/source-library-scan':self.send(source_libraries.scan(ident))
                        elif route=='api/source-library-inspect':
                            fallback=None
                            try:fallback=assets.skeleton_rig(body.get('rig','skel_male_std.jsfb'))
                            except (ValueError,OSError):pass
                            self.send(source_libraries.inspect(ident,body.get('selection'),body.get('member'),fallback))
                        elif route=='api/source-library-retarget':
                            packet=source_libraries.inspect(ident,body.get('selection'),body.get('member'))
                            motion=packet.get('native_playback')
                            if not motion or not motion.get('playback_ready'):raise ValueError('Load a compatible source-game skeleton before retargeting this native clip')
                            with lock:state['foreign']=motion
                            self.send({'motion':motion,'name':packet['name']})
                        elif route=='api/source-library-donor':
                            raw,name=source_libraries.read(ident,body.get('selection'))
                            with lock:self.send(content_session().load_donor(body.get('family'),raw,name))
                        elif route=='api/source-library-attach':
                            raw,name=source_libraries.read(ident,body.get('selection'))
                            with lock:self.send(content_session().attach_asset(body.get('target'),raw))
                        else:raise ValueError('Unknown source-library action')
                    return
                if self.command=='GET' and route=='api/cas-registry':
                    self.send(cas_registry.browse(get('category'),get('q'),int(get('offset','0')),
                                                  min(200,int(get('limit','100'))),get('files')=='1'));return
                if self.command=='POST' and route=='api/cas-native-table-inspect':
                    size=int(self.headers.get('Content-Length','0'))
                    if not 8<=size<=cas_table_probe.MAX_SIZE:raise ValueError('Native CAS table must be 8 bytes to 128 MiB')
                    self.send(cas_table_probe.inspect(self.rfile.read(size),get('name','')));return
                if self.command=='GET' and route=='api/cas-registry-export':
                    self.send(cas_registry.export_zip(),'application/zip',
                              'CAS_Path_Registry [Native asset folders - CAK hash index].zip',
                              export_path='Named/Registers/CAS_Path_Registry.zip');return
                if self.command=='GET' and route=='api/props-profiles':
                    self.send({'rows':prop_workshop.detected_prop_profiles(manager.profile_directory(),manager.profile_bakeme()),'profile':manager.db['active']});return
                if self.command=='GET' and route=='api/props-profile-source':
                    self.send(prop_workshop.read_prop_profile(manager.profile_directory(),get('path'),manager.profile_bakeme()),'text/plain; charset=utf-8');return
                if self.command=='GET' and route in ('api/clip-access','api/skeleton-rig','api/cak-bone-map','api/loose-bone-map','api/workshop-sources','api/props-files'):
                    if route=='api/clip-access':self.send(assets.clip_access.status())
                    elif route=='api/skeleton-rig':self.send(assets.skeleton_rig(get('name')))
                    elif route=='api/cak-bone-map':self.send(assets.cak_bone_map(get('path'),int(get('id','-1')),int(get('member','-1')),get('rig','skel_male_std.jsfb')))
                    elif route=='api/loose-bone-map':self.send(assets.loose_bone_map(get('path'),int(get('member','-1')),get('rig','skel_male_std.jsfb')))
                    elif route=='api/workshop-sources':self.send(workshops.game_sources(assets,get('family') or None))
                    else:
                        sources=workshops.game_sources(assets,'PROP25')
                        staged=prop_workshop.staged_prop_sets(manager.profile_directory(),manager.profile_bakeme())
                        self.send(dict(sources,rows=staged+sources['rows'],installed=[r['path'] for r in staged+sources['rows']],included=[],bakeMe=str(prop_workshop._propset_folder(None,manager.profile_bakeme()))))
                    return
                if self.command=='POST' and route=='api/save-export':
                    size = int(self.headers.get('Content-Length','0'))
                    if not 0 < size <= MAX_EXPORT_BYTES:
                        raise ValueError('Choose a nonempty export of at most 10 GiB')
                    saved = manager.save_export_stream(self.rfile,size,get('name','Forge_Export.bin'))
                    self.send({'path':saved,'bytes':size})
                    return
                if self.command=='POST' and route=='api/clip-bones-upload':
                    size=int(self.headers.get('Content-Length','0'))
                    if not 0<size<=512*1024*1024:raise ValueError('Choose a nonempty file under 512 MB')
                    data=self.rfile.read(size);suffix=Path(get('name','')).suffix.lower()
                    if suffix=='.clips':data=native_clips.extract_clip(data,int(get('member','-1')))
                    elif suffix!='.clip':raise ValueError('Choose a .clip or .clips file')
                    from engine.clip_motion_layout import optional_layout
                    self.send(dict(native_clips.skeleton_map(data),motion_layout=optional_layout(data),**assets._bone_binding(data,get('rig','skel_male_std.jsfb'))));return
                # Pose matching is opt-in and reads only the requested clips.
                # Keep native clip I/O outside the global workspace lock so
                # other workshop menus are not blocked by candidate playback.
                if self.command=='POST' and route=='api/create-move-pose-source':
                    size=int(self.headers.get('Content-Length','0'))
                    if not 0<size<=72*1024*1024:raise ValueError('Timeline source request is too large')
                    from engine.pose_match import last_timeline_poses
                    self.send({'actors':last_timeline_poses(json.loads(self.rfile.read(size)).get('actors'))});return
                if self.command=='POST' and route=='api/create-move-pose-match':
                    size=int(self.headers.get('Content-Length','0'))
                    if not 0<size<=2*1024*1024:raise ValueError('Pose comparison request is too large')
                    body=json.loads(self.rfile.read(size))
                    from engine.pose_match import MAX_CANDIDATES,POSE_THRESHOLD,match_native_candidates
                    from engine.move_recipes import native_branch
                    requested=body.get('candidates')
                    if not isinstance(requested,list) or len(requested)>MAX_CANDIDATES or any(type(i) is not int for i in requested):
                        raise ValueError('Choose up to 12 native sources to compare')
                    with lock:
                        choices=[]
                        for index in requested:
                            try:choices.append(native_branch(animations,state['workspace'],index))
                            except ValueError:choices.append({'index':index,'actors':[]})
                    self.send(match_native_candidates(assets,choices,body.get('actors'),require_defender=body.get('paired',True) is not False,threshold=body.get('threshold',POSE_THRESHOLD)));return
                # Blender -> MCD conversion intentionally runs outside the shared
                # window lock: headless Blender takes seconds and status polls from
                # other Forge windows must keep answering while it works.
                if self.command=='GET' and route=='api/mcd-converter-status':
                    self.send(mcd_converter.status(manager));return
                if self.command=='POST' and route in ('api/mcd-inspect','api/mcd-convert','api/mcd-converter-blender'):
                    size=int(self.headers.get('Content-Length','0'))
                    if not 0<size<=16*1024:raise ValueError('MCD converter request is too large')
                    body=json.loads(self.rfile.read(size))
                    if route=='api/mcd-inspect':self.send(mcd_converter.inspect(body))
                    elif route=='api/mcd-convert':self.send(mcd_converter.convert(body))
                    else:self.send(mcd_converter.set_blender(manager,body.get('path')))
                    return
                with lock:
                    w = state['workspace']
                    custom_content=content_session() if route.startswith('api/content-') else None
                    if self.command == 'GET':
                        if route.startswith('props/'):
                            base=(BASE/'web/props').resolve();file=(base/(route[6:] or 'index.html')).resolve()
                            if not file.is_relative_to(base) or not file.is_file():raise ValueError('Unknown designer resource')
                            self.props_document=file.suffix=='.html'
                            mime=mimetypes.guess_type(file.name)[0] or 'application/octet-stream'
                            if file.suffix in ('.js','.mjs'):mime='text/javascript; charset=utf-8'
                            if file.suffix=='.wasm':mime='application/wasm'
                            self.send(file.read_bytes(),mime)
                        elif route in UI_RESOURCES:
                            file = BASE / 'web' / (route or 'index.html')
                            mime = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8'}[file.suffix]
                            self.send(file.read_bytes(), mime)
                        elif route == 'api/status':
                            self.send(dict(w.status(),startup=startup.status()))
                        elif route=='api/universe':self.send(universe.status())
                        elif route=='api/universe-insert-plan':self.send(universe.plan(manager))
                        elif route=='api/universe-export':self.send(universe.export(get('native','0')=='1'),'application/zip','Universe.ffuniverse.zip')
                        elif route == 'api/moves':
                            cat = int(get('category')) if get('category') else None
                            self.send(w.list_moves(get('q'), cat, get('changed') == '1', max(0, int(get('offset', '0'))), 100))
                        elif route == 'api/detail':
                            self.send(w.detail(int(get('index'))))
                        elif route == 'api/review':
                            self.send(w.review())
                        elif route == 'api/animations':
                            pending=startup.request_animations()
                            self.send(dict(animations.status(),source_pending=pending))
                        elif route == 'api/animation-detail':
                            self.send(animations.inspect(get('hash'),w))
                        elif route == 'api/animation-routing':
                            from engine.animation_routing import routing
                            self.send(routing(animations,get('hash'),w))
                        elif route=='api/animation-edit':
                            from engine.animation_names import labels,record_label
                            offset=int(get('offset'));result=animations.editable(offset)
                            result.update(record_label(animations,animations.records[offset],labels(animations,w)))
                            self.send(result)
                        elif route=='api/animation-list':self.send(animations.list_states(get('q'),int(get('offset','0')),workspace=w,kind=get('kind'),role=get('role'),named=get('named')=='1',edited=get('edited')=='1',category=int(get('category')) if get('category') else None,part=get('part')))
                        elif route=='api/clip-catalog':
                            self.send(assets.clip_locations.listing(get('q'),int(get('offset','0'))))
                        elif route=='api/animation-browser':
                            offset=int(get('offset','0'));query=get('q');kind=get('kind')
                            results=animations.list_states(query,offset,100,kind,w,role=get('role'),named=get('named')=='1',edited=get('edited')=='1',category=int(get('category')) if get('category') else None,part=get('part'))
                            results['status']=animations.status()
                            self.send(results)
                        elif route=='api/animation-node':
                            offset=int(get('offset','-1'))
                            node=animations.browser_node(offset,state['workspace'])
                            node['preview_state']=node['preview_states'][0] if node['preview_states'] else None
                            reference=node.get('clip',{}).get('clip_name') or (node['preview_state'] or {}).get('clip_name')
                            node['linked_clips']=assets.linked_native_motion(reference)
                            self.send(node)
                        elif route=='api/animation-definition-export':
                            offset=int(get('offset','-1'))
                            result=animations.editable(offset)
                            record=animations.records[offset]
                            resolved=resolved_animation_labels(animations,w)
                            readable=resolved_animation_label(animations,record,resolved)['animation_name']
                            filename=descriptive_filename('animation_'+str(offset)+'.json',
                                                       definition_id=record['definition'],
                                                       human_name=readable)
                            self.send(result['text'].encode('utf8'),'application/json; charset=utf-8',filename)
                        elif route=='api/motion-parts':self.send(motion_parts.listing(get('q'),get('category'),get('role')))
                        elif route=='api/motion-part':
                            raw,part=motion_parts.read(get('id'))
                            self.send(raw,'application/octet-stream','Motion_Part_'+part['id'][:12]+'.clip')
                        elif route=='api/create-move-catalog':
                            from engine.move_recipes import catalog
                            self.send(catalog(w,get('q',''),get('context',''),get('phase',''),int(get('category')) if get('category') else None,int(get('offset','0')),int(get('limit','100'))))
                        elif route=='api/create-move-native':
                            from engine.move_recipes import native_branch
                            self.send(native_branch(animations,w,int(get('index','-1')),int(get('branch')) if get('branch') else None))
                        elif route=='api/workshop-sections':self.send(workshops.sections())
                        elif route=='api/create-move-id':
                            from engine.move_creator import suggest_id
                            self.send(suggest_id(animations,w,assets))
                        elif route=='api/create-move-templates':
                            from engine.move_creator import template_states
                            self.send({'rows':template_states(animations,w,int(get('index','-1')))})
                        elif route=='api/motion-source':
                            from engine.motion_catalog import read_reference
                            raw,name=read_reference(assets,get('reference'))
                            self.send(raw,'application/octet-stream',name)
                        elif route=='api/commands':self.send(animations.native_catalog())
                        elif route in ('api/export-adef','api/save-adef-project'):
                            # Project save is a native, independently usable ADEF copy.
                            # Encoding and full binary round-trip verification occur inside export_adef.
                            source_name=animations.status().get('source')
                            self.send(animations.export_adef(),'application/octet-stream',adef_copy_name(source_name))
                        elif route=='api/animation-project':self.send(animations.animation_project(),'application/json; charset=utf-8','Freedom_Forge.adef-project.json')
                        elif route=='api/manager':self.send(manager.status())
                        elif route=='api/deployment-plan':self.send(manager.plan())
                        elif route=='api/tools':self.send({'native_only':True,'tools':[],'tribute_modules':native_workflows.catalog()})
                        elif route=='api/native-workflows':self.send(native_workflows.catalog())
                        elif route=='api/native-bakeme':self.send(native_workflows.export_bakeme(manager),'application/zip','Freedom_Forge_BakeMe_Sources.zip')
                        elif route=='api/assets':self.send(assets.status(get('q'),get('category')))
                        elif route=='api/asset-detail':self.send(assets.inspect(get('path')))
                        elif route=='api/asset-download':
                            # Export any supported loose game file, preserving its
                            # game-relative folders beneath Exports/.
                            path=get('path')
                            source=assets.path(path)
                            self.send_export_file(source,source.name,export_path=path)
                        elif route=='api/clip-collection':
                            self.send(assets.collection_info(get('path')))
                        elif route=='api/clip-collection-extract':
                            clip,name=assets.extract_collection_clip(get('path'),int(get('index','-1')))
                            self.send(clip,'application/octet-stream',name)
                        elif route=='api/linked-clips':
                            self.send(assets.linked_clips(get('clip')))
                        elif route=='api/clip-access':self.send(assets.clip_access.status())
                        elif route=='api/native-motion-link':
                            self.send(assets.linked_native_motion(get('clip')))
                        elif route=='api/cak-archives':
                            self.send(assets.cak_archives(get('q'),int(get('offset','0'))))
                        elif route=='api/cak-backup-status':
                            from engine.cak_deploy import backup_status
                            self.send(backup_status(assets.path(get('path')), BASE/'Backups'/'CAK'))
                        elif route=='api/cak-catalog':
                            self.send(assets.cak_catalog(get('path'),get('q'),int(get('offset','0'))))
                        elif route=='api/cak-browser':
                            self.send(assets.cak_browser(get('path'),get('folder'),get('q'),int(get('offset','0'))))
                        elif route=='api/cak-entry-download':
                            archive=get('path');entry_id=int(get('id','-1'))
                            raw,name=assets.cak_download_entry(archive,entry_id)
                            # Native member names/locations must remain exact for baking.
                            original_path=assets.cak_open(archive)['files'][entry_id]['name']
                            family=workshops.matching_families(original_path)
                            readable=next((title for f,title,*_ in workshops.ROWS if f in family),Path(name.replace('\\','/')).stem)
                            visible=descriptive_filename(name,cak_entry=entry_id,human_name=readable)
                            manager.save_export(raw,visible,source_path='Named/'+Path(archive.replace('\\','/')).name+'/'+visible)
                            self.send(raw,'application/octet-stream',visible,export_path=original_path)
                        elif route=='api/cak-motion-info':
                            self.send(assets.cak_motion_details(get('path'),int(get('id','-1'))))
                        elif route=='api/cak-bone-map':
                            self.send(assets.cak_bone_map(get('path'),int(get('id','-1')),int(get('member','-1')),get('rig','skel_male_std.jsfb')))
                        elif route=='api/loose-bone-map':
                            self.send(assets.loose_bone_map(get('path'),int(get('member','-1')),get('rig','skel_male_std.jsfb')))
                        elif route=='api/cak-motion-extract':
                            archive=get('path');entry_id=int(get('id','-1'));member=int(get('member','-1'))
                            raw,name=assets.cak_motion_extract(archive,entry_id,member)
                            # A .clips collection's exported child .clip stays
                            # alongside the original collection's folder.
                            original_path=assets.cak_open(archive)['files'][entry_id]['name']
                            internal_parent=Path(original_path.replace('\\','/')).parent
                            readable=Path(original_path).stem + (' member '+str(member) if member>=0 else ' clip')
                            visible=descriptive_filename(name,cak_entry=entry_id,human_name=readable)
                            manager.save_export(raw,visible,source_path='Named/'+Path(archive.replace('\\','/')).name+'/'+visible)
                            self.send(raw,'application/octet-stream',visible,
                                      export_path=(internal_parent/name).as_posix())
                        elif route=='api/cak-index-start':
                            self.send(assets.cak_index_start(force=get('force')=='1'))
                        elif route=='api/cak-index-search':
                            self.send(assets.cak_index_search(get('q'),int(get('offset','0')),get('category')))
                        elif route=='api/game-inject-exports':
                            from engine.game_batch_inject import list_edited_exports
                            self.send(list_edited_exports(assets))
                        elif route=='api/game-file-browse':
                            self.send(assets.game_file_browse(get('folder'),get('q'),int(get('offset','0')),get('category'),get('source','all'),get('archive')))
                        elif route=='api/game-files':
                            self.send(assets.game_file_search(get('q'),int(get('offset','0')),get('category'),get('source','all')))
                        elif route=='api/cak-inventory-export':
                            manifest=assets.cak_inventory(get('q'))
                            self.send(json.dumps(manifest,ensure_ascii=False,indent=2).encode('utf8'),
                                      'application/json; charset=utf-8','Forge_CAK_Inventory.json')
                        elif route=='api/cak-source-probe':
                            self.send(assets.cak_probe(get('path')))
                        elif route=='api/cak-probe-export':
                            report=assets.cak_probe(get('path'))
                            self.send(json.dumps(report,ensure_ascii=False,indent=2).encode('utf8'),
                                      'application/json; charset=utf-8','Forge_CAK_Probe_'+Path(report['name']).stem+'.json')
                        elif route=='api/motion-assets':
                            self.send(assets.motion_assets(get('q'),int(get('offset','0'))))
                        elif route=='api/skeleton':self.send(assets.skeleton(get('name')))
                        elif route=='api/skeleton-rig':self.send(assets.skeleton_rig(get('name')))
                        elif route=='api/data':self.send({'families':list(SCHEMAS),'workspace':state['data'].status() if state['data'] else None})
                        elif route=='api/import-wizard-targets':
                            from engine.import_wizard import destination_choices
                            self.send(destination_choices(get('name')))
                        elif route=='api/content-status':self.send(custom_content.status(get('kind') or None,get('q'),int(get('offset','0')),get('donor')=='1'))
                        elif route=='api/content-guided-status':self.send(custom_content.guided_status(get('kind'),get('q'),int(get('offset','0'))))
                        elif route=='api/content-attire':
                            detail=custom_content.attire_details(int(get('owner')),int(get('number')),get('donor')=='1')
                            paths={}
                            for field,value in {**detail['mapping'],'render_hash':detail['menu'].get('render_hash')}.items():
                                if type(value) is int and field.endswith('_hash'):
                                    matches=assets.catalog.paths_for_hash(value)
                                    if len(matches)==1:paths[field]=matches[0]
                            self.send(safe_json(dict(detail,asset_paths=paths)))
                        elif route=='api/content-attires':self.send(safe_json(custom_content.attire_status(int(get('owner')),get('donor')=='1')))
                        elif route=='api/content-template':
                            kind=get('kind');owner=int(get('id'));spec=CONTENT_KINDS[kind]
                            source=(custom_content.donors if get('donor')=='1' else custom_content.sources).get(spec['family'])
                            if source is None:raise ValueError('Load this content source first')
                            rows=records.at(source.root,spec['path']) or [];hits=[r for r in rows if r[spec['identity']]==owner]
                            if len(hits)!=1:raise ValueError('Choose an unambiguous template')
                            row=hits[0];paths={}
                            for field,value in row.items():
                                if type(value) is int and ('hash' in field or field=='video_path'):
                                    names=assets.catalog.paths_for_hash(value)
                                    if len(names)==1:paths[field]=names[0]
                            self.send({'text':json.dumps(safe_json(row),ensure_ascii=False),'asset_paths':paths})
                        elif route=='api/content-export':self.send(custom_content.export(get('name','Custom content')),'application/zip','Freedom_Custom_Content.zip')
                        elif route=='api/content-moveset-export':self.send(custom_content.export_moveset(int(get('owner'))),'application/octet-stream','Moveset_'+get('owner')+'.jsfb')
                        elif route=='api/material':self.send(state['material'].status() if state['material'] else None)
                        elif route=='api/material-export':
                            if not state['material']:raise ValueError('Open a material file first')
                            self.send(state['material'].export(),'application/octet-stream',state['material'].name)
                        elif route=='api/database':self.send(state['database'].status() if state['database'] else None)
                        elif route=='api/database-export':
                            if not state['database']:raise ValueError('Open a database first')
                            self.send(state['database'].export(),'application/octet-stream',state['database'].name)
                        elif route=='api/data-families':
                            name=get('name')
                            matches=workshops.matching_families(name)
                            self.send({'name':name,'families':matches or list(SCHEMAS),
                                       'verified_name_match':bool(matches),
                                       'note':'Filename matches a recovered WWE 2K26 data family.' if matches else 'Unknown filename. Choose a schema manually; loading must pass the FlatBuffer decoder.'})
                        elif route=='api/editable-sources':
                            self.send({'cam':True,'adef':animations.status()['phase']=='ready',
                                       'data':bool(state['data']),'database':bool(state['database']),'material':bool(state['material'])})
                        elif route=='api/workshop-sources':self.send(workshops.game_sources(assets,get('family') or None))
                        elif route=='api/workshops':self.send(workshops.status(assets,get('section') or None))
                        elif route=='api/props-files':
                            sources=workshops.game_sources(assets,'PROP25')
                            staged=prop_workshop.staged_prop_sets(manager.profile_directory(),manager.profile_bakeme())
                            self.send(dict(sources,rows=staged+sources['rows'],installed=[r['path'] for r in staged+sources['rows']],included=[],bakeMe=str(prop_workshop._propset_folder(None,manager.profile_bakeme()))))
                        elif route=='api/props-source':
                            path=get('path');origin=get('origin')
                            if origin=='profile':
                                content=prop_workshop.read_staged_prop_set(manager.profile_directory(),Path(path).name,manager.profile_bakeme())
                            elif origin=='included':
                                raise ValueError('Forge does not include WWE JSFB files. Connect your WWE 2K26 installation.')
                            elif origin=='game':
                                selection=next((r for r in workshops.game_sources(assets,'PROP25')['rows'] if r['source']=='loose' and r['path']==path),None)
                                if selection is None:raise ValueError('Select a verified loose prop set')
                                content,_=workshops.read_game_source(assets,'PROP25',selection)
                            elif origin=='cak':
                                content,_=workshops.read_game_source(assets,'PROP25',{'source':'cak','path':path,'archive':get('archive'),'id':int(get('id','-1'))})
                            else:raise ValueError('Choose a prop source')
                            self.send(content,'application/octet-stream',Path(path).name)
                        elif route=='api/data-tools':self.send(data_tools.status(state['data']))
                        elif route=='api/data-backups':
                            folder=manager.directory/'native_backups'
                            self.send([dict(name=p.name,bytes=p.stat().st_size) for p in sorted(folder.glob('*.ffbackup.zip'),key=lambda p:p.stat().st_mtime,reverse=True)][:200])
                        elif route=='api/data-backup-download':
                            name=get('name')
                            if Path(name).name!=name or not name.endswith('.ffbackup.zip'):raise ValueError('Choose a native backup')
                            self.send((manager.directory/'native_backups'/name).read_bytes(),'application/zip',name)
                        elif route=='api/data-collections':self.send(records.collections(state['data']) if state['data'] else [])
                        elif route=='api/data-records':self.send(records.listing(state['data'],json.loads(get('path','[]')),get('q'),int(get('offset','0'))))
                        elif route=='api/data-record':self.send(records.record(state['data'],json.loads(get('path','[]'))))
                        elif route=='api/data-project':self.send(records.project(state['data']),'application/json','Freedom_Data.forge-data.json')
                        elif route=='api/data-export':
                            if not state['data']:raise ValueError('Open a game data file first')
                            self.send(state['data'].export(),'application/octet-stream',state['data'].name)
                        elif route == 'api/export':
                            self.send(w.export(), 'application/octet-stream', 'CAMMoveData_FORGE.jsfb')
                        elif route == 'api/project':
                            self.send(w.project(), 'application/json; charset=utf-8', 'Freedom_Forge.forge.json')
                        else:
                            self.send({'error': 'Unknown endpoint'}, status=404)
                    else:
                        size = int(self.headers.get('Content-Length', '0'))
                        if not 0 < size <= 2 * 1024 * 1024 * 1024:
                            raise ValueError('Choose a nonempty file under 2 GB')
                        if route in ('api/import-wizard-review','api/import-wizard-install','api/manager-load-mod') and size>import_wizard.MAX_PACKAGE:
                            raise ValueError('Guided import limit is 256 MB')
                        if route=='api/game-inject-stage' and size>1024*1024*1024:
                            raise ValueError('Selected PC file exceeds the 1 GB limit')
                        if route in ('api/cak-inject-entry','api/cak-inject-zip') and size > 1024 * 1024 * 1024:
                            raise ValueError('CAK injection files must be under 1 GB')
                        data = self.rfile.read(size)
                        if route=='api/model-inspect':
                            if size>256*1024*1024:raise ValueError('Model inspection limited to 256 MiB')
                            self.send(native_model_probe.inspect(data,get('name','')));return
                        if route=='api/extender-set':
                            body=json.loads(data);self.send(script_extender.set_value(body.get('slot'),body.get('field'),body.get('value')))
                        elif route=='api/extender-lock':
                            body=json.loads(data);self.send(script_extender.set_lock(body.get('slot'),body.get('fields'),bool(body.get('on'))))
                        elif route=='api/extender-unlock-all':
                            self.send(script_extender.clear_locks())
                        elif route=='api/extender-option':
                            body=json.loads(data);self.send(script_extender.set_option(body.get('name'),body.get('value')))
                        elif route=='api/extender-script':
                            body=json.loads(data);self.send(script_extender.set_script(body.get('name'),bool(body.get('enabled'))))
                        elif route=='api/extender-action':
                            body=json.loads(data);self.send(script_extender.set_action(body.get('name'),bool(body.get('blocked'))))
                        elif route=='api/extender-install':
                            body=json.loads(data);self.send(script_extender.install(manager.db.get('game_path'),bool(body.get('remove'))))
                        elif route == 'api/open':
                            candidate = Workspace(data, get('name', 'CAMMoveData.jsfb'))
                            state['workspace'] = candidate
                            startup.manual_cam=True
                            self.send(candidate.status())
                        elif route == 'api/import-project':
                            self.send(w.load_project(data))
                        elif route == 'api/codec':
                            result=animations.set_codec(data)
                            assets.codec=animations.codec
                            if assets._cak_index['phase']=='ready':
                                assets.prefetch.start();startup.load_installed_sources()
                            self.send(result)
                        elif route == 'api/open-adef':
                            startup.manual_animations=True;self.send(animations.open(data,get('name','animations.adefs'),'Opened file › '+get('name','animations.adefs')))
                        elif route=='api/animation-open-cak':
                            body=json.loads(data)
                            session=assets.cak_open(body['archive']);i=body['id']
                            if type(i)!=int or not 0<=i<len(session['files']) or not session['files'][i]['name'].lower().endswith('.adefs'):
                                raise ValueError('Select a verified ADEF game-file entry')
                            content,_=assets.cak_download_entry(body['archive'],i)
                            if not content.startswith(b'_rev'):raise ValueError('This entry is not an ADEF source')
                            result=animations.open(content,'wwe.adefs','Game archive › '+str(body['archive'])+' › '+session['files'][i]['name']);startup.manual_animations=True;self.send(result)
                        elif route=='api/animation-reference':
                            startup.load_installed_sources();self.send(animations.status())
                        elif route=='api/animation-import-jsons':
                            self.send(animations.import_jsons(json.loads(data).get('files')))
                        elif route=='api/animation-stage':
                            body=json.loads(data);self.send(animations.stage_events(body['offset'],body['text']))
                        elif route=='api/animation-add':
                            body=json.loads(data);self.send(animations.add_command(body['offset'],body['command'],body['value']))
                        elif route in ('api/animation-undo','api/animation-redo'):self.send(animations.event_history(route=='api/animation-redo'))
                        elif route=='api/animation-import-project':self.send(animations.load_animation_project(data))
                        elif route=='api/import-wizard-review':
                            if size>import_wizard.MAX_PACKAGE:raise ValueError('Guided import limit is 256 MB')
                            self.send(import_wizard.inspect(data,get('name',''),get('target') or None,manager))
                        elif route=='api/import-wizard-install':
                            if size>import_wizard.MAX_PACKAGE:raise ValueError('Guided import limit is 256 MB')
                            self.send(import_wizard.install(data,get('name',''),get('sha256'),
                                target=get('target') or None,manager=manager,
                                confirm_new_paths=get('confirm_new')=='1',
                                confirm_conflicts=get('confirm_conflicts')=='1'))
                        elif route=='api/import-mod':self.send(manager.import_zip(data,get('name','mod.zip')))
                        elif route=='api/manager-config':
                            result=manager.set_game(json.loads(data)['game_path']);startup.changed_root();self.send(result)
                        elif route=='api/manager-bakeme-import':
                            self.send(manager.import_bakeme(json.loads(data)['path']))
                        elif route=='api/manager-bakeme-skip':
                            self.send(manager.skip_bakeme())
                        elif route=='api/clip-access-choice':self.send(assets.clip_access.decide(json.loads(data)['decision']))
                        elif route=='api/asset-scan':self.send(assets.scan())
                        elif route=='api/workshop-cache-retry':
                            if assets._cak_index['phase']!='ready':raise ValueError('Wait for the game archive index to finish first')
                            startup.load_codec(required=False)
                            result=assets.prefetch.start()
                            startup.load_installed_sources()
                            self.send(result)
                        elif route=='api/discard':
                            scope=json.loads(data).get('scope')
                            if scope not in ('cam','adef','data','database','material','all'):
                                raise ValueError('Choose a valid editor to discard')
                            result={}
                            if scope in ('cam','all'):result['cam']=w.discard()
                            if scope in ('adef','all'):result['adef']=animations.discard_edits()
                            if scope in ('data','all') and state['data']:result['data']=state['data'].discard()
                            if scope in ('database','all') and state['database']:result['database']=state['database'].discard()
                            if scope in ('material','all') and state['material']:result['material']=state['material'].discard()
                            self.send(result)
                        elif route=='api/workshop-open':
                            body=json.loads(data);family=body['family']
                            content,name=workshops.read_game_source(assets,family,body['selection'])
                            candidate=open_data(content,name,family)
                            # Remember where this file lives in the game, so
                            # "Save to profile" can write it back to that path.
                            candidate.native_path=body['selection']['path']
                            state['data']=candidate;self.send(candidate.status())
                        elif route=='api/asset-open':
                            body=json.loads(data);content,name=assets.read(body['path']);kind=body['kind']
                            if kind=='cam':
                                candidate=Workspace(content,name);state['workspace']=candidate;self.send(candidate.status())
                            elif kind=='adef':self.send(animations.open(content,name,'Game folder › '+str(body['path'])))
                            elif kind=='data':
                                candidate=open_data(content,name,workshops.validate_family(name,body['family']));state['data']=candidate;self.send(candidate.status())
                            elif kind in ('sdb','tdb'):
                                state['database']=DatabaseWorkspace(content,name,kind);display_names.set_database(state['database']);self.send(state['database'].status())
                            else:raise ValueError('Choose a supported native editor')
                        elif route=='api/codec-from-tool':
                            startup.load_codec();self.send(animations.status())
                        elif route=='api/universe-new':self.send(universe.create(json.loads(data).get('name','My Universe')))
                        elif route=='api/universe-select':self.send(universe.select(json.loads(data)['id']))
                        elif route=='api/universe-stage':self.send(universe.stage(json.loads(data)))
                        elif route=='api/universe-copy':self.send(universe.copy(json.loads(data).get('name')))
                        elif route=='api/universe-import':self.send(universe.import_package(data))
                        elif route=='api/universe-capture':
                            body=json.loads(data);self.send(universe.attach(body['path'],body.get('label',''),manager))
                        elif route=='api/universe-bind':
                            body=json.loads(data);self.send(universe.bind(body['id'],body['path']))
                        elif route=='api/universe-remove-snapshot':self.send(universe.remove_snapshot(json.loads(data)['id']))
                        elif route=='api/universe-insert':self.send(universe.insert(manager))
                        elif route=='api/universe-restore':self.send(universe.restore())
                        elif route=='api/manager-profile':
                            body=json.loads(data);self.send(manager.profile(body['name'],body['enabled'],body.get('id')))
                        elif route=='api/manager-active':self.send(manager.active(json.loads(data)['id']))
                        elif route=='api/manager-deploy':self.send(manager.deploy())
                        elif route=='api/manager-restore':self.send(manager.restore_all())
                        elif route=='api/manager-stage':self.send(manager.bake_sources())
                        elif route=='api/manager-bake':
                            body=json.loads(data)
                            try:self.send(manager.bake_bakeme(backup=body.get('backup',False),expected_profile=body.get('profile')))
                            except Exception as error:
                                import time
                                manager.bake_job={'phase':'failed','done':0,'total':0,'progress':0,'message':str(error),'completed_at':time.time()}
                                raise
                        elif route=='api/manager-bake-launch':
                            body=json.loads(data)
                            game_path=manager.db.get('game_path','')
                            if not game_path:raise ValueError('Connect your WWE 2K26 game folder in Mod Profiles first.')
                            game=Path(game_path).expanduser().resolve()
                            executable=game/'WWE2K26_x64.exe'
                            if not executable.is_file():raise ValueError('The connected game folder is missing WWE2K26_x64.exe.')
                            try:result=manager.bake_bakeme(backup=body.get('backup',False),expected_profile=body.get('profile'))
                            except Exception as error:
                                import time
                                manager.bake_job={'phase':'failed','done':0,'total':0,'progress':0,'message':str(error),'completed_at':time.time()}
                                raise
                            flags=(getattr(subprocess,'DETACHED_PROCESS',0)|
                                   getattr(subprocess,'CREATE_NEW_PROCESS_GROUP',0)) if os.name=='nt' else 0
                            try:
                                subprocess.Popen([str(executable)],cwd=str(game),stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,close_fds=True,
                                    creationflags=flags)
                            except OSError as error:
                                raise ValueError('The BakeMe CAK was created in the mods folder, but WWE 2K26 could not be launched: '+str(error))
                            self.send(dict(result,launched=True,game=str(executable)))
                        elif route=='api/manager-bake-one':
                            self.send(manager.bake_package(json.loads(data)['package']))
                        elif route=='api/package-install-review':
                            self.send(manager.reviewed_install(json.loads(data)['package']))
                        elif route=='api/package-install-apply':
                            body=json.loads(data)
                            if not isinstance(body.get('token'),str):raise ValueError('Review this installation first')
                            self.send(manager.reviewed_install(body['package'],body['token']))
                        elif route=='api/manager-mod-hidden':
                            body=json.loads(data);self.send(manager.set_mod_hidden(body['path'],bool(body['hidden'])))
                        elif route=='api/manager-mod-label':
                            body=json.loads(data);self.send(manager.label_mod(body.get('path',''),body.get('name',''),body.get('package') or None))
                        elif route=='api/mod-file-open':
                            # Open one file of a loaded mod in this window's record workshop.
                            body=json.loads(data)
                            content,target=manager.loaded_mod_file(body['package'],body['target'])
                            name=target.replace('\\','/').rsplit('/',1)[-1]
                            candidate=open_data(content,name,workshops.validate_family(target,body['family']))
                            candidate.native_path=target;state['data']=candidate
                            manager.mark_edit(target,'open',body['package'])
                            self.send(candidate.status())
                        elif route=='api/mod-files':
                            self.send(manager.mod_files(json.loads(data)['key']))
                        elif route=='api/mod-extract':
                            body=json.loads(data)
                            self.send(manager.extract_to_profile(body['key'],body.get('paths'),bool(body.get('replace'))))
                        elif route=='api/mod-edit-dismiss':
                            body=json.loads(data);self.send({'changed':manager.mark_edit(body['target'],'dismissed',body.get('package'))})
                        elif route=='api/profile-draft':
                            body=json.loads(data);kind=body.get('kind');native=None;payload=None
                            if kind=='data':
                                if not state['data']:raise ValueError('Open a game data file first')
                                native=getattr(state['data'],'native_path',None) or state['data'].name;payload=state['data'].export()
                            elif kind=='cam':
                                native=getattr(w,'native_path',None) or 'cammovedata.jsfb';payload=w.export()
                            else:raise ValueError('This workshop cannot save drafts yet')
                            result=manager.save_draft(native,payload)
                            manager.mark_edit(native,'draft')
                            self.send(result)
                        elif route=='api/manager-loaded-mod':
                            self.send(manager.set_loaded_mod(json.loads(data).get('key','')))
                        elif route=='api/manager-mod-rebake':
                            self.send(manager.rebake_mod(json.loads(data)['package']))
                        elif route=='api/manager-load-mod':
                            if size>import_wizard.MAX_PACKAGE:raise ValueError('Mods can be up to 256 MB')
                            result=manager.load_mod(data,get('name','mod.zip'))
                            self.send(result)
                        elif route=='api/manager-mod-contents':
                            from engine.import_wizard import category as _mod_category
                            rel='mods/'+__import__('engine.mod_manager',fromlist=['relative']).relative(json.loads(data)['path'])
                            with assets.catalog.connect() as db:
                                found=db.execute('SELECT path,bytes FROM entries WHERE archive=? COLLATE NOCASE ORDER BY path COLLATE NOCASE LIMIT 5000',(rel,)).fetchall()
                            groups={}
                            for path,size_ in found:groups.setdefault(_mod_category(path),[]).append({'path':path,'bytes':size_})
                            self.send({'archive':rel,'files':len(found),'groups':groups,'indexed':bool(found)})
                        elif route=='api/manager-modfile':
                            body=json.loads(data);self.send(manager.set_mod_file_enabled(body['path'],bool(body['enabled'])))
                        elif route=='api/manager-toggle':
                            body=json.loads(data);self.send(manager.set_enabled(body['package'],bool(body['enabled'])))
                        elif route=='api/adef-trace-install':self.send(adef_trace.install(manager))
                        elif route=='api/adef-trace-remove':self.send(adef_trace.remove(manager))
                        elif route=='api/adef-trace-export':self.send(adef_trace.export(manager,animations))
                        elif route=='api/adef-trace-load-adef':
                            startup.load_installed_sources();self.send({'requested':True,'animation_status':animations.status()})
                        elif route=='api/manager-loader':
                            from engine.mod_loader import install_loader
                            self.send(install_loader(manager))
                        elif route=='api/profile-save':
                            # Write the open workshop file into the active
                            # profile's BakeMe at its own game path.
                            body=json.loads(data);kind=body.get('kind');native=None;payload=None
                            if kind=='data':
                                if not state['data']:raise ValueError('Open a game data file first')
                                native=getattr(state['data'],'native_path',None)
                                if native:payload=state['data'].export()
                            elif kind=='cam':
                                native=getattr(w,'native_path',None)
                                if native:payload=w.export()
                            elif kind=='adef':
                                source=startup.sources.get('animations') or {}
                                if source.get('sha256') and source.get('sha256')==animations.status().get('sha256'):native=source.get('name')
                                if native:payload=animations.export_adef()
                            else:raise ValueError('This workshop cannot save to a profile yet')
                            if not native:raise ValueError('This file was not opened from the game, so Forge does not know where it belongs in your profile. Use Export instead.')
                            saved=manager.write_profile_file(native,payload)
                            manager.mark_edit(native,'sent')
                            self.send(saved)
                        elif route=='api/artifact-mod':
                            body=json.loads(data);kind=body['kind']
                            artifact=w.export() if kind=='cam' else animations.export_adef() if kind=='adef' else state['data'].export() if kind=='data' and state['data'] else state['database'].export() if kind=='database' and state['database'] else state['material'].export() if kind=='material' and state['material'] else None
                            if artifact is None:raise ValueError('Choose a loaded artifact')
                            self.send(manager.artifact(artifact,body['target'],body['name']))
                        elif route=='api/probe-motion':
                            self.send(inspect_upload(data,get('name','motion.clip')))
                        elif route=='api/clip-bones-upload':
                            suffix=Path(get('name','')).suffix.lower()
                            if suffix=='.clips':
                                data=native_clips.extract_clip(data,int(get('member','-1')))
                            elif suffix!='.clip':raise ValueError('Choose a .clip or .clips file')
                            from engine.skel_native import bind_clip
                            rig=get('rig','skel_male_std.jsfb')
                            from engine.clip_motion_layout import optional_layout
                            self.send(dict(native_clips.skeleton_map(data),motion_layout=optional_layout(data),**assets._bone_binding(data,rig)))
                        elif route=='api/clip-playback-upload':
                            suffix=Path(get('name','')).suffix.lower()
                            if suffix=='.clips':
                                data=native_clips.extract_clip(data,int(get('member','-1')))
                            elif suffix!='.clip':raise ValueError('Choose a .clip or .clips file')
                            self.send(assets._bone_binding(data,get('rig','skel_male_std.jsfb'))['native_playback'])
                        elif route=='api/clip-collection-upload':
                            if get('name','').lower().endswith('.clips'):
                                self.send(native_clips.collection_info(data))
                            else:
                                raise ValueError('Choose a .clips collection')
                        elif route=='api/clip-extract-upload':
                            if not get('name','').lower().endswith('.clips'):raise ValueError('Choose a .clips collection')
                            index=int(get('index','-1'))
                            info=native_clips.collection_info(data,include_clip_fields=False)
                            clip=native_clips.extract_clip(data,index)
                            self.send(clip,'application/octet-stream',f"Clip_{index}_{info['rows'][index]['clip_id']}.clip")
                        elif route=='api/game-inject-pc-match':
                            from engine.game_batch_pc import matching_pc_targets
                            self.send(matching_pc_targets(assets,json.loads(data).get('files')))
                        elif route=='api/game-inject-pc-start':
                            from engine.game_batch_pc import start_pc_batch
                            self.send(start_pc_batch(assets))
                        elif route=='api/game-inject-stage':
                            from engine.game_batch_pc import stage_pc_file
                            self.send(stage_pc_file(assets,get('batch'),get('path'),data))
                        elif route=='api/game-inject-pc-discard':
                            from engine.game_batch_pc import discard_pc_batch
                            self.send(discard_pc_batch(json.loads(data).get('batch','')))
                        elif route=='api/game-inject-batch':
                            if size>262144:raise ValueError('Batch selection is too large')
                            from engine.game_batch_inject import inject_edited_exports, _map_targets
                            from engine.game_batch_pc import get_pc_batch, discard_pc_batch
                            body=json.loads(data)
                            if not isinstance(body,dict):raise ValueError('Choose edited files to inject')
                            paths=body.get('paths')
                            staged_token=body.get('staged_batch') or ''
                            if not isinstance(paths,list) or len(paths)>100:
                                raise ValueError('Select up to 100 edited exports')
                            pc_root=None;pc_names=[]
                            if staged_token:
                                pc_root,pc_names=get_pc_batch(assets,staged_token)
                            try:
                                # Capture impacted archives before installation so both
                                # success and rollback refresh the native catalog.
                                mapping=_map_targets(assets,paths+pc_names)
                                archives={item['archive'] for item in mapping.values() if item.get('source')=='cak'}
                                try:
                                    result=inject_edited_exports(assets,paths,pc_root=pc_root,pc_names=pc_names)
                                finally:
                                    with assets.lock:assets._cak_cache.clear()
                                    for archive in sorted(archives):
                                        try:
                                            source=assets.path(archive)
                                            current=assets.cak_open(archive)
                                            stat=source.stat()
                                            assets.catalog.save_archive(archive,stat.st_size,stat.st_mtime_ns,current['files'])
                                        except Exception:
                                            # The catalog also refreshes on demand if a CAK changes.
                                            pass
                            finally:
                                if staged_token:discard_pc_batch(staged_token)
                            self.send(result)
                        elif route in ('api/cak-inject-entry','api/cak-inject-zip'):
                            from engine.cak_deploy import inject_and_activate
                            archive=get('path')
                            if not archive:raise ValueError('Choose an installed CAK before injecting')
                            source=assets.path(archive)
                            if source.suffix.lower()!='.cak':raise ValueError('Choose a CAK archive')
                            scratch=BASE/'Exports'/'Archives'
                            backup_root=BASE/'Backups'/'CAK'
                            if route=='api/cak-inject-entry':
                                result=inject_and_activate(source,scratch,backup_root,replacement_id=int(get('id','-1')),payload=data)
                            else:
                                if not get('name','assets.zip').lower().endswith('.zip'):
                                    raise ValueError('Choose a ZIP containing game-relative paths')
                                result=inject_and_activate(source,scratch,backup_root,zip_bytes=data)
                            # A live CAK must be refreshed in the browser and searchable catalog.
                            with assets.lock:
                                assets._cak_cache.clear()
                            try:
                                current=assets.cak_open(archive)
                                stat=source.stat()
                                assets.catalog.save_archive(archive,stat.st_size,stat.st_mtime_ns,current['files'])
                            except Exception as refresh_error:
                                result['indexRefreshPending']=str(refresh_error)[:200]
                            self.send(result)
                        elif route=='api/cak-restore-original':
                            from engine.cak_deploy import restore_original_archive
                            source=assets.path(get('path'))
                            if source.suffix.lower()!='.cak':raise ValueError('Choose a CAK archive')
                            if data!=b'RESTORE':raise ValueError('Explicit restoration confirmation is required')
                            result=restore_original_archive(source,BASE/'Exports'/'Archives',BASE/'Backups'/'CAK')
                            with assets.lock:
                                assets._cak_cache.clear()
                            try:
                                current=assets.cak_open(get('path'))
                                stat=source.stat()
                                assets.catalog.save_archive(get('path'),stat.st_size,stat.st_mtime_ns,current['files'])
                            except Exception as refresh_error:
                                result['indexRefreshPending']=str(refresh_error)[:200]
                            self.send(result)
                        elif route=='api/cak-bake-zip':
                            if not get('name','mod.zip').lower().endswith('.zip'):
                                raise ValueError('Choose a ZIP of game-relative mod files')
                            from engine.cak_baker import bake_zip
                            filename=get('output','Freedom_Mod.cak')
                            built,report=bake_zip(data,filename)
                            package=manager.artifact(built,'mods/'+filename,'Baked '+filename)
                            manager.db['profiles'][manager.db['active']]['enabled'].append(package['id'])
                            manager.deploy();manager.persist_profile()
                            self.send(built,'application/octet-stream',report['archiveName'])
                        elif route=='api/motion-part-save':
                            import base64
                            body=json.loads(data);encoded=body.get('data','')
                            if not isinstance(encoded,str) or len(encoded)>48*1024*1024:raise ValueError('Choose a source clip under 36 MiB')
                            self.send(motion_parts.save(base64.b64decode(encoded,validate=True),body))
                        elif route in ('api/create-move-package','api/create-move-install'):
                            from engine.move_creator import create_package,install_package
                            body=json.loads(data)
                            if animations.status()['phase']!='ready':raise ValueError('Wait for animation definitions to load')
                            built_sources={}
                            archive,report=create_package(animations,w,assets,body,built_sources)
                            if route.endswith('install'):
                                result=install_package(manager,archive,report,built_sources.get('source_zip'))
                                state['workspace']=Workspace(built_sources['cam'],'CAMMoveData.jsfb')
                                startup.manual_cam=True;startup.manual_animations=True
                                animations.open(built_sources['adef'],'wwe.adefs','Forge-built package (just installed)')
                                assets.scan()
                                self.send(result)
                            else:self.send(archive,'application/octet-stream',Path(report['target']).name)
                        elif route=='api/clip-author':
                            import base64
                            from engine.clip_authoring import assemble
                            body=json.loads(data)
                            encoded=body.get('sources',[])
                            if not isinstance(encoded,list) or any(not isinstance(v,str) for v in encoded):
                                raise ValueError('Invalid motion sources')
                            if len(encoded)>32 or sum(len(v) for v in encoded)>64*1024*1024:
                                raise ValueError('Use at most 32 source clips totaling under 48 MiB')
                            sources=[base64.b64decode(v,validate=True) for v in encoded]
                            built=assemble(sources,body.get('segments',[]),body.get('name',''),align_root=body.get('align_root',False),blend_frames=body.get('blend_frames',8),pad_to_frames=body.get('pad_to_frames'),mirror_rig=assets.skeleton_rig(body.get('rig','skel_male_std.jsfb')) if any((s.get('mirror') or s.get('blend_parts')) for s in body.get('segments',[])) else None)
                            self.send(built,'application/octet-stream',body['name']+'.clip')
                        elif route=='api/clip-collection-build':
                            if not get('name','').lower().endswith('.zip'):raise ValueError('Choose a ZIP containing .clip files')
                            built=native_clips.collection_from_zip(data)
                            self.send(built,'application/octet-stream','Freedom_Forge_Custom.clips')
                        elif route=='api/texture-info':self.send(native_media.texture_info(data,get('name','texture.dds')))
                        elif route=='api/texture-convert':
                            name=get('name','texture.dds')
                            if name.lower().endswith('.dds'):
                                content=native_media.dds_to_png(data);ext='.png';mime='image/png'
                            elif name.lower().endswith('.png'):
                                content=native_media.png_to_dds(data);ext='.dds';mime='application/octet-stream'
                            else:raise ValueError('Select .dds or .png')
                            self.send(content,mime,Path(name).stem+ext)
                        elif route=='api/cak-info':self.send(native_media.cak_info(data,get('name','archive.cak')))
                        elif route=='api/foreign-import':
                            from engine.foreign_animation import import_animation
                            state['foreign']=import_animation(data,get('name'),int(get('animation','0')));self.send({'motion':state['foreign']})
                        elif route=='api/foreign-rig':
                            from engine.skel_native import parse_skeleton
                            state['foreign_rig']=parse_skeleton(data);self.send({'bones':state['foreign_rig']['bones']})
                        elif route=='api/foreign-template':
                            from engine.clip_motion import decode_clip
                            decoded=decode_clip(data);state['foreign_template']=bytes(data)
                            rig=state['foreign_rig']
                            if rig is None:
                                try:rig=assets.skeleton_rig(get('rig','skel_male_std.jsfb'));state['foreign_rig']=rig
                                except (ValueError,OSError):pass
                            names={b['hash']:b['name'] for b in rig['bones']} if rig else {}
                            self.send({'frames':decoded['frame_count'],'fps':decoded['sampling_rate'],'bones':[{'hash':t['hash'],'name':names.get(t['hash'],t['hash'])} for t in decoded['tracks']],'rig_ready':rig is not None})
                        elif route=='api/foreign-convert':
                            from engine.foreign_animation import retarget
                            body=json.loads(data)
                            if state['foreign'] is None or state['foreign_template'] is None or state['foreign_rig'] is None:raise ValueError('Load a foreign animation, native template clip, and target game skeleton first')
                            built=retarget(state['foreign'],state['foreign_template'],state['foreign_rig'],body.get('mapping'),body.get('name','99000a000'),body.get('scale',1.))
                            self.send(built,'application/octet-stream',body.get('name','99000a000')+'.clip')
                        elif route=='api/content-auto':
                            self.send(custom_content.autoload(json.loads(data)['kind'],assets,state['workspace'],state['data'],state['database']))
                        elif route=='api/content-donor':self.send(custom_content.load_donor(get('family'),data,get('name')))
                        elif route=='api/content-source':
                            self.send(custom_content.load(get('family'),data,get('name'),get('target') or None))
                        elif route=='api/content-game-source':
                            body=json.loads(data);family=body['family'];selection=body['selection']
                            raw,name=workshops.read_game_source(assets,family,selection)
                            self.send(custom_content.load(family,raw,name,selection['path']))
                        elif route=='api/content-plan':self.send(custom_content.plan(json.loads(data)))
                        elif route=='api/content-guided-plan':
                            body=custom_content.guided_request(json.loads(data))
                            self.send(dict(request=body,plan=custom_content.plan(body)))
                        elif route=='api/content-apply':self.send(custom_content.apply(json.loads(data)))
                        elif route in ('api/content-undo','api/content-redo'):self.send(custom_content.history(route=='api/content-redo'))
                        elif route=='api/content-discard':self.send(custom_content.discard())
                        elif route=='api/content-asset':self.send(custom_content.attach_asset(get('target'),data))
                        elif route=='api/content-prop-asset-bundle':self.send(custom_content.attach_prop_bundle(data))
                        elif route=='api/content-package':self.send(manager.import_zip(custom_content.export(json.loads(data).get('name','Custom content')),'Freedom_Custom_Content.zip'))
                        elif route=='api/content-moveset-import':self.send(custom_content.import_moveset(int(get('owner')),data,json.loads(get('remap','{}'))))
                        elif route=='api/texture-hash':self.send({'hash':f"0x{texture_asset_hash(json.loads(data).get('path')):016x}"})
                        elif route=='api/material-open':
                            state['material']=MaterialWorkspace(data,get('name','material.mtls'));self.send(state['material'].status())
                        elif route in ('api/material-stage','api/material-texture','api/material-undo','api/material-redo'):
                            if not state['material']:raise ValueError('Open a material file first')
                            body=json.loads(data)
                            if route=='api/material-stage':result=state['material'].stage(body['text'])
                            elif route=='api/material-texture':result=state['material'].texture_path(body.get('material'),body.get('property'),body.get('path'))
                            else:result=state['material'].history(route=='api/material-redo')
                            self.send(result)
                        elif route=='api/database-open':
                            state['database']=DatabaseWorkspace(data,get('name','database.'+get('kind')),get('kind'));display_names.set_database(state['database']);self.send(state['database'].status())
                        elif route=='api/database-stage':
                            if not state['database']:raise ValueError('Open a database first')
                            result=state['database'].stage(json.loads(data)['text']);display_names.set_database(state['database']);self.send(result)
                        elif route in ('api/database-undo','api/database-redo'):
                            if not state['database']:raise ValueError('Open a database first')
                            result=state['database'].history(route=='api/database-redo');display_names.set_database(state['database']);self.send(result)
                        elif route=='api/data-open':
                            name=get('name','data.jsfb');candidate=open_data(data,name,workshops.validate_family(name,get('family')));state['data']=candidate;self.send(candidate.status())
                        elif route=='api/props-save':
                            parsed=GameDataWorkspace(data,get('name','PropsSet_Custom.jsfb'),'PROP25')
                            result=prop_workshop.stage_prop_set(manager.profile_directory(),parsed.name,parsed.export(),manager.profile_bakeme())
                            self.send(result)
                        elif route=='api/props-package':
                            parsed=GameDataWorkspace(data,get('name','PropsSet_Custom.jsfb'),'PROP25')
                            name=parsed.name if parsed.name.lower().startswith('propsset_') else 'PropsSet_Custom.jsfb'
                            self.send(manager.artifact(parsed.export(),'Environment/PropsSet/'+name,'Prop set '+name))
                        elif route=='api/hash':
                            value=json.loads(data)['text']
                            if not isinstance(value,str):raise ValueError('Enter text to hash')
                            self.send({'fnv64':f'{fnv1a64(value):016x}','crc32':f'{zlib.crc32(value.encode()):08x}'})
                        elif route=='api/data-tool':
                            self.send(data_tools.operate(state['data'],json.loads(data),manager.directory/'native_backups',state['workspace']))
                        elif route=='api/data-merge-native':
                            self.send(data_tools.merge_native(state['data'],data,manager.directory/'native_backups'))
                        elif route=='api/data-backup-open':
                            restored=data_tools.restore(data);state['data']=restored;self.send(restored.status())
                        elif route=='api/data-operation':self.send(records.operate(state['data'],json.loads(data)))
                        elif route=='api/data-import-project':self.send(records.load_project(state['data'],data))
                        elif route=='api/data-stage':
                            if not state['data']:raise ValueError('Open a data file first')
                            self.send(state['data'].stage(json.loads(data)['text']))
                        elif route in ('api/data-undo','api/data-redo'):
                            if not state['data']:raise ValueError('Open a data file first')
                            self.send(state['data'].history(route=='api/data-redo'))
                        elif route == 'api/edit':
                            self.send(w.apply(json.loads(data)))
                        elif route in ('api/undo', 'api/redo'):
                            self.send(w.history(route == 'api/redo'))
                        else:
                            self.send({'error': 'Unknown endpoint'}, status=404)
            except (ValueError, TypeError, KeyError, IndexError, OverflowError, UnicodeError) as exc:
                self.send({'error': str(exc)}, status=400)
            except Exception as exc:
                self.send({'error': 'Operation failed: ' + str(exc)}, status=500)

        do_GET = route
        do_POST = route

    server = bind_server(Handler,manager,port)
    server.daemon_threads = True
    url = f'http://127.0.0.1:{server.server_port}/{token}/'
    print('Freedom Forge 0.9.9.9.258 — sidebar and magnetic snap repairs', flush=True)
    # Keep the local transport address internal; no port or IP in user-facing output.
    print('Starting the desktop window.' if open_browser else 'Local service ready. Ctrl+C closes it.', flush=True)
    if open_browser:
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:open_window(url,Path(manager.db.get('desktop_cache_path') or manager.directory/'desktop-cache'))
        finally:script_extender.close();server.shutdown();server.server_close();thread.join(timeout=5)
        return
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        script_extender.close();server.server_close()


if __name__ == '__main__':
    p = argparse.ArgumentParser(description='Freedom Forge local desktop workshop')
    p.add_argument('--cam', type=Path)
    p.add_argument('--no-browser', action='store_true')
    p.add_argument('--port', type=int, default=0)
    p.add_argument('--no-animation-index',action='store_true')
    p.add_argument('--animation-index',action='store_true',help='Opt in to background ADEF indexing at startup')
    a = p.parse_args()
    run(a.cam, not a.no_browser, a.port,a.animation_index and not a.no_animation_index)
