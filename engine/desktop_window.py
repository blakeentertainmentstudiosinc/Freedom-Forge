"""Host the local editor in a native Windows window."""
import os
import subprocess
from pathlib import Path
from engine.workspace import BASE

def open_window(url, storage):
    if os.name != 'nt':
        raise RuntimeError('The desktop window needs Windows. Use --no-browser for diagnostic server mode.')
    shell=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    # A short compiler/preflight step may run through PowerShell, but the
    # persistent GUI is a standalone EXE, so Task Manager shows Freedom Forge.
    silent=getattr(subprocess,'CREATE_NO_WINDOW',0)
    session_id=str(os.getpid())
    desktop_exe=BASE/'desktop'/f'Freedom Forge-session-{session_id}.exe'
    result=subprocess.run([str(shell),'-NoProfile','-STA','-ExecutionPolicy','Bypass',
        '-File',str(BASE/'desktop/Launch_Window.ps1'),'-AppUrl',url,
        '-StoragePath',str(storage),'-SessionId',session_id,'-CompileOnly'],creationflags=silent)
    if result.returncode:
        raise RuntimeError('The Freedom Forge desktop host could not be compiled. Run TEST_DESKTOP_COMPILER.bat for details.')
    if not desktop_exe.is_file():
        raise RuntimeError('The desktop host compiler did not create Freedom Forge.exe.')
    try:
        result=subprocess.run([str(desktop_exe),url,str(storage),str(BASE)],creationflags=silent)
    finally:
        try:desktop_exe.unlink(missing_ok=True)
        except OSError:pass
    if result.returncode:
        raise RuntimeError('The Freedom Forge desktop window exited with an error. See the diagnostic log.')
