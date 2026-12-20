#!/usr/bin/env python3
"""Stage stripped ARM64 SDK artifacts and their Noble USB runtime, locally only."""
import argparse,hashlib,json,re,shutil,subprocess
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--lab-root',type=Path,required=True);a=p.parse_args()
root=Path(__file__).resolve().parents[1];lab=a.lab_root.resolve();stage=root/'.deps/nano/sdk-stage'
strip=lab/'.local/toolchain/usr/bin/aarch64-linux-gnu-strip';noble=lab/'output/rootfs/noble-arm64/root/usr/lib/aarch64-linux-gnu'
files=[(root/'build/nano-sdk/librealsense2.so.2.50.0','lib/librealsense2.so.2.50'),
 (root/'build/nano-sdk/wrappers/python/pyrealsense2.cpython-312-aarch64-linux-gnu.so.2.50.0','python/pyrealsense2.cpython-312-aarch64-linux-gnu.so'),
 (root/'build/nano-sdk/tools/enumerate-devices/rs-enumerate-devices','bin/rs-enumerate-devices'),
 (root/'build/nano-tools/sdk-recording-roundtrip','bin/sdk-recording-roundtrip'),
 (root/'build/nano-tools/t265-smoke','bin/t265-smoke'),
 (root/'build/nano-tools/t265-loopback-packets','bin/t265-loopback-packets')]
report={'schema':1,'files':[]}
for source,relative in files:
 if not source.is_file() or source.stat().st_size==0:raise RuntimeError('Build not complete: '+str(source))
 out=stage/relative;out.parent.mkdir(parents=True,exist_ok=True)
 subprocess.run([str(lab/'tools/with-env'),str(strip),'--strip-unneeded','-o',str(out),str(source)],check=True,timeout=30)
 report['files'].append({'source':str(source),'staged':relative,'original_bytes':source.stat().st_size,'bytes':out.stat().st_size,'sha256':hashlib.sha256(out.read_bytes()).hexdigest()})
for name in ('libusb-1.0.so.0','libudev.so.1','libcap.so.2','librt.so.1','libdl.so.2','libpython3.12.so.1.0'):
 source=noble/name;out=stage/'lib'/name;shutil.copy2(source.resolve(),out)
 report['files'].append({'source':str(source),'staged':'lib/'+name,'bytes':out.stat().st_size,'sha256':hashlib.sha256(out.read_bytes()).hexdigest()})
# Check the complete ELF dependency closure before any SSH transfer. The already
# verified CPU slice supplies libc/standard runtime libraries; all additions are staged.
queue=[stage/item['staged'] for item in report['files']];seen=set()
while queue:
 file=queue.pop()
 if file in seen:continue
 seen.add(file)
 dynamic=subprocess.check_output(['readelf','-d',str(file)],text=True,timeout=10)
 for name in re.findall(r'\(NEEDED\).*\[(.*?)\]',dynamic):
  if (stage/'lib'/name).exists():continue
  if (root/'.deps/nano/stage/runtime'/name).exists():continue
  source=noble/name
  if not source.is_file():raise RuntimeError('Missing SDK runtime dependency: '+name)
  out=stage/'lib'/name;shutil.copy2(source.resolve(),out);queue.append(out)
  report['files'].append({'source':str(source),'staged':'lib/'+name,'bytes':out.stat().st_size,'sha256':hashlib.sha256(out.read_bytes()).hexdigest()})
shutil.copytree(root/'src/t265_reborn',stage/'src/t265_reborn',dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__'))
(stage/'tests').mkdir(exist_ok=True)
for name in ('check_sdk_python.py', 'check_sdk_notifications.py', 'check_sdk_native_release.py'):
 shutil.copy2(root/'tests'/name,stage/'tests'/name)
report['total_bytes']=sum(p.stat().st_size for p in stage.rglob('*') if p.is_file())
(root/'private/diagnostics/nano-sdk-staging.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({'stage':str(stage),'total_bytes':report['total_bytes'],'sdk_unstripped_bytes':report['files'][0]['original_bytes'],'sdk_stripped_bytes':report['files'][0]['bytes']}))
