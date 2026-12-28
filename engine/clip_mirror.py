"""Reflect native sampled skeletal poses using the game's reference hierarchy."""
import math
from .skel_native import bone_hash

def mul(a,b):
 x,y,z,w=a;X,Y,Z,W=b
 return [w*X+x*W+y*Z-z*Y,w*Y-x*Z+y*W+z*X,w*Z+x*Y-y*X+z*W,w*W-x*X-y*Y-z*Z]
def inv(q):return [-q[0],-q[1],-q[2],q[3]]
def rotate(q,v):return mul(mul(q,list(v)+[0.]),inv(q))[:3]
def euler(values):
 x,y,z=[v*math.pi/360 for v in values]
 return mul(mul([0,0,math.sin(z),math.cos(z)],[0,math.sin(y),0,math.cos(y)]),[math.sin(x),0,0,math.cos(x)])
def mirror_pose(pose,rig):
 bones=rig['bones'];by_index={b['index']:b for b in bones};names={b['name']:b for b in bones};by_hash={f"{bone_hash(b['name']):016x}":b for b in bones};channels={p['hash']:p for p in pose}
 if any(p['hash'] not in by_hash for p in pose):raise ValueError('Cannot mirror these tracks on the selected skeleton; select their matching game rig')
 def partner(name):
  swapped=name[:-2]+('_R' if name.endswith('_L') else '_L') if name.endswith(('_L','_R')) else name
  return swapped if swapped in names else name
 for channel in pose:
  bone=by_hash[channel['hash']];paired=partner(bone['name'])
  if paired!=bone['name'] and f"{bone_hash(paired):016x}" not in channels:raise ValueError('This clip omits the opposite-side channel needed for mirroring')
 worlds={}
 def world(b):
  if b['index'] in worlds:return worlds[b['index']]
  channel=channels.get(f"{bone_hash(b['name']):016x}");q=channel['rotation'] if channel else euler(b['local_euler_degrees']);p=list(b['local_translation'])
  if channel:p=[x+y for x,y in zip(p,channel['translation'])]
  if b['parent_index'] is not None:
   parent_q,parent_p=world(by_index[b['parent_index']]);p=[x+y for x,y in zip(parent_p,rotate(parent_q,p))];q=mul(parent_q,q)
  worlds[b['index']]=(q,p);return q,p
 # Reflect the whole pose and swap anatomical sides. Correct the reflected
 # joint basis against the target bind basis: opposite joints can use different
 # local axes, so reflecting raw quaternion components alone is insufficient.
 binds={}
 def bind_world(b):
  if b['index'] in binds:return binds[b['index']]
  q=euler(b['local_euler_degrees']);p=list(b['local_translation'])
  if b['parent_index'] is not None:
   pq,pp=bind_world(by_index[b['parent_index']]);p=[x+y for x,y in zip(pp,rotate(pq,p))];q=mul(pq,q)
  binds[b['index']]=(q,p);return q,p
 def reflect_q(q):return [q[0],-q[1],-q[2],q[3]]
 def reflect_p(p):return [-p[0],p[1],p[2]]
 mirrored={}
 def reflected(b):
  if b['index'] in mirrored:return mirrored[b['index']]
  source=names[partner(b['name'])];q,p=world(source)
  source_bind_q,source_bind_p=bind_world(source)
  target_bind_q,target_bind_p=bind_world(b)
  q=mul(mul(reflect_q(q),inv(reflect_q(source_bind_q))),target_bind_q)
  # Reflect animated displacement about the reference pose, preserving the
  # authored rig's lengths and any small left/right reference asymmetry.
  p=[x+y for x,y in zip(target_bind_p,reflect_p([x-y for x,y in zip(p,source_bind_p)]))]
  mirrored[b['index']]=(q,p);return q,p
 output=[]
 for channel in pose:
  bone=by_hash[channel['hash']]
  q,p=reflected(bone)
  if bone['parent_index'] is not None:
   parent_q,parent_p=reflected(by_index[bone['parent_index']]);p=rotate(inv(parent_q),[x-y for x,y in zip(p,parent_p)]);q=mul(inv(parent_q),q)
  norm=math.sqrt(sum(x*x for x in q));output.append(dict(channel,rotation=[x/norm for x in q],translation=[x-y for x,y in zip(p,bone['local_translation'])]))
 return output
