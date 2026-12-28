"""Install the bundled x64 proxy and supplied CakeHook plugins with Forge rollback."""
import io,json,os,struct,subprocess
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from engine.workspace import BASE
from engine.mod_manager import digest

FILES={'dinput8.dll':'dinput8.dll','cakehook.dlp':'plugins/cakehook.dlp','mod_menu.dlp':'plugins/mod_menu.dlp'}

def require_closed_game():
    if os.name=='nt':
        r=subprocess.run(['tasklist','/FI','IMAGENAME eq WWE2K26_x64.exe','/FO','CSV','/NH'],capture_output=True,text=True,creationflags=0x08000000,timeout=10)
        if r.returncode:raise ValueError('Could not check whether WWE 2K26 is running')
        if 'wwe2k26_x64.exe' in r.stdout.casefold():raise ValueError('Close WWE 2K26 before changing mods or the loader')

def validate_dll(raw):
    if raw[:2]!=b'MZ' or len(raw)<64:raise ValueError('Loader file is not a Windows DLL')
    pe=struct.unpack_from('<I',raw,60)[0]
    if pe+24>len(raw) or raw[pe:pe+4]!=b'PE\0\0' or struct.unpack_from('<H',raw,pe+4)[0]!=0x8664 or not struct.unpack_from('<H',raw,pe+22)[0]&0x2000:raise ValueError('Loader must be an x64 Windows DLL')

def install_loader(manager):
    require_closed_game()
    root=Path(manager.db['game_path']) if manager.db['game_path'] else None
    if root is None or not (root/'WWE2K26_x64.exe').is_file():raise ValueError('Connect the WWE 2K26 folder containing WWE2K26_x64.exe')
    folder=BASE/'resources/mod_loader';manifest=json.loads((folder/'manifest.json').read_text())
    output=io.BytesIO();mappings=[]
    with ZipFile(output,'w',ZIP_DEFLATED) as z:
        for source,target in FILES.items():
            p=folder/source
            if digest(p)!=manifest['sha256'][source]:raise ValueError('Bundled loader content changed: '+source)
            raw=p.read_bytes();validate_dll(raw);z.writestr(target,raw);mappings.append({'source':target,'target':target})
        z.writestr('forge-mod.json',json.dumps({'name':'Freedom Forge game loader','files':mappings}))
    with manager.lock:
        old=manager.db.get('loader_package');package=manager.import_zip(output.getvalue(),'Forge_Loader.zip')
        manager.db['loader_package']=package['id']
        try:result=manager.deploy()
        except Exception:
            if old:manager.db['loader_package']=old
            else:manager.db.pop('loader_package',None)
            manager.save();raise
        (root/'mods').mkdir(exist_ok=True)
        return {'installed':list(FILES.values()),'deployment':result,'game_load_tested':False}
