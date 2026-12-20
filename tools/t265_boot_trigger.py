#!/usr/bin/env python3
"""Let the isolated SDK perform its normal T265 boot-loader firmware upload, then exit.

Run with scripts/python_legacy.sh while a boot-mode (03e7:2150) T265 is attached.
The SDK's standard runtime initialization uploads the official image to RAM; the
device then re-enumerates as 8087:0b37. No persistent flash or calibration write.
"""
import argparse, json, time

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--seconds', type=float, default=12.)
a = p.parse_args()
import pyrealsense2 as rs
begin = time.monotonic()
ctx = rs.context()
seen = []
error = None
try:
    while time.monotonic()-begin < a.seconds:
        devices = ctx.query_devices()
        seen = [d.get_info(rs.camera_info.product_id) if d.supports(rs.camera_info.product_id) else '?' for d in devices]
        if seen:
            break
        time.sleep(.5)
except RuntimeError as e:
    error = str(e)
print(json.dumps({'elapsed_s': time.monotonic()-begin, 'devices_seen_in_wsl': seen, 'error': error}))
