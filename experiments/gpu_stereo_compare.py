#!/usr/bin/env python3
"""CPU / hybrid / CUDA stereo pipeline comparison on one neutral recording.

Same frames for every path; per-stage wall times (transfers separate), CUDA
event kernel times, initialization cost, warmup excluded from statistics, and
quality against the current CPU StereoDepth output. Bounded frames, a global
deadline and a fresh private output directory. No device/USB/SDK access.

Example (RTX3070/WSL or Nano; the Lead owns Nano execution):
  PYTHONPATH=src:build/native python3 -B experiments/gpu_stereo_compare.py \
    --input RECORDING --output private/gpu-compare/RUN --cubin-dir build/cuda \
    --frames 40 --warmup 5 --timeout-s 900
"""
import argparse
import hashlib
import json
import os
import platform
import signal
import subprocess
import sys
import time
from pathlib import Path

PROFILES={'desktop':{'max_points':2048,'max_nodes':100000,'resolution':.08},
          'edge':{'max_points':512,'max_nodes':20000,'resolution':.12}}
# Paths compared. CudaStereo placements: (rectify, matcher, geometry, extra kwargs).
PATHS={
    'cpu':None,
    'hybrid-gpu-rectify':('cuda','opencv-sgbm','cpu',{}),
    'hybrid-gpu-geometry':('cpu','opencv-sgbm','cuda',{'map':True}),
    'hybrid-gpu-rectify-geometry':('cuda','opencv-sgbm','cuda',{'map':True}),
    'gpu-sgm8':('cuda','cuda-sgm','cuda',{'map':True,'paths':8}),
    'gpu-sgm4':('cuda','cuda-sgm','cuda',{'map':True,'paths':4}),
    # Device-resident hot path: only selected map points are downloaded.
    'gpu-sgm8-hot':('cuda','cuda-sgm','cuda',{'map':True,'paths':8,'hot':True}),
    'gpu-sgm4-hot':('cuda','cuda-sgm','cuda',{'map':True,'paths':4,'hot':True}),
}


class Deadline(Exception):pass


def sha256(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for chunk in iter(lambda:f.read(1<<20),b''):h.update(chunk)
    return h.hexdigest()


def stats(values):
    import numpy as np
    v=np.asarray(values,float)
    return {'median':float(np.median(v)),'p95':float(np.percentile(v,95)),'mean':float(v.mean()),
            'min':float(v.min()),'max':float(v.max()),'n':int(v.size)}


CONTENTION_UTIL_PERCENT=10.  # idle-baseline GPU utilization above this marks a block CONTENDED


def _run(command):
    try:
        out=subprocess.run(command,capture_output=True,text=True,timeout=5)
        return out.stdout.strip() if out.returncode==0 else f'exit {out.returncode}'
    except (OSError,subprocess.TimeoutExpired) as error:
        return f'unavailable: {type(error).__name__}'


def gpu_snapshot():
    return {'gpu':_run(['nvidia-smi','--query-gpu=name,utilization.gpu,memory.used,clocks.sm,pstate','--format=csv,noheader']),
            'compute_apps':_run(['nvidia-smi','--query-compute-apps=pid,process_name,used_memory','--format=csv'])}


def utilization_sample():
    """Instantaneous GPU utilization percent: nvidia-smi, else Jetson sysfs load (0.1% units)."""
    text=_run(['nvidia-smi','--query-gpu=utilization.gpu','--format=csv,noheader,nounits'])
    try:return float(text.splitlines()[0]),'nvidia-smi'
    except (ValueError,IndexError):pass
    for path in ('/sys/devices/gpu.0/load','/sys/devices/platform/gpu.0/load'):
        try:return float(Path(path).read_text().strip())/10.,path
        except (OSError,ValueError):pass
    return None,'unavailable'


def idle_baseline(seconds=2.,interval=.25):
    """Sample utilization while this process issues no GPU work (WSL hides foreign processes)."""
    samples=[];source='unavailable';end=time.monotonic()+seconds
    while time.monotonic()<end:
        value,source=utilization_sample()
        if value is not None:samples.append(value)
        time.sleep(interval)
    if not samples:label='UNKNOWN'
    else:label='CONTENDED' if max(samples)>CONTENTION_UTIL_PERCENT else 'UNCONTENDED'
    return {'samples_percent':samples,'source':source,'label':label,'threshold_percent':CONTENTION_UTIL_PERCENT,
            'snapshot':gpu_snapshot()}


def cpu_compute(stereo, frame, timing):
    """Instrumented copy of StereoDepth.compute (verified equal on frame 0)."""
    import cv2,numpy as np
    import _native
    from t265_reborn.depth import DepthResult
    tick=time.perf_counter;t0=tick()
    left,right=[cv2.remap(im,*m,cv2.INTER_LINEAR) for im,m in zip((frame.left,frame.right),stereo.maps)]
    t1=tick()
    d=stereo.left_matcher.compute(left,right).astype(np.float32)/16
    t2=tick()
    dr=stereo.right_matcher.compute(right,left).astype(np.float32)/16
    t3=tick()
    valid=(d>0)&stereo.roi[0]
    y,x=np.indices(d.shape)
    xr=np.rint(x-d).astype(np.int32)
    inside=(xr>=0)&(xr<d.shape[1]);xc=np.clip(xr,0,d.shape[1]-1)
    valid&=inside&stereo.roi[1][y,xc]
    valid&=(dr[y,xc]>-stereo.disparities)&(np.abs(d+dr[y,xc])<=1.5)
    t4=tick()
    z=_native.depth_from_disparity(d,stereo.K[0,0],stereo.baseline,stereo.offset,stereo.max_depth)
    valid&=np.isfinite(z);z[~valid]=np.nan
    t5=tick()
    timing.update(rectify_cpu=(t1-t0)*1000,sgbm_left_cpu=(t2-t1)*1000,sgbm_right_cpu=(t3-t2)*1000,
                  masks_cpu=(t4-t3)*1000,depth_cpu=(t5-t4)*1000)
    return DepthResult(left,right,d,z,valid,stereo.K,stereo.R1,stereo.baseline,stereo.backend,{})


def map_stage(mapper, frame, depth, calibration, gpu_points, timing):
    """Instrumented copy of OctomapMapper.integrate for the time-aligned case."""
    import numpy as np
    from t265_reborn.geometry import transform, world_rectified
    tick=time.perf_counter;t0=tick()
    if frame.pose is None or abs(frame.pose.timestamp_s-frame.timestamp_s)>.015:
        timing['map_skipped']=1;return {'integrated':False}
    if mapper.epoch is not None and mapper.epoch!=frame.pose.epoch:
        mapper.map=type(mapper.map)(*mapper.parameters)
    mapper.epoch=frame.pose.epoch
    if gpu_points:
        points=mapper.select_points(depth);t2=tick();timing['cloud_cpu']=0.;timing['map_select']=(t2-t0)*1000
    else:
        points=depth.cloud();t1=tick()
        if len(points)>mapper.max_points:
            points=points[np.linspace(0,len(points)-1,mapper.max_points,dtype=int)]
        t2=tick();timing['cloud_cpu']=(t1-t0)*1000;timing['map_select']=(t2-t1)*1000
    twc=world_rectified(frame.pose,calibration,depth.R_rect_left)
    points=transform(points,twc).astype(np.float32)
    t3=tick()
    result=dict(mapper.map.integrate(points,twc[:3,3].astype(np.float32).tolist(),mapper.max_range))
    t4=tick()
    timing.update(map_transform=(t3-t2)*1000,octomap_insert=(t4-t3)*1000)
    return result


def quality(result, reference):
    import numpy as np
    both=result.valid&reference.valid
    out={'valid_fraction':float(result.valid.mean()),'cpu_valid_fraction':float(reference.valid.mean()),
         'both_valid_fraction':float(both.mean()),
         'only_this_valid_fraction':float((result.valid&~reference.valid).mean()),
         'only_cpu_valid_fraction':float((reference.valid&~result.valid).mean())}
    if both.any():
        dd=np.abs(result.disparity-reference.disparity)[both]
        rel=np.abs(result.depth-reference.depth)[both]/reference.depth[both]
        out.update(disparity_absdiff_median=float(np.median(dd)),disparity_absdiff_p95=float(np.percentile(dd,95)),
                   disparity_within_1px=float((dd<=1).mean()),disparity_within_0_5px=float((dd<=.5).mean()),
                   depth_reldiff_median=float(np.median(rel)),depth_reldiff_p95=float(np.percentile(rel,95)),
                   depth_absdiff_median_m=float(np.median(np.abs(result.depth-reference.depth)[both])))
    out['identical_valid']=bool(np.array_equal(result.valid,reference.valid))
    out['identical_disparity']=bool(np.array_equal(result.disparity,reference.disparity))
    out['max_depth_absdiff_m']=float(np.nanmax(np.abs(result.depth-reference.depth))) if both.any() else None
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--input',required=True,type=Path,help='Neutral recording directory (read-only)')
    p.add_argument('--output',required=True,type=Path,help='New private output directory (must not exist)')
    p.add_argument('--cubin-dir',required=True,type=Path,help='Directory with stereo.smXY.cubin')
    p.add_argument('--frames',type=int,default=40,help='Measured frames per path (30..200)')
    p.add_argument('--warmup',type=int,default=5,help='Warmup frames excluded from statistics (1..20)')
    p.add_argument('--sizes',default='424x400,212x200')
    p.add_argument('--profiles',default='desktop,edge')
    p.add_argument('--paths',default=','.join(PATHS))
    p.add_argument('--threads',type=int,default=1,help='OpenCV threads (Nano runs used 1)')
    p.add_argument('--timeout-s',type=int,default=900)
    a=p.parse_args()
    if not 30<=a.frames<=200 or not 1<=a.warmup<=20 or not 60<=a.timeout_s<=3600 or not 1<=a.threads<=16:
        raise SystemExit('Bounded frames 30..200, warmup 1..20, timeout 60..3600 s, threads 1..16')
    sizes=[tuple(int(v) for v in s.split('x')) for s in a.sizes.split(',')]
    profiles=a.profiles.split(',');paths=a.paths.split(',')
    if any(x not in PROFILES for x in profiles) or any(x not in PATHS for x in paths) or 'cpu' not in paths:
        raise SystemExit('Unknown profile/path; the cpu path is required as quality reference')
    a.output.mkdir(parents=True,exist_ok=False,mode=0o700)
    def expire(*_):raise Deadline()
    signal.signal(signal.SIGALRM,expire);signal.alarm(a.timeout_s)
    started=time.perf_counter()
    import cv2,numpy as np
    import _native
    from t265_reborn.recording import RecordingSource
    from t265_reborn.sources import ResizedSource
    from t265_reborn.depth import StereoDepth
    from t265_reborn.mapping import OctomapMapper
    from t265_reborn.cuda_stereo import CudaStereo, CudaMapInputMapper
    cv2.setNumThreads(a.threads)
    report={'schema':1,'status':'RUNNING','argv':sys.argv,'frames':a.frames,'warmup':a.warmup,
            'opencv_threads':a.threads,'host':{'platform':platform.platform(),'machine':platform.machine(),
            'python':sys.version.split()[0],'numpy':np.__version__,'opencv':cv2.__version__,
            'cpu_count':os.cpu_count()},'gpu_snapshot_before':gpu_snapshot(),
            'cubins':{f.name:sha256(f) for f in sorted(a.cubin_dir.glob('stereo.sm*.cubin'))},
            'source_sha256':{n:sha256(Path(__file__).resolve().parents[1]/'src/t265_reborn'/n)
                             for n in ('cuda_stereo.py','depth.py','mapping.py')},
            'native_stereo_cu_sha256':None,'results':[],'failures':[]}
    cu=Path(__file__).resolve().parents[1]/'native/stereo.cu'
    if cu.exists():report['native_stereo_cu_sha256']=sha256(cu)
    out=a.output/'results.json'
    def save():out.write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    try:
        source=RecordingSource(a.input)
        report['input']={'path_name':a.input.name,'manifest_sha256':sha256(a.input/'manifest.json'),
                         'recording_frames':len(source.entries),'calibration_hash':source.calibration.digest}
        need=a.frames+a.warmup
        if len(source.entries)<need:raise ValueError('Recording has fewer frames than warmup+frames')
        for width,height in sizes:
            resized=ResizedSource(source,width,height)
            frames=[];resize_ms=[]
            for frame in resized:
                frames.append(frame);resize_ms.append(resized.last_resize_ms)
                if len(frames)>=need:break
            cal=resized.calibration
            cpu_stereo=StereoDepth(cal,disparities=32)
            # Fidelity of the instrumented CPU copy.
            check=cpu_compute(cpu_stereo,frames[0],{});real=cpu_stereo.compute(frames[0])
            if not (np.array_equal(check.valid,real.valid) and np.array_equal(check.disparity,real.disparity)):
                raise RuntimeError('Instrumented CPU path differs from StereoDepth.compute')
            references=[None]*need
            for profile in profiles:
                config=PROFILES[profile]
                for name in paths:
                    entry={'size':[width,height],'profile':profile,'path':name,'status':'RUNNING',
                           'idle_baseline_before':idle_baseline()}
                    report['results'].append(entry);save()
                    stereo=None
                    try:
                        if PATHS[name] is None:
                            backend=cpu_stereo.backend;init_ms=0.
                            mapper=OctomapMapper(**config);use_gpu_points=False
                        else:
                            rect,match,geo,extra=PATHS[name]
                            t=time.perf_counter()
                            stereo=CudaStereo(cal,a.cubin_dir/'stereo.sm{}{}.cubin'.format(*_device_cc()),rect,match,geo,
                                              disparities=32,paths=extra.get('paths',8),
                                              map_points=config['max_points'] if extra.get('map') else 0)
                            init_ms=(time.perf_counter()-t)*1000;backend=stereo.backend
                            entry['device']={k:v for k,v in stereo.info.items() if k!='backend'}
                            use_gpu_points=bool(extra.get('map'))
                            mapper=(CudaMapInputMapper if use_gpu_points else OctomapMapper)(**config)
                        if PATHS[name] is None:extra={}
                        entry['backend']=backend+' + '+mapper.backend;entry['initialization_ms']=init_ms
                        rows=[];qualities=[];integrated=0;resets=0
                        for index,frame in enumerate(frames):
                            timing={}
                            t0=time.perf_counter()
                            if stereo is None:
                                depth=cpu_compute(cpu_stereo,frame,timing)
                            elif extra.get('hot'):
                                depth=stereo.compute_map_input(frame)
                                timing.update({k:v for k,v in stereo.last_timing_ms.items() if k!='total'})
                            else:
                                depth=stereo.compute(frame)
                                timing.update({k:v for k,v in stereo.last_timing_ms.items()
                                               if k not in ('rectify','stereo','depth','total')})
                            t1=time.perf_counter()
                            mapped=map_stage(mapper,frame,depth,cal,use_gpu_points,timing)
                            t2=time.perf_counter()
                            integrated+=bool(mapped.get('integrated',not mapped.get('reset_this_frame',True)))
                            resets+=bool(mapped.get('reset_this_frame',False))
                            timing.update(depth_total=(t1-t0)*1000,map_total=(t2-t1)*1000,end_to_end=(t2-t0)*1000,
                                          end_to_end_with_resize=(t2-t0)*1000+resize_ms[index])
                            if stereo is None and references[index] is None:references[index]=depth
                            elif stereo is not None and index>=a.warmup and not extra.get('hot'):
                                qualities.append(quality(depth,references[index]))
                            if index>=a.warmup:rows.append(timing)
                        if stereo is not None and stereo.placement[1]=='cuda-sgm':
                            # Separate pass so event records do not perturb the timings above.
                            stereo.profile_kernels=True;breakdown=[]
                            for frame in frames[a.warmup:a.warmup+10]:
                                stereo.compute(frame);breakdown.append(stereo.kernel_breakdown())
                            stereo.profile_kernels=False
                            entry['sgm_kernel_breakdown_ms']={k:stats([b[k] for b in breakdown]) for k in breakdown[0]}
                        keys=sorted({k for r in rows for k in r})
                        entry['stage_ms']={k:stats([r.get(k,0.) for r in rows]) for k in keys}
                        entry['resize_cpu_ms']=stats(resize_ms[a.warmup:])
                        if qualities:
                            entry['quality_vs_cpu']={k:(stats([q[k] for q in qualities if q.get(k) is not None])
                                if not isinstance(qualities[0].get(k),bool) else all(q[k] for q in qualities))
                                for k in qualities[0] if qualities[0].get(k) is not None}
                        occupied=mapper.occupied()
                        entry['map']={'occupied_cells':int(len(occupied)),'integrated_frames':integrated,
                                      'capacity_resets':resets,'frames_total':len(frames),
                                      'occupied_sha256':hashlib.sha256(np.round(np.asarray(occupied)[np.lexsort(np.asarray(occupied).T)],5).tobytes()).hexdigest() if len(occupied) else None}
                        entry['status']='PASS'
                    except Deadline:raise
                    except Exception as error:  # keep going; failures stay visible
                        entry['status']='FAIL';entry['error']=f'{type(error).__name__}: {error}'
                        report['failures'].append(entry['error'])
                    finally:
                        if stereo is not None:stereo.close()
                    entry['idle_baseline_after']=idle_baseline()
                    labels={entry['idle_baseline_before']['label'],entry['idle_baseline_after']['label']}
                    entry['contention']=('CONTENDED' if 'CONTENDED' in labels else
                                         'UNKNOWN' if 'UNKNOWN' in labels else 'UNCONTENDED')
                    save()
        report['status']='PASS' if not report['failures'] else 'PARTIAL_FAIL'
        labels={e.get('contention') for e in report['results']}
        report['contention']=('CONTENDED' if 'CONTENDED' in labels else 'UNKNOWN' if 'UNKNOWN' in labels
                              else 'UNCONTENDED')
    except Deadline:
        report['status']='TIMEOUT'
    except Exception as error:
        report['status']='FAIL';report['failures'].append(f'{type(error).__name__}: {error}')
    finally:
        signal.alarm(0)
        report['gpu_snapshot_after']=gpu_snapshot()
        report['elapsed_s']=time.perf_counter()-started
        save()
    print('GPU_STEREO_COMPARE='+json.dumps({'status':report['status'],'contention':report.get('contention'),
                                            'results':str(out)}),flush=True)
    return 0 if report['status']=='PASS' else 2


def _device_cc():
    import ctypes
    driver=ctypes.CDLL('libcuda.so.1')
    if driver.cuInit(0):raise RuntimeError('cuInit failed')
    device,major,minor=ctypes.c_int(),ctypes.c_int(),ctypes.c_int()
    if driver.cuDeviceGet(ctypes.byref(device),0):raise RuntimeError('cuDeviceGet failed')
    driver.cuDeviceGetAttribute(ctypes.byref(major),75,device);driver.cuDeviceGetAttribute(ctypes.byref(minor),76,device)
    return major.value,minor.value


if __name__=='__main__':
    sys.exit(main())
