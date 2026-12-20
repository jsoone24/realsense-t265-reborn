#!/usr/bin/env python3
"""One user-approved SDK hardware_reset of the attached T265 (volatile device restart).

The device reboots into its boot loader and re-enumerates; RAM firmware is reloaded by
the next SDK initialization. No persistent flash, calibration or map write.
"""
import json, time
import pyrealsense2 as rs
ctx = rs.context()
devices = [d for d in ctx.query_devices()
           if d.supports(rs.camera_info.product_id) and d.get_info(rs.camera_info.product_id).upper() == '0B37']
if len(devices) != 1:
    raise SystemExit(json.dumps({'status': 'FAIL', 'reason': f'expected one runtime T265, saw {len(devices)}'}))
begin = time.monotonic()
devices[0].hardware_reset()
print(json.dumps({'status': 'RESET_REQUESTED', 'call_s': round(time.monotonic()-begin, 3)}))
