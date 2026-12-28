// Male-only, topology-aware weight repair for Forge's procedural preview rig.
// The source mesh, triangles and female skin are preserved. In particular,
// do not create secondary forearm cylinders: they overlap the original mesh.
const length3=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1],a[2]-b[2]);
function kind(name){
  if(/(?:IndexF|MiddleF|RingF|PinkyF|ThumbF)/.test(name))return 'hand';
  if(/J_(?:Clavicle|Shoulder|Elbow|Wrist)_[LR]/.test(name))return 'arm-'+name.slice(-1);
  if(/J_(?:Leg|Knee|Foot|Toe)_[LR]/.test(name))return 'leg-'+name.slice(-1);
  return 'torso';
}
function compatible(a,b){return a===b||a==='torso'&&/^(arm|leg)-/.test(b)||b==='torso'&&/^(arm|leg)-/.test(a);}
function toWeights(t,i){
  const result=new Map();for(let j=0;j<4;j++){
    const v=t.skinWeights[i*4+j];if(v>1e-8){const id=t.skinIndices[i*4+j];result.set(id,(result.get(id)||0)+v);}
  }return result;
}
function putWeights(t,i,w){
  const top=[...w].filter(x=>x[1]>1e-7).sort((a,b)=>b[1]-a[1]).slice(0,4);
  const sum=top.reduce((n,[,value])=>n+value,0)||1;
  for(let j=0;j<4;j++){
    t.skinIndices[i*4+j]=top[j]?.[0]??0;
    t.skinWeights[i*4+j]=top[j]?top[j][1]/sum:0;
  }
}
// Keep the female body exactly as it appeared in 0.8.30, except that the
// unintended secondary forearm sleeves are never generated. The local seam
// smoothing below is preserved byte-for-byte from the old preview repair.
const hypot3=(x,y,z)=>Math.hypot(x,y,z);
function repairFemaleWeights(t){
  const points=[];for(let i=0;i<t.positions.length;i+=3)points.push(t.positions.slice(i,i+3));
  const weights=points.map((_,i)=>new Map(Array.from({length:4},(_,k)=>[
    t.skinIndices[i*4+k],t.skinWeights[i*4+k]]).filter(x=>x[1]>1e-7)));
  // Smooth only local structural seams, never the fingers, palms or face.
  const zone=([x,y,z])=>{
    const ax=Math.abs(x);
    if(y>-.995&&y<-.75&&ax<.24)return 'hip';
    if(y> -1.48&&y< -1.24&&ax>.10&&ax<.34)return x>0?'arm-pit-L':'arm-pit-R';
    if(y> -1.26&&y< -1.01&&ax>.30&&ax<.60)return x>0?'forearm-L':'forearm-R';
    return '';
  };
  const fingerBones=new Set(t.bones.map((b,i)=>/IndexF|MiddleF|RingF|PinkyF|ThumbF/.test(b.name)?i:-1).filter(i=>i>=0));
  const regions=points.map((point,i)=>[...weights[i]].some(([bone,value])=>fingerBones.has(bone)&&value>0)?'':zone(point)),neighbors=points.map(()=>new Set());
  for(let f=0;f<t.triangles.length;f+=3){
    const q=t.triangles.slice(f,f+3);
    for(let j=0;j<3;j++){
      const a=q[j],b=q[(j+1)%3];if(a===b||!regions[a]||regions[a]!==regions[b])continue;
      const A=points[a],B=points[b];
      if(hypot3(A[0]-B[0],A[1]-B[1],A[2]-B[2])>.1)continue;
      neighbors[a].add(b);neighbors[b].add(a);
    }
  }
  for(let pass=0;pass<2;pass++){
    const next=weights.map((w,i)=>{
      if(!neighbors[i].size)return w;
      const avg=new Map();
      for(const n of neighbors[i])for(const [k,v] of weights[n])avg.set(k,(avg.get(k)||0)+v/neighbors[i].size);
      const total=new Map(w);for(const [k,v] of avg)total.set(k,(total.get(k)||0)*.7+v*.3);
      for(const [k,v] of w)if(!avg.has(k))total.set(k,v*.7);
      return total;
    });weights.splice(0,weights.length,...next);
  }
  // Protect lower chest vertices from unintended neck/head influence.
  const names=new Map(t.bones.map((b,i)=>[b.name,i]));
  for(let i=0;i<points.length;i++){
    const [x,y]=points[i];if(Math.abs(x)>=.18||y< -1.39||y> -1.18)continue;
    const chest=names.get('J_Chest');if(chest===undefined)continue;
    for(const n of ['J_Head','J_Neck']){
      const index=names.get(n);if(index===undefined)continue;
      const value=weights[i].get(index)||0;if(!value)continue;
      weights[i].set(index,value*.25);
      weights[i].set(chest,(weights[i].get(chest)||0)+value*.75);
    }
  }
  const assign=(i,w)=>{
    const all=[...w.entries()].filter(x=>x[1]>0).sort((a,b)=>b[1]-a[1]).slice(0,4);
    const sum=all.reduce((a,x)=>a+x[1],0)||1;
    for(let k=0;k<4;k++){t.skinIndices[i*4+k]=all[k]?.[0]??0;t.skinWeights[i*4+k]=all[k]?all[k][1]/sum:0;}
  };
  for(let i=0;i<points.length;i++)if(regions[i]||Math.abs(points[i][0])<.18)assign(i,weights[i]);
  return t;
}

export function repairPreviewBody(source,bodyKind='male'){
  const t={...source,positions:source.positions.slice(),triangles:source.triangles.slice(),
    skinIndices:source.skinIndices.slice(),skinWeights:source.skinWeights.slice()};
  // Preserve the female preview's previous seam weights, but never create
  // separate sleeve meshes. The male repair below is independent.
  if(bodyKind==='female')return repairFemaleWeights(t);
  if(bodyKind!=='male')return t;
  const count=t.positions.length/3;
  const points=Array.from({length:count},(_,i)=>t.positions.slice(i*3,i*3+3));
  const labels=t.bones.map(b=>kind(b.name));
  const maps=Array.from({length:count},(_,i)=>toWeights(t,i));
  const hand=maps.map(m=>[...m].some(([id,w])=>labels[id]==='hand'&&w>1e-6));
  const major=maps.map(m=>labels[[...m].sort((a,b)=>b[1]-a[1])[0]?.[0]??0]);
  const neighbors=Array.from({length:count},()=>new Map());
  for(let f=0;f<t.triangles.length;f+=3){
    const tri=t.triangles.slice(f,f+3);
    for(let k=0;k<3;k++){
      const i=tri[k],j=tri[(k+1)%3];
      if(i===j||hand[i]||hand[j]||!compatible(major[i],major[j]))continue;
      const d=length3(points[i],points[j]);
      if(d>.18||d<1e-8)continue;
      // Do not blend across opposite limbs or across the model's midline.
      if(major[i]!==major[j]&&major[i]!=='torso'&&major[j]!=='torso')continue;
      const strength=Math.exp(-Math.pow(d/.115,2));
      neighbors[i].set(j,Math.max(strength,neighbors[i].get(j)||0));
      neighbors[j].set(i,Math.max(strength,neighbors[j].get(i)||0));
    }
  }
  // Locate structural seams on the actual connected surface, instead of
  // guessing arbitrary rectangular regions in world coordinates.
  const seam=new Set();
  for(let i=0;i<count;i++){
    if(hand[i])continue;
    for(const j of neighbors[i].keys()){
      if(major[i]!==major[j]&&(major[i]==='torso'||major[j]==='torso')){seam.add(i);seam.add(j);}
    }
  }
  const border=new Set(seam);
  for(const i of seam)for(const j of neighbors[i].keys())border.add(j);
  // Anchor each vertex to its original weights, but diffuse influences
  // across armpit and hip/leg seams. Keep hands and head untouched.
  let current=maps;
  for(let pass=0;pass<3;pass++){
    const next=current.slice();
    for(const i of border){
      if(hand[i]||!neighbors[i].size||points[i][1]<-1.51)continue;
      let denom=0;const avg=new Map();
      for(const [j,weight] of neighbors[i]){
        if(hand[j])continue;
        denom+=weight;
        for(const [id,v] of current[j])avg.set(id,(avg.get(id)||0)+weight*v);
      }
      if(denom<1e-8)continue;
      // Every pass retains the original topology's anatomical identity.
      const blend=seam.has(i)?.28:.14;
      const merged=new Map();
      for(const [id,w] of maps[i])merged.set(id,(merged.get(id)||0)+(1-blend)*w);
      for(const [id,w] of avg){
        if(labels[id]==='hand')continue;
        // No joint can be borrowed from the opposite-side limb.
        if(major[i]==='arm-L'&&/-(?:R)$/.test(labels[id])||
           major[i]==='arm-R'&&/-(?:L)$/.test(labels[id])||
           major[i]==='leg-L'&&/-(?:R)$/.test(labels[id])||
           major[i]==='leg-R'&&/-(?:L)$/.test(labels[id]))continue;
        merged.set(id,(merged.get(id)||0)+blend*w/denom);
      }
      next[i]=merged;
    }
    current=next;
  }
  for(const i of border)if(!hand[i])putWeights(t,i,current[i]);
  // Source geometry has intentionally been left untouched. All repairs are
  // performed on existing vertices, so there are no overlaid forearm shells.
  return t;
}
