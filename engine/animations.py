"""ADEF indexing, exact event inspection and verified native edits."""
import ctypes
import hashlib
import io
import json
import os
import struct
import subprocess
import tempfile
import threading
from pathlib import Path
from zipfile import ZipFile
from engine.workspace import BASE, safe_json
from engine.process_utils import hidden_process_kwargs
from engine.adef import Adef
from engine.bxml import catalog, fnv1a64
from engine.adef_edit import AdefEditMixin
from engine.adef_edit import CLIP_KEYS
from engine.animation_names import labels as animation_labels, record_label

CODEC_SHA256 = '8595a4795f1e0c7f548598f3e2aa528b6be5456c6d934c665182eaecb04156c0'


class AnimationLibrary(AdefEditMixin):
    def __init__(self,cache_directory=None):
        from .animation_cache import AnimationCache
        self.cache=AnimationCache(cache_directory)
        self.temp = tempfile.TemporaryDirectory(prefix='ringside_forge_')
        self.lock = threading.RLock()
        self.codec = None
        self.payload = None
        self.reader = None
        self.index = {}
        self.events = {}
        self.records={};self.numeric_ids={};self.argument_owners={}
        self.group_members={};self._name_cache=None;self._event_catalog_ready=False
        self._preview_metadata_ready=False
        self.edits={};self.edit_undo=[];self.edit_redo=[]
        self.job = {'phase': 'empty', 'progress': 0, 'source': None}
        self.on_ready=None

    def set_codec(self, data):
        if data[:2] == b'PK':
            with ZipFile(io.BytesIO(data)) as z:
                candidates = [n for n in z.namelist() if Path(n).name.lower() == 'oo2core_9_win64.dll']
                if len(candidates) != 1 or z.getinfo(candidates[0]).file_size > 2 * 1024 * 1024:
                    raise ValueError('Choose an archive containing one compatible oo2core_9_win64.dll')
                data = z.read(candidates[0])
        if hashlib.sha256(data).hexdigest() != CODEC_SHA256:
            raise ValueError('This codec version is not supported by this build.')
        with self.lock:
            if self.job['phase'] in ('decoding', 'indexing'):
                raise ValueError('Wait for animation indexing to finish before changing the codec.')
            path = Path(self.temp.name) / 'oo2core_9_win64.dll'
            if not path.exists():
                path.write_bytes(data)
            self.codec = path
        return self.status()

    def status(self):
        with self.lock:
            return dict(self.job, codec_ready=self.codec is not None,changed_states=len(self.edits),
                        platform_supported=os.name == 'nt' or (BASE / 'engine/oodle_bridge').is_file())

    def decode(self, data):
        if len(data) < 24 or data[:4] != b'_rev' or data[8:12] != b'czis' or data[16:20] != b'uzis':
            raise ValueError('Not a revision-6 ADEF container')
        revision, compressed, size = (struct.unpack_from('<I', data, p)[0] for p in (4, 12, 20))
        if revision != 6 or compressed != len(data)-24 or not 0 < size <= 512*1024*1024:
            raise ValueError('Invalid or unsupported ADEF revision, size, or compressed length')
        if self.codec is None:
            raise ValueError('Animation codec not found. Connect your game folder or choose a compatible codec.')
        if os.name == 'nt':
            dll = ctypes.CDLL(str(self.codec))
            fn = dll.OodleLZ_Decompress
            ptr, i64, i32 = ctypes.c_void_p, ctypes.c_int64, ctypes.c_int
            fn.argtypes = [ptr,i64,ptr,i64,i32,i32,i32,ptr,i64,ptr,ptr,ptr,i64,i32]
            fn.restype = i64
            source = ctypes.create_string_buffer(data[24:])
            target = ctypes.create_string_buffer(size+64)
            result = fn(source,compressed,target,size,1,0,0,None,0,None,None,None,0,3)
            if result != size:
                raise ValueError('Codec returned an incorrect decoded size')
            return target.raw[:size]
        bridge = BASE / 'engine/oodle_bridge'
        if not bridge.is_file():
            raise ValueError('ADEF decoding needs Windows, or the optional Linux codec bridge built from source.')
        source, target = Path(self.temp.name)/'source.adefs', Path(self.temp.name)/'payload.bin'
        source.write_bytes(data)
        result = subprocess.run([str(bridge),str(self.codec),'decode',str(source),str(target)],capture_output=True,timeout=180,**hidden_process_kwargs())
        if result.returncode:
            raise ValueError('Codec failed: ' + result.stderr.decode(errors='replace')[-500:])
        payload = target.read_bytes()
        if len(payload) != size:
            raise ValueError('Decoded size mismatch')
        return payload

    def open(self, data, name, location=None):
        with self.lock:
            if self.job['phase'] in ('decoding', 'indexing'):
                raise ValueError('An ADEF file is already being indexed.')
            if not self.codec:
                raise ValueError('Choose a compatible animation codec before opening an ADEF file.')
            # location: a readable description of where the file came from.
            self.job = {'phase':'decoding','progress':0,'source':Path(name).name,'location':location or str(name)}
        threading.Thread(target=self._index, args=(bytes(data),), daemon=True).start()
        return self.status()

    def encode(self,payload):
        if os.name=='nt':
            dll=ctypes.CDLL(str(self.codec));fn=dll.OodleLZ_Compress
            ptr,i64,i32=ctypes.c_void_p,ctypes.c_int64,ctypes.c_int
            fn.argtypes=[i32,ptr,i64,ptr,i32,ptr,ptr,ptr,ptr,i64];fn.restype=i64
            source=ctypes.create_string_buffer(payload);target=ctypes.create_string_buffer(len(payload)*2+1048576)
            size=fn(8,source,len(payload),target,4,None,None,None,None,0)
            if size<=0 or size>len(target):raise ValueError('Oodle compression failed')
            import struct
            return b'_rev'+struct.pack('<I',6)+b'czis'+struct.pack('<I',size)+b'uzis'+struct.pack('<I',len(payload))+target.raw[:size]
        bridge=BASE/'engine/oodle_bridge'
        if not bridge.is_file():raise ValueError('Build the optional Linux codec bridge first')
        source,target=Path(self.temp.name)/'edited_payload.bin',Path(self.temp.name)/'edited.adefs'
        source.write_bytes(payload)
        result=subprocess.run([str(bridge),str(self.codec),'encode',str(source),str(target)],capture_output=True,timeout=180,**hidden_process_kwargs())
        if result.returncode:raise ValueError('Codec compression failed: '+result.stderr.decode(errors='replace')[-500:])
        return target.read_bytes()

    def _index(self, data):
        try:
            cached=self.cache.load(data)
            if cached:
                payload,meta=cached;r=Adef(payload);r.prefix()
                records={int(k):v for k,v in meta['records'].items()}
                if any(not isinstance(v.get('name'),str) or not 0<=v['offset']<v['end']<=len(payload) for v in records.values()):raise ValueError('Invalid cached index bounds')
                index={}
                for rec in records.values():index.setdefault(fnv1a64(rec['name']),[]).append(rec)
                with self.lock:
                    self.payload,self.reader,self.index=payload,r,index
                    self.records=records;self.events={int(k):v for k,v in meta['events'].items()}
                    self.numeric_ids={int(k):set(v) for k,v in meta['numeric_ids'].items()}
                    self.argument_owners={int(k):set(v) for k,v in meta['argument_owners'].items()}
                    self.group_members={int(k):tuple(v) for k,v in meta['group_members'].items()};self._name_cache=None;self._actor_cache=None;self._preview_metadata_ready=bool(meta.get('preview_metadata_ready', False));self._event_catalog_ready=self._preview_metadata_ready
                    self.original_container=data;self.edits={};self.edit_undo=[];self.edit_redo=[]
                    self.job.update(meta['counts'],phase='ready',progress=100,sha256=self.cache.key(data),cache_hit=True)
                if callable(self.on_ready):
                    try:self.on_ready()
                    except (ValueError,OSError) as exc:
                        with self.lock:self.job['clip_catalog_warning']=str(exc)[:300]
                return
            payload = self.decode(data)
            r = Adef(payload)
            r.prefix()
            # Preview event catalogs are deliberately not built during ADEF opening.
            events = {}
            index, states, groups, total_events = {}, 0, 0, 0
            records,numeric_ids,argument_owners,group_members={},{},{},{}
            with self.lock:
                self.job.update(phase='indexing', definitions=r.definition_count)
            for definition in r.definitions():
                for kind in ('states','groups'):
                    for ordinal,node in enumerate(definition[kind]):
                        name=node['name']
                        if not isinstance(name,str):
                            continue
                        rec={'name':name,'kind':kind[:-1],'offset':node['offset'],'end':node['end'],
                             'definition':definition['index'],'ordinal':ordinal,'event_count':len(node.get('events',[]))}
                        if kind=='states':
                            values={}
                            for v in node['data']['kv']:values.setdefault(v['id'],v['value'])
                            rec['clip']={label:values.get(key) for label,key in CLIP_KEYS.items()}
                        else:group_members[node['offset']]=tuple(node['members'])
                        # Do not recursively crawl every nested state tree at startup.
                        # Exact links and event arguments are decoded from the selected
                        # state on demand by node()/inspect().
                        rec['commands']=[]
                        rec['link_hashes']=[]
                        records[node['offset']]=rec
                        index.setdefault(fnv1a64(name),[]).append(rec)
                        if kind=='states':
                            states+=1;total_events+=len(node['events'])
                        else:
                            groups+=1
                if definition['index']%500==0:
                    with self.lock:
                        self.job['progress']=round(100*(definition['index']+1)/r.definition_count)
            if r.pos != len(payload):
                raise ValueError('ADEF index did not consume the entire decoded payload')
            with self.lock:
                self.payload,self.reader,self.index,self.events=payload,r,index,events
                self.records,self.numeric_ids,self.argument_owners=records,numeric_ids,argument_owners
                self.group_members=group_members;self._name_cache=None
                self._event_catalog_ready=False;self._preview_metadata_ready=False
                self.original_container=data;self.edits={};self.edit_undo=[];self.edit_redo=[]
                self.job.update(phase='ready',progress=100,states=states,groups=groups,events=total_events,
                                sha256=hashlib.sha256(data).hexdigest(),cache_hit=False)
            if callable(self.on_ready):
                try:self.on_ready()
                except (ValueError,OSError) as exc:
                    with self.lock:self.job['clip_catalog_warning']=str(exc)[:300]
            def persist_index():
              try:
                self.cache.save(data,payload,{'records':records,'events':events,'group_members':group_members,
                    'numeric_ids':{k:list(v) for k,v in numeric_ids.items()},'argument_owners':{k:list(v) for k,v in argument_owners.items()},
                    'counts':{'definitions':r.definition_count,'states':states,'groups':groups,'events':total_events},'preview_metadata_ready':False})
              except OSError as cache_error:
                with self.lock:self.job['cache_warning']=str(cache_error)
            threading.Thread(target=persist_index,daemon=True,name='forge-adef-cache-save').start()
        except Exception as exc:
            with self.lock:
                self.job.update(phase='error',error=str(exc),progress=0)

    def ensure_event_catalog(self):
        """Load command labels without decoding event bodies from every state."""
        with self.lock:
            self.ready()
            if self._event_catalog_ready:
                return
            events={}
            for chunk in self.reader.xml_chunks:
                if chunk['tag']=='tnve':
                    for root in chunk['roots']:
                        for ev in catalog(root):
                            if ev.get('Id'):
                                events[fnv1a64(ev['Id'])]=ev
            self.events=events
            self._event_catalog_ready=True

    def ensure_preview_metadata(self):
        """Build global numeric-ID and argument-owner indexes for command creation/export."""
        with self.lock:
            self.ready()
            if self._preview_metadata_ready:
                return
            self.ensure_event_catalog()
            numeric_ids={}; argument_owners={}
            # Global ownership is needed for safe command creation and export,
            # but ordinary inspection only materializes the selected state.
            for record in self.records.values():
                if record['kind']!='state':continue
                for event in self.node(record)['events']:
                    numeric_ids.setdefault(event['hash'],set()).add(event['id'])
                    for i in event['arg_indices']:
                        argument_owners.setdefault(i,set()).add(event['hash'])
            self.numeric_ids=numeric_ids
            self.argument_owners=argument_owners
            self._preview_metadata_ready=True

    def node(self, record):
        parser=Adef(self.payload,record['offset'])
        node=parser.state() if record['kind']=='state' else parser.group()
        if parser.pos!=record['end']:
            raise ValueError('Indexed animation boundaries no longer match')
        return node

    def browser_node(self,offset,workspace):
        """ADEF state details joined by exact 64-bit CAM hash. Read-only."""
        self.ensure_event_catalog()
        with self.lock:
            self.ready()
            record=self.records.get(offset)
            if record is None:raise ValueError('Unknown indexed animation offset')
            h=fnv1a64(record['name'])
            node=self.node(record)
            clip={}
            if record['kind']=='state':
                clip=self.edits[offset]['clip'] if offset in self.edits else self.event_document(node)['clip']
            # A move's full 64-bit anim_node_hash, not its name or index, is
            # the identity bridge. Multiple CAM moves may share a definition.
            moves=[workspace.summary(i) for i,r in enumerate(workspace.rows)
                   if r.get('anim_node_hash')==h]
            label=record_label(self,record,animation_labels(self,workspace))
            related=[workspace.summary(i) for i in label['move_indices']
                     if workspace.rows[i].get('anim_node_hash')!=h]
            # Resolve event IDs and trigger metadata via the same read-only
            # inspector as the Animation workshop. Trigger floats remain raw.
            linked=self.inspect(f'{h:016x}')
            matches=[n for n in linked['nodes'] if n['offset']==offset]
            event_rows=matches[0].get('events',[]) if matches else []
            return {'event_rows':event_rows,'name':record['name'],'offset':offset,'kind':record['kind'],
                    'definition':record['definition'],'hash':f'{h:016x}',
                    'clip':clip,'source':self.job['source'],
                    'events':len(node.get('events',[])),
                    'moves':moves,
                    'related_moves':related,**label,
                    'preview_states':self.preview_states(offset) if record['kind']=='group' else [],
                    'actors':self.preview_actors(offset,workspace),
                    'editable':True,'motion_decoded':False,
                    'motion_status':'Forge automatically resolves this definition to a header-confirmed native motion source.'}

    def preview_actors(self,offset,workspace=None):
        self.ensure_event_catalog()
        from .animation_actors import paired_records,actor_role
        record=self.records[offset]
        if record['kind']=='group':
            states=self.preview_states(offset)
            if not states:return []
            record=self.records[states[0]['offset']]
        resolved=animation_labels(self,workspace);actors=[]
        for r in paired_records(self,record):
            clip=self.edits.get(r['offset'],{}).get('clip',r.get('clip',{}))
            if clip.get('clip_name'):
                placement={'reference_bone':'J_Opponent','docking':[]}
                native=self.node(r)
                for ev in native['events']:
                    meta=self.events.get(ev['hash'],{})
                    if meta.get('Id')!='StartDock':continue
                    argument_names={fnv1a64(a['Id']):a['Id'] for a in meta.get('arguments',[])}
                    values={argument_names.get(self.reader.args[i]['hash'],hex(self.reader.args[i]['hash'])):self.reader.args[i]['value'] for i in ev['arg_indices']}
                    placement['docking'].append(dict(frame=min((t[1] for t in ev['triggers']),default=0),arguments=values))
                actors.append(dict(offset=r['offset'],name=r['name'],role=actor_role(r,self.edits),placement=placement,**clip,**record_label(self,r,resolved)))
        return actors

    def preview_states(self,offset):
        """Follow stored group members to playable states, in member order."""
        from collections import deque
        pending=deque([offset]);seen=set();result=[]
        while pending:
            current=pending.popleft()
            if current in seen:continue
            seen.add(current);record=self.records[current]
            if record['kind']=='state':
                clip=self.edits.get(current,{}).get('clip',record.get('clip',{}))
                if clip.get('clip_name'):result.append(dict(offset=current,name=record['name'],**clip))
            else:
                members=self.group_members.get(current)
                if members is None:members=self.node(record)['members']
                members=self.edits.get(current,{}).get('structure',{}).get('members',members)
                for member in members:pending.extend(r['offset'] for r in self.index.get(member,[]))
        return result

    def inspect(self, node_hash, workspace=None):
        if self.status()['phase']=='ready':self.ensure_event_catalog()
        with self.lock:
            if self.job['phase']!='ready':
                return {'status':self.status(),'nodes':[]}
            records=self.index.get(int(node_hash,16),[])
            resolved=animation_labels(self,workspace)
            nodes=[]
            for record in records:
                node=self.node(record)
                item=dict(record)
                if workspace is not None:item.update(record_label(self,record,resolved))
                if record['kind']=='group':
                    members=self.edits.get(record['offset'],{}).get('structure',{}).get('members',node['members'])
                    if record['offset'] in self.edits:item['edited']=True
                    item['members']=[{'hash':f'{h:016x}','names':[m['name'] for m in self.index.get(h,[])]} for h in members]
                else:
                    item['framecount']=next((v['value'] for v in node['data']['kv'] if v['id']=='78d548c7'),None)
                    item['events']=[]
                    for event in node['events']:
                        meta=self.events.get(event['hash'],{})
                        arguments={fnv1a64(a['Id']):a.get('Name',a['Id']) for a in meta.get('arguments',[]) if a.get('Id')}
                        args=[]
                        for i in event['arg_indices']:
                            arg=self.reader.args[i]
                            args.append({'name':arguments.get(arg['hash'],f"0x{arg['hash']:016x}"),
                                         'type':arg['type'],'value':arg['value']})
                        item['events'].append({'name':meta.get('Id',f"0x{event['hash']:016x}"),'id':event['id'],
                                               'hash':f"{event['hash']:016x}", 'triggers':[{'hash':f'{h:016x}','value':v} for h,v in event['triggers']],
                                               'args':args})
                    if record['offset'] in self.edits:
                        draft=self.edits[record['offset']];item['framecount']=draft['clip']['framecount'];item['edited']=True;item['events']=[]
                        for ev in draft['events']:
                            meta=self.events.get(ev['value0'],{});labels={fnv1a64(a['Id']):a.get('Name',a['Id']) for a in meta.get('arguments',[]) if a.get('Id')}
                            item['events'].append({'name':meta.get('Id',f"0x{ev['value0']:016x}"),'id':ev['value1'],'hash':f"{ev['value0']:016x}",
                                                   'triggers':[{'hash':f"{t['hash']:016x}",'value':t['value']} for t in ev['triggers']],
                                                   'args':[{'name':labels.get(a['guid'],f"0x{a['guid']:016x}"),'type':a['type'],'value':a['value']} for a in ev['args']]})
                for event in item.get('events',[]):self._describe_event(event)
                nodes.append(item)
            return safe_json({'status':self.status(),'nodes':nodes})

    def _describe_event(self,event):
        """Add the game's own catalog text (the ADEF 'tnve' event catalog):
        display name, category, description, and each argument's meaning.
        Hash-valued arguments that name an animation node are resolved."""
        meta=self.events.get(int(event['hash'],16),{})
        if meta.get('Name') and meta['Name']!=event['name']:event['label']=meta['Name']
        for key,field in (('Description','description'),('Category','category')):
            if meta.get(key):event[field]=meta[key]
        by_name={(a.get('Name') or a.get('Id')):a for a in meta.get('arguments',[])}
        for arg in event.get('args',[]):
            info=by_name.get(arg['name'],{})
            if info.get('Description'):arg['description']=info['Description']
            if info.get('Type'):arg['kind']=info['Type']
            value=arg.get('value')
            if isinstance(value,int) and value>0xffffffff and value in self.index:
                arg['resolved']=self.index[value][0]['name']
            elif isinstance(value,int) and value>0xffffffff:
                from .animation_routing import hash_name
                name=hash_name(value)
                if name:arg['named']=name
