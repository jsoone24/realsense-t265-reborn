#!/usr/bin/env python3
"""Republish a t265_reborn result stream (stdin or file) as ROS2 topics on this host.

Example (edge compute, local display; DDS stays on loopback):
  ssh jetson 'cd REPO && scripts/python_live.sh examples/live_mapper.py --source sdk \
     --seconds 120 --stream-out - --output private/edge-run' \
   | scripts/ros_viz.sh python tools/stream_to_ros.py
"""
import argparse, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('input', nargs='?', default='-')
p.add_argument('--cloud-stride', type=int, default=4)
p.add_argument('--summary', type=Path)
a = p.parse_args()
from t265_reborn.ros_live import RosLiveSink
from t265_reborn.stream import relay
sink = RosLiveSink(node_name='t265_stream_relay', cloud_stride=a.cloud_stride)
begin = time.monotonic()
source = sys.stdin.buffer if a.input == '-' else open(a.input, 'rb')
error = None
try:
    counts = relay(source, sink)
except Exception as e:  # report truncated/malformed input explicitly
    counts, error = {}, f'{type(e).__name__}: {e}'
finally:
    published = dict(sink.published)
    sink.close()
result = {'records': counts, 'ros_published': published, 'error': error, 'wall_s': time.monotonic()-begin}
print(json.dumps(result), file=sys.stderr)
if a.summary:
    a.summary.write_text(json.dumps(result, indent=2)+'\n')
sys.exit(1 if error else 0)
