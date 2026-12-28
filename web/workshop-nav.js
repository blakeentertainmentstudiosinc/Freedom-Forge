'use strict';
let workshopSections=[];
const workshopToolNames={universe:'Universe mode',moves:'Move settings',clips:'Create a move',preview:'Animation preview',props:'3D prop designer',textures:'Texture lab',files:'Browse game files',databases:'Asset databases',cak:'CAK archives',hash:'Hash calculator'};
async function openWorkshopTool(tool){
  if(!(await hubDiscard()))return;
  const actions={universe:()=>showUniverse(),moves:()=>closeModal(),clips:()=>showClipLab(),preview:()=>showAnimationPreview(),props:()=>showPropDesigner(),textures:()=>showTextureLab(),files:()=>showAssets(),databases:()=>showDatabases(),cak:()=>showAssets(),hash:()=>showHashes()};
  if(!actions[tool])throw Error('Unknown workshop tool');
  const section={universe:'universe',clips:'moves',preview:'moves',props:'props'}[tool]||'files';
  const readiness=window.forgeWorkshopReadiness?.(section);
  if(readiness&&!readiness.ready)throw Error(readiness.reason);
  await actions[tool]();
}
function markWorkshopNav(view){
  const family=typeof recordUI!=='undefined'?recordUI.family:null;
  const direct={universe:'universe',animations:'moves','clip-lab':'moves',preview:'moves',props:'props',assets:'files',databases:'files','cak-inspector':'files','adef-trace':'files'};
  const section=view==='data'?workshopSections.find(s=>s.families.includes(family))?.id:direct[view]||hub.workshopSection;
  // Moves and animations live in the Move Library workspace, not a second sidebar category.
  document.querySelectorAll('[data-workshop-section]').forEach(el=>{const selected=el.dataset.workshopSection===section;el.classList.toggle('active',selected);if(selected)el.setAttribute('aria-current','page');else el.removeAttribute('aria-current');});
}
async function setupWorkshopNav(){
  workshopSections=await api('workshop-sections');
  const container=$('#workshop-sidebar');
  if(!container)return;
  container.innerHTML=workshopSections.filter(s=>s.id!=='moves').map(s=>`<button class="nav workshop-nav" data-workshop-section="${s.id}" title="${esc(s.description)}"><span class="nav-icon">${({characters:'◉',moves:'▦',entrances:'▷',arenas:'▱',props:'⬡',presentation:'◈',championships:'◇',teams:'◌',universe:'◎',mygm:'▥',matches:'≋',files:'▤'})[s.id]}</span><span class="workshop-nav-title">${esc(s.title)}</span><span class="workshop-nav-state" aria-hidden="true"></span></button>`).join('');
  container.onclick=e=>{const b=e.target.closest('[data-workshop-section]');if(b){if(b.dataset.workshopSection==='files'){task(showAssets);return;}const readiness=window.forgeWorkshopReadiness?.(b.dataset.workshopSection);if(readiness&&!readiness.ready){notify(readiness.reason,true);return;}task(()=>b.dataset.workshopSection==='universe'?showUniverse():showWorkshops(b.dataset.workshopSection));}};
}
function updateWorkshopReadiness(){
 for(const el of document.querySelectorAll('[data-workshop-section]')){
  const r=window.forgeWorkshopReadiness?.(el.dataset.workshopSection)||{ready:false,reason:'Loading workshop module…'};
  el.classList.toggle('workshop-offline',!r.ready);el.setAttribute('aria-disabled',String(!r.ready));
  const badge=el.querySelector('.workshop-nav-state');if(badge)badge.textContent=r.ready?'':'Offline';
  if(!r.ready)el.title=r.reason;
 }
}
window.addEventListener('forge-readiness',updateWorkshopReadiness);
let forgeWorkshopSourceProbe=null;
async function updateWorkshopSources(){
 // A hidden workshop needs no repeated full catalog lookup. Workshop menus
 // hydrate their own sources on opening, independent of this sidebar status.
 if(typeof hub==='undefined'||hub.view!=='tools'||document.querySelector('#modal')?.hidden)return;
 if(forgeWorkshopSourceProbe)return forgeWorkshopSourceProbe;
 forgeWorkshopSourceProbe=(async()=>{try{
  const rows=await api('workshops',undefined,false,true);
  for(const el of document.querySelectorAll('[data-workshop-section]')){
   const section=workshopSections.find(s=>s.id===el.dataset.workshopSection);
   const r=window.forgeWorkshopReadiness?.(section?.id);if(!r?.ready)continue;
   const relevant=rows.filter(w=>section?.families.includes(w.family));
   const loading=relevant.some(w=>w.pending&&!w.sources?.length);
   el.classList.toggle('workshop-loading',loading);
   const badge=el.querySelector('.workshop-nav-state');if(badge)badge.innerHTML=loading?'<span class="activity-spinner" aria-hidden="true"></span>':'';
   el.setAttribute('aria-busy',String(loading));
   el.title=loading?'Loading game sources. You can open this workshop while discovery continues.':section?.description||'';
  }
 }catch(error){/* A status probe must not block navigation. */}
 })().finally(()=>{forgeWorkshopSourceProbe=null;});
 return forgeWorkshopSourceProbe;
}
setInterval(()=>{updateWorkshopReadiness();void updateWorkshopSources();},10000);
setupWorkshopNav().then(()=>{updateWorkshopReadiness();void updateWorkshopSources();}).catch(e=>notify(e.message,true));
