"""Bounded RViz2 window/subscription/log check against the synthetic publisher.

Run: scripts/ros_viz.sh python tests/check_ros_viz_rviz.py [--gl auto|system|software|d3d12]
(--gl maps to T265_REBORN_RVIZ_GL of scripts/ros_viz.sh; system = host Mesa default.)
RViz2 runs under `timeout -s INT 40` with --ogre-log so the actual GL_RENDERER is recorded. Evidence: rviz node discovered, every configured topic
has an RViz subscription, an X11 top-level RViz window is viewable (plus a capture),
and the RViz log has no ERROR or plugin/transform failure lines. This establishes
window creation and data delivery to RViz; it is not a user's visual confirmation.
Result: private/ros-viz/rviz-<mode>.json
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time

import rclpy

parser = argparse.ArgumentParser()
parser.add_argument('--gl', choices=['auto', 'system', 'software', 'd3d12'], default='auto',
                    help='launcher GL selection: auto (d3d12 if /dev/dxg), system, software (llvmpipe), d3d12')
parser.add_argument('--settle', type=float, default=18.0, help='seconds before probing (5..30)')
args = parser.parse_args()
assert 5 <= args.settle <= 30
mode = args.gl
out = Path('private/ros-viz')
out.mkdir(parents=True, exist_ok=True)
TOPICS = ['/tf', '/tf_static', '/t265/trajectory', '/t265/pose', '/t265/points',
          '/t265/map_cloud', '/t265/depth/image_rect']
BAD = re.compile(r'\[ERROR\]|\[FATAL\]|Failed to load|PluginlibFactory|could not be found|No transform|'
                 r'Lookup would require extrapolation|does not exist|Segmentation fault|core dumped|'
                 r'dumped core|terminate called|Exception', re.I)

pub_log = (out / f'rviz-{mode}-publisher.log').open('w')
rviz_log_path = out / f'rviz-{mode}.log'
rviz_log = rviz_log_path.open('w')
env = dict(os.environ)
for key in ('LIBGL_ALWAYS_SOFTWARE', 'GALLIUM_DRIVER', 'MESA_LOADER_DRIVER_OVERRIDE'):
    env.pop(key, None)
env['T265_REBORN_RVIZ_GL'] = args.gl
publisher = subprocess.Popen(['bash', 'scripts/ros_viz.sh', 'python', 'examples/ros_viz_synthetic.py',
                              '--duration', '45'], stdout=pub_log, stderr=subprocess.STDOUT)
time.sleep(1.0)
rviz = subprocess.Popen(['timeout', '-s', 'INT', '40', 'bash', 'scripts/ros_viz.sh', 'rviz2', '--ogre-log',
                         '-d', 'config/rviz/t265_live.rviz'],
                        stdout=rviz_log, stderr=subprocess.STDOUT, env=env)
rclpy.init()
node = rclpy.create_node('t265_reborn_rviz_check')
result = {'mode': mode, 'display': os.environ.get('DISPLAY'), 'wayland': os.environ.get('WAYLAND_DISPLAY'),
          't265_reborn_rviz_gl': args.gl}
try:
    deadline = time.monotonic() + args.settle
    while time.monotonic() < deadline:
        rclpy.spin_once(node, timeout_sec=0.1)
    result['rviz_alive_at_probe'] = rviz.poll() is None
    result['nodes'] = sorted(n for n in node.get_node_names() if 'rviz' in n)
    result['rviz_subscriptions'] = {}
    for topic in TOPICS:
        infos = node.get_subscriptions_info_by_topic(topic)
        # RViz's TF listener runs in its own internal node, so count every subscriber except this checker.
        result['rviz_subscriptions'][topic] = sum(i.node_name != 't265_reborn_rviz_check' for i in infos)
        result.setdefault('subscriber_nodes', {})[topic] = sorted({i.node_name for i in infos})
    probe = subprocess.run(['python3', 'scripts/x11_window_probe.py', '--name', 'RViz',
                            '--screenshot', str(out / f'rviz-{mode}.png')],
                           capture_output=True, text=True, timeout=60)
    result['x11_probe'] = json.loads(probe.stdout) if probe.stdout.strip().startswith('{') else probe.stderr
    rviz.wait(timeout=40)
    result['rviz_exit'] = rviz.returncode  # 124 = stopped by the bounded timeout, as intended
finally:
    for proc in (rviz, publisher):
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
    pub_log.close()
    rviz_log.close()
    node.destroy_node()
    rclpy.shutdown()

text = rviz_log_path.read_text(errors='replace')
result['opengl_lines'] = [l for l in text.splitlines()
                          if any(k in l for k in ('OpenGl version', 'GL_RENDERER', 'GL_VENDOR', 'GL_VERSION ='))][:6]
renderer = [l.split('GL_RENDERER = ', 1)[1] for l in text.splitlines() if 'GL_RENDERER = ' in l]
result['gl_renderer'] = renderer[0] if renderer else None
result['bad_log_lines'] = [l for l in text.splitlines() if BAD.search(l)][:40]
result['warn_lines'] = [l for l in text.splitlines() if '[WARN]' in l and 'ScriptCompiler - deprecated' not in l
                        and 'uses an old format' not in l][:40]
x11 = result.get('x11_probe') if isinstance(result.get('x11_probe'), dict) else {}
checks = {
    'rviz_alive_at_probe': result['rviz_alive_at_probe'],
    'rviz_stopped_by_timeout': result.get('rviz_exit') == 124,
    'rviz_node_discovered': bool(result['nodes']),
    'all_topics_subscribed_by_rviz': all(v >= 1 for v in result['rviz_subscriptions'].values()),
    'x11_window_viewable': x11.get('status') == 'FOUND',
    'no_error_lines': not result['bad_log_lines'],
    'gl_renderer_reported': bool(result['gl_renderer']),
}
result['checks'] = checks
result['status'] = 'PASS_WINDOW_CREATED_NO_LOG_ERRORS' if all(checks.values()) else 'FAIL'
result['scope'] = ('window creation, RViz subscriptions and log only; user visual confirmation NOT established; '
                   'WSLg/XWayland on WSL2, not native Ubuntu or Nano')
(out / f'rviz-{mode}.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps({k: result[k] for k in ('status', 'checks', 'gl_renderer', 'bad_log_lines', 'warn_lines')}, indent=2))
raise SystemExit(0 if result['status'].startswith('PASS') else 1)
