#!/usr/bin/env python3
"""Guarded, explicit Windows USB actions. Each mutation requires user approval."""
import argparse
import base64
import json
import re
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
EXE = "/mnt/c/Program Files/usbipd-win/usbipd.exe"


def state(busid):
    output = subprocess.check_output([EXE,"state"],timeout=20,text=True)
    rows=json.loads(output).get("Devices",[])
    matches=[d for d in rows if d.get("BusId")==busid and
             any(k in d.get("InstanceId","").upper() for k in
                 ["VID_03E7&PID_2150","VID_8087&PID_0B37"])]
    (ROOT/"private/diagnostics/usbipd-t265-state.json").write_text(json.dumps(matches,indent=2)+"\n")
    return matches


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["state","bind","attach","detach","unbind"])
    parser.add_argument("--busid",default="8-3",help="Explicitly verified and approved T265 bus ID")
    parser.add_argument("--force",action="store_true",help="bind only: changes Windows device driver; separate approval required")
    args=parser.parse_args()
    if args.force and args.action != "bind":
        raise SystemExit("--force is valid only with bind")
    if not re.fullmatch(r"[0-9]+-[0-9]+",args.busid):
        raise SystemExit("Invalid bus ID")
    matches=state(args.busid)
    if not matches:
        raise SystemExit("BLOCKED: approved port does not currently identify as T265; no action taken")
    if args.action in ("bind","unbind"):
        extra=",'--force'" if args.force else ""
        script=f'''$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'
$p=Start-Process -FilePath 'C:\\Program Files\\usbipd-win\\usbipd.exe' -Verb RunAs -PassThru -ArgumentList '{args.action}','--busid','{args.busid}'{extra}
if (-not $p.WaitForExit(180000)) {{ Write-Output 'UAC action still pending'; exit 3 }}
Write-Output "ActionExitCode=$($p.ExitCode)"
exit $p.ExitCode
'''
        encoded=base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        subprocess.run(["/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe",
                        "-NoProfile","-NonInteractive","-EncodedCommand",encoded],check=True,timeout=200)
    elif args.action in ("attach","detach"):
        cmd=[EXE,args.action,"--busid",args.busid]
        if args.action=="attach": cmd += ["--wsl","Ubuntu"]
        subprocess.run(cmd,check=True,timeout=60)
    for row in state(args.busid):
        print(json.dumps({"busid":row["BusId"],"description":row["Description"],
                          "shared":bool(row.get("PersistedGuid")),
                          "attached":bool(row.get("ClientIPAddress"))}))


if __name__=="__main__": main()
