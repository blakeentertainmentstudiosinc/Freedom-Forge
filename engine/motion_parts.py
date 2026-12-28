"""Persistent, user-labelled cuts and poses for native motion projects."""
import hashlib,json,re,os,tempfile
from pathlib import Path
from .clip_authoring import assemble
from .clip_motion import decode_clip

CATEGORIES=('setup','hold','recovery','pin','reach','position','attack','reaction','finish','aerial','transition','standing pose','kneeling pose','grounded pose','other')
class MotionParts:
    def __init__(self,directory):
        self.directory=Path(directory)/'motion_parts';self.directory.mkdir(parents=True,exist_ok=True)
        self.index=self.directory/'index.json'
    def rows(self):
        if not self.index.exists():return []
        data=json.loads(self.index.read_text())
        if not isinstance(data,list):raise ValueError('Motion library index is invalid')
        return data
    def listing(self,query='',category='',role=''):
        rows=[r for r in self.rows() if (not query or query.casefold() in (r['name']+' '+r['source']).casefold()) and (not category or r['category']==category) and (not role or r['role']==role)]
        return {'rows':rows[:200],'total':len(rows),'categories':list(CATEGORIES)}
    def save(self,raw,body):
        name=body.get('name','').strip();category=body.get('category','other');role=body.get('role','attacker')
        if not name or len(name)>160 or category not in CATEGORIES or role not in ('attacker','defender','partner','opponent2'):raise ValueError('Enter a part name, category and actor role')
        segment=body.get('segment')
        if not isinstance(segment,dict):raise ValueError('Choose a frame cut or a held pose')
        raw=assemble([raw],[dict(segment,source=0)],'FreedomPart')
        motion=decode_clip(raw);digest=hashlib.sha256(raw).hexdigest()
        identity=hashlib.sha256((digest+'\0'+name+'\0'+category+'\0'+role).encode()).hexdigest()
        rows=self.rows();rows=[r for r in rows if r['id']!=identity]
        if len(rows)>=10000:raise ValueError('Motion library has reached 10,000 parts')
        row={'id':identity,'name':name,'category':category,'role':role,'source':str(body.get('source',''))[:300],'frames':motion['frame_count'],'sampling_rate':motion['sampling_rate'],'bytes':len(raw),'sha256':digest}
        path=self.directory/(identity+'.clip');self._write(path,raw)
        rows.append(row);self._write(self.index,json.dumps(rows,ensure_ascii=False).encode())
        return row
    def read(self,identity):
        if not re.fullmatch('[0-9a-f]{64}',str(identity)):raise ValueError('Invalid motion part identity')
        row=next((r for r in self.rows() if r['id']==identity),None)
        if row is None:raise ValueError('Motion part no longer exists')
        raw=(self.directory/(identity+'.clip')).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=row['sha256']:raise ValueError('Saved motion part changed; save the selection again')
        return raw,row
    @staticmethod
    def _write(path,raw):
        fd,name=tempfile.mkstemp(dir=path.parent,suffix='.tmp')
        try:
            with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
            os.replace(name,path)
        finally:Path(name).unlink(missing_ok=True)
