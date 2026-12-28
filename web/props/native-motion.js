import * as THREE from './vendor/three.module.js';
const coefficients=[.9223620295524597,-2.3059051036834717,2.8912253379821777,-2.030932903289795,.5227404832839966,.0002550582867115736];
export function evaluateTrack(t,frame,rotation=false){
 if(!t.width)return t.base.slice();const whole=Math.floor(frame),fraction=frame-whole;let ri=t.run_starts.length-1;while(ri>0&&t.run_starts[ri]>whole)ri--;
 const run=t.runs[ri];let local=whole-run.first,sample=run.sample,alpha;
 if(run.constant)alpha=local+1>=run.length?fraction:0;
 else if(!t.sparse){sample+=local;alpha=fraction;}
 else{const span=t.stride+3,block=Math.floor(local/span);local%=span;const remaining=Math.min(run.length-block*span,span),first=run.timing[block][0],second=Math.min(run.timing[block][1],remaining);sample+=block*3;if(local<first)alpha=(local+fraction)/first;else if(local<second){sample++;alpha=(local-first+fraction)/(second-first);}else{sample+=2;alpha=(local-second+fraction)/(remaining-second);}}
 const a=t.samples[sample];if(!a||!Number.isFinite(alpha)||alpha<0||alpha>1)throw Error('Invalid native sample interval');if(!alpha)return a.slice();const b=t.samples[sample+1];if(!b)throw Error('Missing native interpolation sample');
 if(!rotation)return a.map((x,i)=>x+(b[i]-x)*alpha);
 let dot=a.reduce((s,v,i)=>s+v*b[i],0),correction=coefficients[0];for(const c of coefficients.slice(1))correction=correction*alpha+c;alpha+=(1-Math.abs(dot))*correction;
 const q=a.map((x,i)=>{const v=dot<0?-x:x;return v+(b[i]-v)*alpha;});const length=Math.hypot(...q);return q.map(v=>v/length);
}
export function nativeWorld(motion,frame){
 frame=Math.max(0,Math.min(frame,motion.frame_count-1));if(motion.disabled_interpolation_frames?.includes(Math.floor(frame)+1))frame=Math.floor(frame);
 const channels=new Map(motion.tracks.map(t=>[t.hash,{p:evaluateTrack(t.translation,frame),q:evaluateTrack(t.rotation,frame,true)}]));
 const bones=motion.rig.bones,world=new Map();
 function bone(i){if(world.has(i))return world.get(i);const b=bones[i],c=channels.get(b.hash),p=new THREE.Vector3(...b.local_translation),q=c?new THREE.Quaternion(...c.q):b.local_rotation?new THREE.Quaternion(...b.local_rotation):new THREE.Quaternion().setFromEuler(new THREE.Euler(...b.local_euler_degrees.map(v=>v*Math.PI/180),'ZYX'));
 if(c)p.add(new THREE.Vector3(...c.p));if(b.parent_index!==null){const parent=bone(b.parent_index);p.applyQuaternion(parent.q).add(parent.p);q.premultiply(parent.q);}const v={p,q};world.set(i,v);return v;}
 for(let i=0;i<bones.length;i++)bone(i);return world;
}
