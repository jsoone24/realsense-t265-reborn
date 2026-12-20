#!/usr/bin/env python3
"""Optional loopback ROS2 replay, publishing relative simulation time explicitly."""
import argparse,json,os,sys,time
os.environ['ROS_AUTOMATIC_DISCOVERY_RANGE']='LOCALHOST'
os.environ['ROS_STATIC_PEERS']=''
os.environ['RMW_IMPLEMENTATION']='rmw_fastrtps_cpp'
os.environ['ROS_DOMAIN_ID']=os.environ.get('T265_REBORN_ROS_DOMAIN_ID','66')
for setting in ('ROS_DISCOVERY_SERVER','FASTDDS_DEFAULT_PROFILES_FILE','FASTRTPS_DEFAULT_PROFILES_FILE','RMW_FASTRTPS_USE_QOS_FROM_XML'):
 os.environ.pop(setting,None)
p=argparse.ArgumentParser(description=__doc__);p.add_argument('recording');p.add_argument('--frames',type=int,default=30)
p.add_argument('--wait-subscribers',type=float,default=0.,help='Wait up to 10s for subscribers on all four topics')
a=p.parse_args()
if not 1<=a.frames<=300:p.error('frames must be 1..300')
if not 0<=a.wait_subscribers<=10:p.error('wait-subscribers must be 0..10')
try:
 import rclpy
 from geometry_msgs.msg import PoseStamped
 from sensor_msgs.msg import Image
 from std_msgs.msg import String
 from rosgraph_msgs.msg import Clock
except ImportError:
 print('BLOCKED: ROS2/Jazzy Python packages unavailable. No installation attempted.');sys.exit(2)
from t265_reborn.recording import RecordingSource
from t265_reborn.depth import StereoDepth
from t265_reborn.ros import to_pose_stamped,to_depth_image,stamp_fields
import cv2
cv2.setNumThreads(1);source=RecordingSource(a.recording);stereo=StereoDepth(source.calibration)
rclpy.init();node=rclpy.create_node('t265_reborn_replay')
pose_pub=node.create_publisher(PoseStamped,'t265_reborn_replay/pose',10)
depth_pub=node.create_publisher(Image,'t265_reborn_replay/depth',2)
meta_pub=node.create_publisher(String,'t265_reborn_replay/metadata',10)
clock_pub=node.create_publisher(Clock,'/clock',10)
try:
 if a.wait_subscribers:
  deadline=time.monotonic()+a.wait_subscribers
  while not all(pub.get_subscription_count()>0 for pub in (pose_pub,depth_pub,meta_pub,clock_pub)):
   if time.monotonic()>=deadline:raise TimeoutError('ROS subscribers not discovered within bounded wait')
   rclpy.spin_once(node,timeout_sec=.05)
 for i,frame in enumerate(source):
  if i==0:origin=frame.timestamp_s
  timestamp=frame.timestamp_s-origin
  stamp=stamp_fields(timestamp);clock=Clock();clock.clock.sec=stamp['sec'];clock.clock.nanosec=stamp['nanosec'];clock_pub.publish(clock)
  depth=stereo.compute(frame)
  if frame.pose:pose_pub.publish(to_pose_stamped(frame.pose,timestamp))
  depth_pub.publish(to_depth_image(depth.depth,timestamp))
  meta=String();meta.data=json.dumps({'sensor_s':frame.timestamp_s,'sensor_clock':frame.clock,
     'calibration_hash':frame.calibration_hash,'backend':depth.backend,'time_mapping':'relative simulation clock',
     'confidence':frame.pose.confidence if frame.pose else None,'covariance':'not supplied'})
  meta_pub.publish(meta);rclpy.spin_once(node,timeout_sec=0);time.sleep(1/30)
  if i+1>=a.frames:break
finally:node.destroy_node();rclpy.shutdown()
