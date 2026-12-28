"""Native event/clip-property edits with full binary and codec verification."""
import copy
import json
import math
import struct
from engine.adef import Adef, KV_BOOL, KV_INT, KV_HASH, KV_FLOAT, KV_STRING
from engine.bxml import fnv1a64
from engine import adef_structures as structures

CLIP_KEYS={'framecount':'78d548c7','playback_rate':'c8b22c04','crop_start':'19981a6f','crop_end':'4c980dcf','clip_name':'be83f7fd'}
def pack(fmt,*values):return struct.pack('<'+fmt,*values)
def cstr(value):
    b=value.encode('utf-8')+b'\0';return pack('I',len(b))+b
def fp32(value):
    value=float(value)
    if not math.isfinite(value):raise ValueError('Trigger/float values must be finite')
    return struct.unpack('<f',pack('f',value))[0]
def integer(value,bits=64):
    if isinstance(value,str):value=int(value,0) if value.lower().startswith('0x') else int(value)
    if type(value) is not int or not 0<=value<2**bits:raise ValueError('Integer outside its stored range')
    return value
def argument(arg):
    guid=integer(arg['guid']);kind=integer(arg['type'],8);value=arg['value']
    if kind==1:
        if value in (True,1,'true','True','1'):value=1
        elif value in (False,0,'false','False','0'):value=0
        else:raise ValueError('Boolean argument must be true or false')
    elif kind==2:
        if isinstance(value,str):value=int(value,0) if value.lower().startswith(('0x','-0x')) else int(value)
        if type(value) is not int:raise ValueError('Integer arguments must be whole numbers')
        pack('i',value)
    elif kind==3:value=fp32(value)
    elif kind==4:
        if not isinstance(value,str):raise ValueError('String argument must be text')
    elif kind==5:value=integer(value)
    else:raise ValueError('Unsupported argument type')
    return {'hash':guid,'type':kind,'value':value}
def arg_bytes(arg):
    kind,value=arg['type'],arg['value'];return pack('QB',arg['hash'],kind)+(cstr(value) if kind==4 else pack({1:'B',2:'i',3:'f',5:'Q'}[kind],value))

# Undo/redo store only the states an edit touched: {offset: previous document,
# or _ABSENT if the state was unedited}. Staged documents are always replaced,
# never mutated in place, so entries can hold references instead of deep copies.
# A full-dictionary snapshot per edit grew to gigabytes over thousands of edits.
_ABSENT=object()
UNDO_LIMIT=50


class AdefEditMixin:
    def list_states(self,query='',offset=0,limit=100,kind='',workspace=None,role='',named=False,edited=False,category=None,part=''):
        with self.lock:
            self.ready()
            if not isinstance(query,str) or len(query)>256:raise ValueError('Invalid animation search')
            if kind not in ('','state','group'):raise ValueError('Invalid animation type')
            if type(offset) is not int or offset<0 or offset>10000000:raise ValueError('Invalid animation page')
            if type(limit) is not int or not 1<=limit<=100:raise ValueError('Invalid page size')
            from engine.animation_names import labels,catalog_label,is_named_move
            resolved=labels(self,workspace)
            from engine.animation_actors import actor_role
            if role not in ('','attacker','defender','other'):raise ValueError('Invalid actor filter')
            q=query.casefold().strip();rows=[]
            for r in self.records.values():
                if kind and r['kind']!=kind:continue
                actor=actor_role(r,self.edits)
                if role and actor!=role:continue
                if edited and r['offset'] not in self.edits:continue
                label=catalog_label(self,r,resolved,workspace)
                if category is not None and category not in label['cam_categories']:continue
                if part and part not in label['motion_parts']:continue
                if named and not (workspace and any(
                    is_named_move(workspace.rows[i].get('name'))
                    for i in label['move_indices'])):continue
                clip=self.edits.get(r['offset'],{}).get('clip',r.get('clip',{}))
                if q and q not in r['name'].casefold() and q not in str(r['definition']) and q not in label['animation_name'].casefold() and q not in str(clip.get('clip_name') or '').casefold():continue
                rows.append(dict(r,edited=r['offset'] in self.edits,hash=f"{fnv1a64(r['name']):016x}",role=actor,**label))
            rows.sort(key=lambda r:(r['name'].casefold(),r['definition'],r['offset']))
            return {'total':len(rows),'offset':offset,'rows':rows[offset:offset+limit]}

    def discard_edits(self):
        """Clear event and structure overrides; keep the loaded ADEF unchanged."""
        with self.lock:
            self.edits.clear()
            self.edit_undo.clear()
            self.edit_redo.clear()
            return self.status()

    def animation_project(self):
        with self.lock:
            self.ready();return json.dumps({'format':'ringside-forge-adef-project','version':1,'source_sha256':self.job['sha256'],
                                           'edits':[{'offset':o,'document':d} for o,d in self.edits.items()]},indent=2).encode()

    def load_animation_project(self,text):
        with self.lock:
            self.ready();p=json.loads(text)
            if p.get('format')!='ringside-forge-adef-project' or p.get('version')!=1 or p.get('source_sha256')!=self.job['sha256']:raise ValueError('Open the identical original ADEF source for this project')
            edits={}
            for edit in p['edits']:
                offset=int(edit['offset'])
                if offset in edits or offset not in self.records:raise ValueError('Invalid animation project offset')
                edits[offset]=self.validate_document(offset,edit['document'])
            self._commit_edits({o:edits.get(o,_ABSENT) for o in set(self.edits)|set(edits)})
            return {'changed_states':len(edits)}

    def _commit_edits(self,changes):
        """Apply {offset: document or _ABSENT} as one undoable step."""
        undo={}
        for offset,document in changes.items():
            prior=self.edits.get(offset,_ABSENT)
            if prior is document or (prior is not _ABSENT and document is not _ABSENT and prior==document):continue
            undo[offset]=prior
            if document is _ABSENT:self.edits.pop(offset,None)
            else:self.edits[offset]=document
        if undo:
            self.edit_undo.append(undo);del self.edit_undo[:-UNDO_LIMIT];self.edit_redo.clear()
        return bool(undo)

    def _swap_edits(self,entry):
        """Apply a history entry and return its inverse."""
        inverse={}
        for offset,document in entry.items():
            inverse[offset]=self.edits.get(offset,_ABSENT)
            if document is _ABSENT:self.edits.pop(offset,None)
            else:self.edits[offset]=document
        return inverse

    def ready(self):
        if self.job['phase']!='ready':raise ValueError('Finish loading your animation source first')

    def event_document(self,node):
        if 'events' not in node:return {'format':'ringside-forge-group','version':1,'state':node['name'],'structure':structures.public(node)}
        events=[]
        for e in node['events']:
            args=[]
            for i in e['arg_indices']:
                a=self.reader.args[i];v=a['value'];v=('true' if v else 'false') if a['type']==1 else str(v)
                args.append({'guid':a['hash'],'type':a['type'],'value':v})
            events.append({'flag':bool(e['flag']) if e['flag'] in (0,1) else e['flag'],'value0':e['hash'],'value1':e['id'],
                           'value2':e.get('value3',0),'value3':e.get('value4',0),'args':args,
                           'triggers':[{'hash':h,'value':v} for h,v in e['triggers']]})
        clip={label:next((v['value'] for v in node['data']['kv'] if v['id']==key),None) for label,key in CLIP_KEYS.items()}
        return {'format':'ringside-forge-animation','version':1,'state':node['name'],'events':events,'clip':clip,'structure':structures.public(node)}

    def editable(self,offset):
        with self.lock:
            self.ready();record=self.records.get(int(offset))
            if not record:raise ValueError('Choose an indexed animation node')
            offset=int(offset);node=self.node(record)
            document=self.edits[offset] if offset in self.edits else self.event_document(node)
            return {'offset':int(offset),'kind':record['kind'],'name':node['name'],'changed':int(offset) in self.edits,
                    'text':json.dumps(document,ensure_ascii=False,indent=2),'undo':len(self.edit_undo),'redo':len(self.edit_redo)}

    def validate_document(self,offset,document):
        record=self.records[int(offset)];node=self.node(record)
        if 'states' in document:
            matches=[s for s in document['states'] if str(s.get('kv',{}).get('3746237326'))==node['name']]
            if len(matches)!=1:raise ValueError('Imported DEF_FULL must contain exactly one matching state')
            document={'state':node['name'],'events':matches[0]['events'],'clip':self.event_document(node)['clip'],'structure':structures.from_def(matches[0],structures.public(node))}
        if document.get('state')!=node['name']:raise ValueError('This event document belongs to another state')
        if record['kind']=='group':
            return {'format':'ringside-forge-group','version':1,'state':node['name'],'structure':structures.canonical('group',node['name'],document.get('structure',structures.public(node)))}
        structure=document.get('structure',structures.public(node))
        events=document.get('events')
        if not isinstance(events,list) or len(events)>100000:raise ValueError('Invalid event list')
        clean=[]
        for e in events:
            flag=e['flag'];flag=int(flag) if type(flag) is bool else integer(flag,8)
            if flag and (integer(e.get('value2',0),32) or integer(e.get('value3',0))):raise ValueError('Conditional extra values require flag=false')
            args=[argument(a) for a in e['args']]
            clean.append({'flag':flag,'value0':integer(e['value0']),'value1':integer(e['value1'],32),
                          'value2':integer(e.get('value2',0),32),'value3':integer(e.get('value3',0)),
                          'args':[{'guid':a['hash'],'type':a['type'],'value':('true' if a['value'] else 'false') if a['type']==1 else str(a['value'])} for a in args],
                          'triggers':[{'hash':integer(t['hash']),'value':fp32(t['value'])} for t in e['triggers']]})
        structure=structures.canonical('state',node['name'],structure)
        original_clip=self.event_document(node)['clip'];changes=document.get('clip',{})
        if not isinstance(changes,dict) or set(changes)-set(CLIP_KEYS):raise ValueError('Unsupported clip property')
        clip={label:next((v['value'] for v in structure['data']['kv'] if v['id']==key),None) for label,key in CLIP_KEYS.items()}
        for label,value in changes.items():
            original=original_clip[label]
            if value==original:continue
            if original is None:raise ValueError('Cannot invent an absent clip property: '+label)
            if label=='framecount':value=integer(value,32)
            elif label=='clip_name':
                if not isinstance(value,str):raise ValueError('Clip name must be text')
            else:value=fp32(value)
            if clip[label]!=original and clip[label]!=value:raise ValueError('Clip and structure contain conflicting values')
            item=next((v for v in structure['data']['kv'] if v['id']==CLIP_KEYS[label]),None)
            if item is None:raise ValueError('Clip property was removed from the structure')
            item['value']=value;clip[label]=value
        return {'format':'ringside-forge-animation','version':1,'state':node['name'],'events':clean,'clip':clip,'structure':structure}

    def stage_events(self,offset,text):
        with self.lock:
            self.ready();offset=int(offset)
            if offset not in self.records:raise ValueError('Unknown animation node')
            document=self.validate_document(offset,json.loads(text))
            original=self.validate_document(offset,self.event_document(self.node(self.records[offset])))
            self._commit_edits({offset:_ABSENT if document==original else document})
            return self.editable(offset)

    def import_jsons(self,files):
        """Validate the complete batch before committing one undoable edit."""
        with self.lock:
            self.ready()
            if not isinstance(files,list) or not 1<=len(files)<=200:raise ValueError('Select 1–200 JSON files')
            planned={}
            records_by_name={}
            for record in self.records.values():
                records_by_name.setdefault(record['name'],[]).append(record)
            for file in files:
                label=str(file.get('name','JSON'))
                try:
                    document=json.loads(file['text'])
                    if not isinstance(document,dict):raise ValueError('Expected a definition object')
                    docs=[{'states':[state]} for state in document['states']] if 'states' in document else [document]
                    for doc in docs:
                        name=str(doc['states'][0].get('kv',{}).get('3746237326','')) if 'states' in doc else doc.get('state')
                        choices=records_by_name.get(name,())
                        if len(choices)!=1:raise ValueError('Definition '+str(name)+' must match exactly one loaded node; found '+str(len(choices)))
                        offset=choices[0]['offset']
                        if offset in planned:raise ValueError('Duplicate definition in batch: '+name)
                        planned[offset]=self.validate_document(offset,doc)
                except (ValueError,KeyError,TypeError,IndexError) as exc:raise ValueError(label+': '+str(exc)) from exc
            if not planned:raise ValueError('Selected JSONs contain no definitions')
            changes={}
            for offset,document in planned.items():
                original=self.validate_document(offset,self.event_document(self.node(self.records[offset])))
                changes[offset]=_ABSENT if document==original else document
            self._commit_edits(changes)
            return {'files':len(files),'definitions':len(planned),'changed_states':len(self.edits)}

    def event_history(self,redo=False):
        with self.lock:
            source,dest=(self.edit_redo,self.edit_undo) if redo else (self.edit_undo,self.edit_redo)
            if source:dest.append(self._swap_edits(source.pop()))
            return {'changed_states':len(self.edits),'undo':len(self.edit_undo),'redo':len(self.edit_redo)}

    def add_command(self,offset,command,frame):
        self.ensure_preview_metadata()
        with self.lock:
            document=json.loads(self.editable(offset)['text'])
            if 'events' not in document:raise ValueError('Groups do not contain timeline events')
            h=fnv1a64(command);meta=self.events.get(h)
            ids=self.numeric_ids.get(h,set())
            if not meta or len(ids)!=1:raise ValueError('This command has no unique measured numeric ID in the loaded source')
            args=[]
            kinds={'bool':1,'int':2,'enum':2,'float':3,'string':4,'hash':5}
            for a in meta.get('arguments',[]):
                kind=kinds.get(a.get('Type','').lower())
                if kind is None:raise ValueError('Unsupported command argument type '+a.get('Type',''))
                args.append({'guid':fnv1a64(a['Id']),'type':kind,'value':a.get('DefaultValue','' if kind==4 else 'false' if kind==1 else '0')})
            # Use an actual stored timeline trigger, rather than guessing a label/hash.
            original=self.node(self.records[int(offset)])
            triggers=[t[0] for e in original['events'] for t in e['triggers']]
            if not triggers:raise ValueError('This state has no observed trigger hash; choose one explicitly in its event JSON')
            document['events'].append({'flag':True,'value0':h,'value1':next(iter(ids)),'value2':0,'value3':0,
                                       'args':args,'triggers':[{'hash':triggers[0],'value':fp32(frame)}]})
            return self.stage_events(offset,json.dumps(document))

    def native_catalog(self):
        self.ensure_preview_metadata()
        with self.lock:
            self.ready();return [{'id':e['Id'],'name':e.get('Name',e['Id']),'category':e.get('Category',''),
                                 'numeric_ids':sorted(self.numeric_ids.get(h,set())),
                                 'native_add':all(a.get('Id') and a.get('Type','').lower() in ('bool','int','enum','float','string','hash') for a in e.get('arguments',[]))} for h,e in self.events.items()]

    def export_adef(self):
        with self.lock:
            self.ready()
            if not self.edits:return self.original_container
            self.ensure_preview_metadata()
            args=copy.deepcopy(self.reader.args);cmds=list(self.reader.cmds);newargs=[];owners={}
            def key(a):return arg_bytes(a)
            arg_lookup={}
            for i,a in enumerate(args):arg_lookup.setdefault(key(a),[]).append(i)
            def index_arg(a,owner,preferred=None):
                k=key(a)
                if preferred is not None and key(args[preferred])==k:return preferred
                candidates=arg_lookup.get(k,[])
                matching=[i for i in candidates if owner in self.argument_owners.get(i,set()) or owner in owners.get(i,set()) or i<len(cmds) and cmds[i]==owner]
                if matching:return matching[0]
                if len(args)>=65536:raise ValueError('The ADEF argument pool is full')
                i=len(args);args.append(a);newargs.append((a,owner));arg_lookup.setdefault(k,[]).append(i)
                self_owners=owners.setdefault(i,set());self_owners.add(owner)
                return i
            patches=[]
            for offset,document in self.edits.items():
                record=self.records[offset];node=self.node(record)
                if record['kind']=='group':
                    patches.append((node['offset'],node['end'],structures.group(node['name'],document['structure'])));continue
                events=b'tnve'+pack('I',len(document['events']))
                for event_index,e in enumerate(document['events']):
                    events+=pack('QIB',e['value0'],e['value1'],e['flag'])
                    if not e['flag']:events+=pack('IQ',e['value2'],e['value3'])
                    events+=b'girt'+pack('I',len(e['triggers']))+b''.join(pack('Qf',t['hash'],t['value']) for t in e['triggers'])
                    prior=node['events'][event_index] if event_index<len(node['events']) else None
                    if prior and (prior['hash'],prior['id'])!=(e['value0'],e['value1']):prior=None
                    indexes=[index_arg(argument(a),e['value0'],prior['arg_indices'][i] if prior and i<len(prior['arg_indices']) else None) for i,a in enumerate(e['args'])]
                    events+=b'sgra'+pack('I',len(indexes))+b''.join(pack('H',i) for i in indexes)
                patches.append((node['offset'],node['end'],structures.state(document['structure'])+events))
            if newargs:
                if len(cmds)>len(self.reader.args):raise ValueError('Command pool exceeds the argument pool; load another source or keep existing argument values')
                arg_header=self.reader.xml_chunks[-1]['end'];cmd_header=self.reader.args[-1]['end'] if self.reader.args else arg_header+8
                cmd_end=cmd_header+8+8*len(cmds)
                # Preserve existing command slots. Extend missing tail slots only when
                # the actual source has a unique command owner for that argument.
                while len(cmds)<len(self.reader.args):
                    owner=self.argument_owners.get(len(cmds),set())
                    if len(owner)!=1:raise ValueError('This source has an ambiguous command-pool tail; load another source or keep existing argument values')
                    cmds.append(next(iter(owner)))
                cmds.extend(owner for a,owner in newargs)
                prefix=self.payload[:arg_header]+b'sgra'+pack('I',len(args))+self.payload[arg_header+8:cmd_header]+b''.join(arg_bytes(a) for a,o in newargs)
                prefix+=b'sdmc'+pack('I',len(cmds))+b''.join(pack('Q',h) for h in cmds)
                patches.append((0,cmd_end,prefix))
            patches.sort();parts=[];pos=0
            for start,end,raw in patches:
                if start<pos:raise ValueError('Overlapping animation edits')
                parts.extend((self.payload[pos:start],raw));pos=end
            parts.append(self.payload[pos:]);payload=b''.join(parts)
            verify=Adef(payload);verify.prefix();seen={}
            edited_locations={(self.records[o]['definition'],self.records[o]['kind'],self.records[o]['ordinal']):o for o in self.edits}
            for d in verify.definitions():
                for kind in ('state','group'):
                    for ordinal,node in enumerate(d[kind+'s']):
                        o=edited_locations.get((d['index'],kind,ordinal))
                        if o is None:continue
                        wanted=self.edits[o]
                        if structures.public(node)!=wanted['structure']:raise ValueError('Animation structure round-trip failed')
                        if kind=='state':
                            actual=[]
                            for e in node['events']:
                                actual.append((e['hash'],e['id'],e['flag'],e.get('value3',0),e.get('value4',0),e['triggers'],[arg_bytes(verify.args[i]) for i in e['arg_indices']]))
                            expected=[]
                            for e in wanted['events']:
                                expected.append((e['value0'],e['value1'],e['flag'],e['value2'] if not e['flag'] else 0,e['value3'] if not e['flag'] else 0,[(t['hash'],t['value']) for t in e['triggers']],[arg_bytes(argument(a)) for a in e['args']]))
                            if actual!=expected:raise ValueError('Event round-trip verification failed')
                        seen[o]=True
            if verify.pos!=len(payload) or len(seen)!=len(self.edits):raise ValueError('Complete ADEF verification failed')
            result=self.encode(payload)
            if self.decode(result)!=payload:raise ValueError('Compressed ADEF round-trip verification failed')
            return result
