"""Readable ADEF labels from exact CAM hashes and actual group membership."""
from collections import deque
import re
from .bxml import fnv1a64
from .workspace import CATEGORIES


def is_named_move(value):
    """An actual native/user display name, not an inferred or Forge-generated fallback."""
    if not isinstance(value, str):
        return False
    name = value.strip()
    if not name or len(name) > 180:
        return False
    # CAM placeholders, internal ID spellings, and synthesized Forge labels
    # may help search, but must never count as named moves.
    if re.fullmatch(r'(?:t\.?b\.?d\.?|n/?a|none|unknown|unnamed(?:\s+move)?|animation|move\s*#?\d+|\d+[a-z]\d+|[\d_]+)', name, re.I):
        return False
    if re.match(r'^(?:forge[\s_-]*(?:named|generated|move|animation)|generated[\s_-]*(?:move|animation)|auto[\s_-]*(?:named|generated)|placeholder|tbd\b)', name, re.I):
        return False
    return True


def labels(library, workspace):
    if getattr(library,"payload",None) is None and workspace is None:return {}
    group_edits=tuple((offset,tuple(draft.get('structure',{}).get('members',())))
        for offset,draft in library.edits.items()
        if library.records[offset]['kind']=='group')
    key=(id(library.payload),id(workspace),getattr(workspace,'revision',0),group_edits,tuple((o,d.get('clip',{}).get('clip_name')) for o,d in library.edits.items()))
    cached=getattr(library,'_name_cache',None)
    if cached and cached[0]==key:return cached[1]
    by_hash={};children={}
    for record in library.records.values():
        h=fnv1a64(record['name']);by_hash.setdefault(h,[]).append(record['offset'])
        if record['kind']=='group':
            members=library.group_members.get(record['offset'])
            if members is None:members=library.node(record)['members']
            members=library.edits.get(record['offset'],{}).get('structure',{}).get('members',members)
            children.setdefault(h,set()).update(members)
    direct={};inherited={}
    for i,row in enumerate(workspace.rows if workspace is not None else []):
        h=row.get('anim_node_hash')
        if not isinstance(h,int):continue
        for offset in by_hash.get(h,[]):direct.setdefault(offset,[]).append(i)
        # Names flow only through explicit stored group member hashes. Numeric
        # prefixes and similar state names never manufacture CAM associations.
        pending=deque(children.get(h,()));seen={h}
        while pending:
            member=pending.popleft()
            if member in seen:continue
            seen.add(member)
            for offset in by_hash.get(member,[]):inherited.setdefault(offset,[]).append(i)
            pending.extend(children.get(member,()))
    result={}
    for offset in direct.keys()|inherited.keys():
        indices=list(dict.fromkeys(direct.get(offset,[])+inherited.get(offset,[])))
        names=list(dict.fromkeys((workspace.rows[i].get('name') or '').strip() or (' / '.join(CATEGORIES[c]['name'] for c in getattr(workspace,'category_ids',lambda row: [])(workspace.rows[i])) or 'Animation')+' · Move '+str(workspace.rows[i].get('id',i)) for i in indices))
        result[offset]={'animation_name':' / '.join(names),'animation_names':names,
                        'name_source':'CAM exact hash' if offset in direct else 'ADEF group member',
                        'move_indices':indices}
    from .animation_actors import paired_records
    for offset,label in list(result.items()):
        for other in paired_records(library,library.records[offset]):
            target=other['offset']
            if target==offset:continue
            if target not in result:result[target]=dict(label,name_source='Native paired cast')
            else:
                previous=result[target];names=list(dict.fromkeys(previous['animation_names']+label['animation_names']))
                result[target]=dict(previous,animation_name=' / '.join(names),animation_names=names,move_indices=list(dict.fromkeys(previous['move_indices']+label['move_indices'])))
    for offset,record in library.records.items():
        native=record['name']
        if offset not in result and record['kind']!='group' and not record.get('clip',{}).get('clip_name') and not re.fullmatch(r'[0-9_]+|\d+[a-z]\d+',native,re.I):
            text=native.replace('_',' ').strip()
            result[offset]={'animation_name':text,'animation_names':[text],'name_source':'ADEF descriptive definition','move_indices':[]}
    # Names also flow back from members to groups and across exact state links.
    graph={offset:set() for offset in library.records}
    for record in library.records.values():
        refs=list(record.get('link_hashes',[]))
        if record['kind']=='group':refs+=list(children.get(fnv1a64(record['name']),()))
        for h in refs:
            for target in by_hash.get(h,[]):
                if target!=record['offset']:graph[record['offset']].add(target);graph[target].add(record['offset'])
    queue=deque(result);distance={offset:0 for offset in result}
    while queue:
        source=queue.popleft()
        for target in sorted(graph[source]):
            if target in distance:continue
            result[target]=dict(result[source],name_source='Linked ADEF definition')
            distance[target]=distance[source]+1;queue.append(target)
    # When CAM has no label, a descriptive group still names its linked states.
    extra=deque()
    for offset,record in library.records.items():
        if offset in result:continue
        native=record['name']
        if re.fullmatch(r'[0-9_]+|\d+[a-z]\d+',native,re.I) or native.lower().startswith(('unnamed','unknown')):continue
        clip=record.get('clip',{}).get('clip_name')
        text=(clip if clip and not re.fullmatch(r'\d+[a-z]\d+',clip,re.I) else native.replace('_',' ')).strip()
        result[offset]={'animation_name':text,'animation_names':[text],'name_source':'Native clip reference' if text==clip else 'ADEF descriptive definition','move_indices':[]};extra.append(offset)
    while extra:
        source=extra.popleft()
        for target in sorted(graph[source]):
            if target in result:continue
            result[target]=dict(result[source],name_source='Linked ADEF definition');extra.append(target)
    library._name_cache=(key,result)
    return result


def record_label(library, record, resolved):
    if record['offset'] in resolved:return dict(resolved[record['offset']])
    clip=library.edits.get(record['offset'],{}).get('clip',record.get('clip',{}))
    name=clip.get('clip_name') or record.get('clip_name')
    native=record['name']
    if re.fullmatch(r'\d+_\d+_\d+_\d+',native):
        code,variant,cast,branch=native.split('_');role='Attacker' if cast=='0' else 'Defender' if cast=='1' else 'Cast '+cast
        commands=record.get('commands',[])
        feature='Aerial' if any(x in commands for x in ('RopeAttach','RopeDetach','SetGravity')) else 'Attack' if 'Attack' in commands else 'Positioning' if 'StartDock' in commands else 'Motion'
        frames=clip.get('framecount')
        name=f'{feature} · {role} · Move {code} · Variant {variant} · Branch {branch}'+(f' · {frames} frames' if frames else '')
    elif record['kind']=='group' and native.isdigit():
        name=f'Animation group · Move {native} · {len(library.group_members.get(record["offset"],()))} members'
    elif name and re.fullmatch(r'\d+[a-z]\d+',name,re.I):
        name='Motion clip · '+name+(f' · {clip["framecount"]} frames' if clip.get('framecount') else '')
    elif not name and native and not re.fullmatch(r'\d+[a-z]\d+',native,re.I):name=native.replace('_',' ').strip()
    return {'animation_name':name or record['name'],
            'animation_names':[name] if name else [],
            'name_source':'Generated animation data label' if name and name!=clip.get('clip_name') else 'Native clip reference' if name else 'ADEF node name',
            'move_indices':[]}


def catalog_label(library,record,resolved,workspace):
    label=record_label(library,record,resolved)
    categories=sorted({c for i in label['move_indices'] for c in getattr(workspace,'category_ids',lambda row: [])(workspace.rows[i])}) if workspace else []
    category_names=[CATEGORIES[c]['name'] for c in categories] if workspace else []
    text=' '.join([label['animation_name'],record['name'],*category_names,*record.get('commands',[])]).casefold()
    phases=[]
    for phase,words in [('reach',('reach','approach','grab')),
                        ('hold',('hold','headlock','waistlock','clinch','grip','wrench','tie up','tie-up','lock up')),
                        ('position',('position','drag','dock','carry','setup','stance','pose','idle')),
                        ('reaction',('reaction','stagger','sell','flinch','recoil','groggy','fall back','knockback')),
                        ('attack',('attack','strike','grapple','kick','punch','slam','suplex','ddt','clothesline')),
                        ('finish',('finisher','finish','signature','impact','end move')),
                        ('aerial',('diving','aerial','springboard','top rope')),
                        ('ground',('ground','lying','prone','supine','kneeling','seated')),
                        ('transition',('trans','turnover','turn over','pick up','get up')),
                        ('recovery',('recovery','recover','get up','stand up')),
                        ('pin',('pin combo','pinfall','pin attempt'))]:
        if any(word in text for word in words):phases.append(phase)
    clip=library.edits.get(record['offset'],{}).get('clip',record.get('clip',{}))
    label.update(cam_categories=categories,cam_category_names=category_names,motion_parts=phases or ['other'],clip_reference=clip.get('clip_name'),frames=clip.get('framecount'))
    return label
