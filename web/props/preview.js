import * as THREE from './vendor/three.module.js';
import {OrbitControls} from './vendor/OrbitControls.js';
import {makeView,loadEnvironment,buildEnvironment,disposeTree,ENVIRONMENT_KEY} from './scene-environment.js';
import {ArticulatedActor,RAPIER,environmentPhysics} from './ragdoll.js';
const $=id=>document.getElementById(id),send=data=>parent.postMessage({forge:true,...data},location.origin);
let app,controls,environment,world,actors=[],motions=[],frame=0,playing=false,last=0,accumulator=0,ready=false,packetSerial=0;
const fps=()=>motions[0]?.data?.sampling_rate||30,maxFrame=()=>Math.max(0,...motions.map(m=>(m.data?.frame_count||1)-1));
function rebuild(){
 if(!ready)return;for(const a of actors)a.dispose();actors=[];world?.free();world=new RAPIER.World({x:0,y:-9.81,z:0});world.timestep=1/120;world.numSolverIterations=12;world.maxCcdSubsteps=4;
 environmentPhysics(world,environment,$('ropes').checked);actors=(motions.length?motions:[{role:'attacker',data:null}]).slice(0,4).map((m,i)=>new ArticulatedActor(app.scene,world,m.data,m.role,i));
 for(const a of actors){a.animate(frame,1/120);a.collision($('body-collision').checked);}world.step();actors.forEach(a=>a.draw());accumulator=0;
}
function reset(){frame=0;$('scrub').value=0;rebuild();}
function fit(){controls.target.set(0,.9,0);app.camera.position.set(4.8,3.2,5.5);controls.update();}
function update(time){requestAnimationFrame(update);if(!ready)return;const dt=Math.min(.06,last?(time-last)/1000:0);last=time;
 if(playing){frame+=dt*fps()*Number($('speed').value);if(frame>maxFrame()&&maxFrame()>0){if($('loop').checked&&$('physics').value==='animation')frame=0;else frame=maxFrame();}}
 const simulate=playing||$('physics').value==='drop'||actors.some(a=>a.dynamic);
 accumulator=simulate?Math.min(accumulator+dt,.1):0;
 while(accumulator>=1/120){const sampledFrame=playing?Math.max(0,frame-(accumulator-1/120)*fps()*Number($('speed').value)):frame;for(const a of actors){a.animate(sampledFrame,1/120);if($('physics').value==='drop'||$('physics').value==='frame'&&sampledFrame>=Number($('ragdoll-frame').value))a.release();a.drive(Number($('drive').value));}world.step();accumulator-=1/120;}
 if(!simulate){actors.forEach(a=>a.animate(frame,1/120));world.step();}actors.forEach(a=>a.draw());
 $('scrub').value=String(frame);$('frame').textContent=Math.floor(frame)+' / '+maxFrame();controls.update();app.renderer.render(app.scene,app.camera);
}
async function receive(event){if(event.origin!==location.origin||event.source!==parent||!event.data?.forge)return;const p=event.data;
 if(p.type==='definition'){$('message').textContent=p.animationName||p.name||p.status||'Loading motion…';return;}
 if(p.type==='rig-preview'){
  const serial=++packetSerial;const list=p.pairedPlayback?.length?p.pairedPlayback:[{role:p.actorRole||'attacker',name:p.clipName,data:p.nativePlayback}];
  motions=list.filter(m=>m.data?.playback_ready&&m.data.rig?.bones?.length);
  if(serial!==packetSerial)return;frame=0;playing=!!p.autoplay;$('play').textContent=playing?'Pause':'Play';$('scrub').max=String(maxFrame());$('physics').value='animation';
  $('message').textContent=motions.length?(p.clipName||'Native animation')+' · '+motions.length+' actor(s) · native rig with articulated preview body':p.nativePlayback?.reason||'No decoded native motion available. Physics mannequin is available for testing.';
  if(Array.isArray(p.ragdollFrames)&&p.ragdollFrames.length)$('ragdoll-frame').value=String(Math.round(p.ragdollFrames[0]));rebuild();send({type:'preview-loaded'});
 }
 if(p.type==='seek'||p.type==='preview-seek'){frame=Number(p.frame)||0;rebuild();}
 if(p.type==='play')playing=true;if(p.type==='pause')playing=false;
}
async function start(){try{
 $('message').textContent='Loading shared arena and articulated physics…';app=makeView($('view'));controls=new OrbitControls(app.camera,$('view'));controls.enableDamping=true;environment=buildEnvironment(loadEnvironment());app.scene.add(environment.root);await RAPIER.init();ready=true;rebuild();fit();
 $('play').onclick=()=>{playing=!playing;$('play').textContent=playing?'Pause':'Play';};$('reset').onclick=reset;$('fit').onclick=fit;
 $('scrub').oninput=()=>{frame=Number($('scrub').value);playing=false;$('play').textContent='Play';rebuild();};$('physics').onchange=()=>{rebuild();if($('physics').value==='drop')actors.forEach(a=>a.release());};
 $('ropes').onchange=rebuild;$('body-collision').onchange=()=>actors.forEach(a=>a.collision($('body-collision').checked));
 $('push').onclick=()=>{actors.forEach(a=>{a.release();a.parts.find(p=>p.name==='chest').body.applyImpulse({x:0,y:2,z:-20},true);});};
 addEventListener('message',e=>receive(e).catch(error=>{$('message').textContent=error.message;send({type:'error',message:error.message});}));
 addEventListener('storage',e=>{if(e.key===ENVIRONMENT_KEY){disposeTree(environment.root);environment=buildEnvironment(loadEnvironment());app.scene.add(environment.root);rebuild();}});
 $('message').textContent='Choose an animation in Forge. The articulated mannequin can also be tested with Ragdoll now.';send({type:'preview-ready'});requestAnimationFrame(update);
 }catch(error){$('message').textContent='Viewer could not start: '+error.message;send({type:'error',message:error.message});}}
start();
