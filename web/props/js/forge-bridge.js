// Freedom Forge integration: use the existing Matches/Prop Profiles controls.
// No duplicate "Forge files" sidebar panel, no game-file copying or CAK cache.
import { S, on, emit } from './state.js';
import * as store from './store.js';
import {configureForgeProfile as configureSceneProfile} from './store.js';
import {configureForgeProfile as configurePropProfile} from './profiles.js';
import * as matches from './matches.js';
import * as profiles from './profiles.js';
import * as physics from './physics.js';
import { readPropSet, writePropSet, envForFile } from './propset.js';
import { toast } from './toast.js';

const apiPath='../api/';
let sources={installed:[],rows:[]};
let baseline='', currentName='PropsSet_Custom.jsfb';
const serial=()=>store.snapshot();
const send=value=>{if(parent!==window)parent.postMessage({forge:true,...value},location.origin);};
const request=async(path,options)=>{
  const r=await fetch(apiPath+path,{...options,signal:AbortSignal.timeout(30000)});
  if(!r.ok){let reason;try{reason=(await r.json()).error;}catch{}throw Error(reason||`${path}: HTTP ${r.status}`);}
  return r;
};
function sourceRoute(row){
  const query=new URLSearchParams({origin:row.source==='cak'?'cak':row.source==='profile'?'profile':'game',path:row.path});
  if(row.source==='cak'){query.set('archive',row.archive);query.set('id',row.id);}
  return 'props-source?'+query;
}
function updateDirty(){send({type:'dirty',dirty:serial()!==baseline});}
function markSaved(){baseline=serial();updateDirty();}
function chooseGameRow(name){
  const rows=(sources.rows||[]).filter(r=>r.path.replaceAll('\\','/').split('/').at(-1).toLowerCase()===name.toLowerCase());
  rows.sort((a,b)=>({profile:0,cak:1,loose:2}[a.source]??3)-({profile:0,cak:1,loose:2}[b.source]??3)||
    ((a.archive||'').toLowerCase().includes('bakedfile03.cak')?0:1)-((b.archive||'').toLowerCase().includes('bakedfile03.cak')?0:1)||
    (a.archive||'').localeCompare(b.archive||'')||a.path.localeCompare(b.path));
  return rows[0];
}
async function refreshSources(){
  sources=await(await request('props-files')).json();
  matches.setSourceResolver(async name=>{
    const row=chooseGameRow(name);
    if(!row){if(sources.pending)throw Error('Game archive discovery is still running. This PropsSet is not available yet; retry when discovery finishes.');throw Error(`No matching installed source was discovered for ${name}. Select an available file under Found PropsSet JSFBs.`);}
    return new Uint8Array(await(await request(sourceRoute(row))).arrayBuffer());
  });
  populateMatchSelector();
}
export async function setupForgeSources(){
  // Source and scene state must follow Forge's active profile, not a global
  // IndexedDB store shared across every mod profile.
  const active=await(await request('props-profiles')).json();
  const id=String(active.profile||'default');
  configureSceneProfile(id);configurePropProfile(id);
  matches.configure({db:'ppg-matches-'+id,folder:false});
  window.__forgeProfileBakeMe=true;
  await refreshSources();
  if(sources.pending){
    // Catalog discovery never blocks the 3D scene or the existing match selector.
    void (async()=>{
      for(let i=0;i<300&&sources.pending;i++){
        await new Promise(resolve=>setTimeout(resolve,1000));
        try{await refreshSources();}catch(e){console.warn('Prop catalog discovery',e);}
      }
    })();
  }
}
function populateMatchSelector(){
  const select=document.querySelector('#match-select');if(!select)return;
  const current=select.value;
  for(const option of select.options){
    if(!option.value||option.value.startsWith('forge-source:'))continue;
    const available=!!chooseGameRow(option.value+'.jsfb');
    option.disabled=!available;
    option.dataset.forgeAvailability=available?'':sources.pending?'Loading sources':'Unavailable';
    option.textContent=matches.matchName(option.value)+(available?'':' · '+option.dataset.forgeAvailability);
    option.title=available?'Installed native PropsSet':sources.pending?'Looking in your game archives':'No matching installed PropsSet; use a discovered native file';
  }
  select.querySelector('optgroup[data-forge-sources]')?.remove();
  const group=document.createElement('optgroup');group.label='Found PropsSet JSFBs';group.dataset.forgeSources='true';
  for(const [index,row] of (sources.rows||[]).entries()){
    const option=document.createElement('option');option.value='forge-source:'+encodeURIComponent(JSON.stringify({source:row.source,path:row.path,archive:row.archive||'',id:row.id??-1}));
    const basename=row.path.replaceAll('\\','/').split('/').at(-1);
    option.textContent=basename+(row.source==='profile'?' · current profile BakeMe':row.source==='cak'?` · ${row.archive}`:' · loose file');
    group.append(option);
  }
  select.append(group);
  if([...select.options].some(o=>o.value===current))select.value=current;
}
async function loadSource(row){
  physics.settleNow();
  if(serial()!==baseline&&!confirm('Replace the current prop scene? Save your edits to BakeMe first.'))return false;
  const bytes=new Uint8Array(await(await request(sourceRoute(row))).arrayBuffer());
  const parsed=readPropSet(bytes),name=row.path.replaceAll('\\','/').split('/').at(-1);
  if(S.match)await matches.saveNow({settle:true});
  S.match=null;S.profile=null;
  store.checkpoint();S.props=[];S.unknownLines=[];S.selected.clear();S.nextId=1;
  for(const item of parsed.items)store.addProp(item,{jsfb:item.jsfb});
  currentName=name;S.jsfb={name,...parsed.file};S.env=envForFile(name);
  store.changed();emit('selection');emit('match',{file:null,env:S.env});emit('env');
  markSaved();toast('Opened '+name);return true;
}
export async function saveNativeToBakeMe(name=null){
  physics.settleNow();
  if(S.profile)throw Error('Save this prop profile first, or select a native PropsSet to save a JSFB.');
  const file=name||S.jsfb?.name||(S.match?matches.fileName(S.match):currentName);
  if(!/^PropsSet_[\w-]+\.jsfb$/i.test(file))throw Error('Select a native PropsSet before saving.');
  const bytes=writePropSet({props:S.props,unknownLines:S.unknownLines,file:S.jsfb});
  const response=await request('props-save?name='+encodeURIComponent(file),{method:'POST',body:bytes});
  const result=await response.json();
  markSaved();toast('Saved '+file+' to active profile BakeMe/Environment/PropsSet');
  send({type:'saved',path:result.relative_path});return result;
}
async function detectForgeProfiles(){
  try{
    const data=await(await request('props-profiles')).json();
    const existing=new Set(await profiles.list());
    const additions=[];
    for(const row of data.rows||[]){
      if(existing.has(row.name))continue; // Never overwrite an edited browser profile.
      const body=await(await request('props-profile-source?path='+encodeURIComponent(row.path))).text();
      additions.push(new File([body],row.name,{type:'text/plain'}));existing.add(row.name);
    }
    if(additions.length){await profiles.upload(additions);toast(`Found ${additions.length} prop profile${additions.length===1?'':'s'} in the active profile`);}
  }catch(e){console.warn('Profile autodiscovery',e);}
}
export async function initForgeBridge(){
  baseline=serial();currentName=S.jsfb?.name??currentName;
  populateMatchSelector();
  const select=document.querySelector('#match-select');
  if(select){
    select.addEventListener('change',event=>{
      if(!select.value.startsWith('forge-source:'))return;
      event.stopImmediatePropagation();
      let identity;try{identity=JSON.parse(decodeURIComponent(select.value.slice('forge-source:'.length)));}catch{return;}
      const row=sources.rows.find(r=>r.source===identity.source&&r.path===identity.path&&(r.archive||'')===identity.archive&&(r.id??-1)===identity.id);
      if(!row)return;
      const value=select.value;
      loadSource(row).then(accepted=>{
        if(accepted)queueMicrotask(()=>{if(select.isConnected)select.value=value;});
        else select.value=S.match||'';
      }).catch(e=>{select.value=S.match||'';toast(e.message,{error:true});send({type:'error',message:e.message});});
    },true);
  }
  // Reuse the existing export/save UI. This compact indication is not a second file panel.
  const status=document.querySelector('#match-status');
  if(status){
    const setHint=()=>{
      if(!status.isConnected||S.profile)return;
      const hint=document.createElement('span');hint.id='forge-bakeme-destination';hint.className='muted';
      hint.textContent=' · Save JSFB → current profile BakeMe/Environment/PropsSet';
      status.querySelector('#forge-bakeme-destination')?.remove();status.append(hint);
    };
    on('match-status',()=>queueMicrotask(setHint));
    on('match',()=>queueMicrotask(setHint));
    queueMicrotask(setHint);
  }
  window.addEventListener('message',event=>{
    if(event.origin===location.origin&&event.source===parent&&event.data?.forge&&event.data.type==='props-save')
      saveNativeToBakeMe().catch(e=>{toast(e.message,{error:true});send({type:'error',message:e.message});});
  });
  on('props',updateDirty);
  on('match',()=>{currentName=S.jsfb?.name??currentName;markSaved();});
  void detectForgeProfiles();
  // Start with the first real installed match set when no working scene exists.
  if(!S.match&&!S.jsfb&&!S.props.length&&!S.unknownLines.length){
    const match=matches.MATCHES.find(m=>chooseGameRow(m.file+'.jsfb'));
    if(match){try{await matches.openMatch(match.file);markSaved();}catch(e){console.warn('Initial prop scene',e);}}
  }
  send({type:'ready'});updateDirty();
}
