import * as THREE from '../vendor/three@0.170.0/build/three.module.js';
// Preview-only constrained-particle approximation; the baked move uses native Havok.
export function createPreviewRagdoll(actor){
 actor.model.updateWorldMatrix(true,true);
 const selected=actor.rig.bones.filter(b=>/^J_(Root|Hips|Spine\d|Chest|Neck|Head|Clavicle_[LR]|Shoulder_[LR]|Elbow_[LR]|Wrist_[LR]|Leg_[LR]|Knee_[LR]|Foot_[LR]|Toe_[LR]|(?:Index|Middle|Ring|Pinky|Thumb)F\d_[LR])$/.test(b.name));
 const ids=new Set(selected.map(b=>b.index));for(const b of selected){let parent=b.parent_index;while(parent!==null&&!ids.has(parent)){ids.add(parent);parent=actor.rig.bones[parent].parent_index;}}
 const bones=actor.rig.bones.filter(b=>ids.has(b.index)),points=new Map(bones.map(b=>{const p=actor.nodes.get(b.index).getWorldPosition(new THREE.Vector3());return [b.index,{p,old:p.clone()}];}));
 const edges=bones.filter(b=>points.has(b.parent_index)).map(b=>({a:b.parent_index,b:b.index,length:points.get(b.index).p.distanceTo(points.get(b.parent_index).p)}));
 const original=new Map(bones.map(b=>[b.index,actor.nodes.get(b.index).matrixWorld.clone()]));
 const starts=new Map([...points].map(([id,item])=>[id,item.p.clone()]));
 let elapsed=0;
 return {update(seconds){
  const target=Math.min(8,Math.max(0,seconds)),step=1/60;
  while(elapsed+step<=target+1e-8){
   for(const item of points.values()){const previous=item.p.clone();item.p.add(item.p.clone().sub(item.old).multiplyScalar(.985));item.p.y-=9.81*step*step;item.old.copy(previous);}
   for(let pass=0;pass<12;pass++){
    for(const e of edges){const a=points.get(e.a).p,b=points.get(e.b).p,delta=b.clone().sub(a),length=delta.length();if(length>1e-8){delta.multiplyScalar((length-e.length)/length*.5);a.add(delta);b.sub(delta);}}
    for(const item of points.values())if(item.p.y<.025){item.p.y=.025;item.old.x=item.old.x*.8+item.p.x*.2;item.old.z=item.old.z*.8+item.p.z*.2;}
   }elapsed+=step;
  }
  actor.model.updateWorldMatrix(true,true);
  for(const b of bones){
   const node=actor.nodes.get(b.index),child=bones.find(c=>c.parent_index===b.index),other=child?.index??b.parent_index;
   let matrix=original.get(b.index).clone();
   if(points.has(other)){
    const from=starts.get(other).clone().sub(starts.get(b.index)),to=points.get(other).p.clone().sub(points.get(b.index).p);
    if(from.lengthSq()>1e-10&&to.lengthSq()>1e-10)matrix.premultiply(new THREE.Matrix4().makeRotationFromQuaternion(new THREE.Quaternion().setFromUnitVectors(from.normalize(),to.normalize())));
   }
   matrix.setPosition(points.get(b.index).p);matrix.premultiply(node.parent.matrixWorld.clone().invert());matrix.decompose(node.position,node.quaternion,node.scale);node.updateWorldMatrix(false,true);
  }
 }};
}
