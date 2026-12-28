import { S, on } from './state.js';
import { loadCatalog, catalog, registerNativePlacedProp } from './catalog.js';
import * as V from './viewport.js';
import * as store from './store.js';
import { initTools, preloadPhysics } from './tools.js';
import { initUI } from './ui.js';
import { setupForgeSources, initForgeBridge } from './forge-bridge.js';
import { toast } from './toast.js';

const $ = (id) => document.getElementById(id);

async function boot() {
  try {
    $('loading-text').textContent='Loading prop catalog…';
    await loadCatalog();
    if (!catalog.verifiedNativeIds) {
      const warning=document.createElement('p');warning.className='muted';
      warning.style.cssText='padding:8px 12px;color:#f5ca78;font-size:12px';
      warning.textContent='Bundled models are for preview. Open a game PropsSet JSFB to edit, duplicate and export real native placements; import the original ID catalog for the fully mapped prop library.';
      document.querySelector('#sidebar .brand')?.after(warning);
    }
    $('loading-text').textContent='Connecting prop files…';
    await setupForgeSources();
    const restored = store.loadSaved();
    // Previously placed native game props must remain editable after a reload.
    for(const prop of S.props){
      const match=/^native_(\d+)_(\d+)$/.exec(prop.key||'');
      if(match)registerNativePlacedProp(Number(match[1]),Number(match[2]));
    }

    $('loading-text').textContent='Starting 3D view…';
    V.initViewport($('canvas-host'));
    parent.postMessage({forge:true,type:'prop-progress',message:'Loading arena models…'},location.origin);
    initTools();
    initUI();
    on('props', V.syncProps);

    const needed = V.envModelsFor(S.env);
    let done = 0;
    await Promise.all(needed.map((id) => V.ensureEnv(id).then(() => {
      done++;
      $('loading-bar').style.width = `${(done / needed.length) * 100}%`;
      $('loading-text').textContent = `Loading arena… ${done}/${needed.length}`;
    })));

    V.applyEnvState();
    V.syncProps();
    $('loading').classList.add('done');
    parent.postMessage({forge:true,type:'prop-progress',message:'Opening prop scene…'},location.origin);
    await initForgeBridge();
    preloadPhysics();
    V.preloadProps();
    if (restored && S.props.length) {
      toast(`Restored ${S.props.length} props from your last session`);
    }
  } catch (e) {
    console.error(e);document.getElementById('loading').dataset.error=window.forgeFriendlyError?.(e)||e.message;parent.postMessage({forge:true,type:'error',message:window.forgeFriendlyError?.(e)||e.message},location.origin);
    $('loading-text').textContent = location.protocol === 'file:'
      ? 'Open this page through a web server, not as a file (see README).'
      : `Failed to load: ${window.forgeFriendlyError?.(e)||e.message}`;
  }
}

boot();
