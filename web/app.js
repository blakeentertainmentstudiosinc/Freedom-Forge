'use strict';
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const state = {status:null, rows:[], indices:[], offset:0, total:0, selected:new Set(), active:null, detail:null, tab:'profile', changedOnly:false, dirty:false, source:null, pending:0};
let requestNumber=0, detailNumber=0, toastTimer;

async function api(path, body, raw=false, background=false) {
  const opts=body===undefined?{}:{method:'POST',body:raw?body:JSON.stringify(body),headers:raw?{}:{'Content-Type':'application/json'}};
  // Internal UI hint: background status refresh must not show the loading banner.
  if(background)opts.forgeBackground=true;
  const response=await fetch('api/'+path,opts);
  const data=await response.json();
  if(!response.ok) throw Error(data.error||'Operation failed');
  return data;
}
function notify(message,error=false){const el=$('#toast');el.textContent=window.forgeFriendlyText?window.forgeFriendlyText(message):String(message);el.classList.toggle('error',error);el.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.hidden=true,error?7000:3500)}
async function task(fn){if(window.forgeToolsReady)await window.forgeToolsReady;try{state.pending++;document.body.classList.add('busy');await fn()}catch(e){notify(e.message,true);if(typeof previewLoadingState==='function')previewLoadingState(false);if(typeof browserIsOpen==='function'&&browserIsOpen()&&lastPreviewPacket?.type==='definition'&&/^(Loading|Finding)/i.test(lastPreviewPacket.status||'')){const message='Could not load animation: '+(window.forgeFriendlyError?.(e)||e.message);const status=$('#forge-auto-motion-status');if(status)status.textContent=message;previewDefinition({name:lastPreviewPacket.name,animation_name:lastPreviewPacket.animationName},message);}}finally{state.pending--;if(!state.pending)document.body.classList.remove('busy')}}
async function confirmProfileBake(launch=false){
  const status=await api('manager');
  const profile=status.profiles[status.active];
  return new Promise(resolve=>{
    const dialog=document.createElement('dialog');dialog.className='forge-choice';
    const bakeme=status.profile_bakeme||{};
    dialog.innerHTML=`<h2>Are you sure?</h2><p>Bake ${esc(profile.name)}’s BakeMe into a dated modpack in the game mods folder${launch?' and launch WWE 2K26':''}?</p><p class="helper">BakeMe folder: <code>${esc(bakeme.path||'')}</code>${bakeme.linked?' (the BakeMe found on this PC)':''}</p>${bakeme.missing?'<p class="helper">This BakeMe folder is missing. Restore it or reconnect it in Mod Profiles before baking.</p>':''}<label><input type="checkbox" data-bake-backup checked> Back up this profile’s previous modpack from the mods folder, if present</label><p class="helper">Backups are saved in Freedom Forge’s Backups folder.</p><div class="modal-actions"><button class="button" data-bake-cancel>Cancel</button><button class="button primary" data-bake-confirm${bakeme.missing?' disabled':''}>${launch?'Bake modpack &amp; Launch':'Bake modpack'}</button></div>`;
    document.body.append(dialog);
    const done=value=>{dialog.close();dialog.remove();resolve(value);};
    dialog.addEventListener('cancel',event=>{event.preventDefault();done(null);});
    dialog.querySelector('[data-bake-cancel]').onclick=()=>done(null);
    dialog.querySelector('[data-bake-confirm]').onclick=()=>done({backup:dialog.querySelector('[data-bake-backup]').checked,profile:status.active});
    dialog.showModal();dialog.querySelector('[data-bake-cancel]').focus();
  });
}
function count(n){return Number(n).toLocaleString()}
async function acceptDiscard(){if(state.dirty&&!(await settleWorkshopEdits('cam')))return false;state.dirty=false;return true}
function categoryLabel(id){return state.status.categories[id]?.name||'Category '+id}
function typeLabel(ids){if(!ids.length)return 'Unassigned';let label=categoryLabel(ids[0]);if(label.includes('Taunt'))return 'Taunt';if(label.includes('Grapple'))return 'Grapple';if(label.includes('Attack'))return 'Attack';if(label.includes('Diving'))return 'Diving';if(label.includes('Apron'))return 'Apron';if(label.includes('Pin'))return 'Pin';if(label.includes('Submission'))return 'Submission';return label.split(' - ')[0].slice(0,14)}

function updateStatus(s){
  state.status=s;
  if($('#category-count'))$('#category-count').textContent=count(s.categories.length);
  $('#total-count').textContent=count(s.count);$('#stat-moves').textContent=count(s.count);
  for(const id of ['#change-count','#stat-changes'])$(id).textContent=count(s.changed);
  $('#undo').disabled=!s.undo;$('#redo').disabled=!s.redo;
  $('#status-text').textContent=s.changed?`${count(s.changed)} edited moves staged · source preserved`:'Local workspace ready · source preserved';
}
async function loadMoves(){
  const request=++requestNumber;
  const q=new URLSearchParams({q:$('#search').value,category:$('#category-filter').value,changed:state.changedOnly?'1':'0',offset:state.offset});
  const data=await api('moves?'+q);
  if(request!==requestNumber)return;
  state.rows=data.rows;state.indices=data.indices;state.total=data.total;
  if(state.offset&&state.offset>=data.total){state.offset=Math.max(0,Math.floor((data.total-1)/100)*100);return loadMoves()}
  renderMoves();
}
function renderMoves(){
  $('#result-count').textContent=count(state.total)+' results';
  $('#list-caption').textContent=state.changedOnly?'Edited in this session':$('#category-filter').value?categoryLabel(Number($('#category-filter').value)):'All moves';
  $('#move-list').innerHTML=state.rows.map(r=>`<div class="move-row ${state.active===r.index?'active':''}" data-index="${r.index}" role="button" tabindex="0" aria-label="Inspect ${esc(r.name)}"><label class="check-cell"><input type="checkbox" data-check="${r.index}" ${state.selected.has(r.index)?'checked':''} aria-label="Select ${esc(r.name)}"></label><div><div class="move-name">${esc(r.name||'(unnamed move)')}${r.changed?'<i class="edited-dot"></i>':''}</div><div class="move-sub">${esc(r.categories.length?r.categories.slice(0,2).map(categoryLabel).join(' · '):'No category assigned')}${r.categories.length>2?' +'+(r.categories.length-2):''}</div></div><span class="move-id">${esc(r.id??'∅')}</span><span class="badge">${esc(typeLabel(r.categories))}</span></div>`).join('')||'<div class="no-results">No moves match these filters.<br><button class="text-button" id="empty-clear">Clear search and filters</button></div>';
  $('#page-label').textContent=state.total?`${state.offset+1}–${Math.min(state.offset+100,state.total)} of ${count(state.total)}`:'0 moves';
  $('#page-prev').disabled=!state.offset;$('#page-next').disabled=state.offset+100>=state.total;
  $('#select-page').checked=state.rows.length>0&&state.rows.every(r=>state.selected.has(r.index));
  $('#select-page').indeterminate=state.rows.some(r=>state.selected.has(r.index))&&!$('#select-page').checked;
  updateSelection();
}
function updateSelection(){ $('#bulk-bar').hidden=!state.selected.size;$('#selected-count').textContent=count(state.selected.size)+' selected'; }
async function selectMove(index){
  if(state.active===index&&state.detail)return;
  if(!(await acceptDiscard()))return;
  state.active=index;state.detail=null;state.source=null;renderMoves();
  $('#inspector').innerHTML='<div class="empty"><p>Reading move details…</p></div>';
  await loadDetail();
}
async function loadDetail(){
  if(state.active===null)return;
  const n=++detailNumber,index=state.active;
  const detail=await api('detail?index='+index);
  if(n!==detailNumber||index!==state.active)return;
  state.detail=detail;state.dirty=false;state.source=null;renderInspector();
  if(typeof animationFollowMove==='function'&&typeof browserIsOpen==='function'&&browserIsOpen())await animationFollowMove(detail.summary.hash);
}
function field(label,name,value,note=''){return `<label class="field ${name==='name'?'full':''}"><span>${label}</span><input data-profile="${name}" ${name==='name'?'type="text"':'type="number" min="0" max="4294967295" step="1"'} value="${esc(value??'')}" placeholder="${name==='name'?'Absent name':'∅ · absent field'}">${note?`<small>${note}</small>`:''}</label>`}
function inspectorFooter(primary,label='Stage changes'){return `<div class="inspector-foot"><button class="text-button" id="restore-move">Restore this move</button>${primary?`<button class="button primary" id="${primary}">${label}<span>→</span></button>`:'<span class="pending-label">READ ONLY</span>'}</div>`}
function renderInspector(){
  const d=state.detail;if(!d)return;
  const r=d.row,s=d.summary;
  $('#inspector').innerHTML=`<div class="inspector-top"><div class="eyebrow"><span>MOVE INSPECTOR</span><span>${s.changed?'EDITED':'ORIGINAL'}</span></div><h2>${esc(r.name||'(unnamed move)')}</h2><div class="identity"><span class="id-pill">ID ${esc(r.id??'∅')}</span><span>Index ${s.index}</span><span>·</span><span>${s.categories.length} categories</span></div><div class="inspector-actions">${state.tab==='animation'&&window.forgeEditorReturnHistory&&forgeModalHistory.length&&$('#modal').hidden?'<button class="button" id="forge-return-editor">← Back to previous window</button>':''}<button class="button primary" id="cam-preview-animation" ${s.hash?'':'disabled'}>▶ Preview animation</button></div></div><div class="tabs">${[['profile','Profile'],['categories','Categories'],['mapping','Reach & pin'],['animation','Animation'],['raw','Raw']].map(([k,v])=>`<button class="tab ${state.tab===k?'active':''}" data-tab="${k}">${v}</button>`).join('')}</div><div class="inspector-content" id="panel"></div><div id="panel-foot"></div>`;
  $('#cam-preview-animation').onclick=()=>task(previewCamAnimation);
  const panel=$('#panel');
  if(state.tab==='profile'){
    panel.innerHTML=`<div class="section-caption"><span>MOVE DETAILS</span><span>${d.changes.length?d.changes.length+' fields edited':''}</span></div><div class="fields">${field('Display name','name',r.name)}${field('Commentary ID','unk3',r.unk3)}${field('Unlock value','unk8',r.unk8)}${field('Signature value','unk9',r.unk9)}${field('Finisher value','unk10',r.unk10)}<label class="field full"><span>Animation node hash</span><div class="readonly">0x${s.hash||'∅'}</div><small>Full 64-bit identity · preserved when copying reach or pin data.</small></label></div><div class="helper"><b>Stage changes, then export.</b><br>Blank numeric fields preserve absence. Setting a value to 0 stores an explicit zero. These profile values are stored in the source; category eligibility is edited separately.</div>`;
    $('#panel-foot').innerHTML=inspectorFooter('apply-profile');
  }else if(state.tab==='categories'){
    panel.innerHTML=`<div class="section-caption"><span>CATEGORY ELIGIBILITY</span><span>${s.categories.length} selected</span></div><input class="category-search" id="category-search" type="text" placeholder="Find a category…"><div class="category-toolbar"><button class="text-button" id="show-assigned">Show assigned</button><button class="text-button" id="show-all-categories">Show all</button></div><div class="category-grid" id="categories">${state.status.categories.map(c=>`<label class="category-option" data-category-name="${esc(c.name.toLowerCase())}"><input type="checkbox" value="${c.index}" ${s.categories.includes(c.index)?'checked':''}><span>${esc(c.name)}</span><code>${c.index}</code></label>`).join('')}</div>`;
    $('#panel-foot').innerHTML=inspectorFooter('apply-categories');
  }else if(state.tab==='mapping'){
    panel.innerHTML=`<div class="section-caption"><span>REACH ANIMATION</span></div><div class="mapping-card"><span>Source move reference</span><code>${r.unk32?.unk1??'∅ · none'}</code></div><label class="field"><span>Grapple reach move ID</span><input id="reach-direct-id" type="number" min="0" max="65535" value="${r.unk32?.unk1??''}"></label><div class="stack-buttons"><button class="button" id="reach-direct-save">Set reach reference</button><button class="button" id="reach-direct-clear">Clear reach reference</button></div><div class="section-caption"><span>COPY FROM ANOTHER MOVE</span></div><input type="text" id="source-search" class="source-search" placeholder="Search source moves by name or ID…"><div id="source-results"><div class="project-note">Choose a source to copy its reach mapping or pin data.</div></div><div class="helper"><b>Two separate operations.</b><br>Reach copies the source’s stored 16-bit move ID into the reach-reference table. Pin copies the pin vector and nested pin table. Neither operation replaces the animation node hash.</div><div class="stack-buttons"><button class="button primary" id="copy-reach" disabled>Copy reach</button><button class="button" id="copy-pin" disabled>Copy pin data</button></div>`;
    $('#panel-foot').innerHTML=inspectorFooter(null);
  }else if(state.tab==='animation'){
    panel.innerHTML='<div class="project-note">Looking up this move in your animation source…</div>';
    $('#panel-foot').innerHTML=inspectorFooter(null);
    task(()=>showAnimation(s.hash));
  }else{
    panel.innerHTML=`<div class="raw-toolbar"><span>56 fields · unknown names retained</span><button class="text-button" id="copy-raw">Copy JSON</button></div><div class="project-note">Read-only inspection. Integers above JavaScript’s safe range appear as exact decimal strings. Project files and CAM exports preserve them as integers.</div><pre>${esc(JSON.stringify(r,null,2))}</pre>`;
    $('#panel-foot').innerHTML=inspectorFooter(null);
  }
}
async function edit(action,message){
  const status=await api('edit',action);updateStatus(status);state.dirty=false;
  await Promise.all([loadMoves(),loadDetail()]);notify(message||'Changes staged. Your source file is preserved.');
}
// Navigation history is live UI state, not extracted game data or a profile cache.
// Detaching/restoring the actual DOM preserves inputs, scroll offsets and event
// handlers that a serialized innerHTML snapshot would lose.
const forgeModalHistory=[];
function forgeWindowSnapshot(){
  const body=$('#modal-body'),pane=$('.modal'),modal=$('#modal');
  const scroll=body.scrollTop,paneScroll=pane.scrollTop;
  const content=document.createDocumentFragment();
  while(body.firstChild)content.appendChild(body.firstChild);
  return {content,title:$('#modal-title').textContent,view:modal.dataset.forgeView||'',
    section:modal.dataset.forgeSection||'',key:modal.dataset.forgeKey||'',
    contentClick:body.onclick,scroll,paneScroll,
    paneClass:pane.className,paneStyle:pane.style.cssText,
    record:typeof recordUI==='undefined'?null:{family:recordUI.family,lockedFamily:recordUI.lockedFamily,
      workshop:recordUI.workshop,path:[...recordUI.path],index:recordUI.index,selected:new Set(recordUI.selected)}};
}
function showModal(title,html){
  const modal=$('#modal'),pane=$('.modal'),body=$('#modal-body');
  const nextView=window.forgeOpeningView||(typeof hub!=='undefined'?hub.view:'main')||'main';
  const nextKey=nextView+'|'+title;
  if(!modal.hidden&&modal.dataset.forgeKey&&modal.dataset.forgeKey!==nextKey){
    forgeModalHistory.length=0;
    forgeModalHistory.push(forgeWindowSnapshot());
    // A single previous window is retained.
    
  }
  const enteringNewView=modal.dataset.forgeKey!==nextKey;
  window.forgeResetModalGeometry?.();pane.classList.remove('wide-modal');
  $('#modal-title').textContent=title;body.innerHTML=html;
  if(enteringNewView){body.scrollTop=0;pane.scrollTop=0;}
  modal.dataset.forgeView=nextView;modal.dataset.forgeKey=nextKey;
  modal.dataset.forgeSection=(typeof hub!=='undefined'?hub.workshopSection||'':'');
  modal.hidden=false;$('#modal-close').focus();
}
async function closeModal({restore=true}={}){
  if(typeof hubDiscard==='function'&&!(await hubDiscard()))return;
  const modal=$('#modal'),pane=$('.modal'),body=$('#modal-body');
  if(restore&&forgeModalHistory.length){
    if(typeof stopAnimationPreview==='function'&&hub.view==='preview')stopAnimationPreview();
    const previous=forgeModalHistory.pop();
    body.replaceChildren(previous.content);body.onclick=previous.contentClick;
    $('#modal-title').textContent=previous.title;
    pane.className=previous.paneClass;pane.style.cssText=previous.paneStyle;
    modal.dataset.forgeView=previous.view;modal.dataset.forgeSection=previous.section;
    modal.dataset.forgeKey=previous.key;
    if(typeof hub!=='undefined'){
      hub.view=previous.view;hub.workshopSection=previous.section||null;
    }
    if(previous.record&&typeof recordUI!=='undefined'){
      Object.assign(recordUI,previous.record);
    }
    modal.hidden=false;
    if(typeof markWorkshopNav==='function')markWorkshopNav(previous.view);
    requestAnimationFrame(()=>{if(!modal.hidden){body.scrollTop=previous.scroll;pane.scrollTop=previous.paneScroll;}});
    return;
  }
  forgeModalHistory.length=0;
  if(typeof stopAnimationPreview==='function'&&hub.view==='preview')stopAnimationPreview();
  if(typeof hub!=='undefined'){hub.view='';hub.workshopSection=null;}
  modal.hidden=true;modal.dataset.forgeKey='';window.forgeResetModalGeometry?.();
  document.querySelectorAll('.nav').forEach(el=>el.classList.remove('active'));
  $('#nav-library').classList.add('active');
}
window.forgeWindowHistory=forgeModalHistory;

// Animation editing is part of the Move Library inspector. Keep a live
// snapshot of the preview (including its controls and scroll position) so
// Return restores the actual window rather than Move Library Home.
async function openMoveAnimationInLibrary(index){
  if(!Number.isInteger(index)||index<0)throw Error('This animation is not linked to a CAM move.');
  if(typeof hubDiscard==='function'&&!(await hubDiscard()))return;
  const modal=$('#modal');
  if(!modal.hidden){
    forgeModalHistory.length=0;
    forgeModalHistory.push(forgeWindowSnapshot());
    
    modal.hidden=true;
    // The editor now lives in Move Library, not in the hidden preview modal.
    if(typeof hub!=='undefined'){hub.view='';hub.workshopSection=null;}
  }
  window.forgeEditorReturnHistory=forgeModalHistory.length>0;
  state.tab='animation';state.changedOnly=false;
  $('#search').value='';$('#category-filter').value='';
  state.offset=Math.floor(index/100)*100;
  await loadMoves();
  if(state.active===index&&state.detail)renderInspector();
  else await selectMove(index);
  $('#inspector').scrollTop=0;
  document.querySelectorAll('.nav').forEach(el=>el.classList.toggle('active',el.id==='nav-library'));
}
window.openMoveAnimationInLibrary=openMoveAnimationInLibrary;


const prettyName={name:'Display name',unk3:'Commentary ID',unk8:'Unlock value',unk9:'Signature value',unk10:'Finisher value',categories_flag:'Category words',unk32:'Reach table',unk12:'Pin vector',unk52:'Pin table'};
function displayValue(v){return v===null?'∅ · absent':typeof v==='string'?v:JSON.stringify(v,null,2)}
function diffHTML(f){return `<div class="review-field"><label>${esc(prettyName[f.field]||f.field)} <span style="color:#666e88">${esc(f.field)}</span></label><div class="diff-values"><div><small>ORIGINAL</small>${esc(displayValue(f.before))}</div><div class="after"><small>STAGED</small>${esc(displayValue(f.after))}</div></div></div>`}
async function showReview(){
  const review=await api('review');
  $('#nav-review').classList.add('active');$('#nav-library').classList.remove('active');
  showModal('Review your changes',`<p class="review-intro">${review.moves.length} moves changed against <b>${esc(state.status.source)}</b>. Export validates every field and optional value after rebuilding the CAM file.</p>${review.moves.length?review.moves.map(m=>`<div class="review-move"><div class="review-heading"><strong>${esc(m.summary.name)}</strong><span>ID ${esc(m.summary.id)} · ${m.fields.length} fields</span></div>${m.fields.map(diffHTML).join('')}</div>`).join(''):'<div class="empty"><h2>Your source is intact.</h2><p>Stage an edit to see its before and after values here.</p></div>'}<div class="modal-actions"><button class="button" id="review-project">Save project</button><button class="button primary" id="review-export">Export verified CAM ↗</button></div>`);
}
async function download(endpoint,filename){
  if(state.dirty){notify('Stage the changes in your editing panel before saving or exporting.',true);return}
  $('#status-text').textContent=endpoint==='export'?'Building CAM and verifying every decoded field…':'Saving your staged project…';
  const response=await fetch('api/'+endpoint);
  if(!response.ok){const error=await response.json();throw Error(error.error)}
  const saved=response.headers.get('X-Forge-Saved-Path');await response.arrayBuffer();
  if(saved)notify('Saved '+decodeURIComponent(saved));
  updateStatus(state.status);
  notify(endpoint==='export'?'CAM exported. All decoded fields passed verification.':'Project saved. Reopen it with the same source CAM.');
}
async function openBatch(){
  if(!state.selected.size){notify('Select moves using the checkboxes first.');return}
  const ids=[...state.selected];
  showModal(`Edit categories · ${count(ids.length)} moves`,`<p class="review-intro">Add or remove a category across your selected moves. Existing unrelated categories and bits remain intact. You can undo each operation.</p><label class="field"><span>Category</span><select id="batch-category">${state.status.categories.map(c=>`<option value="${c.index}">${c.index} · ${esc(c.name)}</option>`).join('')}</select></label><div class="pill-row">${ids.slice(0,8).map(i=>`<span class="badge">Index ${i}</span>`).join('')}${ids.length>8?`<span class="badge">+ ${ids.length-8} more</span>`:''}</div><div class="modal-actions"><button class="button" id="batch-remove">Remove category</button><button class="button primary" id="batch-add">Add category →</button></div>`);
  $('#batch-add').onclick=()=>task(async()=>{if(!(await acceptDiscard()))return;await edit({kind:'categories',indices:ids,add:[Number($('#batch-category').value)]},'Category added to selected moves.');closeModal()});
  $('#batch-remove').onclick=()=>task(async()=>{if(!(await acceptDiscard()))return;await edit({kind:'categories',indices:ids,remove:[Number($('#batch-category').value)]},'Category removed from selected moves.');closeModal()});
}
function debounce(fn,delay=200){let timer;return(...a)=>{clearTimeout(timer);timer=setTimeout(()=>task(()=>fn(...a)),delay)}}
$('#search').addEventListener('input',debounce(async()=>{state.offset=0;await loadMoves()}));
$('#category-filter').onchange=()=>task(async()=>{state.offset=0;await loadMoves()});
$('#category-toggle').onclick=()=>$('#filter-panel').hidden=!$('#filter-panel').hidden;
function clearFilters(){state.changedOnly=false;state.offset=0;$('#search').value='';$('#category-filter').value='';return loadMoves()}
$('#clear-filters').onclick=()=>task(clearFilters);
$('#move-list').addEventListener('click',e=>{
  if(e.target.closest('#empty-clear')){task(clearFilters);return}
  if(e.target.closest('.check-cell'))return;
  const row=e.target.closest('[data-index]');if(row)task(()=>selectMove(Number(row.dataset.index)));
});
$('#move-list').addEventListener('keydown',e=>{if((e.key==='Enter'||e.key===' ')&&e.target.classList.contains('move-row')){e.preventDefault();task(()=>selectMove(Number(e.target.dataset.index)))}});
$('#move-list').addEventListener('change',e=>{const k=e.target.dataset.check;if(k!==undefined){e.target.checked?state.selected.add(Number(k)):state.selected.delete(Number(k));renderMoves()}});
$('#select-page').onchange=e=>{for(const r of state.rows)e.target.checked?state.selected.add(r.index):state.selected.delete(r.index);renderMoves()};
$('#clear-selection').onclick=()=>{state.selected.clear();renderMoves()};
$('#batch-categories').onclick=()=>task(openBatch);
$('#page-prev').onclick=()=>task(async()=>{state.offset=Math.max(0,state.offset-100);await loadMoves();$('#move-list').scrollTop=0});
$('#page-next').onclick=()=>task(async()=>{state.offset+=100;await loadMoves();$('#move-list').scrollTop=0});
$('#nav-review').onclick=()=>task(showReview);$('#nav-library').onclick=()=>closeModal({restore:false});
$('#modal-close').onclick=closeModal; // Background clicks do not dismiss a workshop.
$('#inspector').addEventListener('click',e=>{if(e.target.closest('#forge-return-editor'))task(async()=>{await closeModal();window.forgeEditorReturnHistory=false;});});
$('#export').onclick=()=>task(()=>download('export','CAMMoveData_FORGE.jsfb'));
if($('#profile-save'))$('#profile-save').onclick=()=>task(async()=>{const r=await api('profile-save',{kind:'cam'});notify(`Sent to ${r.profile_name} BakeMe: ${r.native_path}`);});
if($('#profile-draft'))$('#profile-draft').onclick=()=>task(async()=>{const r=await api('profile-draft',{kind:'cam'});notify(`Draft saved: ${r.path}`);});
// A Forge project is now a native ADEF, not an unrelated CAM JSON draft.
$('#save-project').onclick=()=>task(async()=>{
  if(state.dirty||hub.dirty||hub.animationDrafts.size)throw Error('Apply staged editor changes before saving an ADEF project.');
  const status=await api('animations');
  if(status.phase!=='ready'){
    notify('Open an ADEF project first, then save a native .adefs copy.');
    await animationSetup();return;
  }
  await hubDownload('save-adef-project',(status.source||'wwe').replace(/\.adefs$/i,'_FORGE.adefs'));
});
$('#discard-all').onclick=()=>task(async()=>{
  const sources=await api('editable-sources');
  const names=['move','animation','game data','database'].filter((n,i)=>[state.status?.changed,hub.animationChanged||hub.animationDrafts.size,hub.dataChanged,hub.databaseChanged][i]);
  if(!names.length&&!state.dirty&&!hub.dirty&&!propsDirty){notify('There are no staged changes to discard.');return}
  if(!confirm('Discard all unsaved edits across Forge?\n\n'+(names.length?'Staged: '+names.join(', ')+'.\n':'')+'This restores loaded source data. Nothing will be saved or exported.'))return;
  const result=await api('discard',{scope:'all'});
  if(result.cam)updateStatus(result.cam);
  state.dirty=false;hub.dirty=false;propsDirty=false;hub.animationChanged=0;hub.animationDrafts.clear();hub.dataChanged=false;hub.databaseChanged=false;
  if(state.active!==null&&state.active>=state.status.count)state.active=state.status.count?0:null;
  await loadMoves();if(state.active!==null)await loadDetail();
  if(!$('#modal').hidden)closeModal();
  notify('Edits discarded. All loaded source files are unchanged.');
});

$('#modal-body').addEventListener('click',e=>{if(e.target.closest('#review-export'))task(()=>download('export','CAMMoveData_FORGE.jsfb'));if(e.target.closest('#review-project'))task(()=>download('project','Freedom_Forge.forge.json'))});
async function history(redo){if(!(await acceptDiscard()))return;updateStatus(await api(redo?'redo':'undo',{}));await Promise.all([loadMoves(),loadDetail()]);notify(redo?'Edit reapplied.':'Edit undone.')}
$('#undo').onclick=()=>task(()=>history(false));$('#redo').onclick=()=>task(()=>history(true));
$('#open-project').onclick=()=>task(async()=>{
  const s=await api('animations');
  if(!s.codec_ready||!s.platform_supported){
    notify('Connect the verified ADEF codec first. Your current files will not be replaced.');
    await animationSetup();return;
  }
  if(['decoding','indexing'].includes(s.phase))throw Error('Finish indexing the current ADEF first.');
  $('#project-file').click();
});
$('#cam-file').onchange=e=>task(async()=>{
  const f=e.target.files[0];if(!f)return;
  if(state.status.changed&&!confirm('Discard staged move edits and open another source? Cancel keeps your edits.')){e.target.value='';return}
  if(!(await acceptDiscard())){e.target.value='';return}
  updateStatus(await api('open?name='+encodeURIComponent(f.name),await f.arrayBuffer(),true));
  state.active=null;state.detail=null;state.offset=0;state.selected.clear();$('#search').value='';$('#category-filter').value='';state.changedOnly=false;
  document.querySelectorAll('.collection').forEach(el=>el.classList.toggle('selected',el.dataset.filter==='all'));
  $('#inspector').innerHTML='<div class="empty"><h2>Choose your next move.</h2><p>Select a move to inspect its details.</p></div>';
  await loadMoves();if(state.rows.length)await selectMove(state.rows[0].index);notify('Source opened. '+count(state.status.count)+' moves loaded.');e.target.value='';
});
$('#project-file').onchange=e=>task(async()=>{
  const f=e.target.files[0];if(!f)return;
  try{
    if(!/\.adefs$/i.test(f.name))throw Error('Select a native .adefs project file, not a JSON draft.');
    if(!(await acceptDiscard())||!(await hubDiscard()))return;
    const old=await api('animations');
    if((old.changed_states||hub.animationDrafts.size)&&!confirm('Discard staged animation edits and uncommitted ADEF drafts? Cancel keeps your edits.'))return;
    await api('open-adef?name='+encodeURIComponent(f.name),await f.arrayBuffer(),true);
    hub.animationOffset=null;hub.animationChanged=0;hub.animationDrafts.clear();
    notify('ADEF project opened. Decoding and indexing its definitions…');
    await animationSetup();pollAnimation();
  }finally{e.target.value='';}
});
$('#inspector').addEventListener('input',e=>{
  if(e.target.matches('[data-profile],#categories input'))state.dirty=true;
  if(e.target.id==='category-search'){const q=e.target.value.toLowerCase();document.querySelectorAll('.category-option').forEach(el=>el.hidden=!el.dataset.categoryName.includes(q)&&!el.querySelector('input').value.includes(q))}
  if(e.target.id==='source-search')searchSources(e.target.value);
});
const searchSources=debounce(async q=>{
  const data=await api('moves?q='+encodeURIComponent(q));
  if(!$('#source-results')||$('#source-search').value!==q)return;
  state.source=null;$('#copy-reach').disabled=true;$('#copy-pin').disabled=true;
  $('#source-results').innerHTML=data.rows.slice(0,15).map(r=>`<button class="source-result" data-source="${r.index}" data-source-id="${r.id??''}"><strong>${esc(r.name)}</strong><span>ID ${esc(r.id??'∅')} · #${r.index}</span></button>`).join('')||'<div class="project-note">No matching source moves.</div>';
});
$('#inspector').addEventListener('click',e=>task(async()=>{
  const tab=e.target.closest('[data-tab]');if(tab){if(!(await acceptDiscard()))return;state.tab=tab.dataset.tab;renderInspector();return}
  const source=e.target.closest('[data-source]');if(source){state.source=Number(source.dataset.source);document.querySelectorAll('.source-result').forEach(el=>el.classList.toggle('selected',el===source));$('#copy-reach').disabled=source.dataset.sourceId===''||Number(source.dataset.sourceId)>65535;$('#copy-pin').disabled=false;return}
  if(e.target.closest('#apply-profile')){
    const fields={};
    for(const input of document.querySelectorAll('[data-profile]')){
      let value=input.value;
      if(input.dataset.profile!=='name'){if(!input.checkValidity())throw Error('Profile values must be whole numbers from 0 to 4294967295.');value=value.trim()===''?null:Number(value)}
      else if(value===''&&state.detail.row.name===null)value=null;
      if(value!==state.detail.row[input.dataset.profile])fields[input.dataset.profile]=value;
    }
    if(!Object.keys(fields).length){state.dirty=false;notify('No profile changes to stage.');return}
    await edit({kind:'profile',indices:[state.active],fields});
  }
  if(e.target.closest('#apply-categories')){
    const selected=[...document.querySelectorAll('#categories input:checked')].map(el=>Number(el.value)),before=state.detail.summary.categories;
    await edit({kind:'categories',indices:[state.active],add:selected.filter(k=>!before.includes(k)),remove:before.filter(k=>!selected.includes(k))});
  }
  if(e.target.closest('#show-assigned'))document.querySelectorAll('.category-option').forEach(el=>el.hidden=!el.querySelector('input').checked);
  if(e.target.closest('#show-all-categories')){$('#category-search').value='';document.querySelectorAll('.category-option').forEach(el=>el.hidden=false)}
  if(e.target.closest('#reach-direct-save'))await edit({kind:'reach-reference',move_id:Number($('#reach-direct-id').value),indices:[state.active]});
  if(e.target.closest('#reach-direct-clear'))await edit({kind:'reach-reference',move_id:null,indices:[state.active]});
  if(e.target.closest('#copy-reach')||e.target.closest('#copy-pin')){if(state.source===null)return;await edit({kind:e.target.closest('#copy-reach')?'reach':'pin',source:state.source,indices:[state.active]})}
  if(e.target.closest('#restore-move')){if(!(await acceptDiscard()))return;await edit({kind:'restore',indices:[state.active]},'Move restored to this source’s original values.')}
  if(e.target.closest('#copy-raw')){await navigator.clipboard.writeText(JSON.stringify(state.detail.row,null,2));notify('Inspection JSON copied.');}
  if(e.target.closest('#setup-animation'))await animationSetup();
  const member=e.target.closest('[data-node-hash]');
  if(member){
   // Switching animations (including Back) keeps what the reader is looking
   // at in the same place on screen, even when content above or below grows.
   let scroller=null;for(let el=$('#panel');el;el=el.parentElement){const o=getComputedStyle(el).overflowY;if((o==='auto'||o==='scroll')&&el.scrollHeight>el.clientHeight){scroller=el;break;}}
   const variants=()=>[...document.querySelectorAll('#animation-routing .rt-variant')];
   const view=scroller?.getBoundingClientRect().top||0;
   let anchor=member.closest('.rt-variant');
   if(!anchor)anchor=variants().find(v=>v.getBoundingClientRect().bottom>view)||null;
   const index=anchor?variants().indexOf(anchor):-1,offset=anchor?anchor.getBoundingClientRect().top:0;
   const top=scroller?.scrollTop||0,range=scroller?Math.max(1,scroller.scrollHeight-scroller.clientHeight):1;
   const restore=()=>{
    if(!scroller)return;
    const again=index>=0?variants()[index]:null;
    if(again){scroller.scrollTop+=again.getBoundingClientRect().top-offset;return;}
    // No matching row: keep the same share of the scrollable height.
    scroller.scrollTop=top/range*Math.max(1,scroller.scrollHeight-scroller.clientHeight);
   };
   const hold=new MutationObserver(restore);const panel=$('#panel');if(panel&&scroller)hold.observe(panel,{childList:true,subtree:true});
   try{await showAnimation(member.dataset.nodeHash);}finally{restore();requestAnimationFrame(restore);setTimeout(()=>{restore();hold.disconnect();},300);}
  }
}));
document.addEventListener('keydown',e=>{
  const editing=e.target.matches('input,textarea,select');
  if(e.key==='Escape'){closeModal();return}
  if(e.key==='/'&&!editing){e.preventDefault();$('#search').focus()}
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='z'&&!editing){e.preventDefault();task(()=>history(e.shiftKey))}
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();if(!$('#modal').hidden){if(typeof hubSave==='function')task(hubSave);return}task(()=>download('project','Freedom_Forge.forge.json'))}
});
window.addEventListener('beforeunload',e=>{if(window.forgeClipExportBusy||window.forgeMoveBuildBusy||window.forgeGuidedSaving||window.forgeImportSaving){e.preventDefault();e.returnValue='';return;}if(window.forgeClosingWithoutSave)return;if(state.status?.changed||state.dirty||(typeof forgeHasUnsaved==='function'&&forgeHasUnsaved())){e.preventDefault();e.returnValue=''}});
task(async()=>{
  const initial=await api('status');updateStatus(initial);
  $('#category-filter').innerHTML='<option value="">All categories</option>'+state.status.categories.map(c=>`<option value="${c.index}">${c.index} · ${esc(c.name)}</option>`).join('');
  await loadMoves();
  pollClipAccess();
  // Start on a familiar real move without filtering the rest of the source.
  const featured=await api('moves?q='+encodeURIComponent("World's Strongest Slam 4"));
  if(state.rows.length&&state.active===null&&(typeof browserIsOpen!=='function'||!browserIsOpen()))await selectMove(featured.rows[0]?.index??state.rows[0]?.index);
  async function refreshInstalledSource(){
    try{
      if(!state.pending&&!state.dirty&&!state.status?.changed){
        const current=await api('status',undefined,false,true);
        if(current.count!==state.status?.count||current.source!==state.status?.source||current.sha256!==state.status?.sha256){updateStatus(current);await loadMoves();}
      }
    }catch(error){/* Keep the existing workspace usable during discovery. */}
    // Discovery checks are passive; once the native CAM is loaded there is
    // no reason to request a full move status every 1.5 seconds.
    setTimeout(refreshInstalledSource,state.status?.source==='CAMMoveData.jsfb'?20000:750);
  }
  refreshInstalledSource();
});

function forgeReviewSaveChanges(){
  // Keep the window open when the user cancels a file picker.
  if(hub.dirty&&hub.view==='clip-lab'){$('#author-save')?.click();return;}
  if(hub.dirty||propsDirty||state.dirty){notify('Stage your edits, then use Save project or Export in this editor. Forge will stay open.',true);return;}
  task(async()=>{
    if(hub.animationDrafts.size||hub.animationChanged){
      const key=hub.animationDrafts.keys().next().value;
      const offset=key?Number(key.split(':').pop()):hub.animationOffset;
      const node=Number.isInteger(offset)?await api('animation-node?offset='+offset):null;
      const moveIndex=node?.moves?.find(m=>Number.isInteger(m.index))?.index;
      if(Number.isInteger(moveIndex))await openMoveAnimationInLibrary(moveIndex);
      else notify('This edited definition is not linked to a CAM move. Export its JSON from your definition source.',true);
    }else if(hub.dataChanged)await showRecords();
    else if(hub.databaseChanged)await showDatabases();
    else if(hub.materialChanged)await showMaterials();
    else await showReview();
    notify('Review your edits and choose Save project or Export. Forge will stay open.');
  });
}

// 0.8.24 layout manager: track the *visible rail*, constrain dragged windows
// to the usable workspace, and let user-set sizes scale when WebView2 resizes.
(function(){
  const backdrop=document.getElementById('modal');
  const modal=backdrop?.querySelector('.modal');
  const head=modal?.querySelector('.modal-header');
  const rail=document.querySelector('.rail');
  const workbench=document.querySelector('.workbench');
  const catalog=workbench?.querySelector('.catalog');
  if(!backdrop||!modal)return;
  let resizingModal=false, resizingCatalog=false, raf=0;
  const clamp=(v,lo,hi)=>Math.max(lo,Math.min(v,Math.max(lo,hi)));
  const railRight=()=>rail&&getComputedStyle(rail).display!=='none'
    ?Math.max(0,Math.round(rail.getBoundingClientRect().right)):0;
  function layout(){
    raf=0;
    const offset=railRight();
    if(document.documentElement.style.getPropertyValue('--forge-rail-width')!==offset+'px')
      document.documentElement.style.setProperty('--forge-rail-width',offset+'px');
    if(backdrop.hidden)return;
    if(modal.style.position==='absolute'){
      const bounds=backdrop.getBoundingClientRect();
      if(!bounds.width||!bounds.height)return;
      const pad=8, maxWidth=Math.max(120,bounds.width-pad*2);
      const maxHeight=Math.max(140,bounds.height-pad*2);
      // Percent widths/heights follow desktop resizing. Pixel values created
      // by CSS drag-resize are clamped; they never spill across the sidebar.
      if(modal.getBoundingClientRect().width>maxWidth)
        modal.style.width=maxWidth+'px';
      if(modal.getBoundingClientRect().height>maxHeight)
        modal.style.height=maxHeight+'px';
      const r=modal.getBoundingClientRect();
      const x=clamp(parseFloat(modal.style.left)||0,pad,bounds.width-r.width-pad);
      const y=clamp(parseFloat(modal.style.top)||0,pad,bounds.height-r.height-pad);
      modal.style.left=x+'px';modal.style.top=y+'px';
    }
  }
  function schedule(){if(!raf)raf=requestAnimationFrame(layout)}
  window.forgeResetModalGeometry=()=>{
    for(const key of ['position','margin','left','top','width','height','maxWidth','maxHeight'])
      modal.style[key]='';
    modal.classList.remove('forge-maximized');
    schedule();
  };
  // Workshop windows are docked to the workspace. Header dragging is disabled.
  // The native CSS resize grip sets pixel dimensions. Convert them to a
  // percentage only after a user's resize so manually sized editors respond
  // proportionally to future outer-window changes.
  modal.addEventListener('pointerdown',e=>{
    if(e.button!==0||e.target.closest('.modal-header'))return;
    const r=modal.getBoundingClientRect();
    resizingModal=e.clientX>=r.right-25&&e.clientY>=r.bottom-25;
  });
  catalog?.addEventListener('pointerdown',e=>{
    const r=catalog.getBoundingClientRect();
    resizingCatalog=e.button===0&&e.clientX>=r.right-25;
  });
  window.addEventListener('pointerup',()=>{
    if(resizingModal){
      resizingModal=false;
      const host=backdrop.getBoundingClientRect(),r=modal.getBoundingClientRect();
      if(host.width&&host.height){
        modal.style.width=(100*r.width/host.width)+'%';
        modal.style.height=(100*r.height/host.height)+'%';
        schedule();
      }
    }
    if(resizingCatalog){
      resizingCatalog=false;
      const w=workbench.getBoundingClientRect().width;
      if(w)catalog.style.width=clamp(100*catalog.getBoundingClientRect().width/w,20,75)+'%';
    }
  });
  window.addEventListener('pointercancel',()=>{resizingModal=false;resizingCatalog=false;});
  window.addEventListener('resize',schedule);
  if(typeof ResizeObserver!=='undefined'){
    const observer=new ResizeObserver(schedule);
    if(rail)observer.observe(rail);
    observer.observe(backdrop);
    if(workbench)observer.observe(workbench);
  }
  schedule();
})();
