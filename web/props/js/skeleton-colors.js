import * as THREE from '../vendor/three@0.170.0/build/three.module.js';
export const ACTOR_COLORS=Object.freeze({attacker:0x35cc66,defender:0xe53b42,partner:0x489eff,opponent2:0xf1bd53});
export function setSkeletonVisible(model,visible){
  if(!model)return;
  model.userData.skeletonVisible=Boolean(visible);
  model.traverse(object=>{
    if(object.name?.startsWith('joint-marker:')||((((((object.name==='WWE bone hierarchy'||object.name==='Forge bind hierarchy')||object.name==='Forge bind hierarchy')||object.name==='Forge bind hierarchy')||object.name==='Forge bind hierarchy')||object.name==='Forge bind hierarchy')||object.name==='Forge bind hierarchy'))object.visible=Boolean(visible)&&!object.userData.previewHidden&&!object.userData.previewHidden&&!object.userData.previewHidden&&!object.userData.previewHidden&&!object.userData.previewHidden&&!object.userData.previewHidden;
  });
}
export function colorSkeleton(model,role='attacker'){
  if(!model)return;
  const color=new THREE.Color(ACTOR_COLORS[role]??ACTOR_COLORS.attacker),dim=new THREE.Color(0x8993ab);
  model.userData.actorRole=role;
  model.traverse(object=>{
    if(object.name==='Forge preview body')object.material.color.copy(color).lerp(new THREE.Color(0xc8cdd2),.55);
    if(object.name?.startsWith('joint-marker:')){object.visible=model.userData.skeletonVisible!==false&&!object.userData.previewHidden&&!object.userData.previewHidden&&!object.userData.previewHidden&&!object.userData.previewHidden&&!object.userData.previewHidden&&!object.userData.previewHidden;object.material.color.copy(object.userData.clipCovered?color:dim);}
    if(((((((object.name==='WWE bone hierarchy'||object.name==='Forge bind hierarchy')||object.name==='Forge bind hierarchy')||object.name==='Forge bind hierarchy')||object.name==='Forge bind hierarchy')||object.name==='Forge bind hierarchy')||object.name==='Forge bind hierarchy')){
      const attr=object.geometry.attributes.color;if(!attr)return;
      const active=object.userData.activeSegments||[];
      for(let i=0;i<attr.count;i++){const c=active[Math.floor(i/2)]?color:dim;attr.setXYZ(i,c.r,c.g,c.b);}
      attr.needsUpdate=true;
    }
  });
}

