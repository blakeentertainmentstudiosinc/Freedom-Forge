"""Low-overhead installed clip LOCATION catalog.

Built after the CAM JSFB and main ADEF are ready. Reads only SQLite
filenames/CAK directory offsets (already obtained by CAK catalog discovery),
never extracts, decompresses, enumerates embedded .clips members or creates
persistent copies of animation data. Exact native clip identity is verified
only when Preview Animation or Create-a-Move opens a selected clip.
"""
import copy
import gzip
import hashlib
import json
import re
import threading
from pathlib import Path

AREA = re.compile(r'^MotionArea_(\d+)_(\d+)\.clips$', re.I)
NATIVE = re.compile(r'^(\d{1,6})[a-d]\d+$', re.I)
HEX = re.compile(r'\[\s*([0-9a-f]{16})\s*\]', re.I)
CACHE_VERSION = 1

class ClipLocationCatalog:
    def __init__(self, assets):
        self.assets = assets
        self.cache_path = assets.manager.directory / 'clip_locations.json.gz'
        self.serial = 0
        self.records = []
        self.links = {}
        self.by_name = {}
        self.ranged = []
        self.state = {'phase':'idle', 'files':0, 'references':0, 'linked':0,
                      'extracted_bytes':0, 'verified_members':0,
                      'note':'Clip IDs inside collections are verified only during playback.'}

    def reset(self):
        with self.assets.lock:
            self.serial += 1
            self.records = []
            self.links = {}
            self.by_name = {}
            self.ranged = []
            self.state = {'phase':'idle', 'files':0, 'references':0, 'linked':0,
                          'extracted_bytes':0, 'verified_members':0,
                          'note':'Only CAK directory filenames are cataloged.'}

    def status(self):
        with self.assets.lock:
            return copy.deepcopy(self.state)

    def start(self, references=()):
        a = self.assets
        with a.lock:
            if a.job['phase'] != 'ready' or a._cak_index['phase'] != 'ready' or a.job['root'] != a.manager.db['game_path']:
                return self.status()
            self.serial += 1
            serial, generation, root = self.serial, a.generation, a.job['root']
            self.state = {'phase':'running', 'files':0, 'references':0, 'linked':0,
                          'extracted_bytes':0, 'verified_members':0,
                          'note':'Indexing file locations only; no clip payloads read.'}
        refs = tuple(dict.fromkeys(str(ref).strip() for ref in references if isinstance(ref,str) and ref.strip()))

        def current():
            return serial == self.serial and generation == a.generation and root == a.manager.db['game_path']

        def fingerprint(db):
            digest=hashlib.sha256(root.encode('utf-8'))
            for row in db.execute('SELECT path,size,mtime,error FROM archives ORDER BY path'):
                digest.update(repr(row).encode('utf-8'))
            for row in db.execute('SELECT path,bytes FROM loose ORDER BY path'):
                digest.update(repr(row).encode('utf-8'))
            return digest.hexdigest()

        def read_cache(key):
            try:
                cached=json.loads(gzip.decompress(self.cache_path.read_bytes()))
                if cached.get('version')==CACHE_VERSION and cached.get('root')==root and cached.get('fingerprint')==key:
                    return cached['rows']
            except (OSError,ValueError,EOFError,KeyError,TypeError):
                pass
            return None

        def write_cache(key,rows):
            document={'version':CACHE_VERSION,'root':root,'fingerprint':key,'rows':rows}
            packed=gzip.compress(json.dumps(document,separators=(',',':')).encode('utf-8'),mtime=0)
            temporary=self.cache_path.with_name(self.cache_path.name+'.tmp')
            try:
                temporary.write_bytes(packed)
                temporary.replace(self.cache_path)
            except OSError:
                try:temporary.unlink(missing_ok=True)
                except OSError:pass

        def worker():
            try:
                keys = ('source','archive','id','path','bytes','compressed','extractable')
                with a.catalog.connect() as db:
                    key=fingerprint(db)
                    entries=read_cache(key)
                    if entries is None:
                        found=list(db.execute("""SELECT 'cak',archive,id,path,bytes,compressed,extractable
                            FROM entries WHERE extractable=1 AND
                            (lower(path) LIKE '%.clip' OR lower(path) LIKE '%.clips')
                            UNION ALL SELECT 'loose','',-1,path,bytes,0,1 FROM loose
                            WHERE lower(path) LIKE '%.clip' OR lower(path) LIKE '%.clips'"""))
                        entries=[dict(zip(keys,row)) for row in found]
                        write_cache(key,entries)
                # Multiple archives can supply identically named sources. Keep
                # alternatives so the selected mod's file can still be chosen.
                exact, ranged = {}, []
                for row in entries:
                    name = Path(row['path'].replace('\\','/')).name
                    stem = name.rsplit('.',1)[0].casefold()
                    exact.setdefault(stem,[]).append(row)
                    alias = HEX.search(name)
                    if alias:exact.setdefault(alias.group(1).casefold(),[]).append(row)
                    area = AREA.fullmatch(name)
                    if area:ranged.append((int(area.group(1)),int(area.group(2)),row))
                for group in exact.values():
                    group.sort(key=lambda r:(r['source']!='cak',r['bytes'],r['archive'].casefold(),r['path'].casefold()))
                links={};associated=0
                for ref in refs:
                    token=ref.replace('\\','/').rsplit('/',1)[-1]
                    stem=re.sub(r'\.clips?$', '',token,flags=re.I).casefold()
                    hit=list(exact.get(stem,()))
                    numeric=NATIVE.fullmatch(stem)
                    if numeric:
                        number=int(numeric.group(1))
                        hit.extend(row for lo,hi,row in ranged if lo<=number<=hi)
                    if hit:
                        seen=set();unique=[]
                        for row in hit:
                            key=(row['source'],row['archive'],row['id'],row['path'])
                            if key not in seen:unique.append(row);seen.add(key)
                            if len(unique)>=16:break
                        links[ref]=unique;associated+=1
                with a.lock:
                    if current():
                        self.records=entries
                        self.links=links
                        self.by_name=exact
                        self.ranged=ranged
                        self.state.update(phase='ready',files=len(entries),references=len(refs),linked=associated,
                                          note='CAK/loose file locations and probable ADEF links ready. Embedded collection IDs are not yet verified; playback loads only the selected clip.')
            except Exception as exc:
                with a.lock:
                    if current():self.state.update(phase='error',error=str(exc)[:400])
        threading.Thread(target=worker,daemon=True,name='ForgeClipLocationCatalog').start()
        return self.status()

    def candidates(self,reference):
        """Unverified location suggestions only. Preview still checks native IDs."""
        with self.assets.lock:
            return [dict(r) for r in self.links.get(reference,())]

    def lookup_candidates(self,reference,token,numeric=None):
        """Use the catalog-derived filename index without repeating broad SQL searches."""
        with self.assets.lock:
            candidates=list(self.links.get(reference,()))
            name=Path(str(token).replace('\\','/')).name.casefold()
            candidates.extend(self.by_name.get(name,()))
            candidates.extend(self.by_name.get(name+'.clip',()))
            candidates.extend(self.by_name.get(name+'.clips',()))
            if numeric is not None:
                candidates.extend(row for low,high,row in self.ranged if low<=numeric<=high)
            unique={ (row['source'],row.get('archive',''),row.get('id',-1),row['path']):dict(row)
                     for row in candidates }
            return list(unique.values())

    def listing(self,query='',offset=0):
        if not isinstance(query,str) or len(query)>256 or type(offset)!=int or not 0<=offset<=10000000:
            raise ValueError('Invalid clip catalog search')
        with self.assets.lock:
            rows=self.records
            matched=[r for r in rows if query.casefold() in r['path'].casefold()] if query else rows
            return dict(status=self.status(),total=len(matched),offset=offset,
                        rows=[dict(r) for r in matched[offset:offset+100]])
