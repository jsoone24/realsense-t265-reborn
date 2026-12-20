#!/usr/bin/env python3
"""Print Markdown tables from experiments/gpu_stereo_compare.py results.json."""
import argparse
import json
from pathlib import Path

STAGES=['rectify_cpu','h2d_images','rectify_kernel','d2h_rectified','sgbm_left_cpu','sgbm_right_cpu','masks_cpu',
        'depth_cpu','mask_depth_cpu','h2d_disparity','match_kernel','d2h_disparity','geometry_kernel','d2h_outputs',
        'cloud_cpu','map_select','map_transform','octomap_insert','depth_total','map_total','end_to_end',
        'end_to_end_with_resize','host_submit','wait_device','h2d_images_event','rectify_event','match_event',
        'geometry_event']


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('results',type=Path);a=p.parse_args()
    r=json.loads(a.results.read_text())
    print(f"status={r['status']} contention={r.get('contention','NOT_RECORDED')} gpu_before={r['gpu_snapshot_before']!r}")
    groups={}
    for e in r['results']:groups.setdefault((tuple(e['size']),e['profile']),[]).append(e)
    for (size,profile),entries in groups.items():
        print(f"\n### {size[0]}x{size[1]} {profile} (median ms; p95 for end-to-end)\n")
        names=[e['path'] for e in entries]
        print('| stage | '+' | '.join(names)+' |');print('|---|'+'---:|'*len(names))
        for stage in STAGES:
            cells=[]
            for e in entries:
                s=e.get('stage_ms',{}).get(stage)
                cells.append('' if s is None else f"{s['median']:.3f}")
            if any(cells):print(f'| {stage} | '+' | '.join(cells)+' |')
        print('| end_to_end p95 | '+' | '.join(f"{e['stage_ms']['end_to_end']['p95']:.3f}" for e in entries)+' |')
        print('| contention | '+' | '.join(e.get('contention','NOT_RECORDED') for e in entries)+' |')
        print('| idle util before/after (max %) | '+' | '.join(
            f"{max(e['idle_baseline_before']['samples_percent'],default=None)}/{max(e['idle_baseline_after']['samples_percent'],default=None)}"
            if 'idle_baseline_after' in e else '' for e in entries)+' |')
        print('| init (ms) | '+' | '.join(f"{e['initialization_ms']:.0f}" for e in entries)+' |')
        print('| occupied cells | '+' | '.join(str(e['map']['occupied_cells']) for e in entries)+' |')
        print('| integrated / capacity resets | '+' | '.join(
            f"{e['map'].get('integrated_frames','?')}/{e['map'].get('capacity_resets','?')}" for e in entries)+' |')
        cpu=entries[0]['stage_ms']['end_to_end']['median']
        print('| speedup vs cpu (e2e median) | '+' | '.join(f"{cpu/e['stage_ms']['end_to_end']['median']:.2f}x" for e in entries)+' |')
        for e in entries:
            q=e.get('quality_vs_cpu')
            if q:
                keys=['valid_fraction','cpu_valid_fraction','both_valid_fraction','disparity_absdiff_median',
                      'disparity_within_1px','depth_reldiff_median','depth_reldiff_p95']
                text=', '.join(f"{k}={q[k]['median']:.4f}" for k in keys if isinstance(q.get(k),dict))
                print(f"- {e['path']}: identical_valid={q.get('identical_valid')} identical_disparity={q.get('identical_disparity')} {text}")


if __name__=='__main__':
    main()
