#!/usr/bin/env python3
"""Explicitly approved root attach/detach for the one loopback T265 transport."""
import argparse
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import time

ROOT=Path(__file__).resolve().parents[1]
USBIP='/mnt/c/Program Files/usbipd-win/WSL/usbip'
STATUS=Path('/sys/devices/platform/vhci_hcd.0/status')


def rows():
    result={}
    for line in STATUS.read_text().splitlines()[1:]:
        fields=line.split()
        result[int(fields[1])]=dict(status=int(fields[2]),device=fields[4],local_bus=fields[6])
    return result


def exact(sock,size):
    data=b''
    while len(data)<size:
        part=sock.recv(size-len(data))
        if not part: raise RuntimeError('Short USB/IP descriptor')
        data+=part
    return data


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['attach','detach'])
    p.add_argument('--session',required=True,type=Path)
    a=p.parse_args()
    session=a.session.resolve(strict=True);session.relative_to((ROOT/'private/winusb-transport').resolve())
    if os.geteuid()!=0:raise RuntimeError('This kernel operation requires explicit root approval')
    record=session/'kernel-attachment.json'
    if a.action=='attach':
        if record.exists():raise RuntimeError('Refusing to overwrite an attachment record')
        with socket.create_connection(('127.0.0.1',3241),timeout=30) as s:  # slow Windows worker start under load
            s.sendall(bytes.fromhex('0111800500000000'))
            header=struct.unpack('!HHII',exact(s,12))
            if header!=(0x111,5,0,1):raise RuntimeError('Expected one export')
            descriptor=struct.unpack('!256s32sIIIHHHBBBBBB',exact(s,312))
            if descriptor[1].rstrip(b'\0')!=b'1-1' or (descriptor[5],descriptor[6]) not in [(0x3e7,0x2150),(0x8087,0x0b37)]:
                raise RuntimeError('Export is not the approved T265')
            exact(s,descriptor[-1]*4)
        before=rows()
        command=[USBIP,'--tcp-port','3241','attach','--remote','127.0.0.1','--busid','1-1']
        result=subprocess.run(command,capture_output=True,text=True,timeout=60)
        (session/'kernel-attach.stdout').write_text(result.stdout)
        (session/'kernel-attach.stderr').write_text(result.stderr)
        if result.returncode:raise RuntimeError('Kernel attach command failed')
        deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            now=rows();changed=[(port,row) for port,row in now.items() if row!=before[port] and row['status']==6 and row['device']=='00010001' and row['local_bus']!='0-0']
            if len(changed)==1:break
            time.sleep(.1)
        else:raise RuntimeError('Did not observe exactly one attached virtual port')
        port,row=changed[0]
        device_path=Path('/sys/bus/usb/devices')/row['local_bus']
        # The vhci port reports "used" before the kernel finishes enumeration.
        while not (device_path/'idProduct').exists() and time.monotonic()<deadline+8:
            time.sleep(.1)
        actual=(int((device_path/'idVendor').read_text(),16),int((device_path/'idProduct').read_text(),16))
        if actual!=(descriptor[5],descriptor[6]):
            raise RuntimeError('Enumerated virtual device identity mismatch')
        data={'port':port,**row,'export_vid':descriptor[5],'export_pid':descriptor[6]}
        record.write_text(json.dumps(data,indent=2)+'\n');print(json.dumps(data))
    else:
        saved=json.loads(record.read_text());current=rows()[saved['port']]
        if current['status']==4:
            print('Already detached');return
        if current['device']!=saved['device'] or current['local_bus']!=saved['local_bus']:
            raise RuntimeError('Virtual port identity changed; refusing detach')
        result=subprocess.run([USBIP,'detach','--port',str(saved['port'])],capture_output=True,text=True,timeout=10)
        (session/'kernel-detach.txt').write_text(result.stdout+result.stderr)
        if result.returncode:raise RuntimeError('Kernel detach command failed')
        print('Detached the recorded T265 virtual port')


if __name__=='__main__':main()
