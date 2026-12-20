#!/usr/bin/env python3
"""WSL loopback USB/IP to a bounded Windows WinUSB stdio worker. No UAC/service."""
import argparse
import datetime
import fcntl
import json
from pathlib import Path
import selectors
import socket
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
PORT = 3241


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=int, choices=range(10, 7201), metavar='10..7200', default=60)
    parser.add_argument('--run', action='store_true', help='Start bounded loopback transport; kernel attach is separate')
    parser.add_argument('--session', type=Path, help='Prepared directory under private/winusb-transport')
    args = parser.parse_args()
    if not args.run:
        print(json.dumps({'status':'PREPARED', 'listen':'127.0.0.1:3241', 'physical_backend':'Windows existing WinUSB',
                          'transport':'stdio pipes', 'service_changes':False, 'firewall_changes':False, 'seconds':args.seconds}))
        return
    directory = (args.session or ROOT / 'private/winusb-transport' / datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')).resolve()
    directory.relative_to((ROOT / 'private/winusb-transport').resolve())
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    if any(directory.iterdir()):
        raise RuntimeError('Session directory must be empty')
    lock = (ROOT / 'private/t265-transport.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    worker_path = subprocess.check_output(['wslpath','-w',str(ROOT/'tools/windows_usbip_worker.py')],text=True,timeout=5).strip()
    server = socket.socket()
    server.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
    server.bind(('127.0.0.1',PORT));server.listen(2);server.settimeout(.5)
    deadline=time.monotonic()+args.seconds
    result={'status':'LISTENING','listen':'127.0.0.1:3241','seconds':args.seconds,'connections':[]}
    (directory/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'directory':str(directory), **result}),flush=True)
    try:
        while time.monotonic()<deadline and not (directory/'stop').exists():
            try: client,address=server.accept()
            except socket.timeout: continue
            if address[0]!='127.0.0.1':client.close();continue
            # USB request/response latency must not wait for TCP's Nagle batching.
            # The first streaming trial showed a 46 ms median completion interval.
            client.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
            index=len(result['connections']);counts={'client_bytes':0,'host_bytes':0}
            counts['tcp_nodelay']=True
            log=(directory/f'worker-{index}.stderr').open('wb')
            remaining=max(1,min(7200,int(deadline-time.monotonic())))
            process=subprocess.Popen([str(ROOT/'.deps/windows-transport/python/python.exe'),'-B',worker_path,'--seconds',str(remaining)],
                                     stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log,bufsize=0)
            selector=selectors.DefaultSelector();selector.register(client,selectors.EVENT_READ,'client');selector.register(process.stdout,selectors.EVENT_READ,'host')
            try:
                client.settimeout(2)
                while process.poll() is None and time.monotonic()<deadline and not (directory/'stop').exists():
                    events=selector.select(.5)
                    done=False
                    for key,_ in events:
                        if key.data=='client':
                            data=client.recv(65536)
                            if not data:done=True;break
                            # FileIO.write can be short; preserve every protocol byte.
                            view=memoryview(data)
                            while view:
                                count=process.stdin.write(view)
                                if not count:raise BrokenPipeError('Worker input closed')
                                view=view[count:]
                            counts['client_bytes']+=len(data)
                        else:
                            data=process.stdout.read(65536)
                            if not data:done=True;break
                            client.sendall(data);counts['host_bytes']+=len(data)
                    if done:break
            except (BrokenPipeError,ConnectionError,OSError) as error:
                counts['transport_error']=type(error).__name__
            finally:
                selector.close();client.close()
                process.stdin.close()
                try:process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    try:process.wait(timeout=2)
                    except subprocess.TimeoutExpired:process.kill();process.wait(timeout=2)
                process.stdout.close();log.close()
                counts['worker_exit']=process.returncode
                result['connections'].append(counts)
                (directory/'result.json').write_text(json.dumps(result,indent=2)+'\n')
                print(json.dumps(counts),flush=True)
    finally:
        server.close();lock.close();result['status']='CLOSED'
        (directory/'result.json').write_text(json.dumps(result,indent=2)+'\n')


if __name__=='__main__':main()
