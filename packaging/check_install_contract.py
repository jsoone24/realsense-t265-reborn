#!/usr/bin/env python3
"""Configure-only install contract regression; no hardware/build/system install."""
import argparse
import json
from pathlib import Path
import subprocess
import time

ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output",type=Path,required=True)
parser.add_argument("--python",required=True)
parser.add_argument("--pybind11-dir",required=True)
args=parser.parse_args()
output=args.output.resolve()
if not output.is_relative_to(ROOT/"private") or output.exists():
    parser.error("Need a new ignored private output")
output.mkdir(parents=True,mode=0o700)
rows=[]
for name,destination in [("absolute","/usr/lib/python3/dist-packages"),
                         ("traversal","lib/../escape"),("empty",""),
                         ("default",None)]:
    argv=["cmake","-S",str(ROOT),"-B",str(output/name),"-G","Ninja",
          f"-DPython_EXECUTABLE={args.python}",f"-Dpybind11_DIR={args.pybind11_dir}",
          "-DREBORN_BUILD_PYTHON=ON"]
    if destination is None:
        argv.append("-DREBORN_INSTALL_PYTHON_PACKAGE=OFF")
    else:
        argv.extend(["-DREBORN_INSTALL_PYTHON_PACKAGE=ON",
                     f"-DREBORN_PYTHON_INSTALL_DIR={destination}"])
    begin=time.monotonic()
    r=subprocess.run(argv,capture_output=True,text=True,timeout=120)
    (output/(name+".stdout")).write_text(r.stdout)
    (output/(name+".stderr")).write_text(r.stderr)
    row={"case":name,"command":argv,"exit_code":r.returncode,
         "wall_s":time.monotonic()-begin}
    if destination is None:
        script=(output/name/"cmake_install.cmake").read_text()
        row["pass"]=r.returncode==0 and '/t265_reborn"' in script and '/dist-packages/' not in script
    else:
        row["pass"]=r.returncode!=0 and "must be prefix-relative" in r.stderr
    rows.append(row)
result={"status":"PASS" if all(x["pass"] for x in rows) else "FAIL","cases":rows,
        "scope":"Configure-only; default native destination generated, not rebuilt"}
(output/"result.json").write_text(json.dumps(result,indent=2)+"\n")
print(json.dumps(result,indent=2))
raise SystemExit(0 if result["status"]=="PASS" else 1)
