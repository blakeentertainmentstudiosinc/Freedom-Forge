#!/usr/bin/env python3
"""Decode Forge ADEF trace in a lossless, read-only offline pass.
The handler guard is NOT proof that all side effects happened.
"""
import argparse,collections,csv,json,struct
from pathlib import Path
HERE=Path(__file__).resolve().parent
HEADER=struct.Struct('<8sIIQQQ')
RECORD=struct.Struct('<QQQQQQIHHII')
assert HEADER.size==40 and RECORD.size==64

def decode(path, map_path=None):
    path=Path(path)
    mp=json.loads(Path(map_path or HERE/'forge_adef_event_map.json').read_text())['return_addresses']
    data=path.read_bytes()
    if len(data)<HEADER.size:raise ValueError('truncated header')
    magic,version,size,base,state_rva,guard_rva=HEADER.unpack_from(data,0)
    if magic!=b'FADEFT01' or version!=1 or size!=RECORD.size:raise ValueError('not a supported ADEF trace')
    count=(len(data)-HEADER.size)//size
    tail=(len(data)-HEADER.size)%size
    out=[];types=collections.Counter();unmatched=collections.Counter()
    prev_tick=None;prev_seq=None;gaps=0
    for i in range(count):
        seq,qpc,tick,ret,obj,state,actor,kind,passed,tid,res=RECORD.unpack_from(data,HEADER.size+i*size)
        rva=ret-base if ret>=base else 0
        ent=mp.get(f'{rva:x}') if kind==2 else None
        label='PLAYSTATE_REQUEST' if kind==1 else 'HANDLER_CONTEXT_CHECK' if kind==2 else 'UNKNOWN'
        if kind==2 and ent is None:
            unmatched[f'{rva:x}']+=1
        if prev_seq is not None and seq>prev_seq+1:gaps+=seq-prev_seq-1
        if prev_tick is None:prev_tick=tick
        row={'sequence':seq,'time_ms':tick,'elapsed_ms':tick-prev_tick,
             'event_kind':label,'registered_handler':ent['name'] if ent else None,
             'handler_check_passed':bool(passed) if kind==2 else None,
             'event_effect_verified':False,
             'actor_index':actor if kind==1 and actor!=0xffffffff else None,
             'requested_state_key':f'0x{state:x}' if kind==1 else None,
             'object_pointer':f'0x{obj:x}',
             'return_rva':f'0x{rva:x}',
             'thread_id':tid,'qpc_raw':qpc}
        out.append(row);types[(label,ent['name'] if ent else '',passed)]+=1;prev_seq=seq
    return {'capture':str(path),'module_base':f'0x{base:x}','state_rva':f'0x{state_rva:x}','guard_rva':f'0x{guard_rva:x}',
            'records':len(out),'partial_tail_bytes':tail,'sequence_gaps':gaps,'counts':[{'type':k[0],'name':k[1],'passed':k[2],'count':v} for k,v in types.most_common()],
            'unmapped_return_rvas':dict(unmatched),'limitations':[
             'PLAYSTATE_REQUEST is a state request; it may fail or transition before playing a new clip.',
             'HANDLER_CONTEXT_CHECK observes named handler entry via a shared helper, not verified completion of its game effect.',
             'Only mapped callers of the verified helper are named; events bypassing this helper are not included.',
             'Actor ownership on event handlers and active CLIP IDs are NOT decoded.',
             'Milliseconds and order recorded; exact animation frames require a validated game frame counter.'
            ],'events':out}

def write(decoded,output):
    output=Path(output)
    output.write_text(json.dumps(decoded,indent=2),encoding='utf8')
    csvfile=output.with_suffix('.csv')
    fields=['sequence','elapsed_ms','event_kind','registered_handler','handler_check_passed','actor_index','requested_state_key','object_pointer','return_rva','thread_id','catalog_resolution_status','catalog_state_name','catalog_clip_name','catalog_framecount','active_clip_confirmed']
    with csvfile.open('w',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(decoded['events'])
    return csvfile

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('capture');ap.add_argument('--map');ap.add_argument('--output')
    args=ap.parse_args();out=args.output or str(Path(args.capture).with_name('Forge_ADEF_Timeline.json'))
    result=decode(args.capture,args.map)
    csvpath=write(result,out)
    print(f'{result["records"]} records, {result["sequence_gaps"]} missed entries; JSON: {out}; CSV: {csvpath}')
if __name__=='__main__':main()
