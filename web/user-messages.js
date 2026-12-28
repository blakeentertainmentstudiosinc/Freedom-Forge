// Friendly, local-app terminology for user-facing diagnostics.
// Keep full technical diagnostics in console/logs; never show an address or URL
// in a toast, loading status, workshop error, or preview warning.
(()=>{
  'use strict';
  function friendly(value){
    let s=String(value?.message??value??'');
    // A failed dynamic module import needs a useful remedy, not a loopback URL.
    const module=s.match(/(?:dynamically imported module|importing a module script|failed to fetch module)[^\n]*/i);
    if(module){
      const path=s.match(/\/([^\/\s?#"']+\.js)(?:[?#]|\s|$)/i);
      const label=path?.[1] ? ` (${path[1]})` : '';
      return 'The Forge viewer component'+label+' could not load. Reload the viewer; if it persists, reinstall this Forge build.';
    }
    // Remove both local and external addresses from error text; only game
    // sources/file names, not HTTP endpoint information, are useful here.
    s=s.replace(/(?:https?:\/\/|wss?:\/\/)[^\s<>"']+/gi,'the local Forge service');
    s=s.replace(/(?:\b(?:\d{1,3}\.){3}\d{1,3}|\blocalhost\b|\b0\.0\.0\.0\b|\[::1\]|\b::1\b)(?::\d{1,5})?(?:\/[^\s<>"']*)?/gi,'the local Forge service');
    s=s.replace(/\b(?:host|server|endpoint)\s*(?:at|:|=)\s*(?:the local Forge service|\d{1,5})/gi,'Forge service');
    return s;
  }
  window.forgeFriendlyText=friendly;
  window.forgeFriendlyError=friendly;
  // Some nested 3D tools set error text directly rather than calling notify().
  // Sanitize ONLY status/error surfaces; avoid rewriting filenames, code/data
  // editors, imported records, or native game content.
  const surfaces='#toast,#toasts,#forge-activity-label,#status-text,#forge-auto-motion-status,#prop-status,#loading-text,#status,.error-text,.form-error,[role="alert"]';
  function scrubText(node){
    if(node.nodeType!==Node.TEXT_NODE||!node.parentElement?.closest(surfaces))return;
    const before=node.nodeValue,after=friendly(before);
    if(before!==after)node.nodeValue=after;
  }
  function scrubBranch(node){
    if(node.nodeType===Node.TEXT_NODE){scrubText(node);return;}
    if(node.nodeType!==Node.ELEMENT_NODE)return;
    if(!node.closest(surfaces)&&!node.querySelector(surfaces))return;
    const walker=document.createTreeWalker(node,NodeFilter.SHOW_TEXT);
    while(walker.nextNode())scrubText(walker.currentNode);
  }
  function install(){
    if(!document.body)return;
    new MutationObserver(mutations=>{
      for(const mutation of mutations){
        if(mutation.type==='characterData')scrubText(mutation.target);
        for(const node of mutation.addedNodes)scrubBranch(node);
      }
    }).observe(document.body,{subtree:true,childList:true,characterData:true});
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',install,{once:true});
  else install();
})();
