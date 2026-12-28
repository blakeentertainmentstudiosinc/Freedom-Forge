"""Persistent, read-only-on-game searchable CAK content catalog.

The SQLite cache is stored under Forge user_data, never in the game install.
Original CAKs are opened for reading only. Cache entries are invalidated by
archive size and nanosecond mtime, and scoped to the selected game root.
"""
import sqlite3
import copy
import threading
from collections import OrderedDict
from pathlib import Path

VERSION = '2'

class _ClosingSQLiteConnection(sqlite3.Connection):
    """sqlite3's normal context manager commits but does NOT close the file.

    Forge's file browser and background indexers open many short-lived
    catalog queries. Ensure Windows file handles and WAL readers are released
    as soon as each query ends, without changing existing connection callers.
    """
    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type,exc_value,traceback)
        finally:
            self.close()

class CatalogStore:
    def __init__(self, user_dir):
        self._browse_lock=threading.RLock()
        self._browse_epoch=0
        self._browse_results=OrderedDict()
        self.path = Path(user_dir) / 'game_file_catalog.sqlite3'
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''
            CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS archives(
                path TEXT PRIMARY KEY, size INTEGER NOT NULL, mtime INTEGER NOT NULL,
                count INTEGER NOT NULL, error TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS entries(
                archive TEXT NOT NULL, id INTEGER NOT NULL, path TEXT NOT NULL,
                type TEXT NOT NULL, bytes INTEGER NOT NULL, hash TEXT NOT NULL,
                extractable INTEGER NOT NULL, compressed INTEGER NOT NULL,
                PRIMARY KEY(archive,id));
            CREATE INDEX IF NOT EXISTS idx_entries_path ON entries(path COLLATE NOCASE);
            CREATE INDEX IF NOT EXISTS idx_entries_archive ON entries(archive);
            CREATE INDEX IF NOT EXISTS idx_entries_hash ON entries(hash);
            CREATE TABLE IF NOT EXISTS loose(path TEXT PRIMARY KEY, category TEXT NOT NULL,
                bytes INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS motion_sources(
                source TEXT NOT NULL, archive TEXT NOT NULL, entry_id INTEGER NOT NULL,
                path TEXT NOT NULL, signature TEXT NOT NULL, error TEXT NOT NULL,
                PRIMARY KEY(source,archive,entry_id,path));
            CREATE TABLE IF NOT EXISTS motion_members(
                source TEXT NOT NULL, archive TEXT NOT NULL, entry_id INTEGER NOT NULL,
                path TEXT NOT NULL, member INTEGER NOT NULL, clip_id TEXT NOT NULL,
                offset INTEGER NOT NULL, bytes INTEGER NOT NULL,
                PRIMARY KEY(source,archive,entry_id,path,member));
            CREATE INDEX IF NOT EXISTS idx_motion_identity ON motion_members(clip_id);
            ''')

    def invalidate_browse(self):
        with self._browse_lock:
            self._browse_epoch+=1
            self._browse_results.clear()

    def connect(self):
        db = sqlite3.connect(str(self.path), timeout=30, factory=_ClosingSQLiteConnection)
        db.execute('PRAGMA busy_timeout=30000')
        return db

    def select_root(self, root):
        self.invalidate_browse()
        with self.connect() as db:
            old = db.execute("SELECT value FROM meta WHERE key='root'").fetchone()
            version = db.execute("SELECT value FROM meta WHERE key='version'").fetchone()
            if old != (str(root),) or version != (VERSION,):
                db.execute('DELETE FROM entries')
                db.execute('DELETE FROM archives')
                db.execute('DELETE FROM loose')
                db.execute('DELETE FROM motion_sources')
                db.execute('DELETE FROM motion_members')
                db.execute("INSERT OR REPLACE INTO meta VALUES ('root',?)", (str(root),))
                db.execute("INSERT OR REPLACE INTO meta VALUES ('version',?)", (VERSION,))

    def update_loose(self, root, rows):
        self.invalidate_browse()
        self.select_root(root)
        with self.connect() as db:
            db.execute('DELETE FROM loose')
            db.executemany('INSERT INTO loose VALUES (?,?,?)',
                           ((r['path'],r['category'],r['bytes']) for r in rows))
            db.execute("DELETE FROM motion_sources WHERE source='loose' AND path NOT IN (SELECT path FROM loose)")
            db.execute("DELETE FROM motion_members WHERE source='loose' AND path NOT IN (SELECT path FROM loose)")

    def forget_absent(self, names):
        self.invalidate_browse()
        with self.connect() as db:
            current = [r[0] for r in db.execute('SELECT path FROM archives')]
            for path in current:
                if path not in names:
                    db.execute('DELETE FROM entries WHERE archive=?',(path,))
                    db.execute('DELETE FROM archives WHERE path=?',(path,))
                    db.execute("DELETE FROM motion_sources WHERE source='cak' AND archive=?",(path,))
                    db.execute("DELETE FROM motion_members WHERE source='cak' AND archive=?",(path,))

    def archive_entry(self, archive, index, expected_root):
        """Return a catalog member only for the selected game and known archive.

        The caller validates the actual archive stat before using cached bytes.
        """
        with self.connect() as db:
            selected=db.execute("SELECT value FROM meta WHERE key='root'").fetchone()
            if selected != (str(expected_root),):return None
            row=db.execute('''SELECT e.path,e.bytes,e.hash,e.extractable,a.size,a.mtime
                              FROM entries e JOIN archives a ON e.archive=a.path
                              WHERE e.archive=? AND e.id=? AND a.error='' ''',
                           (archive,index)).fetchone()
        if not row:return None
        return dict(zip(('path','bytes','hash','extractable','archive_size','archive_mtime'),row))

    def lightweight_archive(self, archive):
        """Return cached CAK *directory metadata* from the persistent catalog.

        No FDIR decryption and no asset payload reads. Native archive operations
        (extract, inject and validation) still use the authoritative CAK reader.
        Caller MUST first verify the live CAK size/mtime against archive metadata.
        """
        with self.connect() as db:
            stored=db.execute('SELECT count,error FROM archives WHERE path=?',(archive,)).fetchone()
            if stored is None or stored[1]:return None
            records=db.execute("SELECT id,path,type,bytes,hash,extractable,compressed FROM entries WHERE archive=? ORDER BY id",(archive,)).fetchall()
        # Avoid ever representing a partially indexed or damaged archive as a
        # successful empty folder (including an interrupted SQLite update).
        if len(records)!=stored[0]:return None
        files=[{'id':i,'name':path,'type':kind,'expandedSize':size,'hash':h,
                'extractable':bool(extractable),'compressed':bool(compressed)}
               for i,path,kind,size,h,extractable,compressed in records]
        return {'archiveName':Path(archive).name,'files':files}

    def signature_matches(self, name, size, mtime):
        with self.connect() as db:
            return db.execute('SELECT size,mtime,error FROM archives WHERE path=?',(name,)).fetchone() == (size,mtime,'')

    def save_archive(self, name, size, mtime, entries):
        self.invalidate_browse()
        with self.connect() as db:
            db.execute('DELETE FROM entries WHERE archive=?',(name,))
            db.execute("DELETE FROM motion_sources WHERE source='cak' AND archive=?",(name,))
            db.execute("DELETE FROM motion_members WHERE source='cak' AND archive=?",(name,))
            db.executemany('INSERT INTO entries VALUES (?,?,?,?,?,?,?,?)',
                ((name,r['id'],r['name'],str(r.get('type','')),int(r.get('expandedSize',0)),
                  str(r.get('hash','')),int(r['extractable']),int(r['compressed'])) for r in entries))
            db.execute('INSERT OR REPLACE INTO archives VALUES (?,?,?,?,?)',(name,size,mtime,len(entries),''))

    def save_error(self, name, size, mtime, reason):
        self.invalidate_browse()
        with self.connect() as db:
            db.execute('DELETE FROM entries WHERE archive=?',(name,))
            db.execute("DELETE FROM motion_sources WHERE source='cak' AND archive=?",(name,))
            db.execute("DELETE FROM motion_members WHERE source='cak' AND archive=?",(name,))
            db.execute('INSERT OR REPLACE INTO archives VALUES (?,?,?,?,?)',(name,size,mtime,0,str(reason)[:200]))

    def count(self):
        with self.connect() as db:
            return db.execute('SELECT COUNT(*) FROM entries').fetchone()[0]

    def search(self, query='', offset=0, limit=100, category='', source='all'):
        if not isinstance(query,str) or len(query)>256 or type(offset)!=int or not 0<=offset<=10000000:
            raise ValueError('Invalid game asset search')
        if source not in ('all','cak','loose') or category not in ('','Motion','Animation definitions','Game data','Model','Texture','Archive','Other'):
            raise ValueError('Invalid asset filters')
        # Preserve literal %, _, and backslashes in user search terms.
        pattern = '%' + query.replace('\\','\\\\').replace('%','\\%').replace('_','\\_') + '%'
        parts=[]; args=[]
        if source != 'loose':
            parts.append("SELECT path,archive,id,type,bytes,hash,extractable,compressed,'cak' AS source FROM entries")
        if source != 'cak':
            parts.append("SELECT path,'' AS archive,-1 AS id,category AS type,bytes,'' AS hash,1 AS extractable,0 AS compressed,'loose' AS source FROM loose")
        full=' UNION ALL '.join(parts)
        cond=['(path LIKE ? ESCAPE \'\\\' COLLATE NOCASE OR hash LIKE ? ESCAPE \'\\\' COLLATE NOCASE)']
        args.extend([pattern,pattern])
        if category:
            if category=='Motion': cond.append("(lower(path) LIKE '%.clip' OR lower(path) LIKE '%.clips' OR lower(path) LIKE '%.anm' OR lower(path) LIKE '%.anms')")
            elif category=='Animation definitions':cond.append("lower(path) LIKE '%.adefs'")
            elif category=='Game data':cond.append("lower(path) LIKE '%.jsfb'")
            elif category=='Model':cond.append("(lower(path) LIKE '%.mdl' OR lower(path) LIKE '%.mcd' OR lower(path) LIKE '%.glb' OR lower(path) LIKE '%.gltf' OR lower(path) LIKE '%.fbx' OR lower(path) LIKE '%.obj')")
            elif category=='Texture':cond.append("(lower(path) LIKE '%.tex' OR lower(path) LIKE '%.dds')")
            elif category=='Archive':cond.append("lower(path) LIKE '%.cak'")
            elif category=='Other':cond.append("lower(path) NOT LIKE '%.clip' AND lower(path) NOT LIKE '%.clips' AND lower(path) NOT LIKE '%.adefs' AND lower(path) NOT LIKE '%.jsfb'")
        where=' AND '.join(cond)
        with self.connect() as db:
            sql=f'SELECT * FROM ({full}) WHERE {where}'
            total=db.execute('SELECT COUNT(*) FROM ('+sql+')',args).fetchone()[0]
            rows=db.execute(sql+' ORDER BY path COLLATE NOCASE,source LIMIT ? OFFSET ?',(*args,limit,offset)).fetchall()
        keys=('path','archive','id','type','bytes','hash','extractable','compressed','source')
        return {'total':total,'offset':offset,'rows':[dict(zip(keys,r)) for r in rows]}

    def browse_directory(self, folder='', query='', offset=0, limit=100, category='', source='all'):
        """Folder-oriented view of the existing location index; no game payloads read.

        A blank query lists immediate subfolders and files. Nonblank searches
        recurse only inside the selected folder, so results retain a location.
        Folder names are virtual; no directories or caches are materialized.
        """
        if not isinstance(folder, str) or len(folder) > 1024 or not isinstance(query, str) or len(query) > 256:
            raise ValueError('Invalid folder or search')
        if type(offset) is not int or not 0 <= offset <= 10_000_000 or type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError('Invalid page')
        if source not in ('all','cak','loose') or category not in ('','Motion','Animation definitions','Game data','Model','Texture','Archive','Other'):
            raise ValueError('Invalid filters')
        key=(folder,query,offset,limit,category,source)
        with self._browse_lock:
            cached=self._browse_results.get(key)
            epoch=self._browse_epoch
            if cached is not None:
                self._browse_results.move_to_end(key)
                return copy.deepcopy(cached)
        parts = []
        if source != 'loose':
            parts.append("SELECT path,archive,id,type,bytes,hash,extractable,compressed,'cak' AS source FROM entries")
        if source != 'cak':
            parts.append("SELECT path,'' AS archive,-1 AS id,category AS type,bytes,'' AS hash,1 AS extractable,0 AS compressed,'loose' AS source FROM loose")
        normalized = folder.replace('\\','/').strip('/')
        if normalized in ('.','..') or any(piece in ('.','..') for piece in normalized.split('/')):
            raise ValueError('Invalid folder')
        prefix = normalized+'/' if normalized else ''
        def like_escape(s):
            return s.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
        # Keep category logic identical to the original flat search.
        cond=[]; params=[]
        if prefix:
            cond.append("norm LIKE ? ESCAPE '\\' COLLATE NOCASE")
            params.append(like_escape(prefix)+'%')
        if query:
            pattern='%'+like_escape(query)+'%'
            cond.append("(norm LIKE ? ESCAPE '\\' COLLATE NOCASE OR hash LIKE ? ESCAPE '\\' COLLATE NOCASE)")
            params += [pattern,pattern]
        if category:
            if category=='Motion': cond.append("(lower(norm) LIKE '%.clip' OR lower(norm) LIKE '%.clips' OR lower(norm) LIKE '%.anm' OR lower(norm) LIKE '%.anms')")
            elif category=='Animation definitions':cond.append("lower(norm) LIKE '%.adefs'")
            elif category=='Game data':cond.append("lower(norm) LIKE '%.jsfb'")
            elif category=='Model':cond.append("(lower(norm) LIKE '%.mdl' OR lower(norm) LIKE '%.mcd' OR lower(norm) LIKE '%.glb')")
            elif category=='Texture':cond.append("(lower(norm) LIKE '%.tex' OR lower(norm) LIKE '%.dds')")
            elif category=='Archive':cond.append("lower(norm) LIKE '%.cak'")
            else:cond.append("lower(norm) NOT LIKE '%.clip' AND lower(norm) NOT LIKE '%.clips' AND lower(norm) NOT LIKE '%.adefs' AND lower(norm) NOT LIKE '%.jsfb'")
        combined=' UNION ALL '.join(parts)
        files="SELECT *,replace(path,char(92),'/') AS norm FROM ("+combined+")"
        base='SELECT *,substr(norm,?+1) AS relative FROM ('+files+')'
        args=[len(prefix),*params]
        if cond: base+=' WHERE '+' AND '.join(cond)
        cols=('path','archive','id','type','bytes','hash','extractable','compressed','source')
        with self.connect() as db:
            if query:
                total=db.execute('SELECT count(*) FROM ('+base+')',args).fetchone()[0]
                records=db.execute('SELECT * FROM ('+base+') ORDER BY norm COLLATE NOCASE,source LIMIT ? OFFSET ?',(*args,limit,offset)).fetchall()
                folders=[]
            else:
                # SQL computes immediate children without transferring all indexed
                # CAK entries into Python or extracting any game files.
                remainder="relative<>''"
                foldersql="SELECT substr(relative,1,instr(relative,'/')-1) AS name,count(*) AS count FROM ("+base+") WHERE instr(relative,'/')>0 GROUP BY name ORDER BY name COLLATE NOCASE LIMIT 500"
                folders=[{'name':row[0], 'count':row[1], 'path':prefix+row[0]} for row in db.execute(foldersql,args)]
                direct='SELECT * FROM ('+base+") WHERE "+remainder+" AND instr(relative,'/')=0"
                total=db.execute('SELECT count(*) FROM ('+direct+')',args).fetchone()[0]
                records=db.execute(direct+' ORDER BY norm COLLATE NOCASE,source LIMIT ? OFFSET ?',(*args,limit,offset)).fetchall()
        rows=[dict(zip(cols,row[:9])) for row in records]
        result={'folder':normalized,'query':query,'folders':folders,'total':total,'offset':offset,'rows':rows}
        with self._browse_lock:
            if self._browse_epoch==epoch:
                self._browse_results[key]=copy.deepcopy(result)
                self._browse_results.move_to_end(key)
                while len(self._browse_results)>96:self._browse_results.popitem(last=False)
        return result

    def workshop_jsfb_rows(self):
        """One read-only lookup for all installed workshop JSFBs.

        This does not extract, decode, or cache JSFB payloads. Unlike the
        general game-file search, it does not repeat count/sort/hash searches
        for each family every time the workshop directory is opened.
        """
        sql = """SELECT path,archive,id,type,bytes,hash,extractable,compressed,
                        'cak' AS source FROM entries
                 WHERE path LIKE '%.jsfb' COLLATE NOCASE AND extractable=1
                 UNION ALL
                 SELECT path,'' AS archive,-1 AS id,category AS type,bytes,
                        '' AS hash,1 AS extractable,0 AS compressed,
                        'loose' AS source FROM loose
                 WHERE path LIKE '%.jsfb' COLLATE NOCASE"""
        names = ('path','archive','id','type','bytes','hash','extractable','compressed','source')
        with self.connect() as db:
            return [dict(zip(names,row)) for row in db.execute(sql)]

    @staticmethod
    def _motion_key(row):
        return row['source'],row.get('archive',''),row.get('id',-1),row['path']

    def motion_signature(self, row):
        with self.connect() as db:
            found=db.execute('SELECT signature,error FROM motion_sources WHERE source=? AND archive=? AND entry_id=? AND path=?',self._motion_key(row)).fetchone()
        return found

    def save_motion(self, row, signature, members, error='', expected_root=None):
        """Store only directories whose IDs were checked against clip headers."""
        key=self._motion_key(row)
        with self.connect() as db:
            if expected_root is not None:
                selected=db.execute("SELECT value FROM meta WHERE key='root'").fetchone()
                if selected!=(str(expected_root),):return
            db.execute('DELETE FROM motion_members WHERE source=? AND archive=? AND entry_id=? AND path=?',key)
            db.execute('INSERT OR REPLACE INTO motion_sources VALUES (?,?,?,?,?,?)',(*key,signature,str(error)[:300]))
            if not error:
                db.executemany('INSERT INTO motion_members VALUES (?,?,?,?,?,?,?,?)',
                    ((*key,m['index'],m['clip_id'],m.get('offset',0),m['bytes']) for m in members))

    def paths_for_hash(self,value):
        if type(value) is not int or not 0<=value<2**64:return []
        with self.connect() as db:
            return [r[0] for r in db.execute('SELECT DISTINCT path FROM entries WHERE hash=? ORDER BY path LIMIT 8',(f'{value:016x}',))]

    def motion_matches(self, identities):
        if not identities:return []
        placeholders=','.join('?' for _ in identities)
        # Joining the current file catalog also excludes removed or renamed assets.
        query=f'''SELECT m.source,m.archive,m.entry_id,m.path,m.member,m.clip_id,
                         m.bytes,s.signature,
                         CASE WHEN m.source='cak' THEN e.bytes ELSE l.bytes END,
                         CASE WHEN m.source='cak' THEN e.compressed ELSE 0 END,
                         CASE WHEN m.source='cak' THEN e.extractable ELSE 1 END
                  FROM motion_members m JOIN motion_sources s
                    ON (m.source,m.archive,m.entry_id,m.path)=(s.source,s.archive,s.entry_id,s.path)
                  LEFT JOIN entries e ON m.source='cak' AND m.archive=e.archive AND m.entry_id=e.id AND m.path=e.path
                  LEFT JOIN loose l ON m.source='loose' AND m.path=l.path
                  WHERE m.clip_id IN ({placeholders}) AND s.error=''
                    AND ((m.source='cak' AND e.id IS NOT NULL) OR (m.source='loose' AND l.path IS NOT NULL))
                  ORDER BY m.source DESC,m.archive,m.path,m.member'''
        with self.connect() as db:rows=db.execute(query,tuple(identities)).fetchall()
        keys=('source','archive','id','path','index','clip_id','clip_bytes','signature','bytes','compressed','extractable')
        return [dict(zip(keys,r),verified=True,match='native-header-id') for r in rows]
