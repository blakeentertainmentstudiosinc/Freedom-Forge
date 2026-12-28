// Track UI module failures separately from background game-source discovery.
window.forgeFailedModules=new Set();
window.forgeToolsReady=new Promise(resolve=>{
 window.addEventListener('error',event=>{
  if(event.target?.tagName==='SCRIPT')window.forgeFailedModules.add(event.target.getAttribute('src')?.split('/').pop());
 },true);
 document.addEventListener('DOMContentLoaded',()=>{
  resolve(true); // Each action checks the modules it actually requires.
  if(window.forgeFailedModules.size){
   const status=document.querySelector('#status-text');
   if(status)status.textContent='Some workshops are offline because their UI modules failed to load. Close and reopen Forge.';
  }
  window.dispatchEvent(new Event('forge-readiness'));
 },{once:true});
});
window.forgeWorkshopReadiness=id=>{
 const failed=window.forgeFailedModules;
 const common=['app.js','hub.js','records-ui.js'];
 const required=id==='universe'?[...common,'universe-ui.js']:id==='props'?[...common,'props-ui.js']:id==='moves'?[...common,'animation-addon.js','props-ui.js','creator-ui.js']:common;
 const missing=required.filter(name=>failed.has(name));
 if(typeof hub==='undefined'&&!missing.includes('hub.js'))missing.push('hub.js');
 return {ready:!missing.length,reason:missing.length?'Offline: '+missing.join(', ')+' could not load. Close and reopen Forge.':''};
};
