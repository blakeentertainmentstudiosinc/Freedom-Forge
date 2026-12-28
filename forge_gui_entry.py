"""Silent GUI entry for Freedom Forge.exe. Any startup crash is logged and shown."""
from pathlib import Path
import ctypes
import os
import runpy
import sys
import traceback

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
LOG = Path(os.environ.get('LOCALAPPDATA', os.environ.get('TEMP', str(ROOT)))) / 'Freedom Forge' / 'logs'

def notify_failure(message):
    try:
        ctypes.windll.user32.MessageBoxW(None, message, 'Freedom Forge', 0x10)
    except Exception:
        pass

if __name__ == '__main__':
    try:
        LOG.mkdir(parents=True, exist_ok=True)
        with (LOG / 'startup.log').open('a', encoding='utf-8', buffering=1) as log:
            sys.stdout = log
            sys.stderr = log
            print('Freedom Forge desktop startup:', ROOT)
            try:
                runpy.run_path(str(ROOT / 'forge_bootstrap.py'), run_name='__main__')
            except BaseException as startup_error:
                traceback.print_exc()
                notify_failure('Freedom Forge could not start.\n\n'+str(startup_error)+'\n\nThe error was written to:\n' + str(LOG / 'startup.log') + '\n\nRun Support\\Diagnose_Freedom_Forge.bat for a detailed report.')
                raise
    except BaseException:
        # No console will appear even if log-file access fails.
        sys.exit(1)
