'use strict';
const creatorRoles=['attacker','defender','partner','opponent2'];
const creatorPhases=['setup','reach','hold','transition','action','recovery','pin'];

async function refineCreator(ctx){
  const section=document.createElement('section');section.className='creator-native-library';
  section.innerHTML=`
    <h4>Pick a move part</h4>
    <p class="project-note">Add an animation to the timeline, or Play to preview it. Defender motion is included automatically unless you choose a single-actor move.</p>
    <div class="creator-pick-options">
      <label class="creator-check"><input type="checkbox" id="creator-paired" checked> Attacker + defender</label>
      <label class="creator-check"><input type="checkbox" id="creator-pose-only"> Tween-compatible poses</label>
    <label class="creator-check" title="Allows different ending and starting poses because the timeline tweens between them; matching skeleton channels are still required.">Pose tolerance <select id="creator-pose-tolerance"><option value="0.25">Tight</option><option value="0.65">Moderate</option><option value="1.1" selected>Tween-friendly (default)</option><option value="1.35">Very forgiving</option><option value="1.5">Any compatible rig</option></select></label></div>
    <div class="creator-filters">
      <label class="field">Find a move<input id="creator-query" placeholder="Search moves, reaches, holds…"></label>
      <button class="button" id="creator-find">Find moves</button>
    </div>
    <details class="creator-picker-filters"><summary>Filter move parts</summary>
      <label class="field">Starting context<select id="creator-context"><option value="">All native contexts</option></select></label>
      <label class="field">Source phase<select id="creator-kind"><option value="">All phases</option>${creatorPhases.map(p=>`<option>${p}</option>`).join('')}</select></label>
    </details>
    <p id="creator-count" class="project-note" aria-live="polite"></p>
    <div id="creator-native-results" class="asset-results creator-results"></div>
    <div class="hub-toolbar"><button class="button small" id="creator-prev">Previous</button><button class="button small" id="creator-next">Next</button></div>
`;
  document.querySelector('.creator-source-browser').before(section);
  const phaseLabel=document.createElement('label');phaseLabel.className='field';
  phaseLabel.innerHTML=`Motion phase<select id="author-phase">${creatorPhases.map(p=>`<option ${p==='action'?'selected':''}>${p}</option>`).join('')}</select>`;
  $('#author-track').closest('label').after(phaseLabel);
  $('#author-track').innerHTML=creatorRoles.map((role,i)=>`<option value="${role}">${['Attacker · green','Defender · red','Partner · blue','Second opponent · amber'][i]}</option>`).join('');

  const settings=document.createElement('section');settings.className='creator-recipe-settings';
  settings.innerHTML=`<h4>Splice timeline</h4><div class="creator-filters">
      <label class="field">Tween between parts (frames)<input id="creator-blend" type="number" min="0" max="60" value="8"></label>
      <label><input type="checkbox" id="creator-phase-events" checked> Keep template events on action stages</label>
    </div><p class="project-note">Transitions and different actor lengths are handled automatically. Edit any part directly on your timeline; use Advanced Editing for native gameplay settings.</p>
    <div id="creator-timeline" aria-live="polite"></div>
    <h4>Native gameplay entry</h4><div class="creator-filters">
      <label class="field">Move slots<select id="creator-category-source"><option value="">Keep gameplay template slots</option></select></label>
      <label class="field">Reach reference<select id="creator-reach-source"><option value="">Keep gameplay template reach</option></select></label>
    </div><p id="creator-native-summary" class="project-note"></p>`;
  $('#author-segments').after(settings);

  let offset=0,serial=0,catalogRows=[],reachRows=[],reachLoaded=false;
  let currentContext='standing',currentNative=null,nativeIndex=null;
  let poseSignature=null,poseSignatureKey='',loadingPose=null;
  const slotSources=new Map(),selectedBranches=new Map();
  const paired=()=>$('#creator-paired').checked;
  const poseOnly=()=>$('#creator-pose-only').checked;
  const pageSize=()=>poseOnly()?12:100;
  const addSlot=(index,name)=>{if(slotSources.has(index))return;slotSources.set(index,name);$('#creator-category-source').add(new Option(name,index));};

  const timelineEnds=()=>{
    const ends={};
    for(const part of ctx.segments)ends[part.track||'attacker']=part;
    return ends;
  };
  const poseRequest=()=>{
    const ends=timelineEnds(),actors={},identity=[];
    for(const [role,part] of Object.entries(ends)){
      const source=ctx.sources[part.source];
      if(!source)continue;
      actors[role]={data:source.data,frame:part.end};
      identity.push(role+':'+part.source+':'+part.end+':'+source.data.length);
    }
    return {actors,key:identity.join('|')};
  };
  const getSignature=async()=>{
    const {actors,key}=poseRequest();
    if(!actors.attacker)throw Error('Add a move to the timeline before enabling pose matching.');
    if(paired()&&!actors.defender)throw Error('Add a defender track or switch to single-actor mode before matching poses.');
    if(poseSignature&&poseSignatureKey===key)return poseSignature;
    if(loadingPose?.key===key)return loadingPose.promise;
    const promise=api('create-move-pose-source',{actors}).then(data=>{
      poseSignature=data.actors;poseSignatureKey=key;return poseSignature;
    });
    loadingPose={key,promise};
    try{return await promise;}finally{if(loadingPose?.key===key)loadingPose=null;}
  };

  const renderTimeline=()=>{
    const blend=Number($('#creator-blend').value)||0,tracks={};
    for(const s of ctx.segments){
      const role=s.track||'attacker';tracks[role]??={frames:0,stages:[]};
      const track=tracks[role],length=s.start===s.end?Math.max(1,s.hold??0):s.end-s.start+1;
      const first=track.frames+(track.stages.length?blend:0);
      track.stages.push({first,last:first+length-1,phase:s.phase||'action'});track.frames=first+length;
    }
    const lengths=Object.values(tracks).map(t=>t.frames),sync=new Set(lengths).size<=1;
    $('#creator-timeline').innerHTML=Object.entries(tracks).map(([role,t])=>`<div class="creator-track"><strong>${esc(role)} · ${t.frames} frames</strong><div class="creator-stage-strip">${t.stages.map(s=>`<span class="creator-stage phase-${esc(s.phase)}" title="${s.first}–${s.last}">${esc(s.phase)}<small>${s.first}–${s.last}</small></span>`).join('')}</div></div>`).join('')+
      (lengths.length?`<p class="project-note">${sync?'Actor tracks aligned.':'Forge will automatically extend the shorter actor track when building.'}</p>`:'<p class="project-note">Choose a part and press Add to Timeline.</p>');
  };
  const project=()=>({blend_frames:Number($('#creator-blend').value)||0,paired_actors:paired(),pose_filter:poseOnly(),pose_tolerance:Number($('#creator-pose-tolerance').value),gameplay:{category_source:$('#creator-category-source').value===''?null:Number($('#creator-category-source').value),reach_source:$('#creator-reach-source').value===''?null:Number($('#creator-reach-source').value),phase_events:$('#creator-phase-events').checked},context:$('#creator-context').value});
  const loadProject=p=>{
    const settings=p.gameplay||{};$('#creator-blend').value=p.blend_frames??8;$('#creator-phase-events').checked=settings.phase_events!==false;
    $('#creator-paired').checked=p.paired_actors!==false;if([.25,.65,1.1,1.35,1.5].includes(p.pose_tolerance))$('#creator-pose-tolerance').value=String(p.pose_tolerance);$('#creator-pose-only').checked=!!p.pose_filter;
    currentContext=p.context||'standing';$('#creator-context').value=currentContext;
    if(settings.reach_source!=null)$('#creator-reach-source').value=settings.reach_source;
    if(settings.category_source!=null){addSlot(settings.category_source,'Saved native slot source '+settings.category_source);$('#creator-category-source').value=settings.category_source;}
    poseSignature=null;renderTimeline();offset=0;task(search);
  };

  const nativeFor=async(index,branch)=>api('create-move-native?index='+encodeURIComponent(index)+(branch==null?'':'&branch='+encodeURIComponent(branch)));
  const playNative=async(index,branch=null)=>{
    const native=await nativeFor(index,branch);
    if(!ctx.active())return;
    const actors=native.actors.filter(a=>a.clip&&(a.role==='attacker'||paired()&&a.role==='defender'));
    if(!actors.some(a=>a.role==='attacker'))throw Error('This animation has no playable attacker clip.');
    const output=[];
    for(const actor of actors){
      const blob=await readMotionSource('motion-source?reference='+encodeURIComponent(actor.clip));
      const bones=await api('clip-bones-upload?name='+encodeURIComponent(actor.clip+'.clip')+'&rig='+encodeURIComponent(activeForgeRig),await blob.arrayBuffer(),true);
      if(!ctx.active())return;
      if(!bones.native_playback?.playback_ready)throw Error(bones.native_playback?.reason||'The '+actor.role+' clip cannot be played on this rig.');
      output.push({role:actor.role,name:actor.clip,data:bones.native_playback,bones});
    }
    const attack=output.find(o=>o.role==='attacker'),defend=output.find(o=>o.role==='defender');
    if((catalogRows.find(r=>r.index===index)?.phase||'action')==='action'&&attack&&defend&&defend.data.frame_count/defend.data.sampling_rate<attack.data.frame_count/attack.data.sampling_rate)defend.data.defender_ragdoll_start=defend.data.frame_count;
    const primary=output.find(o=>o.role==='attacker');
    const bones=primary.bones;bones.actor_role='attacker';
    if(output.length>1)bones.paired_playback=output.map(({role,name,data})=>({role,name,data}));
    sendNativePreview(bones,null,{title:native.name,autoplay:true});
  };

  const addNativeStage=async(index,branch=null)=>{
    const native=await nativeFor(index,branch);
    if(!ctx.active())return;
    const phase=catalogRows.find(r=>r.index===index)?.phase||'action';
    const priorDefender=ctx.segments.some(s=>s.track==='defender');
    const actors=native.actors.filter(a=>(a.role==='attacker'||(paired()&&a.role!=='attacker'))&&(a.clip||a.role!=='defender'||phase!=='action'||!priorDefender));
    if(!actors.some(a=>a.role==='attacker'&&a.clip))throw Error('This animation has no attacker clip to add.');
    if(paired()&&!actors.some(a=>a.role==='defender'&&a.clip)&&!(phase==='action'&&priorDefender))
      throw Error('This animation has no defender clip. Choose a paired move or uncheck Attacker + defender to make a solo animation.');
    if(actors.length+ctx.segments.length>128)throw Error('The timeline supports 128 actor segments. Remove a stage first.');
    const row=catalogRows.find(r=>r.index===index);
    const additions=[];
    $('#creator-count').textContent='Loading '+native.name+' · attacker'+(paired()?' and defender':'')+' clips…';
    for(const actor of actors){
      if(!actor.clip)throw Error(native.name+' is missing its '+actor.role+' clip. Choose another version.');
      const blob=await readMotionSource('motion-source?reference='+encodeURIComponent(actor.clip));
      const bones=await api('clip-bones-upload?name='+encodeURIComponent(actor.clip+'.clip')+'&rig='+encodeURIComponent(activeForgeRig),await blob.arrayBuffer(),true);
      if(!ctx.active())return;
      if(!bones.native_playback?.playback_ready)throw Error(bones.native_playback?.reason||'Cannot decode '+actor.role+' clip');
      const source=await ctx.addSource(blob,native.name+' · '+actor.role,bones.native_playback);
      additions.push({source,track:actor.role,frames:bones.native_playback.frame_count});
    }
    const end=Math.max(...additions.map(a=>a.frames))-1;
    if(end<0)throw Error('This animation has no usable frames.');
    const stage='native-'+Date.now()+'-'+index+'-'+ctx.segments.length;
    for(const a of additions)ctx.segments.push({source:a.source,start:0,end:Math.min(end,a.frames-1),hold:0,track:a.track,phase,stage});
    if(native.gameplay_template_usable&&!ctx.hasTemplate()){
      await ctx.selectTemplate(index,native);
      $('#creator-native-summary').textContent='Base move: '+native.name;
    }
    const known=(native.contexts||[]).filter(c=>c!=='other'&&c!=='standing');
    if(known.length===1)currentContext=known[0];
    else if((native.contexts||[]).includes('standing')&&!known.length)currentContext='standing';
    $('#creator-context').value=currentContext;
    ctx.renderSegments();poseSignature=null;offset=0;
    $('#creator-wizard-status').textContent='Added '+native.name+'. Edit frames, phase or holds directly in Your Move.';
    await search();
  };

  const loadNative=async(index,branch)=>{
    const native=await nativeFor(index,branch);
    if(!ctx.active())return;
    currentNative=native;nativeIndex=index;
    const selected=native.actors.find(a=>native.branches.some(b=>b.offset===a.offset))?.offset;
    if(selected!==undefined)selectedBranches.set(index,branch??selected);addSlot(index,native.name||'Native source '+index);
    const expanded=document.querySelector('.creator-result-options[open][data-creator-options="'+index+'"]');
    if(!expanded)return;
    document.querySelectorAll('.creator-result-options').forEach(d=>{if(d!==expanded)d.open=false;});
    const detail=expanded.querySelector('[data-creator-branch-detail]');detail.hidden=false;
    detail.innerHTML=`<strong>${esc(native.name||'Native source')}</strong>
      <label class="field">Move variation<select id="creator-native-branch">${native.branches.map(b=>`<option value="${b.offset}" ${native.actors.some(a=>a.offset===b.offset)?'selected':''}>${esc(b.name)} · ${esc(b.clip||'')}</option>`).join('')}</select></label>
      <div class="hub-toolbar"><button class="button" id="creator-use-template" ${native.gameplay_template_usable?'':'disabled'}>Use as base move</button>
      <button class="button" id="creator-use-slots">Copy move slots</button></div>`;

    $('#creator-native-branch').onchange=()=>{const branch=Number($('#creator-native-branch').value);selectedBranches.set(index,branch);task(()=>loadNative(index,branch));};
    bind('creator-use-template',async()=>{await ctx.selectTemplate(index,native);$('#creator-native-summary').textContent='Gameplay template: '+native.name;});
    bind('creator-use-slots',()=>{$('#creator-category-source').value=index;ctx.invalidate();});
  };

  const search=async()=>{
    const request=++serial;
    const limit=pageSize();
    const query='create-move-catalog?q='+encodeURIComponent($('#creator-query').value)+'&context='+encodeURIComponent(currentContext)+'&phase='+encodeURIComponent($('#creator-kind').value)+'&offset='+offset+'&limit='+limit;
    const data=await api(query);
    if(!ctx.active()||request!==serial)return;
    if($('#creator-context').options.length===1)for(const c of data.contexts)$('#creator-context').add(new Option(c.title+' · '+c.count,c.id));
    $('#creator-context').value=currentContext;
    let visible=data.rows,matchById=new Map();
    if(poseOnly()){
      if(!ctx.segments.length){
        $('#creator-pose-only').checked=false;
        $('#creator-count').textContent='Add your first part before enabling pose matching. Showing all native matches.';
      }else{
        $('#creator-count').textContent='Comparing '+visible.length+' native candidates to the final timeline pose…';
        const signature=await getSignature();
        if(!ctx.active()||request!==serial)return;
        const matched=await api('create-move-pose-match',{actors:signature,candidates:visible.map(r=>r.index),paired:paired(),threshold:Number($('#creator-pose-tolerance').value)});
        if(!ctx.active()||request!==serial)return;
        matchById=new Map(matched.rows.map(r=>[r.index,r]));
        visible=visible.filter(r=>matchById.get(r.index)?.match)
          .sort((a,b)=>matchById.get(a.index).distance-matchById.get(b.index).distance);
        $('#creator-count').textContent=`${visible.length} pose matches from ${matched.checked} clips checked · ${data.total} catalog entries. Use Next to check more; nothing is stored.`;
      }
    }
    if(!poseOnly())$('#creator-count').textContent=`${data.total} native move parts · Add includes ${paired()?'attacker + defender':'attacker only'} tracks`;
    catalogRows=data.rows;
    $('#creator-native-results').innerHTML=visible.map(r=>`<div class="creator-result-row">
       <div class="creator-result-identity">
         <details class="creator-result-options creator-picker-filters" data-creator-options="${r.index}">
           <summary class="creator-result-name" title="Show move variations and gameplay options" aria-label="Expand ${esc(r.name)} move options">
             <strong>${esc(r.name)}</strong><span>${esc(r.phase)} · ID ${r.id}${matchById.has(r.index)?' · pose '+matchById.get(r.index).distance:''}</span>
           </summary>
           <div data-creator-branch-detail hidden></div>
         </details>
       </div>
       <button class="button small primary creator-result-add" data-creator-add="${r.index}" aria-label="Add ${esc(r.name)} to timeline">+ Add to Timeline</button>
       <button class="button small creator-result-play" data-creator-play="${r.index}" aria-label="Play ${esc(r.name)}">▶ Play</button>
      </div>`).join('')||`<p class="project-note">${poseOnly()?'No tween-compatible poses in this batch. Try Next, or turn off pose matching to see all moves.':'No moves match your search or starting context.'}</p>`;
    $('#creator-prev').disabled=offset===0;$('#creator-next').disabled=offset+limit>=data.total;
    $('#creator-native-results').onclick=e=>{
      const add=e.target.closest('[data-creator-add]');
      if(add){task(()=>{const index=Number(add.dataset.creatorAdd);return addNativeStage(index,selectedBranches.get(index)??null);});return;}
      const play=e.target.closest('[data-creator-play]');
      if(play){task(()=>{const index=Number(play.dataset.creatorPlay);return playNative(index,selectedBranches.get(index)??null);});return;}
    };
    $('#creator-native-results').querySelectorAll('.creator-result-options').forEach(el=>{
      el.addEventListener('toggle',()=>{if(el.open)task(()=>loadNative(Number(el.dataset.creatorOptions),selectedBranches.get(Number(el.dataset.creatorOptions))));});
    });
  };
  const find=()=>{offset=0;return search();};
  bind('creator-find',find);
  $('#creator-context').onchange=()=>{currentContext=$('#creator-context').value;task(find);};
  $('#creator-kind').onchange=()=>task(find);
  $('#creator-query').onkeydown=e=>{if(e.key==='Enter')task(find);};
  $('#creator-pose-tolerance').onchange=()=>task(find);
  $('#creator-paired').onchange=()=>{poseSignature=null;task(find);ctx.invalidate();};
  $('#creator-pose-only').onchange=()=>{
    if(poseOnly()){
      const end=timelineEnds();
      if(!end.attacker||(paired()&&!end.defender)){
        $('#creator-pose-only').checked=false;
        notify(paired()?'Add a paired timeline part before matching poses.':'Add a timeline part before matching poses.',true);
        return;
      }
    }
    task(find);
  };
  bind('creator-prev',()=>task(()=>{offset=Math.max(0,offset-pageSize());return search();}));
  bind('creator-next',()=>task(()=>{offset+=pageSize();return search();}));
  for(const id of ['creator-blend','creator-phase-events','creator-category-source','creator-reach-source'])
    $('#'+id).onchange=()=>{ctx.invalidate();renderTimeline();};

  await search();
  const loadReaches=async()=>{
    if(reachLoaded)return;
    reachLoaded=true;
    try{
      for(let n=0;ctx.active();n+=100){const result=await api('create-move-catalog?phase=reach&offset='+n);reachRows.push(...result.rows);if(n+100>=result.total)break;}
      if(ctx.active())for(const r of reachRows)if(r.usable_reach)$('#creator-reach-source').add(new Option(r.name+' · ID '+r.id,r.index));
    }catch(e){reachLoaded=false;throw e;}
  };
  $('#creator-reach-source').addEventListener('focus',()=>task(loadReaches),{once:true});
  return {project,loadProject,renderTimeline,refreshPicker:search};
}
