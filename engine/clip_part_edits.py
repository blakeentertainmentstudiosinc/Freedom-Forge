"""Per-part heading and selective anticipation on native channels."""
import math
from .skel_native import bone_hash
from .clip_mirror import mul,rotate
GROUPS=('head','torso','left_arm','right_arm','left_hand','right_hand','left_leg','right_leg','left_foot','right_foot')
def group_for(name):
 n=name.lower();side='left' if n.endswith('_l') else 'right' if n.endswith('_r') else None
 if side:
  if any(k in n for k in ('finger','thumb','indexf','middlef','ringf','pinkyf','wrist','hand')):return side+'_hand'
  if any(k in n for k in ('foot','toe')):return side+'_foot'
  if any(k in n for k in ('leg','knee','thigh','calf')):return side+'_leg'
  if any(k in n for k in ('shoulder','clavicle','arm','elbow')):return side+'_arm'
 if any(k in n for k in ('head','neck','jaw','eye','face')):return 'head'
 if any(k in n for k in ('hips','spine','chest','waist','pelvis')):return 'torso'
 return None

def rotate_part(poses,at,length,degrees,ids):
 candidates=[i for i,h in enumerate(ids) if h in {f'{bone_hash(n):016x}' for n in ('J_Root','Root','root')}]
 if not candidates:raise ValueError('Starting rotation requires a recognized root channel')
 root=candidates[0];angle=math.radians(degrees)/2;q=[0,math.sin(angle),0,math.cos(angle)]
 pivot=list(poses[at][root]['translation'])
 for pose in poses[at:at+length]:
  c=pose[root];c['rotation']=mul(q,c['rotation'])
  c['translation']=[a+b for a,b in zip(pivot,rotate(q,[a-b for a,b in zip(c['translation'],pivot)]))]

def mix(a,b,t):
 dot=sum(x*y for x,y in zip(a,b))
 if dot<0:b=[-x for x in b];dot=-dot
 dot=max(-1,min(1,dot))
 if dot>.9995:q=[x+(y-x)*t for x,y in zip(a,b)]
 else:
  angle=math.acos(dot);q=[(math.sin((1-t)*angle)*x+math.sin(t*angle)*y)/math.sin(angle) for x,y in zip(a,b)]
 norm=math.sqrt(sum(v*v for v in q));return [v/norm for v in q]

def anticipate_parts(poses,settings,frames,rig):
 """Blend selected channels toward the next entry without consuming its frames.

 Incoming parts own their preceding boundary. The first part has no preceding
 boundary, so its controls apply to the boundary into part two. Snapshot targets
 before editing so adjacent blends cannot contaminate each other's source pose.
 """
 if not frames or not rig:return
 names={f"{bone_hash(b['name']):016x}":b['name'] for b in rig['bones']}
 targets=[]
 for index in range(1,len(settings)):
  setting=settings[index]
  groups=setting[3]
  requested=setting[4] if len(setting)>4 else None
  if index==1 and settings[0][3]:
   groups=settings[0][3]
   requested=settings[0][4] if len(settings[0])>4 else None
  if not groups:continue
  at=setting[0]+index*frames
  previous=settings[index-1][0]+(index-1)*frames
  prior_length=settings[index-1][1]
  start=previous+max(0,prior_length-frames)
  if requested is not None:
   if requested>=prior_length:raise ValueError('Start blending frame is outside the previous part')
   start=previous+requested
  selected=[i for i,c in enumerate(poses[at]) if group_for(names.get(c['hash'],'')) in groups]
  if not selected:raise ValueError('Selected body parts have no channels on this skeleton')
  target={i:dict(translation=list(poses[at][i]['translation']),rotation=list(poses[at][i]['rotation'])) for i in selected}
  targets.append((start,at,target))
 for start,at,target in targets:
  # Stop before incoming native motion. Reach its entry pose over the complete
  # remaining transition, retaining its full playback and final skeleton pose.
  for frame in range(start,at):
   weight=(frame-start+1)/(at-start+1)
   weight=weight*weight*(3-2*weight)
   for i,b in target.items():
    a=poses[frame][i]
    poses[frame][i]=dict(a,translation=[x+(y-x)*weight for x,y in zip(a['translation'],b['translation'])],rotation=mix(a['rotation'],b['rotation'],weight))
