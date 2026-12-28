// Draggable in-workshop splitters persist globally across mod profiles.
// This stores only the widths selected by the user, never game payloads.
(()=>{
  'use strict';
  const rootSelector='.animation-workbench,.record-workbench,.asset-workbench ,.creator-layout';
  const getKey=el=>el.classList.contains('creator-layout')?'create-a-move':
    el.classList.contains('forge-props-layout')?'props':
    el.classList.contains('animation-workbench')?'animations':
    el.classList.contains('record-workbench')?'records':'assets';
  let settings={};let timer=null;
  const send=()=>{
    clearTimeout(timer);
    timer=setTimeout(()=>{fetch('api/layout-preferences',{
      method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(settings)
    }).catch(()=>{});},420);
  };
  function install(el){
    if(el.dataset.forgeSplit||el.children.length!==2)return;
    const left=el.children[0],right=el.children[1];
    if(!left||!right)return;
    el.dataset.forgeSplit=getKey(el);
    const key=el.dataset.forgeSplit;
    const bar=document.createElement('div');
    bar.className='forge-pane-divider';bar.setAttribute('role','separator');
    bar.setAttribute('aria-label','Resize '+key+' panes');bar.setAttribute('aria-orientation','vertical');
    bar.tabIndex=0;
    el.insertBefore(bar,right);
    const min=185;
    function apply(){
      if(!el.isConnected)return;
      const available=el.clientWidth;
      if(available<675){el.classList.add('forge-split-stacked');el.style.gridTemplateColumns='';return;}
      el.classList.remove('forge-split-stacked');
      const width=Math.max(min,Math.min(settings[key]||Math.round(available*.32),available-min-24));
      el.style.gridTemplateColumns=width+'px 8px minmax(0,1fr)';
    }
    const resize=new ResizeObserver(()=>apply());resize.observe(el);
    bar.addEventListener('pointerdown',event=>{
      if(el.classList.contains('forge-split-stacked'))return;
      event.preventDefault();bar.setPointerCapture(event.pointerId);
      const rect=el.getBoundingClientRect();
      const move=e=>{settings[key]=Math.max(min,Math.min(Math.round(e.clientX-rect.left),el.clientWidth-min-24));apply();};
      const up=()=>{bar.removeEventListener('pointermove',move);bar.removeEventListener('pointerup',up);bar.removeEventListener('pointercancel',up);send();};
      bar.addEventListener('pointermove',move);bar.addEventListener('pointerup',up);bar.addEventListener('pointercancel',up);
    });
    bar.addEventListener('keydown',event=>{
      if(!['ArrowLeft','ArrowRight'].includes(event.key))return;
      event.preventDefault();settings[key]=Math.max(min,Math.min((settings[key]||Math.round(el.clientWidth*.32))+(event.key==='ArrowLeft'?-24:24),el.clientWidth-min-24));apply();send();
    });
    apply();
  }
  // Two side-by-side panes fall apart when stacked, so the window may not
  // get narrower than both panes need: tell the native window that width.
  const PANES_MIN=880;let lastMin=-1;
  function reportMinWidth(){
    const host=window.chrome&&window.chrome.webview;if(!host)return;
    let need=0;
    document.querySelectorAll(rootSelector).forEach(el=>{
      if(!el.isConnected||!el.getClientRects().length)return;
      // Everything around the panes (margins, rail) stays as it is.
      need=Math.max(need,Math.ceil(window.innerWidth-el.clientWidth+PANES_MIN));
    });
    const px=Math.round(need*(window.devicePixelRatio||1));
    if(px!==lastMin){lastMin=px;try{host.postMessage('forge-min-width:'+px);}catch(e){}}
  }
  function scan(){document.querySelectorAll(rootSelector).forEach(install);reportMinWidth();}
  fetch('api/layout-preferences').then(r=>r.ok?r.json():{}).then(p=>{settings=p;scan();}).catch(()=>scan());
  let scheduled=false;
  new MutationObserver(()=>{
    if(scheduled)return;
    scheduled=true;requestAnimationFrame(()=>{scheduled=false;scan();});
  }).observe(document.body,{childList:true,subtree:true});
})();
