'use strict';
// Live systems: the script extender. Game memory is read only while this view is open
// (locked values are held by the server until unlocked or Forge closes).
// ── Script extender: live editing of known values (engine/script_extender.py) ──
let forgeExtTimer=null,forgeExtCatalog=null,forgeExtDrag=null;
const FORGE_EXT_FIELDS=[['stamina','Stamina',1000,1],['health1','Health 1',100,1],['health2','Health 2',100,1],['health3','Health 3',100,1],['recovery','Recovery ×',5,0.05],['drain','Drain ×',5,0.05]];
const FORGE_EXT_GROUPS=[['Stamina',['stamina']],['Health',['health1','health2','health3']],['Multipliers',['recovery','drain']]];
function forgeExtStop(){if(forgeExtTimer){clearInterval(forgeExtTimer);forgeExtTimer=null;}}
function forgeExtenderCard(){return `
    <div id="ext-card">
      <p class="review-intro">Edits values whose location is known from the game's code: wrestler stamina and health, stamina multipliers, the 165 option values, and the game's director actions. <b>This writes to the running game.</b> Use in offline matches only.</p>
      <div class="tool-card"><div class="section-caption">Script extender</div>
      <div id="ext-status" class="helper" aria-live="polite">Checking…</div>
      <div class="hub-toolbar"><button class="button primary" id="ext-install">Install with game loader</button><button class="button" id="ext-remove">Remove</button><button class="button" id="ext-refresh">Refresh</button></div>
      </div>
      <div class="tool-card"><div class="section-caption">Scripts</div>
      <p class="helper" id="ext-scripts-note"></p>
      <div id="ext-scripts" class="ext-script-list mod-boxes"></div>
      <p class="helper" id="ext-scripts-folder"></p></div>
      <div class="tool-card"><div class="section-caption">Wrestlers in the current match</div>
      <div class="hub-toolbar"><button class="button small" id="ext-fill">Fill everyone</button><button class="button small" id="ext-nodrain">Stamina drain off (all)</button><button class="button small" id="ext-reset-mult">Multipliers back to ×1</button><button class="button small" id="ext-unlock">Unlock all</button></div>
      <div id="ext-match"></div></div>
      <div class="tool-card"><details id="ext-options-box"><summary>Game options (165) — sliders and switches</summary>
        <div class="hub-toolbar"><label class="field"><span>Search options</span><input id="ext-option-search" type="text" autocomplete="off" placeholder="stamina, reversal, AI_ …"></label><button class="button" id="ext-options-load">Read from game</button></div>
        <div id="ext-options" class="hub-table" style="max-height:460px"></div></details></div>
      <div class="tool-card"><details id="ext-actions-box"><summary>Director actions (119) — switch the game's own scripted actions off</summary>
        <p class="helper">The director runs these on game events: commentary lines, ring announcer, crowd, music, camera effects. Untick one and the game no longer runs it. Needs the extender loaded in the game; changes apply within a second.</p>
        <div class="hub-toolbar"><label class="field"><span>Search actions</span><input id="ext-action-search" type="text" autocomplete="off" placeholder="comm, crowd, music …"></label></div>
        <div id="ext-actions" class="hub-table" style="max-height:460px"></div></details></div>
    </div>`;}
async function forgeExtenderInit(){
  forgeExtStop();
  if(!forgeExtCatalog)forgeExtCatalog=await api('extender-catalog');
  let status=null,optionValues=null;
  const send=(path,body)=>api(path,body,false,true);
  function paintStatus(s){
    const el=$('#ext-status');if(!el)return;
    const parts=[];
    if(s.error)parts.push(s.error);
    else if(!s.running)parts.push('WWE 2K26 is not running.');
    else parts.push('Game running (PID '+s.pid+')'+(s.loaded?' · extender loaded':' · extender not loaded (value editing still works; director actions need it)'));
    if(!s.game_connected)parts.push('No game folder connected: choose it in Mod profiles.');
    else if(!s.loader_present)parts.push('The game loader is not installed, so the extender cannot start with the game.');
    else parts.push(s.installed?(s.up_to_date?'Installed: starts with the game.':'Installed, but an older copy: close the game and install again.'):'Not installed in the game folder yet.');
    if(s.locks.length)parts.push(s.locks.length+' value(s) locked.');
    el.textContent=parts.join(' ');
    paintScripts(s);
    $('#ext-install').disabled=!s.game_connected||!s.loader_present||s.running||(s.installed&&s.up_to_date);
    $('#ext-remove').disabled=!s.installed||s.running;
  }
  function paintScripts(s){
    const el=$('#ext-scripts');if(!el)return;
    const on=s.scripts.filter(x=>x.enabled).length;
    $('#ext-scripts-note').textContent=on+' of '+s.scripts.length+' on. '+(s.loaded&&s.installed&&!s.up_to_date?'The game is running an older copy of the extender: close the game and install again, then switches apply.':s.loaded?'A switch applies in the running game within a second.':s.running?'The extender is not loaded in this game, so switches apply the next time the game starts with it.':'Switches apply when the game starts.');
    $('#ext-scripts-folder').textContent='Script files: '+s.scripts_folder+'. Values inside a script are edited in the file and read when the script is switched on.';
    const key=JSON.stringify(s.scripts);
    if(el.dataset.key===key)return;
    el.dataset.key=key;
    el.innerHTML=s.scripts.map(x=>'<label class="mod-box'+(x.enabled?' on':'')+'" title="'+esc(x.name)+'"><input type="checkbox" data-ext-script="'+esc(x.name)+'" '+(x.enabled?'checked':'')+'>'+
      '<span class="ext-script-text"><strong>'+esc(x.title)+(x.uses_hooks||(x.hooks&&x.hooks.length)?' <span class="ext-hook-tag" title="This script hooks game functions">HOOK</span>':'')+'</strong><span class="ext-script-about">'+esc(x.description||'No description in the file.')+'</span>'+hookLine(x)+'</span></label>').join('')||'<p class="helper">No scripts found.</p>';
  }
  // what the extender in the running game says each script has hooked
  function hookLine(x){
    if(!x.hooks){return x.uses_hooks?'<span class="ext-script-hooks">Hooks game functions. The list shows here while the game runs with the extender.</span>':'';}
    if(!x.hooks.length)return x.uses_hooks&&x.enabled?'<span class="ext-script-hooks">No hooks in place right now.</span>':'';
    const show=x.hooks.slice(0,4).map(h=>'<span class="ext-hook'+(h.state==='in place'?' on':'')+'" title="'+(h.kind==='code'?'Changes game code. Only in place while a match is running.':'Swaps a pointer in the game\'s action table. Stays in place.')+'">'+esc(h.name)+' · '+(h.kind==='code'?'game code':'pointer')+' · '+(h.state==='in place'?'in place':'waiting for a match')+'</span>').join('');
    return '<span class="ext-script-hooks">'+show+(x.hooks.length>4?'<span class="ext-hook">+'+(x.hooks.length-4)+' more</span>':'')+'</span>';
  }
  function paintMatch(s){
    const el=$('#ext-match');if(!el)return;
    if(!s.wrestlers.length){el.innerHTML='<p class="helper">'+(s.build_ok?'No match in progress. Values appear here once a match starts.':'Start the game to edit live values.')+'</p>';return;}
    const locked=new Set(s.locks);
    if(el.dataset.slots!==s.wrestlers.map(w=>w.slot).join(',')){
      el.dataset.slots=s.wrestlers.map(w=>w.slot).join(',');
      el.innerHTML='<div class="hub-table" style="max-height:none"><table><thead><tr><th>Slot</th>'+FORGE_EXT_FIELDS.map(f=>'<th>'+esc(f[1])+'</th>').join('')+'<th>Lock</th></tr></thead><tbody>'+
        s.wrestlers.map(w=>'<tr><td>'+w.slot+(w.slot===0?' · you':'')+'</td>'+FORGE_EXT_FIELDS.map(f=>w[f[0]]===undefined?'<td>—</td>':
          '<td><input type="range" min="0" max="'+f[2]+'" step="'+f[3]+'" data-ext-slot="'+w.slot+'" data-ext-field="'+f[0]+'" style="width:100%;padding:0"><br><small data-ext-readout="'+w.slot+':'+f[0]+'"></small></td>').join('')+
          '<td>'+FORGE_EXT_GROUPS.map(g=>'<label style="display:block;white-space:nowrap"><input type="checkbox" data-ext-lock="'+w.slot+'" data-ext-fields="'+g[1].join(',')+'"> '+esc(g[0])+'</label>').join('')+'</td></tr>').join('')+'</tbody></table></div>';
    }
    for(const w of s.wrestlers)for(const f of FORGE_EXT_FIELDS){
      const key=w.slot+':'+f[0],input=el.querySelector('[data-ext-slot="'+w.slot+'"][data-ext-field="'+f[0]+'"]'),out=el.querySelector('[data-ext-readout="'+key+'"]');
      if(!input||w[f[0]]===undefined)continue;
      if(forgeExtDrag!==key)input.value=w[f[0]];
      if(out)out.textContent=(f[3]<1?'×'+Number(forgeExtDrag===key?input.value:w[f[0]]).toFixed(2):String(Math.round(forgeExtDrag===key?input.value:w[f[0]])))+(locked.has(key)?' · locked':'');
    }
    el.querySelectorAll('[data-ext-lock]').forEach(box=>{box.checked=box.dataset.extFields.split(',').every(f=>locked.has(box.dataset.extLock+':'+f));});
  }
  function paintOptions(){
    const el=$('#ext-options');if(!el)return;
    if(!optionValues){el.innerHTML='<p class="helper">Choose Read from game (at the main menu or later) to load the current values.</p>';return;}
    const words=$('#ext-option-search').value.toLowerCase().split(/\s+/).filter(Boolean);
    const rows=forgeExtCatalog.options.filter(o=>words.every(w=>o.name.toLowerCase().includes(w)));
    el.innerHTML='<table><thead><tr><th>Option</th><th>Kind</th><th style="width:45%">Value</th></tr></thead><tbody>'+rows.map(o=>{
      const v=optionValues[o.name],slider=o.group!=='settings'&&o.kind==='u8'&&v>=0&&v<=100;
      return '<tr><td>'+esc(o.name)+'</td><td>'+(o.group==='settings'?'menu option':o.group==='balance'?'balancing':'advanced')+'</td><td>'+(v===null||v===undefined?'—':
        slider?'<input type="range" min="0" max="100" step="1" value="'+v+'" data-ext-option="'+esc(o.name)+'" style="width:75%;padding:0"> <span>'+v+'</span>':
        '<input type="number" step="1" value="'+v+'" data-ext-option="'+esc(o.name)+'" style="width:110px">')+'</td></tr>';}).join('')+'</tbody></table>';
  }
  function paintActions(s){
    const el=$('#ext-actions');if(!el)return;
    const off=new Set(s.blocked),words=$('#ext-action-search').value.toLowerCase().split(/\s+/).filter(Boolean);
    const rows=forgeExtCatalog.actions.filter(a=>words.every(w=>(a.name+' '+a.group).toLowerCase().includes(w)));
    el.innerHTML='<table><thead><tr><th>Runs</th><th>Action</th><th>Group</th><th>Arguments</th></tr></thead><tbody>'+rows.map(a=>
      '<tr><td><input type="checkbox" data-ext-action="'+esc(a.name)+'" '+(off.has(a.name)?'':'checked')+'></td><td>'+esc(a.name)+(off.has(a.name)?' <span class="error-text">· off</span>':'')+'</td><td>'+esc(a.group)+'</td><td>'+esc(a.args||'—')+'</td></tr>').join('')+'</tbody></table>';
  }
  function paint(s,all){status=s;paintStatus(s);paintMatch(s);if(all)paintActions(s);}
  async function refresh(all){paint(await send('extender-status'),all);}
  const card=$('#ext-card');
  // sliders: write while dragging, at most one request in flight per value
  const pending=new Map();
  async function push(key,path,body){
    if(pending.has(key)){pending.set(key,[path,body]);return;}
    pending.set(key,null);
    try{await send(path,body);}catch(e){notify(e.message,true);}
    const next=pending.get(key);pending.delete(key);
    if(next)push(key,next[0],next[1]);
  }
  card.addEventListener('input',e=>{
    const t=e.target;
    if(t.dataset.extField){const key=t.dataset.extSlot+':'+t.dataset.extField;forgeExtDrag=key;
      push(key,'extender-set',{slot:Number(t.dataset.extSlot),field:t.dataset.extField,value:Number(t.value)});
      const out=card.querySelector('[data-ext-readout="'+key+'"]');if(out)out.textContent=Number(t.max)<=5?'×'+Number(t.value).toFixed(2):t.value;}
    else if(t.dataset.extOption&&t.type==='range'){optionValues[t.dataset.extOption]=Number(t.value);t.nextElementSibling.textContent=t.value;
      push('o:'+t.dataset.extOption,'extender-option',{name:t.dataset.extOption,value:Number(t.value)});}
    else if(t.id==='ext-option-search')paintOptions();
    else if(t.id==='ext-action-search'&&status)paintActions(status);
  });
  card.addEventListener('change',e=>{
    const t=e.target;
    if(t.dataset.extField){forgeExtDrag=null;}
    else if(t.dataset.extLock)task(async()=>{await api('extender-lock',{slot:Number(t.dataset.extLock),fields:t.dataset.extFields.split(','),on:t.checked});await refresh(false);});
    else if(t.dataset.extOption&&t.type==='number')task(async()=>{const r=await api('extender-option',{name:t.dataset.extOption,value:Number(t.value)});optionValues[r.name]=r.value;notify(r.name+' = '+r.value);});
    else if(t.dataset.extScript)task(async()=>{const r=await api('extender-script',{name:t.dataset.extScript,enabled:t.checked});status.scripts=r.scripts;paintScripts(status);
      notify(t.dataset.extScript+(t.checked?' switched on.':' switched off.')+(status.loaded&&(status.up_to_date||!status.installed)?'':' It applies when the game next starts.'));});
    else if(t.dataset.extAction)task(async()=>{const r=await api('extender-action',{name:t.dataset.extAction,blocked:!t.checked});status.blocked=r.blocked;paintActions(status);
      notify(t.dataset.extAction+(t.checked?' is back on.':' switched off.')+(status.loaded?'':' It applies once the extender is loaded in the game.'));});
  });
  card.addEventListener('pointerup',()=>{forgeExtDrag=null;});
  async function everyone(changes){
    if(!status||!status.wrestlers.length)throw Error('No match in progress.');
    for(const w of status.wrestlers)for(const [field,value] of changes)if(w[field]!==undefined)await api('extender-set',{slot:w.slot,field,value});
    await refresh(false);
  }
  bind('ext-fill',async()=>{await everyone([['stamina',1000],['health1',100],['health2',100],['health3',100]]);notify('Stamina and health filled for everyone.')});
  bind('ext-nodrain',async()=>{await everyone([['drain',0]]);notify('Stamina drain ×0 for everyone.')});
  bind('ext-reset-mult',async()=>{await everyone([['recovery',1],['drain',1]]);notify('Recovery and drain back to ×1.')});
  bind('ext-unlock',async()=>{await api('extender-unlock-all',{});await refresh(false);notify('Nothing is locked.')});
  bind('ext-refresh',async()=>refresh(true));
  bind('ext-options-load',async()=>{optionValues=(await api('extender-options')).values;paintOptions();});
  bind('ext-install',async()=>{await api('extender-install',{});await refresh(false);notify('Script extender installed. It starts with the game and waits for the main menu.')});
  bind('ext-remove',async()=>{await api('extender-install',{remove:true});await refresh(false);notify('Script extender removed from the game folder.')});
  paintOptions();
  await refresh(true);
  // live readout only while this view is open
  forgeExtTimer=setInterval(()=>{
    if(hub.view!=='live-systems'||$('#modal').hidden||!$('#ext-card')){forgeExtStop();return;}
    send('extender-status').then(s=>paint(s,false)).catch(()=>{});
  },1000);
}
async function showLiveSystems(){
  if(!(await hubDiscard()))return;
  forgeExtStop();
  hubModal('Live systems · Script extender',forgeExtenderCard(),'live-systems');
  await forgeExtenderInit();
}
$('#nav-live-systems')?.addEventListener('click',()=>task(showLiveSystems));
