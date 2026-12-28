"use strict";
// Bootstrap is window-local. Once the HTML shell is visible, individual
// components own their loading indicators; no background request may re-cover
// an already usable workshop or an unrelated Forge window.
(() => {
  let bootDone=false;
  let diagnosticTimer=null;
  const components=new WeakMap();
  const observedFrames=new WeakSet();
  const overlay=()=>document.getElementById('forge-window-loading');
  function notifyHost(message){try{window.chrome?.webview?.postMessage(message);}catch{}}
  function completeBootstrap(){
    if(bootDone)return;
    bootDone=true;
    if(diagnosticTimer!==null)clearTimeout(diagnosticTimer);
    // Fade the cover and the blur out together; dropping both in one
    // frame made the end of the opening animation jump.
    const cover=overlay();
    document.body.classList.add('forge-loading-out');
    document.body.classList.remove('forge-is-loading');
    if(cover&&!cover.hidden){
      cover.classList.add('forge-window-loading-out');
      // The cover is clear after .2s; the window keeps sharpening to .45s.
      setTimeout(()=>{cover.hidden=true;cover.classList.remove('forge-window-loading-out');},220);
      setTimeout(()=>document.body.classList.remove('forge-loading-out'),480);
    }else document.body.classList.remove('forge-loading-out');
    notifyHost('window-ready');
  }
  window.forgeWindowReady=completeBootstrap;
  // Legacy callers still receive an API, but a request must never turn the
  // full-window loading shield back on after the first render.
  window.forgeWindowLoading=message=>{
    const status=document.getElementById('forge-activity-label');
    if(status)status.textContent=String(message||'Loading…');
  };
  function loadingTarget(target){
    if(typeof target==='string')target=document.querySelector(target);
    return target instanceof Element?target:null;
  }
  window.forgeShowComponentLoading=(target,message='Loading…')=>{
    // The full-window bootstrap shield already covers this work. Do not show a
    // second component spinner until the requested window has become ready.
    if(!bootDone)return ()=>{};
    target=loadingTarget(target);
    if(!target)return ()=>{};
    const existing=components.get(target);
    if(existing){existing.label.textContent=message;return existing.stop;}
    const shield=document.createElement('div');
    shield.className='forge-component-loading';shield.setAttribute('role','status');
    shield.setAttribute('aria-live','polite');
    const icon=document.createElement('span');icon.className='forge-component-spinner';icon.setAttribute('aria-hidden','true');
    const label=document.createElement('span');label.textContent=message;
    shield.append(icon,label);
    target.classList.add('forge-loading-target');
    target.setAttribute('aria-busy','true');
    target.append(shield);
    let closed=false;
    function stop(){
      if(closed)return;closed=true;
      shield.remove();target.classList.remove('forge-loading-target');target.removeAttribute('aria-busy');
      components.delete(target);
    }
    components.set(target,{label,stop});
    return stop;
  };
  window.forgeSetComponentLoading=(target,busy,message)=>{
    target=loadingTarget(target);
    if(!target)return;
    if(busy)return window.forgeShowComponentLoading(target,message);
    components.get(target)?.stop();
  };
  function watchFrame(frame){
    if(observedFrames.has(frame))return;
    observedFrames.add(frame);
    if(!frame.isConnected)return;
    // A busy 3D viewport masks only that frame's rectangular footprint.
    const host=frame.parentElement;if(!host)return;
    const shield=document.createElement('div');
    shield.className='forge-frame-loading';shield.setAttribute('role','status');
    shield.innerHTML='<span class="forge-component-spinner" aria-hidden="true"></span><span>Loading 3D preview…</span>';
    host.classList.add('forge-frame-loading-host');
    host.append(shield);
    const align=()=>{
      if(!frame.isConnected)return;
      const rectangle=frame.getBoundingClientRect();
      const parent=host.getBoundingClientRect();
      Object.assign(shield.style,{
        top:`${rectangle.top-parent.top+host.scrollTop}px`,
        left:`${rectangle.left-parent.left+host.scrollLeft}px`,
        width:`${rectangle.width}px`,height:`${rectangle.height}px`,
        right:'auto',bottom:'auto'
      });
    };
    align();
    const resize=typeof ResizeObserver==='function'?new ResizeObserver(align):null;
    resize?.observe(frame);
    let done=false;
    const finish=()=>{
      if(done)return;done=true;clearTimeout(fallback);
      resize?.disconnect();shield.remove();
      // Only remove the host class when no other preview in it remains pending.
      if(!host.querySelector('.forge-frame-loading'))host.classList.remove('forge-frame-loading-host');
      frame.removeEventListener('load',finish);frame.removeEventListener('error',fail);
    };
    const fail=()=>{shield.lastElementChild.textContent='Preview unavailable';setTimeout(finish,1400);};
    const fallback=setTimeout(()=>{shield.lastElementChild.textContent='Preview is still loading; controls remain available.';finish();},18000);
    frame.addEventListener('load',finish,{once:true});
    frame.addEventListener('error',fail,{once:true});
    try{if(frame.contentDocument?.readyState==='complete'&&frame.contentDocument.URL!=='about:blank')finish();}catch{}
  }
  function observePreviews(){
    document.querySelectorAll('iframe.forge-frame').forEach(watchFrame);
  }
  window.forgeWaitForEmbeddedViewers=async()=>{
    // Never await every iframe: slow previews must not block ready controls.
    observePreviews();
  };
  window.forgeWindowLoadFailed=error=>{
    const message=String(error?.message||error||'Unknown error');
    // A failing workshop must never expose the unrelated default move-library
    // HTML. Show an actionable error within its own tool region instead.
    document.body.classList.add('forge-workshop-window','forge-single-tool','forge-window-failed');
    const modal=document.getElementById('modal');
    const heading=document.getElementById('modal-title');
    if(heading)heading.textContent='Unable to open this workshop';
    if(modal)modal.hidden=false;
    const target=document.querySelector('#modal-body')||document.querySelector('main');
    if(target){
      const errorBox=document.createElement('div');errorBox.className='forge-component-error';
      errorBox.textContent='This tool could not finish loading: '+message;
      target.replaceChildren(errorBox);
    }
    completeBootstrap();
    notifyHost('window-load-error:'+message.slice(0,260));
  };
  // The window stays hidden until this page has drawn its first frame (the
  // loading cover), so a new window never shows blank or black first.
  document.addEventListener('DOMContentLoaded',()=>{
    // Four frames: at two, the cover's own layer was sometimes not composed yet.
    let frames=0;const tick=()=>{if(++frames>=4)notifyHost('forge-first-paint');else requestAnimationFrame(tick);};requestAnimationFrame(tick);
  },{once:true});
  document.addEventListener('DOMContentLoaded',()=>{
    // Do NOT release the desktop shield here: the initial HTML is the legacy
    // move-library page, regardless of which workshop is being opened. The
    // workshop router explicitly calls forgeWindowReady() only after it has
    // constructed the requested tool or sidebar. Releasing here produces a
    // visible flash of the wrong start page in every new WebView2 window.
    const label=document.getElementById('forge-window-loading-message');
    if(label)label.textContent='Opening the requested Forge workshop…';
    diagnosticTimer=setTimeout(()=>{
      if(bootDone)return;
      if(label)label.textContent='This workshop is still preparing. Its other Forge windows remain usable.';
    },20000);
    observePreviews();
    const parent=document.getElementById('modal')||document.body;
    new MutationObserver(observePreviews).observe(parent,{subtree:true,childList:true});
  },{once:true});
})();
