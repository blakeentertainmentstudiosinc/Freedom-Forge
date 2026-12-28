"""Portable Universe setup drafts and reversible, exact native-file snapshots.

Setup fields are authoring metadata. No unverified save offsets or live-memory
writer is used. Native insertion restores supplied files byte-for-byte and is
blocked when an edited draft no longer matches its captured native snapshot.
"""
import copy,hashlib,io,json,os,re,shutil,tempfile,threading,uuid
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from .workspace import BASE
from .mod_manager import digest,relative
from .mod_loader import require_closed_game

FORMAT='freedom-forge-universe';COLLECTIONS=('shows','roster','divisions','championships','teams','rivalries','calendar')
LIMIT=256*1024*1024
BLOCKED={'.exe','.dll','.dlp','.bat','.cmd','.ps1','.py','.js','.html','.lnk','.sys'}

def hash_json(obj):return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
def setup_hash(doc):return hash_json({k:doc[k] for k in ('settings',*COLLECTIONS)})
def encode(obj):return json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False).encode()
def write(path,raw):
 path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_name(path.name+'.tmp-'+uuid.uuid4().hex[:8]);tmp.write_bytes(raw)
 try:os.replace(tmp,path)
 finally:tmp.unlink(missing_ok=True)
def identifier(value):
 if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',value):raise ValueError('Use a unique ID containing letters, numbers, underscores or hyphens')
 return value

def validate(doc):
 if not isinstance(doc,dict) or set(doc)!= {'format','version','name','description','settings',*COLLECTIONS}:raise ValueError('Invalid Universe setup structure')
 if doc['format']!=FORMAT or type(doc['version']) is not int or doc['version']!=1:raise ValueError('Unsupported Universe setup version')
 if not isinstance(doc['name'],str) or not doc['name'].strip() or len(doc['name'])>160:raise ValueError('Name this Universe setup')
 if not isinstance(doc['description'],str) or len(doc['description'])>10000 or not isinstance(doc['settings'],dict):raise ValueError('Invalid Universe description or settings')
 refs={}
 for collection in COLLECTIONS:
  values=doc[collection]
  if not isinstance(values,list) or len(values)>5000:raise ValueError('Invalid '+collection+' collection')
  seen=set()
  for row in values:
   if not isinstance(row,dict) or 'id' not in row:raise ValueError('Every '+collection+' record needs an ID')
   identity=row['id']
   if collection in ('roster','championships'):
    if type(identity) is not int or not 0<=identity<=65535:raise ValueError(collection+' IDs must be 0–65535')
   else:identifier(identity)
   if identity in seen:raise ValueError('Duplicate '+collection+' ID '+str(identity))
   seen.add(identity)
   if not isinstance(row.get('name',''),str) or len(row.get('name',''))>300:raise ValueError('Invalid record name')
  refs[collection]=seen
 def ref(value,collection):
  if value is None:return
  if (collection in ('roster','championships') and type(value) is not int) or (collection not in ('roster','championships') and not isinstance(value,str)):raise ValueError('Invalid '+collection+' reference')
  if value not in refs[collection]:raise ValueError('Unknown '+collection+' reference: '+str(value))
 def many(row,key,collection):
  values=row.get(key,[])
  if not isinstance(values,list):raise ValueError('Invalid '+key+' list')
  for value in values:
   if (collection in ('roster','championships') and type(value) is not int) or (collection not in ('roster','championships') and not isinstance(value,str)):raise ValueError('Invalid '+key+' reference')
   ref(value,collection)
  if len(values)!=len(set(values)):raise ValueError('Duplicate '+key+' reference')
 for row in doc['shows']:
  if type(row.get('day',0)) is not int or not 0<=row.get('day',0)<=6:raise ValueError('Show day must be 0–6')
 for row in doc['roster']:
  many(row,'show_ids','shows');many(row,'division_ids','divisions');ref(row.get('team_id'),'teams')
 for row in doc['divisions']:
  ref(row.get('show_id'),'shows');ref(row.get('championship_id'),'championships');many(row,'member_ids','roster')
 for row in doc['championships']:
  ref(row.get('show_id'),'shows');many(row,'holder_ids','roster')
 for row in doc['teams']:many(row,'member_ids','roster')
 for row in doc['rivalries']:
  ref(row.get('show_id'),'shows');many(row,'wrestler_ids','roster')
 for row in doc['calendar']:
  ref(row.get('show_id'),'shows')
  if type(row.get('week',1)) is not int or not 1<=row.get('week',1)<=9999 or type(row.get('day',0)) is not int or not 0<=row.get('day',0)<=6:raise ValueError('Calendar week/day is out of range')
  if not isinstance(row.get('matches',[]),list):raise ValueError('Calendar matches must be a list')
  for match in row.get('matches',[]):
   if not isinstance(match,dict):raise ValueError('Invalid match card')
   many(match,'participant_ids','roster')
 raw=encode(doc)
 if len(raw)>8*1024*1024:raise ValueError('Universe setup exceeds 8 MiB')
 return copy.deepcopy(doc)

def empty(name):return dict(format=FORMAT,version=1,name=name,description='',settings={'start_week':1},**{k:[] for k in COLLECTIONS})

def native_path(value):
 p=Path(value).expanduser()
 if not p.is_absolute() or not p.is_file() or p.is_symlink() or p.suffix.lower() in BLOCKED:raise ValueError('Choose an existing regular native save/data file, not a program')
 if p.resolve().is_relative_to(BASE.resolve()):raise ValueError('Choose the native file outside the Forge application folder')
 return p.resolve()

class UniverseStore:
 def __init__(self,directory=None):
  self.directory=Path(directory or BASE/'Universe');self.directory.mkdir(parents=True,exist_ok=True);self.index=self.directory/'index.json';self.lock=threading.RLock()
  self.db=json.loads(self.index.read_text()) if self.index.exists() else {'active':None,'scenarios':{}}
 def save_index(self):write(self.index,encode(self.db))
 def entry(self):
  if not self.db['active']:raise ValueError('Create or import a Universe setup first')
  return self.db['scenarios'][self.db['active']]
 def folder(self):return self.directory/'Scenarios'/self.entry()['folder']
 def document(self):return validate(json.loads((self.folder()/'scenario.json').read_text()))
 def status(self):
  with self.lock:
   e=self.entry() if self.db['active'] else None;doc=self.document() if e else None
   return dict(active=self.db['active'],scenarios=[{'id':k,'name':v['name']} for k,v in self.db['scenarios'].items()],document=doc,counts={k:len(doc[k]) for k in COLLECTIONS} if doc else {},
    snapshots=copy.deepcopy(e.get('snapshots',[])) if e else [],bindings=copy.deepcopy(e.get('bindings',{})) if e else {},folder=str(self.folder()) if e else str(self.directory),
    capabilities={'setup_editing':True,'setup_sharing':True,'exact_native_file_copy':True,'native_save_compiler':False,'live_universe_editor':False},
    note='Setup edits are portable drafts. Native snapshot insertion copies captured files exactly; converting draft fields into a WWE 2K26 save needs a validated save adapter.')
 def create(self,name='My Universe'):
  with self.lock:
   doc=validate(empty(name));identity=uuid.uuid4().hex[:12];slug=re.sub(r'[^A-Za-z0-9_-]+','_',name).strip('_')[:60] or 'Universe'
   e=dict(name=name,folder=slug+'_'+identity,snapshots=[],bindings={});self.db['scenarios'][identity]=e;self.db['active']=identity
   write(self.folder()/'scenario.json',encode(doc));self.save_index();return self.status()
 def select(self,identity):
  if identity not in self.db['scenarios']:raise ValueError('Unknown Universe setup')
  self.db['active']=identity;self.save_index();return self.status()
 def stage(self,doc):
  with self.lock:
   doc=validate(doc);folder=self.folder();original=(folder/'scenario.json').read_bytes()
   if original!=encode(doc):write(folder/'History'/(uuid.uuid4().hex+'.json'),original)
   write(folder/'scenario.json',encode(doc));self.entry()['name']=doc['name'];self.save_index();return self.status()
 def copy(self,name=None):
  with self.lock:
   doc=self.document();source_folder=self.folder();snapshots=copy.deepcopy(self.entry().get('snapshots',[]));original_digest=setup_hash(doc)
   for snap in snapshots:
    if digest(source_folder/'Native'/snap['file'])!=snap['sha256']:raise ValueError('Native snapshot changed')
   doc['name']=name or doc['name']+' copy'
   self.create(doc['name']);self.stage(doc)
   for snap in snapshots:
    source=source_folder/'Native'/snap['file']
    if digest(source)!=snap['sha256']:raise ValueError('Native snapshot changed')
    if snap['setup_digest']==original_digest:snap['setup_digest']=setup_hash(doc)
    write(self.folder()/'Native'/snap['file'],source.read_bytes())
   self.entry()['snapshots']=snapshots;self.entry()['bindings']={};self.save_index();return self.status()
 def build(self,manager):
  path=Path(manager.db.get('game_path',''))/'WWE2K26_x64.exe'
  if not path.is_file():raise ValueError('Connect your WWE 2K26 game folder before capturing or inserting native files')
  sig=[str(path.resolve()),path.stat().st_size,path.stat().st_mtime_ns]
  cached=getattr(self,'_build_cache',None)
  if not cached or cached[0]!=sig:self._build_cache=(sig,digest(path))
  return self._build_cache[1]
 def attach(self,path,label,manager):
  with self.lock:
   p=native_path(path)
   if not 0<p.stat().st_size<=LIMIT:raise ValueError('Use a native file of 1–256 MiB')
   if sum(s['bytes'] for s in self.entry()['snapshots'])+p.stat().st_size>512*1024*1024:raise ValueError('Native files for one setup exceed 512 MiB')
   raw=p.read_bytes();identity=uuid.uuid4().hex[:12];filename=identity+'.bin'
   snap=dict(id=identity,label=(label or p.name)[:160],filename=p.name,file=filename,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),game_build=self.build(manager),setup_digest=setup_hash(self.document()))
   write(self.folder()/'Native'/filename,raw);self.entry()['snapshots'].append(snap);self.entry()['bindings'][identity]={'path':str(p),'expected_hash':digest(p)};self.save_index();return self.status()
 def bind(self,identity,path):
  if identity not in {s['id'] for s in self.entry()['snapshots']}:raise ValueError('Unknown native snapshot')
  p=native_path(path);self.entry()['bindings'][identity]={'path':str(p),'expected_hash':digest(p)};self.save_index();return self.status()
 def remove_snapshot(self,identity):
  with self.lock:
   snap=next((s for s in self.entry()['snapshots'] if s['id']==identity),None)
   if not snap:raise ValueError('Unknown native snapshot')
   self.entry()['snapshots']=[s for s in self.entry()['snapshots'] if s['id']!=identity];self.entry()['bindings'].pop(identity,None);self.save_index()
   return self.status()
 def export(self,include_native=False):
  with self.lock:
   doc=self.document();out=io.BytesIO();manifest=dict(format=FORMAT+'-package',version=1,native=[])
   with ZipFile(out,'w',ZIP_DEFLATED) as z:
    z.writestr('scenario.json',encode(doc))
    if include_native:
     for snap in self.entry()['snapshots']:
      p=self.folder()/'Native'/snap['file']
      if digest(p)!=snap['sha256']:raise ValueError('Native snapshot content changed')
      if snap['setup_digest']!=setup_hash(doc):raise ValueError('Draft fields changed after this snapshot. Export draft only, or capture current native files after applying the setup in game.')
      z.write(p,'native/'+snap['file']);manifest['native'].append(snap)
    z.writestr('manifest.json',encode(manifest))
   return out.getvalue()
 def import_package(self,raw):
  if len(raw)>512*1024*1024:raise ValueError('Universe import exceeds 512 MiB')
  with self.lock:
   if raw.lstrip().startswith(b'{'):
    doc=validate(json.loads(raw));native=[];payloads={}
   else:
    with ZipFile(io.BytesIO(raw)) as z:
     members=z.infolist();seen=set()
     if len(members)>200 or sum(x.file_size for x in members)>512*1024*1024:raise ValueError('Universe package exceeds limits')
     for member in members:
      name=relative(member.filename)
      if name.casefold() in seen or member.is_dir() or (member.external_attr>>16)&0o170000==0o120000:raise ValueError('Unsafe or duplicate Universe package member')
      seen.add(name.casefold())
     if z.getinfo('scenario.json').file_size>8*1024*1024 or z.getinfo('manifest.json').file_size>1024*1024:raise ValueError('Universe metadata exceeds limits')
     doc=validate(json.loads(z.read('scenario.json')));manifest=json.loads(z.read('manifest.json'))
     if manifest.get('format')!=FORMAT+'-package' or manifest.get('version')!=1 or not isinstance(manifest.get('native'),list):raise ValueError('Not a Forge Universe package')
     native=manifest['native'];payloads={};identities=set();filenames=set()
     for snap in native:
      if not isinstance(snap,dict) or set(snap)!= {'id','label','filename','file','bytes','sha256','game_build','setup_digest'}:raise ValueError('Invalid native snapshot metadata')
      if not isinstance(snap['label'],str) or not isinstance(snap['filename'],str) or len(snap['label'])>160 or len(snap['filename'])>300 or type(snap['bytes']) is not int:raise ValueError('Invalid snapshot description')
      identity=identifier(snap['id']);filename=relative(snap['file'])
      if '/' in filename or not filename.endswith('.bin') or identity in identities or filename in filenames:raise ValueError('Invalid native snapshot identity')
      identities.add(identity);filenames.add(filename)
      for key in ('sha256','game_build','setup_digest'):
       if not isinstance(snap[key],str) or not re.fullmatch('[0-9a-f]{64}',snap[key]):raise ValueError('Invalid snapshot fingerprint')
      if snap['setup_digest']!=setup_hash(doc):raise ValueError('Native snapshot does not match this setup draft')
      name='native/'+filename
      if not 0<z.getinfo(name).file_size<=LIMIT:raise ValueError('Native snapshot exceeds limits')
      payload=z.read(name)
      if len(payload)!=snap['bytes'] or hashlib.sha256(payload).hexdigest()!=snap['sha256']:raise ValueError('Native snapshot failed verification')
      payloads[filename]=payload
     if seen!={'scenario.json','manifest.json',*('native/'+n for n in filenames)}:raise ValueError('Unexpected Universe package content')
   self.create(doc['name']);self.stage(doc)
   for filename,payload in payloads.items():write(self.folder()/'Native'/filename,payload)
   self.entry()['snapshots']=native;self.entry()['bindings']={};self.save_index();return self.status()
 def plan(self,manager):
  with self.lock:
   doc=self.document();actions=[];blocked=[];snapshots=self.entry()['snapshots']
   if not snapshots:blocked.append('This setup has no native files. Draft fields cannot yet be compiled into a game save.')
   build=self.build(manager) if snapshots else None;paths=set()
   for snap in snapshots:
    reason=[];binding=self.entry()['bindings'].get(snap['id']);path=binding.get('path') if binding else None
    if snap['setup_digest']!=setup_hash(doc):reason.append('Setup fields were edited after capture; native save compilation is unavailable')
    if snap['game_build']!=build:reason.append('The native file was captured for a different game executable')
    if digest(self.folder()/'Native'/snap['file'])!=snap['sha256']:reason.append('Snapshot bytes changed')
    if not binding:reason.append('Choose an existing local destination file')
    else:
     try:
      p=native_path(path)
      if str(p).casefold() in paths:reason.append('Two snapshots target the same file')
      paths.add(str(p).casefold())
      if digest(p)!=binding['expected_hash']:reason.append('Destination changed since it was selected; select it again')
     except (ValueError,OSError) as e:reason.append(str(e))
    actions.append(dict(id=snap['id'],label=snap['label'],path=path,bytes=snap['bytes'],blocked=reason))
    blocked.extend(reason)
   return dict(actions=actions,blocked=blocked,scope='Exact native-file replacement',note='This copies the selected native files, including all data they contain. Native setup compilation and cross-account save compatibility are unverified.')
 def insert(self,manager):
  require_closed_game()
  with self.lock:
   plan=self.plan(manager)
   if plan['blocked']:raise ValueError('Insertion blocked: '+plan['blocked'][0])
   folder=self.folder();backup=folder/'Backups'/uuid.uuid4().hex;backup.mkdir(parents=True);journal=[];changed=[]
   old_bindings=copy.deepcopy(self.entry()['bindings']);old_backup=self.entry().get('last_backup')
   try:
    for action,snap in zip(plan['actions'],self.entry()['snapshots']):
     path=native_path(action['path']);original=path.read_bytes();saved=backup/(snap['id']+'.bin');write(saved,original)
     journal.append(dict(id=snap['id'],path=str(path),backup=saved.name,original_hash=hashlib.sha256(original).hexdigest(),installed_hash=snap['sha256']))
    write(backup/'journal.json',encode(journal))
    for item,snap in zip(journal,self.entry()['snapshots']):
     path=Path(item['path'])
     if digest(path)!=item['original_hash']:raise ValueError('A destination changed during insertion')
     changed.append(item);write(path,(folder/'Native'/snap['file']).read_bytes())
     if digest(path)!=item['installed_hash']:raise ValueError('Inserted native file failed verification')
    for item in journal:self.entry()['bindings'][item['id']]['expected_hash']=item['installed_hash']
    self.entry()['last_backup']=str(backup);self.save_index()
   except Exception:
    for item in reversed(changed):write(Path(item['path']),(backup/item['backup']).read_bytes())
    self.entry()['bindings']=old_bindings
    if old_backup:self.entry()['last_backup']=old_backup
    else:self.entry().pop('last_backup',None)
    raise
   return dict(files=len(journal),backup=str(backup),note='Native files inserted. These are exact snapshot copies; launch the game to check compatibility.')
 def restore(self):
  require_closed_game()
  with self.lock:
   backup=Path(self.entry().get('last_backup',''))
   if not backup.is_relative_to(self.folder()/'Backups') or not (backup/'journal.json').is_file():raise ValueError('No native insertion backup exists for this setup')
   journal=json.loads((backup/'journal.json').read_text())
   for item in journal:
    p=native_path(item['path'])
    if digest(p)!=item['installed_hash'] or digest(backup/item['backup'])!=item['original_hash']:raise ValueError('Native files or backups changed; restore paused')
   changed=[]
   try:
    for item in journal:
     changed.append(item);write(Path(item['path']),(backup/item['backup']).read_bytes())
    for item in journal:self.entry()['bindings'][item['id']]['expected_hash']=item['original_hash']
    self.entry().pop('last_backup',None);self.save_index()
   except Exception:
    for item in reversed(changed):
     snap=next(s for s in self.entry()['snapshots'] if s['id']==item['id']);write(Path(item['path']),(self.folder()/'Native'/snap['file']).read_bytes())
    raise
   return self.status()
