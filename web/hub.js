'use strict';
const hub={view:'',dirty:false,mods:null,enabled:[],profile:null,animationOffset:null,animationChanged:0,dataChanged:false,animationSourceHash:'',animationDrafts:new Map()};
function animationDraftKey(offset=hub.animationOffset){return hub.animationSourceHash+':'+offset}
function keepAnimationDraft(){
  const editor=$('#event-json');
  if(hub.view==='animations'&&hub.dirty&&editor){hub.animationDrafts.set(animationDraftKey(),editor.value);hub.dirty=false;}
}
let assetPoll,toolPoll;
let workshopFilters={kind:'',role:'',named:false,edited:false,category:'',part:''};
// Modal close state must be initialized before any workshop handlers are installed.
let workshopChoiceOpen=false;
function workshopFilterQuery(){return '&kind='+workshopFilters.kind+'&role='+workshopFilters.role+'&named='+(workshopFilters.named?'1':'0')+'&edited='+(workshopFilters.edited?'1':'0')+'&category='+encodeURIComponent(workshopFilters.category)+'&part='+encodeURIComponent(workshopFilters.part);}
async function hubDiscard(){
  if(window.forgeGuidedSaving||window.forgeImportSaving){notify('Finishing your mod package…');return false;}
  if(window.forgeGuidedDraftDirty?.()){
    if(!confirm('Leave this unfinished creation form? Your prepared game files and attached assets are kept.'))return false;
    forgeGuidedSession.dirty=false;
  }
  if(window.forgeMoveBuildBusy){notify('Wait for move installation to finish.',true);return false;}
  // Inline record edits save to the working copy. Never navigate away while
  // an incomplete or invalid draft is waiting to be committed.
  if(hub.view==='data'&&hub.dirty&&window.forgeCommitRecord){
    try{await window.forgeCommitRecord();}
    catch(err){notify('Finish the record JSON before leaving: '+(err.message||err),true);return false;}
  }
  if((hub.dirty||(hub.view==='props'||hub.view==='tools'&&hub.workshopSection==='props')&&propsDirty&&!$('#modal').hidden)&&!(await settleWorkshopEdits(hub.view)))return false;
  if(hub.dirty&&hub.view==='animations')hub.animationDrafts.delete(animationDraftKey());
  hub.dirty=false;if(hub.view==='props'||hub.view==='tools'&&hub.workshopSection==='props')propsDirty=false;return true;
}
function forgeHasUnsaved(){return window.forgeGuidedDraftDirty?.()||hub.dirty||hub.animationChanged||hub.animationDrafts.size||hub.dataChanged||hub.databaseChanged||hub.materialChanged||hub.contentChanged||propsDirty}
function workspaceTabs(view){
  const motion=['animations','clip-lab'].includes(view),files=['assets','databases','materials','cak-inspector','adef-trace'].includes(view);
  if(!files)return '';
  const tabs=[['files','Browse files'],['adef-trace','ADEF trace']];
  const current={animations:'definitions','clip-lab':'clips',assets:'files',data:'records',databases:'databases',materials:'files','cak-inspector':'files','adef-trace':'adef-trace'}[view];
  return '<nav class="workspace-tabs" aria-label="'+(motion?'Moves and animations':'Game files')+'">'+tabs.map(([key,label])=>`<button class="button ${key===current?'primary':''}" data-workspace="${key}" ${key===current?'aria-current="page"':''}>${label}</button>`).join('')+'</nav>';
}
async function openWorkspaceTab(key){
  if(!(await hubDiscard()))return;
  if(key==='moves'){await closeModal();return;}
  if(key==='definitions'){await closeModal({restore:false});state.tab='animation';renderInspector();}
  else if(key==='clips')await showClipLab();
  else if(key==='files')await showAssets();
  else if(key==='adef-trace')await showAdefTrace();
  else if(key==='records')await showGameData();
  else if(key==='databases')await showDatabases();
}
document.addEventListener('click',e=>{const b=e.target.closest('[data-workspace]');if(b)task(()=>openWorkspaceTab(b.dataset.workspace));});
function hubModal(title,html,view){
  hub.view=view;
  const motion=['animations','clip-lab'].includes(view),files=['assets','databases','materials','cak-inspector','adef-trace'].includes(view);
  window.forgeOpeningView=view;
  try{showModal(title,workspaceTabs(view)+html);}finally{window.forgeOpeningView=null;}
  // A former workshop's delegated click handler must not control this view.
  $('#modal-body').onclick=null;
  $('.modal').classList.toggle('wide-modal',motion||files||['data','props','preview','tools','custom-content','import-wizard','source-libraries','foreign','models','mcd-converter'].includes(view));
  const nav=motion?'library':files?'assets':view;
  document.querySelectorAll('.nav').forEach(el=>el.classList.toggle('active',el.id==='nav-'+nav));if(typeof markWorkshopNav==='function')markWorkshopNav(view);return true;
}
async function pickFile(accept,fn){const input=document.createElement('input');input.type='file';input.accept=accept;input.onchange=()=>task(async()=>{if(input.files[0])await fn(input.files[0])});input.click()}
async function hubDownload(endpoint,name){if(hub.dirty)throw Error('Stage or save the workshop changes first.');if(hub.animationDrafts.size&&['export-adef','animation-project'].includes(endpoint))throw Error('Stage or discard your animation drafts before exporting.');const r=await fetch('api/'+endpoint,{headers:{'X-Forge-Save-Only':'1'}});if(!r.ok)throw Error((await r.json()).error);const result=await r.json();notify('Saved '+(result.path||name))}
function bind(id,fn){const el=$('#'+id);if(el)el.onclick=()=>task(fn)}
function prettyBytes(n){return n<1024?n+' B':n<1048576?(n/1024).toFixed(1)+' KB':n<1073741824?(n/1048576).toFixed(1)+' MB':(n/1073741824).toFixed(2)+' GB'}
function rootForm(path){return `<div class="root-connect"><label class="field"><span>WWE 2K26 root folder</span><input id="game-root" type="text" value="${esc(path)}" placeholder="C:\\Program Files (x86)\\Steam\\steamapps\\common\\WWE 2K26"><small>The installation folder supplies clips, archives and assets, and anchors mod deployment paths.</small></label><button class="button primary" id="connect-root">Connect folder</button></div>`}
let bakeMeSetupPromptOpen=false;
async function askForMissingBakeMe(){
  if(bakeMeSetupPromptOpen)return;
  bakeMeSetupPromptOpen=true;
  try{
    const chosen=window.prompt('No bakeMe folder was found in your WWE 2K26 installation.\n\nIf you already have a bakeMe folder elsewhere, paste its full folder path here to create and select Custom.\n\nChoose Cancel or leave the field empty to skip and use Default.','');
    if(chosen&&chosen.trim()){
      await api('manager-bakeme-import',{path:chosen.trim()});
      notify('Custom profile created from your selected bakeMe folder. Original files were not changed.');
    }else{
      await api('manager-bakeme-skip',{});
      notify('Using Default profile. You can add a Custom profile later.');
    }
  }finally{bakeMeSetupPromptOpen=false;}
}
function rootBind(after){bind('connect-root',async()=>{
  const result=await api('manager-config',{game_path:$('#game-root').value});
  notify('Game folder connected. Indexing game CAKs and assets automatically…');
  if(result.needs_bakeme_prompt)await askForMissingBakeMe();
  await after();
})}

// The simple mods menu: the active profile as the header, then every mod as
// a small box with a checkbox (on = booted with the game). Everything else
// lives under Advanced.
async function showMods(){
  if(!(await hubDiscard()))return;
  const s=await api('manager');hub.mods=s;hub.profile=s.active;hub.enabled=[...s.profiles[s.active].enabled];
  if(s.needs_bakeme_prompt&&!bakeMeSetupPromptOpen){await askForMissingBakeMe();await showMods();return;}
  const ids=Object.keys(s.packages).filter(id=>!id.startsWith('manual_edits_')).sort((a,b)=>String(s.packages[a].name).localeCompare(String(s.packages[b].name)));
  const profiles=Object.entries(s.profiles);
  const head=profiles.length>1
    ?`<select id="mod-profile" class="mods-profile-select" aria-label="Profile">${profiles.map(([id,p])=>`<option value="${esc(id)}" ${id===s.active?'selected':''}>${esc(p.name)}</option>`).join('')}</select>`
    :`<h2 class="mods-profile-name">${esc(s.profiles[s.active].name)}</h2>`;
  const boxes=ids.map(id=>{const p=s.packages[id],on=hub.enabled.includes(id);
    return `<label class="mod-box${on?' on':''}" title="${esc(p.name)}"><input type="checkbox" data-enable="${esc(id)}" ${on?'checked':''}><span class="mod-box-name">${esc(p.name)}</span></label>`}).join('')
    // Every other CAK in the game's mods folder (and ones switched off).
    +(s.mods_inventory||[]).filter(f=>!f.managed&&f.enabled).map(f=>{const name=f.name||f.path.replace(/\.cak$/i,'');
    return `<label class="mod-box${f.hidden?'':' on'}" title="${esc(f.path)} · ticked = detected as a source"><input type="checkbox" data-file="${esc(f.path)}" ${f.hidden?'':'checked'}><span class="mod-box-name">${esc(name)}</span></label>`}).join('');
  const total=ids.length+(s.mods_inventory||[]).filter(f=>!f.managed&&f.enabled).length;
  const onCount=()=>document.querySelectorAll('#mod-boxes input:checked').length;
  hubModal('Mods',`${s.game_path?'':rootForm('')}<div class="mods-head"><div><span class="mods-eyebrow">PROFILE</span>${head}</div><span class="mods-count" id="mods-count">${hub.enabled.filter(id=>ids.includes(id)).length+(s.mods_inventory||[]).filter(f=>!f.managed&&f.enabled&&!f.hidden).length} of ${total} on</span></div><div class="mod-boxes" id="mod-boxes">${boxes||'<p class="mods-empty">No mods yet. Import one to get started.</p>'}</div><div class="mods-foot"><button class="button primary" id="import-mod-wizard">Import a mod</button><button class="button" id="mods-advanced">Advanced…</button></div>`,'mods');
  if(!s.game_path)rootBind(showMods);
  const sel=$('#mod-profile');
  if(sel)sel.onchange=()=>task(async()=>{await api('manager-active',{id:sel.value});await showMods()});
  $('#mod-boxes').onchange=e=>{const file=e.target.dataset.file;
    if(file){const box=e.target.closest('.mod-box'),on=e.target.checked;
      task(async()=>{box.classList.add('busy');try{await api('manager-mod-hidden',{path:file,hidden:!on});}catch(err){e.target.checked=!on;throw err;}finally{box.classList.remove('busy');}
        box.classList.toggle('on',on);$('#mods-count').textContent=onCount()+' of '+total+' on';
        notify(on?'Mod detected as a source again.':'Mod hidden from mod detection.')});return;}
    const id=e.target.dataset.enable;if(!id)return;const box=e.target.closest('.mod-box');
    task(async()=>{box&&box.classList.add('busy');try{await api('manager-toggle',{package:id,enabled:e.target.checked});}catch(err){e.target.checked=!e.target.checked;throw err;}finally{box&&box.classList.remove('busy');}
      box&&box.classList.toggle('on',e.target.checked);
      if(e.target.checked){if(!hub.enabled.includes(id))hub.enabled.push(id);}else hub.enabled=hub.enabled.filter(x=>x!==id);
      $('#mods-count').textContent=onCount()+' of '+total+' on';
      notify(e.target.checked?'Mod on: it boots with the game.':'Mod off: removed from the game.')})};
  bind('import-mod-wizard',showModImportWizard);
  bind('mods-advanced',showModsAdvanced);
}
async function showModsAdvanced(){
  if(!(await hubDiscard()))return;
  const s=await api('manager');hub.mods=s;hub.profile=s.active;hub.enabled=[...s.profiles[s.active].enabled];
  hubModal('Mods · Advanced',`${rootForm(s.game_path)}<div class="hub-toolbar"><button class="button" id="mods-simple">← Back</button><label class="field"><span>Active profile</span><select id="mod-profile">${Object.entries(s.profiles).map(([id,p])=>`<option value="${esc(id)}" ${id===s.active?'selected':''}>${esc(p.name)}</option>`).join('')}</select></label><label class="field"><span>Profile name</span><input id="profile-name" value="${esc(s.profiles[s.active].name)}"></label><button class="button" id="new-profile">New profile</button><button class="button primary" id="save-profile">Save profile</button><button class="button primary" id="import-mod-wizard">Guided mod / move import</button><button class="button" id="import-mod">Advanced ZIP import</button></div><p class="project-note">Enable packages and order them below for managed deployment. The <b>Bake BakeMe to mods</b> action is separate: it reads only files in this profile’s BakeMe folder and writes one CAK to the game’s mods folder. It does not require enabled packages, original-source backups, or the game loader.</p><div id="mod-packages"></div><div class="hub-toolbar"><button class="button primary" id="plan-mods">Review deployment</button><button class="button" id="stage-bake">Prepare bakeMe folder</button><button class="button primary" id="bake-profile">Bake BakeMe to mods</button><button class="button" id="install-loader">Install game loader</button><button class="button" id="export-bakeme">Export BakeMe ZIP</button><button class="button" id="restore-mods">Restore originals</button><button class="button" id="cak-maintenance">CAK backups &amp; restore</button><button class="button" id="package-current">Package an editor export</button></div><p class="helper">Forge folder: ${esc(s.forge_root)}<br>Profile bakeMe: ${esc(s.original_sources?.bakeMe||'')}<br>Original-source backup: ${esc(s.original_sources?.folder||'')} · ${s.original_sources?.files||0} verified sources<br>Mods folder: ${esc(s.game_path)} / mods</p><div class="helper">${(s.mods_inventory||[]).map(f=>`${esc(f.path)} · ${f.managed?'Forge managed':'External mod (preserved)'}`).join('<br>')||'No mod archives found.'}</div><div id="deployment-review"></div><p class="project-note">Imported ZIP paths are relative to the game root unless a forge-mod.json manifest maps them. Raw data may need to be baked into a CAK before the game loads it. Deployment backs up replaced files and pauses if a managed file changed outside Forge. Close the game before deploying or restoring.</p>`,'mods');
  renderPackages();rootBind(showModsAdvanced);
  // Also cover installations configured before this version was installed.
  if(s.needs_bakeme_prompt&&!bakeMeSetupPromptOpen){
    await askForMissingBakeMe();
    await showModsAdvanced();
    return;
  }
  $('#mod-profile').onchange=()=>task(async()=>{if(!(await hubDiscard()))return;await api('manager-active',{id:$('#mod-profile').value});await showModsAdvanced()});
  $('#profile-name').oninput=()=>hub.dirty=true;
  bind('new-profile',async()=>{if(!(await hubDiscard()))return;hub.profile=null;hub.enabled=[];$('#profile-name').value='New profile';hub.dirty=true;renderPackages()});
  bind('save-profile',saveProfile);
  bind('import-mod-wizard',showModImportWizard);
  bind('import-mod',()=>pickFile('.zip',async f=>{if(!(await hubDiscard()))return;await api('import-mod?name='+encodeURIComponent(f.name),await f.arrayBuffer(),true);await showModsAdvanced();notify('Mod package imported. Enable it in a profile.')}));
  bind('plan-mods',reviewDeployment);
  bind('export-bakeme',()=>hubDownload('native-bakeme','Freedom_Forge_BakeMe_Sources.zip'));
  bind('stage-bake',async()=>{if(hub.dirty)throw Error('Apply or discard profile changes first.');const r=await api('manager-stage',{});notify('Staged '+r.files+' files for baking.');$('#deployment-review').innerHTML=`<div class="helper">Bake input folder: <code>${esc(r.folder)}</code></div>`});
  bind('bake-profile',async()=>{if(hub.dirty)throw Error('Apply or discard profile changes first.');const options=await confirmProfileBake();if(!options)return;const r=await api('manager-bake',options);notify(`BakeMe CAK created: ${r.files} files · ${prettyBytes(r.bytes)} · ${r.output||r.path}${r.backup?' · Backup: '+r.backup:options.backup?' · No previous managed profile CAK found to back up.':''}`);await showModsAdvanced()});
  bind('install-loader',async()=>{await api('manager-loader',{});notify('Game loader installed.');await showModsAdvanced()});
  bind('restore-mods',async()=>{if(!confirm('Restore the original files for every current Forge deployment? The profile selection is retained.'))return;await api('manager-restore',{});await showModsAdvanced();notify('Original files restored. Newly deployed files removed.')});
  bind('cak-maintenance',showCakInspector);
  bind('mods-simple',showMods);
  bind('package-current',()=>packageExport('cam'));
}
function renderPackages(){const s=hub.mods,ids=[...hub.enabled,...Object.keys(s.packages).filter(k=>!hub.enabled.includes(k))];$('#mod-packages').innerHTML=ids.map(id=>{const p=s.packages[id],i=hub.enabled.indexOf(id),baked=p.baked,cak=baked?`${baked.files} file${baked.files===1?'':'s'} → <code>${esc(baked.cak)}</code> · ${prettyBytes(baked.bytes||0)}`:'not baked yet';return `<div class="package-row"><input type="checkbox" data-enable="${esc(id)}" ${i>=0?'checked':''} aria-label="Enable ${esc(p.name)}"><div><strong>${esc(p.name)}</strong><small>v${esc(p.version)} · ${p.files.length} files · ${esc(id)}<br>baked: ${cak}</small></div><span>${i>=0?'On · '+(i+1):'Off'}</span><button class="icon-button" data-bake="${esc(id)}" title="Bake this mod to its own CAK">◐</button><button class="icon-button" data-up="${esc(id)}" ${i<=0?'disabled':''} title="Lower priority">↑</button><button class="icon-button" data-down="${esc(id)}" ${i<0||i===hub.enabled.length-1?'disabled':''} title="Higher priority">↓</button></div>`}).join('')||'<div class="helper">Import a mod ZIP, or turn a verified editor export into a package.</div>';$('#mod-packages').onchange=e=>{const id=e.target.dataset.enable;if(!id)return;task(async()=>{await api('manager-toggle',{package:id,enabled:e.target.checked});await showMods();notify(e.target.checked?'Mod enabled, baked (cached) and deployed.':'Mod disabled and removed from the game.')})};$('#mod-packages').onclick=e=>{const bake=e.target.closest('[data-bake]');if(bake){task(async()=>{const r=await api('manager-bake-one',{package:bake.dataset.bake});notify(r.baked?(r.cached?'Reused cached CAK '+r.cak:'Baked '+r.cak+' ('+prettyBytes(r.bytes||0)+')'):'This mod has no game-source files to bake.');await showMods()});return}const b=e.target.closest('[data-up],[data-down]');if(!b)return;const id=b.dataset.up||b.dataset.down,i=hub.enabled.indexOf(id),j=i+(b.dataset.up?-1:1);if(i>=0&&j>=0&&j<hub.enabled.length){[hub.enabled[i],hub.enabled[j]]=[hub.enabled[j],hub.enabled[i]];hub.dirty=true;renderPackages()}}}
async function saveProfile(){await api('manager-profile',{id:hub.profile,name:$('#profile-name').value,enabled:hub.enabled});hub.dirty=false;await showMods();notify('Ordered mod profile saved.')}
async function reviewDeployment(){if(hub.dirty)throw Error('Apply or discard the profile changes before reviewing deployment.');const p=await api('deployment-plan');const overlayWarn=(p.overlay||[]).map(o=>`<div class="helper error-text">Overlay conflict: ${esc(o.target)}<br>${esc(o.packages.join(' + '))} — each bakes its own CAK; the game loader picks the last-loaded winner.</div>`).join('');const unbakedWarn=(p.unbaked||[]).map(u=>`<div class="helper">${esc(u.name)} is not baked yet — enable it or press ◐ to bake before deploying.</div>`).join('');$('#deployment-review').innerHTML=`<div class="section-caption"><span>${esc(p.profile)} · ${p.actions.length} targets</span><span>${p.blocked.length?'BLOCKED':(p.unbaked&&p.unbaked.length?'BAKE FIRST':'READY TO REVIEW')}</span></div>${overlayWarn}${unbakedWarn}${p.conflicts.map(c=>`<div class="helper">${esc(c.target)} · ${esc(c.packages.join(' → '))}<br>Winner: ${esc(c.winner)}</div>`).join('')}${p.blocked.map(b=>`<div class="helper error-text">${esc(b.target)}: ${esc(b.reason)}</div>`).join('')}<div class="hub-table"><table><thead><tr><th>Target</th><th>Action</th><th>Package</th></tr></thead><tbody>${p.actions.map(a=>`<tr><td>${esc(a.target)}</td><td>${esc(a.action)}</td><td>${esc(a.package||'Original')}</td></tr>`).join('')}</tbody></table></div><div class="modal-actions"><button class="button primary" id="deploy-mods" ${p.blocked.length||!p.actions.length||!p.game_path?'disabled':''}>Deploy reviewed profile</button></div>`;bind('deploy-mods',async()=>{if(!confirm('Apply this reviewed profile to '+p.game_path+'? Forge will back up replaced files.'))return;await api('manager-deploy',{});notify('Profile deployed. Original backups retained.');await reviewDeployment()})}
async function discardHubChanges(scope, refresh){
  const names={adef:'animation',data:'game-data',database:'database',material:'material'};
  if(!confirm('Discard staged '+names[scope]+' edits and restore the original loaded file? No save or export is needed.'))return;
  await api('discard',{scope});hub.dirty=false;
  if(scope==='adef'){hub.animationChanged=0;hub.animationDrafts.clear();}
  if(scope==='data')hub.dataChanged=false;
  if(scope==='database')hub.databaseChanged=false;
  if(scope==='material')hub.materialChanged=false;
  await refresh();notify('Staged changes discarded. Original source restored.');
}
async function packageExport(kind){if(!(await hubDiscard()))return;const available=await api('editable-sources');if(!available[kind])kind='cam';hubModal('Package a verified export',`<p class="review-intro">Create a mod package from a staged editor export. This stores the verified output in the mod manager; enable it in a profile when ready.</p><label class="field"><span>Editor</span><select id="artifact-kind">${[['cam','Move workshop (CAM)'],['adef','Animation workshop (ADEF)'],['data','Game data editor'],['database','Asset database editor'],['material','Material editor']].map(([k,v])=>`<option value="${k}" ${k===kind?'selected':''} ${!available[k]?'disabled':''}>${v}${!available[k]?' — load source first':''}</option>`).join('')}</select></label><label class="field"><span>Package name</span><input id="artifact-name" value="My Forge edit"></label><label class="field"><span>Target path relative to the game root</span><input id="artifact-target" placeholder="Your actual extracted data path or mod archive path"><small>Choose the path used by your setup. Packed assets require a game archive before deployment.</small></label><div class="modal-actions"><button class="button primary" id="artifact-save">Create package</button></div>`,'mods');bind('artifact-save',async()=>{if(!available[$('#artifact-kind').value])throw Error('Load a supported source in that editor first.');await api('artifact-mod',{kind:$('#artifact-kind').value,name:$('#artifact-name').value,target:$('#artifact-target').value});await showMods();notify('Verified export added as a mod package.')})}

async function showAnimationWorkshop(offset=null,options={}){
  if(!(await hubDiscard()))return;const s=await api('animations');hub.animationChanged=s.changed_states;
  if(s.phase!=='ready'){await animationSetup();return}
  hub.animationSourceHash=s.sha256||s.source;
  const query=options.query||'';
  const listed=await api('animation-list?q='+encodeURIComponent(query)+workshopFilterQuery());hub.animationOffset=offset??hub.animationOffset??listed.rows[0]?.offset;
  hubModal('Move Library · Animation Events',`<p class="review-intro">${esc(s.source)} · ${count(s.states)} states · ${s.changed_states} edited. Edit events, clip properties, state trees, descriptors, synchronization, transitions, groups and selectors.</p><div class="hub-toolbar"><button class="button" id="animation-source">Connect source</button><button class="button primary" id="animation-profile-save" title="Write the edited ADEF into the active profile's BakeMe">Save to profile</button><button class="button" id="animation-export">Save ADEF copy</button><button class="button" id="animation-project-save">Save JSON edit backup</button><button class="button" id="animation-project-open">Restore JSON edit backup</button></div><div class="animation-workbench"><div><input class="source-search" id="state-search" placeholder="Find a state, group or move ID…"><div class="hub-toolbar"><select id="workshop-kind" aria-label="Definition filter"><option value="">All definitions</option><option value="state">States</option><option value="group">Groups</option></select><select id="workshop-role" aria-label="Actor filter"><option value="">All actors</option><option value="attacker">Attacker</option><option value="defender">Defender</option><option value="other">Other / unassigned</option></select><select id="workshop-category" aria-label="CAM category"><option value="">All CAM categories</option>${state.status.categories.map(c=>`<option value="${c.index}">${esc(c.name)}</option>`).join('')}</select><select id="workshop-part" aria-label="Motion part"><option value="">All motion parts</option>${['reach','position','attack','aerial','ground','transition','other'].map(p=>`<option>${p}</option>`).join('')}</select><label><input type="checkbox" id="workshop-named">Named moves</label><label><input type="checkbox" id="workshop-edited">Edited only</label></div><div id="state-results" class="state-results"></div></div><div id="state-editor"></div></div>`,'animations');
  renderStateResults(listed);await renderStateEditor();
  for(const key of ['kind','role','named','edited','category','part']){const el=$('#workshop-'+key);if(el.type==='checkbox')el.checked=workshopFilters[key];else el.value=workshopFilters[key];el.onchange=()=>task(async()=>{workshopFilters[key]=el.type==='checkbox'?el.checked:el.value;renderStateResults(await api('animation-list?q='+encodeURIComponent($('#state-search').value)+workshopFilterQuery()));});}
  $('#state-search').value=query;$('#state-search').placeholder='Find a move name or animation ID…';
  $('#state-search').oninput=debounce(()=>task(async()=>renderStateResults(await api('animation-list?q='+encodeURIComponent($('#state-search').value)+workshopFilterQuery()))));
  $('#state-results').onclick=e=>task(async()=>{const preview=e.target.closest('[data-state-preview]');if(preview){await previewWorkshopAnimation(Number(preview.dataset.statePreview));return;}const b=e.target.closest('[data-state]');if(!b||!(await hubDiscard()))return;hub.animationOffset=Number(b.dataset.state);await renderStateEditor();document.querySelectorAll('[data-state]').forEach(el=>el.classList.toggle('selected',Number(el.dataset.state)===hub.animationOffset))});
  bind('animation-source',animationSetup);bind('animation-project-save',()=>hubDownload('animation-project','Freedom_Forge.adef-project.json'));bind('animation-project-open',()=>pickFile('.json',async f=>{if(!(await hubDiscard()))return;await api('animation-import-project',await f.arrayBuffer(),true);await showAnimationWorkshop()}));bind('animation-profile-save',async()=>{const r=await api('profile-save',{kind:'adef'});notify(`Saved to ${r.profile_name} profile: ${r.native_path}`);});bind('animation-export',()=>hubDownload('save-adef-project',s.source||'wwe_FORGE.adefs'));bind('animation-package',()=>packageExport('adef'));
}
function renderStateResults(r){$('#state-results').innerHTML=`<p class="project-note">${count(r.total)} animations</p>`+r.rows.map(n=>`<div class="animation-list-row"><button class="source-result ${n.offset===hub.animationOffset?'selected':''}" data-state="${n.offset}"><strong>${esc(n.animation_name||n.name)}${n.edited?' · edited':''}</strong><span>${esc(n.name)} · ${esc(n.role||n.kind)}${n.cam_category_names?.length?' · '+esc(n.cam_category_names.join(' / ')):''}</span></button><button class="button small animation-row-preview" data-state-preview="${n.offset}" aria-label="Preview ${esc(n.animation_name||n.name)}" title="Preview animation">▶</button></div>`).join('')}
async function renderStateEditor(){
  if(hub.animationOffset===null)return;const offset=hub.animationOffset,d=await api('animation-edit?offset='+offset),commands=await api('commands');
  if(hub.view!=='animations'||$('#modal').hidden||offset!==hub.animationOffset)return;
  if($('#modal-title'))$('#modal-title').textContent='Animation Events · '+(d.animation_name||d.name);
  $('#state-editor').innerHTML=`<div class="section-caption"><strong>${esc(d.animation_name||d.name)}</strong><span>${d.changed?'EDITED':'ORIGINAL'}</span></div><p class="project-note">ADEF definition: <code>${esc(d.name)}</code></p><p class="project-note">Edit events and clip properties, plus the state tree, descriptors, synchronization and transitions under structure. Groups include member hashes and selector records. Large identities stay exact in this text.</p><textarea id="event-json" class="json-editor" spellcheck="false" aria-label="Animation node JSON"></textarea><div class="hub-toolbar"><button class="button primary" id="event-stage">Apply changes</button><button class="button" id="event-undo" ${!d.undo?'disabled':''}>Undo</button><button class="button" id="event-redo" ${!d.redo?'disabled':''}>Redo</button><button class="button" id="event-discard">Discard animation edits</button></div><details class="job"><summary>Add a measured command</summary><label class="field"><span>Command (supported defaults and unique measured IDs)</span><select id="event-command">${commands.filter(c=>c.numeric_ids.length===1&&c.native_add).map(c=>`<option value="${esc(c.id)}">${esc(c.id)}</option>`).join('')}</select></label><label class="field"><span>Raw trigger value</span><input type="number" step="any" id="event-trigger" value="0"></label><button class="button" id="event-add">Add command with metadata defaults</button></details>`;
  if(d.kind==='group'){const job=$('#state-editor details');if(job)job.remove();}
  const key=animationDraftKey(offset),draft=hub.animationDrafts.get(key);
  $('#event-json').value=draft??d.text;hub.dirty=draft!==undefined;$('#event-json').oninput=()=>hub.dirty=true;
  const heading=$('#state-editor .section-caption');heading.insertAdjacentHTML('beforeend','<button class="button primary" id="animation-preview-selected">▶ Preview animation</button>');
  bind('animation-preview-selected',()=>previewWorkshopAnimation(offset));
  bind('event-stage',async()=>{await api('animation-stage',{offset:hub.animationOffset,text:$('#event-json').value});hub.animationDrafts.delete(animationDraftKey());hub.dirty=false;hub.animationChanged=(await api('animations')).changed_states;await renderStateEditor();notify('Animation edits staged.')});
  bind('event-discard',()=>discardHubChanges('adef',async()=>{await renderStateEditor()}));
  for(const k of ['undo','redo'])bind('event-'+k,async()=>{if(!(await hubDiscard()))return;hub.animationChanged=(await api('animation-'+k,{})).changed_states;await renderStateEditor()});
  bind('event-add',async()=>{if(hub.dirty)throw Error('Stage your JSON edits first.');await api('animation-add',{offset:hub.animationOffset,command:$('#event-command').value,value:$('#event-trigger').value});hub.animationChanged=(await api('animations')).changed_states;await renderStateEditor()});
}

let forgeFileOffset=0,forgeFilePoll=null;
async function showAssets(){
  if(!(await hubDiscard()))return;let s=await api('assets');
  if(s.configured_root && (s.phase==='empty'||s.root!==s.configured_root)){await api('asset-scan',{});s=await api('assets');}
  hubModal('Game file library',`${rootForm(s.configured_root)}
  <div class="section-caption"><strong>ALL INSTALLED GAME FILES</strong><span>CAK ARCHIVES + LOOSE FILES</span></div>
  <div class="forge-explorer-toolbar">
    <input type="search" id="forge-file-query" class="source-search" placeholder="Search this folder or file names…" aria-label="Search game files">
    <button class="button small" id="forge-file-rebuild">Refresh file locations</button>
    <button class="button small primary" id="forge-file-batch-inject">Inject multiple files</button>
    <button class="button small" id="clip-access-export">Export clips…</button><button class="button small" id="forge-file-databases">Open SDB / TDB…</button><button class="button small" id="forge-file-materials">Materials…</button>
    <span id="clip-access-status" role="status"></span>
  </div>
  <div class="forge-file-types" id="forge-file-filters" role="group" aria-label="Show file types">
    ${[['','All files'],['Game data','JSFB'],['Animation definitions','ADEF'],['Motion','Clips'],['Model','Models'],['Texture','Textures'],['Other','Other']].map(([k,label])=>`<button class="button small" data-file-type="${esc(k)}" aria-pressed="${k===''?'true':'false'}">${label}</button>`).join('')}
  </div>
  <div class="forge-file-types" id="forge-file-sources" role="group" aria-label="Show file sources">
    ${[['all','CAK + loose'],['cak','CAKs'],['loose','Loose files'],['mods','Mods folder']].map(([k,label])=>`<button class="button small" data-file-source="${k}" aria-pressed="${k==='all'?'true':'false'}">${label}</button>`).join('')}
  </div>
  <section id="forge-file-batch-panel" class="project-note" hidden>
    <h3>Inject multiple files</h3>
    <p>Select edited files from Forge's <code>Exports</code> folder, or browse for replacements anywhere on your PC. Choose a destination for any ambiguous filename. Only the affected original asset files are backed up before live installation (not full CAKs). Close WWE 2K26 before injecting.</p>
    <div class="hub-toolbar"><button class="button small" id="forge-file-batch-refresh">Refresh exports</button><button class="button small" id="forge-file-batch-select-all">Select all</button><button class="button small" id="forge-file-batch-close">Close</button></div>
    <div id="forge-file-batch-list" style="max-height:220px;overflow:auto"></div>
    <div class="hub-toolbar"><button class="button small" id="forge-file-batch-pc-pick">Choose files from PC…</button><button class="button small" id="forge-file-batch-folder-pick">Choose folder from PC…</button><button class="button small" id="forge-file-batch-pc-clear">Clear PC selection</button></div>
    <input id="forge-file-batch-pc-input" type="file" multiple hidden aria-label="Select replacement files from PC">
    <input id="forge-file-batch-pc-folder" type="file" webkitdirectory multiple hidden aria-label="Select replacement folder from PC">
    <div id="forge-file-batch-pc-list" style="max-height:260px;overflow:auto"></div>
    <div class="hub-toolbar"><button class="button primary" id="forge-file-batch-apply" disabled>Inject selected</button><span id="forge-file-batch-count" role="status">0 selected</span></div>
    <p id="forge-file-batch-result" role="status"></p>
  </section>
  <div id="forge-file-breadcrumb" class="forge-explorer-breadcrumb" aria-label="File path"></div>
  <p id="forge-file-status" class="project-note">Finding your game files…</p>
  <div class="forge-file-explorer">
    <section class="forge-folder-pane" aria-label="Folders"><h3>Folders</h3><div id="forge-file-folders" class="forge-explorer-folders"></div></section>
    <section class="forge-explorer-list" aria-label="Files"><h3>Files</h3><div id="forge-file-results"></div>
      <div class="hub-toolbar"><button class="button small" id="forge-file-prev">← Previous</button><span id="forge-file-page"></span><button class="button small" id="forge-file-next">Next →</button></div>
    </section>
    <section class="forge-explorer-details" aria-label="File details"><h3>Details</h3><div id="forge-file-inspector" class="project-note">Choose a game file to inspect, export, or open in a workshop. Nothing is copied until requested.</div></section>
  </div>
`,'assets');
  // Archive inspection and replacement are handled by the unified file inspector.
  updateGameFileSourceButtons();
  for(const button of $('#forge-file-filters').querySelectorAll('[data-file-type]'))
    button.setAttribute('aria-pressed',String(button.dataset.fileType===forgeFileType));
  bind('clip-access-export',()=>chooseClipAccess('export'));
  bind('forge-file-databases',()=>window.forgeOpenTool?forgeOpenTool('tool-databases'):showDatabases());bind('forge-file-materials',()=>window.forgeOpenTool?forgeOpenTool('tool-materials'):showMaterials());
  bind('forge-file-rebuild',async()=>{await api('asset-scan',{});forgeFileOffset=0;await reloadGameFileLibrary()});
  bind('forge-file-batch-inject',toggleGameBatchInjector);
  bind('forge-file-batch-close',()=>{$('#forge-file-batch-panel').hidden=true;});
  bind('forge-file-batch-refresh',loadGameBatchCandidates);
  bind('forge-file-batch-select-all',()=>{
    const choices=[...$('#forge-file-batch-list').querySelectorAll('input[data-batch-path]')];
    const all=choices.length&&choices.every(el=>el.checked);
    choices.forEach(el=>el.checked=!all);
    updateGameBatchSelection();
  });
  bind('forge-file-batch-pc-pick',()=>$('#forge-file-batch-pc-input').click());
  bind('forge-file-batch-folder-pick',()=>$('#forge-file-batch-pc-folder').click());
  bind('forge-file-batch-pc-clear',()=>{forgeBatchPCFiles=[];renderGameBatchPCFiles();});
  $('#forge-file-batch-pc-input').onchange=e=>task(async()=>{await addGameBatchPCFiles(e.target.files);e.target.value='';});
  $('#forge-file-batch-pc-folder').onchange=e=>task(async()=>{await addGameBatchPCFiles(e.target.files);e.target.value='';});
  bind('forge-file-batch-apply',injectGameBatchSelection);
  $('#forge-file-batch-list').onchange=updateGameBatchSelection;
  bind('forge-file-prev',async()=>{forgeFileOffset=Math.max(0,forgeFileOffset-100);await reloadGameFileLibrary()});
  bind('forge-file-next',async()=>{forgeFileOffset+=100;await reloadGameFileLibrary()});
  $('#forge-file-query').addEventListener('input',debounce(()=>{forgeFileOffset=0;return reloadGameFileLibrary()}));
  $('#forge-file-filters').onclick=e=>{
    const button=e.target.closest('[data-file-type]');if(!button)return;
    forgeFileType=button.dataset.fileType;
    for(const other of $('#forge-file-filters').querySelectorAll('button'))other.setAttribute('aria-pressed',String(other===button));
    forgeFileOffset=0;task(reloadGameFileLibrary);
  };
  $('#forge-file-sources').onclick=e=>{
    const button=e.target.closest('[data-file-source]');if(!button)return;
    forgeFileSource=button.dataset.fileSource;
    // Mods is a shortcut to the actual installed /mods folder, not another view.
    // It shows loose game files (including CAK archives) from that folder.
    forgeFileArchive='';forgeFileFolder=forgeFileSource==='mods'?'mods':'';
    forgeFileType='';$('#forge-file-query').value='';forgeFileOffset=0;
    for(const other of $('#forge-file-filters').querySelectorAll('button'))other.setAttribute('aria-pressed',String(other.dataset.fileType===''));
    updateGameFileSourceButtons();task(reloadGameFileLibrary);
  };
  $('#forge-file-breadcrumb').onclick=e=>{const cak=e.target.closest('[data-cak-folder]');if(cak){task(()=>openGameCakFolder(cak.dataset.cakFolder));return;}const b=e.target.closest('[data-file-folder]');if(b)task(()=>openGameFolder(b.dataset.fileFolder));};
  $('#forge-file-folders').onclick=e=>{const cak=e.target.closest('[data-cak-folder]');if(cak){task(()=>openGameCakFolder(cak.dataset.cakFolder));return;}const b=e.target.closest('[data-file-folder]');if(b)task(()=>openGameFolder(b.dataset.fileFolder));};
  $('#forge-file-results').onclick=e=>{const b=e.target.closest('[data-file-result]');if(!b)return;const index=Number(b.dataset.fileResult),r=forgeFileRows[index];if(!r)return;
    // A physical .cak is a navigable archive folder; an entry in a CAK is a file.
    if(r.source==='loose'&&/\.cak$/i.test(r.path))task(()=>openGameCakArchive(r.path));
    else task(()=>inspectGameFile(index));
  };
  // The sidebar now opens the unified folder explorer directly; no second
  // "Browse game files" action or duplicate loose/CAK explorer is required.
  rootBind(showAssets);
  await reloadGameFileLibrary();
}

async function toggleGameBatchInjector(){
  const panel=$('#forge-file-batch-panel');
  panel.hidden=!panel.hidden;
  if(!panel.hidden){renderGameBatchPCFiles();await loadGameBatchCandidates();}
}
async function loadGameBatchCandidates(){
  const list=$('#forge-file-batch-list'),message=$('#forge-file-batch-result');
  if(!list)return;
  list.textContent='Finding exports that match installed files…';
  try{
    const result=await api('game-inject-exports');
    list.innerHTML=result.rows.map((r,i)=>`<label class="source-result" style="display:flex;gap:8px;align-items:center;cursor:pointer"><input type="checkbox" data-batch-path="${i}"><span><strong>${esc(r.name)}</strong><br><small>${esc(r.source==='cak'?r.archive:'Loose game file')} · ${prettyBytes(r.bytes)}</small></span></label>`).join('')||'<p class="project-note">No matching game-file exports yet. Use Export original on a file, edit that copy inside Exports, then press Refresh exports.</p>';
    window.forgeBatchExports=result.rows;
    if(message)message.textContent='';
    updateGameBatchSelection();
  }catch(e){list.textContent=e.message;window.forgeBatchExports=[];updateGameBatchSelection();throw e;}
}
// PC replacements are held only until the user explicitly confirms installation.
// The browser never exposes native absolute paths; Forge previews catalog-backed
// game destinations and uploads the selected bytes to an ephemeral staging session.
let forgeBatchPCFiles=[];
async function addGameBatchPCFiles(selection){
  const files=[...selection];if(!files.length)return;
  if(files.length+forgeBatchPCFiles.length>100)throw Error('Select at most 100 PC files per batch');
  if(files.some(f=>!f.size||f.size>1024*1024*1024))throw Error('Each replacement must be 1 B–1 GiB');
  const descriptions=files.map(f=>({name:f.name,relative:f.webkitRelativePath||f.name}));
  const matches=await api('game-inject-pc-match',{files:descriptions});
  if(matches.rows.length!==files.length)throw Error('PC target preview did not match the selected files');
  files.forEach((file,i)=>forgeBatchPCFiles.push({file,...matches.rows[i],target:matches.rows[i].suggested||''}));
  renderGameBatchPCFiles();
}
function renderGameBatchPCFiles(){
  const panel=$('#forge-file-batch-pc-list');if(!panel)return;
  panel.innerHTML=forgeBatchPCFiles.map((item,i)=>{
    const targets=item.targets||[];
    return `<div class="source-result" style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
      <span style="min-width:130px;flex:1"><strong>${esc(item.relative)}</strong><br><small>PC file · ${prettyBytes(item.file.size)}</small></span>
      <label style="flex:2;min-width:190px"><small>Install as</small><select data-pc-target="${i}" aria-label="Destination for ${esc(item.name)}" style="max-width:100%;width:100%">
        <option value="">${targets.length?'Choose installed destination…':'No matching installed destination'}</option>
        ${targets.map(p=>`<option value="${esc(p)}" ${p===item.target?'selected':''}>${esc(p)}</option>`).join('')}
      </select></label>
      <button class="button small" data-pc-remove="${i}" aria-label="Remove ${esc(item.name)}">×</button>
      ${item.truncated?'<small>Too many matching destinations; narrow the folder selection</small>':''}
    </div>`;
  }).join('')||'<p class="project-note">No PC files selected. Choose individual edited files or a folder with your modded files.</p>';
  panel.onchange=e=>{const sel=e.target.closest('[data-pc-target]');if(!sel)return;
    forgeBatchPCFiles[Number(sel.dataset.pcTarget)].target=sel.value;updateGameBatchSelection();};
  panel.onclick=e=>{const button=e.target.closest('[data-pc-remove]');if(!button)return;
    forgeBatchPCFiles.splice(Number(button.dataset.pcRemove),1);renderGameBatchPCFiles();};
  updateGameBatchSelection();
}
function gameBatchChoice(){
  const rows=window.forgeBatchExports||[];
  const indices=[...($('#forge-file-batch-list')?.querySelectorAll('input[data-batch-path]:checked')||[])].map(el=>Number(el.dataset.batchPath));
  const chosen=indices.map(i=>rows[i]);
  const external=forgeBatchPCFiles;
  const paths=[...chosen.map(r=>r?.name),...external.map(r=>r.target)];
  const ambiguous=chosen.some(r=>!r)||external.some(r=>!r.target);
  const unique=new Set(paths.map(p=>p?.toLowerCase()));
  const bytes=chosen.reduce((n,r)=>n+(r?.bytes||0),0)+external.reduce((n,r)=>n+r.file.size,0);
  return {chosen,external,paths,ambiguous,duplicate:unique.size!==paths.length,bytes};
}
function updateGameBatchSelection(){
  const selected=gameBatchChoice(),count=selected.paths.length;
  const countLabel=$('#forge-file-batch-count'),button=$('#forge-file-batch-apply');
  const error=selected.ambiguous?' · choose destination(s)':selected.duplicate?' · duplicate destination':selected.bytes>2*1024*1024*1024?' · over 2 GB':count>100?' · maximum 100 files':'';
  if(countLabel)countLabel.textContent=count+' selected'+error;
  if(button)button.disabled=!count||!!error;
}
async function injectGameBatchSelection(){
  const {chosen,external,paths,ambiguous,duplicate,bytes}=gameBatchChoice();
  if(!paths.length||paths.length>100)throw Error('Select 1–100 files to inject');
  if(ambiguous)throw Error('Choose an installed destination for every PC file');
  if(duplicate)throw Error('Two files target the same game path; remove one before injecting');
  if(bytes>2*1024*1024*1024)throw Error('Batch exceeds 2 GB');
  const archives=new Set(chosen.filter(r=>r.source==='cak').map(r=>r.archive));
  const loose=chosen.filter(r=>r.source==='loose').length;
  if(!confirm('Install '+paths.length+' edited file(s) live?\n'+chosen.length+' from Exports, '+external.length+' from PC.\n'+archives.size+' known CAK archive(s), '+loose+' known loose file(s), plus PC targets.\n\nForge will back up installed originals first. WWE 2K26 must be closed.'))return;
  const button=$('#forge-file-batch-apply'),message=$('#forge-file-batch-result');
  button.disabled=true;button.textContent='Injecting…';
  if(message)message.textContent='Verifying selected files and preparing backups…';
  let token='';
  try{
    if(external.length){
      const session=await api('game-inject-pc-start',{});token=session.batch;
      for(let i=0;i<external.length;i++){
        const item=external[i];
        if(message)message.textContent='Staging PC replacement '+(i+1)+' of '+external.length+': '+item.name;
        await api('game-inject-stage?batch='+encodeURIComponent(token)+'&path='+encodeURIComponent(item.target),await item.file.arrayBuffer(),true);
      }
    }
    if(message)message.textContent='Building modified CAKs, verifying backups, and activating installed files…';
    const report=await api('game-inject-batch',{paths:chosen.map(r=>r.name),...(token?{staged_batch:token}:{})});
    token='';
    if(message)message.textContent='Installed '+report.files+' files across '+report.archives+' CAKs and '+report.looseFiles+' loose files. Backups retained; game load not yet tested.';
    notify(report.files+' files injected. Original backups retained.');
    forgeBatchPCFiles=[];renderGameBatchPCFiles();
    await reloadGameFileLibrary();
  }catch(error){if(message)message.textContent='Batch install failed: '+error.message;throw error;
  }finally{
    if(token){try{await api('game-inject-pc-discard',{batch:token});}catch(e){/* temp session also expires automatically */}}
    button.textContent='Inject selected';updateGameBatchSelection();
  }
}

let forgeFileRows=[],forgeFileFolder='',forgeFileArchive='',forgeFileType='',forgeFileSource='all',forgeFileRequest=0;
function updateGameFileSourceButtons(){
  const sources=$('#forge-file-sources');if(!sources)return;
  for(const button of sources.querySelectorAll('[data-file-source]'))
    button.setAttribute('aria-pressed',String(button.dataset.fileSource===forgeFileSource));
}
async function openGameFolder(path){
  // A breadcrumb outside the archive exits it, preserving the game browser.
  forgeFileArchive='';
  if(forgeFileSource==='mods'&&path!=='mods'&&!path.startsWith('mods/')){
    forgeFileSource='all';updateGameFileSourceButtons();
  }
  forgeFileFolder=path;forgeFileOffset=0;
  if($('#forge-file-inspector'))$('#forge-file-inspector').textContent='Choose a file to inspect, export, or inject.';
  await reloadGameFileLibrary();
}
async function openGameCakArchive(path){
  // CAKs are mounted virtually. No unpacking to disk or duplicate explorer.
  const previousFolder=forgeFileFolder;
  forgeFileArchive=path;forgeFileFolder='';forgeFileOffset=0;
  $('#forge-file-query').value='';forgeFileType='';
  $('#forge-file-filters').querySelectorAll('button').forEach(b=>
    b.setAttribute('aria-pressed',String(b.dataset.fileType==='')));
  const inspector=$('#forge-file-inspector');
  if(inspector)inspector.textContent='Choose a file inside '+path+' to inspect, export, or inject.';
  try{await reloadGameFileLibrary();}
  catch(error){
    forgeFileArchive='';forgeFileFolder=previousFolder;forgeFileOffset=0;
    await reloadGameFileLibrary();
    if(inspector)inspector.textContent='Could not browse '+path+': '+error.message;
  }
}
async function openGameCakFolder(path){
  if(!forgeFileArchive)return;
  forgeFileFolder=path;forgeFileOffset=0;
  if($('#forge-file-inspector'))$('#forge-file-inspector').textContent='Choose a file inside '+forgeFileArchive+' to inspect, export, or inject.';
  await reloadGameFileLibrary();
}
async function reloadGameFileLibrary(){
  if(hub.view!=='assets'||$('#modal').hidden||!$('#forge-file-results'))return;
  clearTimeout(forgeFilePoll);
  const generation=++forgeFileRequest;
  const selectedArchive=forgeFileArchive;
  const args=new URLSearchParams({folder:forgeFileFolder,q:$('#forge-file-query').value,category:forgeFileType,source:forgeFileSource==='mods'?'loose':forgeFileSource,offset:forgeFileOffset});
  if(selectedArchive)args.set('archive',selectedArchive);
  const data=await api('game-file-browse?'+args);
  if(generation!==forgeFileRequest||hub.view!=='assets'||$('#modal').hidden||!$('#forge-file-results'))return;
  forgeFileRows=data.rows;
  const st=data.status,scan=data.scan,inside=!!selectedArchive;
  $('#forge-file-status').textContent=inside?
    `${count(data.total)} files · ${count(data.folders.length)} folders in ${selectedArchive} · browsing CAK without extracting`: 
    `${count(data.total)} files · ${count(st.files)} CAK locations · ${count(scan.assets)} loose files · ${st.phase==='running'?'Scanning archive '+st.indexed+'/'+st.archives:st.phase==='ready'?'File locations ready':'Finding game archives'}`;
  const crumbs=forgeFileFolder.split('/').filter(Boolean);
  const gameCrumbs=selectedArchive?selectedArchive.replace(/\\/g,'/').split('/').filter(Boolean):crumbs;
  const external=gameCrumbs.map((c,i)=>{
    const path=gameCrumbs.slice(0,i+1).join('/');
    const isArchive=inside&&i===gameCrumbs.length-1;
    return `<span>›</span><button class="button small" ${isArchive?'data-cak-folder=""':`data-file-folder="${esc(path)}"`}>${esc(c)}</button>`;
  }).join('');
  const archiveCrumbs=inside?crumbs.map((c,i)=>`<span>›</span><button class="button small" data-cak-folder="${esc(crumbs.slice(0,i+1).join('/'))}">${esc(c)}</button>`).join(''):'';
  $('#forge-file-breadcrumb').innerHTML='<button class="button small" data-file-folder="">WWE 2K26</button>'+external+archiveCrumbs;
  const parent=inside?selectedArchive.replace(/\\/g,'/').split('/').slice(0,-1).join('/'):'';
  const up=inside?
    (crumbs.length?`<button class="forge-folder-entry button small" data-cak-folder="${esc(crumbs.slice(0,-1).join('/'))}">↰ Parent folder</button>`:
      `<button class="forge-folder-entry button small" data-file-folder="${esc(parent)}">↰ Back to game files</button>`):
    (crumbs.length?`<button class="forge-folder-entry button small" data-file-folder="${esc(crumbs.slice(0,-1).join('/'))}">↰ Parent folder</button>`:'');
  const folderAttr=inside?'data-cak-folder':'data-file-folder';
  $('#forge-file-folders').innerHTML=up+data.folders.map(row=>`<button class="forge-folder-entry button small" ${folderAttr}="${esc(row.path)}"><span>📁 ${esc(row.name)}</span><span>${count(row.count)}</span></button>`).join('')||'<p class="project-note">No subfolders</p>';
  const isArchive=r=>r.source==='loose'&&/\.cak$/i.test(r.path);
  const fileIcon=r=>isArchive(r)?'📦':/\.jsfb$/i.test(r.path)?'◇':/\.adefs$/i.test(r.path)?'◈':/\.(clip|clips)$/i.test(r.path)?'▷':'▣';
  $('#forge-file-results').innerHTML=data.rows.map((r,i)=>`<button class="source-result" data-file-result="${i}" ${isArchive(r)?'title="Browse CAK archive"':''}><span class="forge-file-icon">${fileIcon(r)}</span><span class="forge-file-title"><strong>${esc(r.path.replace(/\\/g,'/').split('/').at(-1))}${isArchive(r)?' ›':''}</strong><span>${isArchive(r)?'CAK archive · click to browse':esc(r.type)} · ${prettyBytes(r.bytes)}${r.source==='cak'?' · '+esc(r.archive):''}</span></span></button>`).join('')||'<p class="project-note">No files here. Pick another folder or search a different name.</p>';
  $('#forge-file-page').textContent=`${data.total?forgeFileOffset+1:0}–${Math.min(data.total,forgeFileOffset+100)} / ${count(data.total)}`;
  $('#forge-file-prev').disabled=forgeFileOffset===0;
  $('#forge-file-next').disabled=forgeFileOffset+100>=data.total;
  if(['pending','running'].includes(st.phase)||st.phase==='idle'&&!!scan.root||scan.phase==='scanning')forgeFilePoll=setTimeout(()=>task(reloadGameFileLibrary),2500);
}
async function inspectGameFile(i){
  const r=forgeFileRows[i];if(!r||!$('#forge-file-inspector'))return;
  const panel=$('#forge-file-inspector'),motion=/\.(clip|clips|anm|anms)$/i.test(r.path);
  panel.innerHTML=`<h3>${esc(r.path)}</h3><p>${esc(r.type)} · ${prettyBytes(r.bytes)}<br>Source: ${r.source==='cak'?esc(r.archive)+' · entry #'+r.id:'loose game file'}<br>${r.compressed?'Oodle-compressed · Windows codec required':'No archive decompression required'}</p><div class="hub-toolbar"><div class="forge-file-export-inject"><button class="button primary" id="forge-file-export" ${r.extractable?'':'disabled'}>Export original</button>${r.source==='cak'?'<button class="button" id="forge-file-inject">Inject</button>':''}</div>${motion?'<button class="button" id="forge-file-animation">Open in Animation Preview</button><button class="button" id="forge-file-motion">Inspect motion records</button>':''}${/\.adefs$/i.test(r.path)?'<button class="button" id="forge-file-load-adef">Load ADEF definitions</button>':''}</div><div id="forge-file-extra" class="project-note">${!r.extractable?'This entry references another archive. Search the same file name to find its local copy.':'Export original keeps an exact game-relative file for injection; CAK exports also create a descriptive copy under Exports/Named, with the CAK entry index (not a definition ID). The game file remains unchanged.'}</div>`;
  bind('forge-file-export',()=>hubDownload(r.source==='cak'?'cak-entry-download?path='+encodeURIComponent(r.archive)+'&id='+r.id:'asset-download?path='+encodeURIComponent(r.path),r.path.split('/').at(-1)));
  // Replace this exact entry in its installed CAK. The backend rebuilds, verifies,
  // backs up the current installed archive, then atomically activates the rebuild.
  bind('forge-file-inject',()=>pickFile('*',async file=>{
    if(file.size>1024*1024*1024)throw Error('CAK replacement must be under 1 GiB.');
    if(!confirm('Inject '+file.name+' as '+r.path+' into '+r.archive+'?\n\nForge will export and back up only the original file being replaced, rebuild the CAK temporarily, and install it live. WWE 2K26 must be closed.'))return;
    const button=$('#forge-file-inject'),report=$('#forge-file-extra');
    if(button){button.disabled=true;button.textContent='Injecting…';}
    if(report)report.textContent='Verifying rebuild, saving only the changed original asset, and activating the modified CAK…';
    try{
      const result=await api('cak-inject-entry?path='+encodeURIComponent(r.archive)+'&id='+encodeURIComponent(r.id),await file.arrayBuffer(),true);
      if(report)report.textContent='Installed live: '+result.path+' · '+result.backedUpFiles+' original asset(s) saved ('+prettyBytes(result.backedUpBytes)+'). Backup manifest: '+result.backupPath+'. In-game loading has not yet been verified.';
      notify('Injected into game CAK. Original member backup retained.');
      await reloadGameFileLibrary();
    }catch(error){if(report)report.textContent='Injection failed: '+error.message+' · See error message. Original archive is protected by the installer rollback.';throw error;
    }finally{if(button){button.disabled=false;button.textContent='Inject';}}
  }));
  bind('forge-file-animation',async()=>{const target={source:r.source,archive:r.archive,id:r.id,path:r.path};if(window.forgeOpenTool)await forgeOpenTool('tool-preview',{target},{separate:true});else await showAnimationPreview(target);});
  bind('forge-file-load-adef',async()=>{
    const current=await api('animations');
    if(current.changed_states&&!confirm('Discard staged ADEF edits before loading this game definition file?'))return;
    if(r.source==='cak')await api('animation-open-cak', {archive:r.archive,id:r.id});
    else await api('asset-open',{path:r.path,kind:'adef'});
    if(window.forgeOpenTool){await forgeOpenTool('tool-preview',{reload:true});return;}
    hub.animationOffset=null;hub.animationChanged=0;await showAnimationPreview();pollAnimation();
  });
  bind('forge-file-motion',async()=>{
    if(r.source==='cak'){
      const d=await api('cak-motion-info?path='+encodeURIComponent(r.archive)+'&id='+r.id);
      if(!$('#forge-file-extra'))return;
      $('#forge-file-extra').innerHTML=`<p>${esc(d.note||'Native motion metadata')}. Open Animation Preview to play its native tracks.</p>${d.rows?d.rows.map(x=>`<div class="mapping-card"><span>Clip #${x.index} · ${esc(x.clip_id)}</span><button class="button small" data-cak-member="${x.index}">Export .clip</button></div>`).join(''):`<pre>${esc(JSON.stringify(d,null,2))}</pre>`}`;
      $('#forge-file-extra').querySelectorAll('[data-cak-member]').forEach(b=>b.onclick=()=>hubDownload('cak-motion-extract?path='+encodeURIComponent(r.archive)+'&id='+r.id+'&member='+b.dataset.cakMember,'Clip_'+b.dataset.cakMember+'.clip'));
    }else{
      const d=await api('asset-detail?path='+encodeURIComponent(r.path));
      $('#forge-file-extra').innerHTML=`<pre>${esc(JSON.stringify(d.clip||d.collection||d,null,2))}</pre>`;
    }
  });
}

function renderAssets(s){$('#asset-status').textContent=s.phase==='scanning'?`Scanning… ${count(s.visited)} files visited · ${count(s.assets)} assets found`:s.phase==='ready'?`${count(s.assets)} assets indexed · ${count(s.total)} matches · first 200 shown`:s.phase==='error'?s.error:'Connect the game folder and scan to find assets.';$('#asset-results').innerHTML=s.rows.map(r=>`<button class="source-result" data-asset="${esc(r.path)}"><strong>${esc(r.path)}</strong><span>${esc(r.category)} · ${prettyBytes(r.bytes)}</span></button>`).join('');if(s.warnings.length)$('#asset-status').textContent+=' · '+s.warnings.join('; ')}
async function refreshAssets(){if(hub.view!=='assets'||$('#modal').hidden)return;renderAssets(await api('assets?q='+encodeURIComponent($('#asset-search').value)+'&category='+encodeURIComponent($('#asset-category').value)))}
function pollAssets(){clearTimeout(assetPoll);assetPoll=setTimeout(()=>task(async()=>{if(hub.view!=='assets'||$('#modal').hidden)return;await refreshAssets();if((await api('assets')).phase==='scanning')pollAssets()}),700)}
async function hubSave(){if(hub.view==='universe')await saveUniverse();else if(hub.view==='mods'&&$('#save-profile'))await saveProfile();else if(hub.view==='animations'&&$('#event-stage'))$('#event-stage').click();else if(hub.view==='data'&&window.forgeCommitRecord)await window.forgeCommitRecord();else if(hub.view==='databases'&&$('#database-stage'))$('#database-stage').click();else if(hub.view==='materials'&&$('#material-stage'))$('#material-stage').click()}
// Some legacy sidebar buttons were removed in the integrated-workshop layout.
// Bind them only when present; a missing optional button must not abort this script.
$('#nav-mods')?.addEventListener('click',()=>task(showMods));
$('#nav-tools')?.addEventListener('click',()=>task(showTools));
$('#nav-data')?.addEventListener('click',()=>task(showGameData));
$('#nav-assets')?.addEventListener('click',()=>task(showAssets));
// The standalone Animation Editor has no navigation entry; use Move Library > Animation.

function forgeChoice(title,message,choices){
  return new Promise(resolve=>{
    const dialog=document.createElement('dialog');dialog.className='forge-choice';
    dialog.innerHTML=`<h2>${esc(title)}</h2><p>${esc(message)}</p><div class="modal-actions">${choices.map(c=>`<button class="button ${c.primary?'primary':''}" data-choice="${esc(c.value)}">${esc(c.label)}</button>`).join('')}</div>`;
    document.body.append(dialog);
    const done=value=>{dialog.close();dialog.remove();resolve(value);};
    dialog.addEventListener('cancel',event=>{event.preventDefault();done('cancel');});
    dialog.onclick=event=>{const button=event.target.closest('[data-choice]');if(button)done(button.dataset.choice);};
    dialog.showModal();dialog.querySelector('[data-choice="cancel"]')?.focus();
  });
}
async function settleWorkshopEdits(view){
  if(workshopChoiceOpen)return false;workshopChoiceOpen=true;
  try{
    const choice=await forgeChoice('Save changes?','There are unapplied changes in this editor. Continue without saving discards those changes. Staged edits remain available for export.',[
      {value:'save',label:'Save changes',primary:true},{value:'continue',label:'Continue without saving'},{value:'cancel',label:'Cancel'}]);
    if(choice==='cancel')return false;
    if(choice==='continue')return true;
    if(view==='cam'){const stage=$('#'+(state.tab==='categories'?'apply-categories':'apply-profile'));if(!stage){notify('Stage this move before saving.',true);return false;}const pending=state.pending;stage.click();const deadline=Date.now()+10000;while(state.pending>pending&&Date.now()<deadline)await new Promise(r=>setTimeout(r,20));if(!state.dirty)await download('project','Freedom_Forge.forge.json');return false;}
    if(view==='clip-lab'){$('#author-save')?.click();return false;}
    if(view==='props'||view==='tools'&&hub.workshopSection==='props'){$('#prop-designer')?.contentWindow?.postMessage({forge:true,type:'props-save'},location.origin);return false;}
    const stageIds={universe:'universe-save',animations:'event-stage',data:'record-stage',databases:'database-stage',materials:'material-stage',mods:'save-profile'};
    const stage=$('#'+stageIds[view]);
    if(stage){await stage.onclick();if(hub.dirty)return false;}
    else {notify('Use the save or stage controls in this editor to keep your changes.',true);return false;}
    if(view==='animations')await hubDownload('animation-project','Freedom_Forge.adef-project.json');
    else if(view==='data')await hubDownload('data-project','Freedom_Data.forge-data.json');
    else if(view==='materials'){const data=await api('material');await hubDownload('material-export',data.name);}
    else if(view==='databases'){const data=await api('database');await hubDownload('database-export',data.name);}
    // Stay in the editor after requesting a save: a cancelled file picker loses nothing.
    return false;
  }finally{workshopChoiceOpen=false;}
}
async function confirmDataReplacement(){
  const choice=await forgeChoice('Save changes?','Opening a different data file replaces the staged edits in the current file.',[
    {value:'save',label:'Save project',primary:true},{value:'continue',label:'Continue without saving'},{value:'cancel',label:'Cancel'}]);
  if(choice==='save'){await hubDownload('data-project','Freedom_Data.forge-data.json');return false;}
  return choice==='continue';
}
let clipOfferDeferred=false,clipAccessPoll=null;
window.forgeClipExportBusy=false;
function renderClipExportProgress(s){
  window.forgeActivity?.set('background-export',s.phase==='running'?`Exporting clips: ${s.total?Math.floor(s.completed*100/s.total):0}% (${s.completed}/${s.total}) · Do not close Forge`:null,s.completed,s.total);
  window.forgeClipExportBusy=s.phase==='running';
  const banner=$('#clip-export-progress');if(!banner)return;
  banner.hidden=!['running','ready','partial','error'].includes(s.phase);
  if(banner.hidden)return;
  const total=Math.max(0,Number(s.total)||0),completed=Math.min(total,Math.max(0,Number(s.completed)||0));
  const percent=total?Math.floor(completed*100/total):0;
  $('#clip-export-meter').max=total||1;$('#clip-export-meter').value=completed;
  $('#clip-export-meter').hidden=s.phase!=='running';
  $('#clip-export-message').textContent=s.phase==='running'?`Exporting clips: ${percent}% · ${completed}/${total} · Do not close Forge until export finishes.`:
    s.phase==='ready'?`Clip export complete · ${completed}/${total} sources`:
    s.phase==='partial'?`Clip export finished · ${completed-(s.errors?.length||0)}/${total} sources exported · ${s.errors?.length||0} failed`:
    `Clip export stopped · ${s.errors?.at(-1)?.error||'Open Game Assets for details'}`;
}
async function chooseClipAccess(decision){
  if(decision==='export')renderClipExportProgress({phase:'running',completed:0,total:0});
  try{renderClipExportProgress(await api('clip-access-choice',{decision}));}
  catch(error){await pollClipAccess();throw error;}
}

async function pollClipAccess(){
  clearTimeout(clipAccessPoll);
  try{
    const s=await api('clip-access');
    renderClipExportProgress(s);
    const nav=$('#nav-preview');
    if(nav&&!previewLoading){nav.title=s.ready?'Clip library ready':s.root?'Finding clip data in game archives…':'Animation preview';}
    const label=$('#clip-access-status');if(label)label.textContent=s.phase==='running'?`Exporting clips… ${s.completed}/${s.total}`:s.reused?`Using existing animations · ${s.existing_exports} sources`:s.phase==='ready'?`Clips exported to ${s.folder}`:s.phase==='partial'?`Exported ${s.completed-s.errors.length}/${s.total} sources. ${s.errors.length} could not be exported.`:s.ready?`${s.discovered} clip sources found in game archives${s.discovery_errors.length?' · '+s.discovery_errors.length+' archives could not be indexed':''}`:'Finding clip data in game archives…';
    if(s.offer&&!clipOfferDeferred&&!document.querySelector('dialog[open]')){
      clipOfferDeferred=true;
      const choice=await forgeChoice('Make clips easy to access?',`Found ${s.discovered} native clip files and collections in your CAKs (${prettyBytes(s.bytes)}). Export copies to ${s.folder} for easy loading in Forge?`,[
        {value:'export',label:'Export clips',primary:true},{value:'later',label:'Later'},{value:'skip',label:"Don’t ask again"}]);
      if(choice!=='cancel')await chooseClipAccess(choice);
    }
  }catch(e){console.warn('Clip discovery:',e.message);}
  clipAccessPoll=setTimeout(pollClipAccess,1500);
}


// 0.8.73: The native observer is opt-in. This panel reads already-exported
// diagnostic data from the configured game, never treats helper checks as
// proof of a completed event, and never changes ADEF/CAK content.
async function showAdefTrace(){
  if(!(await hubDiscard()))return;
  const s=await api('adef-trace-status');
  const run=s.running===true?'Game is running':s.running===false?'Game is closed':'Game status unavailable';
  hubModal('Game file library · ADEF trace',`<p class="review-intro">Record named animation state requests and ADEF handler-context checks directly from WWE 2K26. The recorder is experimental and intended for local offline sessions only.</p>
    <div class="tool-card"><div class="section-caption">Observer &amp; session</div>
    <div id="adef-trace-info"></div>
    <div class="hub-toolbar">
      <button class="button primary" id="adef-trace-install" ${!s.connected||!s.loader_ready||s.installed?'disabled':''}>Install observer</button>
      <button class="button" id="adef-trace-remove" ${!s.installed||!s.matches_bundled?'disabled':''}>Remove observer</button>
      <button class="button" id="adef-trace-refresh">Refresh session</button>
      <button class="button primary" id="adef-trace-export" ${!s.capture?.valid?'disabled':''}>Export timeline &amp; raw log</button>
    </div>
    <p class="helper">Install the game loader first under Mod profiles. Close WWE before installing or removing the observer. To record, launch an <strong>offline match</strong> with the observer installed, perform your move, close WWE, then export. Refresh also shows recently recorded entries while the game is running.</p>
    <p class="helper">Export folder: ${esc(s.output_folder||'Forge / Exports / Reports / ADEF_Trace')}</p></div>
    <div class="tool-card"><div class="section-caption">ADEF state / CLIP route resolver</div>
      <p class="helper">Match a recorded 64-bit state key to the actual ADEF loaded in the Animation workshop. This resolves catalog names and clip references; it does not prove a CLIP executed.</p>
      <div class="hub-toolbar"><label class="field"><span>Recorded state hash</span><input id="adef-route-key" type="text" value="0xa0c3c7cba043ebb1" spellcheck="false" autocomplete="off" aria-label="Recorded ADEF state hash"></label>
        <button class="button primary" id="adef-route-resolve">Resolve state and CLIP</button>
        <button class="button" id="adef-route-load">Load installed game ADEF</button></div>
      <div id="adef-route-result" class="helper" aria-live="polite">Looking up the ladder impact candidate…</div>
      <p class="helper">When the game's animation source is indexed, the export also includes a Ladder_Fall_State_Resolution.json report and catalog-resolved columns in the CSV. A missing hash means only that this particular ADEF has no matching name.</p></div>
    <div class="tool-card"><div class="section-caption">Recent ADEF activity</div>
       <div class="hub-toolbar"><label class="field"><span>Filter</span><input id="adef-trace-filter" type="text" placeholder="Ragdoll, RingShake, PlayState…" autocomplete="off"></label>
       <button class="button" id="adef-trace-recent">Load latest records</button></div>
       <div class="hub-table" id="adef-trace-table"></div>
       <p class="helper">State requests and handler-context checks are observations, not guaranteed completed event effects. Active CLIP IDs and actor ownership for event checks are not yet decoded.</p></div>`,'adef-trace');
  const cap=s.capture||{};
  $('#adef-trace-info').innerHTML=`<p class="helper">${esc(run)} · ${s.installed?(s.matches_bundled?'Observer installed':'Unknown observer installed'):'Observer not installed'} · Loader ${s.loader_ready?'ready':'not installed'}<br>Capture: ${cap.valid?`${cap.complete_records} records (${prettyBytes(cap.bytes||0)})`:cap.available?'Invalid capture':'No recording yet'}<br>State hook: ${s.state_hook_ok?'verified by plugin':'not verified'} · Event helper hook: ${s.event_hook_ok?'verified by plugin':'not verified'}</p>${s.status_text?`<pre class="trace-status">${esc(s.status_text)}</pre>`:''}`;
  async function resolveRoute(){
    const key=$('#adef-route-key')?.value?.trim()||'';
    const node=$('#adef-route-result');if(!node)return;
    node.textContent='Resolving against the loaded ADEF…';
    const r=await api('adef-trace-resolve?hash='+encodeURIComponent(key));
    if(r.status==='adef_not_loaded'){
      node.textContent='Animation definitions not ready ('+r.source_status+'). Choose Load installed game ADEF. Forge must load the Oodle codec and index the game file before resolving.';return;
    }
    if(!r.matches.length){
      node.innerHTML='<p>No exact name match in '+esc(r.source||'the loaded ADEF')+'. The state identity remains unknown.</p>'+
        (r.inbound_groups?.length?'<p>Named group(s) referencing this hash:</p>'+r.inbound_groups.map(g=>'<p>• '+esc(g.name)+' (definition '+esc(String(g.definition))+')</p>').join(''):'<p>The loaded ADEF has no direct state name or group-member reference to this hash.</p>')+
        '<p>This does not prove the game never played that animation.</p>';return;}
    node.innerHTML='<p><strong>'+r.matches.length+' exact ADEF match(es)</strong> · Source '+esc(r.source||'Unknown')+' · Catalog identification only</p>'+
      r.matches.map(m=>'<div class="tool-card"><strong>'+esc(m.name)+'</strong> · '+esc(m.kind)+' · definition '+esc(String(m.definition))+
        '<p class="helper">CLIP: '+esc(m.clip_name||'No direct clip on this node')+' · Frames: '+esc(String(m.framecount??'unknown'))+'</p>'+
        (m.member_clips?.length?'<details><summary>Group member states ('+m.member_clips.length+')</summary>'+m.member_clips.map(c=>'<p class="helper">'+esc(c.name)+' → '+esc(c.clip_name||'none')+'</p>').join('')+'</details>':'')+'</div>').join('');
  }
  bind('adef-route-resolve',resolveRoute);
  bind('adef-route-load',async()=>{const r=await api('adef-trace-load-adef',{});notify('Loading the installed game ADEF in the Animation workshop…');$('#adef-route-result').textContent='Loading or indexing ADEF: '+r.animation_status.phase+'. Use Resolve after the animation source becomes ready.';});
  $('#adef-route-key').onkeydown=e=>{if(e.key==='Enter')task(resolveRoute)};
  let recentRecords=[];
  function draw(){const filter=($('#adef-trace-filter')?.value||'').trim().toLowerCase();const shown=recentRecords.filter(e=>!filter||[e.event_kind,e.registered_handler,e.requested_state_key,e.catalog_state_name,e.catalog_clip_name,e.actor_index,e.return_rva].some(x=>String(x??'').toLowerCase().includes(filter))).slice(-150).reverse();
    $('#adef-trace-table').innerHTML=`<table><thead><tr><th>Sequence</th><th>Time (ms)</th><th>Type</th><th>State / handler</th><th>Actor</th><th>Check</th></tr></thead><tbody>${shown.map(e=>`<tr><td>${esc(String(e.sequence))}</td><td>${esc(String(e.time_ms))}</td><td>${esc(e.event_kind)}</td><td>${esc(e.registered_handler||(e.catalog_state_name?e.catalog_state_name+(e.catalog_clip_name?' → '+e.catalog_clip_name:''):null)||e.requested_state_key||e.return_rva||'—')}</td><td>${esc(e.actor_index==null?'—':String(e.actor_index))}</td><td>${e.handler_check_passed===null?'—':e.handler_check_passed?'Pass':'Fail'}</td></tr>`).join('')}</tbody></table>${shown.length?'':'<p class="helper">No recorded events match this filter.</p>'}`;}
  async function loadRecent(){const result=await api('adef-trace-recent?limit=200');recentRecords=result.events||[];draw()}
  $('#adef-trace-filter').oninput=draw;
  bind('adef-trace-recent',loadRecent);
  bind('adef-trace-refresh',showAdefTrace);
  bind('adef-trace-install',async()=>{if(!confirm('Install the experimental native ADEF observer? This patches verified animation routines in memory when you start WWE. Use only offline; crashes are possible.'))return;await api('adef-trace-install',{});notify('ADEF observer installed; launch an offline match to capture.');await showAdefTrace()});
  bind('adef-trace-remove',async()=>{if(!confirm('Remove the ADEF observer? Existing recordings remain available.'))return;await api('adef-trace-remove',{});notify('ADEF observer removed; existing logs preserved.');await showAdefTrace()});
  bind('adef-trace-export',async()=>{const r=await api('adef-trace-export',{});notify('Exported '+r.capture_records+' observations to '+r.zip_path);await showAdefTrace()});
  if(cap.valid)await loadRecent();else draw();
  await resolveRoute();
}
