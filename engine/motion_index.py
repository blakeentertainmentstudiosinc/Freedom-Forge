"""Resolve only the clip requested by a preview or Create-a-Move action.

There is deliberately NO global clip-header crawl and NO persistent motion
catalog. Existing CAK filename locations are used to identify a likely native
clip file/collection; only those candidates are opened and verified against the
requested 64-bit clip header ID. Nothing is copied to a source cache.
"""
import copy
import re
import threading
from pathlib import Path
from . import native_clips
from .clip_sources import MOTION_AREA, reference_ids


class MotionIndex:
    def __init__(self, assets):
        self.assets=assets
        self.serial=0
        self.reference=''
        self._hits=[]
        # Every requested native reference owns its own lookup. A second actor
        # must never cancel an in-progress first actor lookup.
        self._reference_states={}
        self._reference_hits={}
        self._reference_versions={}
        self.state=self._empty()

    @staticmethod
    def _empty():
        return {'phase':'idle','sources':0,'indexed':0,'cached':0,
                'clips':0,'errors':[],'mode':'on-demand'}

    def reset(self):
        with self.assets.lock:
            self.serial+=1
            self.reference=''
            self._hits=[]
            self._reference_states.clear()
            self._reference_hits.clear()
            self._reference_versions.clear()
            self.state=self._empty()

    def status(self, reference=None):
        with self.assets.lock:
            result=copy.deepcopy(self._reference_states.get(str(reference),self._empty()) if reference is not None else self.state)
            if self.assets.job['phase']=='scanning':
                if result['phase']=='idle':result['phase']='waiting'
            return result

    def signature(self, row):
        # Only used to validate user-requested exports, not to index clips.
        path=self.assets.path(row['archive'] if row['source']=='cak' else row['path'])
        stat=path.stat()
        codec=''
        if row['source']=='cak' and row.get('compressed'):
            dll=self.assets.oodle_path()
            if dll is not None:
                st=dll.stat();codec=f'{st.st_size}:{st.st_mtime_ns}'
            else:codec='missing-codec'
        return f'headers-v2:{stat.st_size}:{stat.st_mtime_ns}:{codec}'

    def _candidates(self, reference):
        """Use CAK *file location* catalog only; no clip headers are indexed."""
        a=self.assets
        token=str(reference).replace('\\','/').rsplit('/',1)[-1]
        token=re.sub(r'\.clips?$', '',token, flags=re.I)
        num=re.match(r'^(\d{1,6})[a-zA-Z]\d+$',token)
        numeric=int(num.group(1)) if num else None
        options={}
        # Catalog-derived filename and range associations are hints only.
        # Native clip headers remain authoritative and are verified on demand.
        for r in a.clip_locations.lookup_candidates(reference,token,numeric):
            options[(r['source'],r['archive'],r['id'],r['path'])]=r
        def rank(row):
            basename=Path(row['path']).name.casefold()
            wanted=token.casefold()
            full=reference.replace('\\','/').casefold()
            exact=(basename in (wanted+'.clip',wanted+'.clips') or row['path'].replace('\\','/').casefold()==full)
            bracket=bool(re.search(r'\[\s*'+re.escape(wanted)+r'\s*\]',basename))
            area=MOTION_AREA.fullmatch(Path(row['path']).name)
            ranged=bool(area and numeric is not None and int(area.group(1))<=numeric<=int(area.group(2)))
            # Mods can override base clip files, but don't assume an exact
            # basename is the correct clip until its native ID is checked.
            return (0 if exact else 1 if bracket else 2 if ranged else 3,
                    row['bytes'],row['path'].casefold(),row['archive'].casefold())
        ranked=sorted((rank(row),index,row) for index,row in enumerate(options.values()))
        # Only candidates supported by the name or verified numeric range.
        # Never fall back to crawling unrelated motion collections.
        return [row for score,_,row in ranked if score[0]<3][:32]

    def _matching_members(self,row,identities):
        a=self.assets
        signature=self.signature(row);root=a.job['root']
        if a.catalog.motion_signature(row)==(signature,''):
            return [dict(row,index=m['index'],clip_id=m['clip_id'],clip_bytes=m['clip_bytes'],verified=True,match='native-header-id',signature=signature) for m in a.catalog.motion_matches(identities) if (m['source'],m['archive'],m['id'],m['path'])==(row['source'],row.get('archive',''),row.get('id',-1),row['path'])]
        if row['source']=='cak':
            if not row['extractable']:raise ValueError('Clip entry has no local payload')
            data,_=a.cak_download_entry(row['archive'],row['id'])
            if row['path'].lower().endswith('.clips'):
                members=native_clips.collection_info(data,include_clip_fields=False)['rows']
            else:
                info=native_clips.clip_info(data)
                members=[dict(index=-1,clip_id=info['clip_id'],bytes=len(data))]
        elif row['path'].lower().endswith('.clips'):
            # Loose collections are read by header, without reading their
            # payloads. The selected member is loaded for playback later.
            members=native_clips.header_index(a.path(row['path']))
        else:
            path=a.path(row['path'])
            if path.stat().st_size>native_clips.MAX_SIZE:raise ValueError('Clip too large')
            with path.open('rb') as f:head=f.read(160)
            info=native_clips.clip_info(head)
            members=[dict(index=-1,clip_id=info['clip_id'],bytes=path.stat().st_size)]
        if self.signature(row)==signature:a.catalog.save_motion(row,signature,members,expected_root=root)
        return [dict(row,index=m['index'],clip_id=m['clip_id'],clip_bytes=m['bytes'],
                     verified=True,match='native-header-id',signature=signature) for m in members if m['clip_id'] in identities]

    def start(self, reference='', force=False, restart=False):
        """Resolve this reference independently without interrupting another actor.

        File-location hints are used to choose candidates; actual native clip
        header IDs are validated. No full clip crawl or disk payload cache.
        """
        if not reference or not reference_ids(reference):return self.status()
        reference=str(reference)
        a=self.assets
        with a.lock:
            if a.job['root']!=a.manager.db['game_path'] or a.job['phase']!='ready':return self.status(reference)
            old=self._reference_states.get(reference)
            if old and old['phase'] in ('running','ready','not-found') and not (force or restart):
                hits=self._reference_hits.get(reference,[])
                if old['phase']!='ready':return self.status(reference)
                try:
                    if hits and all(self.signature(h)==h.get('signature') for h in hits):return self.status(reference)
                except (ValueError,OSError):pass
            # Keep just a handful of *metadata* lookups (not clip contents) so
            # revisiting a move doesn't re-read its source headers.
            if len(self._reference_states)>=256 and reference not in self._reference_states:
                for prior in list(self._reference_states):
                    if self._reference_states[prior]['phase']!='running':
                        self._reference_states.pop(prior,None)
                        self._reference_hits.pop(prior,None)
                        self._reference_versions.pop(prior,None)
                        break
            version=self._reference_versions.get(reference,0)+1
            self._reference_versions[reference]=version
            serial=self.serial;generation=a.generation;root=a.job['root']
            self.reference=reference
            self._reference_hits.pop(reference,None)
            state={'phase':'running','sources':0,'indexed':0,'cached':0,
                   'clips':0,'errors':[],'mode':'on-demand'}
            self._reference_states[reference]=state
            self.state=state
        identities=set(reference_ids(reference))
        def current():
            return (serial==self.serial and generation==a.generation and
                    root==a.manager.db['game_path'] and
                    self._reference_versions.get(reference)==version)
        def worker():
            try:
                cached=[]
                for hit in a.catalog.motion_matches(identities):
                    try:
                        if self.signature(hit)==hit['signature']:cached.append(hit)
                    except (ValueError,OSError):pass
                if cached:
                    with a.lock:
                        if current():
                            self._reference_hits[reference]=cached
                            state.update(phase='ready',sources=len(cached),indexed=0,cached=len(cached),clips=len(cached))
                    return
                candidates=self._candidates(reference)
                with a.lock:
                    if not current():return
                    state['sources']=len(candidates)
                found=[]
                for row in candidates:
                    with a.lock:
                        if not current():return
                    try:
                        found.extend(self._matching_members(row,identities))
                    except (OSError,ValueError,OverflowError,IndexError) as exc:
                        with a.lock:
                            if current() and len(state['errors'])<12:
                                state['errors'].append({'path':row['path'],'error':str(exc)[:300]})
                    with a.lock:
                        if not current():return
                        state['indexed']+=1
                    if found:break
                with a.lock:
                    if current():
                        self._reference_hits[reference]=found
                        state['clips']=len(found)
                        state['phase']='ready' if found else ('waiting' if a._cak_index['phase'] in ('pending','running') else 'not-found')
            except Exception as exc:
                with a.lock:
                    if current():state.update(phase='error',errors=[{'error':str(exc)[:300]}])
        threading.Thread(target=worker,daemon=True,name='ForgeSelectedClipLookup').start()
        return self.status(reference)

    def matches(self,identities,reference=None):
        # Clip metadata is keyed by requested ADEF reference. Simultaneous
        # attacker and defender requests cannot overwrite each other's hits.
        ids=set(identities)
        with self.assets.lock:
            groups=(self._reference_hits.get(str(reference),[]),) if reference is not None else self._reference_hits.values()
            return [dict(hit) for group in groups for hit in group if hit['clip_id'] in ids]
