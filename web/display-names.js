/* Shared names on numeric fields and related selections across all workshops.
   Annotations are separate DOM text; input values and project JSON stay intact. */
(()=>{
 let pending=false,busy=false,revision='',timer;
 const canonical=s=>String(s).toLowerCase().replace(/[_\s]/g,'');
 const references=new Set(['arenaid','arenaid2','refereeid','refidx','beltid','championshipid','wrestlerid','wrestleridmale','wrestleridfemale','superstarid','characterid','teamid','rostername1','rostername2','matchname','matchname2','matchname3','victoryname','namewithwordchampionship','championshipname','nameentrance','namewithwordchampion','sdbid1','sdbid2','sdbid','sdbname','sdb','rulename','weaponname','name','uncname6','citysdbid','countrysdbid','statesdbid','descriptionsdb','perkstextsdb','matchtypesdb','namehash','namestring','namesdb','namesdbid','stringid','stringid2','cutscenenamesdbid','entrancenamesdb','gfxmenustring']);
 function field(el){
  if(el.dataset.nameField)return el.dataset.nameField;
  const label=el.closest('label');if(!label)return '';
  const small=label.querySelector('span small');
  if(small)return small.textContent.split(' · ')[0].trim();
  return label.querySelector('span')?.childNodes[0]?.textContent?.trim()||'';
 }
 async function update(){
  if(busy){pending=true;return;}busy=true;pending=false;
  try{
   const targets=[];
   for(const el of document.querySelectorAll('input,select,[data-name-id]')){
    const f=field(el),k=canonical(f);if(!references.has(k)&&!el.dataset.nameField)continue;
    if(el.matches('select')){
     for(const option of el.options){const id=Number(option.value);if(option.value!==''&&Number.isInteger(id))targets.push({el:option,field:f,id,option:true});}
    }else{
     const value=el.dataset.nameId??el.value,id=Number(value);
     if(value!==''&&Number.isInteger(id))targets.push({el,field:f,id});
    }
   }
   if(!targets.length)return;
   for(let start=0;start<targets.length;start+=500){
    const batch=targets.slice(start,start+500);
    const result=await api('display-names?items='+encodeURIComponent(JSON.stringify(batch.map(({field,id})=>({field,id})))),undefined,false,true);
    revision=JSON.stringify(result.status);
    const host=document.querySelector('#record-editor .section-caption')||document.querySelector('#workshop-source-grid');
    if(host){
     let status=host.querySelector('.game-name-status');
     const message=result.status.loading?'Loading game names…':!result.status.strings?'Game names unavailable · '+(result.status.errors?.[0]||`${result.status.sdb_candidates||0} SDB files found, ${result.status.sdb_loaded||0} read`):'';
     if(message){if(!status){status=document.createElement('small');status.className='game-name-status';host.append(status);}status.textContent=message;status.title=(result.status.errors||[]).join('\n');}else status?.remove();
    }
    // Keep diagnostics out of the record-heading flex row. Native identifier
    // labels (e.g. CharMap wrestler IDs) are a different lookup from SDB GUIDs.
    if(host){
     let note=host.nextElementSibling;
     if(!note?.classList?.contains('game-name-reference-status'))note=null;
     if(result.status.reference_strings && result.status.sdb_loaded===0 && !String(result.status.reference_path||'').includes('text_db')){
      if(!note){note=document.createElement('div');note.className='game-name-reference-status';host.after(note);}
      note.textContent='English reference names loaded · live CAK SDB decoding pending';
      note.title=(result.status.errors||[]).join('\n');
     }else note?.remove();
    }
    if(result.status.loading){pending=true;}
    batch.forEach((target,i)=>{
     const name=result.names[i],el=target.el;if(!el.isConnected)return;
     if(target.option){
      const original=el.dataset.originalName??el.textContent;el.dataset.originalName=original;
      // Preserve manually authored labels; replace numeric-only labels.
      if(/^\s*\d+(?:\s*[·|]\s*\d+)?\s*$/.test(original))el.textContent=name?`${name} · ${target.id}`:original;
      el.title=name?`${name} · ${target.id}`:'';
     }else{
      if(el.dataset.nameId!==undefined){const original=el.dataset.originalName??el.textContent;el.dataset.originalName=original;const text=name?`${name} · ${target.id}`:original;if(el.textContent!==text)el.textContent=text;return;}
      let note=el.parentElement.querySelector(':scope > .game-name-note');
      if(name){if(!note){note=document.createElement('small');note.className='game-name-note';el.after(note);}note.textContent=name;}
      else note?.remove();
     }
    });
   }
  }catch(error){console.debug('Names pending:',error.message);}
  finally{busy=false;if(pending)schedule();}
 }
 function schedule(){clearTimeout(timer);timer=setTimeout(update,1000);}
 const observer=new MutationObserver(changes=>{
  if(changes.some(c=>[...c.addedNodes].some(n=>n.nodeType===1&&!n.matches?.('.game-name-note')&&(n.matches?.('input,select,[data-name-id]')||n.querySelector?.('input,select,[data-name-id]')))))schedule();
 });
 observer.observe(document.body,{childList:true,subtree:true});
 document.addEventListener('change',schedule);document.addEventListener('input',schedule);
 setInterval(schedule,15000);schedule();
})();
