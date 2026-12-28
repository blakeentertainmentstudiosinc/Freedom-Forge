"""Source-backed move context catalog and synchronized splice-stage timing."""
import re
from collections import Counter
from .workspace import CATEGORIES
from .bxml import fnv1a64
from .animation_actors import actor_key

ROLES=('attacker','defender','partner','opponent2')
PHASES=('setup','reach','hold','transition','action','recovery','pin')
CONTEXTS=[
 ('standing','Standing',r'front|rear|standing|stand|collar|headlock|waistlock'),
 ('ground-face-up','Grounded · face up',r'face up|supine'),('ground-face-down','Grounded · face down',r'face down|prone'),
 ('grounded','Grounded',r'ground|grounded'),('kneeling','Kneeling',r'kneel'),('seated','Seated',r'seat|sitting'),
 ('corner-front','Corner · front',r'corner.*front'),('corner-rear','Corner · rear',r'corner.*rear'),
 ('corner-seated','Corner · seated',r'corner.*seat'),('tree-of-woe','Tree of woe',r'tree of woe'),
 ('corner-top','Corner · top rope',r'corner.*top rope|superplex'),('ropes','Against / between ropes',r'rope.*lean|middle rope|rope.*hang'),
 ('apron','Apron',r'apron'),('running','Running / rebound',r'running|rebound|pullback'),('irish-whip','Irish whip',r'irish whip|whip to'),
 ('carry-powerbomb','Carry · powerbomb',r'carry.*powerbomb|powerbomb.*carry'),('carry-firemans','Carry · fireman',r'carry.*fireman|fireman.*carry'),
 ('carry-shoulder','Carry · shoulder',r'carry.*shoulder|shoulder.*carry'),('carry-cradle','Carry · cradle',r'carry.*cradle|cradle.*carry'),
 ('foot-catch','Foot catch',r'foot catch'),('collar-elbow','Collar and elbow',r'collar.?(&|and)?.?elbow'),
 ('waistlock','Waistlock',r'waist.?lock'),('headlock','Headlock / front facelock',r'headlock|head lock|facelock|front head'),
 ('wrist-arm','Wrist / arm hold',r'wrist|arm wrench|arm hold'),('drag','Drag hold',r'\bdrag\b'),('chain','Chain wrestling',r'chain wrestling'),
 ('submission','Submission',r'submission'),('pin','Pin / pin combo',r'\bpin\b|pinfall'),
 ('diving','Diving · top / middle rope',r'diving|dive|top rope'),('springboard','Springboard',r'springboard'),
 ('ringside','Ringside',r'ringside|outside ring'),('ledge','Ledge / HIAC',r'ledge|hiac|hell in a cell'),
 ('barricade','Barricade',r'barricade'),('equipment','Equipment box / vehicle',r'equipment|sedan|car hood'),
 ('table','Table / announcer table',r'table'),('ladder','Ladder',r'ladder'),('tag','Tag / multi-wrestler',r'tag team|mixed tag|1v2|double team'),
 ('comeback','Comeback / payback',r'comeback|payback'),('recovery','Recovery / movement',r'recovery|recover|movement|enter ring|exit ring'),
 ('taunt','Taunt / warmup',r'taunt|warmup'),('other','Other native contexts',r'(?!)')]

def row_tags(workspace,index):
 row=workspace.rows[index];categories=workspace.category_ids(row)
 text=(row.get('name') or '')+' '+' '.join(CATEGORIES[i]['name'] for i in categories)
 # Starting contexts come from explicit source labels and verified CAM slot
 # descriptions. Do not call a ground or corner move 'standing' merely because
 # the category includes the word 'front' / 'rear'. Skeleton pose matching is
 # a separate operation and is never guessed from a name.
 tags=[key for key,_,pattern in CONTEXTS if re.search(pattern,text,re.I)]
 nonstanding={'ground-face-up','ground-face-down','grounded','kneeling','seated',
             'corner-front','corner-rear','corner-seated','tree-of-woe','corner-top',
             'ropes','apron','running','irish-whip','carry-powerbomb','carry-firemans',
             'carry-shoulder','carry-cradle','diving','springboard','ringside','ledge',
             'barricade','equipment','table','ladder','tag'}
 if any(tag in nonstanding for tag in tags):tags=[t for t in tags if t!='standing']
 if not tags and re.search(r'\bfront\b|\brear\b|grapple|strike|light attack|heavy attack',text,re.I):
  tags=['standing']
 return tags or ['other']

def part_kind(row):
 n=(row.get('name') or '').lower().replace('_',' ')
 if 'reach' in n:return 'reach'
 if re.search(r'\b(loop|hold|lock|wrench)\b|headlock|waistlock|carry',n):return 'hold'
 if re.search(r'trans|transition|to drag|lift|pick up|whip to|enter|exit',n):return 'transition'
 if re.search(r'pose|idle|stance|stand|kneel|seat',n):return 'setup'
 if 'recover' in n:return 'recovery'
 if 'pin' in n:return 'pin'
 return 'action'

def catalog(workspace,query='',context='',kind='',category=None,offset=0,limit=100):
 if context and context not in {c[0] for c in CONTEXTS}:raise ValueError('Unknown starting context')
 if kind and kind not in PHASES:raise ValueError('Unknown motion phase')
 if category is not None and not 0<=category<len(CATEGORIES):raise ValueError('Unknown native category')
 key=(workspace.revision,id(workspace.rows))
 cache=getattr(workspace,'_recipe_catalog',None)
 if cache is None or cache[0]!=key:
  rows=[];counts=Counter();kinds=Counter();slots=Counter();identities=Counter(r['id'] for r in workspace.rows)
  for index,row in enumerate(workspace.rows):
   if not row.get('anim_node_hash'):continue
   tags=row_tags(workspace,index);phase=part_kind(row);cats=workspace.category_ids(row)
   counts.update(tags);kinds[phase]+=1;slots.update(cats)
   rows.append(dict(index=index,id=row['id'],name=row.get('name') or 'Unnamed native move',contexts=tags,phase=phase,categories=cats,reach=(row.get('unk32') or {}).get('unk1'),usable_reach=phase=='reach' and type(row['id']) is int and 0<=row['id']<65535 and identities[row['id']]==1))
  cache=(key,rows,counts,kinds,slots);workspace._recipe_catalog=cache
 rows=[r for r in cache[1] if (not context or context in r['contexts']) and (not kind or kind==r['phase']) and (category is None or category in r['categories']) and (not query or query.casefold() in r['name'].casefold() or query==str(r['id']))]
 return dict(rows=rows[max(0,offset):max(0,offset)+min(100,max(1,limit))],total=len(rows),
  contexts=[dict(id=k,title=t,count=cache[2][k]) for k,t,_ in CONTEXTS],phases=[dict(id=k,count=cache[3][k]) for k in PHASES],
  categories=[dict(index=c['index'],title=c['name'],count=cache[4][c['index']]) for c in CATEGORIES])

def native_branch(library,workspace,index,offset=None):
 from .move_creator import template_states
 from .animation_actors import CLIP
 index=workspace.check_index(index);h=workspace.rows[index].get('anim_node_hash')
 matches=[r for r in library.records.values() if fnv1a64(r['name'])==h]
 if len(matches)!=1:raise ValueError('This source has no unique loaded animation definition')
 parent=matches[0]
 candidates=library.preview_states(parent['offset']) if parent['kind']=='group' else [parent]
 branches=[]
 for candidate in candidates:
  record=library.records[candidate['offset']];clip=library.edits.get(record['offset'],{}).get('clip',record.get('clip',{}))
  if clip.get('clip_name'):branches.append(dict(offset=record['offset'],name=record['name'],clip=clip['clip_name']))
 if not branches:raise ValueError('This native source has no standalone motion clip')
 numeric=[b for b in branches if (key:=actor_key(library.records[b['offset']],library.edits)) and key[-1]==0]
 usable=bool(numeric);branches=numeric or branches
 if offset is None:offset=branches[0]['offset']
 if offset not in {r['offset'] for r in branches}:raise ValueError('Choose a branch belonging to this native source')
 record=library.records[offset];key=actor_key(record,library.edits);actors=[]
 if key:
  records=[r for r in library.records.values() if (candidate:=actor_key(r,library.edits)) and candidate[:-1]==key[:-1]]
 else:records=[record]
 for r in records:
  candidate=actor_key(r,library.edits);clip=library.edits.get(r['offset'],{}).get('clip',r.get('clip',{}))
  suffix=CLIP.fullmatch(clip.get('clip_name') or '')
  cast=candidate[-1] if candidate else ord(suffix[2].lower())-ord('a') if suffix and suffix[2].lower() in 'abcd' else 0
  if cast>=len(ROLES):raise ValueError('This branch has more than four supported casts')
  actors.append(dict(role=ROLES[cast],cast=cast,offset=r['offset'],name=r['name'],clip=clip.get('clip_name'),frames=clip.get('framecount'),verified_cast=bool(candidate)))
 if len({a['role'] for a in actors})!=len(actors):raise ValueError('This native branch has ambiguous actor casts')
 actors.sort(key=lambda a:a['cast'])
 return dict(index=index,name=workspace.rows[index].get('name'),contexts=row_tags(workspace,index),branches=branches,actors=actors,category_ids=workspace.category_ids(workspace.rows[index]),reach=(workspace.rows[index].get('unk32') or {}).get('unk1'),gameplay_template_usable=usable)


def segment_length(segment):
 start,end,hold=segment.get('start'),segment.get('end'),segment.get('hold',0)
 if any(type(v) is not int for v in (start,end,hold)) or start<0 or end<start or hold<0 or hold>65535:raise ValueError('Invalid cut / pose length')
 if start!=end and hold not in (0,1):raise ValueError('Hold requires a single-frame pose')
 return max(1,hold) if start==end else end-start+1

def timeline(segments,blend=8):
 if type(blend) is not int or not 0<=blend<=60:raise ValueError('Blend length must be 0–60 frames')
 if not isinstance(segments,list) or not 1<=len(segments)<=128:raise ValueError('Add 1–128 valid segments')
 tracks={}
 for segment in segments:
  if not isinstance(segment,dict):raise ValueError('Invalid segment')
  role=segment.get('track','attacker');phase=segment.get('phase','action')
  if role not in ROLES or phase not in PHASES:raise ValueError('Unknown actor or motion phase')
  prior=tracks.setdefault(role,dict(frames=0,segments=[],action_start=None,action_end=None))
  start=prior['frames']+(blend if prior['segments'] else 0);end=start+segment_length(segment)-1
  if phase=='action':
   if prior['action_start'] is None:prior['action_start']=start
   prior['action_end']=end
  prior['segments'].append(dict(start=start,end=end,phase=phase,source=segment.get('source')));prior['frames']=end+1
 lengths={v['frames'] for v in tracks.values()}
 synchronized=len(lengths)==1
 return dict(tracks=tracks,synchronized=synchronized,roles=list(tracks),frames=max(lengths))

def gameplay_settings(workspace,template,settings):
 """Use exact source categories and verified reach IDs. Labels do not rewrite game hold state machines."""
 if not isinstance(settings,dict) or set(settings)-{'category_source','reach_source','phase_events'}:raise ValueError('Unsupported gameplay option')
 source=settings.get('category_source');reach_source=settings.get('reach_source');out={}
 if 'phase_events' in settings and type(settings['phase_events']) is not bool:raise ValueError('Event timing option must be boolean')
 if source is not None:out['categories_flag']=workspace.rows[workspace.check_index(source)]['categories_flag']
 if reach_source is not None:
  row=workspace.rows[workspace.check_index(reach_source)];identity=row['id']
  if part_kind(row)!='reach' or type(identity) is not int or not 0<=identity<65535 or sum(r['id']==identity for r in workspace.rows)!=1:raise ValueError('Choose a reach with a unique usable move ID; sentinel / duplicate IDs are splice-only sources')
  native=workspace.rows[template].get('unk32')
  if native is None:
   from .workspace import SCHEMA
   native={f['name']:None for f in SCHEMA['Tbl2']}
  out['unk32']=dict(native,unk1=identity)
 return out


def defender_ragdoll_start(timing):
    attacker=timing['tracks'].get('attacker');defender=timing['tracks'].get('defender')
    if not attacker or not defender:return None
    available=defender['frames']
    for segment in attacker['segments']:
        if segment['phase']=='action' and segment['end']>=available:
            # Release on the first unsupported defender frame, including the
            # inter-part tween. Waiting for action_start freezes the last pose.
            return available
    return None
