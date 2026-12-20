"""Optional live ROS2 sink: TF tree, pose/path, rectified depth, clouds and map voxels.

Frame tree (all transforms are T_parent_child, REP-103 parent `map`):

    map --static--> t265_world --dynamic--> t265_pose --static--> t265_left_rectified_optical
                                               \\--static (optional)--> base_link

`t265_world` is the firmware world frame: +X right, +Y up (gravity aligned), +Z
backward. `map` is REP-103 (+X forward, +Y left, +Z up) with the same origin.
The optical frame is +X right, +Y down, +Z forward. Stamps are the ClockMapper
wall-clock mapping of sensor time; no simulation clock is published.
Core imports never require ROS; message types are imported only by RosLiveSink.
"""
from collections import deque
import json
import threading
import time
import numpy as np
from .ros import quaternion_xyzw, stamp_fields, to_pose_stamped, to_calibrated_depth


MAP, WORLD, POSE, OPTICAL, BASE = 'map', 't265_world', 't265_pose', 't265_left_rectified_optical', 'base_link'
# ROS_x = -T265_z, ROS_y = -T265_x, ROS_z = T265_y
R_MAP_WORLD = np.array([[0., 0., -1.], [-1., 0., 0.], [0., 1., 0.]])
TOPICS = {'pose': '/t265/pose', 'trajectory': '/t265/trajectory', 'depth': '/t265/depth/image_rect',
          'camera_info': '/t265/depth/camera_info', 'points': '/t265/points',
          'map': '/t265/map_cloud', 'cloud_map': '/t265/cloud_map', 'status': '/t265/status'}


def T_map_world():
    t = np.eye(4)
    t[:3, :3] = R_MAP_WORLD
    return t


def T_pose_rectified(calibration, R_rect_left):
    """t265_pose -> rectified optical: T_pose_left @ T_left_rect (inverse rectification rotation)."""
    t = np.eye(4)
    t[:3, :3] = np.asarray(R_rect_left).T
    return calibration.T_pose_left @ t


def transform_fields(T_parent_child, parent, child, ros_timestamp_s):
    t = np.asarray(T_parent_child, dtype=float)
    return {'stamp': stamp_fields(ros_timestamp_s), 'frame_id': parent, 'child_frame_id': child,
            'translation': t[:3, 3].tolist(), 'rotation_xyzw': quaternion_xyzw(t[:3, :3]).tolist()}


def cloud_fields(points, ros_timestamp_s, frame_id, intensity=None):
    """Dense little-endian float32 x/y/z[/intensity] PointCloud2 layout; non-finite points removed."""
    p = np.asarray(points, dtype='<f4').reshape(-1, 3)
    keep = np.isfinite(p).all(axis=1)
    fields = [('x', 0), ('y', 4), ('z', 8)]
    if intensity is not None:
        i = np.asarray(intensity, dtype='<f4').reshape(-1)
        if len(i) != len(p):
            raise ValueError('Intensity length must match points')
        p = np.column_stack([p, i])
        fields.append(('intensity', 12))
    p = np.ascontiguousarray(p[keep])
    step = 4*p.shape[1]
    return {'stamp': stamp_fields(ros_timestamp_s), 'frame_id': frame_id, 'height': 1, 'width': len(p),
            'point_step': step, 'row_step': step*len(p), 'is_dense': True, 'is_bigendian': False,
            'fields': fields, 'data': p.tobytes()}


def depth_cloud(depth, stride=1):
    """Rectified-optical points and, when the rectified left image is present, its grey level."""
    if depth.left is None or np.shape(depth.left) != np.shape(depth.depth):
        return depth.cloud(stride), None
    z = depth.depth[::stride, ::stride]
    valid = np.isfinite(z) & (z > 0)
    # Same pixel order as geometry.cloud (row-major over the strided grid).
    return depth.cloud(stride), np.asarray(depth.left)[::stride, ::stride][valid].astype(np.float32)


class RosLiveSink:
    """LiveMapper sink publishing to ROS2. Create/close on one process; publishing is thread-safe."""
    def __init__(self, node_name='t265_live', cloud_stride=4, path_period_s=.1, path_min_step_m=.01,
                 path_capacity=5000, T_pose_base=None, topics=None, point_map=True, point_map_stride=2,
                 point_map_voxel_m=.04, point_map_capacity=500000, point_map_range_m=4., point_map_period_s=1.):
        import rclpy
        from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy, HistoryPolicy
        from geometry_msgs.msg import PoseStamped, TransformStamped
        from nav_msgs.msg import Path
        from sensor_msgs.msg import Image, CameraInfo, PointCloud2, PointField
        from std_msgs.msg import String
        from tf2_msgs.msg import TFMessage
        if not 1 <= cloud_stride <= 32 or not 100 <= path_capacity <= 200000 or not 0 <= path_min_step_m <= 1:
            raise ValueError('Invalid cloud stride/path capacity')
        self.msg = {'PoseStamped': PoseStamped, 'TransformStamped': TransformStamped, 'Path': Path,
                    'PointCloud2': PointCloud2, 'PointField': PointField, 'String': String,
                    'TFMessage': TFMessage}
        self._own_context = not rclpy.ok()
        if self._own_context:
            rclpy.init()
        self.rclpy = rclpy
        self.node = rclpy.create_node(node_name)
        topics = {**TOPICS, **(topics or {})}
        static = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                            reliability=ReliabilityPolicy.RELIABLE, history=HistoryPolicy.KEEP_LAST)
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                             reliability=ReliabilityPolicy.RELIABLE, history=HistoryPolicy.KEEP_LAST)
        n = self.node
        self.pub = {'tf': n.create_publisher(TFMessage, '/tf', 100),
                    'tf_static': n.create_publisher(TFMessage, '/tf_static', static),
                    'pose': n.create_publisher(PoseStamped, topics['pose'], 50),
                    'trajectory': n.create_publisher(Path, topics['trajectory'], latched),
                    'depth': n.create_publisher(Image, topics['depth'], 2),
                    'camera_info': n.create_publisher(CameraInfo, topics['camera_info'], 2),
                    'points': n.create_publisher(PointCloud2, topics['points'], 2),
                    'map': n.create_publisher(PointCloud2, topics['map'], latched),
                    'cloud_map': n.create_publisher(PointCloud2, topics['cloud_map'], latched),
                    'status': n.create_publisher(String, topics['status'], 10)}
        self.topics = topics
        self.cloud_stride, self.path_period_s, self.path_min_step_m = cloud_stride, path_period_s, path_min_step_m
        self.T_pose_base = T_pose_base
        # Display-only accumulated textured cloud (OctoMap remains the map of record).
        self.point_map = None
        if point_map:
            from .pointmap import PointMap
            if not 1 <= point_map_stride <= 32:
                raise ValueError('Invalid point map stride')
            self.point_map = PointMap(point_map_voxel_m, point_map_capacity, point_map_range_m)
        self.point_map_stride, self.point_map_period_s = point_map_stride, point_map_period_s
        # Accumulation and the large cloud_map message run on their own thread: in the first
        # GPU Nano demo they ran on the relay thread and raised pose TF receive lag (p95 1.5 s).
        self._pm_cv = threading.Condition()
        self._pm_queue = deque(maxlen=4)
        self._pm_dropped = 0
        self._pm_stop = False
        self._pm_thread = None
        if self.point_map is not None:
            self._pm_thread = threading.Thread(target=self._point_map_worker, name='point-map', daemon=True)
            self._pm_thread.start()
        self._path = deque(maxlen=path_capacity)
        self._path_epoch = None
        self._last_path_t = self._last_path_xyz = self._last_header = None
        self.published = {name: 0 for name in self.pub}
        self.static = None

    # -- message builders ---------------------------------------------------
    def _header(self, message_header, fields):
        message_header.frame_id = fields['frame_id']
        message_header.stamp.sec = fields['stamp']['sec']
        message_header.stamp.nanosec = fields['stamp']['nanosec']

    def _transform(self, fields):
        m = self.msg['TransformStamped']()
        self._header(m.header, fields)
        m.child_frame_id = fields['child_frame_id']
        m.transform.translation.x, m.transform.translation.y, m.transform.translation.z = fields['translation']
        r = m.transform.rotation
        r.x, r.y, r.z, r.w = fields['rotation_xyzw']
        return m

    def _cloud(self, points, stamp, frame_id, intensity=None):
        f = cloud_fields(points, stamp, frame_id, intensity)
        m = self.msg['PointCloud2']()
        self._header(m.header, f)
        PointField = self.msg['PointField']
        m.fields = [PointField(name=name, offset=offset, datatype=PointField.FLOAT32, count=1)
                    for name, offset in f['fields']]
        m.height, m.width, m.point_step, m.row_step = f['height'], f['width'], f['point_step'], f['row_step']
        m.is_dense, m.is_bigendian = f['is_dense'], f['is_bigendian']
        m.data = f['data']
        return m

    def _publish(self, name, message):
        self.pub[name].publish(message)
        self.published[name] += 1

    # -- sink interface -----------------------------------------------------
    def on_start(self, info):
        stamp = 0.  # static transforms are valid for all time
        transforms = [transform_fields(T_map_world(), MAP, WORLD, stamp)]
        if info.get('R_rect_left') is not None:
            transforms.append(transform_fields(T_pose_rectified(info['calibration'], info['R_rect_left']),
                                               POSE, OPTICAL, stamp))
        if self.T_pose_base is not None:
            transforms.append(transform_fields(self.T_pose_base, POSE, BASE, stamp))
        self.static = transforms
        self._publish('tf_static', self.msg['TFMessage'](transforms=[self._transform(t) for t in transforms]))

    def on_pose(self, pose, stamp_s):
        tf = transform_fields(pose.T_world_pose, WORLD, POSE, stamp_s)
        self._publish('tf', self.msg['TFMessage'](transforms=[self._transform(tf)]))
        message = to_pose_stamped(pose, stamp_s, WORLD)
        self._publish('pose', message)
        # The pose thread only appends (time- and motion-decimated). Building a long Path
        # here starved pose delivery in the first 1 h soak (p95 176 ms); it is published
        # from on_status (~1 Hz, caller's status thread) instead.
        if pose.epoch != self._path_epoch:
            self._path.clear()  # a new firmware world must not be joined to the old path
            self._path_epoch = pose.epoch
            self._last_path_t = self._last_path_xyz = None
        xyz = pose.T_world_pose[:3, 3]
        if (self._last_path_t is None or stamp_s < self._last_path_t
                or (stamp_s-self._last_path_t >= self.path_period_s
                    and float(np.linalg.norm(xyz-self._last_path_xyz)) >= self.path_min_step_m)):
            self._path.append(message)
            self._last_path_t, self._last_path_xyz = stamp_s, xyz.copy()
        self._last_header = message.header

    def on_depth(self, frame, depth, stamp_s, mapping):
        image, info = to_calibrated_depth(depth, stamp_s, OPTICAL)
        self._publish('depth', image)
        self._publish('camera_info', info)
        points, intensity = depth_cloud(depth, self.cloud_stride)
        self._publish('points', self._cloud(points, stamp_s, OPTICAL, intensity))
        T = mapping.get('T_world_optical')
        if self.point_map is not None and mapping.get('integrated') and T is not None:
            # depth_cloud copies, so GPU-pinned result buffers may be reused after this returns.
            points, intensity = depth_cloud(depth, self.point_map_stride)
            item = (points, intensity, np.array(T, dtype=float), mapping.get('epoch'), stamp_s)
            with self._pm_cv:
                if len(self._pm_queue) == self._pm_queue.maxlen:
                    self._pm_dropped += 1  # latest-first: the oldest pending frame is replaced
                self._pm_queue.append(item)
                self._pm_cv.notify()

    def on_map(self, occupied, resolution, epoch, stamp_s):
        self._publish('map', self._cloud(occupied, stamp_s, WORLD))

    def publish_trajectory(self):
        if self._last_header is None:
            return
        path = self.msg['Path']()
        path.header = self._last_header
        path.poses = list(self._path)
        self._publish('trajectory', path)

    def _point_map_worker(self):
        last = dirty = stamp = None
        while True:
            with self._pm_cv:
                while not self._pm_queue and not self._pm_stop:
                    self._pm_cv.wait(.2)
                items = list(self._pm_queue)
                self._pm_queue.clear()
                stop = self._pm_stop
            for points, intensity, T, epoch, stamp in items:
                self.point_map.insert(points, T, epoch, intensity)
                dirty = True
            now = time.monotonic()
            if dirty and (stop or last is None or now-last >= self.point_map_period_s):
                m = self.point_map
                values = None if np.isnan(m.intensity).all() else np.nan_to_num(m.intensity, nan=128.)
                self._publish('cloud_map', self._cloud(m.points, stamp, WORLD, values))
                last, dirty = now, False
            if stop:
                return

    def point_map_stats(self):
        return {**self.point_map.stats(), 'queue_dropped': self._pm_dropped} if self.point_map is not None else None

    def on_status(self, status):
        self.publish_trajectory()
        message = self.msg['String']()
        extra = {'point_map': self.point_map_stats()} if self.point_map is not None else {}
        message.data = json.dumps({**status, **extra, 'ros_published': dict(self.published)}, allow_nan=False,
                                  default=str)
        self._publish('status', message)

    def close(self):
        if self._pm_thread is not None:
            with self._pm_cv:
                self._pm_stop = True
                self._pm_cv.notify()
            self._pm_thread.join(timeout=10)  # final cloud_map is published before the node goes
            self._pm_thread = None
        if self.node is not None:
            self.node.destroy_node()
            self.node = None
        if self._own_context and self.rclpy.ok():
            self.rclpy.shutdown()
