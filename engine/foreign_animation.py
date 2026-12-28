"""Bounded BVH/glTF animation import and explicit native-template retargeting."""
import base64,bisect,json,math,re,struct
from .skel_native import bone_hash
from .clip_motion import evaluate_clip,decode_clip,interpolate_quaternion
from .clip_authoring import encode_sampled
from .clip_mirror import mul,euler,inv
MAX_SAMPLES=500000

def track(values):
    same=all(v==values[0] for v in values)
    return dict(width=0 if same else 1,base=values[0],sparse=False,stride=0,runs=[dict(first=0,length=len(values),constant=False,sample=0)],run_starts=[0],samples=values)
def motion(bones,frames,fps,positions,rotations):
    if not bones or not 1<=len(frames)<=65535 or len(bones)*len(frames)>MAX_SAMPLES:raise ValueError('Foreign animation exceeds the preview sample budget')
    for i,b in enumerate(bones):
        if len(b['local_translation'])!=3 or any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>1e6 for v in b['local_translation']):raise ValueError('Invalid foreign bone offset')
        for p in positions[i]:
            if len(p)!=3 or any(not math.isfinite(v) or abs(v)>1e6 for v in p):raise ValueError('Invalid foreign animation position')
        for j,q in enumerate(rotations[i]):
            if len(q)!=4 or any(not math.isfinite(v) for v in q) or math.hypot(*q)<1e-8:raise ValueError('Invalid foreign animation rotation')
            norm=math.hypot(*q);rotations[i][j]=[v/norm for v in q]
    tracks=[dict(hash=b['hash'],bone_index=i,bone_name=b['name'],translation=track(positions[i]),rotation=track(rotations[i])) for i,b in enumerate(bones)]
    return dict(decoder='forge-foreign-v1',frame_count=len(frames),sampling_rate=fps,duration=(len(frames)-1)/fps,tracks=tracks,rig=dict(name='Imported skeleton',bones=bones,bone_count=len(bones)),auxiliary_channels=[],disabled_interpolation_frames=[],playback_ready=True,motion_decoded=True,matched_bones=len(bones))

def parse_bvh(data):
    if len(data)>32*1024*1024:raise ValueError('BVH exceeds 32 MiB')
    try:tokens=re.findall(r'\{|\}|[^\s{}]+',data.decode('utf-8-sig'))
    except UnicodeError as e:raise ValueError('BVH must be UTF-8 text') from e
    index=0;bones=[];channels=[]
    def pop(expected=None):
        nonlocal index
        if index>=len(tokens):raise ValueError('Truncated BVH')
        value=tokens[index];index+=1
        if expected and value.casefold()!=expected.casefold():raise ValueError('Expected BVH '+expected)
        return value
    def number():
        try:v=float(pop())
        except ValueError as e:raise ValueError('Expected a numeric BVH value') from e
        if not math.isfinite(v) or abs(v)>1e6:raise ValueError('Invalid BVH value')
        return v
    def joint(parent,depth=0):
        if depth>128 or len(bones)>=512:raise ValueError('BVH hierarchy too large')
        name=pop();pop('{');pop('OFFSET');offset=[number() for _ in range(3)]
        i=len(bones);bones.append(dict(index=i,name=name,hash=f'{bone_hash(name):016x}',parent_index=parent,local_translation=offset,local_euler_degrees=[0,0,0]));pop('CHANNELS');n=int(number())
        if not 0<=n<=6:raise ValueError('Unsupported BVH channel count')
        cs=[pop() for _ in range(n)]
        if len(set(cs))!=n or any(c not in ('Xposition','Yposition','Zposition','Xrotation','Yrotation','Zrotation') for c in cs):raise ValueError('Unsupported BVH channels')
        channels.append(cs)
        while True:
            kind=pop()
            if kind=='}':break
            if kind=='JOINT':joint(i,depth+1)
            elif kind=='End':pop('Site');pop('{');pop('OFFSET');[number() for _ in range(3)];pop('}')
            else:raise ValueError('Invalid BVH hierarchy')
    pop('HIERARCHY');pop('ROOT');joint(None);pop('MOTION');pop('Frames:');count=int(number());pop('Frame');pop('Time:');step=number()
    if not 1<=count<=65535 or not 1/240<=step<=1 or count*len(bones)>MAX_SAMPLES:raise ValueError('Unsupported BVH duration or sample count')
    if len({b['name'] for b in bones})!=len(bones):raise ValueError('BVH bone names must be unique')
    positions=[[] for _ in bones];rotations=[[] for _ in bones]
    for _ in range(count):
        for i,cs in enumerate(channels):
            p=[0.,0.,0.];q=[0.,0.,0.,1.]
            for c in cs:
                v=number();axis='XYZ'.index(c[0])
                if c.endswith('position'):p[axis]=v
                else:
                    angle=v*math.pi/360;r=[0.,0.,0.,math.cos(angle)];r[axis]=math.sin(angle);q=mul(q,r)
            positions[i].append(p);rotations[i].append(q)
    if index!=len(tokens):raise ValueError('Unexpected trailing BVH data')
    return motion(bones,range(count),1/step,positions,rotations)

def parse_gltf(data,fps=30,animation_index=0):
    if len(data)>64*1024*1024:raise ValueError('glTF exceeds 64 MiB')
    buffers=[]
    if data[:4]==b'glTF':
        if len(data)<20:raise ValueError('Truncated GLB')
        _,version,length=struct.unpack_from('<4sII',data)
        if version!=2 or length!=len(data):raise ValueError('Expected a complete GLB 2.0 file')
        offset=12;doc=None
        while offset<len(data):
            if offset+8>len(data):raise ValueError('Truncated GLB chunk')
            n,kind=struct.unpack_from('<II',data,offset);offset+=8
            if offset+n>len(data):raise ValueError('Invalid GLB chunk bounds')
            raw=data[offset:offset+n];offset+=n
            if kind==0x4e4f534a:doc=json.loads(raw)
            elif kind==0x004e4942:buffers.append(raw)
        if doc is None:raise ValueError('GLB has no JSON chunk')
    else:doc=json.loads(data)
    for i,b in enumerate(doc.get('buffers',[])):
        uri=b.get('uri')
        if uri:
            if not uri.startswith('data:') or ';base64,' not in uri:raise ValueError('Embed external glTF buffers, or use GLB before importing')
            raw=base64.b64decode(uri.split(',',1)[1],validate=True)
            if i<len(buffers):buffers[i]=raw
            else:buffers.append(raw)
    def accessor(index):
        try:a=doc['accessors'][index];v=doc['bufferViews'][a['bufferView']];buf=buffers[v.get('buffer',0)]
        except (KeyError,IndexError,TypeError) as e:raise ValueError('Invalid glTF accessor') from e
        if 'sparse' in a:raise ValueError('Sparse glTF accessors are not supported')
        width={'SCALAR':1,'VEC3':3,'VEC4':4}.get(a['type']);fmt={5126:'f',5123:'H',5125:'I'}.get(a['componentType'])
        if not width or not fmt:raise ValueError('Unsupported glTF animation accessor')
        size=width*struct.calcsize(fmt);stride=v.get('byteStride',size);start=v.get('byteOffset',0)+a.get('byteOffset',0);count=a['count'];end=v.get('byteOffset',0)+v['byteLength']
        if type(count) is not int or not 0<count<=MAX_SAMPLES or stride<size or start<0 or start+(count-1)*stride+size>min(len(buf),end):raise ValueError('glTF accessor out of bounds')
        values=[list(struct.unpack_from('<'+fmt*width,buf,start+i*stride)) for i in range(count)]
        if any(not math.isfinite(x) for row in values for x in row):raise ValueError('Nonfinite glTF animation values')
        return values
    nodes=doc.get('nodes',[])
    if not nodes or len(nodes)>512:raise ValueError('glTF skeleton must have 1–512 nodes')
    parents={}
    for i,n in enumerate(nodes):
        if 'matrix' in n:raise ValueError('Bake glTF matrix nodes to translation/rotation before importing animation')
        for child in n.get('children',[]):
            if child in parents or type(child) is not int or not 0<=child<len(nodes):raise ValueError('Invalid glTF hierarchy')
            parents[child]=i
    for i in range(len(nodes)):
        seen=set();j=i
        while j in parents:
            if j in seen:raise ValueError('Cyclic glTF hierarchy')
            seen.add(j);j=parents[j]
    animations=doc.get('animations',[])
    if type(animation_index) is not int or not 0<=animation_index<len(animations):raise ValueError('Choose an existing glTF animation')
    a=animations[animation_index];channels={};duration=0
    for c in a.get('channels',[]):
        n=c['target'].get('node');path=c['target'].get('path')
        if path not in ('translation','rotation'):continue
        if type(n) is not int or not 0<=n<len(nodes):raise ValueError('Invalid animation node')
        sampler=a['samplers'][c['sampler']];mode=sampler.get('interpolation','LINEAR')
        if mode not in ('LINEAR','STEP'):raise ValueError('Bake cubic spline glTF animations to linear samples first')
        times=[v[0] for v in accessor(sampler['input'])];values=accessor(sampler['output'])
        if len(times)!=len(values) or times[0]<0 or any(b<=a for a,b in zip(times,times[1:])):raise ValueError('Invalid glTF keyframe times')
        if any(len(v)!=(4 if path=='rotation' else 3) for v in values):raise ValueError('Invalid animation components')
        channels[(n,path)]=(times,values,mode);duration=max(duration,times[-1])
    count=max(1,math.ceil(duration*fps)+1)
    if count*len(nodes)>MAX_SAMPLES:raise ValueError('glTF animation exceeds the sample budget')
    def sample(i,path,t,default):
        if (i,path) not in channels:return default
        times,values,mode=channels[i,path];k=max(0,bisect.bisect_right(times,t)-1)
        if k==len(times)-1 or mode=='STEP':return values[k]
        alpha=max(0,min(1,(t-times[k])/(times[k+1]-times[k])))
        return interpolate_quaternion(values[k],values[k+1],alpha) if path=='rotation' else [x+(y-x)*alpha for x,y in zip(values[k],values[k+1])]
    bones=[];positions=[];rotations=[]
    for i,n in enumerate(nodes):
        name=n.get('name') or 'Node_'+str(i);base=n.get('translation',[0,0,0]);rot=n.get('rotation',[0,0,0,1]);scale=n.get('scale',[1,1,1])
        if scale!=[1,1,1]:raise ValueError('Apply glTF node scales before importing animation')
        bones.append(dict(index=i,name=name,hash=f'{bone_hash(name):016x}',parent_index=parents.get(i),local_translation=base,local_rotation=rot,local_euler_degrees=[0,0,0]))
        positions.append([[x-y for x,y in zip(sample(i,'translation',f/fps,base),base)] for f in range(count)])
        rotations.append([sample(i,'rotation',f/fps,rot) for f in range(count)])
    if len({b['name'] for b in bones})!=len(bones):raise ValueError('glTF node names must be unique for bone mapping')
    return motion(bones,range(count),fps,positions,rotations)

def parse_sampled(data):
    if len(data)>64*1024*1024:raise ValueError('Sampled animation exceeds 64 MiB')
    packet=json.loads(data)
    if packet.get('format')!='forge-sampled-animation-v1':raise ValueError('Unknown sampled animation format')
    bones=packet.get('bones');count=packet.get('frame_count');fps=packet.get('fps')
    if not isinstance(bones,list) or not 1<=len(bones)<=512 or type(count) is not int or not 1<=count<=65535 or count*len(bones)>MAX_SAMPLES:raise ValueError('Invalid sampled animation dimensions')
    if type(fps) not in (float,int) or not math.isfinite(fps) or not 1<=fps<=240:raise ValueError('Invalid sampled animation frame rate')
    positions=packet.get('positions');rotations=packet.get('rotations')
    if not isinstance(positions,list) or not isinstance(rotations,list) or len(positions)!=len(bones) or len(rotations)!=len(bones):raise ValueError('Missing sampled bone channels')
    names=set();result=[]
    for i,b in enumerate(bones):
        name=b.get('name');parent=b.get('parent_index');bind=b.get('local_rotation',[0,0,0,1])
        if not isinstance(name,str) or not name or len(name)>180 or name in names:raise ValueError('Invalid sampled bone name')
        names.add(name)
        if parent is not None and (type(parent) is not int or not 0<=parent<len(bones) or parent==i):raise ValueError('Invalid sampled parent bone')
        if len(bind)!=4 or any(type(v) not in (int,float) or not math.isfinite(v) for v in bind) or math.hypot(*bind)<1e-8:raise ValueError('Invalid sampled bind rotation')
        if len(positions[i])!=count or len(rotations[i])!=count:raise ValueError('Sampled channel length disagrees with frame count')
        result.append(dict(index=i,name=name,hash=f'{bone_hash(name):016x}',parent_index=parent,local_translation=b.get('local_translation'),local_euler_degrees=[0,0,0],local_rotation=bind))
    for i,b in enumerate(result):
        seen={i};parent=b['parent_index']
        while parent is not None:
            if parent in seen:raise ValueError('Cyclic sampled skeleton')
            seen.add(parent);parent=result[parent]['parent_index']
    return motion(result,range(count),fps,positions,rotations)

def import_animation(data,name,animation_index=0):
    suffix=name.lower().rsplit('.',1)[-1]
    if suffix=='json':return parse_sampled(data)
    if suffix=='bvh':return parse_bvh(data)
    if suffix in ('glb','gltf'):return parse_gltf(data,animation_index=animation_index)
    raise ValueError('Import .bvh, self-contained .gltf, or .glb; native 2K .clip/.clips use the native clip workflow')

def retarget(source,template,rig,mapping,name,scale=1.):
    target=decode_clip(template);bones={b['hash']:b for b in rig['bones']};source_bones={b['name']:b for b in source['rig']['bones']}
    if not isinstance(mapping,dict) or not mapping:raise ValueError('Map at least one source joint to a target game bone')
    if any(k not in {t['hash'] for t in target['tracks']} or v not in source_bones for k,v in mapping.items()):raise ValueError('Bone map contains an unknown source or target')
    if type(scale) not in (int,float) or not math.isfinite(scale) or not .0001<=scale<=10000:raise ValueError('Invalid source-to-game movement scale')
    fps=target['sampling_rate'];count=max(1,math.ceil(source['duration']*fps)+1)
    if count*len(target['tracks'])>MAX_SAMPLES:raise ValueError('Retargeted clip exceeds sample budget')
    base=evaluate_clip(target,0);first={r['hash']:r for r in evaluate_clip(source,0)};poses=[]
    for f in range(count):
        sampled={p['hash']:p for p in evaluate_clip(source,min(source['frame_count']-1,f*source['sampling_rate']/fps))};pose=[]
        for original in base:
            p=dict(hash=original['hash'],translation=list(original['translation']),rotation=list(original['rotation']));joint=mapping.get(p['hash'])
            if joint:
                sb=source_bones[joint];s=sampled[sb['hash']];tb=bones.get(p['hash'])
                if tb is None:raise ValueError('The chosen game rig does not bind this template channel')
                p['rotation']=mul(euler(tb['local_euler_degrees']),mul(inv(sb.get('local_rotation',euler(sb.get('local_euler_degrees',[0,0,0])))),s['rotation']))
                if sb['parent_index'] is None or tb['parent_index'] is None:p['translation']=[v+(x-y)*scale for v,x,y in zip(original['translation'],s['translation'],first[sb['hash']]['translation'])]
            pose.append(p)
        poses.append(pose)
    return encode_sampled(template,poses,name,fps)
