"""Content-addressed ADEF payload/index cache; JSON metadata, never executable data."""
import gzip,hashlib,json,os
from pathlib import Path
VERSION=3
class AnimationCache:
    def __init__(self,directory):self.directory=Path(directory) if directory else None
    def key(self,data):return hashlib.sha256(data).hexdigest()
    def load(self,data):
        if not self.directory:return None
        key=self.key(data);base=self.directory/key
        try:
            metadata=json.loads(gzip.decompress(base.with_suffix('.json.gz').read_bytes()))
            if metadata['version']!=VERSION or metadata['source_sha256']!=key:return None
            payload=base.with_suffix('.bin').read_bytes()
            if len(payload)!=metadata['payload_bytes'] or hashlib.sha256(payload).hexdigest()!=metadata['payload_sha256']:return None
            for keyname in ('records','events','group_members','numeric_ids','argument_owners','counts'):
                if not isinstance(metadata.get(keyname),dict):return None
            for keyname,record in metadata['records'].items():
                int(keyname)
                if not isinstance(record.get('name'),str) or not 0<=record['offset']<record['end']<=len(payload):return None
            return payload,metadata
        except (OSError,ValueError,KeyError,TypeError,EOFError):return None
    def save(self,data,payload,metadata):
        if not self.directory:return
        self.directory.mkdir(parents=True,exist_ok=True);key=self.key(data);base=self.directory/key
        metadata=dict(metadata,version=VERSION,source_sha256=key,payload_bytes=len(payload),payload_sha256=hashlib.sha256(payload).hexdigest())
        for extension,raw in [('.bin',payload),('.json.gz',gzip.compress(json.dumps(metadata,separators=(',',':')).encode(),compresslevel=1))]:
            target=base.with_suffix(extension);temporary=target.with_name(target.name+'.tmp')
            temporary.write_bytes(raw);os.replace(temporary,target)
