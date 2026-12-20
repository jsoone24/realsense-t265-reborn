#!/usr/bin/env python3
"""One stdio USB/IP connection to the existing T265 WinUSB driver; no listener."""
import argparse
import errno
import json
import os
from pathlib import Path
import struct
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))  # Embedded Python uses an isolated ._pth.
from usbip_protocol import BUS_ID, DESC, Session, usbip_speed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=int, choices=range(1, 7201), metavar='1..7200', default=60)
    parser.add_argument('--probe', action='store_true')
    args = parser.parse_args()
    if sys.platform != 'win32':
        parser.error('The physical USB host must be Windows')
    sys.path.insert(0, str(ROOT / '.deps/windows-usbip'))
    import ctypes
    # This process only: keep USB completions ahead of the WSL VM's normal-priority vCPU
    # threads under host load. Ends with the process; no system setting is changed.
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    kernel32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    priority_set = bool(kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), 0x8000))
    import usb1
    watchdog = threading.Timer(args.seconds, lambda: os._exit(124))
    watchdog.daemon = True
    watchdog.start()
    ctx = usb1.USBContext()
    ctx.open()
    devices = [d for d in ctx.getDeviceList(skip_on_error=True)
               if (d.getVendorID(), d.getProductID()) in [(0x03e7, 0x2150), (0x8087, 0x0b37)]]
    if len(devices) != 1:
        raise RuntimeError('Expected exactly one T265 mode')
    dev = devices[0]
    handle = dev.open()  # WinUSB open only; never reset/detach kernel driver.
    configuration = handle.getConfiguration()
    configs = [c for c in dev.iterConfigurations() if c.getConfigurationValue() == configuration]
    if len(configs) != 1:
        raise RuntimeError('Unexpected active USB configuration')
    config = configs[0]
    settings = [next(iter(i)) for i in config.iterInterfaces()]
    endpoints = {e.getAddress(): e.getAttributes() & 3 for s in settings for e in s}
    if any(t not in (2, 3) for t in endpoints.values()):
        raise RuntimeError('Only bulk and interrupt endpoints are supported')
    if args.probe:
        data = handle.controlRead(0x80, 6, 0x100, 0, 18, timeout=1000)
        print(json.dumps(dict(status='PASS', python=sys.version.split()[0], vid=dev.getVendorID(), pid=dev.getProductID(),
                             speed=dev.getDeviceSpeed(), descriptor_bytes=len(data), endpoints=endpoints)))
        handle.close(); ctx.close(); watchdog.cancel()
        return
    import msvcrt
    msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
    msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
    output_lock = threading.Lock()
    closed = threading.Event()
    event_errors = []
    claimed = []
    transfers = set()

    def send(packet):
        with output_lock:
            sys.stdout.buffer.write(packet)
            sys.stdout.buffer.flush()

    status_map = {usb1.TRANSFER_COMPLETED: 0, usb1.TRANSFER_ERROR: -errno.EIO,
                  usb1.TRANSFER_TIMED_OUT: -errno.ETIMEDOUT, usb1.TRANSFER_CANCELLED: -errno.ECONNRESET,
                  usb1.TRANSFER_STALL: -errno.EPIPE, usb1.TRANSFER_NO_DEVICE: -errno.ENODEV,
                  usb1.TRANSFER_OVERFLOW: -errno.EOVERFLOW}

    class Backend:
        def descriptor(self):
            desc = DESC.pack(b'/reborn/t265/1-1', BUS_ID, 1, 1, usbip_speed(dev.getDeviceSpeed()),
                dev.getVendorID(), dev.getProductID(), dev.getbcdDevice(), dev.getDeviceClass(),
                dev.getDeviceSubClass(), dev.getDeviceProtocol(), configuration,
                dev.getNumConfigurations(), config.getNumInterfaces())
            interfaces = b''.join(struct.pack('!BBBB', s.getClass(), s.getSubClass(), s.getProtocol(), 0) for s in settings)
            return desc, interfaces

        def open(self):
            for s in settings:
                handle.claimInterface(s.getNumber())
                claimed.append(s.getNumber())

        def error_status(self, error):
            code = getattr(error, 'value', None)
            return {usb1.ERROR_TIMEOUT: -errno.ETIMEDOUT, usb1.ERROR_PIPE: -errno.EPIPE,
                    usb1.ERROR_NO_DEVICE: -errno.ENODEV, usb1.ERROR_BUSY: -errno.EBUSY,
                    usb1.ERROR_ACCESS: -errno.EACCES, usb1.ERROR_NOT_SUPPORTED: -errno.EOPNOTSUPP}.get(code, -errno.EIO)

        def control(self, kind, request, value, index, length, payload):
            if kind == 0 and request == 9:  # Already active config: do not reset the camera.
                if value != configuration or length:
                    raise usb1.USBErrorNotSupported()
                return 0, b''
            if kind == 0 and request == 5:  # Address belongs to the virtual host controller.
                return 0, b''
            if kind == 1 and request == 11:
                if value != 0 or index not in claimed:
                    raise usb1.USBErrorNotSupported()
                return 0, b''
            if kind == 2 and request == 1 and value == 0:
                handle.clearHalt(index)
                return 0, b''
            if kind & 0x80:
                data = bytes(handle.controlRead(kind, request, value, index, length, timeout=1000))
                return len(data), data
            return handle.controlWrite(kind, request, value, index, payload, timeout=1000), b''

        def submit(self, sequence, endpoint, length, payload, flags, complete):
            if endpoint not in endpoints:
                raise usb1.USBErrorPipe()
            transfer = handle.getTransfer(short_is_error=bool(flags & 1))
            def callback(done):
                try:
                    status = status_map.get(done.getStatus(), -errno.EIO)
                    actual = done.getActualLength()
                    data = bytes(done.getBuffer()[:actual]) if endpoint & 0x80 else b''
                    complete(sequence, status, actual, data)
                except (BrokenPipeError, OSError):
                    closed.set()
                finally:
                    transfers.discard(done)
            buffer = length if endpoint & 0x80 else payload
            setter = transfer.setBulk if endpoints[endpoint] == 2 else transfer.setInterrupt
            setter(endpoint, buffer, callback, timeout=0)
            transfers.add(transfer)
            try: transfer.submit()
            except Exception:
                transfers.discard(transfer)
                raise
            return transfer

        def cancel(self, transfer):
            try: transfer.cancel()
            except usb1.USBErrorNotFound: pass  # Completion callback is already queued.

        def close(self):
            for transfer in list(transfers):
                self.cancel(transfer)
            deadline = time.monotonic() + 2
            while transfers and time.monotonic() < deadline:
                time.sleep(.01)
            closed.set()

    def events():
        while not closed.is_set():
            try: ctx.handleEventsTimeout(tv=.02)
            except usb1.USBErrorInterrupted: pass
            except Exception as error:
                event_errors.append(type(error).__name__)
                closed.set()
                break

    thread = threading.Thread(target=events, daemon=True)
    thread.start()
    backend = Backend()
    session = Session(sys.stdin.buffer, send, backend)

    def monitor():
        # libusb on Windows has no hotplug events. Forwarding NO_DEVICE statuses alone
        # left the USB/IP connection open after a cable pull, so the WSL kernel never
        # saw a disconnect. Poll presence and end the connection when the device is gone.
        identity = (dev.getBusNumber(), dev.getDeviceAddress(), dev.getVendorID(), dev.getProductID())
        while not closed.wait(1.):
            try:
                present = any((d.getBusNumber(), d.getDeviceAddress(), d.getVendorID(), d.getProductID()) == identity
                              for d in ctx.getDeviceList(skip_on_error=True))
            except Exception:
                continue
            if not present:
                print(json.dumps({'status': 'DEVICE_LOST', 'counts': session.counts}), file=sys.stderr, flush=True)
                for transfer in list(transfers):
                    backend.cancel(transfer)
                os._exit(3)  # the WinUSB handle of a removed device is released by the OS

    if not args.probe:
        threading.Thread(target=monitor, daemon=True).start()
    try:
        session.run()
    finally:
        backend.close()
        thread.join(timeout=2)
        # Never close a handle while a submitted transfer still owns it.
        if transfers:
            print(json.dumps({'status': 'TRANSFER_CLEANUP_TIMEOUT'}), file=sys.stderr)
            os._exit(125)
        for interface in reversed(claimed):
            handle.releaseInterface(interface)
        handle.close()
        ctx.close()
        watchdog.cancel()
        print(json.dumps({'status': 'CLOSED', 'python': sys.version.split()[0], 'counts': session.counts, 'event_errors': event_errors,
                          'above_normal_priority': priority_set}), file=sys.stderr)


if __name__ == '__main__':
    main()
