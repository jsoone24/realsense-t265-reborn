#!/usr/bin/env python3
"""Compose a hash-inventoried ARM64 CPU runtime from the lab's verified Noble tree.
Copies only interpreter/stdlib and recursively needed ELF libraries, never host
keys, accounts, rootfs configuration or device data.
"""
import argparse,hashlib,json,re,shutil,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--noble-root',type=Path,required=True)
BASE=p.parse_args().noble_root.resolve()
STAGE=ROOT/'.deps/nano/stage'
python=STAGE/'python';runtime=STAGE/'runtime';runtime.mkdir(parents=True,exist_ok=True)
(python/'bin').mkdir(parents=True,exist_ok=True)
shutil.copy2(BASE/'usr/bin/python3.12',python/'bin/python3.12')
shutil.copytree(BASE/'usr/lib/python3.12',python/'lib/python3.12',dirs_exist_ok=True,
               ignore=shutil.ignore_patterns('__pycache__','test','tests','config-*'))
shutil.copytree(ROOT/'.deps/nano/python',STAGE/'modules',dirs_exist_ok=True)
shutil.copytree(ROOT/'src/t265_reborn',STAGE/'modules/t265_reborn',dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__'))
search=[ROOT/'.deps/nano/sysroot/usr/lib/aarch64-linux-gnu',BASE/'usr/lib/aarch64-linux-gnu']
search+=list((STAGE/'modules').glob('*.libs'))
queue=[p for p in STAGE.rglob('*') if p.is_file() and (p.suffix=='.so' or '.so.' in p.name or p.name=='python3.12')]
seen=set();origins={}
def copy_library(name):
 for directory in search:
  file=directory/name
  if file.is_file():
   output=runtime/name
   shutil.copy2(file.resolve(),output)
   origins[name]={'source':str(file),'sha256':hashlib.sha256(file.read_bytes()).hexdigest()}
   return output
 raise FileNotFoundError('Missing ARM64 dependency: '+name)
queue.append(copy_library('ld-linux-aarch64.so.1'))
while queue:
 path=queue.pop()
 if path in seen:continue
 seen.add(path)
 r=subprocess.run(['readelf','-d',str(path)],capture_output=True,text=True,timeout=10)
 if r.returncode:continue
 for name in re.findall(r'\(NEEDED\).*\[(.*?)\]',r.stdout):
  if name not in origins:queue.append(copy_library(name))
files={str(p.relative_to(STAGE)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(STAGE.rglob('*')) if p.is_file()}
manifest={'schema':1,'source_noble_tree':str(BASE),'runtime_origins':origins,'files':files,
 'bytes':sum(p.stat().st_size for p in STAGE.rglob('*') if p.is_file()),'scope':'isolated CPython3.12 CPU stack, no BSP changes'}
(ROOT/'private/diagnostics/nano-runtime-stage.json').write_text(json.dumps(manifest,indent=2)+'\n')
print({'files':len(files),'bytes':manifest['bytes'],'libraries':list(origins)})
