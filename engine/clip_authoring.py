"""Frame-range/pose assembly and dense native clip encoding.

Exports retain the source header and ordered joint/auxiliary identities. They
are sampled at integer frames; subframe interpolation is re-encoded, not copied.
Game-runtime acceptance is a separate validation from decoder conformance.
"""
import math
import re
import struct
from .clip_motion import decode_clip, evaluate_clip, evaluate_auxiliary, section_map, MAX_SAMPLES
from .skel_native import bone_hash

class BitWriter:
    def __init__(self): self.value=0; self.at=0; self.pending=0; self.output=bytearray()
    def write(self, value, width):
        if not 0 <= value < (1 << width): raise ValueError('Packed value out of range')
        self.value |= value << self.pending; self.at += width; self.pending += width
        while self.pending >= 64:
            self.output.extend(struct.pack("<Q",self.value & ((1<<64)-1)))
            self.value >>= 64; self.pending -= 64
    def bytes(self): return bytes(self.output)+(struct.pack('<Q',self.value) if self.pending else b'')


def quantize(values):
    if not values or any(not math.isfinite(v) or abs(v)>1e6 for v in values):
        raise ValueError('Invalid motion values')
    # Exactly constant channels need no stream. Float32 bases match the loader.
    base=struct.unpack('<f',struct.pack('<f',min(values)))[0]
    if min(values)==max(values): return struct.pack('<bBHf',0,0,0,base), [], 0
    exponent=-16
    while True:
        integers=[round((v-base)/2**exponent) for v in values]
        if min(integers)<0:
            base=struct.unpack('<f',struct.pack('<f',base-2**exponent))[0]; continue
        width=max(integers).bit_length()
        if width<=24: break
        exponent+=1
        if exponent>16: raise ValueError('Motion exceeds native quantization range')
    return struct.pack('<bBHf',exponent,width,0,base),integers,width


def rotation_log(q):
    norm=math.sqrt(sum(v*v for v in q)); q=[v/norm for v in q]
    if q[3]<0: q=[-v for v in q]
    sine=math.sqrt(sum(v*v for v in q[:3]))
    scale=math.atan2(sine,q[3])/sine if sine>1e-12 else 1
    return [v*scale for v in q[:3]]


def assemble(sources, segments, name, align_root=False,blend_frames=8,pad_to_frames=None,mirror_rig=None):
    if type(blend_frames) is not int or not 0<=blend_frames<=60:raise ValueError("Blend length must be 0–60 frames")
    if pad_to_frames is not None and (type(pad_to_frames) is not int or not 1<=pad_to_frames<=65535):raise ValueError('Invalid automatic synchronization length')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', name):
        raise ValueError('Clip name must contain 1–80 letters, digits, underscores or hyphens')
    if not sources or not segments or len(segments)>128: raise ValueError('Add 1–128 segments')
    decoded=[decode_clip(raw) for raw in sources]
    first=decoded[0]; ids=[t['hash'] for t in first['tracks']]
    aux=[c['id'] for c in first['auxiliary_channels']]
    track_order=[];aux_order=[]
    for motion in decoded:
        source_ids=[t['hash'] for t in motion['tracks']]
        source_aux=[c['id'] for c in motion['auxiliary_channels']]
        if len(set(source_ids))!=len(ids) or set(source_ids)!=set(ids) or len(set(source_aux))!=len(aux) or set(source_aux)!=set(aux):
            raise ValueError('Tweening requires the same actor rig (matching bones). Choose parts using compatible skeleton channels.')
        if motion['sampling_rate']!=first['sampling_rate']: raise ValueError('Source sampling rates must match')
        # Identical bone/aux channels in a different table order are safe to
        # remap to the first native clip. This is not speculative rig retargeting.
        track_order.append([source_ids.index(k) for k in ids])
        aux_order.append([source_aux.index(k) for k in aux])
    plan=[]; mirrors=[];masks=[];cuts=set();part_settings=[]
    for segment in segments:
        if not isinstance(segment,dict): raise ValueError('Invalid segment')
        index=segment.get('source'); start=segment.get('start'); end=segment.get('end'); hold=segment.get('hold',0)
        if any(type(v) is not int for v in (index,start,end,hold)) or not 0<=index<len(sources): raise ValueError('Invalid segment fields')
        mirrored=segment.get('mirror',False)
        if type(mirrored) is not bool:raise ValueError('Mirror must be true or false')
        if mirrored and mirror_rig is None:raise ValueError('Select a game skeleton to mirror this part')
        motion=decoded[index]
        if not 0<=start<=end<motion['frame_count'] or not 0<=hold<=65535: raise ValueError('Segment range outside source')
        if start!=end and hold not in (0,1): raise ValueError('Hold is only supported for single-frame poses')
        rotation=segment.get('rotation_degrees',0)
        groups=segment.get('blend_parts',[])
        if type(rotation) not in (int,float) or not math.isfinite(rotation) or not -360<=rotation<=360:raise ValueError('Starting rotation must be between -360 and 360 degrees')
        from .clip_part_edits import GROUPS
        if not isinstance(groups,list) or any(g not in GROUPS for g in groups):raise ValueError('Unknown blend body part')
        if groups and mirror_rig is None:raise ValueError('Select the matching game skeleton for body-part blending')
        blend_start=segment.get('blend_start_frame')
        if blend_start is not None and (type(blend_start) is not int or blend_start<0):raise ValueError('Start blending frame must be a nonnegative integer')
        part_settings.append((len(plan),max(1,hold) if start==end else end-start+1,rotation,groups,blend_start))
        cuts.add(len(plan))
        frames=[start]*max(1,hold) if start==end else range(start,end+1)
        for frame in frames:
            masks.append(frame in motion['disabled_interpolation_frames'] or bool(plan and frame==start))
            plan.append((index,frame));mirrors.append(mirrored)
        if len(plan)>65535 or len(plan)*len(ids)*2>MAX_SAMPLES or len(plan)*(len(ids)*6+len(aux))>8_000_000: raise ValueError('Assembled motion exceeds sample budget; shorten the segments')
    poses=[[pose[j] for j in track_order[i]] for i,f in plan for pose in [evaluate_clip(decoded[i],f)]]
    if any(mirrors):
        from .clip_mirror import mirror_pose
        poses=[mirror_pose(pose,mirror_rig) if reflected else pose for pose,reflected in zip(poses,mirrors)]
    from .clip_part_edits import rotate_part, anticipate_parts
    for at,length,rotation,groups,blend_start in part_settings:
        if rotation:rotate_part(poses,at,length,rotation,ids)
    if align_root:
        candidates=[i for i,t in enumerate(first['tracks']) if t['hash'] in {f'{bone_hash(n):016x}' for n in ('J_Root','Root','root')}]
        if not candidates:raise ValueError('These clips have no recognized root track; disable root alignment')
        root=candidates[0];shift=[0.0]*3
        for at,(source,frame) in enumerate(plan):
            if at and at in cuts:
                shift=[poses[at-1][root]['translation'][j]-poses[at][root]['translation'][j] for j in range(3)]
            poses[at][root]['translation']=[v+shift[j] for j,v in enumerate(poses[at][root]['translation'])]
    auxiliary=[[values[j] for j in aux_order[i]] for i,f in plan for values in [evaluate_auxiliary(sources[i],decoded[i],f)]]
    if blend_frames:
        def slerp(a,b,t):
            dot=sum(x*y for x,y in zip(a,b))
            if dot<0:b=[-v for v in b];dot=-dot
            dot=max(-1,min(1,dot))
            if dot>.9995:q=[x+(y-x)*t for x,y in zip(a,b)]
            else:
                theta=math.acos(dot);q=[(math.sin((1-t)*theta)*x+math.sin(t*theta)*y)/math.sin(theta) for x,y in zip(a,b)]
            length=math.sqrt(sum(v*v for v in q));return [v/length for v in q]
        blended=[];blended_aux=[];blended_masks=[]
        for at,pose in enumerate(poses):
            if at and at in cuts:
                prior=poses[at-1]
                for step in range(1,blend_frames+1):
                    t=step/(blend_frames+1)
                    blended.append([dict(translation=[x+(y-x)*t for x,y in zip(a['translation'],b['translation'])],rotation=slerp(a['rotation'],b['rotation'],t)) for a,b in zip(prior,pose)])
                    blended_aux.append([x+(y-x)*t for x,y in zip(auxiliary[at-1],auxiliary[at])]);blended_masks.append(False)
            blended.append(pose);blended_aux.append(auxiliary[at]);blended_masks.append(masks[at] if not (at and at in cuts) else False)
        poses,auxiliary,masks=blended,blended_aux,blended_masks
        if len(poses)>65535 or len(poses)*(len(ids)*6+len(aux))>8_000_000 or len(poses)*len(ids)*2>MAX_SAMPLES:raise ValueError('Blended motion exceeds the sample budget')
    anticipate_parts(poses,part_settings,blend_frames,mirror_rig)
    # Hold each actor's final pose to match the longest actor track. This is
    # automatic at build time and does not add fake source segments to projects.
    if pad_to_frames is not None and len(poses)<pad_to_frames:
        count=pad_to_frames-len(poses)
        poses.extend([[dict(hash=t['hash'],translation=list(t['translation']),rotation=list(t['rotation'])) for t in poses[-1]] for _ in range(count)])
        auxiliary.extend([list(auxiliary[-1]) for _ in range(count)])
        masks.extend([False]*count)
    if pad_to_frames is not None and len(poses)>pad_to_frames:
        raise ValueError('Automatic synchronization target is shorter than this actor track')
    if len(poses)*len(ids)*2>MAX_SAMPLES or len(poses)*(len(ids)*6+len(aux))>8_000_000:
        raise ValueError('Synchronized motion exceeds the native clip sample budget')
    plan=[None]*len(poses)  # Encoder uses the resulting timeline length.
    writer=BitWriter(); descriptors=[]; starts=[]
    for bone in range(len(ids)):
        for kind in ('translation','rotation'):
            starts.append(writer.at)
            values=[p[bone][kind] if kind=='translation' else rotation_log(p[bone][kind]) for p in poses]
            channels=[quantize([v[c] for v in values]) for c in range(3)]
            descriptors.extend(c[0] for c in channels)
            if sum(c[2] for c in channels):
                writer.write(0,1); writer.write(0,1); writer.write(0,8) # one dense run, stride 0
                for frame in range(len(plan)):
                    for _,integers,width in channels: writer.write(integers[frame] if width else 0,width)
    skeletal_end=writer.at
    for channel in range(len(aux)):
        desc,integers,width=quantize([v[channel] for v in auxiliary]); descriptors.append(desc)
        for value in integers: writer.write(value,width)
    source=sources[0]; sections=section_map(source); header=bytearray(source[:0xA0])
    struct.pack_into('<Q',header,0,bone_hash(name))
    code=re.match(r'^(\d+)',name)
    if code and int(code.group())<2**32: struct.pack_into('<I',header,8,int(code.group()))
    struct.pack_into('<I',header,0x44,len(plan))
    mask_words=[sum(1<<(j%64) for j in range(i,min(i+64,len(plan))) if masks[j]) for i in range(0,len(plan),64)]
    packed=writer.bytes()
    for off,count in ((0x60,len(mask_words)),(0x78,len(descriptors)),(0x90,len(packed)//8)):
        struct.pack_into('<II',header,off,count,count)
    old_marker=first['root_start_bit']
    if old_marker==0: marker=0
    elif old_marker==first['skeletal_end_bit']: marker=skeletal_end
    else:
        index=next(i for i,t in enumerate(first['tracks']) if t['translation']['start_bit']==old_marker)
        marker=starts[index*2]
    struct.pack_into('<II',header,0x98,marker,skeletal_end)
    table=source[0xA0:sections['auxiliary_end']]; pad=b'\0'*((-len(header)-len(table))%8)
    built=bytes(header)+table+pad+struct.pack('<'+'Q'*len(mask_words),*mask_words)+b''.join(descriptors)+packed
    decode_clip(built) # strict structure and stream validation before returning anything
    return built


def encode_sampled(template,poses,name,sampling_rate=None):
    """Encode retargeted local poses using a validated native template layout."""
    first=decode_clip(template);ids=[t['hash'] for t in first['tracks']]
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',name):raise ValueError('Use 1–80 letters, digits, underscores or hyphens for the clip name')
    if not poses or len(poses)>65535 or len(poses)*len(ids)*2>MAX_SAMPLES:raise ValueError('Retargeted animation exceeds the native sample budget')
    if any([p.get('hash') for p in pose]!=ids for pose in poses):raise ValueError('Retargeted bone order must match the native template')
    fps=first['sampling_rate'] if sampling_rate is None else sampling_rate
    if type(fps) not in (int,float) or not math.isfinite(fps) or not 1<=fps<=240:raise ValueError('Sampling rate must be 1–240 FPS')
    writer=BitWriter();descriptors=[];starts=[]
    for bone in range(len(ids)):
        for kind in ('translation','rotation'):
            starts.append(writer.at)
            values=[p[bone][kind] if kind=='translation' else rotation_log(p[bone][kind]) for p in poses]
            channels=[quantize([v[c] for v in values]) for c in range(3)];descriptors.extend(c[0] for c in channels)
            if sum(c[2] for c in channels):
                writer.write(0,1);writer.write(0,1);writer.write(0,8)
                for frame in range(len(poses)):
                    for _,integers,width in channels:writer.write(integers[frame] if width else 0,width)
    skeletal_end=writer.at
    # Unknown/auxiliary target channels retain their native template entry
    # values; foreign source scalar tracks are not guessed into these slots.
    for v in evaluate_auxiliary(template,first,0):descriptors.append(quantize([v])[0])
    sections=section_map(template);header=bytearray(template[:0xA0]);struct.pack_into('<Q',header,0,bone_hash(name));struct.pack_into('<f',header,0x0c,fps);struct.pack_into('<I',header,0x44,len(poses))
    code=re.match(r'^(\d+)',name)
    if code and int(code.group())<2**32:struct.pack_into('<I',header,8,int(code.group()))
    masks=[0]*((len(poses)+63)//64);packed=writer.bytes()
    for off,count in ((0x60,len(masks)),(0x78,len(descriptors)),(0x90,len(packed)//8)):struct.pack_into('<II',header,off,count,count)
    marker=first['root_start_bit']
    marker=0 if marker==0 else skeletal_end if marker==first['skeletal_end_bit'] else starts[next(i for i,t in enumerate(first['tracks']) if t['translation']['start_bit']==marker)*2]
    struct.pack_into('<II',header,0x98,marker,skeletal_end)
    table=template[0xA0:sections['auxiliary_end']];pad=b'\0'*((-len(header)-len(table))%8)
    built=bytes(header)+table+pad+struct.pack('<'+'Q'*len(masks),*masks)+b''.join(descriptors)+packed;decode_clip(built);return built
