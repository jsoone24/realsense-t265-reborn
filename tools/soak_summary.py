#!/usr/bin/env python3
"""Summarize a bounded live-mapper soak session (private evidence -> aggregate JSON).

Reports SDK stream counts vs elapsed time, sensor gaps/reversals, queue drops/max,
RSS trend, T265 temperature, map growth, clock drift, GPU snapshots, host load and
crash/hang indicators. Aggregates only; no images or identifiers.
"""
import argparse, csv, gzip, json
from pathlib import Path
import numpy as np


def slope_per_hour(t, y):
    t, y = np.asarray(t, float), np.asarray(y, float)
    ok = np.isfinite(t) & np.isfinite(y)
    return float(np.polyfit(t[ok], y[ok], 1)[0]*3600) if ok.sum() >= 3 and np.ptp(t[ok]) > 0 else None


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--session', type=Path, required=True)
    p.add_argument('--gpu-csv', type=Path)
    p.add_argument('--loadavg', type=Path)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    s = a.session
    trial = json.loads((s/'trial.json').read_text())
    summary = json.loads((s/'live-mapper/summary.json').read_text())
    statuses = [json.loads(l) for l in (s/'live-mapper/status.jsonl').read_text().splitlines() if l.strip()]
    rows = list(csv.DictReader((s/'live-mapper/frames.csv').open()))
    elapsed = summary['elapsed_s']
    counts = summary.get('sdk', {}).get('received_counts', {})
    nominal = {'stream.fisheye:1': 30, 'stream.fisheye:2': 30, 'stream.pose:0': 200, 'stream.gyro:0': 200, 'stream.accel:0': 62.5}
    streams = {k: {'count': v, 'rate_hz': v/elapsed, 'nominal_hz': nominal.get(k)} for k, v in counts.items()}
    t = [x['elapsed_s'] for x in statuses]
    rss = [x.get('rss_kib') for x in statuses]
    temps = [(x['elapsed_s'], x['temperatures_c']) for x in statuses if x.get('temperatures_c')]
    temp_series = {}
    for tt, d in temps:
        for k, v in d.items():
            temp_series.setdefault(k, []).append((tt, v))
    hz = [x['counters']['processed'] for x in statuses]
    windows = []
    for i in range(0, len(statuses)-60, 60):
        dt = t[i+60]-t[i]
        windows.append((hz[i+60]-hz[i])/dt if dt > 0 else None)
    result = {
        'trial_status': trial['status'], 'live_mapper_exit': trial['steps'].get('live_mapper', {}).get('exit_code'),
        'elapsed_s': elapsed, 'errors': summary['errors'], 'threads_alive_after_stop': summary['threads_alive_after_stop'],
        'sdk': {k: v for k, v in summary.get('sdk', {}).items() if k != 'received_counts'}, 'streams': streams,
        'pose_sensor_gap_ms': summary['pose_sensor_gap_ms'], 'frame_sensor_gap_ms': summary['frame_sensor_gap_ms'],
        'counters': summary['counters'], 'processed_hz_overall': summary['processed_hz'],
        'processed_hz_per_minute': {'min': float(np.nanmin(windows)) if windows else None,
                                    'max': float(np.nanmax(windows)) if windows else None,
                                    'first': windows[0] if windows else None, 'last': windows[-1] if windows else None},
        'host_age_ms': summary['host_age_ms'], 'worker_ms': summary['worker_ms'],
        'pose_publish_host_latency_ms': summary['pose_publish_host_latency_ms'],
        'rss_kib': {'first': rss[0], 'last': rss[-1], 'max': max(r for r in rss if r), 'slope_kib_per_hour': slope_per_hour(t, rss),
                    'slope_last_half_kib_per_hour': slope_per_hour(t[len(t)//2:], rss[len(rss)//2:])},
        'peak_rss_kib': summary['peak_rss_kib'],
        'temperatures_c': {k: {'first': v[0][1], 'last': v[-1][1], 'min': min(x[1] for x in v), 'max': max(x[1] for x in v), 'samples': len(v)}
                           for k, v in temp_series.items()},
        'map': {'final_cells': summary['map_cells'], 'growth': summary['map_growth'][::8],
                'last_nodes': rows[-1].get('map_nodes') if rows else None, 'last_memory_bytes': rows[-1].get('map_memory_bytes') if rows else None},
        'clock': summary['clock'],
        'ros_published': summary.get('ros_published'),
        'pose_time_coverage': summary.get('pose_time_coverage'),
        'whole_run_gap_counters': {k: summary['counters'].get(k) for k in ('pose_gaps_over_10ms', 'frame_gaps_over_50ms')},
        'max_sensor_gap_ms_whole_run': summary.get('max_sensor_gap_ms_whole_run'),
        'stall_restarts': summary.get('stall_restarts'),
        'sessions': [{k: x.get(k) for k in ('elapsed_s', 'errors', 'stalled', 'map_cells')} for x in summary.get('sessions', [])],
        'pose_reordered_dropped': summary.get('sdk', {}).get('pose_reordered_dropped'),
    }
    poses = sorted((s/'live-mapper').glob('artifacts*/poses.csv*'))
    if poses:
        completeness = []
        for path in poses:
            r = list(csv.reader(gzip.open(path, 'rt') if path.suffix == '.gz' else path.open()))[2:]
            if len(r) < 2:
                continue
            seq = np.array([int(x[3]) for x in r]); t = np.array([float(x[0]) for x in r])
            d = np.diff(seq)
            slots = np.unique(np.rint((t-t.min())/0.005).astype(np.int64))
            completeness.append({'file': path.parent.name, 'rows': len(r), 'span_s': float(t[-1]-t[0]),
                                 'clock': r[0][1], 'device_time_slot_coverage': float(len(slots)/(slots.max()+1)),
                                 'rate_hz': float((len(r)-1)/(t[-1]-t[0])) if t[-1] > t[0] else None,
                                 'sequence_missing': int((d-1)[d > 1].sum()), 'sequence_gap_events': int((d > 1).sum()),
                                 'max_time_gap_ms': float(np.diff(t).max()*1000)})
        result['pose_log_completeness'] = completeness
    if a.gpu_csv and a.gpu_csv.exists():
        g = [l.split(',') for l in a.gpu_csv.read_text().splitlines() if l.count(',') == 2]
        util = [float(x[0].strip(' %')) for x in g]; mem = [float(x[1].strip().split()[0]) for x in g]; temp = [float(x[2]) for x in g]
        result['gpu_whole_device'] = {'samples': len(g), 'util_pct_median': float(np.median(util)), 'mem_mib_min': min(mem), 'mem_mib_max': max(mem),
                                      'temp_c_max': max(temp), 'note': 'whole-GPU, includes foreign workloads; live mapper used no CUDA'}
    if a.loadavg and a.loadavg.exists():
        l = [x.split() for x in a.loadavg.read_text().splitlines() if x.strip()]
        one = [float(x[1]) for x in l]
        result['host_loadavg_1min'] = {'samples': len(one), 'median': float(np.median(one)), 'max': max(one), 'cpus': int(l[0][4])}
    a.output.write_text(json.dumps(result, indent=2, default=str)+'\n')
    print(json.dumps({k: result[k] for k in ('trial_status', 'errors', 'threads_alive_after_stop', 'processed_hz_overall', 'rss_kib', 'temperatures_c')}, default=str))


if __name__ == '__main__':
    main()
