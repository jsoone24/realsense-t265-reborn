#!/usr/bin/env python3
"""Bounded WSLg window check. Reads X11 metadata only, never screenshots."""
import argparse
import ctypes as c
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--bag', type=Path, help='Private recorded input to the original Viewer')
parser.add_argument('--observe-seconds', type=int, choices=range(601), default=0,
                    help='Keep the window open for human inspection, up to ten minutes')
parser.add_argument('--report-dir', type=Path, default=ROOT/'private/diagnostics')
args = parser.parse_args()
log_dir = args.report_dir.resolve()
log_dir.relative_to((ROOT/'private').resolve())
if args.bag:
    args.bag = args.bag.resolve(strict=True)
    args.bag.relative_to((ROOT/'private').resolve())
log_dir.mkdir(parents=True, exist_ok=True)
x = c.CDLL("libX11.so.6")
x.XOpenDisplay.argtypes = [c.c_char_p]; x.XOpenDisplay.restype = c.c_void_p
x.XDefaultRootWindow.argtypes = [c.c_void_p]; x.XDefaultRootWindow.restype = c.c_ulong
x.XQueryTree.argtypes = [c.c_void_p,c.c_ulong,c.POINTER(c.c_ulong),c.POINTER(c.c_ulong),c.POINTER(c.POINTER(c.c_ulong)),c.POINTER(c.c_uint)]
x.XFetchName.argtypes = [c.c_void_p,c.c_ulong,c.POINTER(c.c_void_p)]
x.XFree.argtypes = [c.c_void_p]
x.XCloseDisplay.argtypes = [c.c_void_p]
display = x.XOpenDisplay(None)
if not display:
    raise SystemExit("BLOCKED: Cannot open the configured X11 display")
root = x.XDefaultRootWindow(display)


def windows(window_root=root, depth=0):
    children = c.POINTER(c.c_ulong)(); count=c.c_uint(); parent=c.c_ulong(); returned_root=c.c_ulong()
    result={}
    if x.XQueryTree(display,window_root,c.byref(returned_root),c.byref(parent),c.byref(children),c.byref(count)):
        for window in children[:count.value]:
            name=c.c_void_p()
            if x.XFetchName(display,window,c.byref(name)) and name.value:
                title=c.string_at(name).decode(errors="replace")
                if "RealSense" in title: result[window]=title
                x.XFree(name)
            if depth < 3:
                result.update(windows(window,depth+1))
        if children: x.XFree(children)
    return result


before=windows(); process=None
try:
    with (log_dir/"viewer-launch.log").open("w") as log:
        command=["bash",str(ROOT/"scripts/run_legacy.sh"),"realsense-viewer"]
        if args.bag: command.append(str(args.bag))
        process=subprocess.Popen(command,
                                 cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
        found={}; started=time.monotonic()
        while time.monotonic()-started < 15 and process.poll() is None:
            found={w:t for w,t in windows().items() if w not in before}
            if found: break
            time.sleep(.2)
        result={"window_created":bool(found),"window_titles":list(found.values()),
                "process_running":process.poll() is None,"camera_display":"NOT_TESTED",
                "human_visual_confirmation":"NOT_TESTED","elapsed_s":time.monotonic()-started}
        result['mode']='recording' if args.bag else 'window-only'
        (log_dir/"viewer-window.json").write_text(json.dumps(result,indent=2)+"\n")
        if found and args.observe_seconds:
            print(json.dumps({'window_created':True, 'mode':result['mode'],
                              'observation_seconds':args.observe_seconds}),flush=True)
            end=time.monotonic()+args.observe_seconds
            while process.poll() is None and time.monotonic()<end:
                time.sleep(.2)
        if not found and process.poll() is None:
            with (log_dir/"viewer-startup-stack.txt").open("w") as debug:
                subprocess.run(["gdb","--batch","-ex","set debuginfod enabled off",
                    "-ex","thread apply all bt 8","-p",str(process.pid)],
                    stdout=debug,stderr=subprocess.STDOUT,timeout=20)
        if found:
            # Request close through the window manager protocol, only for newly created windows.
            class Client(c.Structure):
                _fields_=[("type",c.c_int),("serial",c.c_ulong),("send_event",c.c_int),
                          ("display",c.c_void_p),("window",c.c_ulong),("message_type",c.c_ulong),
                          ("format",c.c_int),("data",c.c_long*5)]
            class Event(c.Union):
                _fields_=[("client",Client),("padding",c.c_long*24)]
            x.XInternAtom.argtypes=[c.c_void_p,c.c_char_p,c.c_int];x.XInternAtom.restype=c.c_ulong
            x.XSendEvent.argtypes=[c.c_void_p,c.c_ulong,c.c_int,c.c_long,c.POINTER(Event)]
            x.XFlush.argtypes=[c.c_void_p]
            for window in found:
                event=Event();event.client.type=33;event.client.display=display;event.client.window=window
                event.client.message_type=x.XInternAtom(display,b"WM_PROTOCOLS",0);event.client.format=32
                event.client.data[0]=x.XInternAtom(display,b"WM_DELETE_WINDOW",0)
                x.XSendEvent(display,window,0,0,c.byref(event))
            x.XFlush(display)
        try: result["exit_code"]=process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.terminate();result["forced_termination"]=True
            try: result["exit_code"]=process.wait(timeout=3)
            except subprocess.TimeoutExpired: process.kill();result["exit_code"]=process.wait()
        (log_dir/"viewer-window.json").write_text(json.dumps(result,indent=2)+"\n")
        print(json.dumps(result,indent=2))
finally:
    if process and process.poll() is None:
        process.terminate()
    x.XCloseDisplay(display)
