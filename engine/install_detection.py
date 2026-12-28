"""Read installed game locations without scanning whole disks."""
import os
import json
import re
import subprocess
from pathlib import Path

def vdf(text):
    tokens=[]
    for m in re.finditer(r'"(?:\\.|[^"\\])*"|//[^\r\n]*|[{}]',text):
        t=m.group()
        if t.startswith('//'):continue
        tokens.append(re.sub(r'\\(["\\])',r'\1',t[1:-1]) if t.startswith('"') else t)
    cursor=0
    def read():
        nonlocal cursor
        out={}
        while cursor<len(tokens):
            key=tokens[cursor];cursor+=1
            if key=='}':return out
            if cursor==len(tokens):break
            value=tokens[cursor];cursor+=1
            out[key]=read() if value=='{' else value
        return out
    return read()

def valid(root):
    try:return any(p.is_file() and p.name.casefold() in ('wwe2k26_x64.exe','wwe2k26.exe') for p in Path(root).iterdir())
    except (OSError,ValueError):return False

def steam_games(steam):
    steam=Path(steam);libs=[steam]
    file=steam/'steamapps/libraryfolders.vdf'
    try:
        folders=vdf(file.read_text(encoding='utf-8-sig'))
        folders=folders.get('libraryfolders',folders.get('LibraryFolders',folders))
        for key,value in folders.items():
            if key.isdigit():libs.append(Path(value['path'] if isinstance(value,dict) else value))
    except (OSError,ValueError,KeyError):pass
    result=[]
    for library in dict.fromkeys(libs):
        apps=library/'steamapps'
        for manifest in apps.glob('appmanifest_*.acf'):
            try:
                app=vdf(manifest.read_text(encoding='utf-8-sig')).get('AppState',{})
                if 'wwe' in app.get('name','').casefold() and '2k26' in app.get('name','').casefold():
                    result.append(apps/'common'/app['installdir'])
            except (OSError,ValueError,KeyError):pass
        result.append(apps/'common/WWE 2K26')
    return result

def discover(saved=''):
    # A configured, valid game root is already an explicit user choice. Return
    # it immediately instead of spawning PowerShell and walking Steam libraries
    # on every Forge launch.
    if saved and valid(saved):
        path=str(Path(saved).expanduser().resolve())
        return {'phase':'found','selected':path,
                'candidates':[{'path':path,'source':'saved folder','priority':0}],
                'message':'Using the saved WWE 2K26 folder.'}
    candidates=[];seen=set()
    def add(path,source,priority):
        if not path:return
        p=Path(path).expanduser().resolve();key=str(p).casefold()
        if key not in seen and valid(p):seen.add(key);candidates.append({'path':str(p),'source':source,'priority':priority})
    add(os.environ.get('RINGSIDE_FORGE_GAME'),'environment',0)
    steam=[]
    if os.name=='nt':
        try:
            result=subprocess.run(['powershell.exe','-NoProfile','-Command',"Get-CimInstance Win32_Process | Where-Object {$_.Name -match '^WWE2K26.*\\.exe$'} | Select-Object -ExpandProperty ExecutablePath | ConvertTo-Json -Compress"],capture_output=True,text=True,timeout=8,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            paths=json.loads(result.stdout) if result.stdout.strip() else []
            for path in paths if isinstance(paths,list) else [paths]:
                if path:add(Path(path).parent,'running game',1)
        except (OSError,ValueError,subprocess.SubprocessError):pass
        import winreg
        for hive,key,value in [(winreg.HKEY_CURRENT_USER,r'Software\Valve\Steam','SteamPath'),(winreg.HKEY_LOCAL_MACHINE,r'SOFTWARE\WOW6432Node\Valve\Steam','InstallPath')]:
            try:
                with winreg.OpenKey(hive,key) as k:steam.append(winreg.QueryValueEx(k,value)[0])
            except OSError:pass
        for base in ('PROGRAMFILES(X86)','PROGRAMFILES'):
            if os.environ.get(base):steam.append(Path(os.environ[base])/'Steam')
        for hive in (winreg.HKEY_LOCAL_MACHINE,winreg.HKEY_CURRENT_USER):
            for key in (r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall',r'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall'):
                try:
                    with winreg.OpenKey(hive,key) as parent:
                        for i in range(winreg.QueryInfoKey(parent)[0]):
                            try:
                                with winreg.OpenKey(parent,winreg.EnumKey(parent,i)) as item:
                                    name=winreg.QueryValueEx(item,'DisplayName')[0]
                                    if 'wwe' in name.casefold() and '2k26' in name.casefold():add(winreg.QueryValueEx(item,'InstallLocation')[0],'installation metadata',4)
                            except OSError:pass
                except OSError:pass
    else:steam.extend([Path.home()/'.steam/steam',Path.home()/'.local/share/Steam'])
    add(saved,'saved folder',2)
    for library in steam:
        for path in steam_games(library):add(path,'Steam library',3)
    candidates.sort(key=lambda item:(item['priority'],item['path'].casefold()))
    selected=candidates[0]['path'] if candidates else ''
    return {'phase':'found' if selected else 'missing','selected':selected,'candidates':candidates,
            'message':'Game installation found' if selected else 'Choose your game folder in Game assets to load its data.'}
