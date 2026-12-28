"""Freedom Forge: staged, presence-preserving CAM editing."""
import copy
import csv
import hashlib
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / 'vendor'))
sys.path.insert(0, str(BASE / 'engine'))
from cam import Cam, build

SCHEMA = json.loads((BASE / 'engine/schemas/cam.json').read_text())
CATEGORIES = list(csv.DictReader((BASE / 'catalogs/cam_categories.csv').open(encoding='utf-8')))
for c in CATEGORIES:
    c['index'] = int(c['category_index'])
    c['name'] = c['label'].split(' - ', 1)[-1].title()


def safe_json(value):
    """Send large integers as strings; browser Number cannot represent u64."""
    if isinstance(value, int) and abs(value) > 2**53-1:
        return str(value)
    if isinstance(value, list):
        return [safe_json(v) for v in value]
    if isinstance(value, dict):
        return {k: safe_json(v) for k, v in value.items()}
    return value


def validate_table(obj, typ):
    if not isinstance(obj, dict) or set(obj) != {f['name'] for f in SCHEMA[typ]}:
        raise ValueError('Project contains an invalid ' + typ + ' table')
    for f in SCHEMA[typ]:
        value, ft = obj[f['name']], f['type']
        if value is None:
            continue
        if ft in ('ubyte', 'ushort', 'uint', 'ulong'):
            maxval = {'ubyte': 255, 'ushort': 65535, 'uint': 2**32-1, 'ulong': 2**64-1}[ft]
            if type(value) is not int or not 0 <= value <= maxval:
                raise ValueError('Invalid integer in ' + f['name'])
        elif ft == 'float':
            import math
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError('Invalid float in ' + f['name'])
            import struct
            try:struct.pack('<f',value)
            except (OverflowError,struct.error) as e:raise ValueError('Float exceeds its stored range') from e
        elif ft == 'string':
            if not isinstance(value, str):
                raise ValueError('Invalid string in ' + f['name'])
        elif ft.startswith('['):
            if not isinstance(value, list) or len(value) > 1000000:
                raise ValueError('Invalid vector in ' + f['name'])
            inner = ft[1:-1]
            for v in value:
                if inner in SCHEMA:
                    validate_table(v, inner)
                else:
                    validate_table({'value': v}, '_scalar_' + inner)
        else:
            validate_table(value, ft)


# Scalar-vector validation shares the same range checks without coercing types.
for scalar in ('ubyte', 'ushort', 'uint', 'ulong', 'float'):
    SCHEMA['_scalar_' + scalar] = [{'name': 'value', 'type': scalar}]


class Workspace:
    def __init__(self, data, name):
        self.original_bytes = bytes(data)
        self.root = Cam(data).decode()
        if self.root['data'] is None:
            raise ValueError('CAM has no move vector')
        self.baseline = copy.deepcopy(self.root)
        self.source_name = Path(name).name
        self.source_hash = hashlib.sha256(data).hexdigest()
        self.undo_stack, self.redo_stack = [], []
        self.revision = 0

    @property
    def rows(self):
        return self.root['data']

    def changed(self):
        return [i for i in range(len(self.rows)) if self.is_changed(i)]

    def is_changed(self,i):return i>=len(self.baseline['data']) or self.rows[i]!=self.baseline['data'][i]

    def category_ids(self, row):
        words = row['categories_flag'] or []
        return [k for k in range(208) if k//32 < len(words) and words[k//32] & (1 << (k%32))]

    def summary(self, i):
        r = self.rows[i]
        return {'index': i, 'id': r['id'], 'name': r['name'], 'categories': self.category_ids(r),
                'hash': f"{r['anim_node_hash']:016x}" if r['anim_node_hash'] is not None else None,
                'reach': (r['unk32'] or {}).get('unk1'), 'changed': self.is_changed(i)}

    def status(self):
        return {'source': self.source_name, 'sha256': self.source_hash, 'count': len(self.rows),
                'changed': len(self.changed()), 'undo': len(self.undo_stack), 'redo': len(self.redo_stack),
                'revision': self.revision, 'categories': CATEGORIES}

    def list_moves(self, query='', category=None, changed=False, offset=0, limit=100):
        q = query.casefold().strip()
        indices = []
        for i, row in enumerate(self.rows):
            if q and q not in (row['name'] or '').casefold() and q not in str(row['id']) and q not in str(i):
                continue
            if category is not None and category not in self.category_ids(row):
                continue
            if changed and not self.is_changed(i):
                continue
            indices.append(i)
        return {'total': len(indices), 'indices': indices, 'rows': [self.summary(i) for i in indices[offset:offset+limit]]}

    def check_index(self, i):
        if type(i) is not int or not 0 <= i < len(self.rows):
            raise ValueError('Invalid move index')
        return i

    def detail(self, i):
        self.check_index(i)
        row, orig = self.rows[i], self.baseline['data'][i] if i<len(self.baseline['data']) else None
        return safe_json({'summary': self.summary(i), 'row': row, 'original': orig,
                          'changes': self.diff_row(i)})

    def diff_row(self, i):
        row, orig = self.rows[i], self.baseline['data'][i] if i<len(self.baseline['data']) else None
        return [{'field': k, 'before': orig[k] if orig else None, 'after': row[k]} for k in row if orig is None or row[k] != orig[k]]

    def commit(self, title, updates):
        updates = {i: row for i, row in updates.items() if row != self.rows[i]}
        if not updates:
            return self.status()
        for i, row in updates.items():
            self.check_index(i)
            validate_table(row, 'CAMMOVE')
        before = {i: copy.deepcopy(self.rows[i]) for i in updates}
        for i, row in updates.items():
            self.rows[i] = copy.deepcopy(row)
        self.undo_stack.append({'title': title, 'before': before, 'after': copy.deepcopy(updates)})
        self.undo_stack = self.undo_stack[-100:]
        self.redo_stack.clear()
        self.revision += 1
        return self.status()

    def apply(self, action):
        kind = action['kind']
        if kind=='clone':return self.clone(action)
        indices = list(dict.fromkeys(action.get('indices', [])))
        if not indices or len(indices) > len(self.rows):
            raise ValueError('Choose at least one move')
        for i in indices:
            self.check_index(i)
        updates = {i: copy.deepcopy(self.rows[i]) for i in indices}
        if kind == 'profile':
            allowed = {'name', 'unk3', 'unk8', 'unk9', 'unk10'}
            fields = action.get('fields', {})
            if not isinstance(fields, dict) or not fields or set(fields) - allowed:
                raise ValueError('Unsupported profile field')
            for row in updates.values():
                row.update(fields)
        elif kind == 'categories':
            add, remove = action.get('add', []), action.get('remove', [])
            if any(type(k) is not int or not 0 <= k < 208 for k in add + remove):
                raise ValueError('Category must be in the recovered 208-label range')
            if set(add) & set(remove):
                raise ValueError('Cannot add and remove the same category')
            for row in updates.values():
                words = copy.copy(row['categories_flag'])
                # Removing an absent bit does not create an absent vector or expand it.
                for k in remove:
                    if words is not None and k//32 < len(words):
                        words[k//32] &= ~(1 << (k%32))
                for k in add:
                    if words is None:
                        words = []
                    while k//32 >= len(words):
                        words.append(0)
                    words[k//32] |= 1 << (k%32)
                row['categories_flag'] = words
        elif kind=='reach-reference':
            value=action.get('move_id')
            if value is not None and (type(value) is not int or not 0<=value<=65535 or not any(r['id']==value for r in self.rows)):
                raise ValueError('Choose an existing native move ID that fits the 16-bit reach field')
            for row in updates.values():
                if row['unk32'] is None:
                    if value is None:continue
                    row['unk32']={f['name']:None for f in SCHEMA['Tbl2']}
                row['unk32']['unk1']=value
        elif kind in ('reach', 'pin'):
            source = self.rows[self.check_index(action['source'])]
            for row in updates.values():
                if kind == 'reach':
                    sid = source['id']
                    if type(sid) is not int or not 0 <= sid <= 65535:
                        raise ValueError('Reach source needs a stored move ID that fits in 16 bits')
                    if row['unk32'] is None:
                        row['unk32'] = {f['name']: None for f in SCHEMA['Tbl2']}
                    row['unk32']['unk1'] = sid
                else:
                    for field in ('unk12', 'unk52'):
                        row[field] = copy.deepcopy(source[field])
        elif kind == 'restore':
            if any(i>=len(self.baseline['data']) for i in indices):raise ValueError('Use Undo to remove a newly created move')
            updates = {i: copy.deepcopy(self.baseline['data'][i]) for i in indices}
        else:
            raise ValueError('Unknown edit operation')
        return self.commit(f'{kind.title()} · {len(indices)} move(s)', updates)

    def history(self, redo=False):
        source, dest = (self.redo_stack, self.undo_stack) if redo else (self.undo_stack, self.redo_stack)
        if source:
            tx = source.pop()
            if 'append' in tx:
                if redo:self.rows.append(copy.deepcopy(tx['append']))
                else:self.rows.pop()
            elif 'before_rows' in tx:self.root['data']=copy.deepcopy(tx['after_rows' if redo else 'before_rows'])
            else:
                for i, row in tx['after' if redo else 'before'].items():self.rows[i] = copy.deepcopy(row)
            dest.append(tx)
            self.revision += 1
        return self.status()

    def discard(self):
        """Abandon every staged move, including newly cloned moves, without writing a file."""
        self.root = copy.deepcopy(self.baseline)
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.revision += 1
        return self.status()

    def review(self):
        return safe_json({'moves': [{'summary': self.summary(i), 'fields': self.diff_row(i)} for i in self.changed()],
                          'history': [t['title'] for t in self.undo_stack]})

    def export(self):
        # No-change exports keep the exact original binary, including its layout.
        if not self.changed():
            return self.original_bytes
        output = build(self.root)
        if Cam(output).decode() != self.root:
            raise ValueError('Export verification failed: decoded fields or optional presence changed')
        return output

    def clone(self,action):
        source=self.check_index(action['source']);row=copy.deepcopy(self.rows[source])
        identity=action['id']
        if isinstance(identity,str):identity=int(identity,0) if identity.lower().startswith('0x') else int(identity)
        if any(r['id']==identity for r in self.rows):raise ValueError('Choose an unused move ID')
        row['id']=identity
        if 'name' in action:row['name']=action['name']
        if action.get('hash'):
            value=action['hash'];row['anim_node_hash']=int(value,16) if isinstance(value,str) else value
        validate_table(row,'CAMMOVE');self.rows.append(row)
        self.undo_stack.append({'title':'Create move '+str(identity),'append':copy.deepcopy(row)})
        self.undo_stack=self.undo_stack[-100:];self.redo_stack.clear();self.revision+=1
        return dict(self.status(),created_index=len(self.rows)-1)

    def project(self):
        return json.dumps({'format':'ringside-forge-project','version':2,'source_name':self.source_name,'source_sha256':self.source_hash,
            'edits':[{'index':i,'row':self.rows[i]} for i in self.changed() if i<len(self.baseline['data'])],
            'new_moves':self.rows[len(self.baseline['data']):]},ensure_ascii=False,indent=2).encode()

    def load_project(self,data):
        p=json.loads(data)
        if p.get('format')!='ringside-forge-project' or p.get('version') not in (1,2):raise ValueError('Not a Freedom Forge project')
        if p.get('source_sha256')!=self.source_hash:raise ValueError('This project belongs to a different source CAM. Open its original source first.')
        edits=p.get('edits');added=p.get('new_moves',[])
        if not isinstance(edits,list) or not isinstance(added,list) or len(added)>100000:raise ValueError('Invalid project edits')
        rows=copy.deepcopy(self.baseline['data']);seen=set()
        for edit in edits:
            i=edit['index']
            if type(i) is not int or not 0<=i<len(rows) or i in seen:raise ValueError('Invalid or duplicate project index')
            seen.add(i);validate_table(edit['row'],'CAMMOVE');rows[i]=edit['row']
        ids={r['id'] for r in rows}
        for row in added:
            validate_table(row,'CAMMOVE')
            if row['id'] in ids:raise ValueError('Duplicate new move ID')
            ids.add(row['id']);rows.append(row)
        if rows!=self.rows:
            self.undo_stack.append({'title':'Open project','before_rows':self.rows,'after_rows':copy.deepcopy(rows)});self.undo_stack=self.undo_stack[-100:];self.redo_stack.clear();self.root['data']=rows;self.revision+=1
        return self.status()
