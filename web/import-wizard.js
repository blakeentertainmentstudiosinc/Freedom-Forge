'use strict';
// Two-step native importer: same byte-for-byte file on preview and install.
let forgeImportFile=null,forgeImportBytes=null,forgeImportPlan=null,forgeImportTicket=0;
async function showModImportWizard(){
  if(!(await hubDiscard()))return;
  forgeImportFile=null;forgeImportBytes=null;forgeImportPlan=null;++forgeImportTicket;
  hubModal('Import a game-ready mod',`<p class="review-intro">Import a WWE 2K26-ready native file or a ZIP of game-relative files. Forge identifies move animations, character models, belts, CAS clothing, props and media, then creates a disabled mod package. No game files are overwritten by the import.</p>
    <div class="hub-toolbar"><button id="forge-import-choose" class="button primary">Choose file or ZIP</button><span id="forge-import-selected">Nothing selected</span></div>
    <details id="forge-import-path-options"><summary>Destination options</summary><label class="field"><span>Game destination (only needed when Forge cannot identify the file)</span><input id="forge-import-target" placeholder="Example: AnimSystem/wwe/wwe.adefs"></label><label class="field" id="forge-import-suggestion-label" hidden><span>Matching game files</span><select id="forge-import-suggestions"></select></label></details>
    <div class="hub-toolbar"><button id="forge-import-review" class="button primary" disabled>Check destination again</button><button id="forge-import-create-move" class="button">Create new move slot</button><button id="forge-import-create-character" class="button">Create character slot</button><button id="forge-import-create-belt" class="button">Create championship slot</button></div>
    <div id="forge-import-details" class="project-note">New move IDs, character IDs and championship IDs are added through the native slot creator; a model or animation alone does not register a new playable item.</div>
    <div id="forge-import-confirm" hidden><label><input type="checkbox" id="forge-import-new-path"> I verified all new native paths against my intended mod.</label><label><input type="checkbox" id="forge-import-conflicts"> I understand that overlapping mod packages must be combined or ordered correctly.</label><div class="hub-toolbar"><button class="button primary" id="forge-import-apply">Create mod package</button></div></div>
    <p class="helper">Supported: original game-ready .adefs, .jsfb, .clip/.clips, .mdl/.mcd, textures, material sets, audio, .cak and native-path ZIPs. Not supported here: converting FBX, arbitrary motion or pre-2K26 binaries to game-ready 2K26 files. The imported package remains inactive until you enable and bake it.</p>`, 'import-wizard');
  bind('forge-import-choose',()=>pickFile('.zip,.cak,.adefs,.jsfb,.clip,.clips,.mdl,.mcd,.mtls,.dds,.tex,.hkx,.sdb,.tdb,.bk2,.wem,.bnk,.ycl',async file=>{
    const ticket=++forgeImportTicket,bytes=await file.arrayBuffer();if(ticket!==forgeImportTicket||hub.view!=='import-wizard')return;
    forgeImportFile=file;forgeImportBytes=bytes;forgeImportPlan=null;
    $('#forge-import-selected').textContent=file.name+' · '+prettyBytes(file.size);
    $('#forge-import-review').disabled=false;$('#forge-import-confirm').hidden=true;
    $('#forge-import-details').textContent='Finding destinations and checking files…';
    $('#forge-import-target').value='';
    const choices=await api('import-wizard-targets?name='+encodeURIComponent(file.name));if(ticket!==forgeImportTicket||hub.view!=='import-wizard')return;
    $('#forge-import-suggestion-label').hidden=choices.paths.length<2;
    $('#forge-import-suggestions').innerHTML='<option value="">Choose the matching game file</option>'+choices.paths.map(p=>`<option value="${esc(p)}">${esc(p)}</option>`).join('');
    if(choices.paths.length>1){$('#forge-import-path-options').open=true;$('#forge-import-details').textContent='This filename matches several game files. Choose its destination above.';}
    else await reviewSelected();
  }));
  $('#forge-import-target').oninput=()=>{++forgeImportTicket;forgeImportPlan=null;$('#forge-import-confirm').hidden=true;};
  async function reviewSelected(){
    if(!forgeImportFile||!forgeImportBytes)throw Error('Choose a file first');
    const ticket=++forgeImportTicket;
    const url='import-wizard-review?name='+encodeURIComponent(forgeImportFile.name)+'&target='+encodeURIComponent($('#forge-import-target').value.trim());
    let review;try{review=await api(url,forgeImportBytes,true);}catch(error){$('#forge-import-path-options').open=true;$('#forge-import-details').textContent=error.message;throw error;}
    if(ticket!==forgeImportTicket||hub.view!=='import-wizard')return;
    forgeImportPlan=review;
    const rows=review.rows.map(r=>`<div class="mapping-card"><strong>${esc(r.type)} · ${esc(r.target)}</strong><span>${esc(r.source)} · ${prettyBytes(r.bytes)} · ${r.known_game_path?'Known game path':'NEW path'}${r.overwrites_package.length?' · overlaps '+esc(r.overwrites_package.join(', ')):''}</span></div>`).join('');
    $('#forge-import-details').innerHTML=`<strong>${review.file_count} native files · ${prettyBytes(review.bytes)} · ${esc(review.sha256.slice(0,16))}…</strong><p>${Object.entries(review.categories).map(([k,v])=>esc(k)+': '+v).join(' · ')}</p>${review.warnings.map(x=>'<p>'+esc(x)+'</p>').join('')}<div class="asset-results">${rows}</div>${review.more_rows?'<p>'+review.more_rows+' more files (checked in full).</p>':''}`;
    $('#forge-import-confirm').hidden=false;
    $('#forge-import-new-path').closest('label').hidden=!review.requires_new_path_confirmation;
    $('#forge-import-conflicts').closest('label').hidden=!review.requires_conflict_confirmation;
    $('#forge-import-new-path').checked=false;$('#forge-import-conflicts').checked=false;
  }
  bind('forge-import-review',reviewSelected);
  $('#forge-import-suggestions').onchange=()=>task(async()=>{$('#forge-import-target').value=$('#forge-import-suggestions').value;forgeImportPlan=null;$('#forge-import-confirm').hidden=true;if($('#forge-import-target').value)await reviewSelected();});
  bind('forge-import-apply',async()=>{
    if(!forgeImportPlan||!forgeImportFile||!forgeImportBytes)throw Error('Review the selected package again');
    const newPaths=!forgeImportPlan.requires_new_path_confirmation||$('#forge-import-new-path').checked;
    const conflicts=!forgeImportPlan.requires_conflict_confirmation||$('#forge-import-conflicts').checked;
    if(!newPaths||!conflicts)throw Error('Review and confirm the highlighted native destination paths and conflicts');
    const query=new URLSearchParams({name:forgeImportFile.name,target:$('#forge-import-target').value.trim(),
      sha256:forgeImportPlan.sha256,confirm_new:newPaths?'1':'0',confirm_conflicts:conflicts?'1':'0'});
    const button=$('#forge-import-apply');if(button.disabled)return;button.disabled=true;window.forgeImportSaving=true;
    let result;try{result=await api('import-wizard-install?'+query,forgeImportBytes,true);}finally{window.forgeImportSaving=false;if(button.isConnected)button.disabled=false;}
    forgeImportBytes=null;forgeImportPlan=null;
    notify('Imported '+result.files+' native files as a disabled package.');
    $('#forge-import-confirm').hidden=true;$('#forge-import-review').disabled=true;offerPackageInstallation($('#forge-import-details'),result.package_id);
  });
  bind('forge-import-create-move',()=>showGuidedContent('move'));
  bind('forge-import-create-character',()=>showGuidedContent('character'));
  bind('forge-import-create-belt',()=>showGuidedContent('belt'));
}
const forgeImportNav=document.querySelector('#nav-import-wizard');
if(forgeImportNav)forgeImportNav.onclick=()=>task(showModImportWizard);
