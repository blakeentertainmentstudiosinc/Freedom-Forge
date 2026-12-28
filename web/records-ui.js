'use strict';
const recordUI={family:null,lockedFamily:null,workshop:null,path:[],index:null,selected:new Set()};
// Workshop views must NEVER wait for CAK discovery/JSFB decoding before opening.
// Status, sources and native workflows are hydrated independently afterward.
let forgeWorkshopRequest=0;
// Tribute's static tool manifest never changes while Forge is running.
// Reuse one in-flight request and one session result across workshop windows.
let forgeNativeToolsRequest=null;
function forgeNativeTools(){
  if(!forgeNativeToolsRequest){
    forgeNativeToolsRequest=api('native-workflows',undefined,false,true)
      .catch(error=>{forgeNativeToolsRequest=null;throw error;});
  }
  return forgeNativeToolsRequest;
}
async function showWorkshops(sectionId=null){
  if(sectionId==='moves'){await closeModal();return;}
  if(sectionId==='files'){await showAssets();return;} // Sidebar opens the browser directly.
  const sections=typeof workshopSections!=='undefined'?workshopSections:[];
  const selected=sections.find(s=>s.id===sectionId);
  if(sectionId&&!selected)throw Error('Unknown workshop category');
  if(!(await hubDiscard()))return;
  const ticket=++forgeWorkshopRequest;
  const workshopName=selected?.title||'Workshop directory';
  hub.workshopSection=selected?.id||null;
  window.forgeActiveWorkshopLabel=workshopName;
  const done=window.forgeActivity?.begin(`Opening ${workshopName} workshop`)||(()=>{});
  // The navigation schema includes genuine editor titles. Those are enough
  // to open a useful menu before any game archive is available.
  const editors=selected?.editors||[];
  const wanted=new Set(selected?.families||[]);
  const tools=(selected?.tools||['preview','textures','files','cak','hash'])
    .filter(t=>!(sectionId==='props'&&t==='props')&&t!=='clips'&&t!=='databases');
  const labels={universe:'Universe mode',moves:'Move settings',definitions:'Animation definitions',
    clips:'Create a move',preview:'Animation preview',props:'3D Props Viewer & Placer',textures:'Texture lab',
    files:'Browse game files',databases:'Asset databases',cak:'CAK archives',hash:'Hash calculator'};
  const loadingIcon='<span class="activity-spinner workshop-entry-spinner" aria-hidden="true"></span>';
  const sourceButtons=editors.map(w=>`<button class="source-result workshop-source-pending" data-family="${esc(w.family)}" data-workshop="${esc((w.title+' '+w.family).toLowerCase())}" aria-busy="true">${loadingIcon}<strong>${esc(w.title)}</strong><span>Checking game sources…</span></button>`).join('');
  const customKind=({characters:'character',moves:'move',arenas:'arena',presentation:'titantron',belts:'belt',teams:'team'})[sectionId];
  const actions=`<div class="workshop-command-bar hub-toolbar" id="workshop-actions" aria-label="Workshop actions">${customKind?`<button class="button primary" data-content-kind="${customKind}">Add / manage ${esc(selected.title.toLowerCase())}</button>`:''}${tools.map(t=>`<button class="button" data-workshop-tool="${esc(t)}">${esc(labels[t]||t)}</button>`).join('')}<span id="workshop-native-actions"></span></div>`;
  const filter=`<label class="field workshop-filter"><span>Find ${esc(selected?.title||'a workshop editor')}</span><input class="source-search" type="search" id="workshop-search" placeholder="Search ${esc(selected?.title||'editors')}…"></label>`;
  const sourceList=`<div class="tool-grid workshop-source-grid" id="workshop-source-grid">${sourceButtons}</div>`;
  const propKinds=[
    ['PROP25','Prop sets & placements','Create or clone native placements in PropsSet_*.jsfb'],
    ['Props_Config','Prop configurations','Edit prop states, effects and native configuration records'],
    ['PropsPos','Prop positions','Edit arena prop placement data'],
    ['PropAssetMap','Prop asset links','Edit mapping records between props and asset IDs']
  ];
  const propDataNavigator=`<section class="mapping-card"><strong>Native prop placement &amp; asset links</strong><p class="project-note">Each option opens its own game-backed JSFB editor. Clone an existing compatible record to add a prop entry; edit numeric IDs and references explicitly, then export a verified JSFB. Linked files are not automatically rewritten.</p><div class="hub-toolbar">${propKinds.map(([family,title,description])=>`<button class="button small" data-prop-family="${family}" title="${esc(description)}">${esc(title)}</button>`).join('')}</div></section>`;
  // The generated ring/table/ladder geometry is a scene-planning sketch, not
  // the original WWE prop model. Never replace the actual native prop editor
  // with that sketch. Preserve model/animation viewer modules separately.
  const propsScene=`<section class="props-inline-workspace"><div class="hub-toolbar"><strong>Prop tools</strong><button class="button primary" id="prop-view-sketch">Open original 3D Props Viewer & Placer</button><button class="button" id="prop-view-native">Open 3D model viewer</button></div><p class="project-note">Third-party prop editor: created by Tribute modder Robert and originally hosted at <a href="https://propseteditor.com/" target="_blank" rel="noopener noreferrer">propseteditor.com</a>. Forge provides a locally integrated copy. Its arena meshes, prop geometry, snapping and physics are Robert's work. Native PropsSet files can be loaded and saved through the game-file bridge. The separate model inspector supports other geometry formats; native MDL/MCD rebuilding is still unverified.</p></section>`;
  const inner=editors.length?`${filter}${sourceList}`:'<p class="helper">Choose a workshop action above.</p>';
  const introduction=`<p class="review-intro">${esc(selected?.description||'Choose a workshop in the sidebar.')}</p>`;
  const content=sectionId==='props'
    ?`${actions}${introduction}${propDataNavigator}<div class="forge-props-layout"><section class="forge-props-sources"><h3>Prop files</h3>${inner}</section>${propsScene}</div>`
    :`${actions}${introduction}${inner}`;
  hubModal(selected?selected.title+' workshop':'Workshops',content,'tools');
  if(typeof markWorkshopNav==='function')markWorkshopNav('tools');
  done(); // The workshop is open, regardless of source readiness.
  window.forgeActiveWorkshopLabel=null;
  const active=()=>ticket===forgeWorkshopRequest&&hub.view==='tools'&&hub.workshopSection===(selected?.id||null)&&!$('#modal').hidden;
  if($('#workshop-search'))$('#workshop-search').oninput=e=>{const q=e.target.value.trim().toLowerCase();document.querySelectorAll('#workshop-source-grid [data-workshop]').forEach(el=>el.hidden=!el.dataset.workshop.includes(q));};
  if(sectionId==='props'){
    bind('prop-view-native',()=>window.forgeOpenTool?forgeOpenTool('tool-models'):showModelLab());
    bind('prop-view-sketch',()=>window.forgeOpenTool?forgeOpenTool('tool-props'):showPropDesigner());
  }
  const openFamily=async family=>{
    const tile=Array.from(document.querySelectorAll('#workshop-source-grid [data-family]')).find(el=>el.dataset.family===family);
    if(tile){tile.classList.add('workshop-source-pending');tile.setAttribute('aria-busy','true');if(!tile.querySelector('.workshop-entry-spinner'))tile.insertAdjacentHTML('afterbegin',loadingIcon);}
    try{
      const current=await api('data');
      if(current.workspace?.changed&&current.workspace.family!==family&&!(await confirmDataReplacement()))return;
      const w=(window.forgeWorkshopRows||[]).find(r=>r.family===family)||editors.find(r=>r.family===family)||{family,title:family};
      recordUI.family=family;recordUI.lockedFamily=family;recordUI.workshop=w;
      window.forgeRecordWorkshopLabel=w.title||family;
      recordUI.path=[];recordUI.index=null;recordUI.selected.clear();await showRecords();
    }finally{if(tile?.isConnected){tile.classList.remove('workshop-source-pending');tile.removeAttribute('aria-busy');tile.querySelector('.workshop-entry-spinner')?.remove();}}
  };
  // Delegation survives background updates and never blocks the menu.
  const grid=$('#workshop-source-grid');if(grid)grid.onclick=e=>{const el=e.target.closest('[data-family]');if(el)task(()=>openFamily(el.dataset.family));};
  if(sectionId==='props'){
    const propLinks=$('#modal-body .mapping-card');
    if(propLinks)propLinks.addEventListener('click',e=>{
      const b=e.target.closest('[data-prop-family]');
      if(b)task(()=>openFamily(b.dataset.propFamily));
    });
  }
  const actionsNode=$('#workshop-actions');if(actionsNode)actionsNode.onclick=e=>{
    const content=e.target.closest('[data-content-kind]');if(content)task(()=>showCustomContent(content.dataset.contentKind));
    const tool=e.target.closest('[data-workshop-tool]');
    const native=e.target.closest('[data-native-id]');
    if(tool)task(async()=>{tool.setAttribute('aria-busy','true');tool.insertAdjacentHTML('afterbegin',loadingIcon);try{await openWorkshopTool(tool.dataset.workshopTool);}finally{tool.removeAttribute('aria-busy');tool.querySelector('.workshop-entry-spinner')?.remove();}});
    if(native)task(async()=>{const m=(window.forgeWorkshopNative||[]).find(x=>x.id===native.dataset.nativeId);if(!m)return;
      if(m.kind==='universe')await showUniverse();
      else if(m.kind==='records')await openFamily(m.family);
      else if(m.kind==='moves')await closeModal();
      else if(m.kind==='database')await showDatabases({kind:m.id==='SDBUpdate'?'sdb':null});
      else if(m.kind==='hash')await showHashes();});
  };
  const fillSources=async(retry=0)=>{
    try{
      const rows=await api('workshops'+(sectionId?'?section='+encodeURIComponent(sectionId):''),undefined,false,true);
      if(!active())return;
      window.forgeWorkshopRows=rows;
      const byFamily=new Map(rows.map(r=>[r.family,r]));
      for(const tile of document.querySelectorAll('#workshop-source-grid [data-family]')){
        const r=byFamily.get(tile.dataset.family);
        const title=r?.title||editors.find(w=>w.family===tile.dataset.family)?.title||tile.dataset.family;
        const pending=!!(r?.pending&&!r.sources?.length);
        const count=r?.sources?.length||0;
        tile.setAttribute('aria-busy',String(pending));
        tile.classList.toggle('workshop-source-pending',pending);
        tile.dataset.workshop=(title+' '+tile.dataset.family).toLowerCase();
        tile.innerHTML=`${pending?loadingIcon:''}<strong>${esc(title)}</strong><span>${count?'Game sources: '+count:pending?'Looking for source in game archives…':'No installed source found · browse or import a native file'}</span>`;
        const q=$('#workshop-search')?.value.trim().toLowerCase()||'';
        tile.hidden=!!q&&!tile.dataset.workshop.includes(q);
      }
      if(rows.some(r=>r.pending)&&retry<30){setTimeout(()=>{if(active())fillSources(retry+1);},1800);}
    }catch(err){if(!active())return;
      for(const el of document.querySelectorAll('#workshop-source-grid [data-family]')){
        el.classList.remove('workshop-source-pending');el.removeAttribute('aria-busy');
        el.querySelector('.workshop-entry-spinner')?.remove();
        const msg=el.querySelector('span:last-child');if(msg)msg.textContent='Source lookup unavailable · click to open or import a file';
      }
    }
  };
  const fillNative=async()=>{
    try{
      const all=await forgeNativeTools();if(!active())return;
      const represented=new Set(editors.map(x=>x.family));
      const native=[...new Map(all.filter(m=>m.kind!=='not-implemented'&&
        (!selected||selected.modules.includes(m.id)||wanted.has(m.family))&&
        (m.kind!=='records'||wanted.has(m.family))&&
        !(m.kind==='records'&&represented.has(m.family))&&
        !(m.kind==='database'&&tools.includes('databases'))&&
        !(m.kind==='hash'&&tools.includes('hash'))&&
        !(m.kind==='universe'&&tools.includes('universe'))
      ).map(m=>[m.kind==='records'?'records:'+m.family:m.kind+':'+m.id,m])).values()];
      window.forgeWorkshopNative=native;
      const target=$('#workshop-native-actions');if(target)target.innerHTML=native.map(m=>`<button class="button" data-native-id="${esc(m.id)}" title="${esc(m.target||m.title)}">${esc(m.title)}</button>`).join('');
    }catch(err){/* Native action discovery is optional; core menu stays open. */}
  };
  // Fire independently; neither request blocks the visible workshop.
  void fillSources();void fillNative();
}
// Native image conversion: all decoding happens in the Forge process.
async function nativeBinary(path,data){const response=await fetch('api/'+path,{method:'POST',body:data});if(!response.ok){const j=await response.json();throw Error(j.error||'File conversion failed')}return response.blob()}
async function showTextureLab(){
  if(!(await hubDiscard()))return;
  hubModal('Native Texture Lab',`<p class="review-intro">Open DDS, PNG, or JPEG textures. JPEG files are converted to PNG in memory; the original file is never changed.</p><div class="hub-toolbar"><button class="button primary" id="texture-load">Open DDS / PNG / JPG</button><button class="button" id="texture-materials">Material editor</button><button class="button" id="texture-save-png" hidden>Save PNG copy</button><button class="button" id="texture-convert" disabled>Convert and save</button></div><div id="texture-info" class="project-note">DDS textures convert to PNG. PNG and JPEG sources can be converted to uncompressed BGRA DDS. PNG source files are recommended when transparency matters.</div><div id="texture-preview"></div>`,'textures');
  bind('texture-materials',showMaterials);
  let working=null,derivedPng=null;
  const jpegToPng=async(file)=>{
    const picture=await createImageBitmap(file);
    try{
      if(picture.width>4096||picture.height>4096)throw Error('Textures must be 4096px or smaller');
      const canvas=document.createElement('canvas');canvas.width=picture.width;canvas.height=picture.height;
      canvas.getContext('2d').drawImage(picture,0,0);
      const blob=await new Promise((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(Error('Unable to convert JPEG to PNG')),'image/png'));
      return new File([blob],file.name.replace(/\.jpe?g$/i,'.png'),{type:'image/png'});
    }finally{picture.close?.();}
  };
  bind('texture-load',()=>pickFile('.dds,.png,.jpg,.jpeg',async f=>{
    const jpeg=/\.jpe?g$/i.test(f.name);working=jpeg?await jpegToPng(f):f;
    derivedPng=jpeg?working:null;
    const result=await api('texture-info?name='+encodeURIComponent(working.name),await working.arrayBuffer(),true);
    const note=jpeg?'<p class="project-note">JPEG source converted to PNG for editing. JPEG cannot store transparency; start with a PNG if an alpha channel is needed.</p>':'';
    $('#texture-info').innerHTML=`<div class="mapping-card"><strong>${esc(f.name)}</strong><span>${esc(result.width)} × ${esc(result.height)} · ${esc(result.format)} · ${prettyBytes(result.bytes)}</span></div>${note}<p class="project-note">${esc(result.note)}</p>`;
    $('#texture-convert').disabled=!result.convertible;
    $('#texture-save-png').hidden=!jpeg;
    $('#texture-preview').innerHTML='';
    if(working.name.toLowerCase().endsWith('.png')){
      const url=URL.createObjectURL(working);const im=document.createElement('img');im.src=url;im.alt='Selected texture preview';im.style.maxWidth='100%';im.style.maxHeight='300px';im.onload=()=>URL.revokeObjectURL(url);$('#texture-preview').append(im);
    }
  }));
  bind('texture-save-png',()=>{if(derivedPng)blobDownload(derivedPng,derivedPng.name)});
  bind('texture-convert',async()=>{
    if(!working)return;
    const blob=await nativeBinary('texture-convert?name='+encodeURIComponent(working.name),await working.arrayBuffer());
    blobDownload(blob,working.name.replace(/\.(png|dds)$/i,'')+(working.name.toLowerCase().endsWith('.png')?'.dds':'.png'));
    notify('Texture converted natively; original unchanged.');
  });
}
// Archive inspection shares the Game File Library's workspace.
const forgeArchiveExplorerMarkup = `<p class="review-intro">Browse individual WWE 2K26 CAK archives as folders. Browse Game Files combines all CAKs and loose files; this explorer provides archive-specific headers, compression details and extraction tools.</p>
    <div class="forge-explorer-toolbar"><input id="cak-search" type="search" class="source-search" placeholder="Find an archive…" aria-label="Search game archives"><button class="button" id="cak-refresh">Refresh archives</button><button class="button" id="cak-export-inventory">Export inventory</button><button class="button" id="cak-inject-zip" disabled>Inject assets from ZIP</button><button class="button" id="cak-restore-original" disabled>Restore original CAK</button></div><p class="project-note" id="cak-inject-report">Choose a CAK to inject assets. Forge verifies the rebuilt archive, backs up the installed original, then activates the rebuilt CAK at the original game path. WWE 2K26 must be closed.</p>
    <div class="forge-explorer-toolbar"><input id="cak-entry-search" class="source-search" type="search" placeholder="Search within selected archive…" aria-label="Search files in this CAK"><button class="button small" id="cak-browser-reset">Archive root</button></div>
    <div id="cak-browser-breadcrumb" class="forge-explorer-breadcrumb" aria-label="Archive file path"><span>Select an archive</span></div>
    <div class="forge-file-explorer forge-cak-explorer">
      <section class="forge-folder-pane" aria-label="Archive and folders"><h3>Archives</h3><div class="project-note" id="cak-status">Finding installed CAKs…</div><div id="cak-files" class="forge-explorer-folders"></div><h3>Folders</h3><div id="cak-folders" class="forge-explorer-folders"><p class="project-note">Choose an archive first.</p></div></section>
      <section class="forge-explorer-list" aria-label="Archive files"><h3>Files</h3><div id="cak-entry-list"><p class="project-note">Choose an archive to see its files.</p></div><div class="hub-toolbar"><button class="button small" id="cak-page-prev">← Previous</button><span id="cak-page-counter"></span><button class="button small" id="cak-page-next">Next →</button></div></section>
      <section class="forge-explorer-details" aria-label="Selected archive file details"><h3>Details</h3><div id="cak-inspection" class="project-note">Select a CAK or a file to inspect it.</div><div id="cak-clip-detail" class="project-note"></div></section>
    </div>
    <details class="forge-cak-advanced"><summary>Archive maintenance and global CAK index</summary><div class="hub-toolbar"><button class="button primary" id="cak-index-all">Rebuild CAK index</button><button class="button" id="cak-index-refresh">Refresh index</button><button class="button" id="workshop-cache-retry">Refresh core sources</button><button class="button" id="cak-build-mod">Build separate mod CAK from ZIP</button></div>
      <input type="search" class="source-search" id="cak-global-query" placeholder="Search files across all CAKs…" aria-label="Search the global CAK file catalog">
      <p class="project-note" id="cak-global-status">Global CAK index is read-only.</p><div class="project-note" id="workshop-cache-status"></div><div id="cak-global-results" class="asset-results" style="max-height:240px;overflow-y:auto"></div>
      <div class="hub-toolbar"><button class="button small" id="cak-global-prev">← Previous</button><span id="cak-global-page"></span><button class="button small" id="cak-global-next">Next →</button></div>
    </details>
    <p class="project-note">Original game CAKs remain read-only. Injected copies are rebuilt to a separate export and verified by the native reader. Oodle-compressed entries are preserved without decompressing; extracting them requires the game codec on Windows. In-game CAK load order is not yet verified.</p>`;
async function showCakInspector(){
  if(!(await hubDiscard()))return;
  // Keep advanced CAK recovery reachable from Mod Profiles, while the Game
  // Files tab remains a single, direct folder browser.
  hubModal('CAK backups and restoration',
    `<details id="forge-cak-tools" class="forge-cak-inline" open><summary>Archive maintenance</summary><div class="forge-cak-inline-body">${forgeArchiveExplorerMarkup}</div></details>`,
    'cak-inspector');
  await initializeCakExplorer();
}
async function initializeCakExplorer(){
  const expander=$('#forge-cak-tools');
  if(!expander||expander.dataset.ready==='true')return;
  expander.dataset.ready='true';

  let activePath='',activeFolder='',entryQuery='',entryOffset=0,globalQuery='',globalOffset=0,globalTimer=null;
  const inspectMotion=async(path,id)=>{
    $('#cak-clip-detail').innerHTML='<p class="project-note">Reading original motion asset from the game CAK…</p>';
    const d=await api('cak-motion-info?path='+encodeURIComponent(path)+'&id='+id);
    if(!$('#cak-clip-detail'))return;
    $('#cak-clip-detail').innerHTML=`<div class="section-caption"><strong>${esc(d.displayName)}</strong><span>${esc(d.kind)}</span></div><p class="project-note">${esc(d.note)}. Open Animation Preview to play the selected native motion.</p>${d.rows?d.rows.map(r=>`<div class="mapping-card"><span>Clip #${r.index} · ${esc(r.clip_id)} · ${prettyBytes(r.bytes)}</span><button class="button small" data-embedded-member="${r.index}">Export embedded clip</button></div>`).join(''):`<div class="mapping-card">Clip ID: ${esc(d.clip_id)} · Sample field ${d.sampling_value}</div>`}`;
    $('#cak-clip-detail').querySelectorAll('[data-embedded-member]').forEach(b=>b.onclick=()=>{const member=Number(b.dataset.embeddedMember),r=d.rows[member];hubDownload('cak-motion-extract?path='+encodeURIComponent(path)+'&id='+id+'&member='+member,'Clip_'+member+'_'+r.clip_id+'.clip')});
  };
  const searchGlobal=async()=>{
    if(!$('#cak-global-results'))return;
    const result=await api('cak-index-search?q='+encodeURIComponent(globalQuery)+'&offset='+globalOffset);
    if(!$('#cak-global-results'))return;
    const st=result.status;
    const activity=await api('activity-status');
    if(!$('#cak-global-results'))return;
    const cache=activity.prefetch;
    const original=activity.extracted_asset_cache||{};
    $('#workshop-cache-status').innerHTML=`<strong>Core source discovery · ${esc(cache.phase)}</strong> · ${cache.completed}/${cache.total} checked · Verified source-cache hits: ${original.hits||0} · New extracts saved: ${original.saved||0} · Corrupt entries refreshed: ${original.invalidated||0} · ${cache.failed||0} unavailable${cache.current?`<div>${esc(cache.current)}</div>`:''}${(cache.errors||[]).map(e=>`<div>${esc(e.path)} (${esc(e.archive||'')}) — ${esc(e.error)}</div>`).join('')}`;
    $('#workshop-cache-retry').disabled=st.phase!=='ready'||cache.phase==='running';
    $('#cak-global-status').textContent=`${st.phase}: ${st.indexed}/${st.archives} CAKs checked · ${st.files} indexed entries · ${result.total} matches · ${st.cached||0} reused from cache · ${st.errors.length} archive errors`;
    $('#cak-global-page').textContent=`${result.total?globalOffset+1:0}–${Math.min(result.total,globalOffset+100)} / ${result.total}`;
    $('#cak-global-prev').disabled=!globalOffset;$('#cak-global-next').disabled=globalOffset+100>=result.total;
    clearTimeout(globalTimer);if(st.phase==='running'||cache.phase==='running')globalTimer=setTimeout(()=>{if(hub.view==='assets'&&$('#forge-cak-tools')?.open&&!$('#modal').hidden)task(searchGlobal)},1600);
    $('#cak-global-results').innerHTML=result.rows.map(r=>`<div class="source-result"><strong>${esc(r.path)}</strong><span>${esc(r.archive)} · ${prettyBytes(r.bytes)} · ${esc(r.type)} ${r.compressed?' · Oodle':''}</span><button class="button small" data-game-extract="${esc(r.archive)}" data-entry-id="${r.id}" ${r.extractable?'':'disabled'}>Export</button>${/\.clips?$/i.test(r.path)?`<button class="button small" data-global-clip="${esc(r.archive)}" data-entry-id="${r.id}" ${r.extractable?'':'disabled'}>Inspect clip</button>`:''}</div>`).join('')||'<p class="project-note">No indexed game-file matches. Use Index all game CAKs first.</p>';
    $('#cak-global-results').onclick=e=>{const m=e.target.closest('[data-global-clip]');if(m){task(()=>inspectMotion(m.dataset.globalClip,Number(m.dataset.entryId)));return;}const b=e.target.closest('[data-game-extract]');if(b)hubDownload('cak-entry-download?path='+encodeURIComponent(b.dataset.gameExtract)+'&id='+encodeURIComponent(b.dataset.entryId),'CAK_'+b.dataset.entryId+'.bin')};
  };
  const breadcrumb=()=>{
    const el=$('#cak-browser-breadcrumb');if(!el)return;
    const parts=activeFolder.split('/').filter(Boolean);
    el.innerHTML=`<button class="button small" data-cak-folder="">${esc(activePath||'Archives')}</button>`+
      parts.map((part,i)=>`<span>›</span><button class="button small" data-cak-folder="${esc(parts.slice(0,i+1).join('/'))}">${esc(part)}</button>`).join('');
  };
  const loadEntries=async()=>{
    if(!activePath||!$('#cak-entry-list'))return;
    const archive=activePath,folder=activeFolder;
    const data=await api('cak-browser?path='+encodeURIComponent(archive)+'&folder='+encodeURIComponent(folder)+'&q='+encodeURIComponent(entryQuery)+'&offset='+entryOffset);
    if(!$('#cak-entry-list')||activePath!==archive||activeFolder!==folder)return;
    breadcrumb();
    $('#cak-page-counter').textContent=`${data.total?entryOffset+1:0}–${Math.min(data.total,entryOffset+100)} of ${data.total}`;
    $('#cak-page-prev').disabled=!entryOffset;
    $('#cak-page-next').disabled=entryOffset+100>=data.total;
    const ancestors=activeFolder.split('/').filter(Boolean);
    const parent=ancestors.slice(0,-1).join('/');
    $('#cak-folders').innerHTML=(activeFolder?`<button class="forge-folder-entry button small" data-cak-folder="${esc(parent)}">↰ Parent folder</button>`:'')+
      data.folders.map(f=>`<button class="forge-folder-entry button small" data-cak-folder="${esc(f.path)}"><span>📁 ${esc(f.name)}</span><span>${f.count}</span></button>`).join('')+
      ((!activeFolder&&!data.folders.length)||activeFolder&&!data.folders.length?'<p class="project-note">No subfolders</p>':'');
    $('#cak-entry-list').innerHTML=data.rows.map((f,i)=>`<button class="source-result" data-cak-selection="${i}"><span class="forge-file-icon">${/\.clips?$/i.test(f.name)?'▷':/\.jsfb$/i.test(f.name)?'◇':'▣'}</span><span class="forge-file-title"><strong>${esc(f.name.split('/').at(-1))}</strong><span>${esc(f.type)} · ${prettyBytes(f.expandedSize)} · ${f.compressed?'Oodle-compressed':'Uncompressed'}</span></span></button>`).join('')||'<p class="project-note">No matching files in this folder.</p>';
    $('#cak-entry-list').onclick=e=>{
      const button=e.target.closest('[data-cak-selection]');if(!button)return;
      const entry=data.rows[Number(button.dataset.cakSelection)];if(!entry)return;
      $('#cak-entry-list').querySelectorAll('.source-result').forEach(el=>el.classList.toggle('selected',el===button));
      $('#cak-clip-detail').innerHTML='';
      $('#cak-inspection').innerHTML=`<div class="section-caption"><strong>${esc(entry.name.split('/').at(-1))}</strong></div><p class="project-note">${esc(entry.name)}<br>Entry #${entry.id} · ${prettyBytes(entry.expandedSize)} · ${esc(entry.type)}<br>${entry.compressed?'Oodle-compressed':'Uncompressed'} · ${entry.protected?'Protected':'Plain'} · ${esc(entry.hash||'')}</p><div class="hub-toolbar"><button class="button primary" id="cak-selected-export" ${entry.extractable?'':'disabled'}>Export asset</button><button class="button" id="cak-selected-inject" ${entry.extractable?'':'disabled'}>Inject replacement into game CAK…</button>${/\.clips?$/i.test(entry.name)?`<button class="button" id="cak-selected-motion" ${entry.extractable?'':'disabled'}>Inspect clips</button>`:''}</div>`;
      bind('cak-selected-export',()=>hubDownload('cak-entry-download?path='+encodeURIComponent(archive)+'&id='+entry.id,entry.name.split('/').at(-1)));
      bind('cak-selected-inject',()=>pickFile('*',async f=>{
        if(!confirm('Install a rebuilt version of '+archive+' with entry #'+entry.id+' ('+entry.name+') replaced by '+f.name+'? Forge will back up the existing CAK before activating the replacement. Close WWE 2K26 first.'))return;
        const r=await api('cak-inject-entry?path='+encodeURIComponent(archive)+'&id='+entry.id,await f.arrayBuffer(),true);
        $('#cak-inject-report').textContent='Live CAK installed: '+r.path+' · '+r.replaced+' replaced, '+r.added+' added. Original asset backup: '+r.backupPath+'. Game load not yet tested.';
        notify('CAK installed with original member-only backups.');
        await selectArchive(archive);
      }));
      bind('cak-selected-motion',()=>task(()=>inspectMotion(archive,entry.id)));
    };
  };
  const selectArchive=async path=>{
    activePath=path;activeFolder='';entryOffset=0;entryQuery='';
    $('#cak-inject-zip').disabled=false;
    $('#cak-restore-original').disabled=true;
    $('#cak-entry-search').value='';$('#cak-clip-detail').innerHTML='';
    $('#cak-inspection').innerHTML='<p class="project-note">Opening CAK directory…</p>';
    const [d,backup]=await Promise.all([api('cak-catalog?path='+encodeURIComponent(path)),api('cak-backup-status?path='+encodeURIComponent(path))]);
    if(!$('#cak-inspection')||activePath!==path)return;
    $('#cak-restore-original').disabled=!backup.hasBackup;
    $('#cak-inspection').innerHTML=`<div class="section-caption"><strong>${esc(path)}</strong></div><p class="project-note">${d.fileCount} entries · ${d.folderCount} folders · ${d.resolvedNames} named paths · ${d.extractableCount} extractable</p><button class="button small" id="cak-detail-probe">Export archive header report</button>`;
    bind('cak-detail-probe',()=>hubDownload('cak-probe-export?path='+encodeURIComponent(path),'Forge_CAK_Probe.json'));
    $('#cak-files').querySelectorAll('[data-cak-path]').forEach(el=>el.classList.toggle('current',el.dataset.cakPath===path));
    await loadEntries();
  };
  const reloadArchives=async()=>{
    if(!$('#cak-files'))return;
    const q=$('#cak-search').value;const r=await api('cak-archives?q='+encodeURIComponent(q));
    if(!$('#cak-files'))return;
    $('#cak-status').textContent=`${r.total} game archives detected. Select one to decode its directory.`;
    $('#cak-files').innerHTML=r.rows.map(f=>`<button class="source-result" data-cak-path="${esc(f.path)}"><strong>${esc(f.path)}</strong><span>${prettyBytes(f.bytes)}</span></button>`).join('')||'<p class="project-note">Connect a WWE 2K26 game folder in Game Assets and scan for CAKs.</p>';
    $('#cak-files').onclick=e=>{const b=e.target.closest('[data-cak-path]');if(b)task(()=>selectArchive(b.dataset.cakPath))};
  };
  $('#cak-search').oninput=debounce(()=>task(reloadArchives));
  $('#cak-global-query').oninput=debounce(()=>task(async()=>{globalQuery=$('#cak-global-query').value;globalOffset=0;await searchGlobal()}));
  $('#cak-entry-search').oninput=debounce(()=>task(async()=>{entryQuery=$('#cak-entry-search').value;entryOffset=0;await loadEntries()}));
  const chooseFolder=e=>{const el=e.target.closest('[data-cak-folder]');if(!el||!activePath)return;
    activeFolder=el.dataset.cakFolder;entryOffset=0;task(loadEntries);};
  $('#cak-folders').onclick=chooseFolder;$('#cak-browser-breadcrumb').onclick=chooseFolder;
  bind('cak-browser-reset',()=>{if(!activePath)return;activeFolder='';entryOffset=0;entryQuery='';$('#cak-entry-search').value='';task(loadEntries)});

  bind('cak-page-prev',()=>task(async()=>{entryOffset=Math.max(0,entryOffset-100);await loadEntries()}));
  bind('cak-page-next',()=>task(async()=>{entryOffset+=100;await loadEntries()}));
  bind('cak-inject-zip',()=>pickFile('.zip',async f=>{
    if(!activePath)throw Error('Choose an archive first.');
    const archive=activePath;
    if(!confirm('Install a rebuilt '+archive+' from '+f.name+'? Matching paths will be replaced, new paths added, and the original affected assets backed up before the rebuilt CAK becomes live. Close WWE 2K26 first.'))return;
    const r=await api('cak-inject-zip?path='+encodeURIComponent(archive)+'&name='+encodeURIComponent(f.name),await f.arrayBuffer(),true);
    $('#cak-inject-report').textContent='Live CAK installed: '+r.path+' · '+r.replaced+' replaced, '+r.added+' added. Original asset backup: '+r.backupPath+'. Game load not yet tested.';
    notify('CAK installed with original member-only backups.');
    await selectArchive(archive);
  }));
  bind('cak-restore-original',()=>task(async()=>{
    if(!activePath)return;
    const archive=activePath;
    if(!confirm('Restore the first backed-up original of '+archive+'? This replaces the currently installed CAK. Only the currently changed member files will be backed up before restoration. Close WWE 2K26 first.'))return;
    const r=await api('cak-restore-original?path='+encodeURIComponent(archive),'RESTORE',true);
    $('#cak-inject-report').textContent='Original CAK restored: '+r.path+'. Backup retained at: '+r.backupPath+'.';
    notify('Original CAK assets restored. Previous changed assets backed up.');
    await selectArchive(archive);
  }));
  bind('cak-build-mod',()=>pickFile('.zip',async f=>{const blob=await nativeBinary('cak-bake-zip?name='+encodeURIComponent(f.name),await f.arrayBuffer());blobDownload(blob,'Freedom_Mod.cak');notify('Mod CAK baked and installed into your game mods folder.')}));
  bind('workshop-cache-retry',()=>task(async()=>{await api('workshop-cache-retry',{});await searchGlobal()}));
  bind('cak-index-all',()=>task(async()=>{await api('cak-index-start?force=1');globalOffset=0;await searchGlobal()}));
  bind('cak-global-prev',()=>task(async()=>{globalOffset=Math.max(0,globalOffset-100);await searchGlobal()}));
  bind('cak-global-next',()=>task(async()=>{globalOffset+=100;await searchGlobal()}));
  bind('cak-index-refresh',()=>task(searchGlobal));
  bind('cak-refresh',()=>task(reloadArchives));
  bind('cak-export-inventory',()=>hubDownload('cak-inventory-export?q='+encodeURIComponent($('#cak-search').value),'Forge_CAK_Inventory.json'));
  await reloadArchives();await searchGlobal();
}

async function showTools(){return showWorkshops()}
async function showGameData(){recordUI.family=null;recordUI.lockedFamily=null;recordUI.workshop=null;hub.workshopSection=null;window.forgeRecordWorkshopLabel=null;return showRecords()}
let recordSourcePoll=null,recordSourceGeneration=0;
async function showRecords(){
  clearTimeout(recordSourcePoll);const generation=++recordSourceGeneration;
  if(!(await hubDiscard()))return;let s=await api('data'),w=s.workspace;
  // Constrain the picker to the selected workshop's own families.
  const section=typeof workshopSections!=='undefined' ? workshopSections.find(x=>x.id===hub.workshopSection) : null;
  const families=recordUI.lockedFamily ? [recordUI.lockedFamily]
    : section?.families?.length ? section.families.filter(f=>s.families.includes(f))
    : w?.family ? [w.family] : s.families;
  if(!families.includes(recordUI.family))recordUI.family=families[0]||s.families[0];
  const sources=await api('workshop-sources?family='+encodeURIComponent(recordUI.family));
  if(generation!==recordSourceGeneration)return;
  // Several game CAKs may contain the same native JSFB. Previously Forge only
  // auto-opened a family when exactly one source was found, making most
  // workshops appear empty even after the game archive catalog was ready.
  // A PropsSet or per-prop config is a deliberate scene choice, never a random
  // default from dozens of unrelated props.
  let autoLoadWarning='';
  if(w?.family!==recordUI.family&&sources.rows.length&&!sources.pending&&
       !['PROP25','Props_Config'].includes(recordUI.family)){
    if(w?.changed&&!(await confirmDataReplacement()))return;
    const original=rows=>[...rows].sort((a,b)=>{
      const score=r=>(r.source==='cak'?0:20)+
        (r.archive?.toLowerCase().endsWith('bakedfile03.cak')?0:2)+
        (r.path?.includes('Unresolved/')?100:0);
      return score(a)-score(b)||a.path.localeCompare(b.path)||String(a.archive||'').localeCompare(String(b.archive||''));
    });
    let errors=[];
    for(const candidate of original(sources.rows).slice(0,3)){
      try{
        await api('workshop-open',{family:recordUI.family,selection:candidate});
        s=await api('data');w=s.workspace;errors=[];break;
      }catch(exc){errors.push(exc.message||String(exc));}
    }
    if(errors.length)autoLoadWarning='Could not decode a matching installed source automatically. Choose another CAK copy or import a verified JSFB. '+errors[0];
  }
  hub.dataChanged=!!w?.changed;recordUI.limitedEdit=!!w?.limited_edit;
  const active=w?.family===recordUI.family;
  hubModal((recordUI.workshop?.title||'Game Data')+(recordUI.family?' · '+recordUI.family:''),`<div class="hub-toolbar"><label class="field"><span>Data family</span>${recordUI.lockedFamily?`<strong>${esc(recordUI.workshop?.title||recordUI.family)}</strong>`:`<select id="record-family">${families.map(f=>`<option ${f===recordUI.family?'selected':''}>${esc(f)}</option>`).join('')}</select>`}</label><button class="button primary" id="record-open">Load custom JSFB</button>${contentKindForFamily[recordUI.family]?'<button class="button" id="record-content-wizard">Add / manage custom content</button>':''}</div>${active?`<div class="mapping-card"><span>${esc(w.name)} · ${esc(w.family)}</span><code>${w.changed?'EDITED':'ORIGINAL'}</code></div>${w.limited_edit?`<p class="project-note" role="status">${esc(w.decode_note)} Unknown FlatBuffer field slots: ${w.schema_extensions?.length||0}. This file is not fully mapped yet; native names and existing numeric fields can be edited without changing its layout.</p>`:''}<div class="hub-toolbar"><button class="button primary" id="record-profile-save" title="Write this file into the active profile's BakeMe">Send to BakeMe</button><button class="button" id="record-draft" title="Keep a draft in Forge's Drafts folder; it is not baked">Save draft</button><button class="button" id="record-export">Export JSFB</button><button class="button" id="record-undo" ${w.undo?'':'disabled'}>Undo</button><button class="button" id="record-redo" ${w.redo?'':'disabled'}>Redo</button><button class="button" id="record-discard">Discard data edits</button><button class="button" id="record-bulk">Bulk edit</button><button class="button" id="record-delete" ${w.limited_edit?'disabled title="Requires complete native JSFB schema"':''}>Delete selected</button><button class="button" id="record-merge" ${w.limited_edit?'disabled title="Requires complete native JSFB schema"':''}>Merge JSON records</button></div><div class="record-workbench"><div><select id="record-collection"></select><input class="source-search" id="record-search" placeholder="Find a record…"><div id="record-list" class="state-results"></div></div><div id="record-editor"></div></div>`:'<div class="helper">Choose a detected game source above, or load a different JSFB manually.</div>'}`,'data');
  if(autoLoadWarning)$('#modal-body').insertAdjacentHTML('afterbegin',`<p class="project-note error-text">${esc(autoLoadWarning)}</p>`);
  $('#modal-body').insertAdjacentHTML('afterbegin',`<div class="hub-toolbar"><label class="field"><span>Game source</span><select id="record-game-source" ${sources.rows.length?'':'disabled'}><option value="">${sources.pending?'Looking for sources in game CAKs…':sources.rows.length?'Choose an alternate installed file':'No matching installed file (browse or import a JSFB)'}</option>${sources.rows.map((r,i)=>`<option value="${i}">${esc(r.path)}${r.source==='cak'?' · '+esc(r.archive):' · Loose game file'}</option>`).join('')}</select></label><button class="button" id="record-sources-refresh">Refresh game sources</button></div><p class="project-note">${sources.root?'Supported files are extracted directly from your game archives.':'Connect your WWE 2K26 folder in Game Assets to load workshop files automatically.'}</p>`);
  $('#record-game-source').onchange=()=>task(async()=>{
    const index=$('#record-game-source').value;if(index==='')return;
    if(w?.changed&&!(await confirmDataReplacement()))return;
    await api('workshop-open',{family:recordUI.family,selection:sources.rows[Number(index)]});recordUI.path=[];recordUI.index=null;recordUI.selected.clear();await showRecords();
  });
  bind('record-sources-refresh',showRecords);
  if(sources.pending&&!active){clearTimeout(recordSourcePoll);const family=recordUI.family;recordSourcePoll=setTimeout(()=>{if(hub.view==='data'&&!$('#modal').hidden&&recordUI.family===family&&!hub.dirty)task(showRecords)},1000);}
  if($('#record-family'))$('#record-family').onchange=()=>task(async()=>{if(!(await hubDiscard())){$('#record-family').value=recordUI.family;return;}recordUI.family=$('#record-family').value;recordUI.path=[];recordUI.index=null;recordUI.selected.clear();await showRecords()});
  if(recordUI.workshop)bind('record-workshops',()=>showWorkshops(section?.id||null));
  bind('record-content-wizard',()=>showCustomContent(contentKindForFamily[recordUI.family]));
  bind('record-open',()=>pickFile('.jsfb',async f=>{const known=await api('data-families?name='+encodeURIComponent(f.name));if(known.verified_name_match&&!known.families.includes(recordUI.family))throw Error('That file uses the '+known.families.join('/')+' schema. Select its matching Data family first.');if(w?.changed&&!(await confirmDataReplacement()))return;await api('data-open?name='+encodeURIComponent(f.name)+'&family='+encodeURIComponent(recordUI.family),await f.arrayBuffer(),true);recordUI.path=[];recordUI.index=null;recordUI.selected.clear();await showRecords()}));
  if(recordUI.lockedFamily)$('#modal-body').insertAdjacentHTML('afterbegin',`<p class="project-note">Supported files: ${esc(recordUI.workshop?.supported_files?.join(', ')||recordUI.family+'.jsfb')} · View, edit, and export verified records.</p>`);
  if(!active)return;
  bind('record-project',()=>hubDownload('data-project','Freedom_Data.forge-data.json'));
  bind('record-project-open',()=>pickFile('.json',async f=>{await api('data-import-project',await f.arrayBuffer(),true);await showRecords()}));
  bind('record-discard',()=>discardHubChanges('data',showRecords));
  bind('record-export',async()=>{await forgeCommitRecord();await hubDownload('data-export',w.name);});
  bind('record-profile-save',async()=>{await forgeCommitRecord();const r=await api('profile-save',{kind:'data'});notify(`Sent to ${r.profile_name} BakeMe: ${r.native_path}`);});bind('record-draft',async()=>{await forgeCommitRecord();const r=await api('profile-draft',{kind:'data'});notify(`Draft saved: ${r.path}`);});bind('record-package',()=>packageExport('data'));
  for(const k of ['undo','redo'])bind('record-'+k,async()=>{await api('data-'+k,{});await showRecords()});
  const cols=await api('data-collections');if(!cols.some(c=>JSON.stringify(c.path)===JSON.stringify(recordUI.path)))recordUI.path=cols[0]?.path??[];
  $('#record-collection').innerHTML=cols.map(c=>`<option value="${esc(JSON.stringify(c.path))}" ${JSON.stringify(c.path)===JSON.stringify(recordUI.path)?'selected':''}>${esc(c.path.join(' / '))} · ${c.count}</option>`).join('');
  $('#record-collection').hidden=cols.length<2;
  $('#record-collection').onchange=()=>task(async()=>{if(!(await hubDiscard())){$('#record-collection').value=JSON.stringify(recordUI.path);return;}await forgeCommitRecord();recordUI.path=JSON.parse($('#record-collection').value);recordUI.index=null;recordUI.selected.clear();await listRecords()});
  $('#record-search').oninput=debounce(()=>task(listRecords));bind('record-root',()=>editRecord([]));
  bind('record-delete',async()=>{if(!recordUI.selected.size)throw Error('Select records to delete');if(!confirm('Delete the selected staged records? This is undoable.'))return;await api('data-operation',{operation:'delete',path:recordUI.path,indices:[...recordUI.selected]});recordUI.selected.clear();recordUI.index=null;await showRecords()});
  bind('record-bulk',async()=>{if(!recordUI.selected.size)throw Error('Select records first');hubModal('Bulk edit',`<p class="project-note">Apply the same fields to ${recordUI.selected.size} selected records. Enter a JSON object of changes.</p><textarea class="json-editor" id="record-changes">{}</textarea><button class="button primary" id="record-apply-bulk">Stage bulk changes</button>`,'data');$('#record-changes').oninput=()=>hub.dirty=true;bind('record-apply-bulk',async()=>{await api('data-operation',{operation:'bulk',path:recordUI.path,indices:[...recordUI.selected],changes:$('#record-changes').value});hub.dirty=false;await showRecords()})});
  bind('record-merge',()=>pickFile('.json',async f=>{const text=await f.text(),identity=prompt('Identity field for matching records (leave empty to append):','');if(identity===null)return;const policy=prompt('Conflict policy: reject, keep, or replace','reject');if(policy===null)return;await api('data-operation',{operation:'merge',path:recordUI.path,text,identity,policy});await showRecords()}));
  if(cols.length)await listRecords();else await editRecord([]);
  await mountNativeDataTools(w);
}
async function listRecords(){
  const r=await api('data-records?path='+encodeURIComponent(JSON.stringify(recordUI.path))+'&q='+encodeURIComponent($('#record-search').value));
  $('#record-list').innerHTML=`<p class="project-note">${r.total} matches · first 100 shown</p>`+r.rows.map(row=>`<div class="record-row"><input type="checkbox" data-record-check="${row.index}" ${recordUI.selected.has(row.index)?'checked':''} aria-label="Select record ${row.index}"><button class="source-result" data-record="${row.index}"><strong ${row.name_reference?`data-name-field="${esc(row.name_reference.field)}" data-name-id="${row.name_reference.id}"`: ''}>${esc(row.label)}</strong><span>${(row.identifiers||[]).map(v=>esc(v.field)+' '+esc(v.id)).join(' · ')} · ${esc(row.name_source||r.type)} · ${esc(r.type)} · record ${row.index+1}</span></button></div>`).join('');
  $('#record-list').onchange=e=>{const value=e.target.dataset.recordCheck;if(value===undefined)return;const i=Number(value);if(e.target.checked)recordUI.selected.add(i);else recordUI.selected.delete(i)};
  $('#record-list').onclick=e=>task(async()=>{const button=e.target.closest('[data-record]');if(!button||!(await hubDiscard()))return;await forgeCommitRecord();recordUI.index=Number(button.dataset.record);await editRecord([...recordUI.path,recordUI.index])});
  if(r.rows.length&&recordUI.index===null){recordUI.index=r.rows[0].index;await editRecord([...recordUI.path,recordUI.index])}
}
// Keep manual field changes staged without a dedicated Stage Record button.
// Writes are serialized to avoid older edits overwriting a newer typed value.
let forgeRecordWrite=Promise.resolve(),forgeRecordDraftTimer=null,forgeRecordQueuedText=null;
function forgeRecordDraft(){
  const pane=$('#record-editor');if(!pane?.dataset.recordPath)return null;
  const path=JSON.parse(pane.dataset.recordPath);
  const fields=[...pane.querySelectorAll('[data-field]')];
  if(!fields.length)return null;
  const text='{'+fields.map(el=>JSON.stringify(el.dataset.fieldName)+':'+el.value).join(',')+'}';
  JSON.parse(text); // Reject invalid JSON before touching the workspace.
  return {path,text};
}
async function forgeCommitRecord(){
  clearTimeout(forgeRecordDraftTimer);
  const draft=forgeRecordDraft();if(!draft)return forgeRecordWrite;
  const key=JSON.stringify(draft.path)+'\n'+draft.text;
  if(key===forgeRecordQueuedText)return forgeRecordWrite;
  forgeRecordQueuedText=key;
  const status=$('#record-edit-status');if(status)status.textContent='Saving changes to working copy…';
  const work=forgeRecordWrite.catch(()=>{}).then(async()=>{
    await api('data-operation',{operation:'edit',path:draft.path,text:draft.text});
    const ws=(await api('data')).workspace;
    hub.dataChanged=!!ws?.changed;
    if(key===forgeRecordQueuedText){
      // A newer keystroke may have arrived while the last request was running.
      // Do not incorrectly mark that newer draft as already saved.
      let live=null;try{live=forgeRecordDraft()}catch(_){}
      const stillCurrent=live&&JSON.stringify(live.path)===JSON.stringify(draft.path)&&live.text===draft.text;
      hub.dirty=!stillCurrent;
      const el=$('#record-edit-status');if(el)el.textContent=stillCurrent?'Changes saved to working copy · Export JSFB when ready':'Unsaved field changes…';
    }
  }).catch(e=>{
    if(key===forgeRecordQueuedText){forgeRecordQueuedText=null;const el=$('#record-edit-status');if(el)el.textContent='Could not save record: '+(e.message||e);}
    throw e;
  });
  forgeRecordWrite=work;
  return work;
}
window.forgeCommitRecord=forgeCommitRecord;
async function editRecord(path){
  const d=await api('data-record?path='+encodeURIComponent(JSON.stringify(path)));
  clearTimeout(forgeRecordDraftTimer);forgeRecordQueuedText=null;
  $('#record-editor').innerHTML=`<div class="section-caption"><strong ${d.name_reference?`data-name-field="${esc(d.name_reference.field)}" data-name-id="${d.name_reference.id}"`: ''}>${esc(d.display_name||d.type)}</strong><span>${esc(d.type)} · ${esc(d.name_source||'native record')} · ${esc(path.join(' / '))}</span></div><div class="record-fields">${d.fields.map((f,i)=>`<label class="field"><span>${esc(f.display_name||f.name)} <small>${esc(f.name)} · ${esc(f.type)}</small></span>${f.resolved_name?`<small class="resolved-game-name">${esc(f.resolved_name)}</small>`:''}${f.scalar?`<input data-field="${i}" value="${esc(f.text)}" spellcheck="false">`:`<textarea data-field="${i}" class="record-nested" spellcheck="false">${esc(f.text)}</textarea>`}</label>`).join('')}</div>${d.references?.length?`<details><summary>Linked names</summary>${d.references.map(r=>`<p>${esc(r.path.join(' / '))}: ${esc(r.name)} · ${esc(r.id)}</p>`).join('')}</details>`:''}<p class="project-note">Source field names appear under their readable labels. Values and original JSON keys are unchanged. Use quoted text, numbers, true/false, or null; nested records remain editable.</p><p class="project-note" id="record-edit-status" role="status">Field edits save automatically to the working copy.</p><div class="hub-toolbar"><button class="button primary" id="record-import-json">Import JSON</button>${path.length&&!recordUI.limitedEdit?'<button class="button" id="record-clone">Clone as new slot</button>':''}<button class="button" id="record-json">Export record JSON</button></div>`;
  const pane=$('#record-editor');pane.dataset.recordPath=JSON.stringify(path);
  pane.querySelectorAll('[data-field]').forEach((el,i)=>{el.dataset.fieldName=d.fields[i].name;});
  // Record the pristine draft so reading, exporting, or switching records
  // never turns an unchanged original into a staged edit.
  const pristine=forgeRecordDraft();
  forgeRecordQueuedText=pristine?JSON.stringify(pristine.path)+'\n'+pristine.text:null;
  pane.oninput=()=>{hub.dirty=true;const indicator=$('#record-edit-status');if(indicator)indicator.textContent='Unsaved field changes…';
    clearTimeout(forgeRecordDraftTimer);forgeRecordDraftTimer=setTimeout(()=>{
      try{forgeRecordDraft();void forgeCommitRecord().catch(()=>{});}catch(e){const status=$('#record-edit-status');if(status)status.textContent='Finish editing valid JSON to save this record.';}
    },850);
  };
  pane.onchange=()=>{try{void forgeCommitRecord().catch(()=>{});}catch(e){const status=$('#record-edit-status');if(status)status.textContent='Invalid JSON: '+(e.message||e);}};
  bind('record-import-json',()=>pickFile('.json',async f=>{
    const json=JSON.parse(await f.text());
    if(!json||typeof json!=='object'||Array.isArray(json))throw Error('Choose one JSON record object, not an array or project.');
    await forgeRecordWrite.catch(()=>{});
    await api('data-operation',{operation:'edit',path,text:JSON.stringify(json)});
    hub.dirty=false;hub.dataChanged=!!(await api('data')).workspace?.changed;
    await editRecord(path);notify('JSON record imported into the working copy.');
  }));
  bind('record-json',()=>{const draft=forgeRecordDraft();blobDownload(new Blob([draft?JSON.stringify(JSON.parse(draft.text),null,2):d.text],{type:'application/json'}),'Forge_Record.json');});
  bind('record-clone',async()=>{hubModal('Clone a slot',`<p class="project-note">Copies this record and its nested tables. Related files retain their current references.</p><label class="field"><span>Identity field (optional duplicate check)</span><input id="clone-identity"></label><label class="field"><span>New values as JSON</span><textarea class="json-editor" id="clone-changes">{}</textarea></label><button class="button primary" id="clone-create">Create slot</button>`,'data');$('#clone-changes').oninput=()=>hub.dirty=true;bind('clone-create',async()=>{await api('data-operation',{operation:'clone',path:path.slice(0,-1),index:path.at(-1),identity:$('#clone-identity').value,changes:$('#clone-changes').value});hub.dirty=false;await showRecords()})});
}
async function showHashes(){if(!(await hubDiscard()))return;hubModal('Hash calculator','<label class="field"><span>Text</span><input id="hash-text"></label><div id="hash-result"></div>','tools');$('#hash-text').oninput=debounce(()=>task(async()=>{const r=await api('hash',{text:$('#hash-text').value});$('#hash-result').innerHTML=`<p>FNV-1a 64: <code>${r.fnv64}</code></p><p>CRC32: <code>${r.crc32}</code></p>`}))}
// Optional legacy navigation entries may be absent from the consolidated sidebar.
if($('#nav-tools'))$('#nav-tools').onclick=()=>task(showWorkshops);
if($('#nav-data'))$('#nav-data').onclick=()=>task(showGameData);
async function showDatabases(options={}){
  if(!(await hubDiscard()))return;const current=await api('database'),s=options.kind&&current?.kind!==options.kind?null:current;hub.databaseChanged=!!current?.changed;
  hubModal('Asset databases',`<p class="project-note">Edit string names and GUIDs in SDB files, or texture dimensions, identities and metadata in TDB files. Unknown bytes remain preserved.</p><div class="hub-toolbar"><button class="button primary" id="database-open">${options.kind==='sdb'?'Open SDB':'Open SDB or TDB'}</button><button class="button" id="database-assets">Game assets</button><button class="button" id="database-materials">Materials</button></div>${s?`<p>${esc(s.name)} · ${s.count} entries · ${s.changed?'EDITED':'ORIGINAL'}</p><p class="project-note">${s.kind==='sdb'?'To add a string, append an entry with source_index: null. Encoded 2K26 strings accept ordinary text; encoding is rebuilt automatically. Undecodable entries retain raw_hex.':'Keep the entry count and order. Enter large GUIDs as exact decimal or quoted hexadecimal values.'}</p>${s.decoded_names?.length?`<details><summary>Decoded string names (${s.decoded_names.length})</summary>${s.decoded_names.slice(0,200).map(r=>`<p>${esc(r.name)} · ${r.guid}</p>`).join('')}<p>First 200 names shown.</p></details>`:''}<textarea class="json-editor" id="database-json" spellcheck="false"></textarea><div class="hub-toolbar"><button class="button primary" id="database-stage">Stage database</button><button class="button" id="database-undo" ${s.undo?'':'disabled'}>Undo</button><button class="button" id="database-redo" ${s.redo?'':'disabled'}>Redo</button><button class="button" id="database-discard">Discard database edits</button><button class="button" id="database-export">Export verified database</button><button class="button" id="database-package">Package mod</button></div>`:''}`,'databases');
  bind('database-open',()=>pickFile(options.kind==='sdb'?'.sdb':'.sdb,.tdb',async f=>{if(options.kind&&f.name.split('.').at(-1).toLowerCase()!==options.kind)throw Error('This workshop supports '+options.kind.toUpperCase()+' files only.');if(current?.changed&&!confirm('Discard staged database edits and open another database? Cancel keeps your edits.'))return;const kind=f.name.split('.').at(-1).toLowerCase();await api('database-open?name='+encodeURIComponent(f.name)+'&kind='+kind,await f.arrayBuffer(),true);await showDatabases(options)}));bind('database-assets',showAssets);bind('database-materials',showMaterials);
  if(!s)return;$('#database-json').value=s.text;window.forgeCommitStringDraft=null;if(s.kind==='sdb')forgeStringBrowser();$('#database-json').oninput=()=>hub.dirty=true;
  bind('database-discard',()=>discardHubChanges('database',()=>showDatabases(options)));
  bind('database-stage',async()=>{if(window.forgeCommitStringDraft)window.forgeCommitStringDraft();await api('database-stage',{text:$('#database-json').value});hub.dirty=false;await showDatabases(options)});for(const k of ['undo','redo'])bind('database-'+k,async()=>{if(!(await hubDiscard()))return;await api('database-'+k,{});await showDatabases(options)});bind('database-export',()=>hubDownload('database-export',s.name));bind('database-package',()=>packageExport('database'));
}
$('#create-move').onclick=()=>task(async()=>{
  if(state.active===null)throw Error('Choose a source move first');if(!(await acceptDiscard())||!(await hubDiscard()))return;
  hubModal('Create a move',`<p class="project-note">Clone ${esc(state.detail?.row.name)} with a new move ID. Its nested data and references are copied; an animation hash can be supplied separately.</p><label class="field"><span>Unused move ID</span><input id="new-move-id" inputmode="numeric"></label><label class="field"><span>Name</span><input id="new-move-name" value="${esc(state.detail?.row.name??'New move')}"></label><label class="field"><span>Animation node hash (optional hexadecimal)</span><input id="new-move-hash" placeholder="Keep the source hash"></label><button class="button primary" id="new-move-create">Create move</button>`,'move-create');
  for(const id of ['new-move-id','new-move-name','new-move-hash'])$('#'+id).oninput=()=>hub.dirty=true;
  bind('new-move-create',async()=>{const result=await api('edit',{kind:'clone',source:state.active,id:$('#new-move-id').value,name:$('#new-move-name').value,hash:$('#new-move-hash').value});hub.dirty=false;updateStatus(result);state.active=null;state.detail=null;await loadMoves();closeModal();await selectMove(result.created_index);notify('Move created. Save a project or export to keep it.');});
});

async function mountNativeDataTools(w){
  const tools=await api('data-tools');if(!tools.actions.length)return;
  const panel=document.createElement('section');panel.className='native-data-tools';
  const labels={table_dives:'Enable table-diving positioning',team_edit:'Edit team members & entrances',subteam_clone:'Create sub-team',attire_render:'Assign attire render',replace_slot:'Replace slot',merge_native:'Merge updated native file',backup:'Save native backup'};
  panel.innerHTML=`<div class="section-caption"><strong>NATIVE DATA ACTIONS</strong></div><div class="hub-toolbar">${tools.actions.map(a=>`<button class="button" data-native-action="${a}">${labels[a]}</button>`).join('')}<button class="button" id="native-backups">Saved backups</button><button class="button" id="native-backup-open">Restore native backup</button></div><p class="project-note">Actions save a recoverable backup automatically. Export the edited JSFB to use it in your mod.</p>`;
  $('.record-workbench').before(panel);
  panel.querySelectorAll('[data-native-action]').forEach(b=>b.onclick=()=>task(()=>showNativeDataAction(b.dataset.nativeAction,w,tools)));
  bind('native-backups',async()=>{if(!(await hubDiscard()))return;const rows=await api('data-backups');hubModal('Native data backups',`<p class="project-note">Each backup includes the original baseline and edited native file, so edits remain identifiable during later merges.</p>${rows.map(r=>`<button class="source-result" data-native-backup="${esc(r.name)}"><strong>${esc(r.name)}</strong><span>${prettyBytes(r.bytes)}</span></button>`).join('')||'<p>No native backups saved yet.</p>'}<button class="button" id="native-backup-return">Back to workshop</button>`,'data');document.querySelectorAll('[data-native-backup]').forEach(b=>b.onclick=()=>hubDownload('data-backup-download?name='+encodeURIComponent(b.dataset.nativeBackup),b.dataset.nativeBackup));bind('native-backup-return',showRecords);});
  bind('native-backup-open',()=>pickFile('.zip',async f=>{if(!(await hubDiscard()))return;const current=await api('data');if(current.workspace?.changed&&!(await confirmDataReplacement()))return;const restored=await api('data-backup-open',await f.arrayBuffer(),true);recordUI.family=restored.family;recordUI.lockedFamily=null;recordUI.workshop=null;recordUI.path=[];recordUI.index=null;await showRecords();}));
}
async function showNativeDataAction(action,w,tools){
  if(!(await hubDiscard()))return;w=(await api('data')).workspace;if(!w)throw Error('Open a native data file first.');
  if(action==='backup'){const result=await api('data-tool',{action});await hubDownload('data-backup-download?name='+encodeURIComponent(result.backup),result.backup);return;}
  if(action==='merge_native'){pickFile('.jsfb',async f=>{const result=await api('data-merge-native',await f.arrayBuffer(),true);recordUI.index=null;await showRecords();notify(`Native file updated; ${result.report.conflicts.length} conflicting fields retained your local values. Backup saved.`);});return;}
  const root=JSON.parse(w.text),rows=root[tools.collection[0]]||[],identity=tools.collection[1];
  const rowLabel=(r,i)=>`${identity?'ID '+r[identity]:'Superstar '+r.wrestler_id+' · attire '+r.attire_num} · record ${i+1}`;
  const choices=rows.map((r,i)=>`<option value="${i}">${esc(rowLabel(r,i))}</option>`).join('');
  const target=recordUI.path.length===1&&recordUI.path[0]===tools.collection[0]?recordUI.index??0:0;
  const titles={table_dives:'Table-diving positioning',team_edit:'Team members & entrance templates',subteam_clone:'Create a sub-team',attire_render:'Assign an attire render',replace_slot:'Replace a native slot'};
  let form=action==='table_dives'?`<p class="review-intro">Assign the named Table Positioning for Diving move to table-input slot 227 in all ${rows.length} default movesets. Other move slots and their metadata are retained.</p><p class="project-note">After installing the exported file, reset the affected movesets to default in-game. This assigns the positioning move; the associated diving behavior must already exist in your move pack.</p>`:`<label class="field"><span>${action==='subteam_clone'?'Parent team':'Target record'}</span><select id="native-target">${choices}</select></label>`;
  if(action==='replace_slot')form+=`<label class="field"><span>Copy data from</span><select id="native-source">${choices}</select></label><p class="project-note">The target keeps its identity. Its other record data is copied from the source. Related game files are edited separately.</p>`;
  if(['team_edit','subteam_clone'].includes(action))form+=`<label class="field"><span>${action==='team_edit'?'Profile to edit':'Copy sub-team from'}</span><select id="native-subteam"></select></label><label class="field"><span>Member superstar IDs (comma separated; 1–5)</span><input id="native-members"></label>`;
  if(action==='subteam_clone')form+=`<label class="field"><span>Unused sub-team ID</span><input type="number" id="native-new-id" min="1" max="65535"></label>`;
  if(action==='team_edit')form+=`<div class="native-template-fields">${[2,3,4,5].map(n=>`<label class="field"><span>${n}-person entrance template ID</span><input id="native-ent-${n}" type="number" min="0" max="65535"></label>`).join('')}</div>`;
  if(action==='attire_render')form+=`<label class="field"><span>Attire</span><select id="native-attire"></select></label><label class="field"><span>Render asset hash (hex or exact decimal)</span><input id="native-render-hash" placeholder="0x…"></label><label class="field"><span>Or game-relative render asset path</span><input id="native-render-path" placeholder="Exact game asset path"></label><p class="project-note">The render asset must be packaged separately under the path used by the game. This changes the attire's render reference.</p>`;
  hubModal(titles[action],form+`<div class="hub-toolbar"><button class="button primary" id="native-apply">Stage changes &amp; save backup</button><button class="button" id="native-cancel">Back to workshop</button></div>`,'data');
  if($('#native-target'))$('#native-target').value=target;
  const selectedProfile=()=>{const p=rows[Number($('#native-target').value)]?.team_profile;const sub=$('#native-subteam')?.value;return sub&&sub!=='parent'?p?.affiliate_profiles?.[Number(sub)]:p;};
  const fillProfile=()=>{const p=selectedProfile();if($('#native-members'))$('#native-members').value=(p?.team_members||[]).map(m=>m.superstar_id).join(', ');if(action==='team_edit'){const keys=['two','three','four','five'];[2,3,4,5].forEach((n,i)=>$('#native-ent-'+n).value=p?.unk_4?.[keys[i]+'_man_entr_template']??'');}};
  const fillTarget=()=>{
    if($('#native-subteam')){const p=rows[Number($('#native-target').value)]?.team_profile;$('#native-subteam').innerHTML=`<option value="parent">${action==='team_edit'?'Main team':'Parent team profile'}</option>`+(p?.affiliate_profiles||[]).map((s,i)=>`<option value="${i}">Sub-team ID ${s.team_id}</option>`).join('');fillProfile();}
    if($('#native-attire')){const p=rows[Number($('#native-target').value)]?.profile;$('#native-attire').innerHTML=(p?.attiremenu||[]).map((a,i)=>`<option value="${i}">Attire ${a.attire_id} · entry ${i+1}</option>`).join('');}
  };
  if($('#native-target'))$('#native-target').onchange=fillTarget;if($('#native-subteam'))$('#native-subteam').onchange=fillProfile;fillTarget();
  $('#modal-body').querySelectorAll('input,select').forEach(e=>e.addEventListener('input',()=>hub.dirty=true));
  bind('native-cancel',async()=>{hub.dirty=false;await showRecords();});
  const applyNative=async()=>{const body={action};if($('#native-target'))body.index=Number($('#native-target').value);
    if(action==='replace_slot')body.source_index=Number($('#native-source').value);
    if(action==='subteam_clone')body.new_id=Number($('#native-new-id').value);
    if(['team_edit','subteam_clone'].includes(action)){const sub=$('#native-subteam').value;if(sub!=='parent')body.sub_index=Number(sub);const p=selectedProfile();body.members=$('#native-members').value.split(',').map(v=>({superstar_id:Number(v.trim()),category:p?.team_members?.find(m=>m.superstar_id===Number(v.trim()))?.category??0}));}
    if(action==='team_edit'){body.entrance_templates={};[2,3,4,5].forEach(n=>{const value=$('#native-ent-'+n).value;if(value!=='')body.entrance_templates[String(n)]=Number(value);});}
    if(action==='attire_render'){body.attire_index=Number($('#native-attire').value);body.render_hash=$('#native-render-hash').value;body.render_path=$('#native-render-path').value;}
    const result=await api('data-tool',body);hub.dirty=false;recordUI.index=null;await showRecords();notify(result.report.changed!==undefined?`${result.report.changed} movesets changed. Backup saved.`:'Native changes staged. Backup saved.');
  };
  bind('native-apply',applyNative);
  $('#native-apply').id='record-stage';
}

// Search uses all loaded strings, with a bounded visible page. JSON stays the
// single draft shared by row edits and the advanced editor.
function forgeStringBrowser(){
  const editor=$('#database-json');
  editor.insertAdjacentHTML('beforebegin',`<section id="string-browser"><label class="field"><span>Find string text or GUID</span><input id="string-search" type="search"></label><div class="hub-toolbar"><button class="button" id="string-add">Add string</button><button class="button" id="string-prev">Previous</button><button class="button" id="string-next">Next</button><span id="string-count"></span></div><div id="string-results"></div><div id="string-edit"></div></section><details><summary>Advanced JSON editor below</summary><p>Search and row edits update the same draft. Stage before exporting.</p></details>`);
  let offset=0,chosen=null;
  const rows=()=>JSON.parse(editor.value);
  const update=values=>{editor.value=JSON.stringify(values,null,2);hub.dirty=true;};
  function render(){
    const values=rows(),q=$('#string-search').value.toLowerCase();
    const matches=values.map((row,index)=>({row,index})).filter(({row})=>!q||String(row.guid).includes(q)||(row.text||'').toLowerCase().includes(q));
    offset=Math.min(offset,Math.max(0,Math.floor((matches.length-1)/50)*50));
    $('#string-count').textContent=matches.length+' strings · '+(matches.length?offset+1:0)+'–'+Math.min(offset+50,matches.length);
    $('#string-prev').disabled=offset===0;$('#string-next').disabled=offset+50>=matches.length;
    $('#string-results').innerHTML=matches.slice(offset,offset+50).map(({row,index})=>`<button class="source-result" data-string-index="${index}"><strong>${esc(row.text??'[Raw encoded bytes]')}</strong><span>GUID ${row.guid}</span></button>`).join('');
    $('#string-results').onclick=e=>{const b=e.target.closest('[data-string-index]');if(b)edit(Number(b.dataset.stringIndex));};
  }
  function edit(index){
    if(window.forgeCommitStringDraft)window.forgeCommitStringDraft();
    chosen=index;const row=rows()[index],raw=!Object.hasOwn(row,'text');
    $('#string-edit').innerHTML=`<label class="field"><span>GUID</span><input id="string-guid" value="${row.guid}"></label><label class="field"><span>${raw?'Raw encoded hex':'String text'}</span><textarea id="string-value"></textarea></label><div class="hub-toolbar"><button class="button" id="string-apply">Apply to draft</button><button class="button" id="string-delete">Delete string</button></div>`;
    $('#string-value').value=raw?row.raw_hex:row.text;
    for(const id of ['string-guid','string-value'])$('#'+id).oninput=()=>hub.dirty=true;
    const apply=()=>{const values=rows(),guid=Number($('#string-guid').value);if(!Number.isInteger(guid)||guid<0||guid>4294967295)throw Error('GUID must be an unsigned 32-bit integer');values[index]={source_index:row.source_index,guid,[raw?'raw_hex':'text']:$('#string-value').value};update(values);};
    window.forgeCommitStringDraft=apply;
    // Keep the JSON draft current while typing so Stage and navigation include
    // the active row even if Apply was not pressed.
    for(const id of ['string-guid','string-value'])$('#'+id).onchange=()=>task(apply);
    bind('string-apply',()=>{apply();render();});
    bind('string-delete',()=>{const values=rows();values.splice(index,1);update(values);chosen=null;window.forgeCommitStringDraft=null;$('#string-edit').innerHTML='';render();});
  }
  bind('string-add',()=>{if(window.forgeCommitStringDraft)window.forgeCommitStringDraft();window.forgeCommitStringDraft=null;const values=rows();values.push({source_index:null,guid:0,text:''});update(values);edit(values.length-1);render();});
  bind('string-prev',()=>{offset=Math.max(0,offset-50);render();});bind('string-next',()=>{offset+=50;render();});
  $('#string-search').oninput=debounce(()=>task(()=>{offset=0;render();}));
  editor.addEventListener('input',()=>{window.forgeCommitStringDraft=null;$('#string-edit').innerHTML='';});
  render();
}

async function showMaterials(){
  if(!(await hubDiscard()))return;const s=await api('material');hub.materialChanged=!!s?.changed;
  hubModal('Material editor',`<p class="project-note">Edit material flags, numeric properties and texture references. Open a decoded MTLs v6 file containing MTL! v3 or v4 blocks.</p><div class="hub-toolbar"><button class="button primary" id="material-open">Open MTLs</button><button class="button" id="material-textures">Texture lab</button><button class="button" id="material-files">Game files</button></div>${s?`<p>${esc(s.name)} · ${s.count} materials · ${s.changed?'EDITED':'ORIGINAL'}</p><label class="field"><span>Material</span><select id="material-select"></select></label><div id="material-fields"></div><details><summary>Advanced JSON</summary><textarea class="json-editor" id="material-json" spellcheck="false"></textarea></details><div class="hub-toolbar"><button class="button primary" id="material-stage">Stage materials</button><button class="button" id="material-undo" ${s.undo?'':'disabled'}>Undo</button><button class="button" id="material-redo" ${s.redo?'':'disabled'}>Redo</button><button class="button" id="material-discard">Discard edits</button><button class="button" id="material-export">Export verified MTLs</button><button class="button" id="material-package">Package mod</button></div>`:''}`,'materials');
  bind('material-open',()=>pickFile('.mtls',async f=>{if(s?.changed&&!confirm('Discard staged material edits and open another file?'))return;await api('material-open?name='+encodeURIComponent(f.name),await f.arrayBuffer(),true);await showMaterials();}));
  bind('material-textures',showTextureLab);bind('material-files',showAssets);if(!s)return;
  const editor=$('#material-json');editor.value=s.text;let activeMaterial=0,advanced=false;editor.oninput=()=>{hub.dirty=true;advanced=true;};
  const values=()=>JSON.parse(editor.value),save=rows=>{editor.value=JSON.stringify(rows,null,2);hub.dirty=true;};
  $('#material-select').innerHTML=values().map((row,i)=>`<option value="${i}">${esc(row.name)}</option>`).join('');
  function collect(){
    if(advanced)return;const rows=values();if(!rows.length)return;
    document.querySelectorAll('[data-material-property]').forEach(input=>{rows[activeMaterial].properties[Number(input.dataset.materialProperty)].value=JSON.parse(input.value);});
    document.querySelectorAll('[data-material-flag]').forEach(input=>{rows[activeMaterial].flags[input.dataset.materialFlag]=Number(input.value);});
    const text=JSON.stringify(rows,null,2);if(text!==editor.value){editor.value=text;hub.dirty=true;}
  }
  function render(){
    const rows=values(),mi=Number($('#material-select').value);activeMaterial=mi;advanced=false;if(!rows.length)return;const row=rows[mi];
    $('#material-fields').innerHTML=`<p>${esc(row.shader)} · ${esc(row.template)} · ${esc(row.hash)}</p><div class="hub-toolbar">${Object.entries(row.flags).map(([k,v])=>`<label class="field"><span>${esc(k)}</span><input data-material-flag="${esc(k)}" type="number" min="0" max="255" value="${v}"></label>`).join('')}</div>${row.properties.map((p,i)=>`<label class="field"><span>${esc(p.name)} · ${esc(p.type)}</span><input data-material-property="${i}"></label>`).join('')}<div class="hub-toolbar"><label class="field"><span>Texture hash property</span><select id="material-hash-property">${row.properties.map((p,i)=>p.type==='Hash'?`<option value="${i}">${esc(p.name)}</option>`:'').join('')}</select></label><label class="field"><span>Game-relative texture path (.dds or .tex)</span><input id="material-texture-path" placeholder="Characters/Example/Textures/body.dds"></label><button class="button" id="material-relink">Set texture reference</button></div>`;
    document.querySelectorAll('[data-material-property]').forEach(input=>{const pi=Number(input.dataset.materialProperty);input.value=JSON.stringify(row.properties[pi].value);input.oninput=()=>{hub.dirty=true;};input.onchange=()=>task(()=>{const data=values();data[mi].properties[pi].value=JSON.parse(input.value);save(data);});});
    document.querySelectorAll('[data-material-flag]').forEach(input=>{input.oninput=()=>{const data=values();data[mi].flags[input.dataset.materialFlag]=Number(input.value);save(data);};});
    bind('material-relink',async()=>{collect();const result=await api('texture-hash',{path:$('#material-texture-path').value}),data=values(),pi=Number($('#material-hash-property').value);if(data[mi].properties[pi]?.type!=='Hash')throw Error('Choose a Hash property');data[mi].properties[pi].value=result.hash;save(data);render();});
  }
  $('#material-select').onchange=()=>task(()=>{try{collect();render();}catch(error){$('#material-select').value=String(activeMaterial);throw error;}});render();
  bind('material-stage',async()=>{collect();await api('material-stage',{text:editor.value});hub.dirty=false;await showMaterials();});
  for(const k of ['undo','redo'])bind('material-'+k,async()=>{if(!(await hubDiscard()))return;await api('material-'+k,{});await showMaterials();});
  bind('material-discard',()=>discardHubChanges('material',showMaterials));bind('material-export',()=>hubDownload('material-export',s.name));bind('material-package',()=>packageExport('material'));
}
