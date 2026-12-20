"""Bounded two-process ROS2/Jazzy replay regression on the local host."""
import json
from pathlib import Path
import subprocess
import time
import numpy as np
import rclpy
from geometry_msgs.msg import PoseStamped
from sensor_msgs.msg import Image
from std_msgs.msg import String
from rosgraph_msgs.msg import Clock

rclpy.init()
node=rclpy.create_node('t265_reborn_replay_check')
messages={name:[] for name in ('pose','depth','metadata','clock')}
for name,kind,topic in [('pose',PoseStamped,'t265_reborn_replay/pose'),
                        ('depth',Image,'t265_reborn_replay/depth'),
                        ('metadata',String,'t265_reborn_replay/metadata'),
                        ('clock',Clock,'/clock')]:
    node.create_subscription(kind,topic,lambda value,key=name:messages[key].append(value),100)
log=Path('private/diagnostics/ros-publisher.txt').open('w')
process=subprocess.Popen(['bash','scripts/python_ros.sh','examples/ros_replay.py',
                          'private/synthetic-pilot','--frames','30','--wait-subscribers','5'],stdout=log,stderr=log)
try:
    deadline=time.monotonic()+12
    while time.monotonic()<deadline:
        rclpy.spin_once(node,timeout_sec=.05)
        if process.poll() is not None and all(len(v)==30 for v in messages.values()):break
    assert process.poll()==0, ('publisher exit',process.poll())
    assert all(len(v)==30 for v in messages.values()), {k:len(v) for k,v in messages.items()}
    depth=messages['depth'][-1]
    assert depth.encoding=='32FC1' and depth.is_bigendian==0
    assert depth.header.frame_id=='left_rectified_optical' and depth.step==4*depth.width
    z=np.frombuffer(depth.data,dtype='<f4').reshape(depth.height,depth.width)
    assert np.isnan(z).any() and abs(float(np.nanmedian(z))-2)<.03
    pose=messages['pose'][-1]
    assert pose.header.frame_id=='world' and abs(pose.pose.orientation.w-1)<1e-6
    metadata=json.loads(messages['metadata'][-1].data)
    assert metadata['sensor_clock']=='synthetic' and metadata['covariance']=='not supplied'
    stamp=messages['clock'][-1].clock
    assert .3<stamp.sec+stamp.nanosec*1e-9<1.1
    result={'status':'PASS_LOOPBACK_ROS_JAZZY','received':{k:len(v) for k,v in messages.items()},
            'backend':metadata['backend'],'last_depth_median_m':float(np.nanmedian(z)),
            'scope':'synthetic two-process message contents; no live hardware clock or robot TF tree'}
    Path('private/diagnostics/ros-roundtrip.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))
finally:
    if process.poll() is None:process.terminate()
    try:process.wait(timeout=3)
    except subprocess.TimeoutExpired:process.kill();process.wait(timeout=3)
    log.close();node.destroy_node();rclpy.shutdown()
