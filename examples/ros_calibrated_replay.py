#!/usr/bin/env python3
"""Bounded sensor-neutral calibrated depth replay; --check-only initializes no DDS."""
import argparse
import hashlib
import json
import os
import time

os.environ['ROS_AUTOMATIC_DISCOVERY_RANGE']='LOCALHOST'
os.environ['ROS_STATIC_PEERS']=''
os.environ['RMW_IMPLEMENTATION']='rmw_fastrtps_cpp'
os.environ['ROS_DOMAIN_ID']=os.environ.get('T265_REBORN_ROS_DOMAIN_ID','67')
for name in ('ROS_DISCOVERY_SERVER','FASTDDS_DEFAULT_PROFILES_FILE',
             'FASTRTPS_DEFAULT_PROFILES_FILE','RMW_FASTRTPS_USE_QOS_FROM_XML'):
    os.environ.pop(name,None)
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('recording')
parser.add_argument('--frames',type=int,default=30)
parser.add_argument('--check-only',action='store_true',help='CDR content check, no node or network')
parser.add_argument('--wait-subscribers',type=float,default=0.)
args=parser.parse_args()
if not 1<=args.frames<=300:parser.error('frames must be1..300')
if not 0<=args.wait_subscribers<=10:parser.error('wait-subscribers must be0..10')
from rclpy.serialization import serialize_message, deserialize_message
from sensor_msgs.msg import Image, CameraInfo
from std_msgs.msg import String
from rosgraph_msgs.msg import Clock
import cv2
from t265_reborn.recording import RecordingSource
from t265_reborn.depth import StereoDepth
from t265_reborn.ros import to_calibrated_depth,depth_camera_info_fields,stamp_fields
cv2.setNumThreads(1)
source=RecordingSource(args.recording)
stereo=StereoDepth(source.calibration)
node=None
publishers=None
rclpy=None
if not args.check_only:
    import rclpy
    rclpy.init()
    node=rclpy.create_node('t265_reborn_calibrated_replay')
    publishers=[node.create_publisher(kind,topic,10) for kind,topic in [
        (Image,'t265_reborn_calibrated_replay/depth'),
        (CameraInfo,'t265_reborn_calibrated_replay/camera_info'),
        (String,'t265_reborn_calibrated_replay/metadata'),(Clock,'/clock')]]
count=0
projection_hashes=set()
try:
    if publishers and args.wait_subscribers:
        deadline=time.monotonic()+args.wait_subscribers
        while not all(pub.get_subscription_count()>0 for pub in publishers):
            if time.monotonic()>=deadline:raise TimeoutError('Calibrated replay subscribers not discovered')
            rclpy.spin_once(node,timeout_sec=.05)
    previous=None
    for frame in source:
        if count==0:
            origin=frame.timestamp_s
            sensor_clock=frame.clock
        if frame.clock!=sensor_clock or (previous is not None and frame.timestamp_s<=previous):
            raise ValueError('Replay requires one clock and strictly increasing image stamps')
        previous=frame.timestamp_s
        timestamp=frame.timestamp_s-origin
        depth=stereo.compute(frame)
        image,info=to_calibrated_depth(depth,timestamp)
        fields=depth_camera_info_fields(depth,timestamp)
        geometry={k:v for k,v in fields.items() if k!='stamp'}
        projection_hash=hashlib.sha256(json.dumps(geometry,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        projection_hashes.add(projection_hash)
        meta={'source_calibration_hash':frame.calibration_hash,
              'rectified_projection_sha256':projection_hash,
              'sensor_timestamp_s':frame.timestamp_s,'sensor_clock':frame.clock,
              'time_mapping':{'kind':'explicit source-origin relative simulation time','source_origin_s':origin},
              'depth_quantity':'rectified_left_Z_metres','invalid_depth':'NaN',
              'frame_id':info.header.frame_id,
              'R_rectified_raw_left':depth.R_rect_left.tolist(),
              'camera_info_model':'already-rectified virtual left pinhole; D=0,R=I,P=[K|0]',
              'backend':depth.backend,'robot_tf':'not supplied','covariance':'not supplied'}
        if args.check_only:
            check_image=deserialize_message(serialize_message(image),Image)
            check_info=deserialize_message(serialize_message(info),CameraInfo)
            assert check_image.header==check_info.header
            assert (check_image.height,check_image.width)==(check_info.height,check_info.width)
            assert bytes(check_image.data)==bytes(image.data)
            assert list(check_info.k)==fields['k'] and list(check_info.p)==fields['p']
        else:
            message=String()
            message.data=json.dumps(meta)
            clock=Clock()
            stamp=stamp_fields(timestamp)
            clock.clock.sec=stamp['sec']
            clock.clock.nanosec=stamp['nanosec']
            for pub,value in zip(publishers,[image,info,message,clock]):pub.publish(value)
            rclpy.spin_once(node,timeout_sec=0)
            time.sleep(1/30)
        count+=1
        if count>=args.frames:break
    if not count:raise ValueError('No recording frames')
    print(json.dumps({'status':'PASS_CDR_CONTENT' if args.check_only else 'PUBLISHED_LOCAL_REPLAY',
        'frames':count,'requested_cap':args.frames,'projection_hashes':sorted(projection_hashes),
        'last_metadata':meta,'dds_initialized':not args.check_only,'sdk_opened':False,
        'scope':'Recorded/synthetic depth CameraInfo; no live clock synchronization or robot TF'}))
finally:
    if node:node.destroy_node();rclpy.shutdown()
