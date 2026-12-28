import * as THREE from './vendor/three.module.js';
import RAPIER from './vendor/rapier.mjs';
import {nativeWorld} from './native-motion.js';
export {RAPIER};
export const bodyDefinition=[
 ['pelvis','hips','waist',.15,13,null],['abdomen','waist','chest',.145,16,'pelvis'],['chest','chest','neck',.17,19,'abdomen'],['head','neck','head',.11,7,'chest'],
 ...['L','R'].flatMap(s=>[[s+'upperArm',s+'shoulder',s+'elbow',.061,5,'chest'],[s+'forearm',s+'elbow',s+'wrist',.052,3,s+'upperArm'],[s+'hand',s+'wrist',s+'hand',.047,1,s+'forearm'],[s+'thigh',s+'hip',s+'knee',.089,11,'pelvis'],[s+'shin',s+'knee',s+'ankle',.066,5,s+'thigh'],[s+'foot',s+'ankle',s+'toe',.06,2,s+'shin']])];
const fallback={hips:[0,.93,0],waist:[0,1.08,0],chest:[0,1.38,0],neck:[0,1.62,0],head:[0,1.85,0],Lshoulder:[.22,1.5,0],Lelbow:[.49,1.33,0],Lwrist:[.7,1.1,0],Lhand:[.79,1.02,0],Lhip:[.12,.94,0],Lknee:[.13,.52,.02],Lankle:[.13,.1,0],Ltoe:[.13,.05,.23]};for(const [key,p] of Object.entries({...fallback}))if(key.startsWith('L'))fallback['R'+key.slice(1)]=[-p[0],p[1],p[2]];
const patterns={hips:/pelvis|(^|_)hips$|(^|_)hip$|waist0/i,waist:/spine0|spine_?1$|j_waist$/i,chest:/spine_?2$|j_chest|spine_?3$/i,neck:/neck/i,head:/j_head$|^head$/i};
function findBone(bones,key){const side=key[0],part=key.slice(1);let pattern=patterns[key];if(!pattern){const names={shoulder:'upperarm|upper_arm|(?<!fore)arm$|shoulder',elbow:'forearm|lowerarm|elbow',wrist:'hand|wrist',hand:'hand|wrist',hip:'thigh|upleg|upperleg|hip',knee:'calf|lowerleg|shin|knee',ankle:'foot|ankle',toe:'toe'};pattern=new RegExp(names[part]||'^$','i');return bones.find(b=>pattern.test(b.name)&&new RegExp('(_'+side+'$|^'+side+'_|'+(side==='L'?'left':'right')+')','i').test(b.name));}return bones.find(b=>pattern.test(b.name));}
export class ArticulatedActor{
 constructor(scene,world,motion,role='attacker',index=0){this.scene=scene;this.world=world;this.motion=motion;this.role=role;this.index=index;this.parts=[];this.joints=[];this.dynamic=false;this.previous=null;this.offset=new THREE.Vector3();this.group=1<<(index+1);
  if(motion?.rig?.bones){this.bind=new Map(Object.keys(fallback).map(key=>[key,findBone(motion.rig.bones,key)]));const rest=nativeWorld({...motion,tracks:[]},0),bodyIndices=[...new Set([...this.bind.values()].filter(Boolean).map(b=>b.index))],points=(bodyIndices.length>3?bodyIndices.map(i=>rest.get(i)):[...rest.values()]).map(v=>v.p),ys=points.map(p=>p.y),zs=points.map(p=>p.z);this.zup=Math.max(...zs)-Math.min(...zs)>Math.max(...ys)-Math.min(...ys);const values=this.zup?zs:ys;this.scale=1.85/Math.max(.01,Math.max(...values)-Math.min(...values));this.floor=Math.min(...values)*this.scale;
  }else{this.bind=new Map();this.scale=1;this.floor=0;}
  const points=this.points(0),color=index?'#bd6869':'#70a793',mat=new THREE.MeshStandardMaterial({color,roughness:.68,metalness:.03});
  for(const [name,a,b,r,mass,parent] of bodyDefinition){const from=points[a],to=points[b],length=from.distanceTo(to),center=from.clone().add(to).multiplyScalar(.5),q=new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0,1,0),to.clone().sub(from).normalize());
   const radius=Math.min(r,Math.max(.025,length*.44)),mesh=new THREE.Mesh(new THREE.CapsuleGeometry(radius,Math.max(.002,length-2*radius),6,10),mat);mesh.position.copy(center);mesh.quaternion.copy(q);mesh.castShadow=true;mesh.receiveShadow=true;scene.add(mesh);
   const body=world.createRigidBody(RAPIER.RigidBodyDesc.kinematicPositionBased().setTranslation(...center.toArray()).setRotation(q).setLinearDamping(.35).setAngularDamping(2.5).setCcdEnabled(true));
   const collider=world.createCollider(RAPIER.ColliderDesc.capsule(Math.max(.001,length/2-radius),radius).setMass(mass).setFriction(.75).setRestitution(.03).setCollisionGroups((this.group<<16)|1),body);
   this.parts.push({name,a,b,parent,body,collider,mesh,mass,length,radius});
  }
  for(const part of this.parts){if(!part.parent)continue;const parent=this.parts.find(p=>p.name===part.parent),jointPoint=points[part.a];const anchor=rb=>jointPoint.clone().sub(rb.translation()).applyQuaternion(new THREE.Quaternion().copy(rb.rotation()).invert());
   const a=anchor(parent.body),b=anchor(part.body),hinge=/forearm|shin/i.test(part.name);let descriptor;
   if(hinge){descriptor=RAPIER.JointData.revolute(a,b,{x:1,y:0,z:0});descriptor.limitsEnabled=true;descriptor.limits=[-.08,2.65];}
   else descriptor=RAPIER.JointData.spherical(a,b);
   const joint=world.createImpulseJoint(descriptor,parent.body,part.body,true);joint.setContactsEnabled(false);if(!hinge&&typeof joint.configureMotorPosition==='function'){for(const axis of [RAPIER.JointAxis.AngX,RAPIER.JointAxis.AngY,RAPIER.JointAxis.AngZ])joint.configureMotorPosition(axis,0,4,2);}this.joints.push(joint);
   if(!hinge){const rest=new THREE.Quaternion().copy(parent.body.rotation()).invert().multiply(new THREE.Quaternion().copy(part.body.rotation()));part.cone={parent,rest,max:/head/i.test(part.name)?.85:/chest|abdomen/i.test(part.name)?.5:1.9};}
  }
 }
 points(frame){let result={};const world=this.motion?nativeWorld(this.motion,frame):null;
  for(const [key,pos] of Object.entries(fallback)){const b=this.bind.get(key);if(b&&world?.has(b.index)){const p=world.get(b.index).p;result[key]=(this.zup?new THREE.Vector3(p.x,p.z,-p.y):p.clone()).multiplyScalar(this.scale);result[key].y-=this.floor;
   if(key==='head')result[key].y+=.12;if(key.endsWith('toe'))result[key].z+=.10;if(key.endsWith('hand'))result[key].y-=.06;
  }else result[key]=new THREE.Vector3(...pos);result[key].add(this.offset);}
  return result;
 }
 animate(frame,dt){const pts=this.points(frame);this.targets=pts;for(const part of this.parts){const from=pts[part.a],to=pts[part.b],center=from.clone().add(to).multiplyScalar(.5),q=new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0,1,0),to.clone().sub(from).normalize());
   if(!this.dynamic){part.velocity=part.last?center.clone().sub(part.last).divideScalar(Math.max(dt,.001)).clampLength(0,18):new THREE.Vector3();part.last=center.clone();part.body.setNextKinematicTranslation(center);part.body.setNextKinematicRotation(q);}
  }
 }
 release(){if(this.dynamic)return;this.dynamic=true;for(const p of this.parts){p.body.setBodyType(RAPIER.RigidBodyType.Dynamic,true);p.body.setLinvel(p.velocity||{x:0,y:0,z:0},true);}}
 drive(amount){if(!this.dynamic||!this.targets)return;for(const p of this.parts){p.body.resetForces(true);p.body.resetTorques(true);const target=this.targets[p.a].clone().add(this.targets[p.b]).multiplyScalar(.5),delta=target.sub(p.body.translation()).clampLength(0,.6).multiplyScalar(p.mass*amount*15);p.body.addForce(delta,true);if(p.cone){const c=p.cone,pq=new THREE.Quaternion().copy(c.parent.body.rotation()),relative=pq.clone().invert().multiply(new THREE.Quaternion().copy(p.body.rotation())).multiply(c.rest.clone().invert()).normalize();if(relative.w<0)relative.set(-relative.x,-relative.y,-relative.z,-relative.w);const angle=2*Math.acos(Math.min(1,relative.w));if(angle>c.max){const torque=new THREE.Vector3(relative.x,relative.y,relative.z).normalize().applyQuaternion(pq).multiplyScalar(-(angle-c.max)*p.mass*12);p.body.addTorque(torque,true);}}}}
 collision(actors){for(const p of this.parts)p.collider.setCollisionGroups((this.group<<16)|(actors?0xffff^this.group:1));}
 draw(){for(const p of this.parts){p.mesh.position.copy(p.body.translation());p.mesh.quaternion.copy(p.body.rotation());}}
 dispose(){for(const j of this.joints)this.world.removeImpulseJoint(j,true);for(const p of this.parts){this.world.removeRigidBody(p.body);this.scene.remove(p.mesh);p.mesh.geometry.dispose();}this.parts[0]?.mesh.material.dispose();}
}
export function environmentPhysics(world,environment,ropeCollision=true){
 const floor=world.createRigidBody(RAPIER.RigidBodyDesc.fixed());world.createCollider(RAPIER.ColliderDesc.cuboid(12,.06,12).setTranslation(0,-.92,0).setCollisionGroups((1<<16)|0xffff).setFriction(.8),floor);world.createCollider(RAPIER.ColliderDesc.cuboid(environment.options.ringWidth/2,.045,environment.options.ringWidth/2).setTranslation(0,-.045,0).setCollisionGroups((1<<16)|0xffff).setFriction(.8),floor);
 if(ropeCollision)for(const rope of environment.ropeMeshes){const center=rope.a.clone().add(rope.b).multiplyScalar(.5),q=new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0,1,0),rope.b.clone().sub(rope.a).normalize());world.createCollider(RAPIER.ColliderDesc.capsule(rope.a.distanceTo(rope.b)/2,.025).setTranslation(...center.toArray()).setRotation(q).setCollisionGroups((1<<16)|0xffff).setFriction(.3).setRestitution(.15),floor);}
 for(const prop of environment.options.props){const size=prop.kind==='table'?[.9,.04,.39]:prop.kind==='ladder'?[.33,1.15,.08]:[.24,.5,.24];const y=prop.kind==='table'?.78:prop.kind==='ladder'?1.15:.5;world.createCollider(RAPIER.ColliderDesc.cuboid(...size).setTranslation(prop.position[0],prop.position[1]+y,prop.position[2]).setRotation(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0,1,0),prop.rotation)).setCollisionGroups((1<<16)|0xffff),floor);}
 return floor;
}
