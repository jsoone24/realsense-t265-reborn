#!/usr/bin/env python3
"""Bounded synthetic publisher for the RViz2 live layout (no camera, no recording).

Run through scripts/ros_viz.sh. Publishes, using the topic names of
config/rviz/t265_live.rviz:
  /tf_static                 t265_pose -> left_rectified_optical (transient local)
  /tf                        map -> t265_pose, moving on a circle
  /t265/pose                 geometry_msgs/PoseStamped (frame map, no covariance claim)
  /t265/odom                 nav_msgs/Odometry (map -> t265_pose; covariance marked unknown, -1)
  /t265/trajectory           nav_msgs/Path, growing (frame map)
  /t265/points               sensor_msgs/PointCloud2 xyz float32 (frame left_rectified_optical)
  /t265/map_voxels           visualization_msgs/MarkerArray, one CUBE_LIST (frame map)
  /t265/depth/image_rect     sensor_msgs/Image 32FC1 (frame left_rectified_optical)
  /t265/depth/camera_info    sensor_msgs/CameraInfo matching the image
All data are synthetic geometry; nothing here is a T265 measurement.
"""
import argparse
import math
import os
import sys
import time

os.environ['ROS_AUTOMATIC_DISCOVERY_RANGE'] = 'LOCALHOST'
os.environ['ROS_STATIC_PEERS'] = ''
os.environ['RMW_IMPLEMENTATION'] = 'rmw_fastrtps_cpp'
os.environ['ROS_DOMAIN_ID'] = os.environ.get('T265_REBORN_ROS_DOMAIN_ID', '66')
for setting in ('ROS_DISCOVERY_SERVER', 'FASTDDS_DEFAULT_PROFILES_FILE',
                'FASTRTPS_DEFAULT_PROFILES_FILE', 'RMW_FASTRTPS_USE_QOS_FROM_XML'):
    os.environ.pop(setting, None)

parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument('--duration', type=float, default=10.0, help='seconds to publish (1..120)')
parser.add_argument('--rate', type=float, default=10.0, help='publish rate in Hz (1..30)')
args = parser.parse_args()
if not 1 <= args.duration <= 120:
    parser.error('duration must be 1..120')
if not 1 <= args.rate <= 30:
    parser.error('rate must be 1..30')

try:
    import numpy as np
    import rclpy
    from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy
    from geometry_msgs.msg import PoseStamped, TransformStamped, Point
    from nav_msgs.msg import Odometry, Path
    from sensor_msgs.msg import CameraInfo, Image, PointCloud2, PointField
    from std_msgs.msg import ColorRGBA
    from tf2_msgs.msg import TFMessage
    from visualization_msgs.msg import Marker, MarkerArray
except ImportError as error:
    print(f'BLOCKED: ROS2 visualization packages unavailable ({error}). No installation attempted.')
    sys.exit(2)

WIDTH, HEIGHT, FX = 160, 120, 100.0


def quat_yaw(yaw):
    return 0.0, 0.0, math.sin(yaw / 2), math.cos(yaw / 2)


def transform(stamp, parent, child, xyz, quat):
    t = TransformStamped()
    t.header.stamp, t.header.frame_id, t.child_frame_id = stamp, parent, child
    t.transform.translation.x, t.transform.translation.y, t.transform.translation.z = xyz
    (t.transform.rotation.x, t.transform.rotation.y,
     t.transform.rotation.z, t.transform.rotation.w) = quat
    return t


def make_cloud(stamp):
    # A textured wall 2 m ahead in the optical frame (+Z forward, +X right, +Y down).
    u, v = np.meshgrid(np.linspace(-1, 1, 40), np.linspace(-0.75, 0.75, 30))
    z = 2.0 + 0.1 * np.sin(4 * u)
    xyz = np.stack([u * z / 1.6, v * z / 1.6, z], axis=-1).astype('<f4').reshape(-1, 3)
    msg = PointCloud2()
    msg.header.stamp, msg.header.frame_id = stamp, 'left_rectified_optical'
    msg.height, msg.width = 1, xyz.shape[0]
    msg.fields = [PointField(name=n, offset=4 * i, datatype=PointField.FLOAT32, count=1)
                  for i, n in enumerate('xyz')]
    msg.is_bigendian, msg.point_step, msg.row_step = False, 12, 12 * xyz.shape[0]
    msg.is_dense, msg.data = True, xyz.tobytes()
    return msg


def make_depth(stamp):
    z = np.full((HEIGHT, WIDTH), 2.0, dtype='<f4')
    z += np.linspace(0, 1, WIDTH, dtype='<f4')[None, :]
    z[:10, :] = np.nan  # invalid band, like unmatched stereo pixels
    image = Image()
    image.header.stamp, image.header.frame_id = stamp, 'left_rectified_optical'
    image.height, image.width, image.encoding = HEIGHT, WIDTH, '32FC1'
    image.is_bigendian, image.step, image.data = 0, 4 * WIDTH, z.tobytes()
    info = CameraInfo()
    info.header = image.header
    info.height, info.width, info.distortion_model = HEIGHT, WIDTH, 'plumb_bob'
    info.d = [0.0] * 5
    info.k = [FX, 0.0, WIDTH / 2, 0.0, FX, HEIGHT / 2, 0.0, 0.0, 1.0]
    info.r = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
    info.p = [FX, 0.0, WIDTH / 2, 0.0, 0.0, FX, HEIGHT / 2, 0.0, 0.0, 0.0, 1.0, 0.0]
    return image, info


def make_voxels(stamp, count):
    marker = Marker()
    marker.header.stamp, marker.header.frame_id = stamp, 'map'
    marker.ns, marker.id, marker.type, marker.action = 'occupied', 0, Marker.CUBE_LIST, Marker.ADD
    marker.pose.orientation.w = 1.0
    marker.scale.x = marker.scale.y = marker.scale.z = 0.1
    marker.color = ColorRGBA(r=0.2, g=0.6, b=1.0, a=0.8)
    for i in range(count):
        a = 2 * math.pi * i / max(count, 1)
        marker.points.append(Point(x=2.5 * math.cos(a), y=2.5 * math.sin(a), z=0.05 * (i % 10)))
    return MarkerArray(markers=[marker])


def main():
    rclpy.init()
    node = rclpy.create_node('t265_reborn_viz_synthetic')
    static_qos = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                            reliability=ReliabilityPolicy.RELIABLE)
    pubs = {
        'tf_static': node.create_publisher(TFMessage, '/tf_static', static_qos),
        'tf': node.create_publisher(TFMessage, '/tf', 50),
        'pose': node.create_publisher(PoseStamped, '/t265/pose', 10),
        'odom': node.create_publisher(Odometry, '/t265/odom', 10),
        'path': node.create_publisher(Path, '/t265/trajectory', 5),
        'points': node.create_publisher(PointCloud2, '/t265/points', 5),
        'voxels': node.create_publisher(MarkerArray, '/t265/map_voxels', 5),
        'depth': node.create_publisher(Image, '/t265/depth/image_rect', 5),
        'info': node.create_publisher(CameraInfo, '/t265/depth/camera_info', 5),
    }
    # Optical frame: camera looking along body +X; rotation maps optical axes to body axes.
    optical_q = (-0.5, 0.5, -0.5, 0.5)
    pubs['tf_static'].publish(TFMessage(transforms=[transform(
        node.get_clock().now().to_msg(), 't265_pose', 'left_rectified_optical', (0.0, 0.0, 0.0), optical_q)]))
    path = Path()
    path.header.frame_id = 'map'
    sent = {key: 0 for key in pubs}
    sent['tf_static'] = 1
    start = time.monotonic()
    period = 1.0 / args.rate
    i = 0
    while time.monotonic() - start < args.duration:
        stamp = node.get_clock().now().to_msg()
        t = i * period
        yaw = 0.3 * t
        xyz = (1.5 * math.cos(yaw) - 1.5, 1.5 * math.sin(yaw), 0.0)
        quat = quat_yaw(yaw + math.pi / 2)
        pubs['tf'].publish(TFMessage(transforms=[transform(stamp, 'map', 't265_pose', xyz, quat)]))
        pose = PoseStamped()
        pose.header.stamp, pose.header.frame_id = stamp, 'map'
        pose.pose.position.x, pose.pose.position.y, pose.pose.position.z = xyz
        (pose.pose.orientation.x, pose.pose.orientation.y,
         pose.pose.orientation.z, pose.pose.orientation.w) = quat
        pubs['pose'].publish(pose)
        odom = Odometry()
        odom.header, odom.child_frame_id = pose.header, 't265_pose'
        odom.pose.pose = pose.pose
        odom.pose.covariance[0] = odom.twist.covariance[0] = -1.0  # unknown, not a zero-covariance claim
        pubs['odom'].publish(odom)
        path.header.stamp = stamp
        path.poses.append(pose)
        path.poses = path.poses[-2000:]
        pubs['path'].publish(path)
        pubs['points'].publish(make_cloud(stamp))
        image, info = make_depth(stamp)
        pubs['depth'].publish(image)
        pubs['info'].publish(info)
        pubs['voxels'].publish(make_voxels(stamp, 20 + i))
        for key in ('tf', 'pose', 'odom', 'path', 'points', 'depth', 'info', 'voxels'):
            sent[key] += 1
        i += 1
        rclpy.spin_once(node, timeout_sec=0)
        time.sleep(max(0.0, start + i * period - time.monotonic()))
    print('SENT', ' '.join(f'{k}={v}' for k, v in sent.items()), flush=True)
    node.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()
