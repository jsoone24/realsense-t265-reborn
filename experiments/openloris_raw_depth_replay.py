#!/usr/bin/env python3
"""Camera-free long raw SDK bag replay into the public stereo API.

Selected source pixels/times/exposure must match exactly. There is no firmware
loopback, recorded pose or GT input. Numeric comparisons only, not accuracy.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import threading
import time

import cv2
import numpy as np

from t265_reborn.depth import StereoDepth
from t265_reborn.model import StereoFrame
from t265_reborn.sdk import release_native_handle
from t265_reborn.sources import ResizedSource
from openloris_depth_reference import source_stereo_calibration

ROOT=Path(__file__).resolve().parents[1]


def digest_file(path):
    value=hashlib.sha256()
    with path.open('rb') as stream:
        while block:=stream.read(1024*1024):value.update(block)
    return value.hexdigest()


def capture(source, selection):
    info=json.loads((source/'raw-input.json').read_text())
    if info['status']!='PASS_HOST_RAW_CONVERSION' or info['recorded_pose_profiles']!=0:
        raise ValueError('Verified pose-free four-stream raw input required')
    before=(source/'raw-input.bag').stat()
    if digest_file(source/'raw-input.bag')!=info['bag_sha256']:
        raise ValueError('Cached raw bag hash changed')
    after=(source/'raw-input.bag').stat()
    if (before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_ino,after.st_size,after.st_mtime_ns):
        raise ValueError('Raw bag identity changed during hashing')
    manifest=json.loads((source/'result.json').read_text())
    if manifest['artifacts']!=selection['source_artifacts']:raise ValueError('Selected source differs')
    for name in ('events','calibration'):
        if digest_file(source/(name+'.json'))!=manifest['artifacts'][name]:
            raise ValueError('Source metadata changed: '+name)
    cal=source_stereo_calibration(json.loads((source/'calibration.json').read_text()))[0]
    selected={row[eye]['frame_number']:row for row in selection['samples'] for eye in ('left',)}
    if len(selected)!=32:raise ValueError('Frozen32 selected frames required')
    origin=info['raw_origin_ns']
    expected={}
    for row in selection['samples']:
        for index,eye in ((1,'left'),(2,'right')):
            event=row[eye]
            expected[index,event['frame_number']]=event
    import pyrealsense2 as rs
    context=rs.context();device=None;sensors=[];opened=[];running=[]
    images={};counts=Counter();errors=[];guard=threading.Lock()
    start=time.monotonic()
    try:
        device=context.load_device(str((source/'raw-input.bag').resolve()))
        playback=device.as_playback();playback.set_real_time(False)
        sensors=device.query_sensors()
        if len(sensors)!=1:raise ValueError('Expected one four-stream recorded sensor')
        sensor=sensors[0];profiles=sensor.get_stream_profiles()
        if len(profiles)!=4 or any(p.stream_type()==rs.stream.pose for p in profiles):
            raise ValueError('Unexpected pose or missing raw profiles')
        def callback(frame):
            try:
                profile=frame.get_profile();number=frame.get_frame_number()
                name='/t265/'+('fisheye'+str(profile.stream_index())+'/image_raw'
                    if profile.stream_type()==rs.stream.fisheye else str(profile.stream_type()).split('.')[-1]+'/sample')
                with guard:
                    if counts[name]+1!=number:raise ValueError('Raw gap/order mismatch: '+name)
                    counts[name]+=1
                if profile.stream_type()!=rs.stream.fisheye:return
                key=profile.stream_index(),number
                if key not in expected:return
                event=expected[key]
                stamp=frame.get_timestamp()
                if abs(stamp-(event['timestamp_ns']-origin)*1e-6)>1e-6:
                    raise ValueError('Selected raw time changed')
                if frame.get_frame_timestamp_domain()!=rs.timestamp_domain.hardware_clock:
                    raise ValueError('Selected raw clock changed')
                if frame.get_frame_metadata(rs.frame_metadata_value.actual_exposure)!=event['exposure']:
                    raise ValueError('Selected source exposure changed')
                pixels=np.asanyarray(frame.get_data()).copy()
                if pixels.shape!=(800,848) or pixels.dtype!=np.uint8:
                    raise ValueError('Selected source image layout changed')
                if hashlib.sha256(pixels.tobytes()).hexdigest()!=event['sha256']:
                    raise ValueError('Selected source pixels changed')
                with guard:images[key]=pixels
            except Exception as error:
                with guard:errors.append(str(error))
        sensor.open(profiles);opened.append(sensor)
        sensor.start(callback);running.append(sensor)
        limit=time.monotonic()+45
        while time.monotonic()<limit:
            if errors:raise RuntimeError(errors[0])
            if counts and playback.current_status()==rs.playback_status.stopped:break
            time.sleep(.01)
        else:raise TimeoutError('Recorded raw capture exceeded45s')
        if errors or len(images)!=64 or dict(counts)!=info['raw_counts']:
            raise ValueError('Recorded count/selected source gate failed: '+str(dict(counts))+' / '+str(len(images)))
        frames=[]
        for row in selection['samples']:
            left,right=row['left'],row['right']
            stamp=(left['timestamp_ns']-origin)*1e-9
            frames.append(StereoFrame(images[1,left['frame_number']],images[2,right['frame_number']],
                stamp,'openloris-source',left['frame_number'],cal.digest,
                provenance='hash-verified public raw SDK replay; explicit published calibration; no pose input'))
        return cal,frames,dict(bag_sha256=info['bag_sha256'],counts=dict(counts),selected_pairs=len(frames),
            source_span_s=frames[-1].timestamp_s-frames[0].timestamp_s,
            selected_pixels_time_exposure_verified=True,recorded_pose_profiles=0,
            capture_wall_s=time.monotonic()-start)
    finally:
        cleanup=[]
        for sensor in reversed(running):
            try:sensor.stop()
            except RuntimeError as e:cleanup.append(str(e))
        for sensor in reversed(opened):
            try:sensor.close()
            except RuntimeError as e:cleanup.append(str(e))
        for sensor in reversed(sensors):release_native_handle(sensor)
        if device is not None:
            playback=None
            release_native_handle(device)
        release_native_handle(context)
        if cleanup:raise RuntimeError('Recorded replay cleanup failed: '+repr(cleanup))


def benchmark(source,selection,output):
    if not output.resolve().is_relative_to(ROOT/'private'):raise ValueError('Private new output required')
    output.mkdir(parents=True,exist_ok=False,mode=0o700)
    result={'status':'EXECUTING_RAW_ONLY_HOST_REPLAY','camera_or_firmware_used':False,
            'wheel_accuracy_trial':False,'groundtruth_or_pose_input':False,'repeats':3,'profiles':{}}
    start=time.monotonic()
    try:
        data=json.loads(selection.read_text())
        if data['status']!='EXTRACTED_SENSOR_REFERENCE':raise ValueError('Frozen long sample selection required')
        cal,frames,proof=capture(source,data);result['capture']=proof
        cv2.setNumThreads(1)
        class Input:
            calibration=cal
            def __iter__(self):return iter(frames)
        for width,height in ((212,200),(424,400)):
            rows=[]
            for repeat in range(3):
                resized=ResizedSource(Input(),width,height);backend=StereoDepth(resized.calibration)
                zhash=hashlib.sha256();vhash=hashlib.sha256();timings=[];valid=[]
                run_start=time.monotonic()
                for frame in resized:
                    begin=time.perf_counter();depth=backend.compute(frame)
                    timings.append((time.perf_counter()-begin)*1000+resized.last_resize_ms)
                    zhash.update(depth.depth.astype('<f4').tobytes());vhash.update(depth.valid.tobytes())
                    valid.append(float(depth.valid.mean()))
                rows.append(dict(repeat=repeat,depth_sha256=zhash.hexdigest(),valid_sha256=vhash.hexdigest(),
                    valid_fraction=float(np.mean(valid)),processing_with_resize_median_ms=float(np.median(timings)),
                    processing_with_resize_p95_ms=float(np.percentile(timings,95)),
                    whole_processing_wall_s=time.monotonic()-run_start,backend=backend.backend))
            result['profiles'][f'{width}x{height}']=rows
        result.update(status='PASS_RECORDED_HOST_PROCESSING',numpy=np.__version__,opencv=cv2.__version__,
            calibration_hash=cal.digest,selection_sha256=digest_file(selection),
            source_sha256={name:digest_file(ROOT/name) for name in ('src/t265_reborn/depth.py','src/t265_reborn/geometry.py',
                'src/t265_reborn/sources.py','experiments/openloris_raw_depth_replay.py','experiments/openloris_depth_reference.py')})
    except BaseException as error:
        result.update(status='FAIL_RECORDED_HOST_PROCESSING',reason=str(error),error_type=type(error).__name__)
        raise
    finally:
        result['elapsed_s']=time.monotonic()-start
        (output/'result.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',type=Path,required=True);p.add_argument('--selection',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();r=benchmark(a.input,a.selection,a.output);print(json.dumps(r))
if __name__=='__main__':main()
