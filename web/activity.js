// Shared loading feedback for the desktop UI and its embedded workshops.
(()=>{
  const jobs=new Map();let serial=0;
  const MIN_VISIBLE_MS=1000;
  const removalTimers=new Map();
  const embedded=window.parent!==window;
  function render(){
    if(embedded)return;
    const panel=document.querySelector('#forge-activity');if(!panel)return;
    const rank=key=>key.startsWith('catalog-foreground-')?0:key.startsWith('request-')?1:2;
    const prioritized=[...jobs].sort(([a],[b])=>rank(a)-rank(b));
    const rows=prioritized.map(([,job])=>job);panel.hidden=!rows.length;
    panel.setAttribute('aria-busy',String(!!rows.length));
    const label=document.querySelector('#forge-activity-label');
    const labels=[...new Set(rows.map(row=>row.label))];
    const text=labels.slice(0,2).join(' · ')+(labels.length>2?' · '+(labels.length-2)+' more tasks':'');
    const safe=window.forgeFriendlyText?window.forgeFriendlyText(text):text;
    if(label.textContent!==safe)label.textContent=safe;
    const measured=rows.find(row=>Number.isFinite(row.total)&&row.total>0);
    const meter=document.querySelector('#forge-activity-meter');meter.hidden=!measured;
    if(measured){meter.max=measured.total;meter.value=measured.done||0;}
  }
  function set(key,label,done,total){
    if(embedded){parent.postMessage({forge:true,type:'activity',key,label,done,total},location.origin);return;}
    if(removalTimers.has(key)){
      clearTimeout(removalTimers.get(key));
      removalTimers.delete(key);
    }
    const prior=jobs.get(key);
    if(label){
      // A new operation/label gets its own one-second display period.
      // Repeated background polls for the same label do not restart it.
      const since=prior&&prior.label===label?prior.since:Date.now();
      jobs.set(key,{label,done,total,since});
    }else if(prior){
      const remaining=Math.max(0,MIN_VISIBLE_MS-(Date.now()-prior.since));
      if(remaining){
        removalTimers.set(key,setTimeout(()=>{
          removalTimers.delete(key);
          jobs.delete(key);
          render();
        },remaining));
      }else jobs.delete(key);
    }
    render();
  }
  function begin(label){const key='request-'+(++serial);set(key,label);return()=>set(key,null);}
  window.forgeActivity={set,begin};
  const originalFetch=window.fetch.bind(window);
  // Name the workshop or operation rather than showing a generic "Loading data".
  // This is presentation-only: no file contents or payloads are persisted here.
  const exact={
    status:'Checking Move Library status',moves:'Loading Move Library results',detail:'Loading selected move settings',
    review:'Loading staged move changes',animations:'Checking Animation Definitions',
    'animation-list':'Listing animation definitions','animation-browser':'Searching animation definitions',
    'animation-detail':'Loading animation events and transitions','animation-routing':'Mapping animation routes','animation-node':'Inspecting animation state',
    'animation-reference':'Loading original wwe.adefs','animation-open-cak':'Opening game animation definitions',
    'animation-stage':'Staging animation edits','animation-edit':'Applying animation event edits',
    'animation-add':'Adding animation state','animation-undo':'Undoing animation changes',
    'animation-redo':'Redoing animation changes','animation-project':'Saving animation project',
    'animation-import-project':'Opening animation project','animation-definition-export':'Exporting animation definitions',
    'export-adef':'Exporting edited wwe.adefs','open-adef':'Opening selected ADEF',
    'assets':'Reading game asset list','asset-scan':'Scanning WWE 2K26 game folder',
    'asset-detail':'Inspecting selected game file','asset-open':'Opening selected game file',
    'asset-download':'Extracting requested game file',
    'game-files':'Searching files inside CAK archives',
    'cak-archives':'Listing WWE 2K26 CAK archives','cak-catalog':'Reading selected CAK directory',
    'cak-index-start':'Updating game archive directory index','cak-index-search':'Searching game archive directory',
    'cak-entry-download':'Extracting selected CAK entry','cak-info':'Reading CAK archive details',
    'cak-motion-info':'Checking selected animation clip',
    'cak-motion-extract':'Extracting selected animation clip',
    'clip-catalog':'Finding clip sources for Animation Preview',
    'clip-access':'Checking optional clip exports','clip-access-choice':'Preparing requested clip exports',
    'clip-bones-upload':'Decoding selected clip skeleton channels',
    'clip-playback-upload':'Preparing selected clip playback',
    'clip-extract-upload':'Inspecting requested native clip',
    'clip-collection':'Reading selected clip collection',
    'clip-collection-upload':'Opening selected clip collection',
    'clip-collection-extract':'Extracting selected member of clip collection',
    'clip-collection-build':'Building edited clip collection',
    'clip-author':'Building custom animation clip',
    'motion-source':'Reading selected clip from game CAKs',
    'motion-part':'Opening animation segment',
    'motion-parts':'Listing saved animation segments',
    'motion-part-save':'Saving selected animation segment',
    'native-motion-link':'Resolving animation clip reference',
    'linked-clips':'Finding clips linked to current animation',
    'probe-motion':'Reading motion clip metadata',
    'skeleton-rig':'Loading selected native wrestler skeleton',
    'skeleton':'Loading wrestler skeleton','cak-bone-map':'Resolving native bone mapping',
    'create-move-catalog':'Searching Create-a-Move parts',
    'create-move-native':'Loading selected Create-a-Move part',
    'create-move-templates':'Loading move gameplay templates',
    'create-move-id':'Reserving custom move ID',
    'create-move-package':'Building custom move package · Do not close Forge',
    'create-move-install':'Installing custom move · Do not close Forge',
    'props-files':'Finding native PropsSet files',
    'props-source':'Loading native 3D prop placements',
    'props-package':'Packaging edited PropsSet',
    'data':'Loading current JSFB editor state','data-families':'Identifying JSFB format',
    'workshops':'Listing game workshops','workshop-sections':'Loading workshop menu',
    'workshop-sources':'Finding workshop JSFB sources',
    'workshop-open':'Opening selected workshop JSFB',
    'workshop-cache-retry':'Retrying required workshop source discovery',
    'data-collections':'Listing JSFB collections','data-records':'Loading JSFB records',
    'data-record':'Loading selected JSFB record','data-open':'Opening custom JSFB',
    'data-operation':'Editing JSFB record','data-stage':'Saving JSFB edits',
    'data-tools':'Loading native JSFB utilities','data-tool':'Applying native JSFB operation',
    'data-export':'Exporting edited JSFB','data-project':'Saving JSFB project',
    'database':'Loading asset database','database-open':'Opening selected asset database',
    'database-stage':'Saving asset database edits',
    'texture-info':'Inspecting selected texture','texture-convert':'Converting selected texture',
    'universe':'Loading Universe Mode workspace','universe-stage':'Saving Universe Mode setup',
    'universe-insert-plan':'Reviewing Universe Mode native export',
    manager:'Loading mod profiles','manager-config':'Connecting WWE 2K26 installation',
    'manager-profile':'Saving mod profile','manager-active':'Switching mod profile',
    'manager-bake':'Baking the active profile BakeMe folder into a CAK',
    'manager-stage':'Preparing profile BakeMe folder',
    'manager-restore':'Restoring original game mod files',
    'manager-loader':'Installing WWE 2K26 mod loader',
    'deployment-plan':'Checking mod deployment changes',
    edit:'Staging Move Library edits',undo:'Undoing move edits',redo:'Redoing move edits',
    open:'Opening CAM move definitions',codec:'Validating animation codec',
    export:'Exporting CAM Move Data',project:'Saving Move Library project',
    'import-project':'Opening Move Library project',
  };
  const lastPart=s=>String(s||'').replace(/\\/g,'/').split('/').pop();
  function labelFor(input,options){
    const url=new URL(typeof input==='string'||input instanceof URL?input:input.url,location.href);
    const route=url.pathname.split('/api/')[1]||'';
    const name=lastPart(url.searchParams.get('name')||url.searchParams.get('path')||'').slice(0,64);
    let body={};
    if(typeof options?.body==='string'&&options.body.length<4096&&options.body.startsWith('{')){
      try{body=JSON.parse(options.body);}catch(_error){/* Other payload formats do not contain labels. */}
    }
    const family=String(url.searchParams.get('family')||body.family||'').replace(/[<>]/g,'').slice(0,48);
    if(route==='animation-browser'&&url.searchParams.get('q'))return 'Searching animation names and groups';
    const section=url.searchParams.get('section')||'';
    const workshopLabels={characters:'Characters',entrances:'Entrances & victories',
      arenas:'Arenas',props:'Props',presentation:'Presentation',championships:'Championships',
      teams:'Teams & stables',universe:'Universe mode',mygm:'MyGM',matches:'Match setup',
      files:'Files & databases',moves:'Move Library'};
    const currentWorkshop=window.forgeActiveWorkshopLabel||workshopLabels[section]||
      (['workshop-open','workshop-sources','data','data-records','data-collections','data-record'].includes(route)?window.forgeRecordWorkshopLabel:'')||'';
    if(route==='workshops')return currentWorkshop?`Finding sources for ${currentWorkshop} workshop`:'Listing game workshops';
    if(route==='workshop-sections')return currentWorkshop?`Opening ${currentWorkshop} workshop`:'Loading workshop navigation';
    if(route==='native-workflows')return currentWorkshop?`Loading tools for ${currentWorkshop} workshop`:'Listing available workshop tools';
    if(route==='workshop-open'&&family){
      const selected=lastPart(body.selection?.path||'');
      return `Opening ${currentWorkshop?currentWorkshop+' · ':''}${selected||family+' JSFB'}`;
    }
    if(route==='props-source'&&name)return `Loading prop placements from ${name}`;
    if(route==='create-move-catalog'){
      const phase=(url.searchParams.get('phase')||'all').replace(/[^\w-]/g,'').slice(0,30);
      return phase==='all'?'Listing available Create-a-Move parts':`Finding ${phase} animation parts for Create-a-Move`;
    }
    if(route==='workshop-sources'&&family)return `Finding ${currentWorkshop?currentWorkshop+' · ':''}${family} JSFB sources`;
    if(route==='data'&&currentWorkshop)return `Opening ${currentWorkshop} editor`;
    if(route==='data-collections'&&currentWorkshop)return `Listing ${currentWorkshop} data collections`;
    if(route==='data-records'&&currentWorkshop)return `Loading ${currentWorkshop} records`;
    if(route==='data-record'&&currentWorkshop)return `Loading ${currentWorkshop} selected record`;
    if(route==='data-families'&&name)return `Identifying ${name} JSFB schema`;
    if(route==='data-open'&&name)return `Opening JSFB: ${name}`;
    if(route==='open-adef'&&name)return `Opening animation definitions: ${name}`;
    if(route==='asset-detail'&&name)return `Inspecting ${name}`;
    if(route==='asset-download'&&name)return `Extracting ${name}`;
    if(route==='cak-catalog'&&name)return `Reading archive ${name}`;
    if(route==='motion-source'&&url.searchParams.has('reference'))return 'Loading requested clip: '+String(url.searchParams.get('reference')||'').slice(0,55);
    if(route==='clip-bones-upload'&&name)return `Decoding clip skeleton: ${name}`;
    if(route==='skeleton-rig'&&name)return `Loading skeleton ${name}`;
    if(route==='create-move-native')return `Opening move part #${url.searchParams.get('index')||'selected'}`;
    if(route==='animation-detail')return 'Loading selected animation definition and events';
    if(exact[route])return exact[route];
    if(/^(universe-)/.test(route))return `Updating Universe Mode (${route.slice(9).replace(/-/g,' ')})`;
    if(/^(props-)/.test(route))return 'Loading 3D Props workshop ('+route.slice(6).replace(/-/g,' ')+')';
    if(/^(data-|database-)/.test(route))return 'Working on '+route.replace(/-/g,' ')+' records';
    if(/(export|download|extract|bake|package)/.test(route))return `Preparing ${route.replace(/-/g,' ')} output`;
    if(/(scan|catalog|index)/.test(route))return `Reading ${route.replace(/-/g,' ')} entries`;
    if(/(open|source|upload)/.test(route))return `Opening ${route.replace(/-/g,' ')} source`;
    if(/(stage|edit|undo|redo|save)/.test(route))return `Saving ${route.replace(/-/g,' ')} edits`;
    return route?`Processing ${route.replace(/-/g,' ')}`:'Loading Forge workspace';
  }
  window.fetch=async function(input,options){
    const url=new URL(typeof input==='string'||input instanceof URL?input:input.url,location.href);
    // Background status probes must not make an idle UI flash as busy.
    const quiet=options?.forgeBackground===true||/\/api\/(activity-status|clip-access)$/.test(url.pathname);
    const label=quiet?'':labelFor(input,options),end=quiet?()=>{}:begin(label);
    // Strip the UI-only option before forwarding RequestInit to native fetch.
    const nativeOptions=options?.forgeBackground===true?(()=>{const {forgeBackground,...rest}=options;return rest;})():options;
    try{
      const response=await originalFetch(input,nativeOptions);
      for(const method of ['json','blob','arrayBuffer','text','formData']){
        const read=response[method].bind(response);
        response[method]=async(...args)=>{const finished=quiet?()=>{}:begin(label);try{return await read(...args);}finally{finished();}};
      }
      return response;
    }finally{end();}
  };
  for(const method of ['text','arrayBuffer']){
    const read=Blob.prototype[method];if(!read)continue;
    Blob.prototype[method]=async function(...args){const name=this.name?String(this.name).slice(0,64):'';const end=begin(name?'Reading '+name:'Reading selected file');try{return await read.apply(this,args);}finally{end();}};
  }
  if(!embedded){
    window.addEventListener('message',event=>{
      if(event.origin!==location.origin||event.data?.forge!==true||event.data.type!=='activity')return;
      const frame=[...document.querySelectorAll('iframe')].find(f=>f.contentWindow===event.source);
      if(frame)set('frame-'+frame.id+'-'+event.data.key,event.data.label,event.data.done,event.data.total);
    });
    new MutationObserver(()=>{
      const hidden=document.querySelector('#modal')?.hidden;
      for(const key of [...jobs.keys()]){
        if(key.startsWith('frame-')&&(hidden||![...document.querySelectorAll('iframe')].some(f=>key.startsWith('frame-'+f.id+'-'))))jobs.delete(key);
        if(hidden&&key==='prop-scene')jobs.delete(key);
      }
      render();
    }).observe(document.documentElement,{childList:true,subtree:true});
    document.addEventListener('DOMContentLoaded',()=>{
      const modal=document.querySelector('#modal');if(modal)new MutationObserver(()=>{
        if(modal.hidden){for(const key of [...jobs.keys()])if(key.startsWith('frame-')||key==='prop-scene')jobs.delete(key);render();}
      }).observe(modal,{attributes:true,attributeFilter:['hidden']});
    },{once:true});
    document.addEventListener('DOMContentLoaded',render,{once:true});
    async function poll(){
      try{
        const response=await originalFetch('api/activity-status');if(!response.ok)throw Error('Status unavailable');
        const data=await response.json();
        for(const [key,job] of Object.entries(data)){
          const busy=['loading','decoding','indexing','scanning','pending','running','waiting'].includes(job.phase);
          const total=job.total??job.archives??job.sources,done=job.completed??job.indexed??job.done;
          let label={startup:'Starting Freedom Forge',animations:'Loading wwe.adefs animation definitions',assets:'Scanning WWE 2K26 game files',archives:'Reading WWE 2K26 CAK directories',motion:'Locating requested animation clip',clip_catalog:'Cataloging native clip file locations',export:'Exporting requested clips',prefetch:'Finding required native workshop sources'}[key]||'Preparing game sources';
          if(key==='bake'){
            const phase=job.phase||'';
            const phases={scanning:'Scanning active profile BakeMe folder',packaging:'Packaging BakeMe files',encoding:'Oodle-compressing BakeMe files',validating:'Validating CAK and Oodle payloads',writing:'Writing CAK into the game mods folder',complete:'BakeMe CAK complete',failed:'BakeMe CAK bake failed'};
            label=phase==='idle'?'':(job.message||phases[phase]||'Baking BakeMe folder');
            if(Number(job.total)>0&&['scanning','packaging','encoding'].includes(phase))label+=`: ${job.done||0}/${job.total} files`;
            if(label&&Number.isFinite(job.progress)&&phase!=='complete')label+=` · ${job.progress}%`;
            if(['complete','failed'].includes(phase)&&Number.isFinite(job.completed_at)&&Date.now()/1000-job.completed_at>4)label='';
          }
          if(key==='prefetch'&&busy){
            const stage=job.stage||'';
            label=stage==='jsfb'?'Locating required CAMMoveData.jsfb':stage==='adef'?'Locating main wwe.adefs':'Finding required game files';
            if(job.current){const name=lastPart(job.current);if(name)label+=' · '+name.slice(0,50);}
          }
          if(key==='animations'&&busy){
            label=job.phase==='decoding'?'Decoding main wwe.adefs':job.phase==='indexing'?'Listing animation definitions from wwe.adefs':label;
          }
          if(key==='archives'&&busy)label='Cataloging CAK archive file locations'+(job.cached?' · '+job.cached+' cached archives':'');
          if(key==='clip_catalog'&&busy)label='Connecting clip locations to animation definitions';
          if(key==='motion'&&job.mode==='checking')label='Checking requested clip location';
          if(busy&&total>0)label+=`: ${Math.floor((done||0)*100/total)}% (${done||0}/${total})`;
          else if(busy&&Number.isFinite(job.progress))label+=`: ${job.progress}%`;
          if(key==='export'&&busy)label+=' · Do not close Forge';
          if(key==='prefetch'&&job.phase==='partial')label=`Core source discovery: ${job.failed} unavailable · Files → CAK archives has details`;
          const bakeVisible=key==='bake'&&Boolean(label);
          set((['assets','archives','clip_catalog'].includes(key)?'catalog-foreground-':'background-')+key,busy||key==='prefetch'&&job.phase==='partial'||bakeVisible?label:null,done,total);
          if(key==='export')window.forgeClipExportBusy=busy;
        }
      }catch(e){/* Preserve active feedback until status can be checked again. */}
      setTimeout(poll,1000);
    }
    poll();
  }
})();
