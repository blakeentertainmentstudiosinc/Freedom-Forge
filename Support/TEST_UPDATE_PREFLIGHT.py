"""Regression checks for complete and mixed source manifests."""
import hashlib
from pathlib import Path
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from update_preflight import managed_application_paths, prepare_update_runtime


def manifest_for(root):
    lines=[]
    for path in sorted(managed_application_paths(root)):
        path.parent.mkdir(parents=True,exist_ok=True)
        if not path.exists():
            path.write_text('fixture\n',encoding='utf-8')
        name=path.relative_to(root).as_posix()
        lines.append(hashlib.sha256(path.read_bytes()).hexdigest()+'  '+name)
    (root/'SHA256SUMS.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8')


def main():
    with tempfile.TemporaryDirectory(prefix='forge_preflight_test_') as temp:
        root=Path(temp)
        manifest_for(root)
        prepare_update_runtime(root)
        changed=root/'engine'/'forge_fixture.py'
        changed.parent.mkdir(parents=True,exist_ok=True)
        changed.write_text('changed\n',encoding='utf-8')
        try:
            prepare_update_runtime(root)
        except RuntimeError as error:
            assert 'engine/forge_fixture.py' in str(error)
        else:
            raise AssertionError('Preflight must reject a changed managed source.')
        manifest_for(root)
        (root/'engine'/'new_unlisted.py').write_text('new source\n',encoding='utf-8')
        try:
            prepare_update_runtime(root)
        except RuntimeError as error:
            assert 'engine/new_unlisted.py' in str(error)
        else:
            raise AssertionError('Preflight must reject a managed source omitted from the manifest.')
    print('PASS: clean, modified and unlisted managed-source preflight cases')


if __name__=='__main__':
    main()
