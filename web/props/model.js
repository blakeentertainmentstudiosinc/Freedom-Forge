import * as THREE from './vendor/three.module.js';
import {OrbitControls} from './vendor/OrbitControls.js';
import {OBJLoader} from './vendor/OBJLoader.js';
import {OBJExporter} from './vendor/OBJExporter.js';
import {FBXLoader} from './vendor/FBXLoader.js';
import {GLTFLoader} from './vendor/GLTFLoader.js';
import {makeView,disposeTree} from './scene-environment.js';
const $=id=>document.getElementById(id),app=makeView($('view')),controls=new OrbitControls(app.camera,$('view'));controls.enableDamping=true;let object=null,file=null,mixer=null,playing=false,last=0;
const manager=new THREE.LoadingManager();manager.setURLModifier(url=>url.startsWith('data:')||url.startsWith('blob:')?url:'data:image/gif;base64,R0lGODlhAQABAAD/ACwAAAAAAQABAAACADs=');
$('open').onclick=()=>$('file').click();
function fit(){if(!object)return;const bounds=new THREE.Box3().setFromObject(object),center=bounds.getCenter(new THREE.Vector3()),size=bounds.getSize(new THREE.Vector3()).length();controls.target.copy(center);app.camera.position.copy(center).add(new THREE.Vector3(size*.7,size*.45,size*.8));app.camera.near=Math.max(.001,size/10000);app.camera.far=Math.max(100,size*20);app.camera.updateProjectionMatrix();controls.update();}
async function openFile(f){try{
 if(!f)return;if(f.size>96*1024*1024)throw Error('Model exceeds 96 MiB');file=f;if(object){disposeTree(object);object=null;}mixer?.stopAllAction();mixer=null;playing=false;$('play-model').disabled=true;$('export-obj').disabled=true;$('export').disabled=false;$('package').disabled=!/\.(mdl|mcd)$/i.test(f.name);
 let animations=[];
 if(/\.obj$/i.test(f.name)){const text=await f.text();if((text.match(/^v\s/gm)||[]).length>500000)throw Error('OBJ exceeds 500,000 vertices');object=new OBJLoader(manager).parse(text);}
 else if(/\.fbx$/i.test(f.name)){object=new FBXLoader(manager).parse(await f.arrayBuffer(),'');animations=object.animations||[];}
 else if(/\.(glb|gltf)$/i.test(f.name)){
  const bytes=await f.arrayBuffer();if(/\.gltf$/i.test(f.name)){const doc=JSON.parse(new TextDecoder().decode(bytes));if((doc.buffers||[]).some(b=>b.uri&&!b.uri.startsWith('data:')))throw Error('Embed external glTF buffers or use GLB to import this model');}
  const parsed=await new GLTFLoader(manager).parseAsync(bytes,'');object=parsed.scene;animations=parsed.animations;
 }else{$('message').textContent=f.name+' · '+f.size.toLocaleString()+' bytes · inspecting native header…';parent.postMessage({forge:true,type:'model-inspect',file:f},location.origin);return;}
 let triangles=0,vertices=0;object.traverse(o=>{if(o.isMesh){const pos=o.geometry.attributes.position;if(!pos)return;vertices+=pos.count;triangles+=(o.geometry.index?.count||pos.count)/3;o.castShadow=true;if(o.material){for(const m of Array.isArray(o.material)?o.material:[o.material])m.wireframe=$('wire').checked;}}});
 if(vertices>1000000)throw Error('Model exceeds 1,000,000 vertices');app.scene.add(object);fit();$('export-obj').disabled=false;$('message').textContent=f.name+' · '+Math.round(triangles)+' triangles · '+animations.length+' animation(s)';
 if(animations.length){mixer=new THREE.AnimationMixer(object);mixer.clipAction(animations[0]).play();$('play-model').disabled=false;}
 }catch(e){$('message').textContent=e.message;}}
$('file').onchange=()=>openFile($('file').files[0]);
$('wire').onchange=()=>object?.traverse(o=>{if(o.isMesh&&o.material)for(const m of Array.isArray(o.material)?o.material:[o.material])m.wireframe=$('wire').checked;});$('fit').onclick=fit;
function download(blob,name){const a=document.createElement('a'),url=URL.createObjectURL(blob);a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
$('export').onclick=()=>{if(file)download(file,file.name);};
$('export-obj').onclick=()=>{
 if(!object)return;object.updateMatrixWorld(true);const group=new THREE.Group();
 object.traverse(o=>{if(!o.isMesh)return;const geometry=o.geometry.clone(),positions=geometry.attributes.position,v=new THREE.Vector3();
  // Bake the currently displayed skinned/morphed pose into a standard mesh.
  for(let i=0;i<positions.count;i++){o.getVertexPosition(i,v);v.applyMatrix4(o.matrixWorld);positions.setXYZ(i,v.x,v.y,v.z);}geometry.computeVertexNormals();const mesh=new THREE.Mesh(geometry);mesh.name=o.name;group.add(mesh);
 });
 download(new Blob([new OBJExporter().parse(group)],{type:'text/plain'}),(file?.name.replace(/\.[^.]+$/,'')||'Forge_Model')+'.obj');disposeTree(group);
};
$('play-model').onclick=()=>{playing=!playing;$('play-model').textContent=playing?'Pause model':'Play model animation';};
$('package').onclick=()=>{if(file)parent.postMessage({forge:true,type:'stage-native-model',file},location.origin);};
addEventListener('message',event=>{if(event.origin===location.origin&&event.source===parent&&event.data?.forge&&event.data.type==='model-open'&&event.data.file instanceof Blob)openFile(event.data.file);else if(event.origin===location.origin&&event.source===parent&&event.data?.forge&&event.data.type==='model-inspection'){$('message').textContent=event.data.text;}});
parent.postMessage({forge:true,type:'model-ready'},location.origin);
function animate(time){requestAnimationFrame(animate);const dt=last?Math.min(.05,(time-last)/1000):0;last=time;if(playing)mixer?.update(dt);controls.update();app.renderer.render(app.scene,app.camera);}requestAnimationFrame(animate);
