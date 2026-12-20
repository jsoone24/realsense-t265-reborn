#!/usr/bin/env python3
"""Build/extract an SDK-free local Debian candidate; never install OS packages.

No network, camera, SDK, root commands, maintainer scripts or global environment
changes. Existing compiler, Python headers, pybind11, OctoMap and Python runtime
dependencies must already exist. ABI/platform limits are explicit in result.json.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import signal
import shutil
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
MAX_OUTPUT=256*1024*1024
MEMORY_LIMIT=2*1024*1024*1024
RUN_DEADLINE=420
ALLOWED_NEEDED={"liboctomap.so.1.9","liboctomath.so.1.9","libstdc++.so.6",
                "libm.so.6","libgcc_s.so.1","libc.so.6"}


def sha(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda:handle.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()


def size(root):
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file() and not p.is_symlink())


def limited():
    resource.setrlimit(resource.RLIMIT_AS,(MEMORY_LIMIT,MEMORY_LIMIT))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--python",type=Path,required=True,help="Existing Python3.12 interpreter")
    parser.add_argument("--pybind11-dir",type=Path,required=True)
    parser.add_argument("--dependency-site",type=Path,required=True,
                        help="Read-only existing numpy/OpenCV site; .pth files ignored")
    parser.add_argument("--source-date-epoch",type=int,required=True)
    parser.add_argument("--run",action="store_true")
    args=parser.parse_args()
    output=args.output.resolve()
    if not output.is_relative_to(ROOT/"private") or output==ROOT/"private":
        parser.error("Output must be a new child of this checkout's ignored private/")
    if not args.run:
        print(json.dumps({"scope":__doc__,"output":str(output),"download_bytes":0,
              "memory_limit_bytes":MEMORY_LIMIT,"deadline_s":RUN_DEADLINE},indent=2))
        return 0
    if os.getuid()==0: parser.error("Root/system install is forbidden")
    if output.exists(): parser.error("Output already exists; preserve each attempt separately")
    if shutil.disk_usage(ROOT).free<512*1024*1024: parser.error("Need512MiB free")
    if args.source_date_epoch<0: parser.error("Epoch must be nonnegative")
    for path in [args.python,args.pybind11_dir,args.dependency_site]:
        if not path.exists(): parser.error(f"Missing existing dependency: {path}")
    output.mkdir(parents=True,mode=0o700)
    started=time.monotonic()
    result={"status":"IN_PROGRESS","started_utc":datetime.now(timezone.utc).isoformat(),
            "scope":"WSL Ubuntu24.04 CPython3.12 amd64 private candidate extraction; no system installation",
            "download_bytes":0,"camera_opened":False,"sdk_bundled":False,"firmware_bundled":False,
            "system_installed":False,"license_selected":True,"source_date_epoch":args.source_date_epoch,
            "limits":{"deadline_s":RUN_DEADLINE,"per_build_s":240,"memory_bytes":MEMORY_LIMIT,
                      "threads":2,"output_bytes":MAX_OUTPUT},"steps":[]}
    def save(): (output/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    def run(name,argv,timeout=120,cwd=None,extra_env=None):
        remaining=RUN_DEADLINE-(time.monotonic()-started)
        if remaining<=0: raise RuntimeError("Overall deadline reached")
        timeout=min(timeout,remaining)
        env={k:v for k,v in os.environ.items() if k not in [
            "PYTHONPATH","LD_LIBRARY_PATH","PYTHONHOME","CMAKE_PREFIX_PATH","CPATH",
            "LIBRARY_PATH","PKG_CONFIG_PATH"]}
        env.update({"PYTHONDONTWRITEBYTECODE":"1","PYTHONNOUSERSITE":"1",
                    "SOURCE_DATE_EPOCH":str(args.source_date_epoch),"LC_ALL":"C",
                    "OMP_NUM_THREADS":"1","OPENBLAS_NUM_THREADS":"1"})
        if extra_env: env.update(extra_env)
        begin=time.monotonic()
        try:
            process=subprocess.Popen([str(x) for x in argv],cwd=cwd or ROOT,env=env,
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,
                start_new_session=True,preexec_fn=limited)
            stdout,stderr=process.communicate(timeout=timeout)
            completed=subprocess.CompletedProcess([str(x) for x in argv],process.returncode,stdout,stderr)
        except subprocess.TimeoutExpired:
            # cmake/ninja/compiler children inherit this private process group.
            # Killing only cmake would leave a build running beyond the budget.
            os.killpg(process.pid,signal.SIGTERM)
            try: stdout,stderr=process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid,signal.SIGKILL)
                stdout,stderr=process.communicate()
            (output/f"{name}.stdout").write_text(stdout)
            (output/f"{name}.stderr").write_text(stderr)
            result["steps"].append({"name":name,"command":[str(x) for x in argv],
                                   "status":"TIMEOUT","wall_s":time.monotonic()-begin})
            save()
            raise
        (output/f"{name}.stdout").write_text(completed.stdout)
        (output/f"{name}.stderr").write_text(completed.stderr)
        result["steps"].append({"name":name,"command":[str(x) for x in argv],
            "exit_code":completed.returncode,"wall_s":time.monotonic()-begin,
            "stdout_sha256":sha(output/f"{name}.stdout"),"stderr_sha256":sha(output/f"{name}.stderr")})
        save()
        if size(output)>MAX_OUTPUT: raise RuntimeError("Output byte ceiling exceeded")
        if completed.returncode: raise RuntimeError(f"{name} exit {completed.returncode}")
        return completed.stdout
    save()
    try:
        release=dict(l.split("=",1) for l in Path("/etc/os-release").read_text().splitlines() if "=" in l)
        if release.get("ID","").strip('"')!="ubuntu" or release.get("VERSION_ID","").strip('"')!="24.04":
            raise RuntimeError("This candidate is bounded to Ubuntu24.04")
        architecture=run("architecture",["dpkg","--print-architecture"]).strip()
        if architecture!="amd64": raise RuntimeError("Only current amd64 ABI is qualified")
        version=json.loads(run("python-abi",[args.python,"-I","-S","-c",
            "import json,sys,sysconfig; print(json.dumps({'version':list(sys.version_info[:2]),'soabi':sysconfig.get_config_var('SOABI')}))"]))
        if version["version"]!=[3,12]: raise RuntimeError("Candidate requires CPython3.12")
        source_files=[ROOT/"LICENSE",ROOT/"CMakeLists.txt",ROOT/"config/t265_rebornConfig.cmake.in",
                      ROOT/"native/bindings.cpp",ROOT/"include/t265_reborn/geometry.hpp",
                      ROOT/"packaging/clean_consumer.py",Path(__file__).resolve(),
                      *sorted((ROOT/"src/t265_reborn").glob("*.py"))]
        result["source_sha256"]={str(p.relative_to(ROOT)):sha(p) for p in source_files}
        result["source_head"]=run("source-head",["git","rev-parse","HEAD"]).strip()
        result["python_abi"]=version
        result["architecture"]=architecture
        result["kernel"]=run("kernel",["uname","-r"]).strip()
        build=output/"build"
        stage=output/"stage"
        run("configure",["cmake","-S",ROOT,"-B",build,"-G","Ninja","-DCMAKE_BUILD_TYPE=Release",
            "-DCMAKE_INSTALL_PREFIX=/usr","-DREBORN_BUILD_PYTHON=ON",
            "-DREBORN_INSTALL_PYTHON_PACKAGE=ON","-DREBORN_PYTHON_INSTALL_DIR=lib/python3/dist-packages",
            "-DREBORN_BUILD_LEGACY_TOOLS=OFF",f"-DPython_EXECUTABLE={args.python}",
            f"-Dpybind11_DIR={args.pybind11_dir}"])
        run("build",["cmake","--build",build,"--parallel","2"],timeout=240)
        run("ctest",["ctest","--test-dir",build,"--output-on-failure"],timeout=60)
        run("stage",["cmake","--install",build],extra_env={"DESTDIR":str(stage)})
        native=list(stage.glob("usr/lib/python3/dist-packages/t265_reborn/_native*.so"))
        if len(native)!=1 or version["soabi"] not in native[0].name: raise RuntimeError("Native Python ABI mismatch")
        dynamic=run("elf",["readelf","-d",native[0]])
        needed=re.findall(r"\(NEEDED\).*Shared library: \[([^]]+)\]",dynamic)
        if set(needed)!=ALLOWED_NEEDED: raise RuntimeError(f"Unexpected/missing dynamic dependency: {needed}")
        if re.search(r"\((?:RPATH|RUNPATH)\)",dynamic): raise RuntimeError("Native runtime search path is not isolated")
        result["native"]={"sha256":sha(native[0]),"needed":needed,"rpath":None}
        resolved=run("ldd",["ldd",native[0]])
        if "not found" in resolved: raise RuntimeError("Unresolved ELF dependency")
        owners={}
        for soname,actual in re.findall(r"^\s*(\S+)\s+=>\s+(/\S+)",resolved,re.M):
            actual=Path(actual).resolve()
            owner=run("owner-"+soname,["dpkg-query","-S",actual]).split(": "+str(actual))[0]
            owners[soname]={"path":str(actual),"sha256":sha(actual),"package":owner}
        if any(not owners[s]["package"].startswith("liboctomap1.9t64:") for s in
               ["liboctomap.so.1.9","liboctomath.so.1.9"]):
            raise RuntimeError("Unqualified OctoMap Debian ABI ownership")
        result["native"]["resolved_dependencies"]=owners
        payload=[p for p in stage.rglob("*") if p.is_file()]
        if any(any(s in str(p.relative_to(stage)).lower() for s in
            ["librealsense","pyrealsense","firmware","udev","systemd"]) for p in payload):
            raise RuntimeError("SDK/firmware/system configuration appeared in candidate")
        doc=stage/"usr/share/doc/t265-reborn-local"
        doc.mkdir(parents=True)
        shutil.copyfile(ROOT / "LICENSE", doc / "copyright")
        provenance={"source_head":result["source_head"],"source_sha256":result["source_sha256"],
                    "python_abi":version,"architecture":architecture,"native":result["native"],
                    "scope":"Internal candidate with MIT project code. Binary distribution review pending",
                    "sdk_bundled":False,"firmware_bundled":False}
        (doc/"provenance.json").write_text(json.dumps(provenance,indent=2)+"\n")
        (doc/"README.local").write_text(
            "Internal test package. See copyright for the MIT terms on project code.\n"
            "Core/NumPy runtime; depth additionally needs OpenCV>=4.8,<5.\n"
            "GUI additionally needs Plotly>=5,<6; ROS remains a separate optional runtime.\n"
            "No SDK, firmware, USB rules, service or camera transport is included.\n")
        control=stage/"DEBIAN"
        control.mkdir()
        installed_size=(size(stage)+1023)//1024
        (control/"control").write_text(
            "Package: t265-reborn-local\nVersion: 0.1.0-0local1\nSection: misc\nPriority: optional\n"
            f"Architecture: {architecture}\nMaintainer: Local development candidate <local@example.invalid>\n"
            "Depends: python3 (>= 3.12), python3 (<< 3.13), python3-numpy (>= 1.24), "
            "python3-numpy (<< 3), liboctomap1.9t64, libstdc++6, libgcc-s1, libc6\n"
            f"Installed-Size: {installed_size}\n"
            "Description: Private sensor-neutral T265 reborn runtime candidate\n"
            " Local development package. External dependencies retain their terms.\n"
            " SDK, firmware, hardware transport and ROS runtime are not bundled.\n")
        for p in [stage,*stage.rglob("*")]:
            if not p.is_symlink(): os.utime(p,(args.source_date_epoch,args.source_date_epoch))
        deb=output/f"t265-reborn-local_0.1.0-0local1_{architecture}.deb"
        deb_repeat=output/f"t265-reborn-local-repeat_{architecture}.deb"
        for label,dest in [("deb-build",deb),("deb-repack",deb_repeat)]:
            run(label,["dpkg-deb","--root-owner-group","--build",stage,dest],timeout=60)
        result["package"]={"sha256":sha(deb),"repeat_sha256":sha(deb_repeat),
                          "bytes":deb.stat().st_size,"repack_same_verified_stage":sha(deb)==sha(deb_repeat),
                          "independent_build_reproducible":"NOT_TESTED"}
        if not result["package"]["repack_same_verified_stage"]: raise RuntimeError("Same-stage deterministic repack failed")
        run("deb-info",["dpkg-deb","--info",deb])
        listing=run("deb-contents",["dpkg-deb","--contents",deb])
        if any(x in listing for x in ["postinst","preinst","prerm","postrm"]): raise RuntimeError("Maintainer script forbidden")
        extracted=output/"extracted"
        run("deb-extract",["dpkg-deb","--extract",deb,extracted])
        payload_hashes={str(p.relative_to(stage)):sha(p) for p in stage.rglob("*")
                        if p.is_file() and not p.is_relative_to(control)}
        for name,digest in payload_hashes.items():
            if sha(extracted/name)!=digest: raise RuntimeError(f"Extracted payload mismatch: {name}")
        (output/"payload-manifest.json").write_text(json.dumps(payload_hashes,indent=2)+"\n")
        result["payload"]={"files":len(payload_hashes),"manifest_sha256":sha(output/"payload-manifest.json"),
                           "all_extract_hashes_match":True}
        consumer=output/"consumer"
        consumer.mkdir()
        shutil.copyfile(ROOT/"packaging/clean_consumer.py",consumer/"clean_consumer.py")
        result["python_consumer"]=json.loads(run("python-consumer",["/usr/bin/python3","-I","-S","-B",
            consumer/"clean_consumer.py","--runtime",extracted/"usr/lib/python3/dist-packages",
            "--dependency-site",args.dependency_site],cwd=consumer,timeout=60))
        cpp=consumer/"cpp"
        cpp.mkdir()
        (cpp/"CMakeLists.txt").write_text(
            "cmake_minimum_required(VERSION 3.22)\nproject(clean_consumer LANGUAGES CXX)\n"
            "find_package(t265_reborn 0.1 CONFIG REQUIRED)\nadd_executable(consumer consumer.cpp)\n"
            "target_link_libraries(consumer PRIVATE t265_reborn::reborn_geometry)\n")
        (cpp/"consumer.cpp").write_text(
            '#include <t265_reborn/geometry.hpp>\n#include <cmath>\nint main(){'
            'auto z=t265_reborn::depth_from_disparity(8.f,160.,.1,0.,8.);'
            'auto p=t265_reborn::deproject(0.,0.,z,{160.,160.,0.,0.});'
            'return std::abs(z-2.f)<1e-6 && std::abs(p[2]-2.)<1e-6 ? 0:1;}\n')
        run("cpp-configure",["cmake","-S",cpp,"-B",consumer/"cpp-build","-G","Ninja",
            f"-DCMAKE_PREFIX_PATH={extracted/'usr'}"])
        run("cpp-build",["cmake","--build",consumer/"cpp-build","--parallel","2"],timeout=120)
        run("cpp-consumer",[consumer/"cpp-build/consumer"])
        for p in (extracted/"usr/lib/cmake/t265_reborn").glob("*.cmake"):
            if str(ROOT) in p.read_text(): raise RuntimeError("Installed CMake export embeds checkout path")
        result["cpp_consumer"]="PASS_FIND_PACKAGE_FROM_EXTRACTED_PREFIX"
        result["native_ubuntu_hardware"]="NOT_TESTED"
        result["ros_live_clock_tf"]="NOT_TESTED"
        result["status"]="PASS_PRIVATE_EXTRACTION_AND_CONSUMERS"
    except Exception as exc:
        result["status"]="FAIL"
        result["failure"]={"type":type(exc).__name__,"message":str(exc)}
    result["wall_s"]=time.monotonic()-started
    result["output_bytes"]=size(output)
    save()
    print(json.dumps({k:result[k] for k in ["status","wall_s","output_bytes"]},indent=2))
    return 0 if result["status"].startswith("PASS") else 1

if __name__=="__main__":
    raise SystemExit(main())
