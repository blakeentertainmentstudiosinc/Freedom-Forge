"""Product labels and loose installed file matching."""
from pathlib import Path
from engine.game_data import SCHEMAS
ROWS=[
('CharProfileTable','Superstar profiles & attributes','Superstars',['CharProfileTable.jsfb','CharProfileTable.roster.jsfb']),
('CharPro25','Attires & entrance defaults','Superstars',['CharProfilePro.jsfb']),
('CharacterMapping','Character mappings','Superstars',['CharacterMapping.jsfb']),
('PlayerDefaultRoster','Roster, draft & show assignments','Superstars',['stars.jsfb','PlayerDefaultRoster.jsfb']),
('BDATA25','Default movesets','Moves & entrances',['CharMoveSetDataTable.jsfb']),
('ENTLIST_25','Entrance templates','Moves & entrances',['EntranceListData.jsfb']),
('VIC','Victory templates','Moves & entrances',['VictoryListData.jsfb']),
('MusicList','Music & jukebox','Presentation',['MusicList.jsfb','Soundtracks.jsfb']),
('Movies','Superstar & arena graphics','Presentation',['MovieDataTable.jsfb']),
('Name','Names & hometown strings','Presentation',['Name.jsfb']),
('Loc','Locations & hometowns','Presentation',['LocationsData.jsfb']),
('CrowdSigns','Crowd signs','Presentation',['CrowdSigns.jsfb']),
('MenuAssetData26','Menu assets & matchup graphics','Presentation',['EtcDesignMenuAssetData.jsfb','MatchupMenuAssetData.jsfb']),
('NameplateData26','Nameplates','Presentation',['NameplateData.jsfb','NameplateAnimeData.jsfb']),
('EtcDesignData26','Show presentation','Presentation',['EtcDesignData.jsfb']),
('Data_For_Announcer_In_Ring','Ring announcer strings','Presentation',['Data_For_Announcer_In_Ring.jsfb']),
('ArenaData','Arena slots & graphics','Arenas & props',['ArenaData.jsfb']),
('ArenaMain2k26','Arena scene graph','Arenas & props',['ArenaMain.jsfb']),
('Def','Arena definitions','Arenas & props',['ArenaDef.jsfb']),
('Props_Config','Prop states & effects','Arenas & props',['Props_Config.jsfb']),
('PROP25','Match prop sets','Arenas & props',[]),
('PropAssetMap','Prop asset mappings','Arenas & props',['PropsData_AssetMap.jsfb']),
('PropsPos','Arena prop positions','Arenas & props',['PropsPositions.jsfb']),
('BAS25','Belt asset mappings','Belts & teams',['BeltsData_AssetMap.jsfb']),
('Move25','Championship slots','Belts & teams',['BeltDataTable.jsfb']),
('TeamsTable','Teams & stables','Belts & teams',['TeamsTable.jsfb']),
('TagRuleData','Tag rules','Belts & teams',['TagRuleData.jsfb']),
('NameplateStableData','Stable nameplates','Belts & teams',['NameplateStableData.jsfb']),
('GMModeBeltsData','MyGM championships','MyGM',['GMModeBeltsData.jsfb','belts.jsfb']),
('GMModeBrands','MyGM brands','MyGM',['GMModeBrands.jsfb','brands.jsfb']),
('GMModeBrandsModelData','MyGM brand assets','MyGM',['GMModeBrandsModelData.jsfb']),
('GMModeManagers','MyGM managers','MyGM',['GMModeManagers.jsfb','managers.jsfb']),
('GMModeLogisticsData','MyGM logistics','MyGM',['GMModeLogisticsData.jsfb','logistics.jsfb']),
('GMModeLogisticsAssetData','MyGM logistics assets','MyGM',['GMModeLogisticsAssetData.jsfb']),
('RefereeSelect','Referee assignments','Match setup',['RefereeSelect.jsfb']),
('MatchCreatTable','Match creator options','Match setup',['MatchCreatorTables.jsfb','MatchCreatorOptions.jsfb']),
('Match','Match settings','Match setup',['Match.jsfb']),
('Cutscene25','Cutscene casts','Match setup',['CutsceneCastData.jsfb','CutsceneFallbackData.jsfb']),
('Cutscenereg','Cutscene registry','Match setup',['CutsceneNoRegistry.jsfb']),
('Jptl_Config','Preload & effects configuration','Match setup',['gamejptclconfig.jsfb'])]
def files(assets,family):
    """List the installed filenames for a single family, without payload reads."""
    return sorted({r['path'] for r in game_sources(assets,family)['rows']})


def status(assets,section_id=None):
    """Build the whole workshop menu from one catalog lookup.

    Previous versions called game_sources() for every family and again inside
    files(), yielding 2*N full SQL scans per workshop click.
    """
    if section_id is not None:
        section = next((s for s in SECTIONS if s[0] == section_id), None)
        if section is None:raise ValueError('Unknown workshop section')
        wanted = set(section[3])
    else:
        wanted = set(SCHEMAS)
    snapshot = game_sources(assets)
    grouped = {family:[] for family in wanted}
    for row in snapshot['rows']:
        for family in row['families']:
            if family in grouped:grouped[family].append(row)
    return [dict(sources=grouped.get(f,[]),pending=snapshot['pending'],family=f,
                 title=title,section=category,
                 files=sorted({r['path'] for r in grouped.get(f,[])}),
                 supported_files=paths or ['PropsSet_*.jsfb'],
                 capabilities=['view','edit','verified export'])
            for f,title,category,paths in ROWS if f in SCHEMAS and f in wanted]


# Verified filenames found in the WWE 2K26 native CAK path dictionary.
# Keep this intentionally small: mapping by substring alone could decode a
# different schema and produce an invalid editor/export.
NATIVE_FILE_ALIASES = {
    'gmmode/beltsdata.jsfb': 'GMModeBeltsData',
    'gmmode/brands/brandsmodeldata.jsfb': 'GMModeBrandsModelData',
    'gmmode/managers/managers.jsfb': 'GMModeManagers',
    'gmmode/logistics/logisticsassetdata.jsfb': 'GMModeLogisticsAssetData',
}

def _game_path(filename):
    return str(filename).replace('\\','/').casefold().lstrip('/')

def matching_families(filename):
    """Known extracted JSFB filenames provide evidence of the correct schema.

    Unknown filenames are NOT taken as proof that any particular family matches.
    """
    native_path=_game_path(filename)
    name=native_path.rsplit('/',1)[-1]
    matches=[f for f,_,_,paths in ROWS if f in SCHEMAS and name in {p.casefold() for p in paths}]
    for tail,family in NATIVE_FILE_ALIASES.items():
        if native_path.endswith(tail) and family in SCHEMAS:
            matches.append(family)
    if name.startswith('propsset_') and name.endswith('.jsfb') and 'PROP25' in SCHEMAS:
        matches.append('PROP25')
    # These are real prop-configuration source files, NOT PropsSet placements.
    if name.endswith('_propconfig.jsfb') and native_path.startswith('props/') and 'Props_Config' in SCHEMAS:
        matches.append('Props_Config')
    return sorted(set(matches))


def validate_family(filename,family):
    if family not in SCHEMAS:
        raise ValueError('Unsupported data family: '+str(family))
    known=matching_families(filename)
    if known and family not in known:
        raise ValueError('This file is identified as '+', '.join(known)+'. The selected '+family+' schema does not match its known filename.')
    return family


def game_sources(assets, family=None):
    """Resolve only verified workshop filenames from the current game catalog."""
    if family=='SDB':
        result=game_sources(assets)
        result['rows']=[r for r in assets.catalog.search('ENG.sdb',0,100)['rows']
                        if Path(r['path']).name.casefold()=='eng.sdb']
        return result
    if family is not None and family not in SCHEMAS:
        raise ValueError('Unsupported data family: '+str(family))
    with assets.lock:
        root=assets.manager.db['game_path']
        current=bool(root) and assets.job['root']==root
        # During initial startup the game root may already be configured
        # while the background file/CAK discovery job has not started yet.
        # Treat that as pending, never as a definitive 'no files found'.
        path_ready=bool(root) and Path(root).is_dir()
        scanning=assets.job['phase']=='scanning' if current else True
        catalog_phase=assets._cak_index['phase'] if current else 'idle'
        pending=path_ready and (not current or scanning or catalog_phase in ('idle','pending','running'))
    rows=assets.catalog.workshop_jsfb_rows() if current else []
    # Mods the user hid in the toolbar's Active mods are left out of detection.
    hidden_fn=getattr(assets.manager,'hidden_mod_archives',None)
    hidden=hidden_fn() if callable(hidden_fn) else set()
    # Source order: the mod being edited (a CAK you loaded or swapped in),
    # then the profile's modpack, then the native game files. Other mods in
    # the mods folder are not used as sources.
    pref_fn=getattr(assets.manager,'source_preference',None)
    pref=pref_fn() if callable(pref_fn) else {}
    editing=(pref.get('editing') or '').casefold();modpack=(pref.get('modpack') or '').casefold()
    if pref.get('package') and current:
        rows=list(rows)+_loaded_cak_rows(assets,*pref['package'])
    def origin(row):
        archive=str(row.get('archive','')).replace('\\','/').casefold()
        if row['source']=='loaded':return 'editing'
        if row['source']=='cak' and archive==editing and editing:return 'editing'
        if row['source']=='cak' and archive==modpack and modpack:return 'modpack'
        if row['source']=='cak' and archive.startswith('mods/'):return None
        if row['source']!='cak' and str(row.get('path','')).replace('\\','/').casefold().startswith('mods/'):return None
        return 'native'
    candidates=[]
    for row in rows:
        if row['source']=='cak' and str(row.get('archive','')).replace('\\','/').casefold() in hidden:continue
        matches=matching_families(row['path'].replace('\\','/'))
        if not matches or family is not None and family not in matches:continue
        if row['source']=='cak' and not row['extractable']:continue
        where=origin(row)
        if where is None:continue
        candidates.append((where,dict(row,families=matches,origin=where)))
    best={}
    for where,row in candidates:
        key=row['path'].replace('\\','/').casefold()
        rank={'editing':0,'modpack':1,'native':2}[where]
        best[key]=min(best.get(key,rank),rank)
    result=[row for where,row in candidates
            if {'editing':0,'modpack':1,'native':2}[where]==best[row['path'].replace('\\','/').casefold()]]
    result.sort(key=lambda r:(r['source']!='cak',r['path'].casefold(),r.get('archive','').casefold(),r.get('id',-1)))
    return {'root':root,'pending':pending,'rows':result,
            'catalog_phase':catalog_phase,
            'catalog_errors':len(assets._cak_index.get('errors',[]))}


_LOADED_CAK_CACHE={}
def _loaded_cak_rows(assets,package_id,path):
    """Rows for a loaded CAK that lives in Forge's mod store, not the game."""
    from engine.cak_native import open_archive
    try:st=path.stat()
    except OSError:return []
    key=(str(path),st.st_size,st.st_mtime_ns)
    cached=_LOADED_CAK_CACHE.get(str(path))
    if not cached or cached[0]!=key:
        parsed=open_archive(path)
        rows=[{'path':e['name'].replace('\\','/'),'archive':'package:'+package_id,'id':e['id'],'type':'',
               'bytes':e.get('expandedSize',0),'hash':'','extractable':1,'compressed':0,'source':'loaded'}
              for e in parsed['files'] if e.get('nameResolved') and e.get('name','').casefold().endswith('.jsfb')]
        cached=_LOADED_CAK_CACHE[str(path)]=(key,rows)
    return [dict(r) for r in cached[1]]


def read_game_source(assets, family, selection):
    """Recheck catalog membership before extraction; never trust a caller's path/schema."""
    rows=game_sources(assets,family)['rows']
    candidates=[r for r in rows if r['source']==selection.get('source') and r['path']==selection.get('path')
                and (r['source']!='cak' or r['archive']==selection.get('archive') and r['id']==selection.get('id'))]
    if len(candidates)!=1:raise ValueError('This source is not a supported file in the connected game. Refresh the workshop sources.')
    row=candidates[0]
    # The active profile's edited copy wins over the game original.
    raw,name,_origin=assets.read_row(row)
    if family!='SDB':validate_family(name,family)
    # Viewing a JSFB must not create multi-GB original-source backups or
    # seed an entire profile. Explicit editing/baking retains its own workflow.
    return raw,name

# One catalog owns sidebar labels and family membership.
SECTIONS=[
 ('characters','Characters','Profiles, attributes, character slots, attires and roster import/export',('CharProfileTable','CharPro25','CharacterMapping','PlayerDefaultRoster'),()),
 ('moves','Moves & animations','Move settings, animation definitions, reaches and Create-a-move',('BDATA25',),('moves','definitions','clips','preview')),
 ('entrances','Entrances & victories','Entrance and victory templates',('ENTLIST_25','VIC'),()),
 ('arenas','Arenas','Arena slots, scene graphs, graphics and definitions',('ArenaData','ArenaMain2k26','Def'),()),
 ('props','Props','Match props, mappings, positions and the 3D designer',('Props_Config','PROP25','PropAssetMap','PropsPos'),('props',)),
 ('presentation','Presentation','Music, graphics, names, hometowns, nameplates and textures',('MusicList','Movies','Name','Loc','CrowdSigns','MenuAssetData26','NameplateData26','EtcDesignData26','Data_For_Announcer_In_Ring'),('textures',)),
 ('championships','Championships','Belt slots and belt asset mappings',('BAS25','Move25'),()),
 ('teams','Teams & stables','Teams, stables, tag rules and stable nameplates',('TeamsTable','TagRuleData','NameplateStableData'),()),
 ('universe','Universe mode','Universe setup drafts, shared scenarios and native save-file snapshots',(),('universe',)),
 ('mygm','MyGM','Brands, managers, championships and logistics',tuple(f for f,_,s,_ in ROWS if s=='MyGM'),()),
 ('matches','Match setup','Match options, referees, cutscenes, preload and effects',tuple(f for f,_,s,_ in ROWS if s=='Match setup'),()),
 ('files','Files & databases','Game files, CAK archives, asset databases and hashes',(),('files','databases','hash'))]

def sections():
 from .native_workflows import catalog
 modules=catalog()
 return [dict(id=ident,title=title,description=description,families=list(families),
  editors=[dict(family=f,title=t) for f,t,_,_ in ROWS if f in families],tools=list(tools),
  modules=[m['id'] for m in modules if m.get('family') in families or ident=='universe' and m['id']=='UniverseShowsRosterEditor' or ident=='characters' and m['id']!='UniverseShowsRosterEditor' and any(v in m['id'].lower() for v in ('character','superstar','roster','attire','caw','pofo'))])
  for ident,title,description,families,tools in SECTIONS]
