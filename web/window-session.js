'use strict';
// Route data/database editor workspaces to their own workshop windows.
(() => {
 const key=new URLSearchParams(location.search).get('workshop');
 const nativeFetch=window.fetch.bind(window);
 window.fetch=(input,options={})=>{
  const url=new URL(typeof input==='string'?input:input.url,location.href);
  if(url.origin!==location.origin)return nativeFetch(input,options);
  const headers=new Headers(options.headers||(typeof input==='string'?undefined:input.headers));
  const session=window.forgeActiveToolKey||key;
  if(session&&/^(?:mods|trace|live|preview|clips|files|data|imports|content|sources|review|(?:section|tool)-[a-z0-9_-]+)$/.test(session))headers.set('X-Forge-Window',session);
  return nativeFetch(input,{...options,headers});
 };
})();
