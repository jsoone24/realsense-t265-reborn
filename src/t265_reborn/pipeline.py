"""One processing path for device, SDK recording and neutral recording sources."""
import csv
from collections import Counter
import json
from pathlib import Path
import time
import numpy as np
from .depth import StereoDepth
from .mapping import OctomapMapper
from .verification import GeometricVerifier,InspectionPolicy,update_verification_reference


PROFILES={
    'desktop':{'disparities':32,'max_points':2048,'max_nodes':100000,'resolution':.08},
    'edge':{'disparities':32,'max_points':512,'max_nodes':20000,'resolution':.12},
    'edge-narrow':{'disparities':16,'max_points':512,'max_nodes':20000,'resolution':.12},
}


def run(source, output, profile='desktop', policy='none', max_frames=60, html=False, max_checks=10000,
        depth_backend=None, fixed_phase=0):
    if profile not in PROFILES or not 1<=max_frames<=1000:
        raise ValueError('Invalid bounded pipeline configuration')
    output=Path(output);output.mkdir(parents=True,exist_ok=False,mode=0o700)
    config=PROFILES[profile]
    stereo=depth_backend or StereoDepth(source.calibration,disparities=config['disparities'])
    mapper=OctomapMapper(**{k:v for k,v in config.items() if k!='disparities'})
    verifier=GeometricVerifier();selector=InspectionPolicy(policy,max_checks=max_checks,phase=fixed_phase)
    previous=prior_depth=None;rows=[];display_frames=[];display_depths=[];trajectory=[];trajectory_epochs=[]
    for index,frame in enumerate(source):
        start=time.perf_counter()
        depth=stereo.compute(frame)
        reference_reset=False
        if previous is not None and frame.pose is not None and (
                previous.clock!=frame.clock or previous.pose.epoch!=frame.pose.epoch):
            # A declared new world frame cannot be checked against the old one.
            previous=prior_depth=None
            reference_reset=True
        do_check,why=selector.choose(index,previous,frame)
        if reference_reset:why='pose-epoch-reference-reset'
        verification=verifier.check(previous,prior_depth,frame,depth,source.calibration) if do_check else None
        accepted=verification is None or verification.status=='PASS'
        t=time.perf_counter();mapping=mapper.integrate(frame,depth,source.calibration,accepted)
        mapping_ms=(time.perf_counter()-t)*1000
        previous,prior_depth,reseeded=update_verification_reference(previous,prior_depth,frame,depth,verification)
        row={'sequence':frame.sequence,'sensor_s':frame.timestamp_s,'valid_fraction':float(depth.valid.mean()),
             'input_resize_ms':getattr(source, 'last_resize_ms', 0.),
             **{f'{k}_ms':v for k,v in depth.timing_ms.items()},'map_ms':mapping_ms,
             'check_ms':verification.elapsed_ms if verification else 0.,
             'decision':verification.status if verification else 'UNCHECKED',
             'residual_px':verification.median_px if verification else None,
             'reason':verification.reason if verification else why,
             'integrated':mapping['integrated'],'map_reason':mapping['reason'],
             'pose_epoch':frame.pose.epoch if frame.pose else None,'reference_reseeded':reseeded,
             'epoch_reset':mapping.get('epoch_reset',False),
             'map_nodes':mapping.get('nodes'), 'map_memory_bytes':mapping.get('memory_bytes'),
             'total_ms':(time.perf_counter()-start)*1000,'backend':depth.backend+' + '+mapper.backend}
        rows.append(row)
        if frame.pose is not None:
            trajectory.append([frame.timestamp_s,*frame.pose.T_world_pose[:3,3]])
            trajectory_epochs.append(frame.pose.epoch)
        # Acceptance does not silently repair poses. Rejected observations never mutate the map.
        if html:
            # Keep one image/depth for rendering; trajectory/decisions stay bounded by max_frames.
            display_frames.append(frame);display_depths[:]=[depth]
            if len(display_frames)>1:
                display_frames[0:len(display_frames)-1]=[]
        if index+1>=max_frames:break
    if not rows:raise ValueError('No stereo frames received')
    occupied=mapper.occupied()
    np.savetxt(output/'occupied.xyz',occupied,fmt='%.6f')
    with (output/'trajectory.csv').open('w',newline='') as file:
        writer=csv.writer(file)
        writer.writerow(('sensor_s','x_m','y_m','z_m','pose_epoch'))
        writer.writerows([*point,epoch] for point,epoch in zip(trajectory,trajectory_epochs))
    with (output/'metrics.csv').open('w',newline='') as file:
        writer=csv.DictWriter(file,fieldnames=rows[0].keys());writer.writeheader();writer.writerows(rows)
    np.savez_compressed(output/'last-depth.npz',depth=depth.depth,valid=depth.valid,K=depth.K,R_rect_left=depth.R_rect_left)
    times=np.array([r['total_ms'] for r in rows])
    summary={'schema':1,'frames':len(rows),'profile':profile,'config':config,'policy':policy,
        'image_size':[source.calibration.width,source.calibration.height],
        'checks':selector.checked,'backend':rows[0]['backend'],'calibration_hash':source.calibration.digest,
        'processing_median_ms':float(np.median(times)),'processing_p95_ms':float(np.percentile(times,95)),
        'mean_valid_fraction':float(np.mean([r['valid_fraction'] for r in rows])),
        'integrated_frames':sum(r['integrated'] for r in rows),'occupied_cells_exported':len(occupied),
        'map_epoch':mapper.epoch,'reference_reseeds':sum(r['reference_reseeded'] for r in rows),
        'trajectory_epoch_counts':dict(Counter(trajectory_epochs)),
        'gui_ms':0.,'gui_bytes':0,'sensor_to_output_latency':'NOT_MEASURED; clocks not synchronized'}
    summary['processing_plus_resize_median_ms']=float(np.median([
        r['total_ms']+r['input_resize_ms'] for r in rows]))
    if html:
        from .viewer import render
        t=time.perf_counter()
        summary['gui_bytes']=render(output/'replay.html',display_frames,display_depths,rows,occupied,trajectory,
                                    trajectory_epochs=trajectory_epochs,map_epoch=mapper.epoch)
        summary['gui_ms']=(time.perf_counter()-t)*1000
    (output/'summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n')
    return summary
