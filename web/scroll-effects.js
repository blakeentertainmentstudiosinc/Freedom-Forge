/* Blurred, faded edges for scrollable navigation and result menus. */
(()=>{
  const selector='#forge-sidebar-tree,.rail,.move-list,.asset-results,.forge-cak-results,.forge-explorer-list,.forge-folder-pane,#cak-entry-list,#cak-files,#source-files,#library-member-results,[role="menu"],[role="listbox"],[class*="results"],[class*="list"],[class*="menu"],[id*="results"],[id*="list"],[id*="menu"],#modal-body,#inspector,#panel,.inspector,.catalog,.app>main,#record-editor,.forge-animation-main,.forge-animation-sidebar,.forge-animation-layout,.creator-preview,.motion-author-panel,[class*="pane"],[class*="scroll"],[class*="sidebar"],[class*="panel"]';
  const minimumHeight=120;
  const entries=new Map();
  if(!document.getElementById('forge-scroll-edge-style')){
    const style=document.createElement('style');style.id='forge-scroll-edge-style';
    style.textContent='.forge-reflect-scroll{-webkit-mask-image:linear-gradient(to bottom,transparent 0,#000 var(--forge-scroll-top-fade,0px),#000 calc(100% - var(--forge-scroll-bottom-fade,0px)),transparent 100%);mask-image:linear-gradient(to bottom,transparent 0,#000 var(--forge-scroll-top-fade,0px),#000 calc(100% - var(--forge-scroll-bottom-fade,0px)),transparent 100%)}.forge-scroll-reflection{position:fixed;z-index:10005;overflow:hidden;pointer-events:none;background:transparent;-webkit-backdrop-filter:blur(4px);backdrop-filter:blur(4px)}';
    (document.head||document.documentElement).append(style);
  }
  const band=40;
  let pending=false;
  function remove(entry){
    entry.hosts.forEach(host=>host.remove());
    entry.element.classList.remove('forge-reflect-scroll');
    entry.element.style.removeProperty('--forge-scroll-top-fade');
    entry.element.style.removeProperty('--forge-scroll-bottom-fade');
    entries.delete(entry.element);
  }
  // Each scrollable list gets two thin overlays (top and bottom) that blur
  // what is underneath; the list itself fades out at the same edges.
  function create(element){
    const entry={element,hosts:[]};
    for(let i=0;i<2;i++){
      const host=document.createElement('div');host.className='forge-scroll-reflection';host.setAttribute('aria-hidden','true');host.inert=true;host.hidden=true;
      document.body.append(host);entry.hosts.push(host);
    }
    entries.set(element,entry);return entry;
  }
  // A list covered by something else (a panel or dialog opened over the
  // page) gets no edges: they are drawn above everything and landed on
  // whatever covered it.
  function uncovered(el,rect){
    const ys=[rect.top+6,rect.top+rect.height/2,rect.bottom-6],xs=[rect.left+rect.width*.25,rect.left+rect.width*.75];
    for(const y of ys)for(const x of xs){
      if(x<0||y<0||x>=innerWidth||y>=innerHeight)continue;
      const hit=document.elementFromPoint(x,y);
      if(hit&&(hit===el||el.contains(hit)))return true;
    }
    return false;
  }
  window.forgeScrollUncovered=uncovered;
  function draw(entry){
    const el=entry.element;
    if(!el.isConnected){remove(entry);return;}
    const rect=el.getBoundingClientRect(),max=Math.max(0,el.scrollHeight-el.clientHeight);
    if(rect.width<5||rect.height<band*3||max<2||!uncovered(el,rect)){entry.key='';entry.hosts.forEach(h=>h.hidden=true);el.classList.remove('forge-reflect-scroll');return;}
    const top=el.scrollTop>1,bottom=el.scrollTop<max-1;
    const size=Math.min(band,Math.floor(rect.height/4));
    // Nothing changed since the last draw: no style writes (each one makes
    // the browser recompute styles and repaint the blur).
    const key=top+'|'+bottom+'|'+rect.left+'|'+rect.top+'|'+rect.width+'|'+rect.bottom+'|'+size;
    if(entry.key===key)return;entry.key=key;
    el.classList.add('forge-reflect-scroll');
    el.style.setProperty('--forge-scroll-top-fade',top?band+'px':'0px');
    el.style.setProperty('--forge-scroll-bottom-fade',bottom?band+'px':'0px');
    entry.hosts.forEach((host,i)=>{
      const show=i===0?top:bottom;
      if(host.hidden===show)host.hidden=!show;
      if(!show)return;
      host.style.left=rect.left+'px';host.style.top=(i===0?rect.top:rect.bottom-size)+'px';
      host.style.width=rect.width+'px';host.style.height=size+'px';
      host.style.maskImage=i===0?'linear-gradient(to bottom, black, transparent)':'linear-gradient(to top, black, transparent)';
    });
  }
  function schedule(){if(pending)return;pending=true;setTimeout(()=>{pending=false;for(const entry of [...entries.values()])draw(entry);},16);}
  document.addEventListener('scroll',event=>{
    const el=event.target;
    if(el instanceof HTMLElement&&el.clientHeight>=minimumHeight&&el.scrollHeight>el.clientHeight+1&&!entries.has(el))create(el);
    schedule();
  },true);
  // Lists that already overflow get their edges before the first scroll.
  function scrollable(el){
    if(entries.has(el)||el.clientHeight<minimumHeight||el.scrollHeight<=el.clientHeight+1)return false;
    const y=getComputedStyle(el).overflowY;return y==='auto'||y==='scroll'||y==='overlay';
  }
  let scanTimer=0;
  function scan(){
    scanTimer=0;
    fillLists();
    for(const el of document.querySelectorAll(selector))if(el instanceof HTMLElement&&scrollable(el))create(el);
    schedule();
  }
  // Result lists with a fixed CSS height cap grow down to the bottom of the
  // window (or of the pane that scrolls them) so they never stop short.
  const fillSelector='.state-results,.asset-results';
  function fillLists(){
    if(innerWidth<=900)return;
    for(const el of document.querySelectorAll(fillSelector)){
      if(!(el instanceof HTMLElement)||el.closest('.record-workbench'))continue;
      if(el.dataset.forgeFill===undefined){
        const cap=getComputedStyle(el).maxHeight;
        el.dataset.forgeFill=/px$/.test(cap)?'1':'0';
      }
      if(el.dataset.forgeFill!=='1'||!el.offsetParent)continue;
      let scroller=el.parentElement;
      while(scroller&&scroller!==document.body){const y=getComputedStyle(scroller).overflowY;if(y==='auto'||y==='scroll')break;scroller=scroller.parentElement;}
      let limit=innerHeight;
      if(scroller&&scroller!==document.body){const b=scroller.getBoundingClientRect();limit=Math.min(limit,b.bottom-(parseFloat(getComputedStyle(scroller).paddingBottom)||0));}
      const top=el.getBoundingClientRect().top;
      if(top>limit-160)continue;
      let height=Math.max(220,Math.floor(limit-top-12));
      el.style.maxHeight=height+'px';
      // Leave room for anything below the list (paging buttons, notes).
      if(scroller&&scroller!==document.body){
        const over=scroller.scrollHeight-scroller.clientHeight;
        if(over>0&&scroller.scrollTop===0){height=Math.max(220,height-over);el.style.maxHeight=height+'px';}
      }
    }
  }
  function scanSoon(){if(!scanTimer)scanTimer=setTimeout(scan,120);}
  window.addEventListener('resize',()=>{schedule();scanSoon();},{passive:true});
  function start(){
    scan();
    new MutationObserver(records=>{
      // Ignore the overlays this script adds, and its own class/style changes.
      // Toolbar categories opening/closing rescan once their animation ends.
      const own=r=>r.type==='attributes'?(entries.has(r.target)||r.target.classList?.contains('forge-scroll-reflection')||!!r.target.closest?.('#forge-activity')||(r.attributeName==='open'&&!!r.target.closest?.('#forge-sidebar-tree'))):[...r.addedNodes,...r.removedNodes].every(n=>n.classList?.contains('forge-scroll-reflection'));
      if(records.every(own))return;
      scanSoon();
    }).observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['class','hidden','open','aria-expanded']});
    window.addEventListener('load',scanSoon);
  }
  // Lets animations (e.g. tool categories opening) keep the edges in step.
  // Cheap per-frame redraw of known lists; pass true to also look for new ones.
  // near: only lists containing that element (an animating category), so a
  // frame does not measure every list on the page.
  window.forgeScrollEdgesRefresh=(findNew=false,near=null)=>{
    if(findNew)for(const el of document.querySelectorAll(selector))if(el instanceof HTMLElement&&scrollable(el))create(el);
    // A full refresh redraws every edge even if nothing seems to have changed.
    for(const entry of entries.values())if(!near||entry.element.contains(near)){if(findNew)entry.key='';draw(entry);}
  };
  if(document.body)start();else document.addEventListener('DOMContentLoaded',start);
})();
// Scroll position for the window's orange rim: the native frame draws a
// spotlight of the page's background on its right (vertical) and bottom
// (horizontal) bars, only while the pointer is over this window. The page
// says which list is being scrolled and how far; nothing is sent while
// nothing changes.
(()=>{
  const host=window.chrome&&window.chrome.webview;if(!host)return;
  // Shown only while the pointer is over the window.
  let active=null,inside=false,last='',queued=false;
  // Only real overflow: a few stray pixels made a bar almost the whole rim long.
  const over=(el,axis)=>axis?el.scrollHeight>el.clientHeight+24:el.scrollWidth>el.clientWidth+24;
  const scrolls=(el,axis)=>{
    if(el===document.scrollingElement)return over(el,axis);
    if(!(el instanceof HTMLElement)||!el.isConnected||!el.offsetParent&&getComputedStyle(el).position!=='fixed')return false;
    const s=getComputedStyle(el)[axis?'overflowY':'overflowX'];
    if(!((s==='auto'||s==='scroll'||s==='overlay')&&over(el,axis)))return false;
    return !window.forgeScrollUncovered||window.forgeScrollUncovered(el,el.getBoundingClientRect());
  };
  // Without a list scrolled yet: the biggest one that can scroll.
  function largest(){
    let best=null,area=0;
    const all=[document.scrollingElement,...document.querySelectorAll('#forge-sidebar-tree,.rail,.move-list,#modal-body,.inspector-content,.app>main,[class*="list"],[class*="results"],[class*="pane"],[class*="panel"],[class*="scroll"],[class*="sidebar"]')];
    for(const el of all){if(!el||!scrolls(el,true))continue;const a=el.clientWidth*el.clientHeight;if(a>area){area=a;best=el;}}
    return best;
  }
  function background(el){
    for(let n=el;n&&n.nodeType===1;n=n.parentElement){
      const c=getComputedStyle(n).backgroundColor,m=c.match(/[\d.]+/g);
      if(m&&(m.length<4||+m[3]>0.5))return m.slice(0,3).map(v=>Math.round(+v)).join(',');
    }
    return '17,18,26';
  }
  function send(){
    queued=false;
    let msg='forge-rimbar:0';
    if(inside){
      if(!active||!scrolls(active,true)&&!scrolls(active,false))active=largest();
      const el=active;
      if(el){
        const v=scrolls(el,true),h=scrolls(el,false);
        const f=x=>x.toFixed(4);
        const vs=v?el.scrollTop/el.scrollHeight:0,vl=v?el.clientHeight/el.scrollHeight:0;
        const hs=h?el.scrollLeft/el.scrollWidth:0,hl=h?el.clientWidth/el.scrollWidth:0;
        // Where the list starts (device px from the top of the page), so
        // the bar on the rim never rises past the header above the list.
        const top=el===document.scrollingElement?0:Math.max(0,Math.round(el.getBoundingClientRect().top*(window.devicePixelRatio||1)));
        if(v||h)msg='forge-rimbar:1,'+f(vs)+','+f(vl)+','+f(hs)+','+f(hl)+','+background(el===document.scrollingElement?document.body:el)+','+top;
      }
    }
    if(msg!==last){last=msg;try{host.postMessage(msg);}catch(e){}}
  }
  const queue=()=>{if(!queued){queued=true;requestAnimationFrame(send);}};
  document.addEventListener('scroll',e=>{
    const el=e.target===document?document.scrollingElement:e.target;
    if(el&&(scrolls(el,true)||scrolls(el,false)))active=el;queue();
  },{capture:true,passive:true});
  document.addEventListener('pointerover',e=>{
    // Hovering a list makes it the one shown.
    if(!inside){inside=true;}
    for(let n=e.target;n&&n.nodeType===1;n=n.parentElement)if(scrolls(n,true)){active=n;break;}
    queue();
  },{passive:true});
  window.addEventListener('resize',queue);
  document.documentElement.addEventListener('pointerleave',()=>{inside=false;queue();});
  new MutationObserver(queue).observe(document.documentElement,{childList:true,subtree:true});
  queue();window.addEventListener('load',queue);
})();
