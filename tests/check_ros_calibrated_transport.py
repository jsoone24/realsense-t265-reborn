#!/usr/bin/env python3
"""Actual bounded localhost DDS calibrated replay check; recorded input only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
LIMIT=2*1024**3
resource.setrlimit(resource.RLIMIT_AS,(LIMIT,LIMIT))
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--recording',type=Path,required=True)
parser.add_argument('--output',type=Path,required=True)
parser.add_argument('--domain',type=int,default=221)
args=parser.parse_args()
output=args.output.resolve()
if not output.is_relative_to(ROOT/'private') or output.exists():
    parser.error('Need a fresh own private output')
if args.domain!=221:parser.error('This frozen probe reserves domain221 only')
output.mkdir(parents=True,mode=0o700)
os.environ.update(ROS_DOMAIN_ID=str(args.domain),T265_REBORN_ROS_DOMAIN_ID=str(args.domain),
    ROS_AUTOMATIC_DISCOVERY_RANGE='LOCALHOST',ROS_STATIC_PEERS='',
    RMW_IMPLEMENTATION='rmw_fastrtps_cpp',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
for setting in ('ROS_DISCOVERY_SERVER','FASTDDS_DEFAULT_PROFILES_FILE',
                'FASTRTPS_DEFAULT_PROFILES_FILE','RMW_FASTRTPS_USE_QOS_FROM_XML'):
    os.environ.pop(setting,None)
sys.path.insert(0,str(ROOT/'src'))
started=time.monotonic()
result={'status':'IN_PROGRESS','scope':'Actual same-host DDS Image/CameraInfo/meta/clock contents; not live clock/TF',
        'domain':args.domain,'discovery':'LOCALHOST','sdk_or_camera_opened':False,
        'limits':{'experiment_s':45,'per_process_address_space_bytes':LIMIT,'threads':1,
                  'evidence_bytes':16*1024**2},'attempt':1}
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def save():(output/'result.json').write_text(json.dumps(result,indent=2)+'\n')
save()
node=None
context_started=False
sender=None
log=None
received={name:[] for name in ['depth','camera_info','metadata','clock']}
try:
    import cv2
    cv2.setNumThreads(1)
    import rclpy
    from sensor_msgs.msg import Image,CameraInfo
    from std_msgs.msg import String
    from rosgraph_msgs.msg import Clock
    from t265_reborn.recording import RecordingSource
    from t265_reborn.depth import StereoDepth
    from t265_reborn.ros import to_calibrated_depth,depth_camera_info_fields,stamp_fields
    source=RecordingSource(args.recording)
    stereo=StereoDepth(source.calibration)
    frames=list(source)
    if len(frames)!=3:raise ValueError('Frozen probe requires exactly3 neutral frames')
    expected=[]
    for frame in frames:
        relative=frame.timestamp_s-frames[0].timestamp_s
        depth=stereo.compute(frame)
        image,info=to_calibrated_depth(depth,relative)
        fields=depth_camera_info_fields(depth,relative)
        geometry={k:v for k,v in fields.items() if k!='stamp'}
        projection=hashlib.sha256(json.dumps(geometry,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        meta={'source_calibration_hash':frame.calibration_hash,'rectified_projection_sha256':projection,
              'sensor_timestamp_s':frame.timestamp_s,'sensor_clock':frame.clock,
              'time_mapping':{'kind':'explicit source-origin relative simulation time','source_origin_s':frames[0].timestamp_s},
              'depth_quantity':'rectified_left_Z_metres','invalid_depth':'NaN',
              'frame_id':info.header.frame_id,'R_rectified_raw_left':depth.R_rect_left.tolist(),
              'camera_info_model':'already-rectified virtual left pinhole; D=0,R=I,P=[K|0]',
              'backend':depth.backend,'robot_tf':'not supplied','covariance':'not supplied'}
        expected.append({'image':image,'info':info,'meta':meta,'clock':stamp_fields(relative)})
    rclpy.init()
    context_started=True
    node=rclpy.create_node('t265_reborn_calibrated_dds_check')
    subscriptions=[]
    for name,kind,topic in [
        ('depth',Image,'t265_reborn_calibrated_replay/depth'),
        ('camera_info',CameraInfo,'t265_reborn_calibrated_replay/camera_info'),
        ('metadata',String,'t265_reborn_calibrated_replay/metadata'),('clock',Clock,'/clock')]:
        subscriptions.append(node.create_subscription(kind,topic,
            lambda message,key=name:received[key].append(message),10))
    env={**os.environ,'PYTHONPATH':str(ROOT/'src')+':'+os.environ.get('PYTHONPATH','')}
    command=[sys.executable,'-B',str(ROOT/'examples/ros_calibrated_replay.py'),
             str(args.recording.resolve()),'--frames','3','--wait-subscribers','5']
    result['sender_command']=command
    log=(output/'sender.log').open('w')
    sender=subprocess.Popen(command,cwd=ROOT,env=env,stdout=log,stderr=log,start_new_session=True)
    deadline=time.monotonic()+20
    while time.monotonic()<deadline and time.monotonic()-started<40:
        rclpy.spin_once(node,timeout_sec=.05)
        if sender.poll() is not None and all(len(x)==3 for x in received.values()):break
        if sender.poll() not in [None,0]:raise RuntimeError('Sender failed before complete delivery')
    if sender.poll()!=0:raise AssertionError(('sender exit',sender.poll()))
    counts={k:len(v) for k,v in received.items()}
    if counts!={k:3 for k in received}:raise AssertionError(('counts',counts))
    details=[]
    for i,want in enumerate(expected):
        actual=received['depth'][i]
        info=received['camera_info'][i]
        meta=json.loads(received['metadata'][i].data)
        clock=received['clock'][i].clock
        image=want['image']
        assert actual.header==image.header==info.header
        assert (actual.width,actual.height,actual.encoding,actual.step,actual.is_bigendian)==(
            image.width,image.height,'32FC1',image.step,0)
        assert bytes(actual.data)==bytes(image.data),'Depth byte mismatch including NaN payload'
        assert info==want['info'],'CameraInfo header/dimensions/K/D/R/P/ROI/binning mismatch'
        assert meta==want['meta'],'Calibration/projection hash/original clock/time/metadata mismatch'
        assert (clock.sec,clock.nanosec)==(want['clock']['sec'],want['clock']['nanosec'])
        details.append({'frame':i,'depth_sha256':hashlib.sha256(bytes(actual.data)).hexdigest(),
            'depth_bytes':len(actual.data),'source_calibration_hash':meta['source_calibration_hash'],
            'projection_sha256':meta['rectified_projection_sha256'],'sensor_timestamp_s':meta['sensor_timestamp_s'],
            'ros_stamp':want['clock'],'all_checks':True})
    result.update(status='PASS_LOCALHOST_CALIBRATED_DDS',received=counts,frames=details,
        sender_exit=sender.poll(),runtime_backend=expected[0]['meta']['backend'],
        source_sha256={str(p.relative_to(ROOT)):sha(p) for p in [
            ROOT/'src/t265_reborn/ros.py',ROOT/'src/t265_reborn/depth.py',
            ROOT/'examples/ros_calibrated_replay.py',Path(__file__).resolve()]},
        input_manifest_sha256=sha(args.recording/'manifest.json'),live_clock_tf='NOT_TESTED')
except Exception as exc:
    result.update(status='FAIL',failure={'type':type(exc).__name__,'message':str(exc)},
                  received={k:len(v) for k,v in received.items()})
finally:
    cleanup={'sender_only':True,'sender_terminated':False,'sender_killed':False}
    if sender is not None:
        if sender.poll() is None:
            os.killpg(sender.pid,signal.SIGTERM);cleanup['sender_terminated']=True
            try:sender.wait(timeout=3)
            except subprocess.TimeoutExpired:
                os.killpg(sender.pid,signal.SIGKILL);cleanup['sender_killed']=True;sender.wait(timeout=3)
        cleanup['sender_exit']=sender.returncode
        cleanup['sender_reaped']=sender.poll() is not None
    if log:log.close()
    if node:node.destroy_node();cleanup['subscriber_node_destroyed']=True
    if context_started:rclpy.shutdown();cleanup['subscriber_context_shutdown']=not rclpy.ok()
    result['cleanup']=cleanup
    result['wall_s']=time.monotonic()-started
    result['evidence_bytes']=sum(p.stat().st_size for p in output.rglob('*') if p.is_file())
    if result['wall_s']>45 or result['evidence_bytes']>16*1024**2:
        result['status']='FAIL_LIMIT'
    save()
print(json.dumps(result,indent=2))
raise SystemExit(0 if result['status']=='PASS_LOCALHOST_CALIBRATED_DDS' else 1)
