"""Bounded two-process same-host DDS check of the RViz message layer.

Run: scripts/ros_viz.sh python tests/check_ros_viz_roundtrip.py
The publisher is examples/ros_viz_synthetic.py in a separate process. Discovery may
drop the first messages, so counts are lower-bounded rather than exact; contents are
checked field by field. Result: private/ros-viz/roundtrip.json.
"""
import json
import math
from pathlib import Path
import subprocess
import time

import numpy as np
import rclpy
from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy
from geometry_msgs.msg import PoseStamped
from nav_msgs.msg import Odometry, Path as PathMsg
from sensor_msgs.msg import CameraInfo, Image, PointCloud2
from tf2_msgs.msg import TFMessage
from visualization_msgs.msg import Marker, MarkerArray

DURATION = 6.0
MIN_COUNT = 20  # of ~60 sent at 10 Hz; allows for discovery delay

out_dir = Path('private/ros-viz')
out_dir.mkdir(parents=True, exist_ok=True)
rclpy.init()
node = rclpy.create_node('t265_reborn_viz_check')
static_qos = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                        reliability=ReliabilityPolicy.RELIABLE)
topics = [('tf_static', TFMessage, '/tf_static', static_qos), ('tf', TFMessage, '/tf', 50),
          ('pose', PoseStamped, '/t265/pose', 10), ('odom', Odometry, '/t265/odom', 10),
          ('path', PathMsg, '/t265/trajectory', 10),
          ('points', PointCloud2, '/t265/points', 10), ('voxels', MarkerArray, '/t265/map_voxels', 10),
          ('depth', Image, '/t265/depth/image_rect', 10), ('info', CameraInfo, '/t265/depth/camera_info', 10)]
received = {name: [] for name, *_ in topics}
for name, kind, topic, qos in topics:
    node.create_subscription(kind, topic, lambda m, key=name: received[key].append(m), qos)
log_path = out_dir / 'roundtrip-publisher.log'
log = log_path.open('w')
process = subprocess.Popen(['bash', 'scripts/ros_viz.sh', 'python', 'examples/ros_viz_synthetic.py',
                            '--duration', str(DURATION)], stdout=log, stderr=subprocess.STDOUT)
try:
    deadline = time.monotonic() + DURATION + 15
    while time.monotonic() < deadline:
        rclpy.spin_once(node, timeout_sec=0.05)
        if process.poll() is not None:
            end = time.monotonic() + 1.0
            while time.monotonic() < end:
                rclpy.spin_once(node, timeout_sec=0.05)
            break
    counts = {k: len(v) for k, v in received.items()}
    assert process.poll() == 0, ('publisher exit', process.poll(), log_path)
    assert counts['tf_static'] >= 1, counts
    assert all(counts[k] >= MIN_COUNT for k in counts if k != 'tf_static'), counts
    st = received['tf_static'][-1].transforms[0]
    assert (st.header.frame_id, st.child_frame_id) == ('t265_pose', 'left_rectified_optical')
    tf = received['tf'][-1].transforms[0]
    assert (tf.header.frame_id, tf.child_frame_id) == ('map', 't265_pose')
    q = tf.transform.rotation
    assert abs(math.sqrt(q.x**2 + q.y**2 + q.z**2 + q.w**2) - 1) < 1e-9
    paths = received['path']
    assert paths[-1].header.frame_id == 'map' and len(paths[-1].poses) > len(paths[0].poses), \
        (len(paths[0].poses), len(paths[-1].poses))
    cloud = received['points'][-1]
    assert cloud.header.frame_id == 'left_rectified_optical' and [f.name for f in cloud.fields] == ['x', 'y', 'z']
    xyz = np.frombuffer(bytes(cloud.data), dtype='<f4').reshape(-1, 3)
    assert xyz.shape == (1200, 3) and abs(float(np.median(xyz[:, 2])) - 2.0) < 0.15
    voxels = received['voxels'][-1].markers[0]
    assert voxels.type == Marker.CUBE_LIST and voxels.header.frame_id == 'map' and len(voxels.points) >= 20
    depth = received['depth'][-1]
    z = np.frombuffer(bytes(depth.data), dtype='<f4').reshape(depth.height, depth.width)
    assert depth.encoding == '32FC1' and depth.step == 4 * depth.width and np.isnan(z).any()
    info = received['info'][-1]
    assert info.header.stamp == depth.header.stamp and info.width == depth.width
    pose = received['pose'][-1]
    assert pose.header.frame_id == 'map'
    odom = received['odom'][-1]
    assert (odom.header.frame_id, odom.child_frame_id) == ('map', 't265_pose') and odom.pose.covariance[0] == -1.0
    same_stamp = [p for p in received['pose'] if p.header.stamp == odom.header.stamp]
    assert same_stamp and same_stamp[0].pose == odom.pose.pose
    result = {
        'status': 'PASS_TWO_PROCESS_SAME_HOST_DDS',
        'received': counts,
        'path_poses_first_last': [len(paths[0].poses), len(paths[-1].poses)],
        'cloud_points': int(xyz.shape[0]), 'voxel_points_last': len(voxels.points),
        'rmw': 'rmw_fastrtps_cpp', 'discovery': 'LOCALHOST',
        'scope': 'synthetic messages; Fast DDS may use shared-memory transport on one host; no LAN, no hardware',
    }
    (out_dir / 'roundtrip.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result))
finally:
    if process.poll() is None:
        process.terminate()
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=3)
    log.close()
    node.destroy_node()
    rclpy.shutdown()
