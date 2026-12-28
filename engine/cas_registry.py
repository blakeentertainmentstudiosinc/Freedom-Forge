"""Complete path-derived WWE 2K26 CAS asset inventory.

This is NOT the decoded in-game CAS item/category table. The source is Forge's
bundled CAK path/hash dictionary. A folder name like 00007 is a native asset
folder number, not proof that it equals a clothing/CAW selection ID.
"""
import csv
import io
import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

CATALOG = Path(__file__).resolve().parents[1] / 'catalogs/cak_known_paths.json'
NATIVE_TABLES = ('Features/Common/Items/CASItemData.jsfb','CAS/CASPartCategories.jsfb',
                 'CAS/CASPartTags.jsfb','CAS/LicensedItemTable.jsfb')


@lru_cache(maxsize=1)
def inventory():
    paths=json.loads(CATALOG.read_text(encoding='utf-8'))
    items={};category_files=Counter();files=[];metadata=[]
    for source_hash,path in paths.items():
        if not isinstance(path,str):continue
        if path in NATIVE_TABLES:metadata.append({'path':path,'path_hash':source_hash,'decoded':False})
        if not path.startswith('CAS/'):continue
        bits=path.split('/')
        category=bits[1] if len(bits)>1 else '_Root'
        category_files[category]+=1
        folder=bits[2] if len(bits)>2 and re.fullmatch(r'\d{3,10}',bits[2]) else None
        entry={'path':path,'path_hash':source_hash,'extension':Path(path).suffix.lower()}
        files.append(entry)
        if folder is not None:
            key=(category,folder)
            record=items.setdefault(key,{'category':category,'folder_id':folder,'native_item_id_verified':False,
                                         'files':[]})
            record['files'].append(entry)
    records=[]
    for (_, _),record in sorted(items.items()):
        record['asset_count']=len(record['files'])
        record['native_model_files']=[x['path'] for x in record['files'] if x['extension'] in ('.mdl','.mcd')]
        record['materials']=[x['path'] for x in record['files'] if x['extension']=='.mtls']
        records.append(record)
    return {'source':'WWE 2K26 CAK known-path/hash catalog','schema':'cas-path-inventory-v1',
            'is_native_item_table':False,'native_item_table_decoded':False,
            'metadata_tables':metadata,'categories':dict(sorted(category_files.items())),
            'records':records,'asset_paths':files,
            'limitations':['Folder IDs are asset-folder identities, not confirmed CAS menu item IDs.',
                           'Wearable eligibility, gender, slot, unlock state and catalog ordering require decoded native item/category tables.',
                           'A CAK path index does not prove that an asset is installed in the currently selected game archive.']}


def browse(category='',query='',offset=0,limit=100,include_files=False):
    data=inventory()
    if category and category not in data['categories']:raise ValueError('Unknown CAS category')
    if type(offset) is not int or offset<0 or type(limit) is not int or not 1<=limit<=200:
        raise ValueError('Invalid CAS page bounds')
    query=str(query or '').casefold().strip()[:160]
    candidates=(r for r in data['records'] if not category or r['category']==category)
    if query:candidates=(r for r in candidates if query in r['category'].casefold() or query in r['folder_id'] or any(query in x['path'].casefold() for x in r['files']))
    selected=[];total=0
    for r in candidates:
        if offset<=total<offset+limit:
            selected.append(r if include_files else {k:v for k,v in r.items() if k!='files'})
        total+=1
    return {'categories':data['categories'],'total':total,'rows':selected,'offset':offset,'limit':limit,
            'path_count':len(data['asset_paths']),'folder_count':len(data['records']),
            'metadata_tables':data['metadata_tables'],'is_native_item_table':False,
            'note':'Full path-derived inventory; native CAS menu selection metadata is not yet decoded.'}


def export_zip():
    data=inventory();memory=io.BytesIO()
    with ZipFile(memory,'w',ZIP_DEFLATED,compresslevel=6) as zip_file:
        manifest={key:value for key,value in data.items() if key not in ('records','asset_paths')}
        manifest['folder_count']=len(data['records']);manifest['path_count']=len(data['asset_paths'])
        zip_file.writestr('CAS_Registry_Manifest.json',json.dumps(manifest,ensure_ascii=False,indent=2))
        strings=io.StringIO();csv_writer=csv.writer(strings)
        csv_writer.writerow(('category','asset_folder_id','folder_id_is_native_item_id','path','cak_path_hash','extension'))
        for r in data['records']:
            for file in r['files']:
                csv_writer.writerow((r['category'],r['folder_id'],'NO',file['path'],file['path_hash'],file['extension']))
        zip_file.writestr('CAS_Indexed_Folder_Files.csv',strings.getvalue())
        strings=io.StringIO();csv_writer=csv.writer(strings)
        csv_writer.writerow(('path','cak_path_hash','extension'))
        for item in data['asset_paths']:csv_writer.writerow((item['path'],item['path_hash'],item['extension']))
        zip_file.writestr('CAS_All_Paths.csv',strings.getvalue())
        zip_file.writestr('CAS_Required_Native_Tables.txt','\n'.join(NATIVE_TABLES)+'\n')
    return memory.getvalue()
