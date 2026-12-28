// Direct binding: all animated bones are the actual native game nodes.
// Static body geometry only. Every pose is driven by the existing native WWE bones.
import * as THREE from '../vendor/three@0.170.0/build/three.module.js';
let templates=null,loadError='';
export async function loadBodyTemplates(){
  try{
    const response=await fetch(new URL('../assets/preview-bodies.json',import.meta.url));
    if(!response.ok)throw Error('Body asset HTTP '+response.status);
    const data=await response.json();
    if(data.format!=='forge-preview-body-v1')throw Error('Unsupported preview body asset');
    for(const t of Object.values(data.templates)){
      const count=t.positions.length/3;
      if(!Number.isInteger(count)||count<1||count>100000||t.skinWeights.length!==count*4||t.skinIndices.length!==count*4||!t.bones.length)throw Error('Invalid preview body geometry');
      if(t.positions.some(n=>!Number.isFinite(n))||t.skinWeights.some(n=>!Number.isFinite(n)||n<0)||t.skinIndices.some(n=>!Number.isInteger(n)||n<0||n>=t.bones.length)||t.triangles.some(n=>!Number.isInteger(n)||n<0||n>=count))throw Error('Invalid body vertices or weights');
      for(let i=0;i<count;i++)if(Math.abs(t.skinWeights.slice(i*4,i*4+4).reduce((a,b)=>a+b,0)-1)>.0001)throw Error('Unnormalized preview skin weights');
    }
    templates=data.templates;return true;
  }catch(error){loadError=error.message;return false;}
}
export function bodyLoadError(){return loadError;}
function removeBody(model){
  const previous=model.getObjectByName('Forge preview body');if(!previous)return;
  previous.removeFromParent();previous.geometry.dispose();previous.material.dispose();previous.skeleton.dispose();
}
export function attachBody(model,rig,nodes,choice='auto'){
  removeBody(model);
  if(choice==='none'||!templates)return null;
  const kind=choice==='auto'?(/fem|female/i.test(rig.name)?'female':'male'):choice,t=templates[kind];
  if(!t)return null;
  const native=new Map(rig.bones.map(b=>[b.name,nodes.get(b.index)]));
  // Non-human rigs (belts/props) must keep their native skeleton without a body.
  if(t.bones.some(b=>!native.has(b.name)))return null;
  model.updateMatrixWorld(true);
  // Always calibrate against Skel's immutable reference pose, including when the user switches bodies during playback.
  const referenceRoot=new THREE.Group(),reference=rig.bones.map(b=>{const node=new THREE.Bone();node.name=b.name;node.position.fromArray(b.local_translation).multiplyScalar(.01);node.rotation.set(...b.local_euler_degrees.map(v=>v*Math.PI/180),'ZYX');return node;});
  for(const b of rig.bones)(b.parent_index===null?referenceRoot:reference[b.parent_index]).add(reference[b.index]);
  referenceRoot.updateMatrixWorld(true);
  const referenceNames=new Map(reference.map(node=>[node.name,node]));
  const matrices=new Map(reference.map(node=>[node.name,node.matrixWorld.clone()]));
  const inverses=t.bones.map(source=>{
    const target=matrices.get(source.name),targetPosition=new THREE.Vector3().setFromMatrixPosition(target),targetRotation=new THREE.Quaternion().setFromRotationMatrix(target);
    let child=source.child;
    if(!child&&source.name.startsWith('J_Wrist_'))child='J_MiddleF1_'+source.name.slice(-1);
    let direction;
    if(child&&matrices.has(child))direction=new THREE.Vector3().setFromMatrixPosition(matrices.get(child)).sub(targetPosition);
    else{
      const node=referenceNames.get(source.name),parent=node.parent;
      direction=targetPosition.clone().sub(parent?.isBone?new THREE.Vector3().setFromMatrixPosition(parent.matrixWorld):targetPosition.clone().add(new THREE.Vector3(0,1,0)));
    }
    const sourcePosition=new THREE.Vector3().fromArray(source.position),sourceDirection=new THREE.Vector3().fromArray(source.end).sub(sourcePosition);
    const targetLength=direction.length(),sourceLength=sourceDirection.length();
    if(targetLength<1e-6||sourceLength<1e-6)throw Error('Invalid body bind segment: '+source.name);
    const targetUnit=direction.clone().normalize(),localAxis=targetUnit.clone().applyQuaternion(targetRotation.clone().invert());
    const rotation=new THREE.Quaternion().setFromUnitVectors(targetUnit,sourceDirection.clone().normalize()).multiply(targetRotation);
    // Scale only along the segment: preserve body thickness while matching bone lengths.
    const factor=(source.child||source.hand?sourceLength/targetLength:1)-1,u=localAxis;
    const stretch=new THREE.Matrix4().set(1+factor*u.x*u.x,factor*u.x*u.y,factor*u.x*u.z,0,factor*u.y*u.x,1+factor*u.y*u.y,factor*u.y*u.z,0,factor*u.z*u.x,factor*u.z*u.y,1+factor*u.z*u.z,0,0,0,0,1);
    return new THREE.Matrix4().compose(sourcePosition,rotation,new THREE.Vector3(1,1,1)).multiply(stretch).invert();
  });
  // Fit the static mesh to the immutable game reference pose once. Only the
  // vertices are fitted; native hierarchy, bone lengths and animation are untouched.
  const bindTransforms=t.bones.map((b,i)=>matrices.get(b.name).clone().multiply(inverses[i]));
  const fitted=[];
  for(let i=0;i<t.positions.length/3;i++){
    const source=new THREE.Vector3().fromArray(t.positions,i*3),position=new THREE.Vector3();
    for(let k=0;k<4;k++){
      const weight=t.skinWeights[i*4+k];if(!weight)continue;
      position.addScaledVector(source.clone().applyMatrix4(bindTransforms[t.skinIndices[i*4+k]]),weight);
    }
    fitted.push(position.x,position.y,position.z);
  }
  const geometry=new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.Float32BufferAttribute(fitted,3));geometry.setIndex(t.triangles);
  geometry.setAttribute('skinIndex',new THREE.Uint16BufferAttribute(t.skinIndices,4));geometry.setAttribute('skinWeight',new THREE.Float32BufferAttribute(t.skinWeights,4));geometry.computeVertexNormals();
  const mesh=new THREE.SkinnedMesh(geometry,new THREE.MeshStandardMaterial({color:0x9fb8b2,roughness:.78,metalness:0,side:THREE.DoubleSide}));
  mesh.name='Forge preview body';mesh.userData.bodyKind=kind;mesh.frustumCulled=false;
  const skeleton=new THREE.Skeleton(t.bones.map(b=>native.get(b.name)),t.bones.map(b=>matrices.get(b.name).clone().invert()));
  // Source bind coordinates are actor-local; attached mode cancels actor world transforms.
  mesh.bind(skeleton,new THREE.Matrix4());model.add(mesh);updateBody(model);return mesh;
}
export function updateBody(model){
  const mesh=model?.getObjectByName('Forge preview body');if(!mesh)return;
  model.updateMatrixWorld(true);mesh.skeleton.update();mesh.computeBoundingBox();
}
