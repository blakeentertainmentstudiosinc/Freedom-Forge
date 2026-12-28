#!/usr/bin/env python3
"""Freedom Forge isolated-Python startup, independent of python313._pth."""
import os
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parent
ENGINE = ROOT / 'engine' / 'workspace.py'
if not ENGINE.is_file():
    raise SystemExit('Freedom Forge installation is incomplete: engine/workspace.py is missing. Extract the complete ZIP.')
# Windows embeddable Python may ignore both cwd and the script directory for -c
# and normal ._pth rules. Add the verified app directory, never a game directory.
sys.path[:] = [str(ROOT)] + [p for p in sys.path if os.path.normcase(os.path.abspath(p)) != os.path.normcase(str(ROOT))]
os.chdir(ROOT)
# Overlay updates must never reuse bytecode from an earlier release.
preflight=runpy.run_path(str(ROOT / 'update_preflight.py'))
preflight['prepare_update_runtime'](ROOT)


if len(sys.argv) > 1 and sys.argv[1] == '--self-test':
    import engine.workspace
    import engine.native_media
    import engine.native_workflows
    from engine.workspace import BASE
    assert BASE.resolve() == ROOT
    for relative in ('forge.py', 'web/index.html', 'engine/startup.py'):
        if not (ROOT / relative).is_file():
            raise SystemExit('Required application asset is missing: ' + relative)
    print('Freedom Forge launch preflight: OK')
    print('Engine:', engine.workspace.__file__)
    print('Python:', sys.version.split()[0])
    print('Application:', ROOT)
else:
    runpy.run_path(str(ROOT / 'forge.py'), run_name='__main__')
