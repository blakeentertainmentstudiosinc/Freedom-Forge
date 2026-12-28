import {loadBodyTemplates as loadGameBodies,attachBody as attachGameBody,updateBody as updateGameBody} from './game-body-mesh.js';
import {bindBlenderBody,updateBlenderBody} from './blender-skin.js';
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
      if(!Number.isInteger(count)||count<1||count>100000||t.skinWeights.length!==count*4||t.skinIndices.length!==count*4||!t.bones.length||t.bindBones?.length!==t.bones.length)throw Error('Invalid preview body geometry');
      if(t.positions.some(n=>!Number.isFinite(n))||t.skinWeights.some(n=>!Number.isFinite(n)||n<0)||t.skinIndices.some(n=>!Number.isInteger(n)||n<0||n>=t.bones.length)||t.triangles.some(n=>!Number.isInteger(n)||n<0||n>=count))throw Error('Invalid body vertices or weights');
      for(let i=0;i<count;i++)if(Math.abs(t.skinWeights.slice(i*4,i*4+4).reduce((a,b)=>a+b,0)-1)>.0001)throw Error('Unnormalized preview skin weights');
    }
    if(!(await loadGameBodies()))throw Error('Native body binding unavailable');
    templates=data.templates;return true;
  }catch(error){loadError=error.message;return false;}
}
export function bodyLoadError(){return loadError;}
function removeBody(model){
  const old=model.getObjectByName('Forge preview body');
  if(old){old.removeFromParent();old.geometry.dispose();old.material.dispose();old.skeleton.dispose();}
  const root=model.getObjectByName('Forge Blender rig');
  if(root){root.traverse(o=>{o.geometry?.dispose();o.material?.dispose();});root.removeFromParent();}
  model.traverse(o=>{if(o.userData.previewHidden){o.userData.previewHidden=false;o.visible=model.userData.skeletonVisible!==false;}});
}
export function attachBody(model,rig,nodes,choice='auto',mode='blender'){
  removeBody(model);model.userData.previewRig=mode;
  if(mode==='native')return attachGameBody(model,rig,nodes,choice);
  if(choice==='none'||!templates)return null;
  const kind=choice==='auto'?(/fem|female/i.test(rig.name)?'female':'male'):choice,t=templates[kind];
  if(!t)return null;
  const mesh=bindBlenderBody(model,rig,nodes,t);if(mesh)mesh.userData.bodyKind=kind;return mesh;
}
export function updateBody(model){if(model?.userData.previewRig==='native')updateGameBody(model);else updateBlenderBody(model);}
