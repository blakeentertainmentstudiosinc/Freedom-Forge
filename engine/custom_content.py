"""Guided native custom-content transactions with reviewed, verified exports.

Source locations come from the installed catalog or explicit imports. Templates
retain native assets/animation links until the user supplies replacements.
"""
import copy
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED, BadZipFile
from engine import records, workshops
from engine.game_data import GameDataWorkspace, normalize
from engine.workspace import Workspace, validate_table
from engine.databases import DatabaseWorkspace
from engine.mod_manager import relative
from engine.bxml import fnv1a64
from engine.cam import build as build_cam, Cam

# Verified native prop fields are mapped to the native file extensions. Never
# infer the runtime format of a prop by its model filename alone.
PROP_ASSET_EXTENSIONS={'mdl':'.mdl','mtls':'.mtls','prop_config':'.jsfb',
                       'ycl':'.ycl','textures':'.tex','havok':'.hkx'}

KINDS={
 'move':dict(title='Moves',family='CAM',path=['data'],identity='id',required=['CAM'],names=[['name']]),
 'character':dict(title='Characters',family='CharProfileTable',path=['roster_list'],identity='wrestler_id',required=['CharProfileTable','CharPro25','CharacterMapping','BDATA25'],names=[['profile',n] for n in ('rostername1','matchname','rostername2','matchname2','matchname3')]),
 'arena':dict(title='Arenas',family='ArenaData',path=['arena_list'],identity='arena_id',required=['ArenaData'],names=[['name_hash']]),
 'titantron':dict(title='Titantrons & graphics',family='Movies',path=['gfx_listing','data'],identity='gfx_id',required=['Movies'],names=[['gfx_menu_string']]),
 'music':dict(title='Music',family='MusicList',path=['music_list'],identity='index_id',required=['MusicList'],names=[['music_name']]),
 'belt':dict(title='Championships',family='Move25',path=['belts'],identity='belt_id',required=['Move25'],names=[['data',n] for n in ('championship_name','name_with_word_championship','name_entrance','name_with_word_champion')]),
 'sign':dict(title='Crowd signs',family='CrowdSigns',path=['signs_list'],identity='sign_id',required=['CrowdSigns'],names=[['path']]),
 'attire':dict(title='Attires & attire items',family='CharProfileTable',path=['roster_list'],identity='wrestler_id',required=['CharProfileTable','CharPro25','CharacterMapping'],names=[['profile','rostername1']]),
 'moveset':dict(title='Moveset import / export',family='BDATA25',path=['movesets'],identity='roster_id',required=['BDATA25'],names=[]),
 'prop':dict(title='Props and native placements',family='PropAssetMap',path=['roster_list'],identity='prop_id',required=['PropAssetMap','PROP25'],names=[['prop_name']]),
 'team':dict(title='Teams & stables',family='TeamsTable',path=['team_list'],identity='team_id',required=['TeamsTable'],names=[['team_profile','unk_2','sdb_id_1'],['team_profile','unk_2','sdb_id_2']]),
}
CHAR_TABLES={'CharProfileTable':('roster_list','wrestler_id'),'CharPro25':('profiles','roster_id'),'CharacterMapping':('charmap_list','wrestler_id'),'BDATA25':('movesets','roster_id')}

def at(root,path):return records.at(root,path)
def put(root,path,value):at(root,path[:-1])[path[-1]]=value

def next_id(used,maximum=65534):
    values={n for n in used if type(n) is int and n>=1};start=max(values,default=0)+1
    if start<=maximum:return start
    for n in range(1,maximum+1):
        if n not in values:return n
    raise ValueError('No unused native ID is available')

def entity_rows(source,kind):
    spec=KINDS[kind];return at(source.root,spec['path']) or []

def walk_dict(value):
    if isinstance(value,dict):
        yield value
        for child in value.values():yield from walk_dict(child)
    elif isinstance(value,list):
        for child in value:yield from walk_dict(child)

class CustomContent:
    def __init__(self):
        self.on_change=None;self.saved_revision=-1;self.save_error='';self.sources={};self.donors={};self.targets={};self.undo=[];self.redo=[];self.revision=0;self.asset_files={};self.discovery={}
    def checkpoint(self):
        if self.on_change:
            try:self.on_change(self)
            except (OSError,ValueError) as exc:self.save_error=str(exc)
    def load(self,family,data,name,target=None):
        if family not in {'CAM','SDB'}|set(workshops.SCHEMAS):raise ValueError('Unsupported content source')
        if family in self.sources and self.dirty(family):raise ValueError('Package or discard the current '+family+' edits before replacing its source')
        w=Workspace(data,name) if family=='CAM' else DatabaseWorkspace(data,name,'sdb') if family=='SDB' else GameDataWorkspace(data,name,family)
        if family not in ('CAM','SDB') and w.schema_extensions:raise ValueError('Custom slots require a fully mapped '+family+' source; its unknown native fields cannot be rebuilt safely')
        path=relative(target or name)
        self.sources[family]=w;self.targets[family]=path;self.undo.clear();self.redo.clear();self.revision+=1
        if self.asset_files or any(self.dirty(f) for f in self.sources):self.checkpoint()
        return self.status()
    def load_donor(self,family,data,name):
        if family not in ('CharProfileTable','CharPro25','CharacterMapping','BDATA25','SDB'):raise ValueError('Choose a compatible character, attire, moveset or string source')
        w=DatabaseWorkspace(data,name,'sdb') if family=='SDB' else GameDataWorkspace(data,name,family)
        if family!='SDB' and w.schema_extensions:raise ValueError('Donor contains unmapped native fields; a version-specific mapping is required')
        self.donors[family]=w;self.revision+=1
        if self.asset_files or any(self.dirty(f) for f in self.sources):self.checkpoint()
        return self.status()
    def dirty(self,family):
        w=self.sources[family]
        return w.entries!=w.baseline if family=='SDB' else w.root!= (w.baseline if family!='CAM' else w.baseline)
    def roots(self):return {f:copy.deepcopy(w.entries if f=='SDB' else w.root) for f,w in self.sources.items()}
    def encode(self,family,root):
        w=self.sources[family]
        if family=='SDB':return w.verified(w.clean(root))
        if family=='CAM':
            for row in root['data']:validate_table(row,'CAMMOVE')
            ids=[r['id'] for r in root['data']]
            if len(ids)!=len(set(ids)):raise ValueError('Duplicate move ID')
            if root==w.baseline:return w.original_bytes
            raw=build_cam(root)
            if Cam(raw).decode()!=root:raise ValueError('Move export verification failed')
            return raw
        candidate=GameDataWorkspace(w.original,w.name,family);candidate.stage(json.dumps(root));return candidate.export()
    def status(self,kind=None,query='',offset=0,donor=False):
        result=dict(draft_saved=self.saved_revision==self.revision,save_error=self.save_error,donors=[dict(family=f,name=w.name) for f,w in self.donors.items()],kinds=[dict(id=k,title=v['title']) for k,v in KINDS.items()],revision=self.revision,undo=len(self.undo),redo=len(self.redo),assets=[dict(path=k,bytes=len(v)) for k,v in self.asset_files.items()],sources=[dict(family=f,name=w.source_name if f=='CAM' else w.name,target=self.targets[f],changed=self.dirty(f)) for f,w in self.sources.items()],discovery=self.discovery)
        if kind:
            if kind not in KINDS:raise ValueError('Unknown content type')
            spec=KINDS[kind];missing=[f for f in spec['required'] if f not in self.sources]
            view_sources=self.donors if donor else self.sources
            rows=entity_rows(view_sources[spec['family']],kind) if spec['family'] in view_sources else []
            labels=[]
            names={r['guid']:r.get('text') for r in view_sources['SDB'].entries} if 'SDB' in view_sources else {}
            for i,row in enumerate(rows):
                label=None
                for p in spec['names']:
                    try:v=at(row,p);label=v if isinstance(v,str) else names.get(v)
                    except ValueError:continue
                    if label:break
                label=label or records.row_identity(row,i)[0];ident=row[spec['identity']]
                if query.casefold() in str(label).casefold() or query in str(ident):labels.append(dict(id=ident,label=label))
            used={r[spec['identity']] for r in entity_rows(self.sources[spec['family']],kind)} if spec['family'] in self.sources else set()
            if kind=='character' and spec['family'] in self.sources:
                used.update((r.get('profile') or {}).get('slot_id') for r in entity_rows(self.sources[spec['family']],kind))
                for f,(key,field) in CHAR_TABLES.items():
                    if f in self.sources:used.update(r[field] for r in self.sources[f].root.get(key) or [])
            result.update(kind=kind,missing=missing,templates=labels[max(0,offset):max(0,offset)+100],total=len(labels),suggested_id=next_id(used),name_ready=kind in ('move','music','sign','moveset') or 'SDB' in self.sources,required=spec['required'],optional=['SDB'] if kind not in ('move','music') else [])
            if kind=='prop':
                placements=(self.sources['PROP25'].root.get('tables') or []) if 'PROP25' in self.sources else []
                result['placements']=[dict(id=r['propsset_id'],label='Placement '+str(r['propsset_id'])) for r in placements]
                result['suggested_placement_id']=next_id({r['propsset_id'] for r in placements},maximum=0xffffffff)
        return result

    def guided_request(self, body):
        """Fill verified template defaults at review time; never guess native links."""
        kind=body.get('kind')
        if kind not in KINDS or kind=='moveset':raise ValueError('Choose a supported creation type')
        status=self.status(kind)
        if status['missing']:raise ValueError('Game data still needed: '+', '.join(status['missing']))
        source=body.get('source_id')
        if type(source) is not int:raise ValueError('Choose an existing template')
        spec=KINDS[kind]
        rows=entity_rows(self.sources[spec['family']],kind)
        if len([r for r in rows if r[spec['identity']]==source])!=1:raise ValueError('Choose an unambiguous template')
        request=dict(kind=kind,action='add',source_id=source,new_id=status['suggested_id'],name=body.get('name',''))
        if kind=='attire':
            attires=self.attire_status(source)
            request['new_id']=attires['suggested_id']
            request['template_attire']=body.get('template_attire')
            if request['new_id'] is None:raise ValueError('This character has no unused attire numbers')
        if kind=='prop':
            request.update(source_placement_id=body.get('source_placement_id'),new_placement_id=status['suggested_placement_id'],
                           asset_paths=body.get('asset_paths') or {},require_attached_assets=bool(body.get('asset_paths')))
        return request

    def guided_status(self,kind,query='',offset=0):
        result=self.status(kind,query,offset)
        if kind not in ('move','music','sign','moveset','prop') and 'SDB' not in self.sources:
            result['missing'].append('SDB')
        return result
    def autoload(self,kind,assets,cam=None,data=None,database=None):
        if kind not in KINDS:raise ValueError('Unknown content type')
        needed=list(KINDS[kind]['required'])
        if kind in ('character','arena'):needed+=['Movies']
        if kind=='character':needed+=['PlayerDefaultRoster','TeamsTable']
        if kind=='move':needed+=['BDATA25']
        if kind in ('character','moveset') and cam is not None and cam.rows:needed+=['CAM']
        report={}
        for family in dict.fromkeys(needed):
            if family in self.sources:report[family]='Already loaded';continue
            if family=='CAM':
                if cam and cam.rows:
                    # CAM source is already verified by startup; preserve staged edits.
                    self.load('CAM',cam.export(),cam.source_name,'MoveData/CAMMoveData.jsfb');report[family]='Loaded current move workspace'
                else:report[family]='Connect a game or import CAMMoveData.jsfb'
                continue
            if data is not None and data.family==family:
                from engine.cak_native import known_paths
                paths=[p for p in known_paths().values() if Path(p).name.casefold()==data.name.casefold()]
                if len(set(paths))==1:
                    self.load(family,data.export(),data.name,paths[0]);report[family]='Loaded current staged record workspace';continue
            found=workshops.game_sources(assets,family)
            rows=found['rows']
            paths={r['path'].casefold() for r in rows}
            if len(paths)!=1:
                report[family]='Choose a source: '+str(len(paths))+' distinct matching paths' if rows else ('Game indexing is still running' if found['pending'] else 'Import a verified native file')
                continue
            # Multiple archives can override the same file. Require selection;
            # choosing an arbitrary CAK could discard another mod's changes.
            if len(rows)!=1:report[family]='Choose the active source from '+str(len(rows))+' matching files';continue
            try:
                row=rows[0];raw,name=workshops.read_game_source(assets,family,row)
                if data is not None and data.family==family:
                    raw=data.export();report[family]='Loaded current staged record workspace'
                else:report[family]='Loaded installed source'
                self.load(family,raw,name,row['path'])
            except (ValueError,OSError) as e:report[family]=str(e)
        if 'SDB' not in self.sources and database is not None and database.kind=='sdb':
            try:self.load('SDB',database.export(),database.name,'Sdb/'+database.name);report['SDB']='Loaded current string database'
            except (ValueError,OSError) as e:report['SDB']=str(e)
        if 'SDB' not in self.sources and kind not in ('move','music','sign','moveset'):
            rows=[r for r in assets.catalog.search('ENG.sdb',0,100)['rows'] if Path(r['path']).name.casefold()=='eng.sdb']
            if len(rows)==1:
                try:
                    row=rows[0]
                    raw,name,origin=assets.read_row(row)
                    self.load('SDB',raw,name,row['path']);report['SDB']='Loaded English strings from your profile' if origin=='profile' else 'Loaded installed English strings'
                except (ValueError,OSError) as exc:report['SDB']=str(exc)
            elif rows:report['SDB']='Multiple English databases; choose the active native source in the string editor'
        self.discovery=report;return self.status(kind)
    def attach_asset(self,path,raw):
        path=relative(path)
        if len(raw)>256*1024*1024 or not raw:raise ValueError('Choose a nonempty asset smaller than 256 MiB')
        suffix=Path(path).suffix.lower()
        if suffix not in ('.bk2','.wem','.bnk','.dds','.png','.tex','.mdl','.mtls','.mcd','.clip','.clips','.jsfb'):raise ValueError('Unsupported custom asset type')
        if suffix=='.jsfb':
            # Prop config is a separate native file, not a record in PropsSet.
            if 'Props_Config' not in workshops.matching_families(path):raise ValueError('Only explicitly mapped native prop configuration JSFB assets can be attached')
            verified=GameDataWorkspace(raw,Path(path).name,'Props_Config')
            if verified.schema_extensions or verified.export()!=bytes(raw):raise ValueError('The prop configuration has unrecognized native fields')
        if suffix=='.bk2' and raw[:3] not in (b'KB2',b'BIK'):raise ValueError('Choose a game-ready Bink video')
        if path.casefold() in {p.casefold() for p in self.targets.values()}:raise ValueError('Asset path collides with a loaded native source')
        if any(p.casefold()==path.casefold() and p!=path for p in self.asset_files):raise ValueError('Asset path differs only in case')
        self.asset_files[path]=bytes(raw);self.revision+=1;self.checkpoint();return self.status()
    def attach_prop_bundle(self, archive):
        """Atomically stage a reviewed collection of ready-made prop assets.

        ZIP contract: forge-prop-assets.json + Content/<game-relative path>.
        The manifest explicitly associates native PropAssetMap field names with
        source files; a matching filename is not a substitute for native links.
        No asset or session state is changed if any member fails verification.
        """
        if not isinstance(archive,(bytes,bytearray)) or not 1<=len(archive)<=128*1024*1024:
            raise ValueError('Prop asset bundle must be a ZIP smaller than 128 MiB')
        pending={}
        with ZipFile(io.BytesIO(archive)) as z:
            members=z.infolist()
            if len(members)>65:raise ValueError('Prop asset bundle cannot contain more than 64 assets')
            index={}
            for info in members:
                if info.is_dir():continue
                if (info.external_attr>>16)&0o170000==0o120000:
                    raise ValueError('Symbolic links are not allowed in prop bundles')
                name=relative(info.filename)
                key=name.casefold()
                if key in index:raise ValueError('Duplicate prop bundle ZIP path: '+name)
                index[key]=info
            metadata=index.pop('forge-prop-assets.json',None)
            if metadata is None or metadata.file_size>32768:
                raise ValueError('A forge-prop-assets.json manifest is required (maximum 32 KiB)')
            config=json.loads(z.read(metadata))
            if not isinstance(config,dict) or config.get('format')!='forge-prop-assets-v1':
                raise ValueError('Unknown native prop bundle format')
            fields=config.get('asset_paths')
            if not isinstance(fields,dict) or not fields or set(fields)-set(PROP_ASSET_EXTENSIONS):
                raise ValueError('Manifest requires explicit native prop field to path mappings')
            targets=[];used=set();total=0
            for field,path in fields.items():
                if not isinstance(path,str):raise ValueError('Asset path must be text')
                target=relative(path)
                if Path(target).suffix.casefold()!=PROP_ASSET_EXTENSIONS[field]:
                    raise ValueError('Wrong file extension for native prop field '+field)
                key=('Content/'+target).casefold()
                if key not in index:raise ValueError('Missing native asset for '+field+': '+target)
                if key in used:raise ValueError('One native asset cannot fill multiple prop fields')
                used.add(key)
                info=index[key]
                if not 16<=info.file_size<=128*1024*1024:
                    raise ValueError('Invalid native asset size for '+target)
                total+=info.file_size
                if total>256*1024*1024:raise ValueError('Prop bundle extraction limit is 256 MiB')
                targets.append((field,target,info))
            if used!=set(index):raise ValueError('Bundle contains unmapped native asset files')
            existing={k.casefold() for k in self.asset_files}|{p.casefold() for p in self.targets.values()}
            if any(target.casefold() in existing for _,target,_ in targets):
                raise ValueError('Prop bundle would overwrite a staged asset or loaded record source')
            if len({target.casefold() for _,target,_ in targets})!=len(targets):
                raise ValueError('Prop bundle contains colliding native paths')
            declared=config.get('sha256',{})
            if not isinstance(declared,dict) or set(declared)-set(fields):
                raise ValueError('Manifest SHA-256 fields do not match asset mappings')
            for field,target,info in targets:
                raw=z.read(info)
                actual=hashlib.sha256(raw).hexdigest()
                if field in declared and actual!=declared[field]:
                    raise ValueError('Prop asset SHA-256 mismatch: '+field)
                if field=='prop_config':
                    if 'Props_Config' not in workshops.matching_families(target):
                        raise ValueError('Use a native Props_Config filename/path for prop_config')
                    verified=GameDataWorkspace(raw,Path(target).name,'Props_Config')
                    if verified.schema_extensions or verified.export()!=raw:
                        raise ValueError('Native prop configuration fields cannot be rebuilt safely')
                pending[target]=raw
        self.asset_files.update(pending)
        self.revision+=1;self.checkpoint()
        return {'format':'forge-prop-assets-v1','assets':[
                 {'field':field,'path':target,'sha256':hashlib.sha256(pending[target]).hexdigest(),
                  'bytes':len(pending[target])} for field,target,_ in targets],
                'asset_paths':{field:target for field,target,_ in targets},
                'note':'Ready-made native assets staged. Create the linked PropAssetMap/PropsSet records using the displayed paths; game compatibility still requires testing.'}

    def _plan(self,body):
        if body.get('kind')=='prop':return self._plan_prop(body)
        if body.get('kind')=='attire':return self._plan_attire(body)
        kind=body.get('kind');action=body.get('action','add')
        if kind not in KINDS or action not in ('add','rename','remove'):raise ValueError('Choose a supported content action')
        spec=KINDS[kind];missing=[f for f in spec['required'] if f not in self.sources]
        if missing:raise ValueError('Load required sources: '+', '.join(missing))
        roots=self.roots();rows=at(roots[spec['family']],spec['path'])
        source_id=body.get('source_id');donor=body.get('source_origin')=='donor'
        if donor and (kind!='character' or action!='add'):raise ValueError('Donor character records are available through Add new; movesets have a separate import action')
        templates=rows
        if donor:
            missing=[f for f in spec['required'] if f not in self.donors]
            if missing:raise ValueError('Load compatible donor sources: '+', '.join(missing))
            templates=at(self.donors[spec['family']].root,spec['path'])
        matches=[r for r in templates if r[spec['identity']]==source_id]
        if len(matches)!=1:raise ValueError('Choose an unambiguous existing template or record')
        original=matches[0];row=copy.deepcopy(original);new_id=body.get('new_id') if action=='add' else source_id
        if type(new_id) is not int or not 1<=new_id<=65534:raise ValueError('Use a native ID from 1 to 65534')
        if action=='add' and any(r[spec['identity']]==new_id for r in rows):raise ValueError('That content ID is already in use')
        if action=='add':row[spec['identity']]=new_id;rows.append(row)
        elif action=='remove':rows.remove(original)
        else:row=original
        report=dict(kind=kind,action=action,source_id=source_id,id=new_id,changes=[],notes=[])
        if kind=='character' and action!='rename':
            for family,(key,field) in CHAR_TABLES.items():
                if family==spec['family']:continue
                linked=roots[family].get(key) or [];template_rows=self.donors[family].root.get(key) or [] if donor else linked;templates=[r for r in template_rows if r[field]==source_id]
                if action=='add':
                    if any(r[field]==new_id for r in linked):raise ValueError('ID already used in '+family)
                    if not templates:raise ValueError('Template has no '+family+' record; choose a complete character')
                    for template in templates:
                        value=copy.deepcopy(template);value[field]=new_id
                        if family=='BDATA25' and donor:value=self.remap_moveset(value,body.get('moveset_remap'))
                        if family=='CharPro25':
                            for attire in value.get('attire_table') or []:attire['roster_id']=new_id
                        linked.append(value)
                else:roots[family][key]=[r for r in linked if r[field]!=source_id]
            if action=='add':
                profile=row.get('profile')
                if not profile:raise ValueError('Template has no native character profile')
                if any((r.get('profile') or {}).get('slot_id')==new_id for r in rows if r is not row):raise ValueError('That character slot ID is already used')
                profile['wrestler_id']=new_id;profile['slot_id']=new_id
                for key in ('unk_44','unk_46'):
                    for attire in profile.get(key) or []:attire['roster_id']=new_id
            else:
                for existing in roots['CharProfileTable']['roster_list']:
                    for field in ('allies','enemies'):
                        p=existing.get('profile') or {}
                        if p.get(field) is not None:p[field]=[n for n in p[field] if n!=source_id]
                # Team records must remain structurally valid. Removing a member
                # from a loaded team requires choosing a replacement explicitly.
                for obj in walk_dict(roots.get('TeamsTable',{})):
                    for member in obj.get('team_members') or []:
                        if member.get('superstar_id')==source_id:
                            replacement=body.get('replacement_id')
                            known={r['wrestler_id'] for r in roots['CharProfileTable']['roster_list']}
                            if replacement not in known:raise ValueError('This character belongs to a team; choose a valid replacement character')
                            member['superstar_id']=replacement
            for obj in walk_dict(roots.get('PlayerDefaultRoster',{})):
                for key in ('superstar_list_male','superstar_list_female'):
                    values=obj.get(key)
                    if values is None:continue
                    if action=='add' and not donor and source_id in values and new_id not in values:values.append(new_id)
                    elif action=='remove':obj[key]=[v for v in values if v!=source_id]
            if 'PlayerDefaultRoster' not in roots:report['notes'].append('Roster/show assignment file is not loaded; add the slot to the desired roster separately.')
            report['notes'].append('Model, attire, entrance template and moveset defaults are copied from the selected character. Supply custom assets to replace them.')
        if kind=='arena' and action=='add':
            # This field mirrors the native slot in the template; retain an
            # intentional different venue reference instead of rewriting it.
            if row.get('arena_id_2')==source_id:row['arena_id_2']=new_id
            report['notes'].append('Venue geometry, collision and presentation assets initially use the template arena. Supply custom paths for replacements.')
        if kind in ('character','arena') and action!='rename' and not donor and 'Movies' in roots:
            key='superstar_gfx' if kind=='character' else 'arena_gfx';field='superstar_id' if kind=='character' else 'arena_id'
            table=roots['Movies'].get(key)
            if table and table.get('data') is not None:
                if action=='add':
                    if any(r[field]==new_id for r in table['data']):raise ValueError('ID already used in the graphics mapping')
                    for item in list(table['data']):
                        if item[field]==source_id:value=copy.deepcopy(item);value[field]=new_id;table['data'].append(value)
                else:table['data']=[r for r in table['data'] if r[field]!=source_id]
        if kind=='move' and action=='remove' and 'BDATA25' in roots:
            known={r['id'] for r in rows};replacement=body.get('replacement_id')
            refs=[obj for obj in walk_dict(roots['BDATA25']) if obj.get('move_id')==source_id]
            if refs and replacement not in known:raise ValueError('Movesets reference this move; choose an existing replacement move')
            for obj in refs:obj['move_id']=replacement
            report['notes'].append(str(len(refs))+' loaded moveset references replaced. Shared animation definitions are retained.')
        elif kind=='move' and action=='remove':report['notes'].append('Moveset source is not loaded; references outside this move list have not been checked.')
        if kind=='titantron' and action=='remove':
            refs=[(obj,key) for obj in walk_dict(roots['Movies']) for key,value in obj.items() if key.endswith('_gfx_id') and value==source_id]
            replacement=body.get('replacement_id');known={r['gfx_id'] for r in rows}
            if refs and replacement not in known:raise ValueError('Graphics mappings use this titantron; choose an existing replacement graphic')
            for obj,key in refs:obj[key]=replacement
        if kind=='team' and action=='add':
            if row.get('team_profile'):
                row['team_profile']['team_id']=new_id
                row['team_profile']['affiliate_profiles']=[]
        if action!='remove':
            name=body.get('name')
            if not isinstance(name,str) or not name.strip() or len(name)>180 or '\0' in name:raise ValueError('Enter a name from 1 to 180 characters')
            if kind=='sign':
                report['notes'].append('Crowd signs use native asset paths and texture references; the form name labels this operation only.')
            elif kind in ('move','music'):
                put(row,spec['names'][0],name.strip())
                if kind=='music' and body.get('artist') is not None:row['superstar_name']=str(body['artist'])[:180]
            else:
                if 'SDB' not in roots:raise ValueError('Load the installed string database to give this content a new name')
                guid=next_id({r['guid'] for r in roots['SDB']},0xfffffffe)
                roots['SDB'].append(dict(source_index=None,guid=guid,text=name.strip()))
                for path in spec['names']:
                    try:put(row,path,guid)
                    except ValueError:raise ValueError('Template is missing its native name fields')
                report['name_guid']=guid
                if donor and kind=='character':
                    # Imported attire display names must never silently point to
                    # unrelated strings using the same GUID in the destination.
                    donor_strings={r['guid']:r.get('text') for r in self.donors['SDB'].entries} if 'SDB' in self.donors else {}
                    for i,attire in enumerate((row.get('profile') or {}).get('attiremenu') or []):
                        old=attire.get('name');text=donor_strings.get(old) or name.strip()+' · Attire '+str(attire.get('attire_id',i))
                        aid=next_id({r['guid'] for r in roots['SDB']},0xfffffffe);roots['SDB'].append(dict(source_index=None,guid=aid,text=text));attire['name']=aid
                        if attire.get('unc_name_6')==old:attire['unc_name_6']=aid
                    report['notes'].append('Compatible donor records copied with destination ID and fresh name GUIDs. Media, commentary and enum compatibility still require checking in the target game.')
            if kind=='move' and body.get('animation_hash'):
                value=body['animation_hash'];row['anim_node_hash']=int(value,16) if isinstance(value,str) else value
            if kind=='music' and body.get('music_cue') is not None:
                # A cue is an existing game soundbank event; an audio file alone
                # cannot establish a valid event mapping.
                row['music_cue']=body['music_cue']
            asset_paths=body.get('asset_paths',{})
            if not isinstance(asset_paths,dict):raise ValueError('Expected asset path fields')
            for field,path in asset_paths.items():
                if not path:continue
                if kind=='sign' and field=='path':
                    row['path']=relative(path);continue
                if kind=='sign' and field=='texture_paths':
                    if not isinstance(path,list):raise ValueError('Sign textures require a list of asset paths')
                    row['texture_paths']=[fnv1a64(relative(v).lower()) for v in path];continue
                if kind=='titantron' and field=='video_path' or kind=='arena' and field in ('logo_hash','arena_thumbnail_hash','universe_bg_hash','replay_hash','result_hash','arena_def_hash','game_area_collision_hash','post_process_hash','particle_set_hash'):
                    path=relative(path);row[field]=fnv1a64(path.lower())
                else:raise ValueError('Unsupported asset hash field: '+field)
            if kind=='titantron' and body.get('assign_id') is not None:
                target=body.get('assign_kind','character');key='superstar_gfx' if target=='character' else 'arena_gfx';field='superstar_id' if target=='character' else 'arena_id'
                maps=(roots['Movies'].get(key) or {}).get('data') or [];hits=[r for r in maps if r[field]==body['assign_id']]
                if len(hits)!=1:raise ValueError('Choose an existing unambiguous graphics mapping to assign the titantron')
                hits[0]['titantron_gfx_id']=new_id
        before=self.roots();built={}
        for family,root in list(roots.items()):
            if family not in ('CAM','SDB'):root=normalize(root,'RootObject',self.sources[family].schema);roots[family]=root
            if root!=before[family]:
                built[family]=self.encode(family,root);report['changes'].append(dict(family=family,target=self.targets[family],bytes=len(built[family])))
        if not built:raise ValueError('The content action makes no changes')
        token=hashlib.sha256(json.dumps(dict(revision=self.revision,request=body,report=report),sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        report['token']=token;return report,roots
    def _plan_prop(self,body):
        """Clone a verified asset map and a selected placement as one undoable edit.

        The PropAssetMap ID and PropsSet placement ID are distinct namespaces.
        Never assume they are equal or rewrite PropsSet.unk_id (unmapped link).
        """
        if body.get('action','add')!='add':
            raise ValueError('Linked prop creation supports Add new only; edit/remove linked files in native record workshops')
        if any(f not in self.sources for f in ('PROP25','PropAssetMap')):
            raise ValueError('Load the PropAssetMap and the exact PropsSet source to create a linked prop')
        roots=self.roots();maps=roots['PropAssetMap'].get('roster_list') or []
        placements=roots['PROP25'].get('tables') or []
        source_id=body.get('source_id');new_id=body.get('new_id')
        place_id=body.get('source_placement_id');new_place=body.get('new_placement_id')
        if any(type(v) is not int or not 0<=v<=0xffffffff for v in (source_id,new_id,place_id,new_place)):
            raise ValueError('Enter explicit unsigned native IDs for both asset map and placement')
        matches=[r for r in maps if r.get('prop_id')==source_id]
        place_matches=[r for r in placements if r.get('propsset_id')==place_id]
        if len(matches)!=1 or len(place_matches)!=1:
            raise ValueError('Select exactly one existing asset mapping and PropsSet placement donor')
        if any(r.get('prop_id')==new_id for r in maps):raise ValueError('PropAssetMap ID already exists')
        if any(r.get('propsset_id')==new_place for r in placements):raise ValueError('PropsSet placement ID already exists')
        row=copy.deepcopy(matches[0]);placement=copy.deepcopy(place_matches[0]);row['prop_id']=new_id;placement['propsset_id']=new_place
        name=body.get('name')
        if not isinstance(name,str) or not name.strip() or len(name)>150 or '\0' in name:
            raise ValueError('Enter a descriptive native prop name (1–150 characters)')
        row['prop_name']=name.strip()
        allowed=PROP_ASSET_EXTENSIONS
        paths=body.get('asset_paths') or {}
        if not isinstance(paths,dict) or set(paths)-set(allowed):raise ValueError('Unknown prop asset field')
        linked=[]
        for field,path in paths.items():
            if not path:continue
            target=relative(path)
            if Path(target).suffix.lower()!=allowed[field]:raise ValueError(field+' must point to '+allowed[field])
            row[field]=fnv1a64(target.lower());linked.append(dict(field=field,path=target,hash=row[field]))
        # Optional strict dependency audit: a hashed reference is insufficient
        # evidence that the model/material/etc. will actually ship in this mod.
        if body.get('require_attached_assets',False):
            if not linked:raise ValueError('Choose actual native asset files before strict linked-prop creation')
            attached={key.casefold() for key in self.asset_files}
            missing=[x['path'] for x in linked if x['path'].casefold() not in attached]
            if missing:raise ValueError('Attach the game-ready native assets before creating the prop: '+', '.join(missing))
        maps.append(row);placements.append(placement)
        changes=[]
        for family in ('PropAssetMap','PROP25'):
            roots[family]=normalize(roots[family],'RootObject',self.sources[family].schema)
            raw=self.encode(family,roots[family])
            changes.append(dict(family=family,target=self.targets[family],bytes=len(raw)))
        report=dict(kind='prop',action='add',id=new_id,placement_id=new_place,source_id=source_id,
                    changes=changes,asset_links=linked,notes=[
                        'Two native files are validated and updated together, with undo and redo.',
                        'Asset ID and placement ID are separate; placement unknown fields are inherited from the selected donor.',
                        'State, animation, physics, placement references, and SDB name GUID are inherited and require game validation.',
                        'Attach game-ready model, material, collision, and config files at their real paths before packaging.',
                    'Dependency review: '+str(len([x for x in linked if x['path'].casefold() in {p.casefold() for p in self.asset_files}]))+' of '+str(len(linked))+' explicitly linked assets are attached to this mod.'
                    ])
        report['token']=hashlib.sha256(json.dumps(dict(revision=self.revision,request=body,report=report),sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        return report,roots

    def _plan_attire(self,body):
        required=KINDS['attire']['required']
        if any(f not in self.sources for f in required):raise ValueError('Load character profiles, attire defaults and character mappings first')
        roots=self.roots();donor=body.get('source_origin')=='donor';source_owner=body.get('source_id');owner=body.get('destination_id') if donor else source_owner;action=body.get('action','add');number=body.get('template_attire')
        if donor and action!='add':raise ValueError('Use Add new to import a compatible donor attire')
        if donor and any(f not in self.donors for f in required):raise ValueError('Load all three donor attire/profile/mapping files first')
        if action not in ('add','rename','remove','edit'):raise ValueError('Choose an attire action')
        owners=[r for r in roots['CharProfileTable']['roster_list'] if r['wrestler_id']==owner]
        defaults=[r for r in roots['CharPro25']['profiles'] if r['roster_id']==owner]
        if len(owners)!=1 or len(defaults)!=1:raise ValueError('Choose a character with complete profile and attire-default records')
        profile=owners[0]['profile'];menu=profile.get('attiremenu') or [];defaults=defaults[0]
        maps=roots['CharacterMapping']['charmap_list']
        template_menu=menu;template_defaults=defaults;template_maps=maps
        if donor:
            src=[r for r in self.donors['CharProfileTable'].root['roster_list'] if r['wrestler_id']==source_owner]
            ds=[r for r in self.donors['CharPro25'].root['profiles'] if r['roster_id']==source_owner]
            if len(src)!=1 or len(ds)!=1:raise ValueError('Choose a complete donor attire owner')
            template_menu=(src[0].get('profile') or {}).get('attiremenu') or [];template_defaults=ds[0];template_maps=self.donors['CharacterMapping'].root['charmap_list']
        source_menu=[r for r in template_menu if r['attire_id']==number]
        source_defaults=[r for r in template_defaults.get('attire_table') or [] if r['attire_id']==number and r['roster_id']==source_owner]
        source_maps=[r for r in template_maps if r['wrestler_id']==source_owner and r['attire_num']==number]
        if any(len(v)!=1 for v in (source_menu,source_defaults,source_maps)):raise ValueError('This attire number does not map uniquely across all three native files; choose a linked attire')
        target=body.get('new_id') if action=='add' else number
        if type(target) is not int or not 0<=target<=255:raise ValueError('Attire number must fit the native byte field')
        used={r['attire_id'] for r in menu}|{r['attire_id'] for r in defaults.get('attire_table') or []}|{r['attire_num'] for r in maps if r['wrestler_id']==owner}
        if action=='add' and target in used:raise ValueError('That attire number is already in use')
        if action=='add':
            item=copy.deepcopy(source_menu[0]);item['attire_id']=target;menu.append(item)
            d=copy.deepcopy(source_defaults[0]);d['attire_id']=target;d['roster_id']=owner;defaults['attire_table'].append(d)
            mapping=copy.deepcopy(source_maps[0]);mapping['attire_num']=target;mapping['wrestler_id']=owner;maps.append(mapping)
        elif action=='remove':
            if len(menu)<=1:raise ValueError('Keep at least one attire for this character')
            menu.remove(source_menu[0]);defaults['attire_table'].remove(source_defaults[0]);maps.remove(source_maps[0]);item=None;mapping=None
        else:item=source_menu[0];mapping=source_maps[0]
        report=dict(kind='attire',action=action,source_id=owner,id=target,changes=[],notes=['Attire numbers are matched explicitly across profile menus, defaults and model mappings. Existing assets are inherited until replaced.'])
        if item is not None:
            name=body.get('name')
            if name:
                if not isinstance(name,str) or len(name)>180 or '\0' in name:raise ValueError('Enter an attire name shorter than 181 characters')
                if 'SDB' not in roots:raise ValueError('Load the installed SDB to name or rename the attire')
                guid=next_id({r['guid'] for r in roots['SDB']},0xfffffffe);roots['SDB'].append(dict(source_index=None,guid=guid,text=name));old_name=item.get('name');item['name']=guid
                if item.get('unc_name_6')==old_name:item['unc_name_6']=guid
                report['name_guid']=guid
            for field,path in body.get('asset_paths',{}).items():
                if not path:continue
                if field=='render_hash':item[field]=fnv1a64(relative(path).lower())
                elif field in ('character_folder_hash','attire_folder_hash','basemodel_mdl_hash','basemodel_mtls_hash','attire_mdl_hash','attire_mtls_hash','cas_basemodel_mdl_hash'):mapping[field]=fnv1a64(relative(path).lower())
                else:raise ValueError('Unknown attire asset field')
            info=body.get('attire_info',{})
            if not isinstance(info,dict) or set(info)-{'unc_2','unc_3','empty_field4','unc_name_6'}:raise ValueError('Unknown attire information field')
            if name:info={k:v for k,v in info.items() if k!='unc_name_6'}
            item.update(info)
            mapping_info=body.get('mapping_info',{})
            if not isinstance(mapping_info,dict) or set(mapping_info)-{'new_unk_2','unk_9','unk_10','unk11'}:raise ValueError('Unknown attire mapping metadata field')
            mapping.update(mapping_info)
        before=self.roots()
        for family,root in list(roots.items()):
            if family not in ('CAM','SDB'):root=normalize(root,'RootObject',self.sources[family].schema);roots[family]=root
            if root!=before[family]:raw=self.encode(family,root);report['changes'].append(dict(family=family,target=self.targets[family],bytes=len(raw)))
        if not report['changes']:raise ValueError('No attire changes to apply')
        report['token']=hashlib.sha256(json.dumps(dict(revision=self.revision,request=body,report=report),sort_keys=True).encode()).hexdigest()
        return report,roots
    def attire_status(self,owner,donor=False):
        view=self.donors if donor else self.sources
        if 'CharProfileTable' not in view:return dict(attires=[],suggested_id=0)
        rows=view['CharProfileTable'].root.get('roster_list') or [];hits=[r for r in rows if r['wrestler_id']==owner]
        menu=(hits[0].get('profile') or {}).get('attiremenu') or [] if len(hits)==1 else []
        used={r['attire_id'] for r in menu}
        for f in ('CharPro25','CharacterMapping'):
            if f not in self.sources:continue
            if f=='CharPro25':
                for row in self.sources[f].root.get('profiles') or []:
                    if row['roster_id']==owner:used.update(r['attire_id'] for r in row.get('attire_table') or [])
            else:used.update(r['attire_num'] for r in self.sources[f].root.get('charmap_list') or [] if r['wrestler_id']==owner)
        return dict(attires=copy.deepcopy(menu),suggested_id=next((n for n in range(256) if n not in used),None))
    def attire_details(self,owner,number,donor=False):
        view=self.donors if donor else self.sources
        if any(f not in view for f in KINDS['attire']['required']):raise ValueError('Load all three linked attire source files')
        profiles=[r for r in view['CharProfileTable'].root['roster_list'] if r['wrestler_id']==owner]
        defaults=[r for r in view['CharPro25'].root['profiles'] if r['roster_id']==owner]
        mappings=[r for r in view['CharacterMapping'].root['charmap_list'] if r['wrestler_id']==owner and r['attire_num']==number]
        menus=[r for p in profiles for r in (p.get('profile') or {}).get('attiremenu') or [] if r['attire_id']==number]
        attire_defaults=[r for p in defaults for r in p.get('attire_table') or [] if r['attire_id']==number]
        if any(len(v)!=1 for v in (menus,mappings,attire_defaults)):raise ValueError('Attire does not link unambiguously across the three native files')
        names={r['guid']:r.get('text') for r in view['SDB'].entries} if 'SDB' in view else {}
        return dict(owner=owner,number=number,name=names.get(menus[0]['name']),menu=copy.deepcopy(menus[0]),mapping=copy.deepcopy(mappings[0]),defaults=copy.deepcopy(attire_defaults[0]))

    def export_moveset(self,owner):
        if 'BDATA25' not in self.sources:raise ValueError('Load default movesets first')
        w=self.sources['BDATA25'];rows=[r for r in w.root.get('movesets') or [] if r['roster_id']==owner]
        if len(rows)!=1:raise ValueError('Choose an unambiguous wrestler moveset')
        root=copy.deepcopy(w.root);root['movesets']=copy.deepcopy(rows)
        return self.encode('BDATA25',root)
    def remap_moveset(self,row,remap=None):
        remap=remap or {}
        if not isinstance(remap,dict) or any(not str(k).isdecimal() or type(v) is not int or not 0<=v<=65535 for k,v in remap.items()):raise ValueError('Move remapping requires source ID → destination integer ID')
        known={r['id'] for r in self.sources['CAM'].rows}|{0,65535} if 'CAM' in self.sources else None
        unknown=set()
        for obj in walk_dict(row):
            if type(obj.get('move_id')) is int:
                obj['move_id']=remap.get(str(obj['move_id']),obj['move_id'])
                if known is not None and obj['move_id'] not in known:unknown.add(obj['move_id'])
        if unknown:raise ValueError('Moveset uses IDs missing from the destination CAM. Supply a move-ID mapping for: '+', '.join(map(str,sorted(unknown)[:25])))
        return row
    def import_moveset(self,owner,raw,remap=None):
        if 'BDATA25' not in self.sources:raise ValueError('Load the destination moveset file first')
        w=self.sources['BDATA25'];incoming=GameDataWorkspace(raw,'ImportedMoveset.jsfb','BDATA25')
        rows=incoming.root.get('movesets') or []
        if len(rows)!=1:raise ValueError('Import a file exported for one wrestler; select and export that wrestler first')
        root=copy.deepcopy(w.root);hits=[i for i,r in enumerate(root.get('movesets') or []) if r['roster_id']==owner]
        if len(hits)!=1:raise ValueError('Choose an existing destination wrestler')
        replacement=self.remap_moveset(copy.deepcopy(rows[0]),remap);replacement['roster_id']=owner;root['movesets'][hits[0]]=replacement
        self.encode('BDATA25',root);before=self.roots();self.undo.append(before);self.undo=self.undo[-20:];self.redo.clear();w.root=root;self.revision+=1;self.checkpoint()
        return self.status('moveset')
    def plan(self,body):return self._plan({k:v for k,v in body.items() if k!='token'})[0]
    def apply(self,body):
        request={k:v for k,v in body.items() if k!='token'};report,roots=self._plan(request)
        if body.get('token')!=report['token']:raise ValueError('The sources or form changed. Review a fresh preview before applying')
        before=self.roots();self.undo.append(before);self.undo=self.undo[-20:];self.redo.clear();self._set_roots(roots);self.revision+=1
        self.checkpoint();return dict(status=self.status(body['kind']),report=report)
    def _set_roots(self,roots):
        for family,root in roots.items():
            if family=='SDB':self.sources[family].entries=copy.deepcopy(root)
            else:self.sources[family].root=copy.deepcopy(root)
    def history(self,redo=False):
        src,dst=(self.redo,self.undo) if redo else (self.undo,self.redo)
        if src:dst.append(self.roots());self._set_roots(src.pop());self.revision+=1
        self.checkpoint();return self.status()
    def discard(self):
        for family,w in self.sources.items():
            if family=='SDB':w.entries=copy.deepcopy(w.baseline)
            else:w.root=copy.deepcopy(w.baseline)
        self.undo.clear();self.redo.clear();self.asset_files.clear();self.revision+=1;self.checkpoint();return self.status()
    def export(self,name='Custom content'):
        roots=self.roots();files=[];used=set();stream=io.BytesIO()
        with ZipFile(stream,'w',ZIP_DEFLATED) as z:
            def add(target,raw):
                if target.casefold() in used:raise ValueError('Duplicate custom content target: '+target)
                used.add(target.casefold());source='Content/'+target;z.writestr(source,raw);files.append(dict(source=source,target=target))
            for family,root in roots.items():
                if self.dirty(family):add(self.targets[family],self.encode(family,root))
            for target,raw in self.asset_files.items():add(target,raw)
            if not files:raise ValueError('Create or edit content before exporting')
            z.writestr('forge-mod.json',json.dumps(dict(name=name,files=files),indent=2))
            z.writestr('content-report.json',json.dumps(dict(format='forge-custom-content-v1',sources=self.status()['sources'],notes=['Verified native data and user-supplied game-ready assets. The game has not been run to validate this package.','Use Mod profiles to review and bake this package. Audio cue registration and new animation authoring are separate workflows.']),indent=2))
        return stream.getvalue()
