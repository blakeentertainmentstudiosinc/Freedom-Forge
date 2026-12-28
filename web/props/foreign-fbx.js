import * as THREE from './vendor/three.module.js';
import {FBXLoader} from './vendor/FBXLoader.js';
const MAX_SAMPLES=500000;
export function sampleThreeAnimation(object,animationIndex=0,fps=30){
 const clip=object.animations?.[animationIndex];if(!clip)throw Error('This FBX has no selected animation');
 if(!Number.isFinite(clip.duration)||clip.duration<=0||fps<1||fps>240)throw Error('Invalid FBX animation timing');
 const count=Math.ceil(clip.duration*fps)+1,bones=[];object.traverse(o=>{if(o.isBone)bones.push(o);});
 if(!bones.length||bones.length>512||count>65535||count*bones.length>MAX_SAMPLES)throw Error('FBX exceeds the bone/sample import budget');
 const names=bones.map((b,i)=>b.name||'Bone_'+i);if(new Set(names).size!==names.length)throw Error('Give every FBX bone a unique name before importing');
 const indices=new Map(bones.map((b,i)=>[b,i]));
 const parents=bones.map(b=>{let p=b.parent;while(p&&!indices.has(p))p=p.parent;return p?indices.get(p):null;});
 function pose(){object.updateMatrixWorld(true);const worlds=bones.map(b=>({p:b.getWorldPosition(new THREE.Vector3()),q:b.getWorldQuaternion(new THREE.Quaternion())}));return worlds.map((w,i)=>{const p=w.p.clone(),q=w.q.clone(),parent=parents[i];if(parent!==null){const inverse=worlds[parent].q.clone().invert();p.sub(worlds[parent].p).applyQuaternion(inverse);q.premultiply(inverse);}return {p:p.toArray(),q:q.normalize().toArray()};});}
 // World-space bone positions bake imported unit/root scales into consistent
 // local offsets. Parent scales are not copied into the game skeleton.
 const rest=pose(),positions=bones.map(()=>[]),rotations=bones.map(()=>[]);const mixer=new THREE.AnimationMixer(object),action=mixer.clipAction(clip);action.setLoop(THREE.LoopOnce,1);action.clampWhenFinished=true;action.play();
 for(let frame=0;frame<count;frame++){mixer.setTime(Math.min(frame/fps,clip.duration));const values=pose();values.forEach((v,i)=>{positions[i].push(v.p.map((x,j)=>x-rest[i].p[j]));rotations[i].push(v.q);});}
 mixer.stopAllAction();mixer.uncacheRoot(object);
 return {format:'forge-sampled-animation-v1',fps,frame_count:count,bones:bones.map((b,i)=>({name:names[i],parent_index:parents[i],local_translation:rest[i].p,local_rotation:rest[i].q})),positions,rotations};
}
export function parseFBXAnimation(buffer,index=0){
 if(buffer.byteLength>64*1024*1024)throw Error('FBX exceeds 64 MiB');
 const manager=new THREE.LoadingManager();manager.setURLModifier(url=>url.startsWith('data:')||url.startsWith('blob:')?url:'data:image/gif;base64,R0lGODlhAQABAAD/ACwAAAAAAQABAAACADs=');
 const object=new FBXLoader(manager).parse(buffer,'');return sampleThreeAnimation(object,index);
}
