'use strict';
const contentUI={kind:'move',action:'add',source:null,offset:0,query:'',donor:false,request:null,token:null,ticket:0};
const contentFields={prop:['mdl','mtls','prop_config','ycl','textures','havok'],arena:['logo_hash','arena_thumbnail_hash','universe_bg_hash','replay_hash','result_hash','arena_def_hash','game_area_collision_hash','post_process_hash','particle_set_hash'],titantron:['video_path'],attire:['render_hash','character_folder_hash','attire_folder_hash','basemodel_mdl_hash','basemodel_mtls_hash','attire_mdl_hash','attire_mtls_hash','cas_basemodel_mdl_hash'],sign:['path']};
const contentKindForFamily={PropAssetMap:'prop',PROP25:'prop',CharProfileTable:'character',CharPro25:'attire',CharacterMapping:'attire',ArenaData:'arena',Movies:'titantron',MusicList:'music',CrowdSigns:'sign',Move25:'belt',TeamsTable:'team',BDATA25:'moveset'};
function contentInvalidate(){contentUI.token=null;contentUI.request=null;const b=$('#content-apply');if(b)b.disabled=true;const p=$('#content-preview');if(p)p.textContent='Review the current form to see its native file changes.';}
async function showCustomContent(kind=contentUI.kind){
  if(!(await hubDiscard()))return;if(contentUI.kind!==kind){contentUI.query='';contentUI.offset=0;contentUI.source=null;}contentUI.kind=kind;contentUI.token=null;contentUI.request=null;const ticket=++contentUI.ticket;
  hubModal('Add / manage custom content',`<p class="review-intro">Choose a native template. Forge fills unused IDs, linked records and existing asset references. Review the changes, then save a mod package.</p><div class="hub-toolbar"><label class="field"><span>Content</span><select id="content-kind"></select></label><button class="button primary" id="content-import-wizard">Import existing native move / character / belt mod</button><button class="button" id="content-auto">Load matching game sources</button><button class="button" id="content-props">Props Editor</button><button class="button" id="content-cas-registry">CAS clothing/asset registry</button><button class="button" id="content-names">Names / strings</button><button class="button" id="content-materials">Materials</button><button class="button" id="content-models">Models</button><button class="button" id="content-source-libraries">Other games</button><button class="button" id="content-reach">Grapple reach</button></div><div id="content-sources"></div><div id="content-discovery" class="helper"></div><div class="hub-toolbar"><label class="field"><span>Import source family</span><select id="content-import-family"></select></label><label class="field"><span>Native target path</span><input id="content-source-target" placeholder="Select an installed source or enter its actual game-relative path"></label><button class="button" id="content-import">Import native source</button><button class="button" id="content-donor-import">Load compatible donor file</button><button class="button" id="content-game-source">Choose installed source</button></div><div id="content-source-choices"></div>${['character','attire'].includes(kind)?'<label class="field"><input type="checkbox" id="content-use-donor"> Use compatible donor / previous-game template</label>':''}<div id="content-donors" class="helper"></div><div class="hub-toolbar"><label class="field"><span>Find template / existing content</span><input type="search" id="content-search"></label><button class="button small" id="content-prev">Previous</button><button class="button small" id="content-next">Next</button><span id="content-total"></span></div><div class="hub-toolbar"><label class="field"><span>Template / existing item</span><select id="content-source"></select></label><label class="field"><span>Action</span><select id="content-action"><option value="add">Add new</option><option value="rename">Edit / rename</option><option value="remove">Remove</option></select></label></div><div id="content-form"></div><div class="hub-toolbar"><button class="button primary" id="content-plan">Review changes</button><button class="button primary" id="content-apply" disabled>Apply reviewed changes</button></div><div id="content-preview" class="project-note">Load the required native sources to begin.</div><details><summary>Include game-ready assets</summary><p>Video requires Bink .bk2. Audio requires game-ready .wem / .bnk files and an existing valid soundbank cue. Add asset files at the exact paths referenced by your mod.</p><label class="field"><span>Game-relative asset destination</span><input id="content-asset-target" placeholder="Actual native destination, including filename"></label><button class="button" id="content-asset">Attach asset file</button>${kind==='prop'?'<button class="button primary" id="content-prop-asset-bundle">Attach linked prop asset ZIP</button><small>ZIP: forge-prop-assets.json maps mdl, mtls, prop_config, ycl, textures and havok to game-relative files under Content/. Use ready-made native files; Forge checks all paths.</small>':''}<div id="content-assets"></div></details><div class="hub-toolbar"><button class="button" id="content-undo">Undo</button><button class="button" id="content-redo">Redo</button><button class="button" id="content-discard">Discard content edits</button><button class="button" id="content-export">Export content ZIP</button><button class="button primary" id="content-package">Save mod package</button></div>`,'custom-content');
  const active=()=>ticket===contentUI.ticket&&hub.view==='custom-content';
  const status=await api('content-status?kind='+encodeURIComponent(kind)+'&donor='+(contentUI.donor?'1':'0'));if(!active())return;
  $('#content-kind').innerHTML=status.kinds.map(r=>`<option value="${r.id}" ${r.id===kind?'selected':''}>${esc(r.title)}</option>`).join('');
  $('#content-kind').onchange=()=>task(()=>showCustomContent($('#content-kind').value));$('#content-action').value=contentUI.action;
  const families=[...new Set([...(status.required||[]),'SDB',...(kind==='move'?['BDATA25']:[]),...(kind==='character'?['Movies','PlayerDefaultRoster','TeamsTable']:kind==='arena'?['Movies']:[])])];
  $('#content-import-family').innerHTML=families.map(f=>`<option>${f}</option>`).join('');
  const refresh=async()=>{if(!active())return;const s=await api('content-status?kind='+kind+'&q='+encodeURIComponent(contentUI.query)+'&offset='+contentUI.offset+'&donor='+(contentUI.donor?'1':'0'));if(active())await paint(s);};
  async function paint(s){
    $('#content-donors').textContent='Donor files: '+(s.donors.map(r=>r.family+' · '+r.name).join(', ')||'none');
    $('#content-discovery').dataset.draftState=s.draft_saved?'saved':'unsaved';
    hub.contentChanged=s.sources.some(r=>r.changed)||s.assets.length>0;
    $('#content-sources').innerHTML=s.sources.map(r=>`<div class="mapping-card"><strong>${esc(r.family)}</strong><span>${esc(r.target)} · ${r.changed?'EDITED':'LOADED'}</span></div>`).join('')+(s.missing?.length?`<p class="project-note">Needed: ${s.missing.map(esc).join(', ')}</p>`:'');
    $('#content-discovery').innerHTML=(s.save_error?'<p class="error-text">Draft could not be saved: '+esc(s.save_error)+'</p>':s.draft_saved?'<p>Draft saved for this game and profile.</p>':'')+Object.entries(s.discovery||{}).map(([f,t])=>`${esc(f)}: ${esc(t)}`).join('<br>');
    $('#content-assets').innerHTML=s.assets.map(a=>`<p>${esc(a.path)} · ${prettyBytes(a.bytes)}</p>`).join('');
    $('#content-undo').disabled=!s.undo;$('#content-redo').disabled=!s.redo;
    const select=$('#content-source'),previous=contentUI.source;
    select.innerHTML=s.templates.map(r=>`<option value="${r.id}">${esc(r.label)} · ${r.id}</option>`).join('');
    if(s.templates.some(r=>r.id===previous))select.value=String(previous);
    contentUI.source=select.value===''?null:Number(select.value);
    $('#content-total').textContent=s.total+' items';$('#content-prev').disabled=contentUI.offset===0;$('#content-next').disabled=contentUI.offset+100>=s.total;
    $('#content-plan').disabled=!!s.missing?.length||contentUI.source===null||kind==='moveset';
    await templateForm(s);
  }
  async function templateForm(s){
    contentInvalidate();if(contentUI.source===null){$('#content-form').innerHTML='<p>Load a source with an existing native template.</p>';return;}
    const source=contentUI.source;let action=$('#content-action').value;
    if(kind==='moveset'){
      $('#content-action').disabled=true;$('#content-form').innerHTML='<p>Export this wrestler’s complete native moveset. Import a one-wrestler JSFB onto the selected destination; its wrestler ID is retained.</p><div class="hub-toolbar"><button class="button" id="moveset-export">Export selected moveset</button><button class="button primary" id="moveset-import">Import onto selected wrestler</button></div><details><summary>Move ID remapping for another game</summary><textarea class="json-editor" id="moveset-remap">{}</textarea></details>';
      bind('moveset-export',()=>hubDownload('content-moveset-export?owner='+contentUI.source,'Moveset_'+contentUI.source+'.jsfb'));
      bind('moveset-import',()=>pickFile('.jsfb',async f=>{await api('content-moveset-import?owner='+contentUI.source+'&remap='+encodeURIComponent($('#moveset-remap').value),await f.arrayBuffer(),true);hub.dirty=false;await refresh();notify('Moveset imported; destination wrestler ID retained.');}));return;
    }
    const info=await api('content-template?kind='+kind+'&id='+source+'&donor='+(contentUI.donor?'1':'0'));if(!active()||source!==contentUI.source)return;
    const row=JSON.parse(info.text),label=s.templates.find(r=>r.id===source)?.label||String(source);
    let attires=null;if(kind==='attire')attires=await api('content-attires?owner='+source+'&donor='+(contentUI.donor?'1':'0'));
    const ids=s.templates.filter(r=>r.id!==source);
    if(kind==='prop'&&action!=='add'){$('#content-action').value='add';contentUI.action='add';action='add';}
    const fields=contentFields[kind]||[];
    $('#content-form').innerHTML=`${kind==='attire'?`<label class="field"><span>Template / existing attire number</span><select id="content-attire">${attires.attires.map(a=>`<option value="${a.attire_id}">Attire ${a.attire_id} · name GUID ${a.name??'none'}</option>`).join('')}</select></label>`:''}${kind==='prop'?`<p class="helper">Native asset IDs and PropsSet placement IDs are independent. Specify a real donor placement from the selected PropsSet, then a free new placement ID.</p><label class="field"><span>Existing donor placement ID</span><select id="content-source-placement">${(s.placements||[]).map(p=>`<option value="${p.id}">${esc(p.label)}</option>`).join('')}</select></label><label class="field"><span>New placement ID</span><input id="content-new-placement" type="number" min="0" value="${s.suggested_placement_id}"></label><label class="field"><input id="content-require-attached" type="checkbox" checked> Require all newly referenced native prop assets to be attached before creating records</label>`:''}${kind==='attire'&&contentUI.donor?'<label class="field"><span>Destination character ID</span><input id="content-destination-id" type="number"></label>':''}${kind==='character'&&contentUI.donor?'<details><summary>Move ID mapping for donor moveset</summary><textarea id="content-moveset-remap" class="json-editor">{}</textarea></details>':''}${action==='add'?`<label class="field"><span>${kind==='attire'?'New attire number':'Unused native ID'}</span><input id="content-new-id" type="number" value="${kind==='attire'?attires.suggested_id??'':s.suggested_id}"></label>`:''}${action!=='remove'?`<label class="field"><span>${kind==='sign'?'Operation label':'Name'}</span><input id="content-name"></label>${kind==='music'?'<label class="field"><span>Artist / superstar name</span><input id="content-artist"></label><label class="field"><span>Existing soundbank cue</span><input id="content-music-cue" type="number" step="any"></label><p class="helper">The cue starts from the template. Importing audio does not create a new soundbank event automatically.</p>':''}${kind==='move'?`<label class="field"><span>Animation node hash (hexadecimal)</span><input id="content-animation-hash" value="${row.anim_node_hash??''}"></label><p class="helper">Reuses the template animation unless you select an authored animation in Create-a-move.</p>`:''}${fields.length?`<details><summary>Asset references (filled where the catalog knows the path)</summary>${fields.map(field=>`<label class="field"><span>${esc(field.replaceAll('_',' '))}</span><input data-content-asset="${field}" value="${esc(info.asset_paths[field]||(kind==='sign'&&field==='path'?row.path:'')||'')}" placeholder="Keep template reference"></label>`).join('')}</details>`:''}${kind==='titantron'?'<details><summary>Assign titantron</summary><label class="field"><span>Mapping</span><select id="content-assign-kind"><option value="character">Character</option><option value="arena">Arena</option></select></label><label class="field"><span>Existing character / arena ID (optional)</span><input id="content-assign-id" type="number"></label></details>':''}${kind==='attire'?'<details><summary>Attire item information</summary><div id="content-attire-linked-fields"></div><details><summary>Advanced native metadata JSON</summary><textarea id="content-attire-info" class="json-editor">{}</textarea></details><button class="button" id="content-attire-records">Open attire record editor</button></details>':''}`:`<label class="field"><span>Replacement for loaded references, if needed</span><select id="content-replacement"><option value="">Select a replacement</option>${ids.map(r=>`<option value="${r.id}">${esc(r.label)} · ${r.id}</option>`).join('')}</select></label><p class="helper">Removal updates verified loaded references. Shared media and animation files remain available for other content.</p>`}`;
    const name=$('#content-name');if(name)name.value=action==='add'?'Custom '+label:label;
    if($('#content-animation-hash'))$('#content-animation-hash').value=row.anim_node_hash===null?'':BigInt(row.anim_node_hash).toString(16);
    if($('#content-artist'))$('#content-artist').value=row.superstar_name||'';
    if($('#content-music-cue'))$('#content-music-cue').value=row.music_cue??'';
    const updateAttire=async()=>{
      if(!attires||!$('#content-attire')?.value)return;
      const number=Number($('#content-attire').value),d=await api('content-attire?owner='+source+'&number='+number+'&donor='+(contentUI.donor?'1':'0'));
      if(!active()||source!==contentUI.source||Number($('#content-attire')?.value)!==number)return;
      const names={unc_2:'Native menu identifier (64-bit)',unc_3:'Native menu byte 3',empty_field4:'Native menu byte 4',new_unk_2:'Native mapping field 2',unk_9:'Native mapping byte 9',unk_10:'Native mapping byte 10',unk11:'Native mapping identifier 11 (64-bit)'};
      $('#content-attire-linked-fields').innerHTML=`<p>Character ${d.owner} · attire ${d.number} · linked default ${d.defaults.attire_id}</p><p>Native metadata is preserved; unidentified fields retain their native labels.</p>${Object.entries(names).map(([field,label])=>{const origin=field.startsWith('unc_')||field==='empty_field4'?'menu':'mapping';const value=d[origin][field];return `<label class="field"><span>${esc(label)}</span><input data-attire-info="${field}" data-attire-origin="${origin}" value="${esc(value??'')}" placeholder="Absent in template"></label>`;}).join('')}`;
      $('#content-attire-info').value='{}';
      const nameInput=$('#content-name');if(nameInput)nameInput.value=action==='add'?'Custom '+(d.name||label+' attire '+number):(d.name||'');
      for(const input of document.querySelectorAll('[data-content-asset]')){const field=input.dataset.contentAsset,v=field==='render_hash'?d.menu[field]:d.mapping[field];input.value=d.asset_paths[field]||'';input.placeholder=v==null?'Absent in template':'Current hash 0x'+BigInt(v).toString(16);}
      $('#content-attire-linked-fields').querySelectorAll('input').forEach(input=>input.addEventListener('input',contentInvalidate));
      contentInvalidate();
    };
    if($('#content-attire')){$('#content-attire').onchange=()=>task(updateAttire);await updateAttire();}
    bind('content-attire-records',async()=>{if(window.forgeOpenTool){await forgeOpenTool('tool-record-charprofiletable');return;}recordUI.family='CharProfileTable';recordUI.lockedFamily='CharProfileTable';await showRecords();});
    $('#content-form').querySelectorAll('input,textarea,select').forEach(el=>el.addEventListener('input',contentInvalidate));
  }
  $('#content-source').onchange=()=>task(async()=>{contentUI.source=Number($('#content-source').value);await refresh();});
  $('#content-action').onchange=()=>task(async()=>{contentUI.action=$('#content-action').value;await refresh();});
  $('#content-search').value=contentUI.query;$('#content-search').oninput=debounce(()=>task(async()=>{contentUI.query=$('#content-search').value;contentUI.offset=0;await refresh();}));
  bind('content-prev',async()=>{contentUI.offset=Math.max(0,contentUI.offset-100);await refresh();});bind('content-next',async()=>{contentUI.offset+=100;await refresh();});
  bind('content-auto',async()=>{await api('content-auto',{kind});await refresh();});
  bind('content-import',()=>pickFile($('#content-import-family').value==='SDB'?'.sdb':'.jsfb',async f=>{const family=$('#content-import-family').value,target=$('#content-source-target').value.trim();if(!target)throw Error('Enter the native target path for this imported file.');await api('content-source?family='+family+'&name='+encodeURIComponent(f.name)+'&target='+encodeURIComponent(target),await f.arrayBuffer(),true);await refresh();}));
  bind('content-game-source',async()=>{const family=$('#content-import-family').value;if(['CAM','SDB'].includes(family))throw Error('Use the current move or string editor, then Load matching game sources, or import the native file.');const sources=await api('workshop-sources?family='+family);$('#content-source-choices').innerHTML=sources.rows.map((r,i)=>`<button class="source-result" data-content-source-choice="${i}"><strong>${esc(r.path)}</strong><span>${esc(r.archive||'Loose file')}</span></button>`).join('')||'<p>No matching source in the current catalog.</p>';$('#content-source-choices').onclick=e=>{const b=e.target.closest('[data-content-source-choice]');if(b)task(async()=>{const selection=sources.rows[Number(b.dataset.contentSourceChoice)];await api('content-game-source',{family,selection});$('#content-source-choices').innerHTML='';await refresh();});};});
  bind('content-donor-import',()=>pickFile($('#content-import-family').value==='SDB'?'.sdb':'.jsfb',async f=>{const family=$('#content-import-family').value;await api('content-donor?family='+family+'&name='+encodeURIComponent(f.name),await f.arrayBuffer(),true);await refresh();}));
  if($('#content-use-donor')){$('#content-use-donor').checked=contentUI.donor;$('#content-use-donor').onchange=()=>task(async()=>{contentUI.donor=$('#content-use-donor').checked;contentUI.source=null;contentUI.offset=0;await refresh();});}
  const request=()=>{
    const b={kind,action:$('#content-action').value,source_id:contentUI.source};if(contentUI.donor)b.source_origin='donor';if($('#content-destination-id'))b.destination_id=Number($('#content-destination-id').value);
    if($('#content-moveset-remap'))b.moveset_remap=JSON.parse($('#content-moveset-remap').value);
    if($('#content-new-id'))b.new_id=Number($('#content-new-id').value);
    if($('#content-name'))b.name=$('#content-name').value;
    if($('#content-animation-hash'))b.animation_hash=$('#content-animation-hash').value;
    if($('#content-artist'))b.artist=$('#content-artist').value;
    if($('#content-music-cue')?.value!=='')if($('#content-music-cue'))b.music_cue=Number($('#content-music-cue').value);
    if($('#content-attire'))b.template_attire=Number($('#content-attire').value);
    if($('#content-source-placement'))b.source_placement_id=Number($('#content-source-placement').value);
    if($('#content-new-placement'))b.new_placement_id=Number($('#content-new-placement').value);
    if($('#content-attire-info')){
      b.attire_info=JSON.parse($('#content-attire-info').value);b.mapping_info={};
      for(const input of document.querySelectorAll('[data-attire-info]')){
        // Decimal strings preserve 64-bit identities. Native schema validation
        // checks width and range on the backend before any record is changed.
        const target=input.dataset.attireOrigin==='menu'?b.attire_info:b.mapping_info;
        target[input.dataset.attireInfo]=input.value.trim()===''?null:input.value.trim();
      }
    }
    if($('#content-replacement')?.value)b.replacement_id=Number($('#content-replacement').value);
    if($('#content-assign-id')?.value){b.assign_id=Number($('#content-assign-id').value);b.assign_kind=$('#content-assign-kind').value;}
    if(kind==='prop'&&$('#content-require-attached'))b.require_attached_assets=$('#content-require-attached').checked;
    b.asset_paths=Object.fromEntries([...document.querySelectorAll('[data-content-asset]')].map(el=>[el.dataset.contentAsset,el.value.trim()]).filter(([k,v])=>v));return b;
  };
  bind('content-plan',async()=>{const body=request(),plan=await api('content-plan',body);contentUI.request=body;contentUI.token=plan.token;$('#content-preview').innerHTML=`<strong>${esc(plan.action)} ${esc(kind)} · ID ${plan.id}</strong>${plan.changes.map(c=>`<p>${esc(c.target)} · ${prettyBytes(c.bytes)}</p>`).join('')}${plan.notes.map(n=>`<p>${esc(n)}</p>`).join('')}`;$('#content-apply').disabled=false;});
  bind('content-apply',async()=>{if(!contentUI.token)throw Error('Review the current form first');await api('content-apply',{...contentUI.request,token:contentUI.token});hub.dirty=false;await refresh();notify('Custom content changes applied to the working package.');});
  for(const k of ['undo','redo'])bind('content-'+k,async()=>{await api('content-'+k,{});await refresh();});
  bind('content-discard',async()=>{if(!confirm('Discard all custom content edits and attached assets?'))return;await api('content-discard',{});hub.contentChanged=false;await refresh();});
  bind('content-export',()=>hubDownload('content-export','Freedom_Custom_Content.zip'));
  bind('content-package',async()=>{await api('content-package',{name:'Custom '+kind+' content'});notify('Native files and attached assets saved as a mod package. Enable it in Mod profiles to bake.');});
  bind('content-asset',()=>pickFile('.bk2,.wem,.bnk,.dds,.tex,.png,.mdl,.mtls,.mcd,.clip,.clips,.jsfb',async f=>{const target=$('#content-asset-target').value.trim();if(!target)throw Error('Enter the asset destination path first');await api('content-asset?target='+encodeURIComponent(target),await f.arrayBuffer(),true);await refresh();}));
  if(kind==='prop')bind('content-prop-asset-bundle',()=>pickFile('.zip',async f=>{const result=await api('content-prop-asset-bundle',await f.arrayBuffer(),true);for(const [field,path] of Object.entries(result.asset_paths)){const input=document.querySelector('[data-content-asset="'+field+'"]');if(input)input.value=path;}contentInvalidate();await refresh();for(const [field,path] of Object.entries(result.asset_paths)){const input=document.querySelector('[data-content-asset="'+field+'"]');if(input)input.value=path;}notify('Verified '+result.assets.length+' linked native prop files. Review and create the linked native records.');}));
  bind('content-import-wizard',showModImportWizard);
  bind('content-cas-registry',showCASRegistry);bind('content-props',()=>showWorkshops('props'));bind('content-names',()=>window.forgeOpenTool?forgeOpenTool('tool-databases',{options:{kind:'sdb'}}):showDatabases({kind:'sdb'}));bind('content-materials',showMaterials);bind('content-models',showModelLab);bind('content-source-libraries',showSourceLibraries);bind('content-reach',async()=>{await closeModal();state.tab='mapping';renderInspector();});
  await paint(status);
  if(status.missing?.length)void task(async()=>{await api('content-auto',{kind});if(active())await refresh();});
}
$('#nav-custom-content').onclick=()=>task(()=>showCustomContent());

$('#create-move').onclick=()=>task(()=>{if(state.detail?.row?.id!==undefined)contentUI.source=state.detail.row.id;return showCustomContent('move');});

async function showModelLab(importedFile=null){
 if(!(await hubDiscard()))return;
 hubModal('Model viewer & import/export','<div class="hub-toolbar"><button class="button" id="model-files">Browse game models</button><button class="button" id="model-materials">Material editor</button></div><p class="project-note">View OBJ, FBX and embedded glTF/GLB meshes, and export the displayed pose as OBJ. Export or import game-ready MDL / MCD binaries unchanged. Native mesh conversion remains unverified.</p><iframe class="forge-frame" id="forge-model-viewer" title="Model viewer" src="props/model.html"></iframe>','models');
 if(importedFile)window.forgePendingModel=importedFile;
 bind('model-files',showAssets);bind('model-materials',showMaterials);
}
window.addEventListener('message',event=>{
 if(event.origin!==location.origin||event.source!==$('#forge-model-viewer')?.contentWindow||event.data?.forge!==true)return;
 if(event.data.type==='model-ready'){if(window.forgePendingModel){event.source.postMessage({forge:true,type:'model-open',file:window.forgePendingModel},location.origin);window.forgePendingModel=null;}return;}
 if(event.data.type==='model-inspect'){
  const file=event.data.file;if(!(file instanceof Blob))return;
  task(async()=>{let text;try{const r=await api('model-inspect?name='+encodeURIComponent(file.name),await file.arrayBuffer(),true);text=file.name+' · '+r.bytes.toLocaleString()+' bytes · magic '+r.magic_ascii+' ('+r.magic_hex+') · SHA-256 '+r.sha256+'. Native mesh conversion remains unavailable.';}catch(e){text=String(e.message||e);}
   event.source?.postMessage({forge:true,type:'model-inspection',text},location.origin);});return;
 }
 if(event.data.type!=='stage-native-model')return;
 const file=event.data.file;if(!(file instanceof Blob))return;
 task(async()=>{const target=prompt('Exact game-relative destination for '+file.name+':');if(!target)return;await api('content-asset?target='+encodeURIComponent(target),await file.arrayBuffer(),true);hub.contentChanged=true;notify('Native model attached to the custom content package. Save it from Add / manage content.');});
});


async function showCASRegistry(){
  if(!(await hubDiscard()))return;
  hubModal('WWE 2K26 CAS asset registry',`<p class="project-note">Complete path-derived CAK inventory. Folder numbers are not verified CAS menu item IDs. Native CAS selectable-item IDs are not verified. You can inspect the original metadata tables without modifying them.</p><div class="hub-toolbar"><label class="field"><span>Category</span><select id="cas-reg-category"><option value="">All categories</option></select></label><label class="field"><span>Search path / folder number</span><input id="cas-reg-query" type="search" placeholder="Tops, 00132, outfit..."></label><button class="button primary" id="cas-reg-download">Export all paths + folder inventory CSV</button><button class="button" id="cas-native-probe">Inspect native CAS table (.jsfb)</button></div><p class="project-note" id="cas-reg-summary"></p><pre id="cas-native-report" class="helper" style="white-space:pre-wrap;max-height:15rem;overflow:auto"></pre><div class="asset-results" id="cas-reg-results"></div><div class="hub-toolbar"><button class="button small" id="cas-reg-prev">Previous</button><span id="cas-reg-pages"></span><button class="button small" id="cas-reg-next">Next</button></div>`,'cas-registry');
  let offset=0;let previous=0;const active=()=>hub.view==='cas-registry';
  async function load(){
    const category=$('#cas-reg-category').value,q=$('#cas-reg-query').value;
    const r=await api('cas-registry?category='+encodeURIComponent(category)+'&q='+encodeURIComponent(q)+'&offset='+offset);
    if(!active())return;
    if(!previous){$('#cas-reg-category').innerHTML='<option value="">All categories</option>'+Object.keys(r.categories).map(x=>`<option value="${esc(x)}">${esc(x)} · ${r.categories[x].toLocaleString()} files</option>`).join('');$('#cas-reg-category').value=category;previous=1;}
    $('#cas-reg-summary').textContent=r.folder_count.toLocaleString()+' indexed CAS folders · '+r.path_count.toLocaleString()+' native paths · '+r.total.toLocaleString()+' matching folders';
    $('#cas-reg-results').innerHTML=r.rows.map(x=>`<div class="mapping-card"><strong>${esc(x.category)} / ${esc(x.folder_id)}</strong><span>${x.asset_count} native files · ${(x.native_model_files||[]).length} model(s) · ${(x.materials||[]).length} material set(s)</span><small>${esc((x.native_model_files||x.materials||[])[0]||'CAS asset folder')}</small></div>`).join('')||'<p>No CAS folders found.</p>';
    $('#cas-reg-pages').textContent=(r.total?offset+1:0)+'–'+Math.min(offset+100,r.total)+' / '+r.total;
    $('#cas-reg-prev').disabled=offset===0;$('#cas-reg-next').disabled=offset+100>=r.total;
  }
  $('#cas-reg-category').onchange=()=>task(async()=>{offset=0;await load();});
  $('#cas-reg-query').oninput=debounce(()=>task(async()=>{offset=0;await load();}));
  bind('cas-reg-prev',async()=>{offset=Math.max(0,offset-100);await load();});
  bind('cas-reg-next',async()=>{offset+=100;await load();});
  bind('cas-reg-download',()=>hubDownload('cas-registry-export','CAS_Path_Registry.zip'));
  bind('cas-native-probe',()=>pickFile('.jsfb',async file=>{const result=await api('cas-native-table-inspect?name='+encodeURIComponent(file.name),await file.arrayBuffer(),true);$('#cas-native-report').textContent=JSON.stringify({file:result.filename,root:result.root,candidate_record_vectors:result.candidate_record_vectors,note:result.note},null,2);notify('Native CAS metadata structure inspected read-only. Unknown fields are not assigned clothing IDs.');}));
  await load();
}
