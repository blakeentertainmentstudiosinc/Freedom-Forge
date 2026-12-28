import * as THREE from '../vendor/three@0.170.0/build/three.module.js';

// Bind data and skin weights are exported directly from the checked Blender file.
export function bindBlenderBody(model,rig,nodes,t){
  const native=new Map(rig.bones.map(b=>[b.name,nodes.get(b.index)]));
  if(t.bones.some(b=>!native.has(b.name)))return null;
  const refRoot=new THREE.Group(),refs=rig.bones.map(b=>{
    const n=new THREE.Bone();n.name=b.name;n.position.fromArray(b.local_translation).multiplyScalar(.01);n.rotation.set(...b.local_euler_degrees.map(v=>v*Math.PI/180),'ZYX');return n;
  });
  for(const b of rig.bones)(b.parent_index===null?refRoot:refs[b.parent_index]).add(refs[b.index]);
  refRoot.updateMatrixWorld(true);
  const ref=new Map(refs.map(n=>[n.name,n]));
  const root=new THREE.Group();root.name='Forge Blender rig';model.add(root);
  const matrices=new Map(t.bindBones.map(b=>[b.name,new THREE.Matrix4().fromArray(b.matrix)]));
  const target=new Map(t.bindBones.map(b=>{const n=new THREE.Bone();n.name=b.name;return [b.name,n];}));
  for(const b of t.bindBones){
    const n=target.get(b.name),m=matrices.get(b.name).clone();
    if(b.parent)m.premultiply(matrices.get(b.parent).clone().invert());
    m.decompose(n.position,n.quaternion,n.scale);(b.parent?target.get(b.parent):root).add(n);
  }
  const geometry=new THREE.BufferGeometry();geometry.setAttribute('position',new THREE.Float32BufferAttribute(t.positions,3));geometry.setIndex(t.triangles);
  geometry.setAttribute('skinIndex',new THREE.Uint16BufferAttribute(t.skinIndices,4));geometry.setAttribute('skinWeight',new THREE.Float32BufferAttribute(t.skinWeights,4));geometry.computeVertexNormals();
  const mesh=new THREE.SkinnedMesh(geometry,new THREE.MeshStandardMaterial({color:0x9fb8b2,roughness:.78,metalness:0,side:THREE.DoubleSide}));
  mesh.name='Forge preview body';mesh.frustumCulled=false;
  mesh.bind(new THREE.Skeleton(t.bones.map(b=>target.get(b.name)),t.bones.map(b=>matrices.get(b.name).clone().invert())),new THREE.Matrix4());model.add(mesh);
  const bindings=t.bindBones.map(b=>({node:target.get(b.name),native:native.get(b.name),parent:b.parent,position:target.get(b.name).position.clone(),rotation:new THREE.Quaternion().setFromRotationMatrix(matrices.get(b.name)),referenceRotation:new THREE.Quaternion().setFromRotationMatrix(ref.get(b.name).matrixWorld),referencePosition:new THREE.Vector3().setFromMatrixPosition(ref.get(b.name).matrixWorld)}));
  // Native and Blender arm rest directions differ. Preserve the exported bind,
  // but drive each arm segment's swing from the sampled native joint endpoints.
  for(const b of bindings){
    const source=t.bones.find(source=>source.name===b.node.name),child=source?.child;
    const hand=/(IndexF|MiddleF|RingF|PinkyF|ThumbF)/.test(b.node.name);
    if(!/^J_(Clavicle|Shoulder|Elbow|Wrist)_[LR]$/.test(b.node.name)&&!hand)continue;
    const start=new THREE.Vector3().setFromMatrixPosition(matrices.get(b.node.name));
    const end=child&&matrices.has(child)?new THREE.Vector3().setFromMatrixPosition(matrices.get(child)):new THREE.Vector3().fromArray(source.end);
    const axis=end.sub(start);if(axis.lengthSq()<1e-12)continue;
    b.armAxis=axis.normalize().applyQuaternion(b.rotation.clone().invert());
    if(child&&native.has(child))b.armChild=native.get(child);
    else{
      const refNode=ref.get(b.node.name),parent=refNode.parent;
      if(!parent?.isBone){delete b.armAxis;continue;}
      const direction=new THREE.Vector3().setFromMatrixPosition(refNode.matrixWorld).sub(new THREE.Vector3().setFromMatrixPosition(parent.matrixWorld));
      if(direction.lengthSq()<1e-12){delete b.armAxis;continue;}
      b.nativeTipAxis=direction.normalize().applyQuaternion(b.referenceRotation.clone().invert());
    }
  }
  mesh.userData.blenderBinding={root,target,bindings};
  model.traverse(o=>{if(o.name?.startsWith('joint-marker:')||o.name==='WWE bone hierarchy'){o.userData.previewHidden=true;o.visible=false;}});
  const g=new THREE.BufferGeometry(),count=bindings.filter(b=>b.parent).length*6;
  g.setAttribute('position',new THREE.BufferAttribute(new Float32Array(count),3));g.setAttribute('color',new THREE.BufferAttribute(new Float32Array(count).fill(.6),3));
  const wire=new THREE.LineSegments(g,new THREE.LineBasicMaterial({vertexColors:true,depthTest:false}));wire.name='Forge bind hierarchy';wire.userData.activeSegments=bindings.filter(b=>b.parent).map(()=>true);wire.renderOrder=2;root.add(wire);
  for(const b of bindings){const marker=new THREE.Mesh(new THREE.SphereGeometry(.012,7,6),new THREE.MeshBasicMaterial({color:0x62eac1,depthTest:false}));marker.name='joint-marker:'+b.node.name;marker.userData.clipCovered=true;marker.renderOrder=2;b.node.add(marker);}
  updateBlenderBody(model);return mesh;
}

export function updateBlenderBody(model){
  const mesh=model?.getObjectByName('Forge preview body');if(!mesh)return;
  const {root,target,bindings}=mesh.userData.blenderBinding;
  model.updateMatrixWorld(true);
  const inverse=model.matrixWorld.clone().invert(),rotations=new Map();
  for(const b of bindings){
    const m=new THREE.Matrix4().multiplyMatrices(inverse,b.native.matrixWorld);
    rotations.set(b.node.name,new THREE.Quaternion().setFromRotationMatrix(m).multiply(b.referenceRotation.clone().invert()).multiply(b.rotation));
    b.node.position.copy(b.position);
    if(!b.parent)b.node.position.add(new THREE.Vector3().setFromMatrixPosition(m).sub(b.referencePosition));
  }
  if(model.userData.nativePoseSampled){
    for(const b of bindings){
      if(!b.armAxis)continue;
      const start=new THREE.Vector3().setFromMatrixPosition(new THREE.Matrix4().multiplyMatrices(inverse,b.native.matrixWorld));
      const nativeMatrix=new THREE.Matrix4().multiplyMatrices(inverse,b.native.matrixWorld);
      const direction=b.armChild?new THREE.Vector3().setFromMatrixPosition(new THREE.Matrix4().multiplyMatrices(inverse,b.armChild.matrixWorld)).sub(start):b.nativeTipAxis.clone().applyQuaternion(new THREE.Quaternion().setFromRotationMatrix(nativeMatrix));
      if(direction.lengthSq()<1e-12)continue;
      const q=rotations.get(b.node.name),predicted=b.armAxis.clone().applyQuaternion(q).normalize();
      q.premultiply(new THREE.Quaternion().setFromUnitVectors(predicted,direction.normalize())).normalize();
    }
  }
  for(const b of bindings){const q=rotations.get(b.node.name).clone();b.node.quaternion.copy(b.parent?rotations.get(b.parent).clone().invert().multiply(q):q);}
  model.updateMatrixWorld(true);
  // Contact is resolved by actor-placement.js. Never relocate display joints
  // or change bone offsets/lengths to compensate for actor spacing.
  model.updateMatrixWorld(true);
  const wire=root.getObjectByName('Forge bind hierarchy'),array=wire.geometry.attributes.position.array;let i=0;
  for(const b of bindings)if(b.parent){const a=root.worldToLocal(target.get(b.parent).getWorldPosition(new THREE.Vector3())),p=root.worldToLocal(b.node.getWorldPosition(new THREE.Vector3()));array.set([a.x,a.y,a.z,p.x,p.y,p.z],i);i+=6;}
  root.traverse(o=>{if(o.name?.startsWith('joint-marker:')||o===wire)o.visible=model.userData.skeletonVisible!==false;});
  wire.geometry.attributes.position.needsUpdate=true;wire.geometry.computeBoundingSphere();mesh.skeleton.update();mesh.computeBoundingBox();
}
