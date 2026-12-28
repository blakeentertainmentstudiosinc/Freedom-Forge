// Keep the attacker as the world-space reference when presenting paired WWE
// motion. Native J_Opponent is useful during a dock, but it is NOT a reliable
// actor transform for the entire clip (it can reset or switch during throws).
// Never compound full 4x4 transforms into an actor with a reflected Y axis.
import * as THREE from '../vendor/three@0.170.0/build/three.module.js';
const POSITION_SAFETY_METRES=2.65;
const MAX_CONTINUOUS_SPEED=6.5; // m/s; reject discontinuous attachment teleports
const FRAME_SLACK=.12;         // permit quick wrestling contacts at low FPS
function bone(actor,name){
  const b=actor?.rig?.bones?.find(item=>item.name===name);
  return b&&actor.nodes?.get(b.index);
}
function hasAuthoredAnchor(actor){
  const b=actor?.rig?.bones?.find(item=>item.name==='J_Opponent');
  return !!b&&actor.data?.tracks?.some(t=>String(t.hash).toLowerCase()===String(b.hash).toLowerCase()&&t.bone_index!==null);
}
function hasAuthoredHeading(actor){
  const b=actor?.rig?.bones?.find(item=>item.name==='J_Opponent');
  const track=b&&actor.data?.tracks?.find(t=>t.bone_index===b.index);
  const rotation=track?.rotation;
  return !!rotation&&(rotation.width>0||rotation.base?.slice(0,3).some(v=>Math.abs(v)>1e-6));
}
function localDelta(mover,worldDeltaStart,worldDeltaEnd){
  const parent=mover.model.parent;
  if(!parent)return worldDeltaEnd.clone().sub(worldDeltaStart);
  parent.updateWorldMatrix(true,false);
  return parent.worldToLocal(worldDeltaEnd.clone()).sub(parent.worldToLocal(worldDeltaStart.clone()));
}
export function createPairedPlacement(attacker,defender){
  const attackRoot=bone(attacker,'J_Root');
  const defendRoot=bone(defender,'J_Root');
  if(!attackRoot||!defendRoot)return null;
  // The defender's model is ALWAYS the movable model. Some clips author
  // J_Opponent only on the defender; reverse the anchor relationship rather
  // than unexpectedly moving the attacker across the scene.
  const attackerMarker=hasAuthoredAnchor(attacker)?bone(attacker,'J_Opponent'):null;
  const defenderMarker=!attackerMarker&&hasAuthoredAnchor(defender)?bone(defender,'J_Opponent'):null;
  if(!attackerMarker&&!defenderMarker)return null;
  const target=defenderMarker||defendRoot,source=attackerMarker||attackRoot;
  const referenceRoot=attackerMarker?attackRoot:defendRoot;
  const marker=attackerMarker||defenderMarker;
  const authoredHeading=hasAuthoredHeading(attackerMarker?attacker:defender);
  let lastTime=null,suspended=false,anomalies=0;
  const pos=()=>new THREE.Vector3();
  return {
    source:'attacker',target:'defender',bone:'J_Opponent',
    docking:(attackerMarker?attacker: defender).placement?.docking||[],
    get suspended(){return suspended;},get anomalies(){return anomalies;},
    update(seconds){
      attacker.model.updateWorldMatrix(true,true);
      defender.model.updateWorldMatrix(true,true);
      const from=source.getWorldPosition(pos()),to=target.getWorldPosition(pos());
      const root=referenceRoot.getWorldPosition(pos());
      const distance=marker.getWorldPosition(pos()).distanceTo(root);
      // Resolve the native dock frame including heading. Both actor spaces
      // carry the same Y reflection, which cancels in the frame difference.
      const change=new THREE.Matrix4().multiplyMatrices(source.matrixWorld,target.matrixWorld.clone().invert());
      const desired=new THREE.Matrix4().multiplyMatrices(change,defender.model.matrixWorld);
      const parent=defender.model.parent;
      if(parent)desired.premultiply(parent.matrixWorld.clone().invert());
      // Remove this actor's fixed reflection before extracting its rotation.
      const scale=defender.model.scale;
      const unscaled=desired.clone().multiply(new THREE.Matrix4().makeScale(1/scale.x,1/scale.y,1/scale.z));
      const desiredPosition=new THREE.Vector3().setFromMatrixPosition(desired);
      const desiredRotation=new THREE.Quaternion().setFromRotationMatrix(unscaled).normalize();
      if(!authoredHeading){desiredPosition.copy(defender.model.position).add(localDelta(defender,to,from));desiredRotation.copy(defender.model.quaternion);}
      const delta=desiredPosition.clone().sub(defender.model.position);
      const time=Number(seconds);
      const seek=Number.isFinite(time)&&lastTime!==null&&(
        time<lastTime-1e-6||time-lastTime>.45);
      const dt=Number.isFinite(time)&&lastTime!==null?Math.max(0,time-lastTime):0;
      if(seek)suspended=false;
      lastTime=Number.isFinite(time)?time:null;
      // Even an authored marker may jump to a default/bad origin mid-move.
      // During continuous playback don't interpret that as actor locomotion.
      if(!Number.isFinite(distance)||distance>POSITION_SAFETY_METRES||
          !Number.isFinite(delta.length())){anomalies++;suspended=true;return false;}
      if(!seek&&dt>0&&dt<.45&&delta.length()>FRAME_SLACK+MAX_CONTINUOUS_SPEED*dt){
        anomalies++;suspended=true;return false;
      }
      if(suspended){
        if(delta.length()>.20)return false;
        suspended=false;
      }
      defender.model.position.copy(desiredPosition);
      defender.model.quaternion.copy(desiredRotation);
      defender.model.updateWorldMatrix(true,true);
      return true;
    },
  };
}
export function placePairedActors(attacker,defender){
  const placement=createPairedPlacement(attacker,defender);
  placement?.update(0);
  return placement;
}
