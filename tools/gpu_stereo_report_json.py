#!/usr/bin/env python3
"""Condense gpu_stereo_compare results.json files into an anonymized report JSON.

Keeps backend names, device/cubin identity, input manifest hashes, stage
median/p95, quality medians and map cell counts. No images or paths to private data.
"""
import argparse
import json
from pathlib import Path


def condense(path):
    r=json.loads(Path(path).read_text())
    runs=[]
    for e in r['results']:
        item={k:e.get(k) for k in ('size','profile','path','status','backend','initialization_ms','error')}
        item['device']=e.get('device');item['contention']=e.get('contention','NOT_RECORDED')
        for key in ('idle_baseline_before','idle_baseline_after'):
            if key in e:item[key]={k:e[key][k] for k in ('samples_percent','source','label')}
        item['stage_ms']={k:{'median':v['median'],'p95':v['p95']} for k,v in e.get('stage_ms',{}).items()}
        if 'sgm_kernel_breakdown_ms' in e:
            item['sgm_kernel_breakdown_median_ms']={k:v['median'] for k,v in e['sgm_kernel_breakdown_ms'].items()}
        q=e.get('quality_vs_cpu')
        if q:item['quality_vs_cpu_median']={k:(v['median'] if isinstance(v,dict) else v) for k,v in q.items()}
        item['map']=e.get('map')
        runs.append(item)
    return {'run':Path(path).parent.name,'status':r['status'],'contention':r.get('contention','NOT_RECORDED'),'frames':r['frames'],'warmup':r['warmup'],
            'opencv_threads':r['opencv_threads'],'host':r['host'],'gpu_snapshot_before':r['gpu_snapshot_before'],
            'gpu_snapshot_after':r.get('gpu_snapshot_after'),'cubins_sha256':r['cubins'],
            'native_stereo_cu_sha256':r['native_stereo_cu_sha256'],'source_sha256':r['source_sha256'],
            'input':{k:v for k,v in r.get('input',{}).items() if k!='path_name'},'elapsed_s':r.get('elapsed_s'),
            'failures':r['failures'],'results':runs}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--extra',type=Path)
    p.add_argument('results',nargs='+',type=Path);a=p.parse_args()
    report={'schema':1,'runs':[condense(x) for x in a.results]}
    if a.extra:report.update(json.loads(a.extra.read_text()))
    a.output.write_text(json.dumps(report,indent=1,allow_nan=False)+'\n')


if __name__=='__main__':
    main()
