'use strict';
let animationPoll;
function animationStatus(s){
  if(s.source_pending&&s.phase==='empty')return 'Finding cached game definitions…';
  if(s.phase==='ready')return `${count(s.states)} states · ${count(s.groups)} groups · ${count(s.events)} events`;
  if(s.phase==='indexing')return `Indexing definitions… ${s.progress}%`;
  if(s.phase==='decoding')return 'Decoding ADEF payload…';
  if(s.phase==='error')return 'Could not index this source: '+s.error;
  return 'No animation source loaded';
}
async function animationSetup(){
  if(typeof hubDiscard==='function'&&!(await hubDiscard()))return;
  const s=await api('animations');
  showModal('Connect your animation source',workspaceTabs('animations')+`<p class="review-intro">Inspect linked native animation states and event arguments in the selected move’s Animation tab. Definitions are prepared from your installed game files.</p><div class="mapping-card"><span id="animation-state">${esc(animationStatus(s))}</span><code>${esc(s.source||'∅')}</code></div><div class="fields"><div class="field"><span>Animation codec</span><button class="button" id="choose-codec">${s.codec_ready?'Codec verified · choose another':'Choose codec DLL or ZIP'}</button><small>The codec is loaded from your game folder automatically. You can choose a compatible codec if it cannot be found.</small></div><div class="field"><span>Animation source</span><button class="button primary" id="choose-adef" ${!s.codec_ready||!s.platform_supported||['decoding','indexing'].includes(s.phase)?'disabled':''}>Open .adefs file</button><button class="button" id="choose-reference" ${['decoding','indexing'].includes(s.phase)?'disabled':''}>Find game source</button><small>Indexing runs in the background. Your source file remains intact.</small></div></div>${!s.platform_supported?'<div class="helper">ADEF decoding runs on Windows. This desktop package requires Windows for ADEF decoding.</div>':''}${s.phase==='ready'?'<div class="modal-actions"><button class="button primary" id="open-animation-workshop">Return to Move Library</button></div>':''}<p class="project-note">Event trigger values and hashes are shown exactly as stored. The inspector does not assume that every trigger means an impact frame. Multiple definitions with the same name are listed separately.</p>`);
  document.querySelectorAll('.nav').forEach(el=>el.classList.toggle('active',el.id==='nav-library'));
  $('#choose-reference').onclick=()=>task(async()=>{if(s.changed_states&&!confirm('Reload definitions from your game files? Save a project first to keep them.'))return;await api('animation-reference',{});hub.animationOffset=null;hub.animationChanged=0;await animationSetup();pollAnimation()});
  if($('#open-animation-workshop'))$('#open-animation-workshop').onclick=()=>task(async()=>{await closeModal({restore:false});state.tab='animation';renderInspector();});
  $('#choose-codec').onclick=()=>$('#codec-file').click();$('#choose-adef').onclick=()=>$('#adef-file').click();
  if(s.source_pending||['decoding','indexing'].includes(s.phase))pollAnimation();
}
function pollAnimation(){
  clearTimeout(animationPoll);
  animationPoll=setTimeout(()=>task(async()=>{
    const s=await api('animations');if($('#animation-state'))$('#animation-state').textContent=animationStatus(s);
    if(s.source_pending||['decoding','indexing'].includes(s.phase)){pollAnimation();return}
    if(s.phase==='ready'){if($('#modal-title').textContent==='Connect your animation source'&&!$('#modal').hidden)await animationSetup();notify('Animation source ready. Open the selected move’s Animation tab to edit.');if($('#choose-adef'))$('#choose-adef').disabled=false;if(state.tab==='animation')await showAnimation(state.detail?.summary.hash)}
    if(s.phase==='error')notify(s.error,true);
  }),1000);
}
// Routing view, written for people: the move's animations as a short table,
// then "what can happen next" as plain sentences. Exact node names and
// hashes stay available behind "Show technical names".
let routeTech=localStorage.getItem('forge-route-tech')==='1';
const ROUTE_GENERATED=/^(Motion|Attack|Aerial|Positioning) · |^Animation( group)? · Move |^Motion clip · |^Unresolved node/;
function routeName(n){
  if(!n)return {title:'',role:''};
  const numeric=!n.name||/^\d+(_\d+)*$/.test(n.name);
  if(numeric){
    const m=/^(\d+)_(\d+)_(\d+)_\d+$/.exec(n.name||'');
    const role=m?({0:'Attacker',1:'Defender'}[m[3]]||'Extra'):'';
    const title=n.label&&!ROUTE_GENERATED.test(n.label)?n.label:m?`Move ${m[1]} · variant ${m[2]}`:(n.label||n.hash);
    return {title,role};
  }
  let words=n.name.replace(/_/g,' ').replace(/\s+/g,' ').trim(),role='';
  const end=/\s(Atk|Attacker|Def|Defender|Prop)$/i.exec(words);
  if(end){role={atk:'Attacker',attacker:'Attacker',def:'Defender',defender:'Defender',prop:'Prop'}[end[1].toLowerCase()];words=words.slice(0,end.index);}
  return {title:words,role};
}
const routeFrames=n=>n?.framecount?`${n.framecount} frame${n.framecount===1?'':'s'}`:'';
// Which track a node's frame numbers belong to: the move's main animation or another one.
// Animations that play alongside the main track (the other sides of its variant).
let routeMainPartners=new Set();
function routeTrack(n,role){
  if(n?.hash&&n.hash===state.detail?.summary?.hash)return {main:true,text:'Main track'};
  if(n?.hash&&routeMainPartners.has(n.hash))return {main:false,text:(role||routeName(n).role||'Other')+' track'};
  return {main:false,text:(role||routeName(n).role||'Other')+' track · not the main track'};
}
const routeFrameText=(a,b)=>b!=null&&b!==a?`Frames ${a}–${b}`:`Frame ${a}`;
function routeNameButton(n,cls='rt-name'){
  const {title}=routeName(n);
  return `<button class="${cls}" data-node-hash="${esc(n.hash)}" title="${esc(n.name||n.hash)}">${esc(title)}</button>`;
}
function routePlay(n,title='Preview'){return n?.kind==='state'&&n.clip_name&&Number.isInteger(n.offset)?`<button class="rt-play" data-preview-animation="${n.offset}" title="${esc(title)}">▶</button>`:'';}
// One play button for a paired move: the preview loads the partner side itself.
function routePairPlay(n,partners){
  const own=routePlay(n,partners.length?'Preview both sides together':'Preview');
  return {own,partner:p=>own?'':routePlay(p)};
}
// "Picked by" / "Follows" rows: once the chips wrap, give each its own line.
const routeRowWatch=new WeakSet();
function routeStackRows(box){
  const apply=()=>box.querySelectorAll('.rt-from').forEach(row=>{
    row.classList.remove('rt-stack');
    const items=[...row.children].filter(c=>c.offsetParent);
    if(items.length>1&&items.some(c=>c.offsetTop>items[0].offsetTop+2))row.classList.add('rt-stack');
  });
  apply();
  if(!routeRowWatch.has(box)&&window.ResizeObserver){
    routeRowWatch.add(box);let last=0;
    new ResizeObserver(entries=>{const w=Math.round(entries[0].contentRect.width);if(w!==last){last=w;apply();}}).observe(box);
  }
}
function routeTechLine(n){return routeTech&&n?.name?`<code class="rt-tech">${esc(n.name)}${n.clip_name&&n.clip_name!==n.name?' · '+esc(n.clip_name):''}</code>`:'';}
function routeLine(n,badge=''){
  const {role}=routeName(n);
  const paired=(n.children||[]).filter(c=>c.relation==='paired');
  const play=routePairPlay(n,paired);
  const partners=paired.map(p=>`<span class="rt-with">+ ${esc(routeName(p).role||'partner')} side ${play.partner(p)}</span>`).join('');
  return `<div class="rt-line">${badge?`<span class="rt-badge">${esc(badge)}</span>`:''}${routeNameButton(n)}${routeSide(role)}${n.kind==='group'?'<span class="rt-role">group</span>':''}${routeFrames(n)?`<span class="rt-dim">${routeFrames(n)}</span>`:''}${play.own}${partners}${n.edited?'<span class="rt-role edited">edited</span>':''}${n.repeat?'<span class="rt-dim">(listed above)</span>':''}${routeTechLine(n)}</div>`;
}
function routePhrase(b){
  const def=b.default?routeNameButton(b.default,'rt-name inline'):'';
  const how={'4bff8647':'picks one at random','eb7ad409':`picks by game value${b.input!=null?' #'+esc(b.input):''}`,'2f05210f':'picks by input range','1a8aecaf':'picks by input',
    '76a50fdc':`plays the first one that fits${def?', otherwise '+def:''}`,'f342c816':'plays','members':b.label==='Members'?'contains':'can also play'}[b.kind]||'picks one';
  if(b.from?.length)return `When coming from ${b.from.map(f=>routeNameButton(f,'rt-name inline')).join(' or ')}, it ${how}:`;
  return how.charAt(0).toUpperCase()+how.slice(1)+':';
}
function routeNext(n){return (n.children||[]).filter(c=>c.relation!=='paired');}
function routeOptions(n,depth){
  const next=routeNext(n);if(!next.length||n.repeat)return '';
  const blocks=[];const transitions=next.filter(c=>c.relation==='transition');
  for(const b of next.filter(c=>c.relation==='selector'))
    blocks.push(`<div class="rt-branch"><div class="rt-q">${routePhrase(b)}</div><ul>${b.children.map(c=>`<li>${routeBlock(c,depth+1)}</li>`).join('')}</ul></div>`);
  if(transitions.length)blocks.push(`<div class="rt-branch"><div class="rt-q">Can blend into:</div><ul>${transitions.map(c=>`<li>${routeBlock(c,depth+1)}</li>`).join('')}</ul></div>`);
  return blocks.join('');
}
function routeCount(n){return routeNext(n).reduce((total,c)=>total+(c.relation==='selector'?c.children.length:1),0);}
function routeBlock(n,depth){
  const inner=routeOptions(n,depth);
  if(!inner)return routeLine(n,n.badge);
  const count=routeCount(n);
  if(depth<=1&&count<=6)return routeLine(n,n.badge)+`<div class="rt-nest">${inner}</div>`;
  return `<details class="rt-more"><summary>${routeLine(n,n.badge)}<span class="rt-dim">${count} option${count===1?'':'s'} inside ›</span></summary><div class="rt-nest">${inner}</div></details>`;
}
const ROUTE_SIDE={Attacker:'does the move',Defender:'receives it'};
function routeSide(role){return role?`<span class="rt-side ${role.toLowerCase()}">${role}${ROUTE_SIDE[role]?` <em>${ROUTE_SIDE[role]}</em>`:''}</span>`:'';}
function routeChips(list){
  const unique=[];const seen=new Set();for(const p of list){if(seen.has(p.hash))continue;seen.add(p.hash);unique.push(p);}
  return unique.map(p=>{const {title}=routeName(p);const tag=(p.tags||[])[0];
    return `<button class="rt-chip" data-node-hash="${esc(p.hash)}" title="${esc(p.name||p.hash)}">${tag?`<b>${esc(tag)}</b> `:''}${esc(title)}</button>`;}).join('');
}
function routeMoments(list,node,role){
  if(!list?.length)return '';
  const track=node?routeTrack(node,role):null;
  return `<div class="rt-moments">${track&&list.some(m=>m.frame!=null)?`<span class="rt-track ${track.main?'main':''}">${esc(track.text)}</span>`:''}${list.map(m=>`<span class="rt-moment" title="${esc(m.about||'')}">${m.frame!=null?`<b>${routeFrameText(m.frame,m.end)}</b> `:''}${esc(m.text)}</span>`).join('')}</div>`;
}
function routeVariantTitle(v){return v.meaning||`Variant ${v.variant}`;}
function routeFamilyTable(f,extra={}){
  const mainHash=state.detail?.summary?.hash;
  routeMainPartners=new Set(f.variants.filter(v=>v.nodes.some(n=>n.hash===mainHash)).flatMap(v=>v.nodes.map(n=>n.hash)).filter(h=>h!==mainHash));
  const rows=f.variants.map(v=>{
    const by=c=>v.nodes.find(n=>n.cast===c);const atk=by('Attacker'),def=by('Defender');
    const extra=v.nodes.filter(n=>n!==atk&&n!==def);const lead=atk||def||v.nodes[0];
    const current=v.nodes.some(n=>n.current);
    // The variant being viewed also lists what picks the viewed animation.
    const used=[...v.nodes.flatMap(n=>n.parents.filter(p=>p.relation==='variant of')),...(current?extra.pickedBy||[]:[])];
    const side=(n,role)=>n?`<div class="rt-sidecell ${n.current?'current':''}"><div class="rt-sidetop">${routePlay(n)}<button class="rt-name" data-node-hash="${esc(n.hash)}" title="${esc(n.name)}">${role}</button><em>${ROUTE_SIDE[role]}</em>${n.hash===state.detail?.summary?.hash?'<span class="rt-main">main animation</span>':''}</div>${routeMoments(n.moments,n,role)}</div>`:`<div class="rt-sidecell rt-dim">No ${role.toLowerCase()} animation</div>`;
    const note=v.meaning?(routeTech?`<span class="rt-dim">${esc(v.source)}</span>`:''):'<span class="rt-dim">not named in the game files</span>';
    return `<div class="rt-variant ${current?'current':''}${v.meaning?'':' unnamed'}">
      <div class="rt-vhead"><span class="rt-vname">${esc(routeVariantTitle(v))}</span>${v.nodes.some(n=>n.hash===state.detail?.summary?.hash)?'<span class="rt-main">this move’s main animation</span>':''}${current?'<span class="rt-role">viewing</span>':''}<span class="rt-dim">${routeFrames(lead)}</span>${note}${routeTech?`<code class="rt-tech">variant ${v.variant}</code>`:''}</div>
      <div class="rt-sides">${side(atk,'Attacker')}${side(def,'Defender')}${extra.map(n=>`<div class="rt-sidecell">${routePlay(n)}<button class="rt-name" data-node-hash="${esc(n.hash)}">${esc(n.cast)}</button></div>`).join('')}</div>
      ${used.length?`<div class="rt-from"><span>Picked by</span>${routeChips(used.slice(0,4))}${used.length>4?`<span class="rt-dim">+${used.length-4} more</span>`:''}</div>`:''}
      ${current&&extra.rows?extra.rows:''}
    </div>`;
  }).join('');
  const named=f.variants.filter(v=>v.meaning).length;
  return `<h4 class="rt-h">All variants of this move <span class="rt-dim">${f.variants.length} variant${f.variants.length===1?'':'s'}${f.kind==='submission'?' · submission':''}${f.move_name?` · main version used by “${esc(f.move_name)}”`:''}</span></h4>
  <p class="rt-legend">Each variant is one version of the move (e.g. start, hold, escape, reversal). It has an <b>Attacker</b> animation for the wrestler doing the move and a <b>Defender</b> animation for the one receiving it. Both play together.${named<f.variants.length?' Variants without a name aren’t labelled anywhere in the game files.':''}</p>
  <div class="rt-variants">${rows}</div>${f.trimmed?'<p class="rt-dim">Only the first 80 animations are listed.</p>':''}`;
}
async function renderAnimationRouting(hash,active){
  const box=$('#animation-routing');if(!box)return;
  let r;try{r=await api('animation-routing?hash='+encodeURIComponent(hash));}
  catch(error){box.innerHTML=`<p class="rt-dim">Routing unavailable: ${esc(error.message)}</p>`;return;}
  if(state.active!==active||!$('#animation-routing'))return;
  if(!r.tree){box.innerHTML='';return;}
  const t=r.tree,{title,role}=routeName(t);
  const here=r.family?.variants.find(v=>v.nodes.some(n=>n.current));
  const sideNode=here?.nodes.find(n=>n.current);const sideRole=sideNode?.cast||role;
  const partner=(t.children||[]).filter(c=>c.relation==='paired');
  const cardPlay=routePairPlay(t,partner);
  const pickedBy=r.parents.filter(p=>p.relation==='variant of'),follows=r.parents.filter(p=>p.relation==='transition from'),affects=r.parents.filter(p=>p.relation==='selector condition in');
  const from=[pickedBy.length?`<div class="rt-from"><span>Picked by</span>${routeChips(pickedBy)}</div>`:'',follows.length?`<div class="rt-from"><span>Follows</span>${routeChips(follows)}</div>`:'',affects.length?`<div class="rt-from"><span>Changes what plays in</span>${routeChips(affects)}</div>`:''].join('');
  const next=routeOptions(t,0);
  // Only other moves are worth listing; the selected move always uses its own animation.
  const others=r.moves.filter(m=>m.index!==state.active);
  // Name the animation being viewed in the inspector header when it isn't the move's own.
  const top=document.querySelector('#inspector .inspector-top');
  if(top){
    top.querySelector('.inspector-viewing')?.remove();
    if(state.detail?.summary?.hash&&hash!==state.detail.summary.hash){
      const label=(here?routeVariantTitle(here):title)+(sideRole?' · '+sideRole:'');
      top.querySelector('h2')?.insertAdjacentHTML('afterend',`<div class="inspector-viewing">Viewing <b>${esc(label)}</b>${here&&title&&title!==routeVariantTitle(here)?` <span>${esc(title)}</span>`:''}</div>`);
    }
  }
  const toggle=`<div class="rt-toolbar"><label class="rt-toggle"><input type="checkbox" id="route-tech" ${routeTech?'checked':''}> Show technical names</label></div>`;
  if(r.family){
    // The variant list already describes the viewed animation; only the
    // relationships move into its variant card.
    const rows=[follows.length?`<div class="rt-from"><span>Follows</span>${routeChips(follows)}</div>`:'',affects.length?`<div class="rt-from"><span>Changes what plays in</span>${routeChips(affects)}</div>`:'',others.length?`<div class="rt-from"><span>Also used by</span>${others.map(m=>`<span class="rt-chip static">${esc(m.name||'(unnamed)')}</span>`).join('')}</div>`:''].join('');
    box.innerHTML=`${toggle}${routeFamilyTable(r.family,{pickedBy,rows})}
  ${next?`<h4 class="rt-h">What can happen next</h4><div class="rt-tree">${next}</div>`:''}`;
    routeStackRows(box);
    $('#route-tech').onchange=e=>{routeTech=e.target.checked;localStorage.setItem('forge-route-tech',routeTech?'1':'0');task(()=>renderAnimationRouting(hash,active));};
    return;
  }
  routeMainPartners=new Set(partner.map(p=>p.hash));
  box.innerHTML=`${toggle}
  <div class="rt-card"><div class="rt-title">${esc(here?routeVariantTitle(here):title)}${here&&!here.meaning?'':''}</div>
  <div class="rt-line rt-sub">${routeSide(sideRole)}${t.kind==='group'?'<span class="rt-role">group of animations</span>':''}${routeFrames(t)?`<span class="rt-dim">${routeFrames(t)}</span>`:''}${cardPlay.own}${partner.map(p=>`<span class="rt-with">plays with the ${esc(routeName(p).role||'partner')} side ${cardPlay.partner(p)}</span>`).join('')}${t.edited?'<span class="rt-role edited">edited</span>':''}${routeTechLine(t)}</div>
  ${routeMoments(t.moments,t,sideRole)}
  ${here&&title!==routeVariantTitle(here)?`<div class="rt-dim">${esc(title)}</div>`:''}
  ${others.length?`<div class="rt-from"><span>Also used by</span>${others.map(m=>`<span class="rt-chip static">${esc(m.name||'(unnamed)')}</span>`).join('')}</div>`:''}${from}</div>
  ${r.family?routeFamilyTable(r.family):''}
  ${next?`<h4 class="rt-h">What can happen next</h4><div class="rt-tree">${next}</div>`:''}`;
  routeStackRows(box);
  $('#route-tech').onchange=e=>{routeTech=e.target.checked;localStorage.setItem('forge-route-tech',routeTech?'1':'0');task(()=>renderAnimationRouting(hash,active));};
}
async function showAnimation(hash){
  if(!hash){if($('#panel'))$('#panel').innerHTML='<div class="project-note">This move has no animation node hash.</div>';return}
  const active=state.active,data=await api('animation-detail?hash='+hash);
  if(state.tab!=='animation'||state.active!==active||!$('#panel'))return;
  if(data.status.phase!=='ready'){
    // Asking for the source starts loading the cached game definitions.
    // While that runs, show a loading state and check again shortly.
    const s=await api('animations').catch(()=>data.status);
    if(state.tab!=='animation'||state.active!==active||!$('#panel'))return;
    if(s.phase==='ready'){showAnimation(hash);return;}
    if(s.source_pending||s.phase==='decoding'||s.phase==='indexing'){
      $('#panel').innerHTML=`<div class="empty animation-loading" style="padding:20px 0"><h2><span class="activity-spinner" aria-hidden="true"></span> Loading animations…</h2><p>${esc(animationStatus(s))}</p></div>`;
      setTimeout(()=>{if(state.tab==='animation'&&state.active===active)showAnimation(hash);},1200);
      return;
    }
    $('#panel').innerHTML=`<div class="empty" style="padding:20px 0"><h2>See the whole move.</h2><p>${esc(animationStatus(s))}</p><button class="button primary" id="setup-animation">Connect ADEF source ↗</button></div>`;return;
  }
  $('#panel').innerHTML=`<section id="animation-routing" class="animation-routing"><div class="project-note">Mapping where this animation routes…</div></section><div class="section-caption animation-events-caption"><span>ANIMATION EVENTS</span><span>NATIVE EVENT EDITING</span></div><div class="project-note animation-source">Source: ${esc(data.status.location||data.status.source)}<br>${data.nodes[0]?`Animation: <strong>${esc(data.nodes[0].animation_name||data.nodes[0].name)}</strong>${data.nodes[0].animation_name&&data.nodes[0].name&&data.nodes[0].animation_name!==data.nodes[0].name?` (${esc(data.nodes[0].name)})`:''} · node 0x${hash}`:`Node 0x${hash}`}</div>${data.nodes.length?data.nodes.map(n=>`<div class="animation-node" data-animation-offset="${Number(n.offset)}">${n.kind==='group'?`<button class="button small" data-inline-animation-edit="${n.offset}">Edit group structure</button><button class="button small" data-export-animation-json="${n.offset}">Export JSON</button><button class="button small" data-import-animation-json="${n.offset}">Import JSON</button><div class="project-note">${n.members.length} members</div>${n.members.map(m=>`<button class="source-result" data-node-hash="${m.hash}"><strong>${esc(m.names.join(' / ')||'Unresolved member')}</strong><span>${m.hash.slice(0,8)}…</span></button>`).join('')}`:`<div class="project-note">${n.framecount??'∅'} frames · ${n.events.length} events · <span class="rt-track ${routeTrack({hash,name:n.name||(n.names||[])[0]}).main?'main':''}">${esc(routeTrack({hash,name:n.name||(n.names||[])[0]}).text)}</span></div><button class="button small" data-new-animation-event="${n.offset}">+ Add event</button><button class="button small" data-export-animation-json="${n.offset}">Export JSON</button><button class="button small" data-import-animation-json="${n.offset}">Import JSON</button>${n.events.map(ev=>`<details class="event-row"><summary><span>${esc(ev.label||ev.name)}${ev.category?` <em class="event-cat">${esc(ev.category)}</em>`:''}</span><code>${ev.triggers.length?(ev.triggers.length>1?'Frames ':'Frame ')+ev.triggers.map(t=>Number(t.value).toFixed(0)).join(' / '):'∅'}</code></summary><div class="event-details">${ev.description?`<div class="event-about">${esc(ev.description)}</div>`:''}<div class="project-note">${esc(ev.name)} · numeric ID ${ev.id} · 0x${ev.hash}</div>${ev.triggers.map(t=>`<div class="event-arg"><span>Trigger frame <small>0x${t.hash}</small></span><b>${esc(t.value)}</b></div>`).join('')}${ev.args.map(a=>`<div class="event-arg" title="${esc(a.description||'')}"><span>${esc(a.name)}${a.description?`<small>${esc(a.description)}</small>`:''}</span><b>${a.resolved?`<button class="rt-name" data-node-hash="${esc(BigInt(a.value).toString(16).padStart(16,'0'))}">${esc(a.resolved)}</button>`:a.named?`<span title="${esc(a.value)}">${esc(a.named)}</span>`:esc(a.value)}</b></div>`).join('')}</div></details>`).join('')}`}</div>`).join(''):'<div class="helper">No direct state or group name hash matches this move in the loaded source. This does not establish that its animation is missing.</div>'}<div class="helper">Events keep their original order. The value at right is the frame the event fires on. Names, categories and descriptions come from the event catalog inside the loaded ADEF; expand an event for its arguments and what each one does.</div>`;
  // The viewed node's game name, internal name and definition belong in the header.
  const top=document.querySelector('#inspector .inspector-top');
  if(top){top.querySelector('.inspector-node')?.remove();const n=data.nodes[0];
    if(n)(top.querySelector('.identity')||top.querySelector('h2'))?.insertAdjacentHTML('afterend',`<div class="inspector-node"><strong>${esc(n.animation_name||n.name)}</strong><span>${esc(n.name)} · ${esc(n.kind)} · definition ${esc(n.definition)}</span></div>`);}
  await renderAnimationRouting(hash,active);
}
$('#codec-file').onchange=e=>task(async()=>{const f=e.target.files[0];if(!f)return;await api('codec',await f.arrayBuffer(),true);notify('Codec fingerprint verified.');e.target.value='';await animationSetup()});
$('#adef-file').onchange=e=>task(async()=>{const f=e.target.files[0];if(!f)return;const current=await api('animations');if(current.changed_states&&!confirm('Replace staged ADEF edits? Save an ADEF project first to keep them.'))return;await api('open-adef?name='+encodeURIComponent(f.name),await f.arrayBuffer(),true);hub.animationOffset=null;hub.animationChanged=0;e.target.value='';await animationSetup();pollAnimation()});



$('#inspector').addEventListener('click',e=>{const b=e.target.closest('[data-preview-animation]');if(b)task(async()=>{if(await openPreviewWindow({options:{offset:Number(b.dataset.previewAnimation),autoplay:true}}))return;await showAnimationPreview(null,{offset:Number(b.dataset.previewAnimation),autoplay:true,returnTo:{kind:'cam',index:state.active}});})});

// JSON import/export belongs to the selected move's information, not the
// general Animation Definitions workshop toolbar.
$('#inspector').addEventListener('click',e=>{
  const exportButton=e.target.closest('[data-export-animation-json]');
  if(exportButton){const offset=Number(exportButton.dataset.exportAnimationJson);
    task(()=>hubDownload('animation-definition-export?offset='+offset,'animation_'+offset+'.json'));return;}
  const importButton=e.target.closest('[data-import-animation-json]');
  if(importButton){const offset=Number(importButton.dataset.importAnimationJson);
    const hash=state.detail?.summary?.hash;
    task(()=>pickFile('.json',async f=>{await api('animation-stage',{offset,text:await f.text()});
      hub.animationChanged=(await api('animations')).changed_states;
      await showAnimation(hash);notify('Animation JSON applied.');}));}
});

// Event creation lives on each selected move's Animation tab. The complete
// native definition editor remains available as an advanced action.
$('#inspector').addEventListener('click',e=>{
  const add=e.target.closest('[data-new-animation-event]');
  if(add){task(async()=>{
    const card=add.closest('.animation-node');if(!card)return;
    card.querySelector('.animation-event-create')?.remove();
    const cmds=(await api('commands')).filter(c=>c.native_add&&c.numeric_ids?.length===1);
    if(!cmds.length)throw Error('No verified native commands are available for this definition.');
    const form=document.createElement('div');form.className='animation-event-create mapping-card';
    form.innerHTML='<label class="field">Event command<select class="animation-new-command">'+cmds.map(c=>`<option value="${esc(c.id)}">${esc(c.id)}</option>`).join('')+'</select></label><label class="field">Trigger frame / value<input class="animation-new-trigger" type="number" step="any" value="0"></label><div class="hub-toolbar"><button class="button primary" data-confirm-animation-event="'+Number(add.dataset.newAnimationEvent)+'">Add event</button><button class="button" data-cancel-animation-event>Cancel</button></div>';
    card.append(form);
    // The editor lives below the existing events; bring it into view immediately.
    form.scrollIntoView({behavior:'smooth',block:'center'});
    form.querySelector('.animation-new-command')?.focus({preventScroll:true});
  });return;}
  const cancel=e.target.closest('[data-cancel-animation-event]');if(cancel){cancel.closest('.animation-event-create')?.remove();return;}
  const confirm=e.target.closest('[data-confirm-animation-event]');if(confirm)task(async()=>{
    const form=confirm.closest('.animation-event-create');
    await api('animation-add',{offset:Number(confirm.dataset.confirmAnimationEvent),
      command:form.querySelector('.animation-new-command').value,
      value:form.querySelector('.animation-new-trigger').value});
    hub.animationChanged=(await api('animations')).changed_states;
    await showAnimation(state.detail?.summary?.hash);
    // The panel is rebuilt after saving, so resolve the new event in its new DOM.
    const offset=Number(confirm.dataset.confirmAnimationEvent);
    const node=[...document.querySelectorAll('#panel .animation-node')]
      .find(el=>Number(el.dataset.animationOffset)===offset);
    const rows=node?.querySelectorAll('.event-row');
    const target=rows?.length?rows[rows.length-1]:node;
    if(target){
      if(target.matches('details'))target.open=true;
      target.scrollIntoView({behavior:'smooth',block:'center'});
    }
    notify('Event added to the selected move’s animation.');
  });
});

// Native group structure editor is inline in the selected move's Animation
// inspector. No secondary Animation Editor window is opened.
$('#inspector').addEventListener('click',event=>{
  const edit=event.target.closest('[data-inline-animation-edit]');
  if(edit){task(async()=>{
    const offset=Number(edit.dataset.inlineAnimationEdit);
    const d=await api('animation-edit?offset='+offset);
    const card=edit.closest('.animation-node');if(!card)return;
    card.querySelector('.animation-inline-editor')?.remove();
    const form=document.createElement('div');form.className='animation-inline-editor mapping-card';
    form.innerHTML='<label class="field"><span>Group structure JSON</span><textarea class="json-editor" aria-label="Group structure JSON" spellcheck="false"></textarea></label><div class="hub-toolbar"><button class="button primary" data-stage-inline-animation="'+offset+'">Apply structure changes</button><button class="button" data-cancel-inline-animation>Cancel</button></div>';
    form.querySelector('textarea').value=d.text;
    form.querySelector('textarea').addEventListener('input',()=>{state.dirty=true;});
    card.append(form);form.scrollIntoView({behavior:'smooth',block:'nearest'});
  });return;}
  const cancel=event.target.closest('[data-cancel-inline-animation]');
  if(cancel){cancel.closest('.animation-inline-editor')?.remove();state.dirty=false;return;}
  const apply=event.target.closest('[data-stage-inline-animation]');
  if(apply){task(async()=>{
    const form=apply.closest('.animation-inline-editor');
    const text=form.querySelector('textarea').value;
    await api('animation-stage',{offset:Number(apply.dataset.stageInlineAnimation),text});
    state.dirty=false;hub.animationChanged=(await api('animations')).changed_states;
    await showAnimation(state.detail?.summary?.hash);notify('Group structure changes staged.');
  });}
});

$('#import-definition-jsons').addEventListener('click',()=>{
 const input=document.createElement('input');input.type='file';input.accept='.json';input.multiple=true;
 input.onchange=()=>task(async()=>{
  const chosen=[...input.files];if(!chosen.length)return;
  if(chosen.length>200)throw Error('Select at most 200 JSON files.');
  if(chosen.reduce((n,f)=>n+f.size,0)>32*1024*1024)throw Error('Select JSON files totalling at most 32 MB.');
  const done=window.forgeActivity?.begin('Importing animation definition JSONs')||(()=>{});
  try{
   const files=await Promise.all(chosen.map(async f=>({name:f.name,text:await f.text()})));
   const result=await api('animation-import-jsons',{files});hub.animationChanged=result.changed_states;
   if(state.tab==='animation'&&state.detail?.summary?.hash)await showAnimation(state.detail.summary.hash);
   notify(`Imported ${result.definitions} definitions from ${result.files} JSON files.`);
  }finally{done();}
 });input.click();
});
