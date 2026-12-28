"""Application-wide pane widths; NOT mod-profile or game-asset cache data."""
import json
import os
import re
from pathlib import Path

NAME = re.compile(r'^[a-z][a-z0-9_-]{0,63}$')

def _path(directory):
    return Path(directory)/'layout_preferences.json'

def load(directory):
    try:
        raw=json.loads(_path(directory).read_text('utf-8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw,dict):return {}
    return {k:int(v) for k,v in raw.items() if isinstance(k,str) and NAME.fullmatch(k)
            and type(v) is int and 160<=v<=1800}

def save(directory,preferences):
    if not isinstance(preferences,dict) or len(preferences)>40:
        raise ValueError('Invalid application layout settings')
    out={}
    for key,value in preferences.items():
        if not isinstance(key,str) or not NAME.fullmatch(key) or type(value) is not int or not 160<=value<=1800:
            raise ValueError('Invalid pane dimension')
        out[key]=value
    target=_path(directory);target.parent.mkdir(parents=True,exist_ok=True)
    temporary=target.with_suffix('.tmp')
    temporary.write_text(json.dumps(out,indent=2),'utf-8')
    os.replace(temporary,target)
    return out
