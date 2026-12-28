"""Revision-6 state and group structure writer, checked by the existing parser."""
import math,struct
from engine.adef import Adef,KV_BOOL,KV_INT,KV_HASH,KV_FLOAT,KV_STRING

def p(fmt,*v):
    if any(isinstance(x,float) and not math.isfinite(x) for x in v):raise ValueError('Animation values must be finite')
    try:return struct.pack('<'+fmt,*v)
    except (struct.error,OverflowError) as e:raise ValueError('Animation value outside its storage range') from e

def text(v):
    if not isinstance(v,str):raise ValueError('Expected animation text')
    b=v.encode()+b'\0';return p('I',len(b))+b

def tag(v):
    b=v.encode('ascii')
    if len(b)!=4:raise ValueError('Animation block tags must have four characters')
    return b

def public(v):
    if isinstance(v,dict):return {k:public(x) for k,x in v.items() if k not in ('offset','end','events','name')}
    if isinstance(v,(list,tuple)):return [public(x) for x in v]
    return v

def kv(values,compact=False):
    out=b'__vk'+p('I',len(values));seen=set()
    for item in values:
        k=int(item['id'],16);v=item['value']
        if k in seen:raise ValueError('Duplicate animation property')
        seen.add(k);out+=k.to_bytes(4,'big')
        if k==0xdf4b0b8e:out+=p('Q',v) if compact else text(v)
        elif k in KV_STRING:out+=text(v)
        elif k in KV_BOOL:out+=p('B',v)
        elif k in KV_INT:out+=p('I',v)
        elif k in KV_HASH:out+=p('Q',v)
        elif k in KV_FLOAT:out+=p('f',v)
        else:raise ValueError('Unsupported animation property '+item['id'])
    return out

def desc(values):return b'csed'+p('I',len(values))+b''.join(text(v) for v in values)
def sync(v):return tag(v['tag'])+p('I',len(v['values']))+b''.join(p('QQB',*a) for a in v['values'])+p('Q',v['tail'])
def trans(v):return tag(v['tag'])+p('I',len(v['values']))+b''.join(kv(a) for a in v['values'])
def node(v,tagged=True,depth=0):
    if depth>200:raise ValueError('Animation nesting limit')
    kind=v['type']
    if kind not in (1,2):raise ValueError('Unsupported animation tree node')
    out=(b'edon' if tagged else b'')+p('I',kind)+p('B' if kind==1 else 'I',v['flag'])+kv(v['kv'],True)
    if kind==2:
        out+=p('Qf',v['hash'],v['value'])+tag(v['children_tag'])+p('I',len(v['children']))
        out+=b''.join(p('Qf',c['hash'],c['value'])+node(c['node'],False,depth+1) for c in v['children'])
    return out

def barg(v):
    kind=int(v['kind'],16);n=len(v['candidates']);extra=v['extra'];tail=v['tail']
    out=kind.to_bytes(4,'big')+tag(v['bargs_tag'])+p('I',len(v['bargs']))+b''.join(p('QB',*a) for a in v['bargs'])
    out+=tag(v['candidates_tag'])+p('I',n)+b''.join(p('QB',*a) for a in v['candidates'])
    if kind in (0x4bff8647,0x2f05210f,0x1a8aecaf,0xeb7ad409) and len(extra)!=n:raise ValueError('Selector candidate and value counts differ')
    if kind==0x4bff8647:out+=b''.join(p('f',a) for a in extra)+p('B',tail)
    elif kind==0x2f05210f:out+=b''.join(p('Hff',*a) for a in extra)+p('QB',*tail)
    elif kind==0x76a50fdc:
        if extra:raise ValueError('Unexpected selector values')
        out+=p('QB',*tail)
    elif kind==0x1a8aecaf:out+=b''.join(p('H',a) for a in extra)+p('QB',*tail)
    elif kind==0xeb7ad409:out+=b''.join(p('ff',*a) for a in extra)+p('I',tail)
    elif kind==0xf342c816:
        if extra or tail is not None:raise ValueError('Unexpected selector values')
    else:raise ValueError('Unsupported selector kind')
    return out

def state(v):return kv(v['kv'])+sync(v['sync'])+trans(v['trans0'])+trans(v['trans1'])+node(v['data'])+desc(v['descriptors'])
def group(name,v):return text(name)+desc(v['descriptors'])+tag(v['members_tag'])+p('I',len(v['members']))+b''.join(p('Q',a) for a in v['members'])+barg(v['barg'])+tag(v['selectors_tag'])+p('I',len(v['selectors']))+b''.join(barg(a) for a in v['selectors'])
def canonical(kind,name,v):
    raw=group(name,v) if kind=='group' else state(v)+b'tnve'+p('I',0)
    r=Adef(raw);parsed=r.group() if kind=='group' else r.state()
    if r.pos!=len(raw) or parsed['name']!=name:raise ValueError('Animation structure changed its node identity')
    clean=public(parsed)
    if set(v)!=set(clean):raise ValueError('Unexpected or missing animation structure fields')
    return clean

def def_kv(value):
    if not isinstance(value,dict):raise ValueError('DEF_FULL properties must be an object')
    return [{'id':f'{int(k):08x}','value':v} for k,v in value.items()]

def def_node(value,template=None,depth=0):
    if depth>200:raise ValueError('Animation nesting limit')
    kind=value['type'];out={'type':kind,'flag':value['val0'],'kv':def_kv(value['kv'])}
    children=value.get('children',[])
    if kind==1:
        if children:raise ValueError('A clip node cannot contain blend children')
    elif kind==2:
        out.update(hash=value['val1'],value=value['val2'],children_tag=(template or {}).get('children_tag','grab'))
        if len(children)!=1 or children[0].get('type')!=255:raise ValueError('Expected one DEF_FULL blend-child container')
        container=children[0];args=container['bargs'];nodes=container['children']
        if len(args)!=len(nodes) or container.get('kv') is not None:raise ValueError('Invalid blend-child container')
        originals=(template or {}).get('children',[])
        out['children']=[{'hash':arg['val0'],'value':arg['val1'],'node':def_node(child,originals[i]['node'] if i<len(originals) else None,depth+1)} for i,(arg,child) in enumerate(zip(args,nodes))]
    else:raise ValueError('Unsupported DEF_FULL node type')
    return out

def from_def(value,template):
    def transition(v):
        return {'tag':int(v['type']).to_bytes(4,'big').decode('ascii'),'values':[def_kv(k) for k in v['kv']]}
    return {'kv':def_kv(value['kv']),
            'sync':{'tag':template['sync']['tag'],'values':[[v['val0'],v['val1'],v['val2']] for v in value['sync']['data']],'tail':value['sync']['global']},
            'trans0':transition(value['dtt']),'trans1':transition(value['tovr']),
            'data':def_node(value['node'],template['data']),
            'descriptors':value['desc']['data']}
