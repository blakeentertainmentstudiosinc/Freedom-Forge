import * as THREE from './vendor/three.module.js';
export const ENVIRONMENT_KEY='forge-shared-ring-v1';
export const defaults={ringWidth:6.1,ropeHeight:1.35,ropeSpacing:.43,ropeColor:'#c73e45',matColor:'#c9ced7',apronColor:'#19212c',props:[]};
export function loadEnvironment(){try{const v=JSON.parse(localStorage.getItem(ENVIRONMENT_KEY)||'null');return validateEnvironment({...defaults,...v});}catch{return structuredClone(defaults);}}
export function validateEnvironment(v){
 const x={...defaults,...v};for(const [k,lo,hi] of [['ringWidth',4,9],['ropeHeight',.9,1.8],['ropeSpacing',.2,.55]])if(!Number.isFinite(x[k])||x[k]<lo||x[k]>hi)throw Error('Ring dimensions outside preview range');
 for(const k of ['ropeColor','matColor','apronColor'])if(!/^#[0-9a-f]{6}$/i.test(x[k]))throw Error('Expected a six-digit color');
 if(!Array.isArray(x.props)||x.props.length>100)throw Error('Scene supports at most 100 preview props');
 x.props=x.props.map(p=>{if(!['table','ladder','chair','box'].includes(p.kind)||!Array.isArray(p.position)||p.position.length!==3||p.position.some(v=>!Number.isFinite(v)||Math.abs(v)>30)||!Number.isFinite(p.rotation))throw Error('Invalid prop placement');return {...p};});return x;
}
export function saveEnvironment(v){v=validateEnvironment(v);localStorage.setItem(ENVIRONMENT_KEY,JSON.stringify(v));return v;}
const material=(color)=>new THREE.MeshStandardMaterial({color,roughness:.8,metalness:.05});
function box(group,size,pos,color){const mesh=new THREE.Mesh(new THREE.BoxGeometry(...size),material(color));mesh.position.set(...pos);mesh.castShadow=true;mesh.receiveShadow=true;group.add(mesh);return mesh;}
export function buildEnvironment(options=loadEnvironment()){
 const root=new THREE.Group(),w=options.ringWidth,h=w/2,ropeMat=material(options.ropeColor);root.name='Shared Forge ring & props';
 box(root,[w+.28,.72,w+.28],[0,-.47,0],options.apronColor);box(root,[w,.08,w],[0,-.04,0],options.matColor);
 const ropeMeshes=[];
 for(const x of [-h,h])for(const z of [-h,h]){box(root,[.11,1.6,.11],[x,.65,z],'#3a414d');for(let i=0;i<3;i++)box(root,[.24,.15,.24],[x,options.ropeHeight-i*options.ropeSpacing,z],'#202936');}
 for(let level=0;level<3;level++)for(let side=0;side<4;side++){
  const height=options.ropeHeight-level*options.ropeSpacing;
  const a=side<2?new THREE.Vector3(-h,height,side===0?-h:h):new THREE.Vector3(side===2?-h:h,height,-h);
  const b=side<2?new THREE.Vector3(h,height,side===0?-h:h):new THREE.Vector3(side===2?-h:h,height,h);
  const m=new THREE.Mesh(new THREE.CylinderGeometry(.018,.018,a.distanceTo(b),10),ropeMat);m.position.copy(a).add(b).multiplyScalar(.5);m.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0),b.clone().sub(a).normalize());root.add(m);ropeMeshes.push({mesh:m,a,b,radius:.018});
 }
 for(const [i,p] of options.props.entries()){
  const g=new THREE.Group();g.name=p.kind+' '+(i+1);g.position.fromArray(p.position);g.rotation.y=p.rotation;g.userData.propIndex=i;
  if(p.kind==='table'){box(g,[1.8,.08,.78],[0,.78,0],'#aa794d');for(const x of [-.66,.66])box(g,[.08,.78,.64],[x,.38,0],'#41454c');}
  else if(p.kind==='ladder'){for(const x of [-.27,.27])box(g,[.07,2.3,.08],[x,1.15,0],'#b4bac4');for(let i=0;i<7;i++)box(g,[.55,.055,.08],[0,.16+i*.31,0],'#a5adb8');}
  else if(p.kind==='chair'){box(g,[.48,.04,.45],[0,.46,0],'#39414a');box(g,[.48,.46,.04],[0,.72,-.2],'#39414a');for(const x of [-.2,.2])for(const z of [-.17,.17])box(g,[.035,.45,.035],[x,.23,z],'#7e8895');}
  else box(g,[.8,.8,.8],[0,.4,0],'#806c57');root.add(g);
 }
 return {root,ropeMeshes,options};
}
export function disposeTree(root){root.traverse(o=>{o.geometry?.dispose();if(Array.isArray(o.material))o.material.forEach(m=>m.dispose());else o.material?.dispose();});root.removeFromParent();}
export function makeView(canvas){
 const renderer=new THREE.WebGLRenderer({canvas,antialias:true});renderer.setPixelRatio(Math.min(devicePixelRatio,2));renderer.shadowMap.enabled=true;renderer.shadowMap.type=THREE.PCFSoftShadowMap;
 const scene=new THREE.Scene();scene.background=new THREE.Color('#11171f');const camera=new THREE.PerspectiveCamera(40,1,.02,100);camera.position.set(7,5,8);
 scene.add(new THREE.HemisphereLight('#ddeaff','#363940',2));const light=new THREE.DirectionalLight('#fff1df',3);light.position.set(3,8,4);light.castShadow=true;light.shadow.mapSize.set(1024,1024);light.shadow.camera.left=-6;light.shadow.camera.right=6;light.shadow.camera.top=6;light.shadow.camera.bottom=-6;scene.add(light);
 const grid=new THREE.GridHelper(24,48,'#394451','#222c39');grid.position.y=-.86;scene.add(grid);
 function resize(){const w=canvas.clientWidth,h=canvas.clientHeight;renderer.setSize(w,h,false);camera.aspect=w/Math.max(h,1);camera.updateProjectionMatrix();}new ResizeObserver(resize).observe(canvas);resize();return {renderer,scene,camera};
}
