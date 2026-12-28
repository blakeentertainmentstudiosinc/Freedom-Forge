"""First-party workflows; no CakeView/Tribute/AnimEditor EXE dependency."""
import hashlib
import io
import json
from pathlib import Path
from functools import lru_cache
from zipfile import ZipFile, ZIP_DEFLATED
from engine.workspace import BASE
from engine.mod_manager import relative
from engine.game_data import SCHEMAS

# Explicit, conservative routing: these are *record* editors, not copies of
# the original product's proprietary automation or live game-save features.
FAMILIES={
    'RefereeManager':'RefereeSelect', 'AddArenaSlot':'ArenaData',
    'EditRosterListView':'PlayerDefaultRoster','AddAttire':'CharPro25',
    'AddAttireFREEVERSION':'CharPro25','AddBeltSlot':'Move25',
    'AddCharacterGFX':'Movies','AddCustomNameplate':'NameplateData26',
    'AddMusic':'MusicList','AddToMyGM':'GMModeBrands',
    'AdvancedEditing':'CharProfileTable','AdvancedEditSlot':'CharProfileTable',
    'AdvancedEntranceAttiresFix':'CharPro25','ArenaDefBuilder':'Def',
    'EditArenaTableGFX':'MenuAssetData26','EditSuperstarTableGFX':'MenuAssetData26',
    'GFXManager':'Movies','EditNameplates':'NameplateData26',
    'EditMatchups':'MenuAssetData26','EditPropMaps':'PropAssetMap',
    'EditPreload':'Jptl_Config','RingDefaultEditor':'ArenaMain2k26',
    'ArenaManager':'ArenaData','AttributesEditor':'CharProfileTable',
    'BeltManager':'Move25','EditCharacterMapping':'CharacterMapping',
    'EditFaceTextures':'CharPro25','PofoEditorForm':'CharProfileTable',
    'CrowdSignEditor':'CrowdSigns','MovesetImportExport':'BDATA25',
    'CutsceneIDList':'Cutscene25','EditMusic':'MusicList',
    'EntranceTemplateEditor':'ENTLIST_25','CManagerBackups':'CharProfileTable',
    'CharProfileProEditor':'CharPro25','DefaultMovesetsEditor':'BDATA25',
    'HometownIDListForm':'Loc','DefaultEntVic':'ENTLIST_25',
    'DefaultsImportExport':'ENTLIST_25','HometownManager':'Loc',
    'CharacterManager':'CharProfileTable','VictoryTemplateEditor':'VIC',
    'CreateCharacterSlot':'CharProfileTable','CreateProp':'PROP25',
    'CutsceneEditor':'Cutscene25','EditProps':'PROP25',
    'EditRoster':'PlayerDefaultRoster','Jukebox':'MusicList',
    'PropsMatchEditor':'PROP25','StableManager':'TeamsTable',
    'StableAnnouncerStrings_Manager':'Data_For_Announcer_In_Ring',
    'StableNameplates':'NameplateStableData','TeamManager':'TeamsTable',
    'MergeRosterFiles':'PlayerDefaultRoster','UndergroundSpectatorsEdit':'ArenaData',
    'PropsConfigManager':'Props_Config','PropsManager':'PROP25',
    'Locker':'CharProfileTable',
    'MyGM_Belts':'GMModeBeltsData','MyGM_Managers':'GMModeManagers',
    'MyGM_Brands':'GMModeBrands','MyGM_Logistics':'GMModeLogisticsData',
    'MyGM_Manager':'GMModeManagers','SDBUpdate':None,
    'WizardCharacters':'CharProfileTable',
}
MOVE_TOOLS={'MoveDataBackup','MoveDataAddNew','MoveProfileEditor','MoveDataEditor','SlotReplacer'}
NO_LIVE={'CAWEditor','CommentaryTeamReplacer','DraftLiveManager','zGameSave_EntranceData',
         'zGameSave_Movesets','zGameSave_Attributes','zGameSave_BulkOperations',
         'zGameSave_CawEditor','zGameSaveEditorHub','DraftAuto'}

@lru_cache(maxsize=1)
def _catalog_snapshot():
    modules=json.loads((BASE/'catalogs/tribute_capabilities.json').read_text())
    result=[]
    for mod in modules:
        ident=mod['module'];family=FAMILIES.get(ident)
        if ident=='UniverseShowsRosterEditor':kind='universe';target='Universe mode'
        elif ident in MOVE_TOOLS:kind='moves';target='Move workshop'
        elif ident=='GenerateHash':kind='hash';target='Hash calculator'
        elif ident=='SDBUpdate':kind='database';target='Asset databases'
        elif family in SCHEMAS:kind='records';target=family
        elif ident in NO_LIVE:kind='not-implemented';target=None
        else:kind='not-implemented';target=None
        result.append({'id':ident,'title':mod['title'],'kind':kind,'family':family if kind=='records' else None,
                       'target':target,'methods':len(mod['methods']),
                       'scope':('Setup drafts and exact native-file snapshots; native Universe save compilation is not available.' if kind=='universe' else 'Native record editing only. Cross-file automation may still be missing.' if kind=='records'
                           else 'Native editing' if kind in ('moves','database','hash')
                           else 'Not available natively; game-save/live formats or related files are unverified.')})
    return tuple(result)

def catalog():
    # A caller may mutate the returned list; keep the shared catalog immutable.
    return [dict(item) for item in _catalog_snapshot()]

def export_bakeme(manager):
    """Export a reproducible source ZIP, deliberately *not* a CAK archive."""
    with manager.lock:
        stage=manager.bake_sources()
        conflicts=stage['conflicts']
        folder=Path(stage['folder'])
        if not stage['files']:raise ValueError('Extract workshop sources or enable a source package before exporting')
        entries=[];total=0
        for source in sorted(folder.rglob('*')):
            if source.is_dir():continue
            target=relative(source.relative_to(folder).as_posix())
            if not source.is_file() or source.is_symlink():raise ValueError('Missing or unsafe source file')
            data_size=source.stat().st_size;total+=data_size
            if total>256*1024*1024:raise ValueError('BakeMe source export exceeds 256 MB')
            entries.append((target,source,hashlib.sha256(source.read_bytes()).hexdigest()))
        out=io.BytesIO();manifest={'format':'ringside-forge-bakeme','version':1,
            'not_a_cak':True,'file_count':len(entries), 'conflicts':conflicts,'files':[]}
        with ZipFile(out,'w',ZIP_DEFLATED,compresslevel=3) as dest:
            for target,source,expected_hash in entries:
                payload=source.read_bytes();actual_hash=hashlib.sha256(payload).hexdigest()
                if actual_hash!=expected_hash:raise ValueError('A staged source changed while exporting: '+target)
                dest.writestr('BakeMe/'+target,payload)
                manifest['files'].append({'path':target,'bytes':len(payload),'sha256':actual_hash})
            dest.writestr('forge-bakeme-manifest.json',json.dumps(manifest,indent=2))
        return out.getvalue()
