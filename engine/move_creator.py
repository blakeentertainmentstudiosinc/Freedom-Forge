"""Clone a native move definition and deploy its complete CAM/ADEF/motion chain."""
import base64,copy,io,json,re,struct,os,subprocess
from zipfile import ZipFile
from pathlib import Path
from .adef import Adef
from .adef_edit import arg_bytes,pack
from . import adef_structures as st
from .bxml import fnv1a64
from .clip_authoring import assemble
from .clip_motion import decode_clip
from .workspace import Workspace
from .cam import build
from .cak_baker import bake_zip
from .mod_manager import relative


def clone_definition(payload,template_hash,new_id,tracks):
    from .move_recipes import ROLES
    reader=Adef(payload);reader.prefix();count_at=reader.pos-4;existing=set();metadata={};defs={};owners={};ragdoll_template=None
    # Native casts and selector groups commonly occupy separate definitions.
    for d in reader.definitions():
        defs[d['index']]=(d['offset'],d['end'])
        for state in d['states']:
            for event in state['events']:
                if event['hash']==fnv1a64('Ragdoll') and any(reader.args[i]['type']==2 and reader.args[i]['value']==0 for i in event['arg_indices']):ragdoll_template=copy.deepcopy(event)
                for i in event['arg_indices']:owners.setdefault(i,set()).add(event['hash'])
        for kind in ('states','groups'):
            for n in d[kind]:
                existing.add(n['name']);metadata.setdefault(fnv1a64(n['name']),[]).append({'name':n['name'],'definition':d['index'],'kind':kind,'members':n.get('members',[])})
    if reader.pos!=len(payload):raise ValueError('Unexpected trailing ADEF data')
    if len(metadata.get(template_hash,[]))!=1:raise ValueError('Template must resolve to one native node')
    pending=[template_hash];wanted=set();seen=set()
    while pending:
        h=pending.pop()
        if h in seen:continue
        seen.add(h)
        matches=metadata.get(h,[])
        if len(matches)!=1:raise ValueError('Template group has missing or ambiguous members')
        meta=matches[0];wanted.add(meta['definition']);pending.extend(meta['members'])
        match=re.fullmatch(r'(\d+)_(\d+)_(\d+)_(\d+)',meta['name'])
        if match and match[3]=='0':
            for cast in range(1,len(ROLES)):
                pair=fnv1a64(f'{match[1]}_{match[2]}_{cast}_{match[4]}')
                if pair in metadata:pending.append(pair)
    definition={'states':[],'groups':[]}
    for index in sorted(wanted):
        parser=Adef(payload);parser.pos=defs[index][0];parser.definition_count=1
        d=next(parser.definitions());definition['states']+=d['states'];definition['groups']+=d['groups']
    nodes=definition['states']+definition['groups']
    names={n['name']:re.sub(r'^\d+',str(new_id),n['name']) if re.match(r'^\d+',n['name']) else f'FF{new_id}_{n["name"]}' for n in nodes}
    if len(set(names.values()))!=len(names):raise ValueError('Template produces duplicate new identities')
    if existing.intersection(names.values()):raise ValueError('Move animation identities are already used')
    hashes={fnv1a64(old):fnv1a64(new) for old,new in names.items()}
    selected={};scales={};clip_names={}
    from .animation_actors import actor_role
    for n in definition['states']:
        clip=next((v['value'] for v in n['data'].get('kv',[]) if v['id']=='be83f7fd'),None)
        role=actor_role({'name':n['name'],'clip':{'clip_name':clip},'kind':'state','offset':n['offset']})
        # Only the chosen native attack state and its exact paired cast are replaced.
        if fnv1a64(n['name'])==template_hash:selected[role]=n
    if not selected:
        group=next(n for n in definition['groups'] if fnv1a64(n['name'])==template_hash)
        candidates=[n for n in definition['states'] if fnv1a64(n['name']) in group['members']]
        for n in candidates:
            clip=next((v['value'] for v in n['data'].get('kv',[]) if v['id']=='be83f7fd'),None)
            role=actor_role({'name':n['name'],'clip':{'clip_name':clip},'kind':'state','offset':n['offset']})
            if role=='attacker':
                if role in selected:raise ValueError('Choose a template with one attack branch')
                selected[role]=n
    if 'attacker' not in selected:raise ValueError('Choose an attacker move as the template')
    attack_name=selected['attacker']['name'];m=re.fullmatch(r'(\d+)_(\d+)_0_(\d+)',attack_name)
    if m:
        paired=f'{m[1]}_{m[2]}_1_{m[3]}'
        found=[n for n in definition['states'] if n['name']==paired]
        if found:selected['defender']=found[0]
        for cast in range(2,len(ROLES)):
            found=[n for n in definition['states'] if n['name']==f'{m[1]}_{m[2]}_{cast}_{m[3]}']
            if found:selected[ROLES[cast]]=found[0]
    if set(tracks)!=set(selected):raise ValueError('Template needs '+', '.join(selected)+' tracks; author each required actor before installing')
    if len(tracks)>1 and len({v['frames'] for v in tracks.values()})!=1:raise ValueError('All native actor casts must have matching frame counts')
    for role,n in selected.items():
        props={v['id']:v['value'] for v in n['data']['kv']};old=props['be83f7fd'];new=tracks[role]['name']
        hashes[fnv1a64(old)]=fnv1a64(new);clip_names[old]=new
        scales[fnv1a64(old)]=(tracks[role].get('action_start',0),tracks[role].get('action_end',tracks[role]['frames']-1),max(1,props.get('78d548c7',tracks[role]['frames'])-1),tracks[role]['frames']-1)
    def remap(v):
        if type(v) is int:return hashes.get(v,v)
        if isinstance(v,str):return clip_names.get(v,names.get(v,v))
        if isinstance(v,list):return [remap(x) for x in v]
        if isinstance(v,tuple):return tuple(remap(x) for x in v)
        if isinstance(v,dict):return {k:remap(x) for k,x in v.items()}
        return v
    states=[]
    newargs=[];arg_lookup={arg_bytes(a):i for i,a in enumerate(reader.args)}
    # Append private slots for clone references; preserve every original slot.
    def mapped_arg(i,owner):
        arg=reader.args[i];value=arg['value']
        changed=hashes.get(value,value) if arg['type']==5 else clip_names.get(value,names.get(value,value)) if arg['type']==4 else value
        if changed==value:return i
        copied=dict(arg,value=changed);encoded=arg_bytes(copied)
        if encoded in arg_lookup:return arg_lookup[encoded]
        index=len(reader.args)+len(newargs)
        if index>=65536:raise ValueError('The ADEF argument pool is full')
        arg_lookup[encoded]=index;newargs.append((copied,owner));return index
    def event_frame(h,frame,event):
        if h not in scales:return frame
        start,end,old_end,total_end=scales[h]
        if event['hash']==fnv1a64('End') or frame>=old_end:return float(total_end)
        return start+max(0,frame)*(end-start)/old_end
    for n in definition['states']:
        v=remap(st.public(n));role=next((r for r,s in selected.items() if s['offset']==n['offset']),None)
        if role:
            for prop in v['data']['kv']:
                if prop['id'] in ('be83f7fd','9e3f108c'):prop['value']=tracks[role]['name']
                elif prop['id']=='78d548c7':prop['value']=tracks[role]['frames']
                elif prop['id'] in ('19981a6f','4c980dcf'):prop['value']=0.0
        event_rows=list(n['events'])
        ragdoll_start=tracks.get(role,{}).get('ragdoll_start') if role=='defender' else None
        if ragdoll_start is not None:
            if ragdoll_template is None:raise ValueError('Cannot bake automatic defender ragdoll: no verified native Ragdoll(Type=0) template was found')
            event=copy.deepcopy(ragdoll_template);event['id']=max((e['id'] for e in event_rows),default=0)+1
            event['triggers']=[(fnv1a64(tracks[role]['name']),float(ragdoll_start))];event['_auto_ragdoll']=True
            event_rows.append(event)
        events=b'tnve'+pack('I',len(event_rows))
        for event in event_rows:
            events+=pack('QIB',event['hash'],event['id'],event['flag'])
            if not event['flag']:events+=pack('IQ',event.get('value3',0),hashes.get(event.get('value4',0),event.get('value4',0)))
            events+=b'girt'+pack('I',len(event['triggers']))+b''.join(pack('Qf',hashes.get(h,h),(f if event.get('_auto_ragdoll') else event_frame(h,f,event))) for h,f in event['triggers'])
            events+=b'sgra'+pack('I',len(event['arg_indices']))+b''.join(pack('H',mapped_arg(i,event['hash'])) for i in event['arg_indices'])
        states.append(st.state(v)+events)
    groups=[st.group(names[n['name']],remap(st.public(n))) for n in definition['groups']]
    appended=b'tats'+pack('I',len(states))+b''.join(states)+b'_prg'+pack('I',len(groups))+b''.join(groups)
    if newargs:
        arg_header=reader.args[0]['offset']-8 if reader.args else (reader.xml_chunks[-1]['end'] if reader.xml_chunks else 8)
        cmd_header=reader.args[-1]['end'] if reader.args else arg_header+8
        cmd_end=cmd_header+8+8*len(reader.cmds);cmds=list(reader.cmds)
        if len(cmds)>len(reader.args):raise ValueError('Unsupported command pool layout')
        while len(cmds)<len(reader.args):
            owner=owners.get(len(cmds),set())
            if len(owner)!=1:raise ValueError('Ambiguous argument owner in command pool')
            cmds.append(next(iter(owner)))
        cmds.extend(owner for arg,owner in newargs)
        prefix=payload[:arg_header]+b'sgra'+pack('I',len(reader.args)+len(newargs))+payload[arg_header+8:cmd_header]+b''.join(arg_bytes(arg) for arg,owner in newargs)
        prefix+=b'sdmc'+pack('I',len(cmds))+b''.join(pack('Q',h) for h in cmds)+payload[cmd_end:count_at]
        result=prefix+pack('I',reader.definition_count+1)+payload[count_at+4:]+appended
    else:result=payload[:count_at]+pack('I',reader.definition_count+1)+payload[count_at+4:]+appended
    check=Adef(result);check.prefix();last=None
    for last in check.definitions():pass
    if check.pos!=len(result) or {n['name'] for n in last['states']+last['groups']}!=set(names.values()):raise ValueError('New definition failed round-trip validation')
    return result,hashes[template_hash],len(states),len(groups)


def create_package(animations,workspace,assets,body,built_sources=None):
    new_id=body.get('id');name=body.get('name','').strip();template=body.get('template')
    if type(new_id) is not int or not 0<=new_id<=65535 or not name or len(name)>160:raise ValueError('Enter an unused 16-bit move ID and a display name')
    if any(r.get('id')==new_id for r in workspace.rows):raise ValueError('Move ID already exists')
    template=workspace.check_index(template);row=workspace.rows[template]
    if not row.get('anim_node_hash'):raise ValueError('Template has no animation definition')
    sources=body.get('sources',[]);segments=body.get('segments',[])
    if not isinstance(sources,list) or any(not isinstance(v,str) for v in sources) or len(sources)>32 or sum(len(v) for v in sources)>64*1024*1024:raise ValueError('Motion source budget exceeded')
    if not isinstance(segments,list) or not 1<=len(segments)<=128 or any(not isinstance(s,dict) for s in segments):raise ValueError('Add 1–128 valid actor segments')
    from .move_recipes import ROLES,timeline,gameplay_settings,defender_ragdoll_start
    blend=body.get('blend_frames',8);timing=timeline(segments,blend)
    # Same sync policy as Build & Preview: hold the shorter actor's last pose
    # during output encoding. The saved source cuts remain unchanged.
    ragdoll_start=defender_ragdoll_start(timing)
    timing['defender_ragdoll_start']=ragdoll_start
    target_frames=timing['frames']
    timing['auto_padding']={role:target_frames-track['frames'] for role,track in timing['tracks'].items()}
    for track in timing['tracks'].values():track['frames']=target_frames
    timing['synchronized']=True
    settings=body.get('gameplay',{});gameplay=gameplay_settings(workspace,template,settings)
    raws=[base64.b64decode(v,validate=True) for v in sources];tracks={}
    for role,letter in zip(ROLES,'abcd'):
        selected=[{k:v for k,v in s.items() if k!='track'} for s in segments if s.get('track','attacker')==role]
        if selected:
            indices=list(dict.fromkeys(s.get('source') for s in selected))
            if any(type(i) is not int or not 0<=i<len(raws) for i in indices):raise ValueError('Invalid motion source index')
            lookup={i:j for j,i in enumerate(indices)}
            selected=[dict(s,source=lookup[s['source']]) for s in selected]
            ref=f'{new_id:05d}{letter}000';raw=assemble([raws[i] for i in indices],selected,ref,align_root=body.get('align_root',False),blend_frames=blend,pad_to_frames=target_frames,mirror_rig=assets.skeleton_rig(body.get('rig','skel_male_std.jsfb')) if any((s.get('mirror') or s.get('blend_parts')) for s in selected) else None)
            tracks[role]={'name':ref,'raw':raw,'frames':decode_clip(raw)['frame_count']}
            if role=='defender' and ragdoll_start is not None:tracks[role]['ragdoll_start']=ragdoll_start
            if settings.get('phase_events',True):
                span=timing['tracks'][role]
                if span['action_start'] is None:raise ValueError('Mark an action stage on every native actor track')
                tracks[role].update(action_start=span['action_start'],action_end=span['action_end'])
    if not tracks:raise ValueError('Author an attacker motion first')
    if body.get('paired_actors') is True and 'defender' not in tracks:
        raise ValueError('The selected paired move requires a defender track; add a defender part or explicitly use single-actor mode')
    payload=animations.decode(animations.export_adef())
    template_hash=row['anim_node_hash']
    if body.get('branch') is not None:
        branches=template_states(animations,workspace,template)
        if body['branch'] not in {r['offset'] for r in branches}:raise ValueError('Choose a native attacker branch belonging to this template')
        template_hash=fnv1a64(animations.records[body['branch']]['name'])
    updated,new_hash,states,groups=clone_definition(payload,template_hash,new_id,tracks)
    adef=animations.encode(updated)
    if animations.decode(adef)!=updated:raise ValueError('New ADEF failed compression verification')
    cam=Workspace(workspace.export(),workspace.source_name);cam.clone({'source':template,'id':new_id,'name':name,'hash':f'{new_hash:016x}'})
    if gameplay:
        index=len(cam.rows)-1;updated_row=copy.deepcopy(cam.rows[index]);updated_row.update(copy.deepcopy(gameplay));cam.commit('Native starting slots and reach',{index:updated_row})
    paths={}
    for key,filename,category in [('cam','CAMMoveData.jsfb','Game data'),('adef','wwe.adefs','Animation definitions')]:
        matches=assets.game_file_search(filename,0,category,'all')['rows']
        candidates={r['path'] for r in matches if Path(r['path']).name.casefold()==filename.casefold()}
        if len(candidates)!=1:raise ValueError('Cannot determine a unique installed path for '+filename+'; connect the correct game folder')
        paths[key]=relative(next(iter(candidates)))
    # Extend the game's registered MotionArea collection for this numeric ID.
    # A newly invented collection path is not registered with the native loader.
    from .native_clips import collection_info,extract_clip,build_collection
    from .clip_sources import MOTION_AREA
    with assets.catalog.connect() as db:
        entries=db.execute("SELECT archive,id,path,bytes FROM entries WHERE extractable=1 AND lower(path) LIKE '%motionarea%'").fetchall()
    areas=[]
    for archive,index,path,size in entries:
        match=MOTION_AREA.fullmatch(Path(path).name)
        if match and int(match[1])<=new_id<=int(match[2]):areas.append((archive,index,path,size))
    area_paths={r[2] for r in areas}
    if len(area_paths)!=1:raise ValueError('Choose a new move ID covered by exactly one installed MotionArea collection')
    areas.sort(key=lambda r:(deployment_rank(assets.manager,r[0]),r[3]));archive,index,motion_path,_=areas[0]
    original,_=assets.cak_download_entry(archive,index)
    members=collection_info(original,include_clip_fields=False)['rows']
    ids={m['clip_id'] for m in members}
    if any(decode_clip(t['raw'])['clip_id'] in ids for t in tracks.values()):raise ValueError('The chosen native clip identities already exist; choose another move ID')
    motion=build_collection([extract_clip(original,m['index']) for m in members]+[t['raw'] for t in tracks.values()])
    buf=io.BytesIO()
    with ZipFile(buf,'w') as z:
        z.writestr(paths['cam'],cam.export());z.writestr(paths['adef'],adef)
        z.writestr(relative(motion_path),motion)
    target='mods/'+relative(Path(str(body.get('target','')).replace('\\','/')).name)
    if not target.lower().endswith('.cak'):raise ValueError('Choose a .cak installation target used by your mod loader')
    if target.casefold() in {r['path'].casefold() for r in assets.rows if r['path'].lower().endswith('.cak')} and 'freedom_move_' not in Path(target).name.lower():raise ValueError('Choose a separate Freedom_Move_<id>.cak; original game archives cannot be replaced by this action')
    archive,report=bake_zip(buf.getvalue(),Path(target).name)
    if built_sources is not None:built_sources.update(cam=cam.export(),adef=adef,source_zip=buf.getvalue())
    return archive,{'id':new_id,'name':name,'target':target,'states':states,'groups':groups,'tracks':{k:{x:y for x,y in v.items() if x!='raw'} for k,v in tracks.items()},'motion_path':motion_path,'original_clips_preserved':len(members),'files':report.get('files',[]),'timeline':timing,'gameplay':settings,'note':'Native events retain template behavior and are scaled to motion duration. Verify impact timing in the animation editor.'}


def install_package(manager,archive,report,source_zip=None):
    if os.name=='nt':
        running=subprocess.run(['tasklist','/FI','IMAGENAME eq WWE2K26_x64.exe','/FO','CSV','/NH'],capture_output=True,text=True,creationflags=0x08000000,timeout=10)
        if 'wwe2k26_x64.exe' in running.stdout.casefold():raise ValueError('Close WWE 2K26 before installing the move')
    profile_folder=manager.profile_directory()
    baked=profile_folder/'Baked'/Path(report['target']).name
    baked.parent.mkdir(exist_ok=True);baked.write_bytes(archive)
    package=manager.artifact(archive,report['target'],report['name'])
    profile=manager.db['profiles'][manager.db['active']]
    enabled=list(profile['enabled']);additional=[package['id']]
    if source_zip is not None:
        source_package=manager.import_zip(source_zip,'Move_'+str(report['id'])+'_Sources.zip')
        manager.db['packages'][source_package['id']]['stage_only']=True
        additional.insert(0,source_package['id'])
    profile['enabled']=list(dict.fromkeys(enabled+additional))
    try:result=manager.deploy()
    except Exception:profile['enabled']=enabled;manager.save();raise
    manager.bake_sources();manager.persist_profile()
    return dict(report,package=package['id'],deployment=result)


def suggest_id(animations,workspace,assets):
    used={r['id'] for r in workspace.rows}
    for r in animations.records.values():
        m=re.match(r'^(\d+)',r['name'])
        if m:used.add(int(m[1]))
    from .clip_sources import MOTION_AREA
    with assets.catalog.connect() as db:paths=[r[0] for r in db.execute("SELECT DISTINCT path FROM entries WHERE lower(path) LIKE '%motionarea%'")]
    ranges=[(int(m[1]),int(m[2])) for path in paths if (m:=MOTION_AREA.fullmatch(Path(path).name))]
    for i in list(range(64000,65536))+list(range(1,64000)):
        if i not in used and sum(a<=i<=b for a,b in ranges)==1:return {'id':i}
    raise ValueError('No unused 16-bit move ID has a registered MotionArea in the connected installation')


def template_states(animations,workspace,index):
    index=workspace.check_index(index);h=workspace.rows[index].get('anim_node_hash')
    matches=[r for r in animations.records.values() if fnv1a64(r['name'])==h]
    if len(matches)!=1:raise ValueError('Template does not have a unique animation node')
    record=matches[0];states=animations.preview_states(record['offset']) if record['kind']=='group' else [record]
    from .animation_actors import actor_role
    return [dict(offset=r['offset'],name=r['name'],clip=animations.records[r['offset']].get('clip',{}).get('clip_name')) for r in states if actor_role(animations.records[r['offset']],animations.edits)=='attacker']


def deployment_rank(manager,archive):
    deployed=manager.db.get('deployment',{}).get(archive.casefold())
    enabled=manager.db.get('profiles',{}).get(manager.db.get('active'),{}).get('enabled',[])
    if deployed and deployed.get('package') in enabled:return -enabled.index(deployed['package'])-1
    return 0
