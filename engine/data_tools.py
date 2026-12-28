"""Verified native data operations, recoverable snapshots and three-way updates."""
import copy
import hashlib
import io
import json
import os
import secrets
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from .game_data import GameDataWorkspace, normalize
from .bxml import fnv1a64

COLLECTIONS={
 'TeamsTable':('team_list','team_id'),
 'CharProfileTable':('roster_list','wrestler_id'),
 'CharPro25':('profiles','roster_id'),
 'CharacterMapping':('charmap_list',None),
 'BDATA25':('movesets','roster_id'),
}
IDENTITIES={('TeamsTable','team_list'):'team_id',('TeamsTable','affiliate_profiles'):'team_id',
 ('TeamsTable','team_members'):'superstar_id',('CharProfileTable','roster_list'):'wrestler_id',
 ('CharProfileTable','attiremenu'):'attire_id',('CharPro25','profiles'):'roster_id',
 ('CharPro25','attire_table'):('roster_id','attire_id'),('CharacterMapping','charmap_list'):('wrestler_id','attire_num'),
 ('BDATA25','movesets'):'roster_id'}
MISSING=object()

def require(w, family=None):
 if w is None:raise ValueError('Open a game-data workshop first')
 if family and w.family!=family:raise ValueError('This action requires '+family)
 return w

def integer(value,low=0,high=65535):
 if type(value) is not int or not low<=value<=high:raise ValueError('ID or index outside the supported range')
 return value

def indexed(rows,index):
 if not isinstance(rows,list) or type(index) is not int or not 0<=index<len(rows):raise ValueError('Choose an existing record')
 return rows[index]

def unique(rows,fields):
 fields=(fields,) if isinstance(fields,str) else fields
 seen=set()
 for row in rows:
  key=tuple(row.get(f) for f in fields)
  if any(v is None for v in key) or key in seen:raise ValueError('Missing or duplicate record identity')
  seen.add(key)

def status(w):
 if w is None:return dict(actions=[])
 actions=[]
 if w.family=='BDATA25':actions.append('table_dives')
 if w.family=='TeamsTable':actions.extend(['team_edit','subteam_clone'])
 if w.family=='CharProfileTable':actions.append('attire_render')
 if w.family in COLLECTIONS:actions.extend(['replace_slot','merge_native','backup'])
 return dict(actions=actions,collection=COLLECTIONS.get(w.family),family=w.family,
             table_dives_slot=227 if w.family=='BDATA25' else None)

def candidate(w, root):
 root=normalize(root,'RootObject',w.schema)
 c=GameDataWorkspace(w.original,w.name,w.family);c.root=root
 c.export() # validate the complete rebuilt file before any persistence or mutation
 return c

def backup(w,directory,before=None,report=None):
 folder=Path(directory);folder.mkdir(parents=True,exist_ok=True)
 name='Freedom_'+w.family+'_'+secrets.token_hex(8)+'.ffbackup.zip'
 raw=w.export();metadata=dict(format='freedom-forge-native-backup-v1',family=w.family,name=w.name,
  baseline_sha256=hashlib.sha256(w.original).hexdigest(),edited_sha256=hashlib.sha256(raw).hexdigest(),report=report or {})
 stream=io.BytesIO()
 with ZipFile(stream,'w',ZIP_DEFLATED) as z:
  z.writestr('manifest.json',json.dumps(metadata,indent=2));z.writestr('baseline.jsfb',w.original);z.writestr('edited.jsfb',raw)
  if before:z.writestr('before.jsfb',before)
 temporary=folder/(name+'.tmp');temporary.write_bytes(stream.getvalue());os.replace(temporary,folder/name)
 return name

def restore(data):
 if len(data)>64*1024*1024:raise ValueError('Backup is too large')
 with ZipFile(io.BytesIO(data)) as z:
  if sum(i.file_size for i in z.infolist())>128*1024*1024:raise ValueError('Backup expands beyond the supported size')
  m=json.loads(z.read('manifest.json'))
  if m.get('format')!='freedom-forge-native-backup-v1' or m['family'] not in COLLECTIONS:raise ValueError('Unsupported native backup')
  baseline=z.read('baseline.jsfb');edited=z.read('edited.jsfb')
  if hashlib.sha256(baseline).hexdigest()!=m['baseline_sha256'] or hashlib.sha256(edited).hexdigest()!=m['edited_sha256']:raise ValueError('Backup integrity check failed')
  w=GameDataWorkspace(baseline,m['name'],m['family']);w.stage(GameDataWorkspace(edited,m['name'],m['family']).status()['text']);w.export()
  return w

def operate(w, body, directory, cam=None):
 require(w);root=copy.deepcopy(w.root);action=body.get('action');report=dict(action=action)
 if action=='backup':return dict(workspace=w.status(),backup=backup(w,directory),report=report)
 if action=='table_dives':
  require(w,'BDATA25')
  matches=[r for r in (cam.rows if cam else []) if (r.get('name') or '').strip().casefold()=='table positioning for diving']
  ids={r.get('id') for r in matches}
  if len(ids)!=1 or None in ids:raise ValueError('Load CAMMoveData containing the named Table Positioning for Diving move')
  move_id=integer(ids.pop(),1,65534);rows=root.get('movesets') or [];unique(rows,'roster_id')
  changes=[]
  for row in rows:
   slots=(row.get('moves') or {}).get('unk_1')
   if not isinstance(slots,list) or len(slots)<=227:raise ValueError('Moveset '+str(row['roster_id'])+' does not have the verified table slot 227')
   old=slots[227].get('move_id')
   if old!=move_id:slots[227]['move_id']=move_id;changes.append(dict(roster_id=row['roster_id'],before=old,after=move_id))
  report.update(changed=len(changes),move_id=move_id,slot=227,rows=changes)
 elif action=='subteam_clone':
  require(w,'TeamsTable');rows=root.get('team_list') or [];unique(rows,'team_id');parent=indexed(rows,body.get('index'))['team_profile']
  if not parent:raise ValueError('This team has no profile')
  target=integer(body.get('new_id'),1);existing={row['team_id'] for row in rows}
  for row in rows:existing.update(s.get('team_id') for s in (row.get('team_profile') or {}).get('affiliate_profiles') or [])
  if target in existing:raise ValueError('That team or sub-team ID already exists')
  children=parent.get('affiliate_profiles') or []
  if body.get('sub_index') is not None:child=copy.deepcopy(indexed(children,body['sub_index']))
  else:child={f['name']:copy.deepcopy(parent.get('unk_6' if f['name']=='unk_5' else f['name'])) for f in w.schema['Affiliate_Team_Profile']}
  child['team_id']=target
  if 'members' in body:child['team_members']=members(body['members'])
  parent['affiliate_profiles']=children+[child];report['created_id']=target
 elif action=='team_edit':
  require(w,'TeamsTable');parent=indexed(root.get('team_list'),body.get('index'))['team_profile']
  profile=parent if body.get('sub_index') is None else indexed(parent.get('affiliate_profiles'),body['sub_index'])
  if 'members' in body:profile['team_members']=members(body['members'])
  if 'entrance_templates' in body:
   ent=profile.get('unk_4')
   if ent is None:raise ValueError('This profile has no entrance template table to edit')
   for size,value in body['entrance_templates'].items():
    key={'2':'two_man_entr_template','3':'three_man_entr_template','4':'four_man_entr_template','5':'five_man_entr_template'}.get(size)
    if not key:raise ValueError('Unknown team size')
    ent[key]=integer(value)
 elif action=='attire_render':
  require(w,'CharProfileTable');profile=indexed(root.get('roster_list'),body.get('index'))['profile']
  attire=indexed(profile.get('attiremenu'),body.get('attire_index'))
  path=body.get('render_path','').replace('\\','/').strip()
  value=fnv1a64(path) if path else body.get('render_hash')
  if value in (None,''):raise ValueError('Provide a render hash or exact game-relative asset path')
  attire['render_hash']=normalize(dict(attire,render_hash=value),'Attires',w.schema)['render_hash'];report['render_hash']=f"{attire['render_hash']:016x}"
 elif action=='replace_slot':
  if w.family not in COLLECTIONS:raise ValueError('This data family does not support replacements')
  key,identity=COLLECTIONS[w.family];rows=root.get(key) or []
  target=indexed(rows,body.get('index'));source=copy.deepcopy(indexed(rows,body.get('source_index')))
  if w.family=='CharacterMapping':
   source['wrestler_id']=target['wrestler_id'];source['attire_num']=target['attire_num']
  else:
   source[identity]=target[identity]
   if w.family=='CharProfileTable' and source.get('profile'):
    source['profile']['wrestler_id']=target[identity];source['profile']['slot_id']=(target.get('profile') or {}).get('slot_id')
   if w.family=='TeamsTable' and source.get('team_profile'):
    if source['team_profile'].get('affiliate_profiles'):raise ValueError('Clone team members and templates separately when a source has sub-teams')
    source['team_profile']['team_id']=target[identity]
   if w.family=='CharPro25':
    for row in source.get('attire_table') or []:row['roster_id']=target[identity]
  rows[body['index']]=source;report['replaced_index']=body['index']
 else:raise ValueError('Unknown native data action')
 c=candidate(w,root);saved=backup(c,directory,before=w.export(),report=report)
 result=w.stage(json.dumps(root));return dict(workspace=result,backup=saved,report=report)

def members(values):
 if not isinstance(values,list) or not 1<=len(values)<=5:raise ValueError('Choose 1–5 team members')
 result=[dict(superstar_id=integer(v['superstar_id'],1),category=integer(v.get('category',0),0,255)) for v in values]
 unique(result,'superstar_id');return result


def validate_identities(root,family):
 def walk(value,key=None):
  if isinstance(value,dict):
   for k,v in value.items():walk(v,k)
  elif isinstance(value,list):
   identity=IDENTITIES.get((family,key))
   if identity:unique(value,identity)
   for v in value:walk(v)
 walk(root)

def merge_native(w, incoming, directory):
 require(w)
 if w.family not in COLLECTIONS:raise ValueError('This data family does not support native updates')
 fresh=GameDataWorkspace(incoming,w.name,w.family);conflicts=[]
 for root in (w.baseline,w.root,fresh.root):validate_identities(root,w.family)
 def merge(base,local,new,path):
  if local==base:return copy.deepcopy(new) if new is not MISSING else MISSING
  if new==base or local==new:return copy.deepcopy(local) if local is not MISSING else MISSING
  if isinstance(base,dict) and isinstance(local,dict) and isinstance(new,dict):
   return {k:merge(base[k],local[k],new[k],path+[k]) for k in base}
  identity=IDENTITIES.get((w.family,next((p for p in reversed(path) if isinstance(p,str)),'')))
  if identity and all(isinstance(x,list) for x in (base,local,new)):
   fields=(identity,) if isinstance(identity,str) else identity
   for rows in (base,local,new):unique(rows,fields)
   maps=[{tuple(r[f] for f in fields):r for r in rows} for rows in (base,local,new)];out=[]
   keys=list(dict.fromkeys(list(maps[2])+list(maps[1])))
   for key in keys:
    row=merge(*(m.get(key,MISSING) for m in maps),path+[str(key)])
    if row is not MISSING:out.append(row)
   return out
  conflicts.append(path);return copy.deepcopy(local) if local is not MISSING else MISSING
 merged=merge(w.baseline,w.root,fresh.root,[]);merged=normalize(merged,'RootObject',w.schema)
 c=candidate(fresh,merged)
 saved=backup(c,directory,before=w.export(),report=dict(action='merge_native',local_conflict_paths=conflicts))
 # Advance baseline and original to incoming vanilla while retaining staged local edits.
 w.original=fresh.original;w.identifier=fresh.identifier;w.baseline=fresh.baseline;w.root=merged;w.undo=[];w.redo=[]
 return dict(workspace=w.status(),backup=saved,report=dict(conflicts=conflicts,local_changes_preserved=True))
