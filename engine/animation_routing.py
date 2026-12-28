"""Read-only ADEF routing map: where an animation node routes and what routes to it.

Every link below was confirmed against the shipped WWE 2K26 ADEF: each hash
in these fields names another state or group in the same file.
  group members          -> the variants a group can play
  group selectors        -> how a variant is chosen (weights, ranges, inputs),
                            optionally only when coming from specific nodes
  state sync             -> the paired animation (attacker <-> defender)
  state tovr (73edde33)  -> a transition into another node
Staged edits are honoured: an edited node's structure replaces the original.
"""
import re
from engine.animation_names import labels as animation_labels, record_label
from engine.bxml import fnv1a64

SELECTOR_KINDS={
    '4bff8647':'Random (weighted)',
    'eb7ad409':'By value range',
    '2f05210f':'By input range',
    '1a8aecaf':'By input',
    '76a50fdc':'First match, with default',
    'f342c816':'Pick',
}
TRANSITION_TARGET='73edde33'
MAX_NODES=400
MAX_DEPTH=12


def _hex(h):return f'{h:016x}'


def _structure(lib,record):
    edited=lib.edits.get(record['offset'],{}).get('structure')
    return edited if edited is not None else lib.node(record)


def _candidate_detail(selector,i):
    kind=selector['kind'];extra=selector.get('extra') or []
    value=extra[i] if i<len(extra) else None
    if kind=='4bff8647' and value is not None:
        total=sum(x for x in extra if isinstance(x,(int,float))) or 1
        return f'weight {value:g} ({100*value/total:.0f}%)'
    if kind=='eb7ad409' and value is not None:
        return f'input #{selector.get("tail")} from {value[0]:g} to {value[1]:g}'
    if kind=='2f05210f' and value is not None:
        return f'input #{value[0]} from {value[1]:g} to {value[2]:g}'
    if kind=='1a8aecaf' and value is not None:
        return f'input #{value}'
    return ''


def _badge(selector,i):
    """Short tag shown beside an option: '50%' or '0-50'."""
    kind=selector['kind'];extra=selector.get('extra') or []
    value=extra[i] if i<len(extra) else None
    if value is None:return ''
    if kind=='4bff8647':
        total=sum(x for x in extra if isinstance(x,(int,float))) or 1
        return f'{100*value/total:.0f}%'
    if kind=='eb7ad409':return f'{value[0]:g}–{value[1]:g}'
    if kind=='2f05210f':return f'#{value[0]}: {value[1]:g}–{value[2]:g}'
    if kind=='1a8aecaf':return f'#{value}'
    return ''


def _default_hash(selector):
    tail=selector.get('tail')
    if isinstance(tail,(list,tuple)) and tail and isinstance(tail[0],int) and tail[0]>0xffffffff:return tail[0]
    return None


def _transitions(structure):
    out=[]
    for values in structure.get('trans1',{}).get('values',[]):
        target=next((v['value'] for v in values if v['id']==TRANSITION_TARGET),None)
        if isinstance(target,int):
            out.append((target,{v['id']:v['value'] for v in values if v['id']!=TRANSITION_TARGET}))
    return out


class _Router:
    def __init__(self,lib,workspace):
        self.lib=lib;self.resolved=animation_labels(lib,workspace);self.count=0;self.visited=set();self.truncated=False

    def info(self,h):
        records=self.lib.index.get(h,[])
        if not records:return {'hash':_hex(h),'name':None,'label':'Unresolved node '+_hex(h)[:8]+'…','kind':'missing'}
        record=records[0];label=record_label(self.lib,record,self.resolved)
        clip=self.lib.edits.get(record['offset'],{}).get('clip',record.get('clip') or {})
        return {'hash':_hex(h),'name':record['name'],'label':label['animation_name'],'kind':record['kind'],
                'offset':record['offset'],'definition':record['definition'],'clip_name':clip.get('clip_name'),
                'framecount':clip.get('framecount'),'edited':record['offset'] in self.lib.edits}

    def build(self,h,relation='root',detail='',depth=0,expand=True):
        entry=dict(self.info(h),relation=relation,detail=detail,children=[])
        if entry['kind']=='missing' or not expand:return entry
        if h in self.visited:entry['repeat']=True;return entry
        if depth>=MAX_DEPTH or self.count>=MAX_NODES:entry['truncated']=True;self.truncated=True;return entry
        self.visited.add(h);self.count+=1
        for record in self.lib.index.get(h,[]):
            structure=_structure(self.lib,record)
            if record['kind']=='group':entry['children'].extend(self.group_children(structure,depth))
            else:entry['children'].extend(self.state_children(structure,depth))
        return entry

    def group_children(self,structure,depth):
        members=list(structure.get('members',[]));covered=set();branches=[]
        for position,selector in enumerate([structure.get('barg')]+list(structure.get('selectors',[]))):
            if not selector:continue
            candidates=[c[0] for c in selector.get('candidates',[])]
            if not candidates:continue
            covered.update(candidates)
            branch={'relation':'selector','kind':selector['kind'],
                    'label':SELECTOR_KINDS.get(selector['kind'],'Selector '+selector['kind']),
                    'primary':position==0,
                    'from':[self.info(b[0]) for b in selector.get('bargs',[])],
                    'input':selector.get('tail') if selector['kind']=='eb7ad409' else None,
                    'children':[dict(self.build(c,'variant',_candidate_detail(selector,i),depth+1),badge=_badge(selector,i)) for i,c in enumerate(candidates)]}
            default=_default_hash(selector)
            if default is not None:branch['default']=self.info(default)
            branches.append(branch)
        rest=[m for m in members if m not in covered]
        if rest:
            branches.append({'relation':'selector','kind':'members','label':'Members' if not branches else 'Other members',
                             'primary':not branches,'from':[],
                             'children':[self.build(m,'variant','',depth+1) for m in rest]})
        return branches

    def state_children(self,structure,depth):
        out=[]
        for partner,_,_ in structure.get('sync',{}).get('values',[]):
            out.append(self.build(partner,'paired','',depth+1,expand=False))
        for target,values in _transitions(structure):
            frames=values.get('8ae38afe')
            entry=self.build(target,'transition',f'blend {frames} frames' if isinstance(frames,int) else '',depth+1)
            entry['badge']=f'{frames}f blend' if isinstance(frames,int) else ''
            out.append(entry)
        return out


def _parent_index(lib):
    """Reverse links for the whole file. Built once per loaded payload."""
    key=(id(lib.payload),tuple(sorted(lib.edits)))
    cached=getattr(lib,'_routing_parents',None)
    if cached and cached[0]==key:return cached[1]
    parents={}
    def add(child,parent_offset,relation):
        parents.setdefault(child,[]).append((parent_offset,relation))
    from engine.adef import Adef
    for record in lib.records.values():
        if record['offset'] in lib.edits or record['kind']=='group':structure=_structure(lib,record)
        else:
            # A state's links sit in its first four blocks; skip decoding the
            # blend tree and events (the slow part) for the whole-file pass.
            reader=Adef(lib.payload,record['offset']);reader.kv()
            structure={'sync':reader.sync()};reader.trans();structure['trans1']=reader.trans()
        if record['kind']=='group':
            for m in structure.get('members',[]):add(m,record['offset'],'variant of')
            for selector in [structure.get('barg')]+list(structure.get('selectors',[])):
                if not selector:continue
                for b in selector.get('bargs',[]):add(b[0],record['offset'],'selector condition in')
        else:
            for partner,_,_ in structure.get('sync',{}).get('values',[]):add(partner,record['offset'],'paired with')
            for target,_ in _transitions(structure):add(target,record['offset'],'transition from')
    lib._routing_parents=(key,parents)
    return parents


FAMILY=re.compile(r'^(\d+)_(\d+)_(\d+)_(\d+)$')
CAST={0:'Attacker',1:'Defender'}
MAX_FAMILY=80


def _family_index(lib):
    """Numeric move nodes by move code: '<move>_<variant>_<cast>_<branch>'."""
    key=id(lib.payload);cached=getattr(lib,'_routing_family',None)
    if cached and cached[0]==key:return cached[1]
    families={}
    for record in lib.records.values():
        m=FAMILY.fullmatch(record['name'])
        if m:families.setdefault(m[1],[]).append(record)
    lib._routing_family=(key,families)
    return families


def _parents(lib,router,h):
    seen=set();out=[]
    for offset,relation in _parent_index(lib).get(h,[]):
        if (offset,relation) in seen:continue
        seen.add((offset,relation));record=lib.records[offset]
        out.append(dict(router.info(fnv1a64(record['name'])),relation=relation))
    return out


# What a variant is for. Variant numbers mean different things per kind of
# move, so names come only from evidence in the files: move-list names that
# point at the variant, named game groups that pick it, and the submission
# layout every submission family shares (0 start, 1 hold loop, 7 escape).
VARIANT_WORDS=[('reversal',('rev','reversal','reverse','counter')),('Escape',('esc','escape')),
               ('Hold (loop)',('loop','hold')),('Tap out',('tap','tapout','submit')),('Rope break',('ropebreak','break')),
               ('Kick-out',('kickout',)),('Pin',('pin','cover')),('Miss',('miss','whiff')),('Hit',('hit','impact')),
               ('Paired (sync)',('sync',)),('Knockdown',('knockdown',)),('Recovery',('recovery','recover','getup')),
               ('Success',('success',)),('Fail',('fail','failed')),('Stunned',('stun','stunned')),('Start',('start','enter','entry','intro')),
               ('End',('end','exit','outro')),('Reaction',('react','reaction','sell'))]
VARIANT_WORDS=[(label.capitalize() if label=='reversal' else label,words) for label,words in VARIANT_WORDS]
SUBMISSION_LAYOUT={0:'Start (apply hold)',1:'Hold (loop)',2:'Mid-hold (stays locked in)',4:'Tap out',6:'Cancel (attacker lets go)',7:'Escape'}
# Checked on all 160 WWE 2K26 submission families (variants 0,1,2,4,6,7):
# 4's defender plays mat-strike/body-slap tap sounds in 126/160, 6 in 0/160;
# 4 and 6 both end the hold (EndState + SyncOff + Breakout), 2 never does.
# In 4 and 6 the attacker ends Stand -> StateNavigation and the defender ends
# Supine/Prone -> StateRecoverySelect; 6 has no tap sounds, no pin events and no
# rope/referee sounds, i.e. the attacker cancels the hold.
# Numbers the game's own move names use one way across the whole file
# (WWE 2K26 CAMMoveData): 214 of 215 named moves on 90-95 say Reversal,
# 19 of 20 on 100, and 54 of 59 on 10 say Sync. Unnamed ones are TBD/blank.
GAME_PATTERN={**{v:'Reversal' for v in range(90,96)},100:'Reversal',10:'Paired (sync)'}


def _tags(text):
    """Readable tags for a game name, e.g. 'Rev_Stand_Atk' -> ['Reversal']."""
    tokens=[w.lower() for w in re.split(r'[^A-Za-z]+',re.sub(r'([a-z])([A-Z])',r'\1 \2',text or '')) if w]
    out=[]
    for label,words in VARIANT_WORDS:
        if any(t in words for t in tokens) and label not in out:out.append(label)
    return out


def _move_suffix(name):
    """'Neck Crank - Escape' -> 'Escape', 'LOOP - Dragon Sleeper' -> 'LOOP'."""
    name=(name or '').strip()
    m=re.match(r'^([A-Z]{3,})\s*[-–]\s',name)
    if m:return m.group(1)
    m=re.search(r'\(([^()]+)\)\s*$',name) or re.search(r'\s[-–]\s*([^-–]+)$',name)
    return m.group(1).strip() if m else ''


def _variant_meaning(variant,nodes,move_names,submission):
    for name in move_names:
        suffix=_move_suffix(name);tags=_tags(suffix)
        if tags:return tags[0],'move list: '+name
    votes={}
    for node in nodes:
        for parent in node.get('parents',[]):
            if FAMILY.fullmatch(parent.get('name') or '') or not parent.get('name'):continue
            for i,tag in enumerate(_tags(parent['name'])):
                if tag!='Reaction' or i==0:votes[tag]=votes.get(tag,0)+1
    if votes:
        tag=max(votes,key=lambda k:(votes[k],k!='Reaction'))
        return tag,'picked by game groups named for it'
    if submission and variant in SUBMISSION_LAYOUT:return SUBMISSION_LAYOUT[variant],'same layout in all 160 submissions (checked from their events)'
    if variant in GAME_PATTERN:return GAME_PATTERN[variant],'the game uses this variant number for it'
    if variant==0:return 'Base version','variant 0, the first version in the game files'
    return None,''


# Plain-language moments from a state's events. Names and descriptions come
# from the ADEF's own event catalog; only events with a clear gameplay
# meaning are summarised, everything else stays in the event list.
WINDOWS={'Enable_Reversal':('Disable_Reversal','Minor reversal window'),'MajorReversal_Start':('MajorReversal_End','Major reversal window'),
         'MinorReversal_Start':('MinorReversal_End','Minor reversal window'),'ForceEnableReversal_On':('ForceEnableReversal_Off','Forced reversal window'),
         'GrappleCarryChanceStart':('GrappleCarryChanceEnd','Carry chance'),'DodgeBreakoutStart':('DodgeBreakoutEnd','Dodge window'),
         'WeaponBreakOkStart':('WeaponBreakOkEnd','Weapons/tables can break')}
POINTS={'Attack':'Damage applied','AttackOn':'Attack can connect','PerfectReversalStart':'Perfect reversal timing','SyncOff':'Sync between wrestlers ends',
        'Breakout':'Can be interrupted from','MakePinMiniGame':'Pin minigame starts','PinBranchStart':'Can branch into a pin',
        'StartComebackMinigame':'Comeback minigame','StartTradingBlows':'Trading blows starts','ReversalInterrupt':'Successful reversal fires here',
        'Cheap_Shot_Start':'Cheap shot','RefNoticesPin':'Referee notices pin','EarlyRecovery':'Early recovery point','SlowRecovery':'Slow recovery point'}


_HASH_NAMES=None
def hash_name(value):
    """Name for a hashed event argument (Pose, State, Place...), if known."""
    global _HASH_NAMES
    if _HASH_NAMES is None:
        import json,pathlib
        try:names=json.loads((pathlib.Path(__file__).with_name('adef_hash_names.json')).read_text(encoding='utf-8'))['names']
        except (OSError,ValueError,KeyError):names=[]
        _HASH_NAMES={fnv1a64(n):n for n in names}
    return _HASH_NAMES.get(value)


STATE_WORDS={'StateNavigation':'normal play','StateRecoverySelect':'down, recovering','AutoResolve':'auto-resolve'}
POSE_WORDS={'Supine':'lying face up','Prone':'lying face down','Stand':'standing','Kneel':'kneeling','Seated':'seated','BentOver':'bent over'}


def friendly_state(name):
    if name in STATE_WORDS:return STATE_WORDS[name]
    core=name[5:] if name.startswith('State') else name
    return re.sub(r'(?<=[a-z])(?=[A-Z])',' ',core).lower()


def _state_events(lib,record):
    draft=lib.edits.get(record['offset'])
    if draft and 'events' in draft:
        return [(d['value0'],(d['triggers'][0]['value'] if d['triggers'] else None),{a['guid']:a['value'] for a in d['args']}) for d in draft['events']]
    node=lib.node(record)
    return [(e['hash'],(e['triggers'][0][1] if e['triggers'] else None),{lib.reader.args[i]['hash']:lib.reader.args[i]['value'] for i in e['arg_indices']}) for e in node.get('events',[])]


def _moments(lib,record):
    if record['kind']!='state':return []
    try:events=_state_events(lib,record)
    except Exception:return []
    out=[];open_windows={};taps=0;names={};last_pose=None
    for h,frame,args in events:
        meta=lib.events.get(h,{});name=meta.get('Id')
        if not name:continue
        names[name]=meta.get('Description','')
        f=None if frame is None else int(round(frame))
        if name in WINDOWS:open_windows[WINDOWS[name][0]]=(f,WINDOWS[name][1],meta.get('Description',''))
        elif name in open_windows:
            start,label,desc=open_windows.pop(name);out.append({'frame':start,'end':f,'text':label,'about':desc})
        elif name in POINTS:out.append({'frame':f,'text':POINTS[name],'about':meta.get('Description','')})
        elif name=='EndState':
            target=next((v for v in args.values() if isinstance(v,int) and v>0xffffffff),None)
            label=lib.index.get(target,[{}])[0].get('name') if target in lib.index else None
            named=hash_name(target) if target is not None else None
            text='Then: '+(friendly_state(named) if named else label) if (named or label) else 'Then switches to another state'
            out.append({'frame':None,'text':text,'about':(named or '')+' · '+meta.get('Description',''),'end_state':named})
        elif name=='SetPose':
            pose=next((hash_name(v) for v in args.values() if isinstance(v,int) and hash_name(v)),None)
            if pose:last_pose=(f,pose)
        elif name=='SetPlace':
            place=next((hash_name(v) for v in args.values() if isinstance(v,int) and hash_name(v)),None)
            if place:out.append({'frame':f,'text':'Now at: '+place,'about':meta.get('Description','')})
        elif name=='SetPinType':
            pin=next((hash_name(v) for v in args.values() if isinstance(v,int) and hash_name(v)),None)
            out.append({'frame':f,'text':'Pin: '+(pin.replace('Pin_','').replace('_',' ') if pin else 'set'),'about':meta.get('Description','')})
        elif name=='AudioSFX' and any(isinstance(v,str) and re.search(r'mat_strike|slap_body',v) for v in args.values()):taps+=1
    for start,label,desc in open_windows.values():out.append({'frame':start,'end':None,'text':label,'about':desc})
    if last_pose:out.append({'frame':last_pose[0],'text':'Ends '+POSE_WORDS.get(last_pose[1],last_pose[1]),'about':'Last SetPose: '+last_pose[1]})
    if taps>=2:out.append({'frame':None,'text':f'Tapping sounds ×{taps}','about':'Mat-strike / body-slap sound effects, as used by tap-outs'})
    out.sort(key=lambda m:(m['frame'] is None,m['frame'] or 0))
    return out[:12]


def _family(lib,workspace,root_name):
    m=FAMILY.fullmatch(root_name or '')
    if not m:return None
    records=_family_index(lib).get(m[1],[])
    names=sorted({r['name'] for r in records},key=lambda n:tuple(int(x) for x in n.split('_')))
    router=_Router(lib,workspace);variants={}
    for name in names[:MAX_FAMILY]:
        h=fnv1a64(name);_,variant,cast,branch=(int(x) for x in name.split('_'))
        entry=router.build(h,'family')
        entry['moments']=_moments(lib,lib.index[h][0]) if lib.index.get(h) else []
        entry.update(variant=variant,cast=CAST.get(cast,f'Cast {cast}'),branch=branch,
                     current=name==root_name,parents=_parents(lib,router,h))
        variants.setdefault(variant,[]).append(entry)
    by_hash={}
    if workspace is not None:
        for row in workspace.rows:
            if row.get('anim_node_hash') is not None and row.get('name'):by_hash.setdefault(row['anim_node_hash'],[]).append(row['name'])
    all_names=[n for nodes in variants.values() for e in nodes for n in by_hash.get(int(e['hash'],16),[])]
    numbers=set(variants)
    submission={1,7}<=numbers and (numbers=={0,1,2,4,6,7} or any(_tags(_move_suffix(n))[:1] in (['Escape'],['Hold (loop)']) for n in all_names))
    out=[]
    for v in sorted(variants):
        nodes=variants[v];move_names=[n for e in nodes for n in by_hash.get(int(e['hash'],16),[])]
        meaning,source=_variant_meaning(v,nodes,move_names,submission)
        out.append({'variant':v,'nodes':nodes,'meaning':meaning,'source':source,'move_names':move_names[:4]})
    return {'move':m[1],'node_total':len(names),'trimmed':len(names)>MAX_FAMILY,'kind':'submission' if submission else None,
            'move_name':next(iter(by_hash.get(fnv1a64(f'{m[1]}_0_0_0'),[])),None),'variants':out}


def routing(lib,node_hash,workspace=None):
    if lib.status()['phase']!='ready':return {'status':lib.status(),'tree':None,'parents':[],'moves':[],'family':None}
    h=int(node_hash,16)
    lib.ensure_event_catalog()
    with lib.lock:
        router=_Router(lib,workspace)
        tree=router.build(h)
        tree['moments']=_moments(lib,lib.index[h][0]) if lib.index.get(h) else []
        parents=_parents(lib,router,h)
        moves=[]
        if workspace is not None:
            moves=[{'index':i,'name':r.get('name'),'id':r.get('id')} for i,r in enumerate(workspace.rows) if r.get('anim_node_hash')==h]
        for parent in parents:parent['tags']=_tags(parent.get('name'))
        return {'status':lib.status(),'tree':tree,'parents':parents,'moves':moves,
                'family':_family(lib,workspace,tree.get('name')),
                'node_count':router.count,'truncated':router.truncated}
