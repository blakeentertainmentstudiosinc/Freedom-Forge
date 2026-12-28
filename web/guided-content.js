'use strict';
// A small front door to the existing verified native content transactions.
const forgeCreationLabels={move:'move',character:'character',attire:'attire',arena:'arena',prop:'prop',belt:'championship',team:'team',titantron:'entrance video',music:'music entry',sign:'crowd sign'};
let forgeGuidedSession=null;
window.forgeGuidedDraftDirty=()=>hub.view==='guided-content'&&!!forgeGuidedSession?.dirty;
async function showGuidedContentPicker(){
 if(!(await hubDiscard()))return;
 hubModal('Add something new',`<div class="forge-guided"><p>Choose what you want to add. Forge finds the game files and fills in the supported IDs and linked records.</p><div class="tool-grid">${Object.entries(forgeCreationLabels).map(([kind,label])=>`<button class="source-result" data-guided-kind="${kind}"><strong>Add ${esc(label)}</strong></button>`).join('')}</div><button class="button" id="guided-existing">I already have a game-ready mod</button></div>`,'guided-picker');
 $('#modal-body').onclick=e=>{const b=e.target.closest('[data-guided-kind]');if(b)task(()=>window.forgeShowLocalTool?window.forgeShowLocalTool('tool-add-'+b.dataset.guidedKind):showGuidedContent(b.dataset.guidedKind));};
 bind('guided-existing',()=>window.forgeShowLocalTool?window.forgeShowLocalTool('tool-imports'):showModImportWizard());
}
async function showGuidedContent(kind){
 if(!(kind in forgeCreationLabels))throw Error('Choose a creation type.');
 if(!(await hubDiscard()))return;
 const label=forgeCreationLabels[kind],session={dirty:false,plan:null,request:null,source:null,offset:0,assets:{},applied:false,packaged:false,revision:0};forgeGuidedSession=session;
 const active=()=>forgeGuidedSession===session&&hub.view==='guided-content';
 hubModal('Add '+label,`<div class="forge-guided">
  <p>Choose a starting template and give it a name. Forge prepares the supported game records and a mod package for you.</p>
  <div class="guided-state" id="guided-status" role="status">Finding your game data…</div>
  <section id="guided-sources" hidden class="guided-step"><h3>Choose the game data to use</h3><p>More than one file can match. Select the source you want to build from.</p><div id="guided-source-choices"></div><button class="button" id="guided-retry">Check again</button><button class="button" id="guided-connect">Connect game / manage mods</button></section>
  <section class="guided-step"><h3>1. Choose a starting point</h3><div class="hub-toolbar"><label class="field"><span>Find a template</span><input id="guided-search" type="search" placeholder="Search by name"></label><button class="button small" id="guided-prev">Previous</button><button class="button small" id="guided-next">Next</button></div><label class="field"><span>Based on</span><select id="guided-template"><option value="">Choose a template</option></select></label><div id="guided-extra"></div><p class="helper">Your new ${esc(label)} starts with the template’s appearance and behavior. Use the workshop tools to customize it.</p></section>
  <section class="guided-step"><h3>2. Name it</h3><label class="field"><span>New ${esc(label)} name</span><input id="guided-name" maxlength="150" placeholder="My custom ${esc(label)}"></label>${kind==='prop'?'<button class="button" id="guided-prop-assets">Use my linked prop asset ZIP</button><p id="guided-prop-attached" class="helper">Reuse the template’s assets, or attach a prepared native prop asset bundle.</p>':''}</section>
  <section class="guided-step"><h3>3. Review and create</h3><p>Unused IDs are filled automatically. The review lists the game files that will change.</p><button class="button primary" id="guided-review" disabled>Prepare my ${esc(label)}</button><div id="guided-preview" aria-live="polite"></div><button class="button primary" id="guided-create" hidden>Create mod package</button></section>
  <details><summary>Advanced options</summary><p>Choose native sources manually, set IDs, edit asset references, or use compatible donor files.</p><button class="button" id="guided-advanced">Open full content editor</button></details>
 </div>`,'guided-content');
 function invalidate(){session.dirty=true;session.plan=null;session.request=null;session.revision++;$('#guided-create').hidden=true;$('#guided-preview').replaceChildren();}
 function ready(){const name=$('#guided-name').value.trim();$('#guided-review').disabled=session.source===null||!name||!!session.status?.missing?.length||session.applied;}
 async function sources(s){
  $('#guided-sources').hidden=!s.missing.length;
  $('#guided-source-choices').replaceChildren();
  for(const family of s.missing){
   if(family==='CAM'){const p=document.createElement('p');p.textContent='Connect your game to load the move library.';$('#guided-source-choices').append(p);continue;}
   const result=await api('workshop-sources?family='+encodeURIComponent(family));if(!active())return;
   const box=document.createElement('div');box.className='field';const title=document.createElement('span');title.textContent=family;box.append(title);
   if(!result.rows.length){const note=document.createElement('p');note.textContent=result.pending?'Still scanning game files. Check again when scanning finishes.':'No matching installed file found. Connect your game, or use Advanced options to import it.';box.append(note);}
   else{
    const select=document.createElement('select');select.innerHTML='<option value="">Choose a source</option>'+result.rows.map((r,i)=>`<option value="${i}">${esc(r.path)} — ${esc(r.archive||'Loose game file')}</option>`).join('');
    select.onchange=()=>task(async()=>{if(select.value==='')return;select.disabled=true;try{await api('content-game-source',{family,selection:result.rows[Number(select.value)]});await load(true);}finally{if(select.isConnected)select.disabled=false;}});box.append(select);
   }
   $('#guided-source-choices').append(box);
  }
 }
 async function load(auto=false){
  if(auto)await api('content-auto',{kind});
  if(!active())return;
  const s=await api('content-guided-status?kind='+kind+'&q='+encodeURIComponent($('#guided-search').value)+'&offset='+session.offset);if(!active())return;session.status=s;
  $('#guided-status').textContent=s.missing.length?'Some game data still needs a source. Choose it below.':'Game data ready. Forge will assign the next unused ID when you prepare the changes.';
  const select=$('#guided-template');select.innerHTML='<option value="">Choose a template</option>'+s.templates.map(t=>`<option value="${t.id}">${esc(t.label)}</option>`).join('');
  if(session.source!==null&&s.templates.some(t=>t.id===session.source))select.value=String(session.source);else{session.source=null;$('#guided-extra').replaceChildren();}
  $('#guided-prev').disabled=session.offset===0;$('#guided-next').disabled=session.offset+100>=s.total;
  await sources(s);ready();
 }
 $('#guided-template').onchange=()=>task(async()=>{
  invalidate();session.source=$('#guided-template').value===''?null:Number($('#guided-template').value);ready();
  const source=session.source;$('#guided-extra').replaceChildren();if(source===null)return;
  if(kind==='attire'){
   const result=await api('content-attires?owner='+source);if(!active()||source!==session.source)return;
   $('#guided-extra').innerHTML=`<label class="field"><span>Starting attire</span><select id="guided-attire">${result.attires.map(r=>`<option value="${r.attire_id}">Attire ${r.attire_id}</option>`).join('')}</select></label>`;
   $('#guided-attire').onchange=invalidate;
  }
  if(kind==='prop'){
   $('#guided-extra').innerHTML=`<label class="field"><span>Starting placement</span><select id="guided-placement">${session.status.placements?.length===1?'':'<option value="">Choose a placement</option>'}${(session.status.placements||[]).map(r=>`<option value="${r.id}">${esc(r.label)}</option>`).join('')}</select><small>Placement and asset IDs are separate. Choose the placement whose behavior you want to copy.</small></label>`;
   $('#guided-placement').onchange=invalidate;
  }
 });
 $('#guided-name').oninput=()=>{invalidate();ready();};
 $('#guided-search').oninput=debounce(()=>task(async()=>{invalidate();session.offset=0;await load();}));
 bind('guided-prev',async()=>{invalidate();session.offset=Math.max(0,session.offset-100);await load();});
 bind('guided-next',async()=>{invalidate();session.offset+=100;await load();});
 bind('guided-retry',()=>load(true));
 bind('guided-connect',()=>window.forgeShowLocalTool?window.forgeShowLocalTool('tool-mods'):showMods());
 bind('guided-advanced',async()=>{
  const name=$('#guided-name').value;contentUI.source=session.source;contentUI.kind=kind;contentUI.action='add';session.dirty=false;await showCustomContent(kind);
  if(name&&$('#content-name')){$('#content-name').value=name;contentInvalidate();}
 });
 bind('guided-prop-assets',()=>pickFile('.zip',async file=>{
  const result=await api('content-prop-asset-bundle',await file.arrayBuffer(),true);if(!active())return;
  session.assets=result.asset_paths;invalidate();$('#guided-prop-attached').textContent=result.assets.length+' linked asset files attached.';
 }));
 bind('guided-review',async()=>{
  const body={kind,source_id:session.source,name:$('#guided-name').value.trim(),asset_paths:session.assets};
  if(kind==='attire'){if(!$('#guided-attire')?.value)throw Error('Choose a starting attire.');body.template_attire=Number($('#guided-attire').value);}
  if(kind==='prop'){if(!$('#guided-placement')?.value)throw Error('Choose a starting placement.');body.source_placement_id=Number($('#guided-placement').value);}
  const revision=session.revision;const result=await api('content-guided-plan',body);if(!active()||revision!==session.revision)return;
  session.plan=result.plan;session.request=result.request;const plan=result.plan;
  $('#guided-preview').innerHTML=`<div class="guided-state"><strong>${esc(body.name)} · new ID ${plan.id}</strong>${plan.changes.map(c=>`<p>${esc(c.target)} · ${prettyBytes(c.bytes)}</p>`).join('')}<details><summary>What Forge prepared</summary>${plan.notes.map(n=>`<p>${esc(n)}</p>`).join('')}</details><p>Saves the current custom-content draft and attached assets as a package. You can review installation next.</p></div>`;
  $('#guided-create').hidden=false;
 });
 bind('guided-create',async()=>{
  const button=$('#guided-create');if(session.packaged)return;
  if(!session.plan)throw Error('Prepare the changes first.');button.disabled=true;
  const request={...session.request},token=session.plan.token;
  window.forgeGuidedSaving=true;
  const controls=[...document.querySelectorAll('.forge-guided input,.forge-guided select,.forge-guided button')].map(el=>[el,el.disabled]);controls.forEach(([el])=>el.disabled=true);
  try{
   if(!session.applied){await api('content-apply',{...request,token});session.applied=true;session.dirty=false;}
   // If packaging fails after apply, retry only packaging, never clone twice.
   const result=await api('content-package',{name:request.name});session.packaged=true;
   if(!active())return;
   offerPackageInstallation($('#guided-preview'),result.id);
   if(result.id){const another=document.createElement('button');another.className='button';another.textContent='Add another '+label;another.onclick=()=>task(()=>showGuidedContent(kind));$('#guided-preview').append(another);}
   button.hidden=true;$('#guided-review').disabled=true;document.querySelectorAll('.forge-guided input,.forge-guided select').forEach(el=>el.disabled=true);
   notify('Created '+request.name+' mod package.');
  }catch(error){if(session.applied){session.dirty=false;button.textContent='Retry saving mod package';$('#guided-status').textContent='The content was created. Saving the package failed; retry will not create it again.';}throw error;}
  finally{window.forgeGuidedSaving=false;for(const [el,disabled] of controls)if(el.isConnected&&!session.applied)el.disabled=disabled;if(button.isConnected)button.disabled=false;}
 });
 try{await load(true);}catch(error){if(active()){$('#guided-status').textContent=error.message;$('#guided-status').classList.add('guided-error');$('#guided-sources').hidden=false;}throw error;}
}

function offerPackageInstallation(container,packageId){
 if(!container||!packageId)return;
 container.innerHTML=`<div class="guided-state"><strong>Mod package saved.</strong><p>Forge can bake it and add it to your active profile. Close WWE 2K26 before installation.</p><button class="button primary" id="direct-install-review">Review installation</button> <button class="button" id="direct-install-mods">Mod profiles</button><div id="direct-install-plan" aria-live="polite"></div></div>`;
 bind('direct-install-mods',()=>window.forgeOpenWorkshop('tool-mods'));
 bind('direct-install-review',async()=>{
  const output=$('#direct-install-plan');output.textContent='Preparing package and checking your active profile…';
  let plan;try{plan=await api('package-install-review',{package:packageId});}catch(error){if(output.isConnected)output.textContent=error.message;return;}
  if(!output.isConnected)return;
  const changes=plan.actions.filter(a=>a.action!=='keep');
  output.innerHTML=`<p><strong>${esc(plan.package)}</strong> in profile <strong>${esc(plan.profile)}</strong><br>${esc(plan.game_path)}</p><ul>${changes.map(a=>`<li>${esc(a.action==='install'&&plan.target_hashes[a.target]?'replace':a.action)} · ${esc(a.target)}</li>`).join('')}</ul>${plan.blocked.map(b=>`<p>${esc(b.reason)} ${esc(b.target||'')}</p>`).join('')}${plan.blocked.length?'':`<button class="button primary" id="direct-install-confirm">Install in ${esc(plan.profile)}</button>`}`;
  bind('direct-install-confirm',async()=>{
   const button=$('#direct-install-confirm');if(button.disabled)return;button.disabled=true;window.forgeGuidedSaving=true;
   try{const result=await api('package-install-apply',{package:packageId,token:plan.token});output.textContent=result.package+' installed in '+result.profile+'.';}
   catch(error){output.textContent=error.message+' Use Review installation to try again.';}
   finally{window.forgeGuidedSaving=false;}
  });
 });
}
