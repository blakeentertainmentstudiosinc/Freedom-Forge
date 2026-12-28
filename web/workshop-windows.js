"use strict";
// One canonical identity per tool, shared by embedded and detached views.
(() => {
 const key=new URLSearchParams(location.search).get('workshop');
 const valid=/^(?:main|mods|trace|live|preview|clips|files|data|imports|content|sources|review|(?:section|tool)-[a-z0-9_-]+|sidebar-(?:main|section-[a-z0-9-]+))$/;
 const aliases={preview:'tool-preview',clips:'tool-clips',files:'tool-files',data:'tool-data',imports:'tool-imports',content:'tool-add',sources:'tool-sources',mods:'tool-mods',review:'tool-review',trace:'tool-files','tool-trace':'tool-files',live:'tool-live'};
 const canonical=id=>aliases[id]||id;
 const fixed={'nav-workspace':'main','nav-library':'tool-moves','nav-review':'tool-review','nav-mods':'tool-mods','nav-live-systems':'tool-live','nav-preview':'tool-preview','nav-create-move':'tool-clips','nav-assets':'section-files','nav-data':'tool-data','nav-import-wizard':'tool-imports','nav-custom-content':'tool-add','nav-source-libraries':'tool-sources'};
 const popups=new Map(),tools=new Map();
 const sidebarOnly=!!key&&key.startsWith('sidebar-');
 // Only the native desktop host adds a 38px Forge title strip above
 // WebView2. Reserve matching space for the independent Tools toolbar logo.
 if(window.chrome&&window.chrome.webview)document.body.classList.add('forge-native-host');
 let railDetached=false,workshopSections=[];
 function nativeHost(message){
  if(window.chrome?.webview){window.chrome.webview.postMessage(message);return true;}
  return false;
 }
 // Workshops are independent native windows; perimeter nodes in the Windows
 // host handle magnetic attachment between them.
 window.forgeSidebarRestored=()=>{
  railDetached=false;document.body.classList.remove('forge-rail-detached');
  document.getElementById('forge-restore-rail')?.remove();
 };
 function undockSidebar(){
  const id=key&&key.startsWith('section-')?'sidebar-'+key:'sidebar-main';
  if(sidebarOnly||!openWindow(id))return;
  railDetached=true;document.body.classList.add('forge-rail-detached');
  let restore=document.getElementById('forge-restore-rail');
  if(!restore){restore=document.createElement('button');restore.id='forge-restore-rail';
   restore.className='button forge-restore-rail';restore.textContent='☰ Restore tools sidebar';
   restore.onclick=()=>{if(!nativeHost('close-sidebar:'+id))window.forgeSidebarRestored();};
   document.body.append(restore);
  }
 }
 function addSidebarDetachButton(){
  if(sidebarOnly||document.getElementById('forge-rail-popout'))return;
  const rail=document.querySelector('.rail');if(!rail)return;
  const button=document.createElement('button');button.className='button forge-rail-popout';
  button.id='forge-rail-popout';button.textContent='↗ Pop out sidebar';
  button.title='Detach this navigation sidebar. Drag it back into Forge to dock it.';
  button.draggable=true;
  button.setAttribute('aria-label','Pop out or drag the sidebar into its own dockable window');
  button.ondragstart=e=>{e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain','forge-sidebar');};
  button.ondragend=e=>{
   const r=document.documentElement.getBoundingClientRect();
   if(e.clientX<0||e.clientY<0||e.clientX>r.width||e.clientY>r.height)undockSidebar();
  };
  button.onclick=e=>{e.preventDefault();e.stopPropagation();undockSidebar();};
  rail.append(button);
 }
 let current=null,release=null,section=null,busy=false;
 const channel=typeof BroadcastChannel==='function'?new BroadcastChannel('forge-tool-focus'):null;
 function focusSelf(){if(window.chrome?.webview)window.chrome.webview.postMessage('focus-workshop');else window.focus();}
 // Cross-window hand-off: a button in one tool asks another tool to show
 // something (an animation, a model). The request waits in localStorage
 // until the target tool's window is open and takes it.
 const handoffKey=id=>'forge-handoff:'+id;
 function takeHandoff(id){
  try{const raw=localStorage.getItem(handoffKey(id));if(!raw)return null;localStorage.removeItem(handoffKey(id));
   const item=JSON.parse(raw);return Date.now()-item.at<60000?item.payload:null;}catch{return null;}
 }
 function applyHandoff(id){
  const tool=tools.get(id),payload=takeHandoff(id);
  if(payload&&tool?.accept)task(()=>tool.accept(payload));
 }
 if(channel)channel.onmessage=e=>{
  if(e.data?.focus===current)focusSelf();
  if(e.data?.handoff&&e.data.handoff===current)applyHandoff(current);
 };
 function windowTitleFor(id){
  const tool=tools.get(id);if(tool)return tool.title;
  if(id.startsWith('sidebar-section-')){
   const category=workshopSections.find(s=>s.id===id.slice('sidebar-section-'.length));
   if(category)return category.title;
  }
  if(id==='sidebar-main')return 'Tools sidebar';
  return '';
 }
 function openWindow(id){
  id=canonical(id);if(!valid.test(id))return false;
  if(window.chrome?.webview){
   const title=windowTitleFor(id);
   window.chrome.webview.postMessage('workshop:'+id+(title?'|'+title:''));
   return true;
  }
  let w=popups.get(id);
  if(!w||w.closed){const url=new URL(location.href);url.search='';if(id!=='main')url.searchParams.set('workshop',id);w=window.open(url.href,'forge-'+id,'popup=yes,width=1200,height=850,resizable=yes,scrollbars=no');if(w)popups.set(id,w);}
  if(w)w.focus();else notify('Allow pop-up windows to open Forge workshops.',true);
  return !!w;
 }
 window.forgeOpenWorkshop=openWindow;
 async function lease(id){
  if(!navigator.locks)throw Error('This window runtime needs Web Locks to prevent duplicate editors. Update Microsoft Edge WebView2.');
  return new Promise((resolve,reject)=>navigator.locks.request('forge-editor:'+location.pathname+':'+id,{ifAvailable:true},lock=>{
   if(!lock){resolve(null);return;}
   return new Promise(done=>resolve(done));
  }).catch(reject));
 }
 function clearView(){
  if(typeof stopAnimationPreview==='function'&&hub.view==='preview')stopAnimationPreview();
  forgeModalHistory.length=0;
  $('#modal-body').replaceChildren();$('#modal').hidden=true;$('#modal').dataset.forgeKey='';
  hub.view='';hub.workshopSection=section?.id||null;
  document.body.classList.remove('forge-tool-main');
 }
 function updateRail(){
  document.querySelectorAll('[data-local-tool]').forEach(b=>{const active=b.dataset.localTool===current;b.classList.toggle('active',active);b.setAttribute('aria-current',active?'page':'false');});
 }
 async function showTool(id){
  id=canonical(id);if(id===current){focusSelf();return;}
  if(busy)return;const tool=tools.get(id);if(!tool)throw Error('This tool is unavailable.');busy=true;
  try{
   if(!(await hubDiscard()))return;
   // Only the requested editor region is busy; neighboring UI stays live.
   const stopLoading=window.forgeShowComponentLoading?.(document.getElementById('modal-body'),'Loading '+tool.title+'…');
   const unlock=await lease(id);
   if(!unlock){channel?.postMessage({focus:id});notify('This tool is already open. Switching to its existing window.');return;}
   release?.();release=unlock;clearView();current=id;window.forgeActiveToolKey=id;
   document.title=tool.title+' — Freedom Forge';
   try{const pending=takeHandoff(id);await (pending&&tool.accept?tool.accept(pending):tool.open());forgeModalHistory.length=0;
    await window.forgeWaitForEmbeddedViewers?.();}
   catch(error){hubModal(tool.title,`<p>${esc(error.message)}</p><button class="button" id="tool-retry">Try again</button>`,'tool-error');bind('tool-retry',async()=>{current=null;release?.();release=null;await showTool(id);});throw error;}
   finally{updateRail();}
  }finally{busy=false;window.forgeSetComponentLoading?.(document.getElementById('modal-body'),false);}
 }
 // Open (or bring forward) another tool's own window and show `payload` in
 // it. Buttons inside one tool use this instead of calling the other tool's
 // view function, which used to replace the current window's contents.
 window.forgeOpenTool=async(id,payload=null,how={})=>{
  id=canonical(id);const tool=tools.get(id);if(!tool)throw Error('This tool is unavailable.');
  if(id===current){await (payload&&tool.accept?tool.accept(payload):tool.open());return;}
  // how.separate: always its own window, never swapped into this one.
  if(!how.separate&&key&&document.querySelector('[data-local-tool="'+id+'"]')){
   if(payload)localStorage.setItem(handoffKey(id),JSON.stringify({at:Date.now(),payload}));
   await showTool(id);return;
  }
  if(payload)localStorage.setItem(handoffKey(id),JSON.stringify({at:Date.now(),payload}));
  const unlock=await lease(id);
  if(!unlock){channel?.postMessage({focus:id,handoff:payload?id:null});return;}
  unlock();openWindow(id);
 };
 window.forgeShowLocalTool=id=>{id=canonical(id);return !key||!document.querySelector('[data-local-tool="'+id+'"]')?openWindow(id):showTool(id);};
 async function detach(id){
  id=canonical(id);if(canonical(key)===id){focusSelf();return;}
  if(id!==current){const unlock=await lease(id);if(!unlock){channel?.postMessage({focus:id});notify('This tool is already open. Switching to its existing window.');return;}unlock();openWindow(id);return;}
  if(window.forgeMoveBuildBusy||window.forgeClipExportBusy)throw Error('Wait for the current build to finish.');
  // Reopening an editor cannot carry an unsaved viewport/timeline/form across
  // WebView controls. Keep the live editor until those edits have been saved.
  if(hub.dirty||propsDirty||window.forgeGuidedDraftDirty?.())throw Error('Save this tool’s current work before detaching it. Your editor is still open.');
  if(!(await hubDiscard()))return;
  // Open first so a blocked browser popup never destroys the current view.
  if(!openWindow(id))return;
  release?.();release=null;current=null;window.forgeActiveToolKey=null;clearView();
  home('This tool is open in its own window. Select it again to bring it forward.');
 }
 function home(message='Choose a tool on the left. Use ↗ beside any tool to open it in its own window.'){
  hubModal(section?.title||'Workshop',`<div class="forge-workshop-welcome"><h3>${esc(section?.title||'Workshop')}</h3><p>${esc(message)}</p></div>`,'workshop-home');forgeModalHistory.length=0;updateRail();
 }
 function add(id,title,open,advanced=false,accept=null){tools.set('tool-'+id,{id:'tool-'+id,title,open,advanced,accept});return 'tool-'+id;}
 function buildCatalog(sections){
  add('moves','Move library',async()=>{await closeModal({restore:false});document.body.classList.add('forge-tool-main');});
  add('preview','Animation preview',showAnimationPreview,false,async p=>{
   if(p.reload){hub.animationOffset=null;hub.animationChanged=0;}
   await showAnimationPreview(p.target||null,{...(p.options||{}),returnTo:false});
   if(p.reload&&typeof pollAnimation==='function')pollAnimation();
  });add('clips','Create a move',showClipLab);
  add('props','3D Props Viewer & Placer',showPropDesigner);add('textures','Textures',showTextureLab);
  add('files','Browse game files',showAssets);add('databases','Asset databases',showDatabases,true,p=>showDatabases(p.options||{}));
  add('hash','Hash calculator',showHashes,true);add('data','Native record editor',showGameData,true);
  add('models','Model viewer',showModelLab,true,async p=>{
   if(!p.url)return showModelLab();
   const response=await fetch(p.url);if(!response.ok)throw Error((await response.json()).error);
   await showModelLab(new File([await response.blob()],p.name||'model'));
  });add('materials','Materials',showMaterials,true);
  add('universe','Universe',showUniverse);add('imports','Import a mod',showModImportWizard);
  add('add','Add something new',showGuidedContentPicker);add('mods','Install / manage mods',showMods);
  add('sources','Other game sources',showSourceLibraries,true);add('review','Review move changes',showReview,true);
  add('live','Live systems',showLiveSystems,true);
  add('cas','Clothing catalog',showCASRegistry,true);
  add('mcdconv','Blender to MCD converter',showMcdConverter,true);
  for(const kind of ['move','character','attire','arena','prop','belt','team','titantron','music','sign'])add('add-'+kind,'Add '+({belt:'championship',titantron:'entrance video',attire:'attire'}[kind]||kind),()=>showGuidedContent(kind));
  for(const s of sections)for(const e of s.editors){
   const openRecords=async()=>{
    recordUI.family=e.family;recordUI.lockedFamily=e.family;recordUI.workshop=e;recordUI.path=[];recordUI.index=null;recordUI.selected.clear();window.forgeRecordWorkshopLabel=e.title;await showRecords();
   };
   add('record-'+e.family.toLowerCase(),e.title,openRecords,true,async p=>{
    // A file from the mod being edited: open it here, ready to send to BakeMe.
    if(p&&p.modFile)await api('mod-file-open',{package:p.modFile.package,target:p.modFile.target,family:e.family});
    await openRecords();
   });
  }
 }
 function sectionTools(s){
  const primary={moves:['add-move','moves','clips','preview'],characters:['add-character','add-attire','cas'],arenas:['add-arena'],props:['props','add-prop','models','materials'],championships:['add-belt'],teams:['add-team'],presentation:['add-titantron','add-music','add-sign','textures'],entrances:[],universe:['universe'],files:['files','databases','hash']}[s.id]||[];
  const extra={
    files:['add','imports','live','mods','sources','mcdconv'],
    moves:['imports'],
    presentation:['live','mods','sources','mcdconv']
  }[s.id]||[];
  return [...new Set([...primary,...extra,...(s.editors||[]).map(e=>'record-'+e.family.toLowerCase())])].map(id=>tools.get('tool-'+id)).filter(Boolean);
 }
 function renderRail(entries){
  const rail=document.querySelector('.rail');document.body.classList.add('forge-local-sidebar');
  let local=document.querySelector('#forge-local-tools');if(!local){local=document.createElement('nav');local.id='forge-local-tools';rail.append(local);}
  const row=t=>`<div class="forge-local-row"><button class="nav" data-local-tool="${t.id}">${esc(t.title)}</button><button class="icon-button" data-detach-tool="${t.id}" ${canonical(key)===t.id?'hidden':''} title="Detach ${esc(t.title)}" aria-label="Detach ${esc(t.title)}">↗</button></div>`;
  const sorted=[...entries].sort((a,b)=>a.title.localeCompare(b.title,undefined,{sensitivity:'base'}));
  const normal=sorted.filter(t=>!t.advanced),advanced=sorted.filter(t=>t.advanced);
  local.innerHTML=`<details class="forge-sidebar-workshop-group" open><summary>${esc(section?.title||entries[0]?.title||'WORKSHOP')}</summary><div class="forge-sidebar-workshop-children">${normal.map(row).join('')}${advanced.map(row).join('')}</div></details>`;
  local.onclick=e=>{const d=e.target.closest('[data-detach-tool]'),b=e.target.closest('[data-local-tool]');if(d)task(()=>sidebarOnly?openWindow(d.dataset.detachTool):detach(d.dataset.detachTool));else if(b)task(()=>sidebarOnly?openWindow(b.dataset.localTool):showTool(b.dataset.localTool));};
 }
 // The global Tools window is one alphabetical hierarchy. Opening a category
 // creates its own compact native toolbar; tools from that toolbar open as
 // independent workshop windows in the category's snap group.
 function buildMainSidebarTree(onlySectionId){
  const rail=document.querySelector('.rail');if(!rail)return;
  rail.querySelectorAll(':scope > button.nav, #workshop-sidebar, .forge-launcher-more, #forge-local-tools').forEach(el=>el.hidden=true);
  let tree=document.getElementById('forge-sidebar-tree');
  if(!tree){tree=document.createElement('nav');tree.id='forge-sidebar-tree';tree.setAttribute('aria-label','Alphabetical Forge workshops');rail.append(tree);}
  // Add / manage content left the toolbar; the Edit mod button covers it.
  const standalone=[];
  const sectionIcons={characters:'◉',moves:'▦',entrances:'▷',arenas:'▱',
   props:'⬡',presentation:'◈',championships:'◇',teams:'◌',universe:'◎',
   mygm:'▥',matches:'≋',files:'▤'};
  const directIcons={'tool-add':'＋',
   'tool-imports':'⇧','tool-live':'⌕','tool-mods':'▣',
   'tool-sources':'▤','tool-mcdconv':'⬡',main:'▣'};
  const iconHTML=icon=>`<span class="nav-icon" aria-hidden="true">${esc(icon||'◈')}</span>`;
  const sections=workshopSections.map(section=>({title:section.title,section}));
  // A detached category toolbar renders the same tree component as the
  // master toolbar, limited to its own category.
  // Uncategorised tools stay pinned to the top in their curated order; only
  // workshop categories are sorted below them.
  const categoryNodes=sections.slice().sort((a,b)=>a.title.localeCompare(b.title,undefined,{sensitivity:'base'}));
  const nodes=onlySectionId
    ? sections.filter(entry=>entry.section.id===onlySectionId)
    : [...standalone.map(([title,id])=>({title,id})),...categoryNodes];
  if(onlySectionId)document.body.classList.add('forge-category-toolbar');
  if(!onlySectionId&&key==='sidebar-main'){
   let actions=document.getElementById('forge-bake-actions');
   if(!actions){
    actions=document.createElement('div');actions.id='forge-bake-actions';actions.className='forge-bake-actions';
    const flameContours=[
     'M12 3.2c.4 2.4-.8 3.9-2.1 5.4C8.4 10.2 7.2 11.7 7.2 14a4.8 4.8 0 0 0 9.6 0c0-2.5-1.5-4.1-2.9-5.6-.8-.9-1.6-1.8-1.9-3-.4 1.2-1 2.2-1.8 3.2-.4-1.8.5-3.5 1.8-5.4Z',
     'M12 2.4c.5 2.6-.7 4-2 5.5C8.5 9.6 7.2 11.5 7.2 14a4.8 4.8 0 0 0 9.6 0c0-2.7-1.3-4.2-2.8-5.7-.8-.9-1.5-1.8-1.8-3.1-.4 1.2-1 2.1-1.9 3.1-.2-2 .6-3.7 1.7-5.4Z',
     'M11.5 2.8c.2 2.4-1 4-2.2 5.5C7.9 9.9 7.2 11.6 7.2 14a4.8 4.8 0 0 0 9.6 0c0-2.4-1.5-4-2.9-5.5-.9-1-1.7-2-2-3.2-.4 1.1-1 2.1-1.8 3-.3-1.8.5-3.5 1.4-5Z',
     'M12 2c.2 2.2-1.2 4-2.4 5.5C8.2 9.2 7 11.2 7 14a5 5 0 0 0 10 0c0-2.2-1.1-3.7-2.6-5.4-.2 1.7-.8 2.7-1.5 3.5.2-3.2-.4-6.3-.9-10.1Z',
     'M12.5 2.2c.1 2.4-1.1 4.2-2.4 5.7C8.7 9.5 7.5 11.2 7.5 14a4.5 4.5 0 0 0 9 0c0-2-1.2-3.6-2.3-5.1-.2 1.5-.7 2.5-1.5 3.4.6-3.6.1-6.8-.2-10.1Z',
     'M11.2 3c.1 2.1-.9 3.6-2.2 5.2C7.8 9.8 7 11.5 7 14a5 5 0 0 0 10 0c0-2.3-1.4-4-2.8-5.6.1 1.6-.4 2.6-1.2 3.6.4-3.4-.2-6.1-1.8-9Z',
     'M12 2.8c-.1 2.9-1.4 4.3-2.7 5.8C8 10.1 7.2 11.8 7.2 14a4.8 4.8 0 0 0 9.6 0c0-2.2-1.1-3.7-2.4-5.3.1 1.8-.4 2.9-1.2 3.8.4-3.7-.1-6.4-1.2-9.7Z',
     'M12.8 2.2c-.2 2.7-1.2 4.1-2.5 5.7C8.9 9.6 7.5 11.5 7.5 14a4.5 4.5 0 0 0 9 0c0-2.7-1.8-4.5-3-6.2.2 2-.2 3-.9 3.9.1-3.5-.2-6.5.2-9.5Z'
    ];
    const flamePaths=flameContours.map((d,index)=>'<path class="forge-bake-flame-shape forge-bake-flame-'+(index+1)+'" d="'+d+'" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>').join('');
    // Idle state is just a plain ball outline — cut from flame frame 4: its
    // own bulb arc is reused verbatim and closed over the top, so the ball
    // and the flickering frames share the same body geometry.
    const ballSource=flameContours[3];
    const bulbStart=ballSource.indexOf('7 14a');
    const bulbEnd=bulbStart>=0?ballSource.indexOf('c',bulbStart):-1;
    const bulbArc=(bulbStart>=0&&bulbEnd>bulbStart)?ballSource.slice(bulbStart,bulbEnd):'7 14a5 5 0 0 0 10 0';
    const flameBallPath='M'+bulbArc+' 5 5 0 0 0-10 0Z';
    const flameBall='<path class="forge-bake-flame-shape forge-bake-flame-ball" d="'+flameBallPath+'" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>';
    const flameIcon='<svg class="forge-bake-flame" viewBox="0 0 24 24" fill="none" aria-hidden="true" focusable="false">'+flameBall+flamePaths+'</svg>';
    const forgeIcon='<svg class="forge-bake-flame" viewBox="0 0 24 24" fill="none" aria-hidden="true" focusable="false">'+flameBall+flamePaths+'<path d="M6 19h12" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>';
    actions.innerHTML='<button type="button" class="button forge-bake-button" data-forge-bake="profile" title="Bake only the active profile BakeMe folder into a CAK in the game mods folder"><span class="forge-bake-flame-wrap">'+flameIcon+'</span><span class="forge-bake-guide"><span class="forge-bake-label">Bake modpack</span><progress class="forge-bake-progress" max="100" value="0" hidden></progress></span></button><button type="button" class="button primary forge-bake-button" data-forge-bake="launch" title="Bake only the active profile BakeMe folder into mods, then launch WWE 2K26"><span class="forge-bake-flame-wrap">'+forgeIcon+'</span><span class="forge-bake-guide"><span class="forge-bake-label">Bake modpack &amp; Launch</span><progress class="forge-bake-progress" max="100" value="0" hidden></progress></span></button>';
    rail.querySelector('.brand')?.after(actions);
    // The mod manager's easy mode, right under the bake buttons: Your mods.
    // Load mod brings in a ZIP/CAK/native file (each file mapped to the game
    // path its system reads). Under it is the loaded-mod slot: the profile's
    // current modpack by default, or whichever mod Edit swapped in. Only the
    // slot has Rebake. The checkbox only hides a mod from Forge's detection.
    const modsPanel=document.createElement('section');modsPanel.className='forge-sidebar-mods';modsPanel.id='forge-sidebar-mods';
    actions.after(modsPanel);
    // Load mod sits with Bake and Bake & Launch.
    const loadButton=document.createElement('button');loadButton.type='button';
    loadButton.className='button forge-bake-button forge-load-mod-button';loadButton.dataset.modLoad='';
    loadButton.title='Open a ZIP, CAK or game file as the mod you are editing';
    loadButton.innerHTML='<span class="forge-bake-flame-wrap"><svg class="forge-bake-flame forge-load-icon" viewBox="0 0 24 24" fill="none" aria-hidden="true" focusable="false"><path d="M12 15V4m0 0-4.5 4.5M12 4l4.5 4.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/><path d="M5 14v4.5A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5V14" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg></span><span class="forge-bake-guide"><span class="forge-bake-label">Edit mod</span></span><span class="forge-load-editing-icon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" focusable="false"><path d="M12 4v11m0 0-4.5-4.5M12 15l4.5-4.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/><path d="M5 14v4.5A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5V14" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg></span><span class="forge-load-editing"><span class="forge-sidebar-mod-eyebrow">EDITING MOD</span><span class="forge-load-editing-name"></span></span>';
    // Extract to modpack sits on the right of Edit mod while a mod other
    // than the modpack is being edited.
    const loadWrap=document.createElement('div');loadWrap.className='forge-load-wrap';
    const extractButton=document.createElement('button');extractButton.type='button';
    extractButton.className='forge-load-extract';extractButton.hidden=true;
    extractButton.title='Copy this mod\'s files into your profile so Bake modpack puts them in your modpack';
    extractButton.innerHTML='<svg class="forge-load-extract-icon" viewBox="0 0 24 24" fill="none" aria-hidden="true" focusable="false"><path d="M14 4h6v6M20 4l-8.5 8.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/><path d="M18 14v4.5A1.5 1.5 0 0 1 16.5 20h-11A1.5 1.5 0 0 1 4 18.5v-11A1.5 1.5 0 0 1 5.5 6H10" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg><span class="forge-load-extract-pre">Extract</span><span class="forge-load-extract-name"></span><span class="forge-load-extract-post">to modpack</span>';
    loadWrap.append(loadButton,extractButton);actions.append(loadWrap);
    extractButton.addEventListener('click',event=>{
     event.preventDefault();event.stopPropagation();
     const key=loadButton.dataset.editKey||'';
     const row=[...modsPanel.querySelectorAll('.forge-sidebar-mod[data-key]')].find(r=>r.dataset.key===key);
     if(row)extractMod(row);
    });
    loadButton.addEventListener('click',event=>{
     event.preventDefault();event.stopPropagation();if(loadButton.classList.contains('busy'))return;
     pickFile('.zip,.cak,.adefs,.jsfb,.clip,.clips,.mdl,.mcd,.mtls,.dds,.tex,.hkx,.sdb,.tdb,.bk2,.wem,.bnk,.ycl',async file=>{
      const label=loadButton.querySelector('.forge-bake-label');label.textContent='Opening '+file.name+'…';
      try{
       const result=await busy(loadButton,async()=>api('manager-load-mod?name='+encodeURIComponent(file.name),await file.arrayBuffer(),true));
       const kinds=Object.entries(result.categories||{}).map(([k,v])=>k+' ('+v+')').join(', ');
       notify('Loaded '+result.name+': '+result.files+' file'+(result.files===1?'':'s')+(kinds?' · '+kinds:'')+'.');
       await renderSidebarMods();
       loadButton.classList.remove('just-loaded');void loadButton.offsetWidth;loadButton.classList.add('just-loaded');
       if(!/\.cak$/i.test(file.name))await openModWorkshops(result.edit_queue||[]);
      }finally{label.textContent=loadButton.classList.contains('is-editing')?'Edit another mod':'Edit mod';}
     });
    });
    // Each workshop a loaded mod needs, with its files. Up to two open at
    // once; past two, Forge asks for each. Files left show under Files to
    // edit in Your mods until sent to BakeMe, saved as a draft or dismissed.
    const workshopGroups=queue=>{
     const groups=new Map();
     for(const item of queue){if(!item.tool)continue;
      if(!groups.has(item.tool))groups.set(item.tool,{tool:item.tool,title:item.title,items:[]});
      groups.get(item.tool).items.push(item);}
     return [...groups.values()];
    };
    const openWorkshopFor=item=>window.forgeOpenTool(item.tool,{modFile:{package:item.package,target:item.target}},{separate:true});
    const askOpen=group=>new Promise(resolve=>{
     const card=document.createElement('div');card.className='forge-mod-ask';
     const names=group.items.map(i=>i.target.split('/').pop());
     card.innerHTML='<strong>Open '+esc(group.title)+'?</strong><span>'+esc(names.slice(0,3).join(', '))+(names.length>3?' and '+(names.length-3)+' more':'')+'</span><div><button type="button" class="forge-sidebar-mod-action is-hot" data-ask="open">Open</button><button type="button" class="forge-sidebar-mod-action" data-ask="later">Later</button></div>';
     modsPanel.prepend(card);card.scrollIntoView({block:'nearest',behavior:'smooth'});
     card.addEventListener('click',e=>{const b=e.target.closest('[data-ask]');if(!b)return;card.remove();resolve(b.dataset.ask==='open');});
    });
    const openModWorkshops=async queue=>{
     const groups=workshopGroups(queue);
     const unsupported=queue.filter(i=>!i.tool).length;
     if(unsupported)notify(unsupported+' file'+(unsupported===1?' has':'s have')+' no editing workshop yet; '+(unsupported===1?'it goes':'they go')+' into your modpack as loaded.');
     if(!groups.length)return;
     if(groups.length<=2){for(const g of groups)await openWorkshopFor(g.items[0]);return;}
     notify(groups.length+' workshops can edit this mod. Forge will ask for each; the rest wait under Files to edit.');
     for(const g of groups){if(await askOpen(g))await openWorkshopFor(g.items[0]);}
     await renderSidebarMods();
    };
    // Extract file(s) from the mod being edited into the profile's BakeMe,
    // so they go into the profile's modpack on the next Bake modpack.
    const extractMod=r=>task(async()=>{
     const key=r.dataset.key,name=r.querySelector('.forge-sidebar-mod-name').textContent;
     const {files}=await busy(r,()=>api('mod-files',{key}));
     if(!files.length)throw Error('This mod has no files Forge can extract.');
     hubModal('Extract to modpack',`<p class="helper">Copy files from <strong>${esc(name)}</strong> into your profile. They go into your modpack on the next Bake modpack.</p>
      <div class="forge-extract-tools"><label><input type="checkbox" id="forge-extract-all" checked> All files (${files.length})</label><label><input type="checkbox" id="forge-extract-replace"> Replace files already in your profile</label></div>
      <input class="source-search" id="forge-extract-find" placeholder="Find a file…">
      <div class="forge-extract-list">${files.map((f,i)=>`<label class="forge-extract-file${f.in_bakeme?' is-there':''}"><input type="checkbox" data-extract="${i}" checked><code title="${esc(f.path)}">${esc(f.path)}</code><span>${f.in_bakeme?'In profile':prettyBytes(f.bytes)}</span></label>`).join('')}</div>
      <div class="modal-actions"><button class="button primary" id="forge-extract-go">Extract ${files.length} file${files.length===1?'':'s'}</button></div>`,'mod-extract');
     const boxes=[...document.querySelectorAll('[data-extract]')],go=$('#forge-extract-go');
     const update=()=>{const n=boxes.filter(b=>b.checked).length;go.textContent='Extract '+n+' file'+(n===1?'':'s');go.disabled=!n;$('#forge-extract-all').checked=n===boxes.length;};
     $('#forge-extract-all').onchange=e=>{boxes.forEach(b=>{if(!b.closest('label').hidden)b.checked=e.target.checked;});update();};
     boxes.forEach(b=>b.onchange=update);
     $('#forge-extract-find').oninput=e=>{const q=e.target.value.toLowerCase();boxes.forEach((b,i)=>b.closest('label').hidden=!!q&&!files[i].path.toLowerCase().includes(q));};
     bind('forge-extract-go',async()=>{
      const chosen=boxes.filter(b=>b.checked).map(b=>files[Number(b.dataset.extract)].path);
      const all=chosen.length===files.length;
      const res=await api('mod-extract',{key,paths:all?null:chosen,replace:$('#forge-extract-replace').checked});
      await closeModal();
      notify('Extracted '+res.written+' file'+(res.written===1?'':'s')+' to your profile'+(res.skipped.length?' · '+res.skipped.length+' already there, kept yours':'')+'. Bake modpack puts them in your modpack.');
     });
    });
    let modsLoading=false;
    const renderSidebarMods=async()=>{
     if(modsLoading)return;modsLoading=true;
     try{
      const s=await api('manager',undefined,false,true);
      const prof=s.profiles[s.active]||{name:'Profile'};
      const packCak=String(prof.bakeme_bake&&prof.bakeme_bake.cak||'').toLowerCase();
      const packPrefix=(String(prof.name||'')+'-Modpack-').toLowerCase();
      const mods=[...(s.mods_inventory||[]).filter(f=>f.enabled).map(f=>({key:f.loaded&&f.package?'package:'+f.package:'file:'+f.path,path:f.path,
         name:f.name||f.path.replace(/\.cak$/i,''),hidden:!!f.hidden,package:f.loaded?f.package:'',baked:true,
         modpack:packCak?f.path.toLowerCase()===packCak:f.path.toLowerCase().startsWith(packPrefix)})),
       ...(s.loaded_pending||[]).map(p=>({key:'package:'+p.package,path:'',name:p.name,hidden:false,package:p.package,baked:false,modpack:false,inModpack:!!p.in_modpack}))];
      const want=prof.loaded_mod||'';
      let slot=want&&mods.find(m=>m.key===want||(want.startsWith('file:')&&m.path&&('file:'+m.path).toLowerCase()===want.toLowerCase()));
      if(!slot)slot=mods.find(m=>m.modpack)||null;
      // While a mod is being edited, Edit mod looks like the editing slot;
      // hovering it shows Edit another mod.
      {const label=loadButton.querySelector('.forge-bake-label'),nameEl=loadButton.querySelector('.forge-load-editing-name');
       loadButton.classList.toggle('is-editing',!!slot);
       loadButton.dataset.editKey=slot?slot.key:'';
       extractButton.hidden=!slot||!!slot.modpack;
       {const n=extractButton.querySelector('.forge-load-extract-name');if(n)n.textContent=slot?slot.name:'';extractButton.setAttribute('aria-label',slot?'Extract '+slot.name+' to modpack':'Extract to modpack');}
       if(nameEl)nameEl.textContent=slot?slot.name:'';
       if(label&&!loadButton.classList.contains('busy'))label.textContent=slot?'Edit another mod':'Edit mod';}
      const rest=mods.slice().sort((x,y)=>String(x.name).localeCompare(String(y.name),undefined,{sensitivity:'base'}));
      const open=localStorage.getItem('forge-sidebar-mods-open')!=='0';
      const check=r=>r.baked?'<button type="button" class="forge-sidebar-mod-check" data-mod-detect aria-pressed="'+(r.hidden?'false':'true')+'" title="'+(r.hidden?'Hidden from mod detection. Click to detect it again.':'Detected as a source. Click to hide it from mod detection.')+'"></button>':'<span class="forge-sidebar-mod-check is-off" aria-hidden="true"></span>';
      const note=r=>r.baked?'':(r.inModpack?'In your modpack':'Goes into your modpack on the next Bake');
      // The tick box's state in words; clicking it toggles the same way.
      const tag=r=>r.baked?'<button type="button" class="forge-sidebar-mod-tag'+(r.hidden?'':' is-on')+'" data-mod-detect aria-pressed="'+(r.hidden?'false':'true')+'" title="'+(r.hidden?'Disabled: click to enable':'Enabled: click to disable')+'">'+(r.hidden?'DISABLED':'ENABLED')+'</button>':'';
      const attrs=r=>' data-key="'+esc(r.key)+'" data-path="'+esc(r.path)+'" data-package="'+esc(r.package)+'"'+(r.modpack?' data-modpack="1"':'');
      const row=r=>'<div class="forge-sidebar-mod'+(r.hidden?' is-hidden':'')+'"'+attrs(r)+'>'+check(r)+
       '<span class="forge-sidebar-mod-text"><span class="forge-sidebar-mod-name" title="'+esc(r.name)+'">'+esc(r.name)+'</span>'+tag(r)+(note(r)?'<span class="forge-sidebar-mod-note">'+note(r)+'</span>':'')+'</span>'+
       (r===slot?'<button type="button" class="forge-sidebar-mod-action is-current" disabled title="You are editing this mod">Edit mod</button>':'<button type="button" class="forge-sidebar-mod-action" data-mod-edit title="Swap this mod into the loaded mod slot">Edit mod</button>')+'</div>';
      const slotHtml=slot?'<div class="forge-sidebar-mod forge-sidebar-loaded'+(slot.hidden?' is-hidden':'')+'"'+attrs(slot)+'>'+check(slot)+
        '<span class="forge-sidebar-mod-text"><span class="forge-sidebar-mod-eyebrow">EDITING MOD</span><span class="forge-sidebar-mod-name" title="'+esc(slot.name)+'">'+esc(slot.name)+'</span>'+(note(slot)?'<span class="forge-sidebar-mod-note">'+note(slot)+'</span>':'')+'</span>'+
        (slot.modpack?'':'<button type="button" class="forge-sidebar-mod-action is-hot" data-mod-extract title="Copy this mod\'s files into your profile so Bake modpack puts them in your modpack">Extract to modpack</button>')+'</div>'
       :'<div class="forge-sidebar-mod forge-sidebar-loaded is-empty"><span class="forge-sidebar-mod-text"><span class="forge-sidebar-mod-eyebrow">EDITING MOD</span><span class="forge-sidebar-mod-note">Bake your profile to make its modpack</span></span></div>';
      const queue=(s.edit_queue||[]).filter(i=>i.tool);
      const statusText={todo:'To edit',open:'Open in workshop',draft:'Draft saved'};
      const edits=queue.length?'<div class="forge-mod-edits"><div class="forge-mod-edits-head">FILES TO EDIT <span>'+queue.length+'</span></div>'+
       queue.map(i=>'<div class="forge-mod-edit" data-edit-tool="'+esc(i.tool)+'" data-edit-target="'+esc(i.target)+'" data-edit-package="'+esc(i.package)+'"><span class="forge-mod-edit-text"><span class="forge-mod-edit-file" title="'+esc(i.target)+'">'+esc(i.target.split('/').pop())+'</span><span class="forge-mod-edit-where">'+esc(i.title)+' · '+esc(statusText[i.status]||i.status)+'</span></span><button type="button" class="forge-sidebar-mod-action is-hot" data-edit-open>Open</button><button type="button" class="forge-mod-edit-x" data-edit-dismiss title="Remove from this list">×</button></div>').join('')+'</div>':'';
      modsPanel.innerHTML=edits+'<details class="forge-sidebar-mods-group"'+(open?' open':'')+'><summary class="forge-sidebar-mods-head"><span class="rail-label">YOUR MODS</span><span class="forge-sidebar-mods-profile" title="Active profile">'+esc(prof.name)+'</span><span class="forge-sidebar-chevron" aria-hidden="true">⌄</span></summary><div class="forge-sidebar-mods-list">'+
       (rest.length?rest.map(row).join(''):'<div class="forge-sidebar-mods-empty">No mods in your mods folder</div>')+'</div></details>';
      modsPanel.querySelector('details').addEventListener('toggle',e=>localStorage.setItem('forge-sidebar-mods-open',e.target.open?'1':'0'));
     }catch(error){/* No game connected yet: no list. */}
     finally{modsLoading=false;}
    };
    const busy=async(el,work)=>{el.classList.add('busy');try{return await work();}finally{el.classList.remove('busy');}};
    modsPanel.addEventListener('click',event=>{
     const edit=event.target.closest('.forge-mod-edit');
     if(edit){
      const item={tool:edit.dataset.editTool,target:edit.dataset.editTarget,package:edit.dataset.editPackage};
      if(event.target.closest('[data-edit-open]'))task(()=>openWorkshopFor(item));
      else if(event.target.closest('[data-edit-dismiss]'))task(async()=>{await api('mod-edit-dismiss',{target:item.target,package:item.package});await renderSidebarMods();});
      return;
     }
     const r=event.target.closest('.forge-sidebar-mod');if(!r||r.classList.contains('busy'))return;
     const nameEl=event.target.closest('.forge-sidebar-mod-name');
     if(nameEl&&!nameEl.querySelector('input')){
      // Click a name to rename it: Enter or leaving the box saves, Esc cancels.
      const before=nameEl.textContent,input=document.createElement('input');
      input.className='forge-sidebar-mod-rename';input.value=before;input.maxLength=80;
      nameEl.textContent='';nameEl.append(input);input.focus();input.select();
      let done=false;
      // Toolbar windows swallow Escape at the document; catch it first here.
      const keys=e=>{if(document.activeElement!==input)return;
       if(e.key==='Escape'||e.key==='Enter'){e.preventDefault();e.stopImmediatePropagation();finish(e.key==='Enter');}};
      window.addEventListener('keydown',keys,true);
      const finish=save=>{if(done)return;done=true;window.removeEventListener('keydown',keys,true);const value=input.value.trim();
       if(!save||!value||value===before){nameEl.textContent=before;return;}
       nameEl.textContent=value;nameEl.title=value;
       task(async()=>{let res;try{res=await busy(r,()=>api('manager-mod-label',r.dataset.path?{path:r.dataset.path,name:value}:{package:r.dataset.package,name:value}));}
        catch(error){nameEl.textContent=before;throw error;}
        if(res&&res.renamed_file){notify('Modpack renamed in your mods folder: '+res.path);await renderSidebarMods();}});};
      input.addEventListener('keydown',e=>e.stopPropagation());
      input.addEventListener('blur',()=>finish(true));
      input.addEventListener('click',e=>e.stopPropagation());
      return;
     }
     if(event.target.closest('[data-mod-extract]')){extractMod(r);return;}
     if(event.target.closest('[data-mod-edit]')){
      // Swap into the loaded slot; the profile's modpack is stored as the default.
      const button=event.target.closest('[data-mod-edit]'),name=r.querySelector('.forge-sidebar-mod-name').textContent;
      button.textContent='Loading…';r.classList.add('is-loading');
      task(async()=>{
       try{await busy(r,()=>api('manager-loaded-mod',{key:r.dataset.modpack?'':r.dataset.key}));}
       catch(error){button.textContent='Edit mod';r.classList.remove('is-loading');throw error;}
       await renderSidebarMods();
       // The mod being edited shows on Edit mod now: flash it there.
       loadButton.classList.remove('just-loaded');void loadButton.offsetWidth;loadButton.classList.add('just-loaded');
       notify('Editing mod: '+name+'.');
      });
      return;
     }
     if(event.target.closest('[data-mod-rebake]')){
      if(r.dataset.modpack){actions.querySelector('[data-forge-bake="profile"]')?.click();return;}
      task(async()=>{await busy(r,()=>api('manager-mod-rebake',{package:r.dataset.package}));notify('Rebaked '+r.querySelector('.forge-sidebar-mod-name').textContent+' into the mods folder.');await renderSidebarMods();});
      return;
     }
     const check=event.target.closest('[data-mod-detect]');
     if(check){
      const hide=check.getAttribute('aria-pressed')==='true';
      task(async()=>{await busy(r,()=>api('manager-mod-hidden',{path:r.dataset.path,hidden:hide}));await renderSidebarMods();});
     }
    });
    renderSidebarMods();
    window.addEventListener('focus',()=>renderSidebarMods());
    const fallbackIcons=['◉','▦','▷','▱','⬡','◈','◇','◌','◎','▥','≋','▤','✦','＋','⇧','⌕','▣'];
    function smokeIcons(){
     const icons=[...new Set([
      ...Object.values(sectionIcons||{}),
      ...Object.values(directIcons||{}),
      ...fallbackIcons,
      ...[...document.querySelectorAll('.nav-icon')].map(n=>n.textContent.trim()).filter(Boolean)
     ])].filter(Boolean);
     return icons.length?icons:fallbackIcons;
    }
    function spawnSmoke(button){
     const flame=button.querySelector('.forge-bake-flame'); if(!flame||!flame.isConnected) return;
     const wrap=flame.closest('.forge-bake-flame-wrap');if(!wrap)return;
     const rect=flame.getBoundingClientRect();
     const wrapRect=wrap.getBoundingClientRect();
     if(!rect.width||!rect.height||!wrapRect.width||!wrapRect.height) return;
     const icons=smokeIcons();
     const icon=icons[Math.floor(Math.random()*icons.length)];
     const size=11.25+Math.random()*6.75;
     const p=document.createElementNS('http://www.w3.org/2000/svg','svg');
     p.setAttribute('viewBox','0 0 24 24');
     p.setAttribute('aria-hidden','true');
     p.classList.add('forge-bake-smoke-particle',Math.random()<.5?'is-behind':'is-front');
     const t=document.createElementNS('http://www.w3.org/2000/svg','text');
     t.setAttribute('x','12');t.setAttribute('y','17');t.setAttribute('text-anchor','middle');
     t.setAttribute('dominant-baseline','middle');
     t.setAttribute('font-size','16');
     t.setAttribute('font-family','Forge,system-ui,sans-serif');
     t.textContent=icon;
     p.appendChild(t);
     const drift=(Math.random()*64-32).toFixed(1);
     const rise=(88+Math.random()*72).toFixed(1);
     const dur=(7000+Math.random()*3000).toFixed(0);
     const scale=(0.9+Math.random()*0.4).toFixed(2);
     const flameLeft=rect.left-wrapRect.left,flameTop=rect.top-wrapRect.top;
     const maxX=Math.max(0,rect.width-size),maxTop=Math.max(0,rect.height-size);
     const x=flameLeft+size/2+Math.random()*maxX;
     const top=flameTop+maxTop*(0.18+Math.random()*0.42);
     const bottom=wrapRect.height-top-size;
     p.style.cssText=`left:${x.toFixed(1)}px;bottom:${bottom.toFixed(1)}px;width:${size.toFixed(1)}px;height:${size.toFixed(1)}px;--drift:${drift}px;--rise:${rise}px;--scale:${scale};animation-duration:${dur}ms;pointer-events:none;overflow:visible;filter:blur(.25px) drop-shadow(0 1px 2px rgba(0,0,0,.18));`;
     wrap.appendChild(p);
     p.addEventListener('animationend',()=>p.remove(),{once:true});
     setTimeout(()=>{ if(p.isConnected) p.remove(); }, Number(dur)+200);
    }
    let bootReady=false;
    const bootAt=(typeof performance!=='undefined'&&performance.now)?performance.now():Date.now();
    const markReady=(e)=>{
     if(e&&e.isTrusted===false) return;
     const now=(typeof performance!=='undefined'&&performance.now)?performance.now():Date.now();
     if(now-bootAt<400) return;
     bootReady=true;
    };
    ['pointermove','pointerdown','keydown','wheel','touchstart'].forEach(t=>window.addEventListener(t,markReady,{once:true,passive:true,capture:true}));
    // The flame flickers at a fixed cadence and every flicker shows a random
    // contour from 4-8, never the same frame twice in a row. A smoke particle
    // is spawned on every sixth frame change.
    const FLICKER_MS=240;
    actions.querySelectorAll('.forge-bake-button[data-forge-bake]').forEach(button=>{
     let timer=null,lastFrame=0,flickers=0;
     const clearFrame=()=>button.querySelectorAll('.forge-bake-flame-shape.is-live').forEach(shape=>shape.classList.remove('is-live'));
     const flicker=()=>{
      const flame=button.querySelector('.forge-bake-flame');if(!flame||!flame.isConnected)return;
      const options=[4,5,6,7,8].filter(index=>index!==lastFrame);
      lastFrame=options[Math.floor(Math.random()*options.length)];
      clearFrame();
      flame.querySelector('.forge-bake-flame-'+lastFrame)?.classList.add('is-live');
      if(flickers++%2===0)spawnSmoke(button);
     };
     const start=()=>{
      if(timer!==null) return;
      flicker();
      timer=setInterval(flicker,FLICKER_MS);
     };
     const stop=()=>{ if(timer!==null){clearInterval(timer);timer=null;clearFrame();} };
     const tryStart=()=>{ if(bootReady && ((button.matches(':hover')&&(!window.forgeHoverLive||window.forgeHoverLive())) || button.matches(':focus-visible'))) start(); };
     button.addEventListener('pointerenter',()=>{
      if(!bootReady){
       const now=(typeof performance!=='undefined'&&performance.now)?performance.now():Date.now();
       if(now-bootAt>=400) bootReady=true;
      }
      tryStart();
     });
     button.addEventListener('pointermove',()=>{
      if(!bootReady){
       const now=(typeof performance!=='undefined'&&performance.now)?performance.now():Date.now();
       if(now-bootAt>=400) bootReady=true;
      }
      tryStart();
     },{passive:true});
     button.addEventListener('pointerleave',()=>{if(button.dataset.bakeRunning!=='true')stop();});
     button.addEventListener('focusin',()=>{ if(button.matches(':focus-visible')) tryStart(); });
     button.addEventListener('focusout',()=>{if(button.dataset.bakeRunning!=='true')stop();});
     button.addEventListener('forge-bake-start',start);
     button.addEventListener('forge-bake-stop',()=>{if(!button.matches(':hover')&&!button.matches(':focus-visible'))stop();});
     window.addEventListener('pointermove',tryStart,{passive:true});
    });
    actions.addEventListener('click',event=>{
     const button=event.target.closest('[data-forge-bake]');if(!button)return;
     event.preventDefault();event.stopPropagation();
     const buttons=[...actions.querySelectorAll('button')];if(button.disabled)return;buttons.forEach(item=>item.disabled=true);
     task(async()=>{
     let options;
     try{options=await confirmProfileBake(button.dataset.forgeBake==='launch');}
     catch(error){buttons.forEach(item=>item.disabled=false);throw error;}
     if(!options){buttons.forEach(item=>item.disabled=false);return;}
     button.dataset.bakeRunning='true';
     button.dispatchEvent(new Event('forge-bake-start'));
     const guide=button.querySelector('.forge-bake-label'),meter=button.querySelector('.forge-bake-progress');
     if(guide)guide.textContent='Starting BakeMe bake…';
     if(meter){meter.hidden=false;meter.value=0;}
     let polling=true;
     const pollBake=async()=>{
      if(!polling)return;
      try{
       const job=await api('bake-status',undefined,false,true);
       if(polling&&['scanning','packaging','encoding','validating','writing'].includes(job.phase)){
        const pct=Math.max(0,Math.min(100,Number(job.progress)||0));
        const file=job.current?String(job.current).split(/[\\/]/).pop():'';
        if(guide)guide.textContent=(job.message||'Baking')+(file?' · '+file:'')+' · '+pct+'%';
        if(meter){meter.hidden=false;meter.value=pct;}
        button.setAttribute('aria-label',guide?guide.textContent:'Baking '+pct+'%');
       }
      }catch(error){/* Continue polling while the bake request is active. */}
      if(polling)setTimeout(pollBake,500);
     };
      try{
       const request=api(button.dataset.forgeBake==='launch'?'manager-bake-launch':'manager-bake',options);
       pollBake();
       const result=await request;
       const details=`${result.files||0} file${result.files===1?'':'s'} · ${Number(result.bytes||0).toLocaleString()} bytes · ${result.output||result.path||result.cak||'CAK created in mods folder'}`;
       notify((button.dataset.forgeBake==='launch'?'BakeMe CAK created ('+details+'). WWE 2K26 is launching.':
        (result.baked?'BakeMe CAK created ('+details+').':'BakeMe CAK created in the game mods folder.'))+(result.backup?' Backup: '+result.backup:options.backup?' No previous managed profile CAK found to back up.':''));
      }finally{
       polling=false;
       delete button.dataset.bakeRunning;
       button.dispatchEvent(new Event('forge-bake-stop'));
       if(guide)guide.textContent=button.dataset.forgeBake==='launch'?'Bake modpack & Launch':'Bake modpack';
       if(meter){meter.hidden=true;meter.value=0;}
       renderSidebarMods();
       button.removeAttribute('aria-label');buttons.forEach(item=>item.disabled=false);
      }
     });
    });
   }
  }
  tree.innerHTML=nodes.map(entry=>{
   if(entry.id)return `<button type="button" class="nav forge-sidebar-direct" data-open-tool="${esc(entry.id)}">${iconHTML(directIcons[entry.id])}<span class="forge-sidebar-nav-name">${esc(entry.title)}</span></button>`;
   const children=sectionTools(entry.section).sort((a,b)=>a.title.localeCompare(b.title,undefined,{sensitivity:'base'}));
   if(!children.length)return `<button type="button" class="nav forge-sidebar-direct" data-open-direct="section-${esc(entry.section.id)}" data-sidebar-category="${esc(entry.section.id)}">${iconHTML(sectionIcons[entry.section.id])}<span class="forge-sidebar-nav-name">${esc(entry.title)}</span></button>`;
   // A single destination is a direct workshop, not a one-item dropdown.
   // Keep the category title/icon (e.g. Universe Mode), but open the one
   // actual editor. This adapts if new native editors are registered later.
   if(children.length===1)return `<button type="button" class="nav forge-sidebar-direct" data-open-tool="${esc(children[0].id)}" data-sidebar-category="${esc(entry.section.id)}">${iconHTML(sectionIcons[entry.section.id])}<span class="forge-sidebar-nav-name">${esc(entry.title)}</span></button>`;
   const categoryAction=onlySectionId
     ? `<button class="nav forge-sidebar-tool-button forge-sidebar-category-action" type="button" data-main-toolbar="1">☰ Back to the main toolbar</button>`
     : `<button class="nav forge-sidebar-tool-button forge-sidebar-category-action" type="button" data-open-category="${esc(entry.section.id)}">↗ Open ${esc(entry.title)} as its own toolbar</button>`;
   return `<details class="forge-sidebar-workshop-group" data-sidebar-category="${esc(entry.section.id)}"${onlySectionId?' open':''}><summary data-workshop-section="${esc(entry.section.id)}" aria-label="Show tools for ${esc(entry.title)}">${iconHTML(sectionIcons[entry.section.id])}<span class="forge-sidebar-nav-name">${esc(entry.title)}</span><span class="forge-sidebar-chevron" aria-hidden="true">⌄</span></summary><div class="forge-sidebar-workshop-children"><div class="forge-sidebar-tool-list">${children.map(tool=>`<button class="nav forge-sidebar-tool-button" type="button" data-open-tool="${esc(tool.id)}">${esc(tool.title)}</button>`).join('')}</div>${categoryAction}</div></details>`;
  }).join('');
  tree.onclick=e=>{
   // Category headers expand inline; they do not spawn another toolbar.
   const main=e.target.closest('[data-main-toolbar]');
   if(main){e.preventDefault();e.stopPropagation();openWindow('sidebar-main');return;}
   const detach=e.target.closest('[data-open-category]');
   if(detach){e.preventDefault();e.stopPropagation();openWindow('sidebar-section-'+detach.dataset.openCategory);return;}
   const t=e.target.closest('[data-open-tool]');
   if(t){e.preventDefault();openWindow(t.dataset.openTool);return;}
   const direct=e.target.closest('[data-open-direct]');
   if(direct){e.preventDefault();openWindow(direct.dataset.openDirect);}
  };
  updateToolbarState();
 }
 // The main Tools toolbar keeps its categories as inline dropdown menus.
 // A category can still be opened as a separate toolbar from its menu.
 document.addEventListener('click',e=>{
  const local=e.target.closest('#forge-local-tools');if(local)return;
  const cross={'create-move':'tool-add-move','forge-import-create-move':'tool-add-move','forge-import-create-character':'tool-add-character','forge-import-create-belt':'tool-add-belt','content-import-wizard':'tool-imports','import-mod-wizard':'tool-imports','content-models':'tool-models','content-materials':'tool-materials','content-cas-registry':'tool-cas','content-source-libraries':'tool-sources'};
  const content=e.target.closest('[data-content-kind]');if(content){e.preventDefault();e.stopImmediatePropagation();window.forgeShowLocalTool('tool-add-'+content.dataset.contentKind);return;}
  const action=e.target.closest('button');
  if(action&&cross[action.id]){e.preventDefault();e.stopImmediatePropagation();window.forgeShowLocalTool(cross[action.id]);return;}
  // The new alphabetical tree owns its own buttons and <details> toggles.
  if(e.target.closest('#forge-sidebar-tree'))return;
  const category=e.target.closest('.rail [data-workshop-section]'),nav=e.target.closest('.rail .nav');
  if(category&&key==='sidebar-main'){
   // The alphabetical tree owns category dropdowns; this legacy rail is hidden.
   e.preventDefault();e.stopImmediatePropagation();return;
  }
  const id=category?'sidebar-section-'+category.dataset.workshopSection:nav&&fixed[nav.id];if(!id)return;
  e.preventDefault();e.stopImmediatePropagation();openWindow(id);
 },true);
 // The Tools sidebar is the global workshop switcher. It dims already-open
 // workshops and highlights the one hovered in the native desktop host.
 let openedWorkshops=new Set(),hoveredWorkshop='';
 const idFromToolbar=element=>{
  const tool=element.closest('[data-open-tool],[data-local-tool],[data-workshop-section],.rail .nav');
  if(!tool)return null;
  if(tool.dataset.openTool)return canonical(tool.dataset.openTool);
  if(tool.dataset.localTool)return canonical(tool.dataset.localTool);
  if(tool.dataset.workshopSection)return 'sidebar-section-'+tool.dataset.workshopSection;
  return fixed[tool.id]||null;
 };
 function updateToolbarState(){
  // A category opened as its own toolbar leaves the MAIN toolbar menu only.
  // The detached category toolbar keeps its own group visible.
  if(key==='sidebar-main'){
   document.querySelectorAll('#forge-sidebar-tree details[data-sidebar-category]').forEach(group=>{
    group.hidden=openedWorkshops.has('sidebar-section-'+group.dataset.sidebarCategory);
   });
  }
  document.querySelectorAll('[data-open-tool],[data-local-tool],[data-workshop-section],.rail .nav').forEach(b=>{
   const id=idFromToolbar(b);if(!id)return;
   const category=b.dataset.workshopSection;
   const section=category&&workshopSections.find(s=>s.id===category);
   const descendantIds=section?sectionTools(section).map(tool=>tool.id):[];
   const isOpen=openedWorkshops.has(id)||descendantIds.some(tool=>openedWorkshops.has(tool));
   const isHovered=hoveredWorkshop===id||descendantIds.includes(hoveredWorkshop);
   b.classList.toggle('forge-toolbar-open',isOpen);
   b.classList.toggle('forge-toolbar-highlight',isHovered);
   b.setAttribute('data-forge-window-open',isOpen?'true':'false');
  });
 }
 window.forgeWindowRegistry=(openKeys,hovered)=>{
  openedWorkshops=new Set(String(openKeys||'').split('|').filter(Boolean));
  hoveredWorkshop=String(hovered||'');updateToolbarState();
 };
 if(sidebarOnly){
  document.addEventListener('mouseover',e=>{
   if(window.forgeHoverLive&&!window.forgeHoverLive())return;const id=idFromToolbar(e.target);if(id)nativeHost('toolbar-hover:'+id);
  });
  document.addEventListener('mouseout',e=>{
   if(!e.relatedTarget||!e.relatedTarget.closest?.('.rail'))nativeHost('toolbar-leave');
  });
  new MutationObserver(updateToolbarState).observe(document.querySelector('.rail')||document.body,{subtree:true,childList:true});
 }
 document.addEventListener('DOMContentLoaded',()=>task(async()=>{
  try {
  const sections=await api('workshop-sections');workshopSections=sections;buildCatalog(sections);
  if(!key){
   document.body.classList.add('forge-launcher','forge-main-window');
   // The navigation rail lives in its own native window from first launch.
   // Do not duplicate that rail in the main workspace.
   const welcome=document.createElement('section');welcome.className='forge-workshop-welcome';
   welcome.innerHTML='<h1>What would you like to work on?</h1><p>Use the separate Tools sidebar to open independent workshops. Drag their orange snap nodes near another window to attach them.</p><div class="hub-toolbar"><button class="button primary" id="launcher-sidebar">Open tools sidebar</button><button class="button" id="launcher-add">Add something new</button><button class="button" id="launcher-connect">Connect game / manage mods</button></div>';
   document.querySelector('.app>main').append(welcome);
   bind('launcher-sidebar',()=>openWindow('sidebar-main'));bind('launcher-add',()=>openWindow('tool-add'));bind('launcher-connect',()=>openWindow('tool-mods'));
   // Keep the main launcher concise; all original diagnostics stay accessible.
   const rail=document.querySelector('.rail'),advanced=document.createElement('details');advanced.className='forge-launcher-more';advanced.innerHTML='<summary>More tools</summary>';rail.append(advanced);
   for(const id of ['nav-review','nav-source-libraries','nav-live-systems','nav-preview','nav-create-move']){const node=document.getElementById(id);if(node)advanced.append(node);}
   return;
  }
  if(!valid.test(key))return;
  if(sidebarOnly){
   document.body.classList.add('forge-workshop-window','forge-sidebar-only');
   if(key==='sidebar-main'){
    // The original launcher navigation is the canonical main sidebar.
    // Every category and global tool remains accessible in the detached rail.
    document.body.classList.add('forge-launcher');
    buildMainSidebarTree();
    // Ask about a missing bakeMe on startup in the visible Tools window,
    // never in the invisible main WebView host.
    const configured=await api('manager');
    if(configured.needs_bakeme_prompt && typeof askForMissingBakeMe==='function')
      await askForMissingBakeMe();
    else if(!configured.game_path){
      // First-run installation discovery now runs in the background so Forge
      // can render immediately. Preserve the optional bakeMe prompt if it
      // finds a game folder after this sidebar has become ready.
      (async()=>{
       for(let attempt=0;attempt<24;attempt++){
        await new Promise(resolve=>setTimeout(resolve,500));
        const status=await api('status',undefined,false,true);
        if(status.startup?.installation?.phase==='pending')continue;
        const latest=await api('manager',undefined,false,true);
        if(latest.needs_bakeme_prompt&&typeof askForMissingBakeMe==='function')
         await askForMissingBakeMe();
        return;
       }
      })().catch(()=>{});
    }
   }else{
    section=sections.find(s=>s.id===key.slice('sidebar-section-'.length));
    if(!section)throw Error('Unknown sidebar category');
    document.body.classList.add('forge-launcher');
    buildMainSidebarTree(section.id);
   }
   return;
  }
  document.body.classList.add('forge-workshop-window');
  if(key.startsWith('section-')){
   section=sections.find(s=>s.id===key.slice(8));if(!section)throw Error('Unknown workshop');
   const entries=sectionTools(section);renderRail(entries);addSidebarDetachButton();home();
   if(section.id==='props')await showTool('tool-props');
   else if(section.id==='moves')await showTool('tool-moves');
   else if(entries.length===1)await showTool(entries[0].id);
  }else{
   const id=canonical(key),tool=tools.get(id);if(!tool)throw Error('Unknown tool');
   // Single-tool windows have no redundant navigation rail; only section
   // windows and independent sidebar windows display relevant navigation.
   document.body.classList.add('forge-single-tool');
   // The originating window releases its lease as it detaches the tool.
   await showTool(id);
   if(!current){if(window.chrome?.webview)window.chrome.webview.postMessage('close-workshop');else window.close();}
  }
  } catch(error) {document.body.classList.add('forge-window-failed');window.forgeWindowLoadFailed?.(error);throw error;}
  finally {if(!document.body.classList.contains('forge-window-failed'))window.forgeWindowReady?.();}
 }));
 document.addEventListener('click',e=>{
  if(!key||!e.target.closest('#modal-close'))return;
  e.preventDefault();e.stopImmediatePropagation();task(async()=>{
   if(!(await hubDiscard()))return;
   if(window.chrome?.webview)window.chrome.webview.postMessage('close-workshop');else window.close();
  });
 },true);
 document.addEventListener('keydown',e=>{if(key&&e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();}},true);
 window.addEventListener('pagehide',()=>{release?.();channel?.close();});
})();

// Tool categories in the Tools toolbar slide open and closed instead of
// snapping. Clicking again mid-animation reverses it.
(() => {
 const reduced=()=>window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches;
 function play(group,body,opening){
  // Measure first (a pending open still has its temporary 0 height), then
  // stop whatever was running. A closed <details> still reports its content
  // height, so opening from closed starts at 0.
  const from=group.open?body.getBoundingClientRect().height:0;
  group._forgeAnim?.cancel();group._forgeAnim=null;
  body.style.height='';body.style.opacity='';
  // Clip only the bottom edge: the category's side bar sits just outside
  // the list (left and above) and must stay visible while it grows/shrinks.
  body.style.clipPath='inset(-14px -6px 0 -28px)';
  group.dataset.forgeAnim=opening?'opening':'closing';
  const token={};group._forgeToken=token;
  if(opening&&!group.open){
   // Fresh open: lay the tools out invisibly first, then animate once the
   // browser has caught up, so the motion is smooth instead of stuttering.
   body.style.height='0px';body.style.opacity='0';
   group.open=true;
   const to=body.scrollHeight;
   requestAnimationFrame(()=>requestAnimationFrame(()=>{
    if(group._forgeToken!==token)return;
    body.style.height='';body.style.opacity='';
    start(group,body,true,0,to,token);
   }));
   return;
  }
  start(group,body,opening,from,opening?body.scrollHeight:0,token);
 }
 function start(group,body,opening,from,to,token){
  const anim=body.animate([
   {height:from+'px',opacity:opening?(from?1:0):1,transform:opening&&!from?'translateY(-4px)':'none'},
   {height:to+'px',opacity:opening?1:0,transform:opening?'none':'translateY(-4px)'}
  ],{duration:opening?240:190,easing:opening?'cubic-bezier(.2,.7,.2,1)':'cubic-bezier(.4,0,.8,.4)'});
  group._forgeAnim=anim;
  // Keep the list's blurred/faded edges following the changing height.
  const follow=()=>{window.forgeScrollEdgesRefresh?.(false,group);if(group._forgeAnim===anim)requestAnimationFrame(follow);};
  requestAnimationFrame(follow);
  anim.onfinish=()=>{
   if(group._forgeToken!==token)return;
   if(!opening)group.open=false;
   body.style.clipPath='';delete group.dataset.forgeAnim;group._forgeAnim=null;
   requestAnimationFrame(()=>window.forgeScrollEdgesRefresh?.(true));
  };
  anim.oncancel=()=>{if(group._forgeAnim===anim)group._forgeAnim=null;};
 }
 document.addEventListener('click',event=>{
  const summary=event.target.closest?.('.forge-sidebar-workshop-group > summary');
  if(!summary)return;
  const inner=event.target.closest('button,a,input,select');
  if(inner&&inner!==summary&&summary.contains(inner))return;
  const group=summary.parentElement;
  const body=group.querySelector(':scope > .forge-sidebar-workshop-children');
  if(!body||reduced())return;
  event.preventDefault();
  const closing=group.dataset.forgeAnim==='closing';
  play(group,body,!group.open||closing);
 },true);
})();

// Top bar: when the buttons would wrap onto a second line, scale the whole
// bar down instead so it stays on one row (never below 60%).
(function(){
 const MIN=0.6;
 let busy=false;
 function fit(){
  const bar=document.querySelector('.topbar'),actions=bar?.querySelector('.top-actions');
  if(!actions||busy)return;
  busy=true;
  actions.style.zoom='';actions.style.flexWrap='nowrap';
  const cs=getComputedStyle(bar);
  let room=bar.clientWidth-parseFloat(cs.paddingLeft)-parseFloat(cs.paddingRight);
  for(const k of bar.children){
   if(k===actions||k.hidden||getComputedStyle(k).position==='absolute'||getComputedStyle(k).position==='fixed')continue;
   const w=k.getBoundingClientRect().width;if(w)room-=w+(parseFloat(cs.columnGap)||0);
  }
  const need=actions.scrollWidth;
  if(need>room&&room>0){
   const z=Math.max(MIN,Math.floor(room/need*100)/100);
   actions.style.zoom=String(z);
   if(need*z>room)actions.style.flexWrap='';// still too wide at the minimum: allow wrapping
  }else actions.style.flexWrap='';
  requestAnimationFrame(()=>{busy=false;});
 }
 function start(){
  const bar=document.querySelector('.topbar');if(!bar)return;
  fit();
  if(typeof ResizeObserver!=='undefined')new ResizeObserver(()=>fit()).observe(bar);
  window.addEventListener('resize',fit);
  const actions=bar.querySelector('.top-actions');
  if(actions)new MutationObserver(()=>fit()).observe(actions,{childList:true,subtree:true,characterData:true});
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();

// Hover effects only follow the real mouse. When the window moves, resizes,
// or restores, Chromium re-checks what sits under a still pointer and
// flipped hover looks (and their animations) on and off. Instead, the looks
// are held exactly as they were (whatever was hovered stays lit, nothing
// else lights up) until the mouse really moves. Switching pointer input off
// for a moment (the old way) dropped the look and brought it back: a flash.
(function(){
 const root=document.documentElement;let frozenAt=0;
 function live(){
  if(root.classList.contains('forge-hover-live'))return;
  root.classList.add('forge-hover-live');
  document.querySelectorAll('.forge-held-hover').forEach(el=>el.classList.remove('forge-held-hover'));
 }
 function freeze(){
  frozenAt=performance.now();
  if(!root.classList.contains('forge-hover-live'))return;
  // Held first, live off second: the same style either way, no change.
  document.querySelectorAll(':hover').forEach(el=>el.classList.add('forge-held-hover'));
  root.classList.remove('forge-hover-live');
 }
 window.forgeFreezeHover=freeze;
 window.forgeHoverLive=()=>root.classList.contains('forge-hover-live');
 // Movement Chromium makes up after a redraw has no distance; real movement does.
 window.addEventListener('pointermove',e=>{
  if((e.movementX||e.movementY)&&performance.now()-frozenAt>80)live();
 },{capture:true,passive:true});
 window.addEventListener('pointerdown',live,{capture:true,passive:true});
 window.addEventListener('wheel',live,{capture:true,passive:true});
 window.addEventListener('resize',freeze);
 document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible')freeze();});
})();
