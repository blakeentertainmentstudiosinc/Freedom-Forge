"""Use header-confirmed installed motion as create-a-move source material."""
from pathlib import Path
import time
from .clip_sources import reference_ids
from . import native_clips

def read_reference(assets,reference,timeout=20):
    identities=reference_ids(reference)
    if not identities:raise ValueError('Choose a valid native clip reference')
    assets.motion_index.start(reference)
    # Create-a-Move may request a source without first opening Preview.
    # Wait for this single on-demand lookup (never a global clip crawl).
    deadline=time.monotonic()+max(1,min(20,float(timeout)))
    hits=assets.motion_index.matches(identities,reference=reference)
    while not hits and time.monotonic()<deadline:
        phase=assets.motion_index.status(reference)['phase']
        if phase in ('not-found','error'):break
        if phase=='waiting':assets.motion_index.start(reference)
        time.sleep(.08)
        hits=assets.motion_index.matches(identities,reference=reference)
    if not hits:
        state=assets.motion_index.status(reference)
        issues=state.get('errors') or []
        reason='; '.join(str(item.get('error','')) for item in issues[:2] if item.get('error'))
        if reason:
            raise ValueError('Unable to load the selected animation from the game: '+reason)
        if state.get('phase') in ('running','waiting'):
            raise ValueError('The requested animation is still being located. Please retry Preview Animation.')
        raise ValueError('This animation was not found in its matching native clip sources. Its ADEF reference may not have an installed clip; select another move part or verify your game CAKs.')
    row=hits[0]
    if row['source']=='cak':
        raw,name=assets.cak_download_entry(row['archive'],row['id'])
        if row['index']>=0:raw=native_clips.extract_clip(raw,row['index'])
    elif row['index']>=0:
        raw=native_clips.read_collection_member(assets.path(row['path']),row['index'])
    else:
        raw,_=assets.read(row['path'])
    if native_clips.clip_info(raw)['clip_id'] not in identities:raise ValueError('Clip identity changed; refresh the catalog')
    return raw,reference+'.clip'
