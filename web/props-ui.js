'use strict';
let propsDirty=false;
let browserPage=0,browserQuery='',browserKind='',browserRole='',browserNamed=false,browserEdited=false,browserCategory='',browserPart='',browserGeneration=0;
let currentAnimationOffset=null;
let comparedBoneMap=null;
let activeForgeRig='skel_male_std.jsfb';
let reloadPreviewRig=null,previewSourceGeneration=0,lastPreviewPacket=null,motionLinkPoll=null,definitionLinkPoll=null;
let previewFrameReady=false;
let previewNavigationGeneration=0,previewReturn=null,previewVariants=[],previewAutoplay=false;
function sendNativePreview(d,loadRig,{title='',autoplay=false}={}){
  previewLoadingState(!previewFrameReady);
  const player=$('#forge-animation-player');
  if(!player?.contentWindow||!['preview','clip-lab','foreign','source-libraries'].includes(hub.view))return;
  reloadPreviewRig=loadRig;
  lastPreviewPacket={forge:true,type:'rig-preview',rigName:activeForgeRig,ids:d.ids,clipName:title||d.source||d.clip||d.clip_id||'Selected animation',actorRole:d.actor_role||null,clipId:d.clip_id||d.clip||null,framecount:d.framecount??null,nativePlayback:d.native_playback??null,pairedPlayback:d.paired_playback??null,autoplay,ragdollFrames:d.ragdollFrames||[]};
  player.contentWindow.postMessage(lastPreviewPacket,location.origin);
}
window.addEventListener('message',event=>{
  if(event.origin!==location.origin||event.data?.forge!==true||event.data.type!=='preview-ready')return;
  const frame=$('#forge-animation-player');
  if(frame?.contentWindow===event.source){previewFrameReady=true;if(lastPreviewPacket){event.source.postMessage(lastPreviewPacket,location.origin);previewLoadingState(lastPreviewPacket.type==='definition'&&/^(Loading|Finding|Preparing|Decoding)/i.test(lastPreviewPacket.status||''));}else previewLoadingState(false);}
});
window.addEventListener('message',event=>{if(event.origin!==location.origin||event.data?.forge!==true||event.data.type!=='preview-rig-change')return;const name=event.data.rigName;if(forgeRigNames.includes(name)){activeForgeRig=name;if(reloadPreviewRig)task(()=>reloadPreviewRig(name));}});
window.addEventListener('message',event=>{
  if(event.origin!==location.origin||event.data?.forge!==true||event.data.type!=='preview-local-file')return;
  if($('#forge-animation-player')?.contentWindow!==event.source||!browserIsOpen())return;
  clearTimeout(motionLinkPoll);clearTimeout(definitionLinkPoll);
  ++previewSourceGeneration;++previewNavigationGeneration;currentAnimationOffset=null;previewVariants=[];reloadPreviewRig=null;lastPreviewPacket=null;
  previewLoadingState(!event.data.nativePlayback);
  const name=String(event.data.name||'Local animation').slice(0,256);
  renderPlayerHeader({animation_name:name,name:'',offset:null},'Loading animation…');
  if(event.data.nativePlayback){
    const data=event.data.nativePlayback;
    activeForgeRig=forgeRigNames.includes(event.data.rigName)?event.data.rigName:activeForgeRig;
    lastPreviewPacket={forge:true,type:'rig-preview',rigName:activeForgeRig,clipName:name,nativePlayback:data,autoplay:false};
    $('#forge-auto-motion-status').textContent=data.playback_ready?'Ready':data.reason||'This clip cannot be played.';
  }
});
const forgeRigNames=['skel_male_std.jsfb','skel_fem_std.jsfb','skel_male_wide.jsfb','skel_fem_lyra_valkyria.jsfb','skel_belt_10100.jsfb'];
function renderForgeBoneMap(target, d, loadRig){
  if(!target)return;
  const prev=comparedBoneMap, shared=prev?d.ids.filter(x=>prev.ids.includes(x)).length:null;
  const relation=prev?(shared===d.ids.length && shared===prev.ids.length && d.ids.every((x,i)=>x===prev.ids[i])?'Same ordered channel IDs':
    shared===d.ids.length && shared===prev.ids.length?'Same IDs, different order':
    shared===d.ids.length?'Current clip is a subset of reference':
    shared===prev.ids.length?'Reference is a subset of current':`Partial overlap (${shared} shared IDs)`):'';
  const channelNames=d.binding?.channels||[];
  target.innerHTML=`<div class="section-caption"><strong>Real WWE skeletal channel mapping</strong><span>${d.bone_count} ordered IDs</span></div>
    <label class="field"><span>Bind to game skeleton</span><select id="forge-bone-rig">${forgeRigNames.map(r=>`<option value="${esc(r)}" ${activeForgeRig===r?'selected':''}>${esc(r.replace('skel_','').replace('.jsfb',''))}</option>`).join('')}</select></label>
    ${d.binding?`<p class="project-note">${esc(d.binding.skeleton_name)} · ${d.binding.matched}/${d.bone_count} clip channels matched to named bones; ${d.binding.unmatched} unresolved. ${d.native_playback?.playback_ready?'Native skeletal playback is available.':esc(d.native_playback?.reason||'Choose a matching rig to enable playback.')}</p>`:''}
    <p class="project-note">${esc(d.note)}<br>Table starts at byte 0x${d.table_offset.toString(16)}. Parent links and native clip tracks can be inspected independently.</p>
    ${prev?`<div class="project-note">Reference: ${prev.bone_count} identifiers · ${esc(relation)}. This does not prove rig compatibility.</div>`:''}
    ${d.motion_layout?.rows?`<details class="forge-motion-descriptors"><summary>Packed channel descriptor analysis · ${d.motion_layout.candidate_quantized_records} quantization candidates · ${prettyBytes(d.motion_layout.packed_stream_bytes)} packed data</summary>
      <p class="project-note">${esc(d.motion_layout.note)}<br>Descriptors: byte 0x${d.motion_layout.descriptor_table_start.toString(16)}–0x${d.motion_layout.descriptor_table_end.toString(16)}; packed stream starts at 0x${(d.motion_layout.packed_stream_offset??0).toString(16)}. ${d.motion_layout.unknown_records} opaque entries; ${d.motion_layout.layout_is_typical?'common table layout':'unusual layout, do not apply ordinary channel assumptions'}.</p>
      ${d.motion_layout.verified_physical_layout?`<p class="project-note"><strong>Native byte map:</strong> ${d.motion_layout.verified_physical_layout.consistent?'Verified':'Unverified variant'} · ${d.motion_layout.verified_physical_layout.packed_word_count} × 64-bit packed words (${prettyBytes(d.motion_layout.verified_physical_layout.packed_byte_count)}) · stream begins 0x${d.motion_layout.verified_physical_layout.packed_byte_start.toString(16)} · ${d.motion_layout.verified_physical_layout.auxiliary_record_count} auxiliary 32-bit IDs with separate descriptors · ${d.motion_layout.verified_physical_layout.preamble_record_count} interpolation-mask words. ${d.motion_layout.verified_physical_layout.declared_bit_count_matches_words?'Declared bit count matches the packed-word allocation.':'The skeletal end marker precedes auxiliary scalar data.'} Quantized bases: ${d.motion_layout.dyadic_grid_exact_matches}/${d.motion_layout.dyadic_grid_checked} lie exactly on the descriptor exponent grid. Native tracks are evaluated from segmented quantized samples.</p>`:''}
      <div class="asset-results" style="max-height:320px;overflow-y:auto">${d.motion_layout.rows.map((row,i)=>`<div class="mapping-card"><strong>#${i} · ${esc(channelNames[i]?.bone_name||row.bone_hash)}</strong><code>${row.channels.map(c=>c.descriptor_hex).join(' · ')}</code><span>Raw floats: ${row.channels.map(c=>c.stored_float===null?'non-finite':c.stored_float.toFixed(3)).join(', ')}</span></div>`).join('')}</div>
      <button class="button small" id="forge-layout-export">Export packed-layout JSON</button></details>`:''}
    <div class="hub-toolbar"><button class="button small" id="forge-bone-reference">Use as comparison reference</button><button class="button small" id="forge-rig-hierarchy">Rig hierarchy</button><button class="button small" id="forge-bone-save">Export bone map JSON</button></div>
    <div id="forge-rig-tree" class="asset-results" style="max-height:260px;overflow-y:auto"></div><div class="asset-results" style="max-height:260px;overflow-y:auto">${d.ids.map((id,i)=>`<div class="mapping-card"><strong>#${i} · ${esc(channelNames[i]?.bone_name||'Unknown bone')}</strong><code>0x${esc(id)}</code></div>`).join('')}</div>`;
  reloadPreviewRig=loadRig;
  target.querySelector('#forge-bone-rig').onchange=e=>{activeForgeRig=e.target.value;task(()=>loadRig(activeForgeRig))};
  target.querySelector('#forge-rig-hierarchy').onclick=()=>task(async()=>{
    const rig=await api('skeleton-rig?name='+encodeURIComponent(activeForgeRig));
    const tree=target.querySelector('#forge-rig-tree');
    const depth=i=>{let count=0,seen=new Set();while(i!==null&&count<rig.bone_count){if(seen.has(i))return 0;seen.add(i);i=rig.bones[i].parent_index;count++}return count-1};
    tree.innerHTML=`<p class="project-note">${esc(rig.name)}: ${rig.bone_count} verified bone names and parent links · ${rig.attachments.length} attachment points. Local Euler values are reported as stored, not evaluated as an unverified rotation order.</p>`+
      rig.bones.map(b=>`<div class="mapping-card" style="padding-left:${Math.min(depth(b.index),12)*9+8}px"><strong>${esc(b.name)}</strong><span>parent: ${esc(b.parent_index===null?'none':rig.bones[b.parent_index].name)} · local [${b.local_translation.map(v=>v.toFixed(2)).join(', ')}]</span></div>`).join('');
  });

  target.querySelector('#forge-layout-export')?.addEventListener('click',()=>blobDownload(new Blob([JSON.stringify(d.motion_layout,null,2)],{type:'application/json'}),'Forge_Motion_Layout_'+(d.clip||'clip')+'.json'));
  target.querySelector('#forge-bone-reference').onclick=()=>{comparedBoneMap=d;notify('Bone ID reference selected. Open another clip to compare.')};
  target.querySelector('#forge-bone-save').onclick=()=>blobDownload(new Blob([JSON.stringify(d,null,2)],{type:'application/json'}),'Forge_Bone_IDs_'+(d.clip||'clip')+'.json');
  // Sync native clip bone selections to the existing Three.js player. The player
  // evaluates the decoded native tracks on the real skeleton.
  sendNativePreview(d,loadRig);
}
async function blobDownload(blob,name){const r=await fetch('api/save-export?name='+encodeURIComponent(name),{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:blob});const result=await r.json();if(!r.ok)throw Error(result.error);notify('Saved '+result.path);return result.path}
async function showPropDesigner(){
  if(!(await hubDiscard()))return;
  propsDirty=false;
  window.forgeActivity?.set('prop-scene','Loading native prop placer');
  hubModal('3D Props Viewer & Placer','<button class="button small" id="prop-retry">Reload 3D viewer</button> <a class="button small" href="props/sketch.html" target="_blank">Optional placement sketch</a><p class="project-note" id="prop-status">Opening the original 3D prop catalog and native PropsSet editor…</p><iframe id="prop-designer" class="forge-frame" title="Forge 3D Props Viewer & Placer" src="props/index.html"></iframe>','props');
  bind('prop-retry',()=>{window.forgeActivity?.set('prop-scene','Loading native prop placer');const frame=$('#prop-designer');frame.src=frame.src;$('#prop-status').textContent='Loading prop designer…';});
}
function browserIsOpen(){return hub.view==='preview'&&!$('#modal').hidden&&!!$('#forge-animation-results');}
function browserStatus(s){
  return s.phase==='ready'?`${count(s.states)} animations · ${count(s.groups)} groups`:
    s.phase==='indexing'||s.phase==='decoding'?'Loading animations…':
    s.phase==='error'?'Animations could not be loaded: '+s.error:'Load the main wwe.adefs from the connected game files to view animations.';
}
// Previews always open in their own Animation preview window (or reuse it).
async function openPreviewWindow(payload){
  if(!window.forgeOpenTool)return false;
  await window.forgeOpenTool('tool-preview',payload,{separate:true});return true;
}
async function previewCamAnimation(){
  {const s=state.detail?.summary;if(s?.hash&&await openPreviewWindow({options:{hash:s.hash,name:s.name,autoplay:true}}))return;}
  previewLaunch();
  const selected=state.detail?.summary;if(!selected?.hash)return;
  await showAnimationPreview(null,{hash:selected.hash,name:selected.name,autoplay:true,returnTo:{kind:'cam',index:selected.index}});
}
async function previewWorkshopAnimation(offset=hub.animationOffset){
  if(Number.isInteger(offset)&&await openPreviewWindow({options:{offset,autoplay:true}}))return;
  previewLaunch();
  if(!Number.isInteger(offset)){previewLoadingState(false);return;}
  await showAnimationPreview(null,{offset,autoplay:true,returnTo:{kind:'workshop',offset:hub.animationOffset,query:$('#state-search')?.value||''}});
}
async function returnFromAnimationPreview(){
  previewLoadingState(false);
  const target=previewReturn;previewReturn=null;
  clearTimeout(motionLinkPoll);clearTimeout(definitionLinkPoll);++previewSourceGeneration;++previewNavigationGeneration;
  if(target?.kind==='workshop'){await closeModal();state.tab='animation';renderInspector();}
  else if(target?.kind==='assets')await showAssets();
  else closeModal();
}
function stopAnimationPreview(){
  previewLoadingState(false);
  clearTimeout(motionLinkPoll);clearTimeout(definitionLinkPoll);++previewSourceGeneration;++previewNavigationGeneration;
  $('#forge-animation-player')?.contentWindow?.postMessage({forge:true,type:'playback-pause'},location.origin);
}
async function showAnimationPreview(initialSource=null,options={}){
  const fromWorkshop=hub.view==='animations'&&!$('#modal').hidden;
  // returnTo:false = opened from another window; there is nothing to go back to here.
  const origin=options.returnTo===false?null:options.returnTo||(fromWorkshop?{kind:'workshop',offset:hub.animationOffset,query:$('#state-search')?.value||''}:initialSource?{kind:'assets'}:null);
  if(fromWorkshop)keepAnimationDraft();
  if(!(await hubDiscard())){previewLoadingState(false);return;}
  previewFrameReady=false;previewLoadingState(true);
  clearTimeout(motionLinkPoll);clearTimeout(definitionLinkPoll);
  const navigation=++previewNavigationGeneration;
  lastPreviewPacket=null;reloadPreviewRig=null;++previewSourceGeneration;
  previewReturn=origin;previewVariants=[];previewAutoplay=!!options.autoplay;
  browserPage=0;browserQuery='';browserKind='';browserRole='';browserNamed=false;browserEdited=false;browserCategory='';browserPart='';currentAnimationOffset=null;
  const browse=!initialSource&&!Number.isInteger(options.offset)&&!options.hash;
  hubModal('Animation player',`<div class="forge-player-tools"><button class="button" id="forge-player-back" ${origin?'':'hidden'}>${origin?.kind==='workshop'?'← Back to workshop':origin?.kind==='assets'?'← Back to Game files':'← Back to move'}</button><button class="button" id="forge-player-retry">Reload player</button><button class="button" id="forge-player-browse" aria-expanded="${browse}" aria-controls="forge-animation-sidebar">Browse animations</button></div>
  <div id="forge-player-layout" class="forge-animation-layout ${browse?'':'player-only'}">
  <aside id="forge-animation-sidebar" class="forge-animation-sidebar" ${browse?'':'hidden'}><label class="field"><span>Find an animation</span><input type="search" id="forge-animation-search" placeholder="Move name or animation ID…" autocomplete="off"></label>
  <div class="hub-toolbar"><select id="forge-animation-kind" aria-label="Animation type"><option value="">All animations</option><option value="state">Animations</option><option value="group">Groups</option></select><select id="forge-animation-role" aria-label="Actor filter"><option value="">All actors</option><option value="attacker">Attacker</option><option value="defender">Defender</option><option value="other">Other / unassigned</option></select><select id="forge-animation-category" aria-label="CAM category"><option value="">All CAM categories</option>${state.status.categories.map(c=>`<option value="${c.index}">${esc(c.name)}</option>`).join('')}</select><select id="forge-animation-part" aria-label="Motion part"><option value="">All motion parts</option>${['reach','position','attack','aerial','ground','transition','other'].map(p=>`<option>${p}</option>`).join('')}</select><label><input type="checkbox" id="forge-animation-named">Named moves</label><label><input type="checkbox" id="forge-animation-edited">Edited only</label><button class="button small" id="forge-animation-refresh">Refresh</button></div>
  <div class="project-note" id="forge-animation-status">Loading animations…</div><div id="forge-animation-results" class="state-results"></div>
  <div class="hub-toolbar"><button class="button small" id="forge-animation-prev">← Previous</button><span id="forge-animation-page"></span><button class="button small" id="forge-animation-next">Next →</button></div>
  </aside><section class="forge-animation-main"><div id="forge-animation-detail" class="forge-player-detail"><p class="project-note">Choose an animation or open a clip to start.</p></div><iframe id="forge-animation-player" class="forge-frame" title="Animation player" src="props/preview.html?mode=player"></iframe></section></div>`,'preview');
  bind('forge-player-back',returnFromAnimationPreview);
  bind('forge-player-retry',()=>{const frame=$('#forge-animation-player');frame.src=frame.src;});
  bind('forge-player-browse',()=>{
    const sidebar=$('#forge-animation-sidebar'),open=sidebar.hidden;sidebar.hidden=!open;
    $('#forge-player-layout').classList.toggle('player-only',!open);$('#forge-player-browse').setAttribute('aria-expanded',String(open));
    if(open)$('#forge-animation-search').focus();
  });
  $('#forge-animation-search').oninput=debounce(()=>{browserQuery=$('#forge-animation-search').value;browserPage=0;return browserReload();});
  $('#forge-animation-kind').onchange=()=>task(async()=>{browserKind=$('#forge-animation-kind').value;browserPage=0;await browserReload()});
  $('#forge-animation-role').onchange=()=>task(async()=>{browserRole=$('#forge-animation-role').value;browserPage=0;await browserReload()});
  for(const [id,set] of [['forge-animation-named',value=>browserNamed=value],['forge-animation-edited',value=>browserEdited=value]])$('#'+id).onchange=event=>task(async()=>{set(event.target.checked);browserPage=0;await browserReload()});
  $('#forge-animation-category').onchange=()=>task(async()=>{browserCategory=$('#forge-animation-category').value;browserPage=0;await browserReload()});
  $('#forge-animation-part').onchange=()=>task(async()=>{browserPart=$('#forge-animation-part').value;browserPage=0;await browserReload()});
  bind('forge-animation-refresh',browserReload);
  bind('forge-animation-prev',async()=>{browserPage=Math.max(0,browserPage-100);await browserReload()});
  bind('forge-animation-next',async()=>{browserPage+=100;await browserReload()});
  $('#forge-animation-results').onclick=e=>{const b=e.target.closest('[data-animation-offset]');if(b)task(()=>browserSelect(Number(b.dataset.animationOffset),{autoplay:true}))};
  const pending={animation_name:options.name||'Animation',name:'',offset:null};
  const initialMessage=initialSource||Number.isInteger(options.offset)||options.hash||state.detail?.summary.hash?'Loading animation…':'Choose an animation or open a clip to start.';
  renderPlayerHeader(pending,initialMessage);previewDefinition(pending,initialMessage);
  const game=await api('assets');
  if(navigation!==previewNavigationGeneration||!browserIsOpen())return;
  if(game.configured_root&&(!game.root||game.root!==game.configured_root||game.phase==='empty'))await api('asset-scan',{});
  await browserReload();
  if(navigation!==previewNavigationGeneration||!browserIsOpen())return;
  if(initialSource)await previewGameFile(initialSource);
  else if(Number.isInteger(options.offset))await browserSelect(options.offset,{autoplay:previewAutoplay});
  else if(options.hash||state.detail?.summary.hash)await animationFollowMove(options.hash||state.detail.summary.hash,{autoplay:previewAutoplay,name:options.name});
}

async function browserReload(){
  if(!browserIsOpen())return;
  const id=++browserGeneration;
  const status=await api('animations');
  if(id!==browserGeneration||!browserIsOpen())return;
  if(status.phase!=='ready'){
    $('#forge-animation-status').textContent=browserStatus(status);
    $('#forge-animation-results').innerHTML='<p class="project-note">Connect the main wwe.adefs game source from Move Library. Definitions are found in your game files automatically.</p>';
    $('#forge-animation-prev').disabled=$('#forge-animation-next').disabled=true;
    return;
  }
  const data=await api('animation-browser?q='+encodeURIComponent(browserQuery)+'&kind='+encodeURIComponent(browserKind)+'&role='+browserRole+'&named='+(browserNamed?'1':'0')+'&edited='+(browserEdited?'1':'0')+'&category='+encodeURIComponent(browserCategory)+'&part='+encodeURIComponent(browserPart)+'&offset='+browserPage);
  if(id!==browserGeneration||!browserIsOpen())return;
  $('#forge-animation-status').textContent=browserStatus(status);
  $('#forge-animation-results').innerHTML=data.rows.map(n=>`<button class="source-result ${n.offset===currentAnimationOffset?'selected':''}" data-animation-offset="${n.offset}"><strong>${esc(n.animation_name||n.name)}</strong><span>${esc(n.name)} · ${esc(n.role||n.kind)}</span></button>`).join('')||'<p class="project-note">No matching animations.</p>';
  $('#forge-animation-page').textContent=`${data.total?browserPage+1:0}–${Math.min(data.total,browserPage+100)} of ${count(data.total)}`;
  $('#forge-animation-prev').disabled=!browserPage;
  $('#forge-animation-next').disabled=browserPage+100>=data.total;
}
function renderPlayerHeader(data,message='Loading animation…'){
  const title=data.animation_name||data.name||'Animation';
  const selected=data.preview_state||data;
  const moveIndex=data.moves?.find(m=>Number.isInteger(m.index))?.index??null;
  $('#forge-animation-detail').innerHTML=`<div class="forge-player-heading"><div><h3>${esc(title)}</h3>${selected.name?`<span class="forge-player-identity">${esc(selected.name)}</span>`:''}</div><div class="forge-player-actions">${previewVariants.length>1?`<label>Variant <select id="forge-player-variant" aria-label="Animation variant">${previewVariants.map((n,i)=>`<option value="${n.offset}" ${n.offset===selected.offset?'selected':''}>Variant ${i+1}</option>`).join('')}</select></label>`:''}<button class="button" id="forge-open-adef" ${moveIndex===null?'hidden':''}>Edit animation</button></div></div><p id="forge-auto-motion-status" class="project-note" role="status">${esc(message)}</p><div id="forge-clip-source-choices" hidden></div>`;
  bind('forge-open-adef',()=>openMoveAnimationInLibrary(moveIndex));
  const variant=$('#forge-player-variant');
  if(variant)variant.onchange=()=>task(()=>browserSelect(Number(variant.value),{keepVariants:true,autoplay:true}));
}
async function browserSelect(offset,options={}){
  clearTimeout(motionLinkPoll);clearTimeout(definitionLinkPoll);
  const generation=++previewSourceGeneration;reloadPreviewRig=null;lastPreviewPacket=null;
  currentAnimationOffset=offset;
  previewDefinition({name:'',animation_name:'Animation'},'Loading animation…');
  const status=$('#forge-auto-motion-status');if(status)status.textContent='Loading animation…';
  const data=await api('animation-node?offset='+offset);
  if(!browserIsOpen()||generation!==previewSourceGeneration)return;
  hub.animationOffset=offset;
  if(data.preview_states?.length)previewVariants=data.preview_states;
  else if(!options.keepVariants)previewVariants=[];
  previewDefinition(data,'Loading animation…');
  document.querySelectorAll('[data-animation-offset]').forEach(el=>el.classList.toggle('selected',Number(el.dataset.animationOffset)===offset));
  renderPlayerHeader(data);
  await resolveAnimationMotion(data,offset,generation,data.linked_clips||{rows:[],pending:false},options);
}
function previewDefinition(data,status){
  previewLoadingState(!previewFrameReady||/^(Loading|Finding|Preparing|Decoding)/i.test(status||''));
  lastPreviewPacket={forge:true,type:'definition',name:data.preview_state?.name||data.name,animationName:data.animation_name||data.name,framecount:data.clip?.framecount??data.preview_state?.framecount??null,status};
  $('#forge-animation-player')?.contentWindow?.postMessage(lastPreviewPacket,location.origin);
}
async function loadLinkedNative(source,definition,generation,options={}){
  const current=()=>browserIsOpen()&&generation===previewSourceGeneration&&currentAnimationOffset===definition.offset;
  if(!current())return;
  clearTimeout(motionLinkPoll);
  const status=$('#forge-auto-motion-status');if(status)status.textContent='Loading animation…';
  let autoplay=!!options.autoplay,loadRequest=0;const cache=new Map();
  const load=async()=>{
    const request=++loadRequest;previewDefinition(definition,'Loading animation…');
    const route=source.source==='cak'?'cak-bone-map?path='+encodeURIComponent(source.archive)+'&id='+source.id:'loose-bone-map?path='+encodeURIComponent(source.path);
    const rig=activeForgeRig,key=route+':'+source.index+':'+rig;
    if(!cache.has(key))cache.set(key,await api(route+'&member='+source.index+'&rig='+encodeURIComponent(rig)));
    const bones={...cache.get(key)};
    if(!current()||request!==loadRequest)return;
    const actors=definition.actors||[],selected=definition.preview_state?.offset??definition.offset;
    const primary=actors.find(actor=>actor.offset===selected)||actors[0];
    const partner=actors.find(actor=>actor.offset!==primary?.offset&&['attacker','defender'].includes(actor.role));
    let partnerMessage='';
    if(partner&&bones.native_playback?.playback_ready){
      const linked=await api('native-motion-link?clip='+encodeURIComponent(partner.clip_name));
      if(!current()||request!==loadRequest)return;
      const matches=linked.rows.filter(row=>row.verified&&Number.isInteger(row.index));
      if(linked.pending&&!matches.length){
        const message='Finding '+partner.role+' animation…';if(status)status.textContent=message;previewDefinition(definition,message);
        motionLinkPoll=setTimeout(()=>task(load),700);return;
      }
      if(matches.length&&new Set(matches.map(row=>row.clip_id)).size===1){
        const other=matches[0],otherRoute=other.source==='cak'?'cak-bone-map?path='+encodeURIComponent(other.archive)+'&id='+other.id:'loose-bone-map?path='+encodeURIComponent(other.path);
        const otherKey=otherRoute+':'+other.index+':'+rig;
        if(!cache.has(otherKey))cache.set(otherKey,await api(otherRoute+'&member='+other.index+'&rig='+encodeURIComponent(rig)));
        if(!current()||request!==loadRequest)return;
        const paired=cache.get(otherKey);
        if(paired.native_playback?.playback_ready)bones.paired_playback=[{role:primary.role,name:primary.name,placement:primary.placement,data:bones.native_playback},{role:partner.role,name:partner.name,placement:partner.placement,data:paired.native_playback}];
        else partnerMessage=' · '+partner.role+' clip cannot be played on this rig';
      }else partnerMessage=' · '+partner.role+' clip unavailable or ambiguous';
    }
    bones.ragdollFrames=(definition.event_rows||[]).filter(e=>/ragdoll(enable|behaviorchange|changebehavior)/i.test(e.name)).flatMap(e=>e.triggers.map(t=>t.value)).filter(Number.isFinite);
    sendNativePreview(bones,load,{title:definition.animation_name||definition.name,autoplay});autoplay=false;
    if(status)status.textContent=bones.native_playback?.playback_ready?(bones.paired_playback?'Attacker + defender ready':'Ready')+partnerMessage:bones.native_playback?.reason||'This animation cannot be played on the selected skeleton.';
  };
  reloadPreviewRig=load;
  try{await load()}catch(error){if(current()){if(status)status.textContent='Could not load this animation: '+error.message;previewDefinition(definition,error.message);}}
}
async function resolveAnimationMotion(data,offset,generation,linked,options={}){
  if(!browserIsOpen()||generation!==previewSourceGeneration||currentAnimationOffset!==offset)return;
  const status=$('#forge-auto-motion-status'),reference=data.clip?.clip_name||data.preview_state?.clip_name;
  const verified=linked.rows.filter(r=>r.verified&&Number.isInteger(r.index)&&/^[0-9a-f]{16}$/i.test(r.clip_id||''));
  if(verified.length&&new Set(linked.confirmed_clip_ids||verified.map(r=>r.clip_id)).size===1){await loadLinkedNative(verified[0],data,generation,options);return;}
  if(verified.length){
    const choices=$('#forge-clip-source-choices');
    if(choices){choices.hidden=false;choices.innerHTML=`<label class="field"><span>Choose a matching animation</span><select id="forge-native-match"><option value="">Select a clip…</option>${verified.map((r,i)=>`<option value="${i}">${esc(r.path.split('/').pop())}</option>`).join('')}</select></label>`;$('#forge-native-match').onchange=e=>{if(e.target.value!=='')task(()=>loadLinkedNative(verified[Number(e.target.value)],data,generation,{autoplay:true}));};}
    if(status)status.textContent='More than one clip matches this animation. Choose which one to preview.';previewDefinition(data,'Choose the matching animation.');return;
  }
  if(linked.pending){
    const index=linked.motion_index||{};
    const message=index.phase==='running'?`Finding animation… ${index.indexed}/${index.sources}`:'Finding animation…';
    if(status)status.textContent=message;previewDefinition(data,message);
    motionLinkPoll=setTimeout(()=>task(async()=>{
      if(!browserIsOpen()||generation!==previewSourceGeneration)return;
      const result=await api('native-motion-link?clip='+encodeURIComponent(reference));
      await resolveAnimationMotion(data,offset,generation,result,options);
    }),700);
    return;
  }
  if(!options.actorFallback){const alternate=(data.actors||[]).find(actor=>actor.offset!==(data.preview_state?.offset??data.offset));if(alternate){await browserSelect(alternate.offset,{...options,actorFallback:true});return;}}
  const message=!reference?'This definition has no playable animation.':!linked.configured_root?'Connect your WWE 2K26 folder in Game Assets to load this animation.':'This animation is unavailable in the connected game files.'+(linked.motion_index?.errors?.length?' Check Game Assets for unavailable sources.':'');
  if(status)status.textContent=message;previewDefinition(data,message);
}
async function animationFollowMove(hash,options={}){
  if(!browserIsOpen()||!hash)return;
  clearTimeout(definitionLinkPoll);clearTimeout(motionLinkPoll);
  const generation=++previewSourceGeneration;
  const info=await api('animation-detail?hash='+encodeURIComponent(hash));
  if(!browserIsOpen()||generation!==previewSourceGeneration||state.detail?.summary.hash!==hash)return;
  if(info.status.phase!=='ready'){
    const waiting=['decoding','indexing'].includes(info.status.phase);
    const message=waiting?'Loading animations…':'Connect the main wwe.adefs game source from Move Library.';
    const title={name:options.name||state.detail.summary.name,animation_name:options.name||state.detail.summary.name,offset:null};
    renderPlayerHeader(title,message);previewDefinition(title,message);
    if(waiting)definitionLinkPoll=setTimeout(()=>{if(browserIsOpen()&&generation===previewSourceGeneration)task(()=>animationFollowMove(hash,options));},700);
    return;
  }
  const offset=info.nodes[0]?.offset;
  if(offset!==undefined)await browserSelect(offset,options);
  else{const title={name:options.name||state.detail.summary.name,offset:null};renderPlayerHeader(title,'No animation definition is linked to this move.');previewDefinition(title,'No animation is linked to this move.');}
}
async function previewGameFile(source,selectedMember=null){
  clearTimeout(motionLinkPoll);clearTimeout(definitionLinkPoll);
  const generation=++previewSourceGeneration;currentAnimationOffset=null;previewVariants=[];reloadPreviewRig=null;
  if(source.source!=='cak')return motionSelect(source.path,selectedMember);
  const name=source.path.split('/').pop(),definition={name,offset:null};renderPlayerHeader(definition);previewDefinition(definition,'Loading animation…');
  const data=await api('cak-motion-info?path='+encodeURIComponent(source.archive)+'&id='+source.id);
  if(!browserIsOpen()||generation!==previewSourceGeneration)return;
  await playAssetSource(source,data.rows,selectedMember,generation);
}
async function motionSelect(path,selectedIndex=null){
  clearTimeout(motionLinkPoll);clearTimeout(definitionLinkPoll);
  const generation=++previewSourceGeneration;currentAnimationOffset=null;previewVariants=[];reloadPreviewRig=null;
  const name=path.split('/').pop(),definition={name,offset:null};renderPlayerHeader(definition);previewDefinition(definition,'Loading animation…');
  const data=await api('asset-detail?path='+encodeURIComponent(path));
  if(!browserIsOpen()||generation!==previewSourceGeneration)return;
  await playAssetSource({source:'loose',path},data.collection?.rows,selectedIndex,generation);
}
async function playAssetSource(source,members,requested,generation){
  const title=source.path.split('/').pop();let member=members?.length?(requested??0):-1;let autoplay=true,loadRequest=0;
  if(members?.length>1){
    const choices=$('#forge-clip-source-choices');choices.hidden=false;
    choices.innerHTML=`<label class="field"><span>Animation</span><select id="forge-source-member" aria-label="Collection animation">${members.map(row=>`<option value="${row.index}" ${row.index===member?'selected':''}>Animation ${row.index+1}</option>`).join('')}</select></label>`;
    $('#forge-source-member').onchange=e=>task(async()=>{member=Number(e.target.value);autoplay=true;await load();});
  }
  const load=async()=>{
    const request=++loadRequest;previewDefinition({name:title},'Loading animation…');
    const status=$('#forge-auto-motion-status');if(status)status.textContent='Loading animation…';
    const route=source.source==='cak'?'cak-bone-map?path='+encodeURIComponent(source.archive)+'&id='+source.id:'loose-bone-map?path='+encodeURIComponent(source.path);
    const bones=await api(route+'&member='+member+'&rig='+encodeURIComponent(activeForgeRig));
    if(!browserIsOpen()||generation!==previewSourceGeneration||request!==loadRequest)return;
    sendNativePreview(bones,load,{title,autoplay});autoplay=false;
    $('#forge-auto-motion-status').textContent=bones.native_playback?.playback_ready?'Ready':bones.native_playback?.reason||'This clip cannot be played.';
  };
  reloadPreviewRig=load;
  await load();
}
async function readMotionSource(path){
  const response=await fetch('api/'+path);
  if(!response.ok){const error=await response.json();throw new Error(error.error||'Motion source could not be read');}
  return response.blob();
}
async function showClipLab(){
  lastPreviewPacket=null;reloadPreviewRig=null;
  if(!(await hubDiscard()))return;
  hubModal('Create a move',`<p class="review-intro">Inspect original WWE 2K26 .clip headers and skeletal channels, bind them to game rigs, browse .clips collections, and extract individual clips byte-for-byte. No CakeView executable. Open a bone map to preview the native skeletal motion.</p>
    <div class="hub-toolbar"><button class="button primary" id="clip-lab-open">Open .clip / .clips</button><button class="button" id="foreign-open">Import animation from another game</button><button class="button" id="clip-lab-create">Build .clips from ZIP of .clip files</button></div>
    <div class="project-note">Creating a collection repackages existing clip payloads without altering their animation tracks. Use a ZIP with root-level .clip files. Nothing is automatically written to the game.</div><div id="clip-lab-inspect" class="asset-results">Choose an extracted motion file.</div><iframe id="forge-animation-player" class="forge-frame" title="Native WWE clip preview" src="props/preview.html"></iframe>`,'clip-lab');
  const authorSources=[],authorSegments=[];let authorSelected=-1,authorBuilt=null,authorTemplate=null,creator=null;let sourcePage=0,sourceRequest=0;const authorGeneration=++previewSourceGeneration;const authorView=()=>hub.view==='clip-lab'&&!$('#modal').hidden&&previewSourceGeneration===authorGeneration;
  const authorPanel=document.createElement('section');authorPanel.className='mapping-card motion-author-panel';
  authorPanel.innerHTML=`<h3>Create a move</h3><div class="creator-source-browser"><h4>Motion library</h4><div class="hub-toolbar"><input type="search" id="author-search" placeholder="Move name, animation ID, reach, hold…"><select id="author-category"><option value="">All CAM groups</option>${(state.status.categories||[]).map(c=>`<option value="${c.index}">${esc(c.name)}</option>`).join('')}</select><select id="author-part"><option value="">All motion parts</option>${['reach','hold','position','attack','reaction','transition','recovery','finish','aerial','ground','pin','other'].map(v=>`<option>${v}</option>`).join('')}</select><select id="author-role-filter"><option value="">All actors</option><option value="attacker">Attacker</option><option value="defender">Defender</option></select><button class="button" id="author-search-go">Search</button></div><div class="creator-quick-parts hub-toolbar" role="group" aria-label="Browse animation parts">${[['reach','Reaches'],['hold','Holds'],['position','Positions'],['attack','Moves'],['reaction','Reactions'],['transition','Transitions'],['recovery','Recoveries'],['finish','Finishes']].map(([key,label])=>`<button type="button" class="button small" data-author-quick="${key}">${label}</button>`).join('')}</div><p id="author-catalog-status" class="project-note"></p><div id="author-results" class="asset-results"></div><div class="hub-toolbar"><button class="button small" id="author-prev">Previous</button><button class="button small" id="author-next">Next</button></div></div><p class="project-note">Browse an existing motion by type, then preview it and choose the frames to keep. Frame ranges include both endpoints. Add a single frame with a hold length to create a pose. Motion-part categories come from native names and events. Select frames visually for reaches, holds, attacks or poses. Optional root alignment adjusts root positions; transitions between parts are automatically tweened.</p>
    <label class="field">Source<select id="author-source"></select></label>
    <label class="field">Actor track<select id="author-track"><option value="attacker">Attacker · green</option><option value="defender">Defender · red</option></select></label><label class="field">First frame<input id="author-start" type="number" min="0" value="0"></label>
    <label class="field">Last frame<input id="author-end" type="number" min="0" value="0"></label>
    <label class="field">Pose hold (frames)<input id="author-hold" type="number" min="0" max="65535" value="0"></label>
    <label><input type="checkbox" id="author-align"> Align root position at cuts</label><button class="button" id="author-add">Add cut / pose</button><div class="hub-toolbar"><input id="author-part-name" placeholder="Name this reusable cut or pose" maxlength="160"><select id="author-part-category">${['setup','reach','hold','transition','attack','reaction','finish','recovery','pin','aerial','position','standing pose','kneeling pose','grounded pose','other'].map(v=>`<option>${v}</option>`).join('')}</select><button class="button" id="author-part-save">Save selection to library</button></div><details><summary>Saved cuts &amp; poses</summary><div class="hub-toolbar"><input id="author-saved-query" placeholder="Search saved parts"><select id="author-saved-category"><option value="">All part categories</option>${['setup','reach','hold','transition','attack','reaction','finish','recovery','pin','aerial','position','standing pose','kneeling pose','grounded pose','other'].map(v=>`<option>${v}</option>`).join('')}</select><button class="button" id="author-saved-refresh">Find saved parts</button></div><div id="author-saved-results" class="asset-results"></div></details><div id="author-segments"></div>
    <label class="field">New clip reference name<input id="author-name" value="99000a000" maxlength="80"></label>
    <div class="hub-toolbar"><button class="button primary" id="author-build">Build &amp; preview</button><button class="button" id="author-export" disabled>Export .clip</button><button class="button" id="author-save">Save editable project</button><button class="button" id="author-load">Open project</button></div>
    <h4>Add to game</h4><p class="project-note">Choose a native move template for gameplay, categories and events. Both tracks must have the same duration for a paired move. Review the cloned events before testing your move in game.</p><div class="hub-toolbar"><input id="author-template-search" placeholder="Find a gameplay template"><button class="button" id="author-template-find">Find templates</button></div><div id="author-template-results" class="asset-results"></div><p id="author-template-label" class="project-note">No template selected</p><label class="field">Native attack branch<select id="author-branch"></select></label><div class="fields"><label class="field">Move name<input id="author-move-name" maxlength="160" placeholder="My custom move"></label><label class="field">Unused move ID<input id="author-move-id" type="number" min="0" max="65535"><button class="button small" id="author-id-find">Find unused ID</button></label><label class="field">Mod archive filename<input id="author-target" placeholder="Freedom_Move_65000.cak"></label></div><div class="hub-toolbar"><button class="button" id="author-package">Export move CAK</button><button class="button primary" id="author-install">Add move to game</button></div><p class="project-note">Installation creates a separate mod archive and a restorable deployment. Forge installs it into the game mods folder. Install the game loader in Mod profiles before launching WWE 2K26. Assign the new move ID to a moveset to use it.</p><p class="project-note" id="author-status">Choose an unused clip reference name, then assign that same name in your move's ADEF clip definition. Native output has decoder validation; in-game playback has not been tested.</p>`;
  const layout=document.createElement('div');layout.className='creator-layout';
  const preview=document.createElement('div');preview.className='creator-preview';
  $('#clip-lab-inspect').before(layout);layout.append(authorPanel,preview);preview.append($('#forge-animation-player'),$('#clip-lab-inspect'));
  const invalidate=()=>{authorBuilt=null;$('#author-export').disabled=true;hub.dirty=true;};
  const renderSegments=()=>{
    invalidate();
    // One timeline card represents one synchronized move part. All its actor
    // cuts stay grouped while sorting, duplicating, trimming and removing.
    const groups=[];
    for(let i=0;i<authorSegments.length;){
      let end=i+1;const stage=authorSegments[i].stage;
      if(stage)while(end<authorSegments.length&&authorSegments[end].stage===stage)end++;
      groups.push({start:i,end,parts:authorSegments.slice(i,end)});i=end;
    }
    const blendParts=[['head','Head / neck'],['torso','Torso / hips'],['left_arm','Left arm'],['right_arm','Right arm'],['left_hand','Left hand / fingers'],['right_hand','Right hand / fingers'],['left_leg','Left leg'],['right_leg','Right leg'],['left_foot','Left foot'],['right_foot','Right foot']];
    const phases=['setup','reach','hold','transition','action','recovery','pin'];
    $('#author-segments').innerHTML=groups.map(({start,end,parts},order)=>{
      const s=parts[0],roles=parts.map(v=>v.track||'attacker').join(' + ');
      const name=authorSources[s.source]?.name||'Loaded animation';
      const label=name.replace(/ · (attacker|defender|partner|opponent2)$/i,'');
      return `<div class="mapping-card creator-timeline-part" draggable="true" data-segment-drag="${start}">
        <div class="creator-timeline-part-head"><strong>${order+1}. ${esc(label)}</strong><small>${esc(roles)} · ${esc(s.phase||'action')} · frames ${s.start}–${s.end}${s.start===s.end?' · hold '+s.hold:''}</small></div>
        <div class="creator-timeline-buttons"><label class="creator-check"><input type="checkbox" data-segment-mirror="${start}" ${s.mirror?'checked':''}> Mirror</label><button class="button small" data-segment-up="${start}">Earlier</button><button class="button small" data-segment-down="${start}" ${order===groups.length-1?'disabled':''}>Later</button><button class="button small" data-segment-repeat="${start}">Repeat</button><button class="button small" data-segment-remove="${start}">Remove</button></div>
        <details class="creator-stage-editor"><summary>Edit part</summary><div class="creator-stage-fields">
          <label class="field">Starting rotation (degrees)<input data-stage-field="rotation_degrees" data-stage-index="${start}" type="number" min="-360" max="360" step="1" value="${s.rotation_degrees??0}"></label>
          <label class="field">From frame<input data-stage-field="start" data-stage-index="${start}" type="number" min="0" value="${s.start}"></label>
          <label class="field">To frame<input data-stage-field="end" data-stage-index="${start}" type="number" min="0" value="${s.end}"></label>
          <label class="field">Hold (frames)<input data-stage-field="hold" data-stage-index="${start}" type="number" min="0" max="65535" value="${s.hold??0}"></label>
          <label class="field">Part type<select data-stage-field="phase" data-stage-index="${start}">${phases.map(p=>`<option value="${p}" ${s.phase===p?'selected':''}>${p}</option>`).join('')}</select></label>
        </div><label class="field">Start blending frame (${order===0?'in this part, toward next':'in previous part'})<input data-stage-field="blend_start_frame" data-stage-index="${start}" type="number" min="0" step="1" placeholder="Auto: near ${order===0?'this':'previous'} part’s end" value="${s.blend_start_frame??''}"></label><fieldset><legend>${order===0?'Blend this part toward the next':'Begin blending during previous part'}</legend>${blendParts.map(([key,label])=>`<label class="creator-check"><input type="checkbox" data-stage-field="blend_parts" data-blend-part="${key}" data-stage-index="${start}" ${(s.blend_parts||[]).includes(key)?'checked':''}> ${label}</label>`).join('')}</fieldset><p class="project-note">Start blending frame counts from 0 in ${order===0?'this part, blending toward the next animation':'the previous part'}; leave it blank for automatic timing. Checked body parts blend toward the next entry pose. Hold 0 adds no pose hold; a single-frame cut still includes its one source frame. Blending ends at the cut; the incoming animation then plays all its frames normally. First-part settings take precedence at the first cut. Starting rotation turns the part around its initial root position. Editing this part updates every linked actor. To hold a pose, set From and To to the same frame.</p></details>
      </div>`;
    }).join('');
    const block=i=>{const stage=authorSegments[i].stage;let start=i,end=i+1;if(stage){while(start>0&&authorSegments[start-1].stage===stage)start--;while(end<authorSegments.length&&authorSegments[end].stage===stage)end++;}return [start,end];};
    authorPanel.querySelectorAll('[data-segment-mirror]').forEach(input=>input.onchange=()=>{const [start,end]=block(Number(input.dataset.segmentMirror));for(let i=start;i<end;i++)authorSegments[i].mirror=input.checked;renderSegments();});
    authorPanel.querySelectorAll('[data-segment-up]').forEach(b=>b.onclick=()=>{const [start,end]=block(Number(b.dataset.segmentUp));if(!start)return;const [prior]=block(start-1);authorSegments.splice(prior,end-prior,...authorSegments.slice(start,end),...authorSegments.slice(prior,start));renderSegments();});
    authorPanel.querySelectorAll('[data-segment-down]').forEach(b=>b.onclick=()=>{const [start,end]=block(Number(b.dataset.segmentDown));if(end>=authorSegments.length)return;const [next,nextEnd]=block(end);authorSegments.splice(start,nextEnd-start,...authorSegments.slice(next,nextEnd),...authorSegments.slice(start,end));renderSegments();});
    // Move an entire synchronized stage together, not individual actor tracks.
    authorPanel.querySelectorAll('[data-segment-drag]').forEach(card=>{
      card.ondragstart=e=>{e.dataTransfer.setData('text/plain',card.dataset.segmentDrag);e.dataTransfer.effectAllowed='move';};
      card.ondragover=e=>{e.preventDefault();e.dataTransfer.dropEffect='move';card.classList.add('creator-drop-hover');};
      card.ondragleave=()=>card.classList.remove('creator-drop-hover');
      card.ondrop=e=>{e.preventDefault();card.classList.remove('creator-drop-hover');
        const from=Number(e.dataTransfer.getData('text/plain')),to=Number(card.dataset.segmentDrag);
        if(!Number.isInteger(from)||!Number.isInteger(to)||from<0||to<0||from>=authorSegments.length||to>=authorSegments.length)return;
        const [start,end]=block(from),[destStart,destEnd]=block(to);
        if(start===destStart)return;
        const rect=card.getBoundingClientRect();let at=e.clientY>=rect.top+rect.height/2?destEnd:destStart;
        const moved=authorSegments.splice(start,end-start);if(start<at)at-=moved.length;
        authorSegments.splice(at,0,...moved);renderSegments();
      };
    });
    authorPanel.querySelectorAll('[data-segment-repeat]').forEach(b=>b.onclick=()=>{const [start,end]=block(Number(b.dataset.segmentRepeat)),stage='repeat-'+Date.now();authorSegments.splice(end,0,...authorSegments.slice(start,end).map(s=>({...s,stage})));renderSegments();});
    authorPanel.querySelectorAll('[data-segment-remove]').forEach(b=>b.onclick=()=>{const [start,end]=block(Number(b.dataset.segmentRemove));authorSegments.splice(start,end-start);renderSegments();});
    creator?.renderTimeline();
  };
  // Frame/hold/phase controls live on each timeline part, never in the
  // selection list. A paired edit applies identically to every actor cast.
  authorPanel.addEventListener('change',e=>{
    const field=e.target.closest('[data-stage-field]');if(!field)return;
    const startIndex=Number(field.dataset.stageIndex),first=authorSegments[startIndex];
    if(!first)return;
    const stage=first.stage,parts=[];
    for(let i=startIndex;i<authorSegments.length;i++){
      if(i>startIndex&&(!stage||authorSegments[i].stage!==stage))break;
      parts.push(authorSegments[i]);
    }
    const card=field.closest('.creator-timeline-part');
    if(field.dataset.stageField==='rotation_degrees'||field.dataset.stageField==='blend_parts'||field.dataset.stageField==='blend_start_frame'){
      const rotation=Number(card.querySelector('[data-stage-field="rotation_degrees"]').value);
      if(!Number.isFinite(rotation)||rotation < -360||rotation > 360){notify('Starting rotation must be -360 to 360 degrees.',true);return;}
      const startInput=card.querySelector('[data-stage-field="blend_start_frame"]');
      const blend_start_frame=startInput.value===''?null:Number(startInput.value);
      if(blend_start_frame!==null&&(!Number.isInteger(blend_start_frame)||blend_start_frame<0)){notify('Start blending frame must be 0 or greater.',true);return;}
      const blend_parts=[...card.querySelectorAll('[data-blend-part]:checked')].map(el=>el.dataset.blendPart);
      for(const part of parts)Object.assign(part,{rotation_degrees:rotation,blend_parts:[...blend_parts],blend_start_frame});
      invalidate();return;
    }
    const read=k=>card.querySelector(`[data-stage-field="${k}"]`).value;
    const start=Number(read('start')),end=Number(read('end')),hold=Number(read('hold')),phase=read('phase');
    const valid=Number.isInteger(start)&&Number.isInteger(end)&&Number.isInteger(hold)&&start>=0&&end>=start&&hold>=0&&hold<=65535&&
      ['setup','reach','hold','transition','action','recovery','pin'].includes(phase)&&parts.every(p=>authorSources[p.source]&&start<authorSources[p.source].frames)&&end<authorSources[parts[0].source].frames;
    if(!valid){notify('Choose valid frames that fit every actor clip (hold 0–65535).',true);setTimeout(renderSegments,0);return;}
    // Moving to a multi-frame range returns to ordinary playback; to hold a
    // single pose, set both frames equal and then choose the hold duration.
    const nextHold=start===end?hold:0;
    for(const part of parts)Object.assign(part,{start,end:Math.min(end,authorSources[part.source].frames-1),hold:nextHold,phase});
    // Defer replacing a focused input until after its native change/blur event.
    setTimeout(()=>{renderSegments();if($('#creator-pose-only')?.checked)task(()=>creator?.refreshPicker());},0);
  });
  bind('foreign-open',showForeignAnimations);
  const selectAuthor=()=>{authorSelected=authorSources.length?Number($('#author-source').value):-1;const source=authorSources[authorSelected];if(source){$('#author-start').value=0;$('#author-end').value=source.frames-1;$('#author-hold').value=0;}};
  const renderSources=()=>{$('#author-source').innerHTML=authorSources.map((s,i)=>`<option value="${i}">${esc(s.name)} · ${s.frames} frames</option>`).join('');$('#author-source').value=authorSources.length-1;selectAuthor();};
  $('#author-source').onchange=()=>task(async()=>{selectAuthor();const source=authorSources[authorSelected];if(!source)return;const raw=Uint8Array.from(atob(source.data),c=>c.charCodeAt(0));const bones=await api('clip-bones-upload?name=source.clip&rig='+encodeURIComponent(activeForgeRig),raw,true);sendNativePreview(bones,null,{title:source.name,autoplay:false});});
  const addAuthorSource=async(blob,name,motion)=>{
    if(!motion?.playback_ready)return;
    const bytes=new Uint8Array(await blob.arrayBuffer());let binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
    const data=btoa(binary),existing=authorSources.findIndex(s=>s.data===data);
    if(existing>=0){$('#author-source').value=existing;selectAuthor();return existing;}
    if(authorSources.length>=32)throw new Error('A project supports up to 32 source clips.');
    authorSources.push({name,frames:motion.frame_count,data});renderSources();return authorSources.length-1;
  };
  bind('author-add',()=>{if(authorSelected<0)return notify('Open a source clip first.',true);const start=Number($('#author-start').value),end=Number($('#author-end').value),hold=Number($('#author-hold').value);if(![start,end,hold].every(Number.isInteger)||start<0||end<start||end>=authorSources[authorSelected].frames||hold<0||hold>65535||(start!==end&&hold!==0&&hold!==1))return notify('Use an in-range frame cut, or one frame with a pose hold.',true);authorSegments.push({source:authorSelected,start,end,hold,track:$('#author-track').value,phase:$('#author-phase')?.value||'action'});renderSegments();});
  const project=()=>({format:'freedom-forge-motion-project-v2',name:$('#author-name').value,sources:authorSources,segments:authorSegments,align_root:$('#author-align').checked,template:authorTemplate,branch:$('#author-branch').value,move_name:$('#author-move-name').value,id:$('#author-move-id').value,target:$('#author-target').value,...(creator?.project()||{})});
  bind('author-save',async()=>{await blobDownload(new Blob([JSON.stringify(project())],{type:'application/json'}),'Freedom_Forge_Motion.ffmotion.json');hub.dirty=false;});
  bind('author-load',()=>pickFile('.json',async f=>{const p=JSON.parse(await f.text());if(!['freedom-forge-motion-project-v1','freedom-forge-motion-project-v2'].includes(p.format)||!Array.isArray(p.sources)||!Array.isArray(p.segments)||p.sources.length>32||p.segments.length>128)throw new Error('Invalid motion project');for(const s of p.sources){if(typeof s.name!=='string'||typeof s.data!=='string'||!Number.isInteger(s.frames)||s.frames<1)throw new Error('Invalid source');atob(s.data);}for(const s of p.segments){if(!Number.isInteger(s.source)||!p.sources[s.source])throw new Error('Invalid segment source');}if(!(await hubDiscard()))return;authorSources.splice(0,authorSources.length,...p.sources);authorSegments.splice(0,authorSegments.length,...p.segments);$('#author-name').value=p.name;$('#author-align').checked=!!p.align_root;$('#author-move-name').value=p.move_name||'';$('#author-move-id').value=p.id||'';$('#author-target').value=p.target||'';authorTemplate=null;$('#author-template-label').textContent='Reselect the template from the current game source';renderSources();creator?.loadProject(p);renderSegments();hub.dirty=false;$('#author-status').textContent='Imported project: '+authorSources.length+' sources and '+authorSegments.length+' timeline parts.';} ));
  bind('author-build',()=>task(async()=>{
    invalidate();$('#author-status').textContent='Building motion tracks…';
    try{
      const p=project(),roles=['attacker','defender','partner','opponent2'].filter(role=>p.segments.some(s=>(s.track||'attacker')===role));if(!roles.length)throw new Error('Add at least one cut or pose.');if(p.paired_actors&&!roles.includes('defender'))throw new Error('This move expects a defender track. Add a paired animation part or switch to single-actor mode.');
      const outputs=[];
      const blend=Number(p.blend_frames??8);
      const estimatedFrames=role=>{const segments=p.segments.filter(s=>(s.track||'attacker')===role);return segments.reduce((count,s,i)=>count+(s.start===s.end?Math.max(1,s.hold??0):s.end-s.start+1)+(i?blend:0),0);};
      const padTo=Math.max(...roles.map(estimatedFrames));
      let actionCursor=0,defenderRagdollStart=null;
      for(const part of p.segments.filter(s=>(s.track||'attacker')==='attacker')){
        const first=actionCursor+(actionCursor?blend:0),last=first+(part.start===part.end?Math.max(1,part.hold??0):part.end-part.start+1)-1;
        if((part.phase||'action')==='action'&&last>=estimatedFrames('defender')&&roles.includes('defender')&&defenderRagdollStart===null)defenderRagdollStart=estimatedFrames('defender');
        actionCursor=last+1;
      }
      for(const role of roles){
        const selected=p.segments.filter(s=>(s.track||'attacker')===role);const used=[...new Set(selected.map(s=>s.source))];
        const letter='abcd'[['attacker','defender','partner','opponent2'].indexOf(role)];const name=role==='attacker'?p.name:/a(\d+)$/.test(p.name)?p.name.replace(/a(\d+)$/,letter+'$1'):p.name+'_'+role;
        const blob=await nativeBinary('clip-author',JSON.stringify({name,sources:used.map(i=>p.sources[i].data),segments:selected.map(s=>({...s,source:used.indexOf(s.source)})),align_root:p.align_root,blend_frames:p.blend_frames,pad_to_frames:padTo,rig:activeForgeRig}));
        const bones=await api('clip-bones-upload?name='+encodeURIComponent(name+'.clip')+'&rig='+encodeURIComponent(activeForgeRig),await blob.arrayBuffer(),true);
        if(!bones.native_playback?.playback_ready)throw new Error(bones.native_playback?.reason||'Output cannot be previewed');if(role==='defender'&&defenderRagdollStart!==null)bones.native_playback.defender_ragdoll_start=defenderRagdollStart;outputs.push({role,blob,name:name+'.clip',bones});
      }
      if(outputs.length>1&&new Set(outputs.map(o=>o.bones.native_playback.frame_count)).size!==1)throw new Error('Automatic actor synchronization could not complete; inspect the selected source clips.');
      const bones=outputs[0].bones;
      bones.actor_role=outputs[0].role;if(outputs.length>1)bones.paired_playback=outputs.map(o=>({role:o.role,name:o.name,data:o.bones.native_playback}));
      authorBuilt={outputs};$('#author-export').disabled=false;sendNativePreview(bones,null,{title:p.name,autoplay:true});
      $('#author-status').textContent=`Ready: ${bones.native_playback.frame_count} frames · ${outputs.map(o=>o.role).join(' + ')}. Review cuts and template events before in-game testing.`;
    }catch(e){$('#author-status').textContent=e.message;throw e;}
  }));
  bind('author-export',()=>{if(authorBuilt)for(const output of authorBuilt.outputs)blobDownload(output.blob,output.name);});
  $('#author-name').oninput=invalidate;$('#author-align').onchange=invalidate;
  const savedParts=async()=>{
    const result=await api('motion-parts?q='+encodeURIComponent($('#author-saved-query').value)+'&category='+encodeURIComponent($('#author-saved-category').value));if(!authorView())return;
    $('#author-saved-results').innerHTML=result.rows.map(p=>`<button class="source-result" data-saved-part="${p.id}"><strong>${esc(p.name)}</strong><span>${esc(p.category)} · ${p.role} · ${p.frames} frames</span></button>`).join('')||'<p class="project-note">Save a named cut or pose to reuse it in other projects.</p>';
    $('#author-saved-results').querySelectorAll('[data-saved-part]').forEach(b=>b.onclick=()=>task(async()=>{
      const part=result.rows.find(p=>p.id===b.dataset.savedPart),blob=await readMotionSource('motion-part?id='+part.id);
      const bones=await api('clip-bones-upload?name=part.clip&rig='+encodeURIComponent(activeForgeRig),await blob.arrayBuffer(),true);if(!authorView())return;
      if(!bones.native_playback?.playback_ready)throw new Error(bones.native_playback?.reason||'This part cannot be previewed');
      await addAuthorSource(blob,part.name,bones.native_playback);$('#author-track').value=part.role;bones.actor_role=part.role;sendNativePreview(bones,null,{title:part.name,autoplay:false});
    }));
  };
  bind('author-part-save',()=>task(async()=>{
    if(authorSelected<0)throw new Error('Choose a source clip first');
    const source=authorSources[authorSelected],segment={start:Number($('#author-start').value),end:Number($('#author-end').value),hold:Number($('#author-hold').value)};
    await api('motion-part-save',{data:source.data,name:$('#author-part-name').value,category:$('#author-part-category').value,role:$('#author-track').value,source:source.name,segment});
    notify('Cut or pose saved to your motion library.');if(authorView())await savedParts();
  }));
  bind('author-saved-refresh',()=>task(savedParts));
  const searchSources=async()=>{
    const request=++sourceRequest,query=$('#author-search').value;
    const data=await api('animation-browser?kind=state&q='+encodeURIComponent(query)+'&category='+encodeURIComponent($('#author-category').value)+'&part='+encodeURIComponent($('#author-part').value)+'&role='+$('#author-role-filter').value+'&offset='+sourcePage);
    if(!authorView()||request!==sourceRequest)return;
    $('#author-catalog-status').textContent=`${count(data.total)} native animation parts · clips checked when selected`;
    api('clip-catalog').then(info=>{
      if(authorView()&&request===sourceRequest){
        const catalog=info.status||{};
        const suffix=catalog.phase==='ready'?` · ${count(catalog.files)} clip file locations linked in background`:
          catalog.phase==='running'?' · cataloging clip locations…':'';
        $('#author-catalog-status').textContent=`${count(data.total)} native animation parts · clips checked when selected${suffix}`;
      }
    }).catch(()=>{});
    $('#author-results').innerHTML=data.rows.map(n=>`<button class="source-result" data-author-offset="${n.offset}"><strong>${esc(n.animation_name||n.name)}</strong><span>${esc(n.name)} · ${esc((n.motion_parts||[]).join(' / ')||'other')} · ${esc(n.role||'other')}</span></button>`).join('')||'<p class="project-note">Load animation definitions from your game folder to browse sources.</p>';
    $('#author-prev').disabled=!sourcePage;$('#author-next').disabled=sourcePage+100>=data.total;
    $('#author-results').querySelectorAll('[data-author-offset]').forEach(b=>b.onclick=()=>task(async()=>{
      const node=await api('animation-node?offset='+b.dataset.authorOffset),ref=node.clip?.clip_name;
      if(!ref)throw new Error('This definition has no motion clip. Choose another source.');
      const blob=await readMotionSource('motion-source?reference='+encodeURIComponent(ref));
      const bones=await api('clip-bones-upload?name='+encodeURIComponent(ref+'.clip')+'&rig='+encodeURIComponent(activeForgeRig),await blob.arrayBuffer(),true);
      if(!authorView())return;
      if(!bones.native_playback?.playback_ready)throw new Error(bones.native_playback?.reason||'Source cannot be played on this rig');
      await addAuthorSource(blob,node.animation_name||ref,bones.native_playback);
      const actor=node.actors?.find(a=>a.offset===node.offset);if(actor&&['attacker','defender'].includes(actor.role)){$('#author-track').value=actor.role;bones.actor_role=actor.role;}
      sendNativePreview(bones,null,{title:node.animation_name||ref,autoplay:false});
      $('#author-status').textContent='Source loaded. Scrub the player, then enter the first and last frames or hold one frame as a pose.';
    }));
  };
  authorPanel.querySelectorAll('[data-author-quick]').forEach(b=>b.onclick=()=>task(async()=>{
    $('#author-part').value=b.dataset.authorQuick;
    sourcePage=0;
    await searchSources();
  }));
  bind('author-search-go',()=>task(async()=>{sourcePage=0;await searchSources();}));
  for(const id of ['author-category','author-part','author-role-filter'])$('#'+id).onchange=()=>task(async()=>{sourcePage=0;await searchSources();});
  $('#author-search').onkeydown=e=>{if(e.key==='Enter')$('#author-search-go').click();};
  bind('author-prev',()=>task(async()=>{sourcePage=Math.max(0,sourcePage-100);await searchSources();}));
  bind('author-next',()=>task(async()=>{sourcePage+=100;await searchSources();}));
  // Native source selection is available immediately in Create-a-Move.
  task(searchSources);
  task(savedParts);
  bind('author-template-find',()=>task(async()=>{
    const data=await api('moves?q='+encodeURIComponent($('#author-template-search').value));if(!authorView())return;
    $('#author-template-results').innerHTML=data.rows.map(r=>`<button class="source-result" data-author-template="${r.index}"><strong>${esc(r.name||'Move '+r.id)}</strong><span>ID ${r.id}</span></button>`).join('');
    $('#author-template-results').querySelectorAll('[data-author-template]').forEach(b=>b.onclick=()=>task(async()=>{
      const index=Number(b.dataset.authorTemplate),data=await api('create-move-templates?index='+index);if(!authorView())return;
      if(!data.rows.length)throw new Error('This template has no supported attack branch');
      authorTemplate=index;$('#author-template-label').textContent=b.textContent;
      $('#author-branch').innerHTML=data.rows.map(r=>`<option value="${r.offset}">${esc(r.name)} · ${esc(r.clip||'')}</option>`).join('');hub.dirty=true;
    }));
  }));
  bind('author-id-find',()=>task(async()=>{const result=await api('create-move-id');if(!authorView())return;$('#author-move-id').value=result.id;$('#author-target').value='Freedom_Move_'+result.id+'.cak';$('#author-name').value=String(result.id).padStart(5,'0')+'a000';invalidate();}));
  const moveRecipe=()=>{
    if(authorTemplate===null)throw new Error('Choose a native gameplay template first');
    const p=project();return {id:Number(p.id),name:p.move_name,template:authorTemplate,branch:Number(p.branch),target:p.target,sources:p.sources.map(s=>s.data),segments:p.segments,align_root:p.align_root,blend_frames:p.blend_frames,rig:activeForgeRig,gameplay:p.gameplay,paired_actors:p.paired_actors};
  };
  bind('author-package',()=>task(async()=>{const p=moveRecipe();$('#author-status').textContent='Building move archive…';try{const blob=await nativeBinary('create-move-package',JSON.stringify(p));if(authorView()){$('#author-status').textContent='Move archive saved under Forge Exports/Archives. Use Add move to game to install it; assign move ID '+p.id+' to a moveset.';}blobDownload(blob,p.target.replace(/.*[\\/]/,''));}catch(e){if(authorView())$('#author-status').textContent=e.message;throw e;}}));
  bind('author-install',()=>task(async()=>{
    const p=moveRecipe();if(!confirm(`Add ${p.name} (ID ${p.id}) to ${p.target}? Close WWE 2K26 first. This creates a restorable mod deployment.`))return;
    window.forgeMoveBuildBusy=true;
    const buttons=['author-install','author-package','author-build'].map(id=>$('#'+id));buttons.forEach(b=>b.disabled=true);$('#author-status').textContent='Building and installing move. Do not close Forge…';
    try{const report=await api('create-move-install',p);if(authorView()){$('#author-status').textContent=`Installed ${report.name}, ID ${report.id}. Assign this ID in a moveset. Restore the deployment from Mod manager to remove it.`;}notify('Custom move archive installed.');}
    catch(e){if(authorView())$('#author-status').textContent=e.message;throw e;}finally{window.forgeMoveBuildBusy=false;buttons.forEach(b=>{if(b.isConnected)b.disabled=false;});}
  }));
  for(const id of ['author-move-name','author-move-id','author-target','author-branch'])$('#'+id).onchange=()=>{hub.dirty=true;};
  if(window.forgeForeignClip){const imported=window.forgeForeignClip;window.forgeForeignClip=null;const bones=await api('clip-bones-upload?name='+encodeURIComponent(imported.name)+'&rig='+encodeURIComponent(activeForgeRig),await imported.blob.arrayBuffer(),true);await addAuthorSource(imported.blob,imported.name,bones.native_playback);sendNativePreview(bones,null,{title:imported.name,autoplay:true});}
  creator=await refineCreator({sources:authorSources,segments:authorSegments,addSource:addAuthorSource,renderSegments,invalidate,active:authorView,hasTemplate:()=>authorTemplate!==null,selectTemplate:async(index,native)=>{
    authorTemplate=index;$('#author-template-label').textContent=native.name;
    $('#author-branch').innerHTML=native.branches.map(r=>`<option value="${r.offset}" ${native.actors.some(a=>a.offset===r.offset)?'selected':''}>${esc(r.name)} · ${esc(r.clip||'')}</option>`).join('');invalidate();
  }});
  // The SvR-style builder is a small, ordered workflow. The original authoring
  // controls are moved, not duplicated, to an optional advanced drawer. Existing
  // callbacks and saved-project semantics remain untouched.
  const wizard=document.createElement('div');wizard.className='forge-move-wizard';
  wizard.innerHTML=`<div class="creator-wizard-intro"><span class="creator-wizard-kicker">CREATE A MOVE</span><h3>Build a custom move</h3><p>Choose a move part, add it, and edit it on your timeline. Defender clips are included by default.</p></div>
    <section class="creator-wizard-step" id="creator-wizard-pick"><div class="creator-wizard-heading"><b>1</b><h4>Pick a move part</h4></div></section>
    <section class="creator-wizard-step" id="creator-wizard-timeline"><div class="creator-wizard-heading"><b>2</b><h4>Your move</h4></div><p class="project-note">Your parts play from left to right. Forge adds in-between frames automatically. Move, repeat or remove parts below.</p></section>
    <section class="creator-wizard-step" id="creator-wizard-finish"><div class="creator-wizard-heading"><b>3</b><h4>Preview &amp; finish</h4></div><p class="project-note">Use the player on the right to check each part. Build the finished move when ready.</p><div class="creator-wizard-actions" id="creator-quick-actions"></div><p class="project-note" id="creator-wizard-status">Select an animation part to get started.</p></section>
    <details class="creator-wizard-advanced" id="creator-advanced"><summary>Advanced editing &amp; game settings</summary><div class="creator-advanced-content"></div></details>`;
  authorPanel.querySelector('h3')?.replaceWith(document.createComment('Original Create-a-Move title moved into wizard'));
  authorPanel.prepend(wizard);
  wizard.querySelector('#creator-wizard-pick').append(authorPanel.querySelector('.creator-native-library'));
  wizard.querySelector('#creator-wizard-timeline').append($('#creator-timeline'),$('#author-segments'));
  const quick=wizard.querySelector('#creator-quick-actions');
  const nameLabel=$('#author-move-name')?.closest('label');if(nameLabel)wizard.querySelector('#creator-wizard-finish').insertBefore(nameLabel,quick);
  for(const id of ['author-build','author-install','author-save','author-load'])quick.append($('#'+id));
  $('#author-build').textContent='Build & preview';$('#author-install').textContent='Add to game';$('#author-save').textContent='Save project';$('#author-load').textContent='Import project';
  wizard.querySelector('#creator-wizard-finish').append($('#author-template-label'),$('#creator-native-summary'),$('#author-status'));
  // Leave all original export, gameplay, clip, template and cut controls accessible.
  const advanced=wizard.querySelector('.creator-advanced-content');
  for(const element of [...authorPanel.children])if(element!==wizard)advanced.append(element);
  $('#creator-advanced').addEventListener('toggle',()=>{
    if($('#creator-advanced').open && !wizard.dataset.advancedLoaded){wizard.dataset.advancedLoaded='yes';task(searchSources);}
  });
  // A fresh move gets its unused ID/target file automatically before install.
  $('#author-install').addEventListener('click',async e=>{
    if($('#author-move-id').value)return;
    e.stopImmediatePropagation();e.preventDefault();
    try{const result=await api('create-move-id');if(!authorView())return;
      $('#author-move-id').value=result.id;
      $('#author-target').value='Freedom_Move_'+result.id+'.cak';
      $('#author-name').value=String(result.id).padStart(5,'0')+'a000';
      $('#author-install').click();
    }catch(err){task(()=>{throw err;});}
  },true);
  $('#creator-wizard-status').textContent='Choose a move above, press Add to Timeline, or Play to preview it.';


  let file=null;
  bind('clip-lab-open',()=>pickFile('.clip,.clips',async f=>{
    file=f;
    const d=await api('probe-motion?name='+encodeURIComponent(f.name),await f.arrayBuffer(),true);
    const c=d.collection;
    $('#clip-lab-inspect').innerHTML=`<div class="section-caption"><strong>${esc(f.name)}</strong><span>${prettyBytes(d.bytes)}</span></div><p class="project-note">${esc(d.note)}</p>
      ${d.clip?`<div class="mapping-card"><span>Native ID</span><code>${esc(d.clip.clip_id)}</code><span>Code ${esc(d.clip.numeric_code)} · sampling ${esc(d.clip.sampling_value)} · pair ${d.clip.field_0x20}/${d.clip.field_0x24}</span></div>`:''}
      ${c?`<div class="section-caption"><strong>${c.entries} clips in collection</strong></div><div class="asset-results">${c.rows.map(r=>`<div class="mapping-card"><strong>Clip ${r.index} · code ${r.numeric_code}</strong><code>${esc(r.clip_id)} · ${prettyBytes(r.bytes)}</code><button class="button small" data-upload-bones="${r.index}">Bone map</button><button class="button small" data-upload-clip="${r.index}">Extract .clip</button></div>`).join('')}</div>`:''}
      <button class="button" id="clip-lab-export-original">Export original file</button>${d.clip?`<button class="button" id="clip-lab-show-bones">View bone map</button>`:''}<div id="clip-lab-bone-map"></div>`;
    bind('clip-lab-export-original',()=>blobDownload(file,file.name));
    const loadUploadBones=async member=>{
      const bones=await api('clip-bones-upload?name='+encodeURIComponent(file.name)+'&member='+member+'&rig='+encodeURIComponent(activeForgeRig),await file.arrayBuffer(),true);
      renderForgeBoneMap($('#clip-lab-bone-map'),bones,()=>loadUploadBones(member));
      const source=member<0?file:await nativeBinary('clip-extract-upload?name='+encodeURIComponent(file.name)+'&index='+member,await file.arrayBuffer());
      await addAuthorSource(source,file.name+(member>=0?' · '+member:''),bones.native_playback);
    };
    if(d.clip)await loadUploadBones(-1);
    $('#clip-lab-show-bones')?.addEventListener('click',()=>task(()=>loadUploadBones(-1)));
    $('#clip-lab-inspect').querySelectorAll('[data-upload-bones]').forEach(b=>b.onclick=()=>task(()=>loadUploadBones(Number(b.dataset.uploadBones))));

    $('#clip-lab-inspect').querySelectorAll('[data-upload-clip]').forEach(el=>el.onclick=()=>task(async()=>{
      const i=Number(el.dataset.uploadClip),row=c.rows[i];
      const blob=await nativeBinary('clip-extract-upload?name='+encodeURIComponent(file.name)+'&index='+i,await file.arrayBuffer());
      blobDownload(blob,'Clip_'+i+'_'+row.clip_id+'.clip');notify('Original clip extracted without modification.');
    }));
  }));
  bind('clip-lab-create',()=>pickFile('.zip',async f=>{
    const blob=await nativeBinary('clip-collection-build?name='+encodeURIComponent(f.name),await f.arrayBuffer());
    blobDownload(blob,'Freedom_Forge_Custom.clips');notify('Custom .clips collection created from original clip records.');
  }));
}
window.addEventListener('message',e=>{
  if(e.origin!==location.origin||e.data?.forge!==true)return;
  const frame=$('#prop-designer');
  if(frame&&e.source===frame.contentWindow){
    if(e.data.type==='dirty')propsDirty=!!e.data.dirty;
    if(e.data.type==='error'){notify(e.data.message,true);if($('#prop-status'))$('#prop-status').textContent='3D prop designer error: '+e.data.message;}
    if(['ready','error'].includes(e.data.type))window.forgeActivity?.set('prop-scene',null);
    if(e.data.type==='ready'&&$('#prop-status'))$('#prop-status').textContent='Shared ring, ropes and preview prop placements ready.';
    if(e.data.type==='open-native-props')task(async()=>{recordUI.family='PROP25';recordUI.lockedFamily='PROP25';await showRecords();});
    if(e.data.type==='package'){propsDirty=false;notify('Prop set added to mod manager');}
  }
});
$('#nav-preview').onclick=()=>task(showAnimationPreview);

let previewLoading=false,previewLaunchButton=null,previewLaunchLabel='';
function previewLoadingState(busy){
  previewLoading=busy;
  window.forgeActivity?.set("preview",busy?"Loading animation preview":null);
  const nav=$('#nav-preview');
  if(nav){
    nav.setAttribute('aria-busy',String(busy));
    nav.title=busy?'Animation preview is loading':'Animation preview';
    // Reuse the exact top-bar activity spinner; don't replace tab text.
    let indicator=nav.querySelector('.activity-spinner');
    if(!indicator){indicator=document.createElement('span');indicator.className='activity-spinner nav-activity-spinner';indicator.setAttribute('aria-hidden','true');nav.append(indicator);}
    indicator.hidden=!busy;
    // Previous releases created an extra Loading… label on the navigation tab.
    nav.querySelectorAll('.preview-loading-label').forEach(node=>node.remove());
  }
  if(previewLaunchButton){previewLaunchButton.classList.toggle('preview-loading',busy);previewLaunchButton.disabled=busy;previewLaunchButton.setAttribute('aria-busy',String(busy));previewLaunchButton.textContent=busy?'Loading…':previewLaunchLabel;if(!busy)previewLaunchButton=null;}
}
function previewLaunch(){
  const element=document.activeElement;
  if(element?.matches('#cam-preview-animation,#animation-preview-selected,[data-state-preview]')){previewLaunchButton=element;previewLaunchLabel=element.textContent;}
  previewLoadingState(true);
}

window.addEventListener('message',event=>{
  if(event.origin!==location.origin||event.data?.forge!==true)return;
  if(event.source===$('#prop-designer')?.contentWindow&&event.data.type==='prop-progress'){
    const status=$('#prop-status');if(status)status.textContent=event.data.message;
    window.forgeActivity?.set('prop-scene',event.data.message);
  }
  if(event.source===$('#forge-animation-player')?.contentWindow&&event.data.type==='preview-error'){
    previewLoadingState(false);const status=$('#forge-auto-motion-status');if(status)status.textContent='Preview could not start: '+event.data.message;
  }
});

const createMoveNavigation=document.getElementById('nav-create-move');
if(createMoveNavigation)createMoveNavigation.onclick=()=>task(showClipLab);
