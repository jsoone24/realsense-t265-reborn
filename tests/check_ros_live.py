#!/usr/bin/env python3
"""Bounded live ROS2 check of examples/live_mapper.py --ros (run via scripts/ros_viz.sh python).

Starts the mapper (paced recording or live SDK command supplied by the caller), subscribes
to every live topic and verifies: static/dynamic TF tree, depth/CameraInfo/points stamp
equality, depth stamps bracketed by pose TF within a tolerance, depth points landing on map
voxels after the TF chain at the same stamp, growth of map and trajectory, and ROS receive
lag relative to the mapped stamp. Optionally launches RViz2 and captures two window images.
"""
import argparse
import bisect
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))


def matrix(translation, q):
    from t265_reborn.geometry import quaternion_matrix
    t = np.eye(4)
    t[:3, :3] = quaternion_matrix(q)
    t[:3, 3] = translation
    return t


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--recording', type=Path, help='Paced neutral recording input')
    p.add_argument('--mapper-command', help='Full alternative mapper command (e.g. a live trial); JSON list')
    p.add_argument('--seconds', type=float, default=30.)
    p.add_argument('--rviz', action='store_true')
    p.add_argument('--tf-tolerance-ms', type=float, default=5.)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--mapper-args', default='--profile live-desktop --resize 424 400 --queue 1')
    a = p.parse_args()
    out = a.output.resolve()
    out.relative_to((ROOT/'private').resolve())
    out.mkdir(parents=True, exist_ok=False, mode=0o700)
    import rclpy
    from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy
    from tf2_msgs.msg import TFMessage
    from geometry_msgs.msg import PoseStamped
    from nav_msgs.msg import Path as PathMsg
    from sensor_msgs.msg import Image, CameraInfo, PointCloud2
    from std_msgs.msg import String
    rclpy.init()
    node = rclpy.create_node('t265_live_check')
    clock = node.get_clock()
    data = {'tf_static': [], 'tf': [], 'pose': [], 'trajectory': [], 'depth': [], 'camera_info': [],
            'points': [], 'map': [], 'cloud_map': [], 'status': []}

    def stamp(h):
        return h.stamp.sec+h.stamp.nanosec*1e-9

    def now():
        return clock.now().nanoseconds*1e-9

    def on_tf(m, static=False):
        for t in m.transforms:
            tr, r = t.transform.translation, t.transform.rotation
            data['tf_static' if static else 'tf'].append((stamp(t.header), t.header.frame_id, t.child_frame_id,
                                                          [tr.x, tr.y, tr.z], [r.x, r.y, r.z, r.w], now()))

    def cloud(m):  # x/y/z are the first three float32 fields (an intensity field may follow)
        if not m.width:
            return np.zeros((0, 3), np.float32)
        return np.frombuffer(bytes(m.data), '<f4').reshape(-1, m.point_step//4)[:, :3]

    latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL, reliability=ReliabilityPolicy.RELIABLE)
    subs = [node.create_subscription(TFMessage, '/tf', on_tf, 200),
            node.create_subscription(TFMessage, '/tf_static', lambda m: on_tf(m, True), latched),
            node.create_subscription(PoseStamped, '/t265/pose', lambda m: data['pose'].append((stamp(m.header), now())), 100),
            node.create_subscription(PathMsg, '/t265/trajectory', lambda m: data['trajectory'].append((stamp(m.header), len(m.poses), now())), latched),
            node.create_subscription(Image, '/t265/depth/image_rect', lambda m: data['depth'].append((stamp(m.header), m.width, m.height, m.encoding, now())), 5),
            node.create_subscription(CameraInfo, '/t265/depth/camera_info', lambda m: data['camera_info'].append((stamp(m.header), list(m.k), m.header.frame_id)), 5),
            node.create_subscription(PointCloud2, '/t265/points', lambda m: data['points'].append((stamp(m.header), m.header.frame_id, cloud(m), now())), 5),
            node.create_subscription(PointCloud2, '/t265/map_cloud', lambda m: data['map'].append((stamp(m.header), m.header.frame_id, cloud(m), now())), latched),
            node.create_subscription(PointCloud2, '/t265/cloud_map', lambda m: data['cloud_map'].append((stamp(m.header), m.header.frame_id, m.width, [f.name for f in m.fields], now())), latched),
            node.create_subscription(String, '/t265/status', lambda m: data['status'].append(json.loads(m.data)), 10)]
    procs = []
    logs = []
    result = {'checks': {}}
    try:
        if a.mapper_command:
            command = json.loads(a.mapper_command)
        else:
            command = ['bash', str(ROOT/'scripts/python_live.sh'), '-B', str(ROOT/'examples/live_mapper.py'),
                       '--source', 'recording', '--recording', str(a.recording), '--seconds', str(a.seconds),
                       '--ros', '--output', str(out/'mapper')] + a.mapper_args.split()
        result['mapper_command'] = command
        if a.rviz:
            log = (out/'rviz.log').open('w')
            logs.append(log)
            env = dict(os.environ, T265_REBORN_RVIZ_HOME=str(out/'rviz-home'))
            procs.append(subprocess.Popen(['timeout', '-s', 'INT', str(int(a.seconds+40)), 'bash', str(ROOT/'scripts/ros_viz.sh'),
                                           'rviz2', '-d', str(ROOT/'config/rviz/t265_live.rviz')],
                                          stdout=log, stderr=subprocess.STDOUT, env=env))
            settle = time.monotonic()+8
            while time.monotonic() < settle:
                rclpy.spin_once(node, timeout_sec=.1)
        log = (out/'mapper.log').open('w')
        logs.append(log)
        mapper = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
        procs.insert(0, mapper)
        shots = [a.seconds*.4, a.seconds*.95] if a.rviz else []

        def capture(i):
            probe = subprocess.run([sys.executable, str(ROOT/'scripts/x11_window_probe.py'), '--name', 'RViz',
                                    '--screenshot', str(out/f'rviz-{i}.png')], capture_output=True, text=True, timeout=60)
            result[f'rviz_probe_{i}'] = json.loads(probe.stdout) if probe.stdout.strip().startswith('{') else probe.stderr[-500:]

        begin = time.monotonic()
        publishers = set()
        while mapper.poll() is None and time.monotonic()-begin < a.seconds+120:
            rclpy.spin_once(node, timeout_sec=.05)
            if time.monotonic()-begin > min(10, a.seconds/2) and not publishers:
                # Concurrent runs on the same ROS domain would contaminate every check.
                publishers = {(i.node_namespace, i.node_name) for t in ('/t265/pose', '/t265/depth/image_rect')
                              for i in node.get_publishers_info_by_topic(t)} or {('', 'none')}
                result['publisher_nodes'] = sorted('/'.join(x) for x in publishers)
            if shots and time.monotonic()-begin >= shots[0]:
                capture(2-len(shots))
                shots.pop(0)
        end = time.monotonic()+2
        while time.monotonic() < end:
            rclpy.spin_once(node, timeout_sec=.05)
        # A mapper that ends before the last scheduled capture (e.g. remote start-up shorter
        # than assumed) must not skip it: RViz is still open with the latched map.
        result['rviz_late_captures'] = len(shots)
        while shots:
            capture(2-len(shots))
            shots.pop(0)
        result['mapper_exit'] = mapper.wait(timeout=30)
    finally:
        for proc in procs:
            if proc.poll() is None:
                proc.send_signal(2)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
        for log in logs:
            log.close()
        node.destroy_node()
        rclpy.shutdown()

    counts = {k: len(v) for k, v in data.items()}
    result['counts'] = counts
    statics = {(f, c): (t, q) for _, f, c, t, q, _ in data['tf_static']}
    c = result['checks']
    c['static_map_world'] = ('map', 't265_world') in statics
    c['static_pose_optical'] = ('t265_pose', 't265_left_rectified_optical') in statics
    poses = sorted((s, t, q) for s, f, ch, t, q, _ in data['tf'] if (f, ch) == ('t265_world', 't265_pose'))
    pose_times = [s for s, _, _ in poses]
    depth_stamps = [d[0] for d in data['depth']]
    info = {s for s, _, _ in data['camera_info']}
    pts = {s for s, _, _, _ in data['points']}
    c['depth_received'] = len(depth_stamps) > 0
    # Every received CameraInfo/points stamp must equal a depth stamp; subscriber-side
    # KEEP_LAST overflow can drop single messages, which is reported, not hidden.
    depth_set = set(depth_stamps)
    paired = [s in info and s in pts for s in depth_stamps[1:-1]]
    result['stamp_pairing'] = {'depth_without_info_or_points': int(len(paired)-sum(paired)),
                               'info_without_depth': len(info-depth_set), 'points_without_depth': len(pts-depth_set)}
    c['depth_info_points_same_stamps'] = (bool(paired) and sum(paired) >= .99*len(paired)
                                          and not info-depth_set and not pts-depth_set)
    gaps = []
    for s in depth_stamps:
        i = bisect.bisect_left(pose_times, s)
        near = [abs(pose_times[j]-s) for j in (i-1, i) if 0 <= j < len(pose_times)]
        gaps.append(min(near)*1000 if near else np.inf)
    result['depth_to_nearest_pose_tf_ms'] = {'p50': float(np.median(gaps)) if gaps else None,
                                             'max': float(np.max(gaps)) if gaps else None}
    c['depth_stamps_have_pose_tf'] = bool(gaps) and float(np.percentile(gaps, 95)) <= a.tf_tolerance_ms
    # Depth points -> map frame via the TF chain at the depth stamp; compare with the final map voxels.
    if c['static_map_world'] and c['static_pose_optical'] and data['points'] and data['map'] and poses:
        T_mw = matrix(*statics[('map', 't265_world')])
        T_po = matrix(*statics[('t265_pose', 't265_left_rectified_optical')])
        voxels = data['map'][-1][2]
        res = 0.08
        keys = set(map(tuple, np.floor(voxels/res).astype(int)))
        fractions = []
        for s, frame, cloud_points, _ in data['points'][len(data['points'])//2:]:
            i = bisect.bisect_left(pose_times, s)
            j = min(range(max(0, i-1), min(len(poses), i+1)), key=lambda k: abs(pose_times[k]-s))
            if abs(pose_times[j]-s) > a.tf_tolerance_ms/1000 or not len(cloud_points):
                continue
            T_wp = matrix(poses[j][1], poses[j][2])
            world = cloud_points[::7] @ (T_wp@T_po)[:3, :3].T + (T_wp@T_po)[:3, 3]
            cells = np.floor(world/res).astype(int)
            hit = [any((x+dx, y+dy, z+dz) in keys for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1))
                   for x, y, z in cells[np.linalg.norm(world-T_wp[:3, 3], axis=1) < 4]]
            if hit:
                fractions.append(float(np.mean(hit)))
        result['depth_points_on_map_voxels'] = {'frames': len(fractions),
                                               'median_fraction': float(np.median(fractions)) if fractions else None}
        result['map_frame'] = data['map'][-1][1]
        c['depth_aligned_with_map'] = bool(fractions) and float(np.median(fractions)) >= .5
        world_to_map_origin = (T_mw@np.r_[poses[-1][1], 1])[:3]
        result['last_pose_in_map'] = world_to_map_origin.tolist()
    widths = [len(m[2]) for m in data['map']]
    result['map_cells_first_last'] = [widths[0], widths[-1]] if widths else None
    c['map_grew'] = len(widths) >= 2 and widths[-1] > widths[0]
    # Display-only accumulated textured cloud: reported, not a gate (added after the first Nano demo).
    result['cloud_map'] = ({'messages': len(data['cloud_map']), 'frame': data['cloud_map'][-1][1],
                            'points_first_last': [data['cloud_map'][0][2], data['cloud_map'][-1][2]],
                            'fields': data['cloud_map'][-1][3]} if data['cloud_map'] else None)
    lengths = [t[1] for t in data['trajectory']]
    result['trajectory_len_first_last'] = [lengths[0], lengths[-1]] if lengths else None
    # The live Path appends only after >=1 cm of motion (added after soak #1), so growth is
    # required only when the camera actually moved; a static run reports it separately.
    travel = 0.
    if poses:
        xyz = np.array([p[1] for p in poses])
        travel = float(np.linalg.norm(xyz.max(axis=0) - xyz.min(axis=0)))
    result['pose_travel_extent_m'] = travel
    if travel > .05:
        c['trajectory_grew'] = len(lengths) >= 2 and lengths[-1] > lengths[0]
    else:
        result['trajectory_check'] = 'NOT_APPLICABLE_STATIC_CAMERA'
    lags = [(r-s)*1000 for s, _, _, _, r in data['depth']]
    tf_lags = [(r-s)*1000 for s, _, _, _, _, r in data['tf']]
    result['ros_receive_minus_stamp_ms'] = {
        'depth': {'p50': float(np.median(lags)), 'p95': float(np.percentile(lags, 95)), 'max': float(np.max(lags))} if lags else None,
        'pose_tf': {'p50': float(np.median(tf_lags)), 'p95': float(np.percentile(tf_lags, 95)), 'max': float(np.max(tf_lags))} if tf_lags else None}
    c['mapper_exit_zero'] = result.get('mapper_exit') == 0
    c['single_publisher_node'] = len(result.get('publisher_nodes', [])) == 1 and result['publisher_nodes'] != ['/none']
    result['ros_domain_id'] = os.environ.get('ROS_DOMAIN_ID')
    if a.rviz:
        text = (out/'rviz.log').read_text(errors='replace')
        result['rviz_error_lines'] = [l for l in text.splitlines() if '[ERROR]' in l][:20]
        c['rviz_window_viewable'] = all(isinstance(result.get(f'rviz_probe_{i}'), dict)
                                        and result[f'rviz_probe_{i}'].get('status') == 'FOUND' for i in (0, 1))
        c['rviz_no_error_lines'] = not result['rviz_error_lines']
        result['rviz_human_confirmation'] = 'NOT_TESTED'
    result['status'] = 'PASS' if all(c.values()) else 'FAIL'
    (out/'result.json').write_text(json.dumps(result, indent=2, default=str)+'\n')
    print(json.dumps({'status': result['status'], 'checks': c, 'counts': counts,
                      'depth_points_on_map_voxels': result.get('depth_points_on_map_voxels'),
                      'map_cells_first_last': result['map_cells_first_last'], 'cloud_map': result['cloud_map'],
                      'ros_receive_minus_stamp_ms': result['ros_receive_minus_stamp_ms']}, default=str))
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    sys.exit(main())
