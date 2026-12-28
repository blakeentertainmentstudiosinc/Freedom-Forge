"""Refresh or verify SHA256SUMS.txt for a Forge source/release folder."""
import argparse
import hashlib
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from update_preflight import is_managed_application_file, managed_application_paths


def read_entries(manifest):
    entries={}
    for number,line in enumerate(manifest.read_text(encoding='utf-8').splitlines(),1):
        if not line.strip():
            continue
        try:
            _,name=line.split('  ',1)
        except ValueError:
            raise ValueError('Invalid SHA256SUMS.txt row '+str(number))
        name=name.replace('\\','/')
        relative=Path(name)
        if relative.is_absolute() or '..' in relative.parts:
            raise ValueError('Unsafe path in SHA256SUMS.txt: '+name)
        if name in entries:
            raise ValueError('Duplicate path in SHA256SUMS.txt: '+name)
        entries[name]=line.split('  ',1)[0]
    return entries


def calculate(root,existing):
    names=set(existing)
    names.update(path.relative_to(root).as_posix() for path in managed_application_paths(root))
    result={}
    for name in sorted(names):
        path=root/name
        if path.is_file():
            result[name]=hashlib.sha256(path.read_bytes()).hexdigest()
        elif name in existing and not is_managed_application_file(name):
            # Keep optional release files in the manifest when absent from this checkout.
            # A deleted application source is dropped: startup refuses listed sources that are missing.
            result[name]=existing[name]
    return result


VERSION_FILE=ROOT/'VERSION'
# Every place the version is shown. The desktop toolbar title reads it from
# web/index.html, so these two cover the whole app.
VERSION_TARGETS=((Path('web/index.html'),r'(class="version">)([^<]+)(<)'),
                 (Path('forge.py'),r"(print\('Freedom Forge )([0-9][0-9.]*)( )"))


def current_version():
    try:return VERSION_FILE.read_text(encoding='utf-8').strip()
    except OSError:return '0.9.0'


def sync_version(version):
    import re
    VERSION_FILE.write_text(version+'\n',encoding='utf-8',newline='\n')
    for relative,pattern in VERSION_TARGETS:
        path=ROOT/relative;raw=path.read_bytes();text=raw.decode('utf-8')
        new,count=re.subn(pattern,lambda m:m.group(1)+version+m.group(3),text,count=1)
        if count!=1:raise ValueError('Version tag not found in '+relative.as_posix())
        if new!=text:path.write_bytes(new.encode('utf-8'))


def bumped(version):
    # x.x.x.x works like an odometer: every change raises the last number,
    # and any number that passes 9 rolls over into the one on its left
    # (0.9.2.9 -> 0.9.3.0). 0.9.9.9 does not roll into 1.0.0.0: it gains a
    # fifth number that just counts up with no limit (0.9.9.9.1, 0.9.9.9.2,
    # ... 0.9.9.9.12345) until 1.0.0.0 is chosen with --next-major.
    parts=[int(x) for x in version.split('.')]
    if len(parts)>=5:
        parts[-1]+=1
        return '.'.join(str(x) for x in parts)
    if len(parts)>1 and all(x>=9 for x in parts[1:]):
        return '.'.join(str(x) for x in parts+[1])
    i=len(parts)-1
    parts[i]+=1
    while i>0 and parts[i]>9:
        parts[i]=0;i-=1;parts[i]+=1
    return '.'.join(str(x) for x in parts)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    action=parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--write',action='store_true',help='refresh hashes for existing manifest files and add every managed source')
    action.add_argument('--check',action='store_true',help='verify hashes and ensure all managed sources are listed')
    parser.add_argument('--no-bump',action='store_true',help='with --write: keep the version number as it is')
    parser.add_argument('--next-major',action='store_true',help='with --write: start the next major release (0.9.x.x -> 1.0.0.0)')
    parser.add_argument('--set-version',help='with --write: set this version number instead of bumping')
    args=parser.parse_args()
    manifest=ROOT/'SHA256SUMS.txt'
    existing=read_entries(manifest)
    actual=calculate(ROOT,existing)
    if args.write:
        # Any change since the last refresh gets a new version number.
        changed=[name for name,digest in actual.items() if existing.get(name)!=digest]
        version=current_version()
        if args.set_version:new=args.set_version.strip()
        elif args.next_major:new=str(int(version.split('.')[0])+1)+'.0.0.0'
        elif changed and not args.no_bump:new=bumped(version)
        else:new=version
        sync_version(new)
        if new!=version or changed:actual=calculate(ROOT,existing)
        if new!=version:print('Version '+version+' -> '+new+(' ('+str(len(changed))+' changed files)' if changed and not args.set_version else ''))
        lines=[digest+'  '+name for name,digest in actual.items()]
        manifest.write_text('\n'.join(lines)+'\n',encoding='utf-8',newline='\n')
        print('Updated SHA256SUMS.txt for '+str(len(actual))+' files.')
        return 0
    errors=[]
    for name,digest in actual.items():
        path=ROOT/name
        if path.is_file() and existing.get(name)!=digest:
            errors.append(name)
    for name in sorted(existing):
        if is_managed_application_file(name) and not (ROOT/name).is_file():
            errors.append(name+' (deleted)')
    managed={path.relative_to(ROOT).as_posix() for path in managed_application_paths(ROOT)}
    for name in sorted(managed-set(existing)):
        errors.append(name+' (not listed)')
    if errors:
        print('Release manifest needs refresh: '+', '.join(errors[:20]),file=sys.stderr)
        print('After reviewing the release contents, run: python Support/Refresh_Release_Manifest.py --write',file=sys.stderr)
        return 1
    print('PASS: SHA256SUMS.txt matches '+str(len(actual))+' files; all '+str(len(managed))+' managed sources are listed.')
    return 0


if __name__=='__main__':
    raise SystemExit(main())
