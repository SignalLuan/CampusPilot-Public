"""Create a source-only, hash-verified snapshot; never copy credentials/runtime."""
import argparse,hashlib,json,shutil,subprocess
from pathlib import Path

def snapshot(root,destination,*,update=False):
    root=root.resolve();destination=destination.resolve()
    assert destination.is_relative_to(root/'runtime_data')
    destination.mkdir(parents=True,exist_ok=True)
    files=subprocess.check_output(['rg','--files','--hidden','-g','!.git/**','-g','!.superpowers/**'],cwd=root,text=True,encoding='utf-8').splitlines()
    manifest=[]
    for name in files:
        rel=Path(name)
        if rel.parts[0] not in {'backend','frontend','contracts','scripts','tests','docs','data'} and name not in {'.gitignore','README.md','pyproject.toml'}:continue
        if any(part in {'node_modules','.next','runtime_data','.venv','__pycache__'} for part in rel.parts):continue
        if any(part.startswith('.env') for part in rel.parts):continue
        source=root/rel
        if source.is_symlink() or source.is_junction():raise ValueError('source_link')
        target=destination/rel
        if target.exists() and not update:raise ValueError('snapshot_exists')
        if any(p.is_symlink() or p.is_junction() for p in (target,*target.parents)):raise ValueError('destination_link')
        target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
        digest=hashlib.sha256(source.read_bytes()).hexdigest()
        assert hashlib.sha256(target.read_bytes()).hexdigest()==digest
        manifest.append({'path':rel.as_posix(),'sha256':digest})
    (destination/'SOURCE-MANIFEST.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    return len(manifest)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('destination',type=Path)
    parser.add_argument('--update',action='store_true')
    args=parser.parse_args();print(json.dumps({'files':snapshot(Path(__file__).resolve().parents[1],args.destination,update=args.update)}))
