import {createPreviewRagdoll} from './preview-ragdoll.js';
import {loadBodyTemplates,attachBody,updateBody,bodyLoadError} from './body-mesh.js';
import {placePairedActors} from './actor-placement.js';
import {colorSkeleton,setSkeletonVisible,ACTOR_COLORS} from './skeleton-colors.js';
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { nativeFrame } from './native-motion.js';
// WWE Animation Preview is exclusively a native .clip / .clips renderer.
// NEVER import GLTFLoader, play a sample GLB, or generate synthetic motion.
const bodyReady=await loadBodyTemplates();
const $=id=>document.getElementById(id), host=$('view');
$('body-mesh').disabled=!bodyReady;
$('display-rig').disabled=!bodyReady;
try{$('display-rig').value=localStorage.getItem('forge.previewRig')==='native'?'native':'blender';}catch{}
if(!bodyReady)$('body-mesh').title='Body unavailable: '+bodyLoadError();
function syncLoading(){
  const text=$('status').textContent,busy=/^(Loading|Finding|Preparing|Decoding)\b/i.test(text);
  $('preview-loading').hidden=!busy;$('preview-loading-text').textContent=text;
  host.setAttribute('aria-busy',String(busy));
  window.forgeActivity?.set('preview-render',busy?text:null);
}
new MutationObserver(syncLoading).observe($('status'),{childList:true,characterData:true,subtree:true});
const embeddedPlayer=new URLSearchParams(location.search).get('mode')==='player';
document.body.classList.toggle('embedded-player',embeddedPlayer);
const API_ROOT=new URL('../../api/',import.meta.url).href;
const handle=fn=>async()=>{try{await fn()}catch(e){$('status').hidden=false;$('status').textContent=window.forgeFriendlyError?.(e)||e.message;}};
const scene=new THREE.Scene();scene.background=new THREE.Color('#13141d');
const camera=new THREE.PerspectiveCamera(45,1,.01,10000);
const renderer=new THREE.WebGLRenderer({antialias:true});renderer.setPixelRatio(Math.min(devicePixelRatio,2));host.append(renderer.domElement);
const controls=new OrbitControls(camera,renderer.domElement);controls.enableDamping=true;
scene.add(new THREE.HemisphereLight(0xece7ff,0x40415c,2));
const light=new THREE.DirectionalLight(0xffffff,3);light.position.set(4,6,3);scene.add(light);
scene.add(new THREE.GridHelper(10,20,0x514764,0x292a3d));
let model=null, joints=new Map(), currentRig=null, motion=null, position=0, playing=false, previousTime=null, loadGeneration=0;
let uploadedFile=null,motionActors=[],pairedPlacement=null;
function frame(){
  if(!model)return;
  model.updateMatrixWorld(true);
  const bounds=new THREE.Box3().setFromObject(model);
  const center=bounds.getCenter(new THREE.Vector3()), size=Math.max(bounds.getSize(new THREE.Vector3()).length(),1);
  controls.target.copy(center);camera.position.copy(center).add(new THREE.Vector3(size*.8,size*.45,size*1.1));
  camera.near=size/1000;camera.far=size*100;camera.updateProjectionMatrix();controls.update();
}
function dispose(){
  if(model){
    scene.remove(model);
    const geometry=new Set(), materials=new Set();
    model.traverse(o=>{if(o.isSkinnedMesh)o.skeleton.dispose();if(o.geometry)geometry.add(o.geometry);const m=o.material;
      if(m)for(const value of Array.isArray(m)?m:[m])materials.add(value);});
    for(const g of geometry)g.dispose();for(const m of materials)m.dispose();
  }
  model=null;
  joints=new Map();currentRig=null;
}
function noPlayback(){
  motionActors=[];pairedPlacement=null;$('actor-control').hidden=true;
  $('status').hidden=false;
  playing=false;motion=null;position=0;previousTime=null;$('play').textContent='Play';
  $('play').disabled=true;$('seek').disabled=true;$('speed').disabled=true;
  $('loop').disabled=true;
  $('seek').max=0;$('seek').value=0;$('time').value='—';
}
let nativeClip=null;
function showSelectedClip(){
  $('clip-name').textContent=nativeClip?.name||'No native .clip selected';
  const items=[];
  if(nativeClip?.id)items.push('Clip ID '+nativeClip.id);
  if(nativeClip?.frames!==null&&nativeClip?.frames!==undefined)items.push(nativeClip.frames+' frames (ADEF reference)');
  items.push('Select a supported native clip');
  $('clip-meta').textContent=items.join(' · ');
  noPlayback();
}
// The native WWE rig renderer reuses the prop viewer's Three.js scene.
// Render actual Skel local offsets and absolute native clip quaternions.
// WWE's skeleton coordinates use negative Y upward; reflect the scene once.
const RIG_SCALE=.01;
const RIG_DEG=Math.PI/180;
let rigClipIds=[];
function drawWweRig(rig, clipIds=[],keep=false){
  if(!rig||!Array.isArray(rig.bones)||!Number.isInteger(rig.bone_count)||
      rig.bone_count!==rig.bones.length||rig.bones.length<1||rig.bones.length>4096)throw Error('Invalid WWE rig response');
  const valid=v=>Array.isArray(v)&&v.length===3&&v.every(n=>typeof n==='number'&&Number.isFinite(n)&&Math.abs(n)<1e6);
  const byIndex=new Map();
  for(const b of rig.bones){
    if(!Number.isInteger(b.index)||b.index<0||b.index>=rig.bones.length||byIndex.has(b.index)||
      !valid(b.local_translation)||!valid(b.local_euler_degrees)||
      !(b.parent_index===null||Number.isInteger(b.parent_index)&&b.parent_index>=0&&b.parent_index<rig.bones.length))throw Error('Invalid WWE bone hierarchy');
    byIndex.set(b.index,b);
  }
  for(const b of rig.bones){let cur=b.parent_index, seen=new Set([b.index]);while(cur!==null){if(seen.has(cur))throw Error('Cyclic WWE bone hierarchy');seen.add(cur);cur=byIndex.get(cur).parent_index;}}
  if(!keep)dispose();
  $('play').disabled=true;$('seek').disabled=true;
  $('seek').value=0;$('seek').max=0;$('time').value='—';
  model=new THREE.Group();model.name='WWE 2K26 Skel';model.scale.y=-1;currentRig=rig;
  const active=new Set(Array.isArray(clipIds)?clipIds.filter(x=>typeof x==='string'&&/^[0-9a-f]{16}$/i.test(x)).map(x=>x.toLowerCase()):[]);
  joints=new Map();
  for(const b of rig.bones){
    const node=new THREE.Bone();node.name=b.name;
    node.position.set(...b.local_translation.map(n=>n*RIG_SCALE));
    node.rotation.set(...b.local_euler_degrees.map(v=>v*RIG_DEG),'ZYX');
    joints.set(b.index,node);
  }
  for(const b of rig.bones){const node=joints.get(b.index);if(b.parent_index===null)model.add(node);else joints.get(b.parent_index).add(node);}
  model.updateMatrixWorld(true);
  const points=[],lineColors=[],activeSegments=[], ball=new THREE.SphereGeometry(.023,7,6);
  const dim=new THREE.MeshBasicMaterial({color:0x8993ab,depthTest:false}), bright=new THREE.MeshBasicMaterial({color:0x62eac1,depthTest:false});
  let covered=0;
  for(const b of rig.bones){
    const node=joints.get(b.index),chosen=active.has(String(b.hash).toLowerCase());
    if(chosen)covered++;
    const mark=new THREE.Mesh(ball,chosen?bright:dim);mark.name='joint-marker:'+b.name;mark.userData.clipCovered=chosen;mark.renderOrder=2;node.add(mark);
    if(b.parent_index===null)continue;
    const a=model.worldToLocal(node.getWorldPosition(new THREE.Vector3())),p=model.worldToLocal(joints.get(b.parent_index).getWorldPosition(new THREE.Vector3()));
    points.push(p.x,p.y,p.z,a.x,a.y,a.z);
    activeSegments.push(chosen);
    const rgb=chosen?[.25,.93,.74]:[.46,.51,.67];lineColors.push(...rgb,...rgb);
  }
  const linesGeom=new THREE.BufferGeometry();
  linesGeom.setAttribute('position',new THREE.Float32BufferAttribute(points,3));
  linesGeom.setAttribute('color',new THREE.Float32BufferAttribute(lineColors,3));
  const wire=new THREE.LineSegments(linesGeom,new THREE.LineBasicMaterial({vertexColors:true,depthTest:false}));wire.renderOrder=2;
  wire.name='WWE bone hierarchy';wire.userData.activeSegments=activeSegments;model.add(wire);
  attachBody(model,rig,joints,$('body-mesh').value,$('display-rig').value);
  colorSkeleton(model,'attacker');
  scene.add(model);
  const bound=new THREE.Box3().setFromObject(model);if(bound.isEmpty())throw Error('No usable WWE skeleton geometry');
  // Camera framing must not rewrite the authored actor coordinate space.
  // The native bone-line overlay is controlled by the Skeleton checkbox.
  setSkeletonVisible(model,$('bones').checked);
  frame();
  $('status').textContent=`${rig.name}: ${rig.bones.length} named bones · ${active.size?covered+'/'+active.size+' clip IDs on this rig · ':''}Skel reference pose.`;
}
function updateRigLines(target=model,rig=currentRig,nodes=joints){
  const wire=target?.getObjectByName('WWE bone hierarchy');if(!wire||!rig)return;
  const array=wire.geometry.attributes.position.array;let i=0;
  target.updateMatrixWorld(true);
  for(const b of rig.bones){
    if(b.parent_index===null)continue;
    const a=target.worldToLocal(nodes.get(b.parent_index).getWorldPosition(new THREE.Vector3()));
    const p=target.worldToLocal(nodes.get(b.index).getWorldPosition(new THREE.Vector3()));
    array.set([a.x,a.y,a.z,p.x,p.y,p.z],i);i+=6;
  }
  wire.geometry.attributes.position.needsUpdate=true;wire.geometry.computeBoundingSphere();
  updateBody(target);
}
function evaluatePosition(){
  if(!motion||!currentRig)return;
  if(motionActors.length){
    const seconds=position/motion.sampling_rate;
    for(const actor of motionActors){
      const requested=seconds*actor.data.sampling_rate;
      const gap=actor.role==='defender'?actor.data.defender_ragdoll_start:null;
      const physics=Number.isFinite(gap)&&requested>=gap;
      const at=Math.min(actor.data.frame_count-1,physics?Math.max(0,gap-1):requested);
      if(!physics){if(actor.previewRagdoll)for(const bind of actor.rig.bones){const node=actor.nodes.get(bind.index);node.position.set(...bind.local_translation.map(x=>x*RIG_SCALE));node.rotation.set(...bind.local_euler_degrees.map(x=>x*RIG_DEG),'ZYX');node.scale.set(1,1,1);}actor.previewRagdoll=null;actor.ragdollTime=null;}
      for(const t of nativeFrame(actor.data,at)){
        if(t.bone_index===null)continue;
        const node=actor.nodes.get(t.bone_index),bind=actor.rig.bones[t.bone_index];if(!node)continue;
        node.position.set(...bind.local_translation.map((x,i)=>(x+t.translation[i])*RIG_SCALE));node.quaternion.set(...t.rotation).normalize();
      }
    }
    // Both rigs must finish evaluating before computing native actor docking.
    // This follows J_Opponent throughout lifts, throws and repositioning.
    const physicalDefender=motionActors.find(a=>a.role==='defender'&&Number.isFinite(a.data.defender_ragdoll_start)&&seconds*a.data.sampling_rate>=a.data.defender_ragdoll_start);
    if(!physicalDefender)pairedPlacement?.update(seconds);
    else{
      const elapsed=seconds-physicalDefender.data.defender_ragdoll_start/physicalDefender.data.sampling_rate;
      if(!physicalDefender.previewRagdoll||elapsed<(physicalDefender.ragdollTime??0)){pairedPlacement?.update(seconds);physicalDefender.previewRagdoll=createPreviewRagdoll(physicalDefender);}
      physicalDefender.previewRagdoll.update(elapsed);physicalDefender.ragdollTime=elapsed;
    }
    for(const actor of motionActors){actor.model.userData.nativePoseSampled=true;updateRigLines(actor.model,actor.rig,actor.nodes);}
    $('seek').value=position;$('time').value=`${seconds.toFixed(2)}s · ${position.toFixed(1)}f`;return;
  }
  for(const t of nativeFrame(motion,position)){
    if(t.bone_index===null)continue;
    const node=joints.get(t.bone_index),bind=currentRig.bones[t.bone_index];if(!node)continue;
    node.position.set(...bind.local_translation.map((x,i)=>(x+t.translation[i])*RIG_SCALE));
    node.quaternion.set(...t.rotation).normalize();
  }
  model.userData.nativePoseSampled=true;updateRigLines();$('seek').value=position;
  $('time').value=`${(position/motion.sampling_rate).toFixed(2)}s · ${position.toFixed(1)}f`;
}
function loadNativeMotion(data,name,autoplay=false){
  noPlayback();
  if(!data?.playback_ready||data.decoder!=='wwe26-segmented-quantized-v1'){
    dispose();$('status').textContent=data?.reason||'This clip has no matching bones on the selected rig.';return;
  }
  if(!Array.isArray(data.tracks)||!Number.isInteger(data.frame_count)||data.frame_count<1||data.frame_count>65535||!Number.isFinite(data.sampling_rate)||data.sampling_rate<=0)throw Error('Invalid native motion response');
  drawWweRig(data.rig,data.tracks.map(t=>t.hash));motion=data;
  nativeClip={name:name||data.clip_id,id:data.clip_id};$('clip-name').textContent=nativeClip.name;
  $('clip-meta').textContent=`${data.frame_count} samples · ${data.sampling_rate} Hz · ${data.duration.toFixed(3)}s · ${data.matched_bones}/${data.tracks.length} mapped bones`;
  $('seek').max=data.frame_count-1;$('seek').disabled=data.frame_count<=1;
  $('play').disabled=data.frame_count<=1;$('speed').disabled=false;$('loop').disabled=false;
  model.position.set(0,0,0);evaluatePosition();
  const bounds=new THREE.Box3().setFromObject(model);
  // Preserve clip root translation; frame() moves the camera only.
  frame();$('status').textContent=embeddedPlayer?(data.unmatched_bones?'Some tracks are outside the selected skeleton.':'Ready'):`Native .clip skeletal motion · ${data.rig.name}${data.unmatched_bones?' · '+data.unmatched_bones+' tracks outside this rig':''}${data.auxiliary_channels.length?' · '+data.auxiliary_channels.length+' auxiliary scalar channels':''}`;
  $('status').hidden=embeddedPlayer&&!data.unmatched_bones;
  playing=!!autoplay&&!$('play').disabled;previousTime=null;$('play').textContent=playing?'Pause':'Play';
}
function loadPairedMotion(actors,title,autoplay=false){
  const colors=ACTOR_COLORS;
  if(!Array.isArray(actors)||actors.length<2||actors.length>4||actors.some(actor=>!actor.data?.playback_ready))throw Error('Invalid native actor motion');
  if(new Set(actors.map(actor=>actor.role)).size!==actors.length||actors.some(actor=>!(actor.role in colors)))throw Error('Invalid native actor roles');
  loadNativeMotion(actors[0].data,title,false);
  const rendered=[{...actors[0],model,nodes:joints,rig:currentRig}];
  for(const actor of actors.slice(1)){
    drawWweRig(actor.data.rig,actor.data.tracks.map(track=>track.hash),true);
    rendered.push({...actor,model,nodes:joints,rig:currentRig});
  }
  const group=new THREE.Group();group.name='Native actor casts';
  for(const actor of rendered){
    group.add(actor.model);actor.model.position.set(0,0,0);
    colorSkeleton(actor.model,actor.role);
  }
  scene.add(group);model=group;joints=rendered[0].nodes;currentRig=rendered[0].rig;motionActors=rendered;
  const end=Math.max(...actors.map(actor=>(actor.data.frame_count-1)/actor.data.sampling_rate));
  motion={...actors[0].data,frame_count:Math.ceil(end*actors[0].data.sampling_rate)+1};position=0;
  // Construct the attachment after both actors have sampled frame zero.
  evaluatePosition();pairedPlacement=placePairedActors(rendered[0],rendered[1]);const placement=pairedPlacement;frame();
  $('actor-control').hidden=false;$('actor-view').innerHTML='<option value="both">All actors</option>'+actors.map(a=>'<option value="'+a.role+'">'+a.role+'</option>').join('');$('actor-view').value='both';
  $('seek').max=motion.frame_count-1;$('seek').disabled=motion.frame_count<=1;$('play').disabled=motion.frame_count<=1;$('speed').disabled=false;$('loop').disabled=false;
  $('status').hidden=false;$('status').textContent=actors.map(a=>a.role).join(' + ')+' · '+(placement?'Native attacker/defender placement':'Relative placement unavailable');
  playing=autoplay&&!$('play').disabled;previousTime=null;$('play').textContent=playing?'Pause':'Play';
}
$('actor-view').onchange=()=>{for(const actor of motionActors)actor.model.visible=$('actor-view').value==='both'||$('actor-view').value===actor.role;frame();};
async function showWweRig(clipIds=rigClipIds){
  const generation=++loadGeneration;noPlayback();$('status').textContent='Loading skeleton…';
  const selected=$('wwe-rig-select').value;
  const response=await fetch(API_ROOT+'skeleton-rig?name='+encodeURIComponent(selected));
  if(!response.ok)throw Error('Could not load game skeleton ('+response.status+')');
  const rig=await response.json();if(generation!==loadGeneration)return;rigClipIds=Array.isArray(clipIds)?clipIds:[];
  drawWweRig(rig,rigClipIds);$('status').textContent='Skeleton ready';
}

$('wwe-rig-select').onchange=handle(async()=>{
  if(uploadedFile)return loadUploadedMember();
  const desired=$('wwe-rig-select').value;
  if(window.parent!==window){window.parent.postMessage({forge:true,type:'preview-rig-change',rigName:desired},location.origin);}
  await showWweRig();
});
function refreshPreviewBinding(){
  const actors=motionActors.length?motionActors:[{model,rig:currentRig,nodes:joints,role:model?.userData.actorRole||'attacker'}];
  for(const actor of actors){if(!actor.model||!actor.rig)continue;attachBody(actor.model,actor.rig,actor.nodes,$('body-mesh').value,$('display-rig').value);colorSkeleton(actor.model,actor.role);}
  if(motion)evaluatePosition();applySkeletonVisibility();frame();
}
$('body-mesh').onchange=refreshPreviewBinding;
$('display-rig').onchange=()=>{try{localStorage.setItem('forge.previewRig',$('display-rig').value);}catch{}refreshPreviewBinding();};
function applySkeletonVisibility(){
  const visible=$('bones').checked;
  const actors=motionActors.length?motionActors.map(a=>a.model):[model];
  for(const actor of actors)setSkeletonVisible(actor,visible);
  if(model)setSkeletonVisible(model,visible);
  $('skeleton-toggle').textContent=visible?'Hide skeleton':'Show skeleton';
  $('skeleton-toggle').setAttribute('aria-pressed',String(visible));
}
$('bones').onchange=applySkeletonVisibility;
$('skeleton-toggle').onclick=()=>{$('bones').checked=!$('bones').checked;applySkeletonVisibility();};
$('frame').onclick=frame;
new ResizeObserver(()=>{
  const width=Math.max(1,host.clientWidth),height=Math.max(1,host.clientHeight);
  renderer.setSize(width,height,false);camera.aspect=width/height;camera.updateProjectionMatrix();
}).observe(host);
$('play').onclick=()=>{if(!motion)return;if(position>=motion.frame_count-1)position=0;playing=!playing;previousTime=null;$('play').textContent=playing?'Pause':'Play';evaluatePosition();};
$('seek').oninput=()=>{position=Number($('seek').value);previousTime=null;evaluatePosition();};
$('speed').onchange=()=>{previousTime=null;};
$('open-native').onclick=()=>$('native-file').click();
async function uploadAPI(route,data){
  const response=await fetch(API_ROOT+route,{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:data});
  const result=await response.json();if(!response.ok)throw Error(result.error||'Could not read native clip');return result;
}
async function loadUploadedMember(){
  if(!uploadedFile)return;
  const generation=++loadGeneration;noPlayback();$('status').textContent='Loading native motion…';
  const member=$('native-member').hidden?-1:Number($('native-member').value);
  const route='clip-playback-upload?name='+encodeURIComponent(uploadedFile.name)+'&member='+member+'&rig='+encodeURIComponent($('wwe-rig-select').value);
  const data=await uploadAPI(route,uploadedFile.data);
  if(generation===loadGeneration){
    const name=uploadedFile.name+(member<0?'':' · Animation '+(member+1));
    loadNativeMotion(data,name);
    window.parent.postMessage({forge:true,type:'preview-local-file',name,rigName:$('wwe-rig-select').value,nativePlayback:data},location.origin);
  }
}
$('native-file').onchange=handle(async()=>{
  const file=$('native-file').files[0];if(!file)return;
  window.parent.postMessage({forge:true,type:'preview-local-file',name:file.name},location.origin);
  const generation=++loadGeneration;noPlayback();dispose();$('status').textContent='Loading animation…';if(file.size>128*1024*1024)throw Error('Native clip exceeds 128 MiB');const bytes=await file.arrayBuffer();if(generation!==loadGeneration)return;uploadedFile={name:file.name,data:bytes};
  const members=$('native-member');members.hidden=true;members.replaceChildren();
  if(file.name.toLowerCase().endsWith('.clips')){
    const info=await uploadAPI('clip-collection-upload?name='+encodeURIComponent(file.name),uploadedFile.data);
    if(generation!==loadGeneration)return;
    for(const row of info.rows){const o=document.createElement('option');o.value=row.index;o.textContent='Animation '+(row.index+1);members.append(o);}
    members.hidden=false;
  }
  await loadUploadedMember();
});
$('native-member').onchange=handle(()=>loadUploadedMember());
renderer.setAnimationLoop(now=>{
  try{
    if(playing&&motion){
      if(previousTime!==null)position+=(now-previousTime)/1000*motion.sampling_rate*Number($('speed').value);
      const end=motion.frame_count-1;
      if(position>=end){if($('loop').checked&&end>0)position%=end;else{position=end;playing=false;$('play').textContent='Play';}}
      evaluatePosition();
    }
  }catch(error){noPlayback();$('status').textContent=window.forgeFriendlyError?.(error)||error.message;}
  previousTime=now;controls.update();renderer.render(scene,camera);
});
showSelectedClip();
window.addEventListener('message',event=>{
  if(event.origin!==location.origin||event.data?.forge!==true)return;
  if(event.data.type==='playback-pause'){playing=false;previousTime=null;$('play').textContent='Play';return;}
  if(event.data.type==='rig-preview'){
    ++loadGeneration;uploadedFile=null;$('native-member').hidden=true;
    const rigName=event.data.rigName;
    if([...$('wwe-rig-select').options].some(o=>o.value===rigName))$('wwe-rig-select').value=rigName;
    nativeClip={
      name:String(event.data.clipName||event.data.clipId||'Selected native .clip').slice(0,256),
      id:event.data.clipId?String(event.data.clipId).slice(0,128):null,
      frames:Number.isInteger(event.data.framecount)&&event.data.framecount>=0?event.data.framecount:null,
    };
    showSelectedClip();
    if(event.data.nativePlayback){
      try{if(event.data.pairedPlayback)loadPairedMotion(event.data.pairedPlayback,nativeClip.name,event.data.autoplay===true);else {loadNativeMotion(event.data.nativePlayback,nativeClip.name,event.data.autoplay===true);colorSkeleton(model,event.data.actorRole||'attacker');}}catch(e){noPlayback();$('status').textContent=window.forgeFriendlyError?.(e)||e.message;}
      return;
    }
    showWweRig(event.data.ids).catch(e=>{$('status').textContent=window.forgeFriendlyError?.(e)||e.message;});
    return;
  }
  if(event.data.type!=='definition')return;
  ++loadGeneration;uploadedFile=null;$('native-member').hidden=true;nativeClip=null;rigClipIds=[];showSelectedClip();dispose();
  const name=String(event.data.name||'Unknown').slice(0,200);
  const animation=String(event.data.animationName||name).slice(0,256);
  $('clip-name').textContent=animation+' · '+name;
  $('status').textContent=String(event.data.status||'Loading animation…').slice(0,400);
});
window.parent.postMessage({forge:true,type:'preview-ready'},location.origin);
