"""Shared, read-only names from installed localization and typed identity tables."""
import hashlib
import json
import threading
import time
from pathlib import Path
from .sdb_tdb import parse

REFERENCE_SDB = Path(__file__).resolve().parent.parent / "NameSources" / "ENG.sdb"
# The game's text database read out of the running game by the script
# extender's text_db tool (id<TAB>text, \\ \t \n escaped). The on-disk SDB is
# encrypted, so this is where most names come from.
REFERENCE_TEXT_DB = Path(__file__).resolve().parent.parent / "NameSources" / "text_db.tsv"
_TEXT_DB_CACHE={'key':None,'names':{}}
def read_text_db(path):
 st=path.stat();cache_key=(str(path),st.st_size,st.st_mtime_ns)
 if _TEXT_DB_CACHE['key']==cache_key:return _TEXT_DB_CACHE['names']
 names={}
 unescape={'\\':'\\','t':'\t','n':'\n'}
 with open(path,encoding='utf-8',errors='replace') as f:
  next(f,None)
  for line in f:
   ident,sep,text=line.rstrip('\n').partition('\t')
   if not sep or not ident.isdigit():continue
   if '\\' in text:
    out=[];i=0
    while i<len(text):
     c=text[i]
     if c=='\\' and i+1<len(text) and text[i+1] in unescape:out.append(unescape[text[i+1]]);i+=2
     else:out.append(c);i+=1
    text=''.join(out)
   text=text.strip()
   if text:names.setdefault(int(ident),text)
 _TEXT_DB_CACHE['key']=cache_key;_TEXT_DB_CACHE['names']=names
 return names

STRING_FIELDS={'rostername1','rostername2','matchname','matchname2','matchname3','victoryname','namewithwordchampionship','championshipname','nameentrance','namewithwordchampion','sdbid1','sdbid2','sdbid','sdbname','sdb','rulename','weaponname','name','uncname6','citysdbid','countrysdbid','statesdbid','descriptionsdb','perkstextsdb','matchtypesdb','namehash','namestring','namesdb','namesdbid','stringid','stringid2','cutscenenamesdbid','entrancenamesdb','gfxmenustring'}
IDENTITIES={'ArenaData':('arena','arena_id'),'RefereeSelect':('referee','idx'),'Move25':('belt','belt_id'),'GMModeBeltsData':('belt','belt_id'),'CharProfileTable':('wrestler','wrestler_id'),'TeamsTable':('team','team_id')}
REFS={'arenaid':'arena','arenaid2':'arena','refereeid':'referee','refidx':'referee','beltid':'belt','championshipid':'belt','wrestlerid':'wrestler','wrestleridmale':'wrestler','wrestleridfemale':'wrestler','superstarid':'wrestler','characterid':'wrestler','teamid':'team'}
def key(s):return str(s).lower().replace('_','').replace(' ','')
def walk(value):
 if isinstance(value,dict):
  yield value
  for child in value.values():yield from walk(child)
 elif isinstance(value,list):
  for child in value:yield from walk(child)
def string_name(row,strings):
 if not isinstance(row,dict):return None
 preferred=('rostername1','namewithwordchampionship','championshipname','namehash','namestring','namesdb','namesdbid','name','sdbname','sdbid1','entrancenamesdb','cutscenenamesdbid','rulename','weaponname','stringid','gfxmenustring','sdbid','sdb')
 normalized={key(k):v for k,v in row.items()}
 for field in preferred:
  value=normalized.get(field)
  if type(value) is int and value in strings:return strings[value]
 for child in row.values():
  if isinstance(child,dict):
   name=string_name(child,strings)
   if name:return name
 return None

def name_reference(row):
 if not isinstance(row,dict):return None
 for field,value in row.items():
  if key(field) in STRING_FIELDS and type(value) is int and key(field) not in ('descriptionsdb','perkstextsdb','citysdbid','countrysdbid','statesdbid'):
   return {'field':field,'id':value}
 for child in row.values():
  if isinstance(child,dict):
   found=name_reference(child)
   if found:return found
 return None

class DisplayNames:
 def __init__(self,assets):
  self.assets=assets;self.lock=threading.RLock();self.strings={};self.entities={};self.signature=None;self.loading=False;self.errors=[];self.sources=0;self.overrides={};self.next_refresh=0;self.indexed_workspaces={};self.sdb_candidates=0;self.sdb_loaded=0;self.live_strings=0;self.decoded_sdb_cache={};self.reference_names=None;self.reference_key=None;self.reference_count=0;self.reference_path='';self.next_failed_retry=0
 def status(self):
  with self.lock:return dict(loading=self.loading,strings=len(self.strings),entities=len(self.entities),sources=self.sources,sdb_candidates=self.sdb_candidates,sdb_loaded=self.sdb_loaded,live_strings=self.live_strings,reference_strings=self.reference_count,reference_path=self.reference_path,errors=list(self.errors))
 def refresh(self):
  with self.lock:
   if self.loading or time.monotonic()<self.next_refresh:return
   self.loading=True;self.next_refresh=time.monotonic()+15
  threading.Thread(target=self._refresh,daemon=True).start()
 def _refresh(self):
  try:
   from . import workshops
   from .game_data import SCHEMAS,GameDataWorkspace
   from .move_creator import deployment_rank
   root=self.assets.manager.db['game_path'];active=self.assets.manager.db.get('active')
   if not root:
    with self.lock:self.strings={};self.entities={};self.signature=None
    return
   rows=[];offset=0
   while True:
    page=self.assets.catalog.search('.sdb',offset,limit=500)
    rows.extend(r for r in page['rows'] if r['path'].lower().endswith('.sdb') and r['extractable'])
    offset+=len(page['rows'])
    if offset>=page['total']:break
   sources=workshops.game_sources(self.assets)['rows']
   families=set(IDENTITIES)
   typed=[r for r in sources if set(r['families']) & families]
   def rank(r):
    path=r['path'].lower();english=Path(path).stem.startswith('eng') or any(x in path for x in ('english','en_us','en-us','/en/'))
    return (deployment_rank(self.assets.manager,r.get('archive','')),r['source']!='loose',not english,path,r.get('archive',''))
   rows.sort(key=rank);typed.sort(key=rank)
   # Optional user-provided read-only reference. This is never baked into WWE,
   # and never replaces newer strings successfully decoded from the live game.
   reference=REFERENCE_SDB
   try:
    refstat=reference.stat();refstamp=(refstat.st_size,refstat.st_mtime_ns)
   except OSError:refstamp=None
   try:
    textstat=REFERENCE_TEXT_DB.stat();textstamp=(textstat.st_size,textstat.st_mtime_ns)
   except OSError:textstamp=None
   descriptors=[('NameSources/ENG.sdb',None,None,refstamp),('NameSources/text_db.tsv',None,None,textstamp)]
   for r in rows+typed:
    source=Path(root)/(r.get('archive') or r['path'])
    try:st=source.stat();stamp=(st.st_size,st.st_mtime_ns)
    except OSError:stamp=None
    descriptors.append((r['path'],r.get('archive'),r.get('id'),stamp))
   sig=hashlib.sha256(json.dumps((root,(self.assets.manager.db.get('active'),self.assets.manager.db.get('deployment'),self.assets.manager.db.get('profiles')),descriptors),sort_keys=True).encode()).hexdigest()
   if sig==self.signature and (not self.errors or time.monotonic()<self.next_failed_retry):return
   strings={};entities={};errors=[];count=0;sdb_loaded=0
   with self.lock:self.sdb_candidates=len(rows)
   def read(r):return self.assets.read(r['path'])[0] if r['source']=='loose' else self.assets.cak_download_entry(r['archive'],r['id'])[0]
   # Load one locale, favour English when its path identifies it. UPDATE SDBs
   # and active deployments precede base files; conflicting keys never overwrite.
   locales=('french','german','italian','spanish','japanese','korean','chinese','/fr/','/de/','/it/','/es/','/ja/')
   # The game's SDBs are encrypted on disk; the decoded text table replaces
   # them, so they are only tried when it is missing.
   for r in (rows if textstamp is None else []):
    if Path(r['path']).stem.upper().split('_')[0] in ('ARA','FRA','GER','ITA','SPA','JPN','KOR','CHN') or any(x in r['path'].lower() for x in locales):continue
    try:
     cache_key=(root,r['path'],r.get('archive'),r.get('id'),next((d[3] for d in descriptors if d[0]==r['path'] and d[1]==r.get('archive') and d[2]==r.get('id')),None))
     parsed=self.decoded_sdb_cache.get(cache_key)
     if parsed is None:
      parsed=parse(read(r),'sdb')
      if any(e.get('text') for e in parsed['entries']):self.decoded_sdb_cache[cache_key]=parsed
     count+=1;sdb_loaded+=1
     undecoded=sum(bool(e.get('decode_error')) for e in parsed['entries'])
     if undecoded:errors.append(r['path']+': '+str(undecoded)+' strings could not be decoded')
     for e in parsed['entries']:
      text=e.get('text','').strip()
      if text and not any(ord(c)<32 and c not in '\n\t' for c in text):strings.setdefault(e['guid'],text)
    except (ValueError,OSError,UnicodeError) as e:errors.append(r['path']+': '+str(e))
   live_strings=len(strings)
   reference_count=0;reference_path=''
   if refstamp is not None:
    try:
     refkey=(str(reference),refstamp)
     if self.reference_key!=refkey:
      from .reference_name_cache import read_names
      cache_dir=getattr(self.assets.manager,'directory',reference.parent)
      values=read_names(reference,cache_dir,parse)
      self.reference_names=values;self.reference_key=refkey
     for guid,name in (self.reference_names or {}).items():strings.setdefault(guid,name)
     reference_count=len(self.reference_names or {});reference_path='NameSources/ENG.sdb'
    except (ValueError,OSError,UnicodeError) as e:
     errors.append('Reference name database invalid: '+str(e))
   text_db_count=0
   if textstamp is not None:
    try:
     text_names=read_text_db(REFERENCE_TEXT_DB)
     for guid,name in text_names.items():strings.setdefault(guid,name)
     text_db_count=len(text_names)
     reference_count+=text_db_count;reference_path=(reference_path+', ' if reference_path else '')+'NameSources/text_db.tsv'
    except (ValueError,OSError,UnicodeError) as e:
     errors.append('Text table invalid: '+str(e))
   if not text_db_count:
    if not rows:errors.append('English SDB has not been found in the CAK catalog yet')
    elif not live_strings and not errors:errors.append('SDB files were found but no readable game names were decoded')
    if reference_count and not live_strings:
     errors.insert(0,'Using supplied CakeView reference names; live game SDB extraction is still not decoded.')
   with self.lock:strings.update(self.overrides.get((root,self.assets.manager.db.get('active')),{}))
   seen=set()
   for r in typed if strings else []:
    for family in r['families']:
     if family not in families or family in seen:continue
     try:
      workspace=GameDataWorkspace(read(r),Path(r['path']).name,family);count+=1
      identity=IDENTITIES.get(family)
      indexed=0
      if identity:
       kind,field=identity
       for obj in walk(workspace.root):
        name=string_name(obj,strings);value=obj.get(field)
        if name and type(value) is int:
         entities.setdefault((kind,value),name);indexed+=1
      # An earlier, higher-priority source may parse successfully without
      # providing *any* names. Don't let it suppress a later valid roster.
      if indexed:seen.add(family)
     except (ValueError,OSError,UnicodeError) as e:errors.append(r['path']+': '+str(e))
   if root!=self.assets.manager.db['game_path'] or active!=self.assets.manager.db.get('active'):return
   with self.lock:self.strings=strings;self.entities=entities;self.signature=sig;self.errors=errors[:20];self.sources=count;self.sdb_loaded=sdb_loaded;self.live_strings=live_strings;self.reference_count=reference_count;self.reference_path=reference_path;self.next_failed_retry=time.monotonic()+90 if errors else 0
  except (ValueError,OSError,KeyError) as e:
   with self.lock:self.errors=[str(e)]
  finally:
   with self.lock:self.loading=False
 def set_database(self,database):
  if database is None or database.kind!='sdb':return
  context=(self.assets.manager.db['game_path'],self.assets.manager.db.get('active'))
  values={e['guid']:e['name'] for e in database.decoded_names() if e['name']}
  with self.lock:self.overrides[context]=values;self.strings.update(values);self.signature=None;self.next_refresh=0
 def ingest_workspace(self,workspace):
  if workspace is None:return
  identity=IDENTITIES.get(workspace.family)
  if not identity:return
  kind,field=identity
  with self.lock:
   if not self.strings:return
   stamp=(id(workspace.root),id(self.strings))
   if self.indexed_workspaces.get(workspace.family)==stamp:return
   self.indexed_workspaces[workspace.family]=stamp
   for obj in walk(workspace.root):
    value=obj.get(field);name=string_name(obj,self.strings)
    if type(value) is int and name:self.entities[(kind,value)]=name
 def resolve(self,field,value):
  if type(value) is not int:return None
  with self.lock:
   k=key(field)
   if k in STRING_FIELDS:return self.strings.get(value)
   return self.entities.get((REFS.get(k),value))
 def identity(self,row):
  with self.lock:return string_name(row,self.strings)
 def describe(self,value):
  """Read-only annotations for nested rows; never mutate native project data."""
  result=[]
  def visit(obj,path):
   if isinstance(obj,dict):
    for field,v in obj.items():
     name=self.resolve(field,v)
     if name:result.append({'path':path+[field],'id':v,'name':name})
     visit(v,path+[field])
   elif isinstance(obj,list):
    for i,v in enumerate(obj):visit(v,path+[i])
  visit(value,[]);return result
