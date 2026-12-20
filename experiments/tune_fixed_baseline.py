"""Tune periodic phase on validation only, then rerun held-out records unchanged."""
import csv,json
from pathlib import Path
import cv2
from t265_reborn.recording import RecordingSource,digest_file
from t265_reborn.pipeline import run
cv2.setNumThreads(1)
root=Path('private/policy-pilot-tuned');root.mkdir(exist_ok=False,mode=0o700)
config=json.loads(Path('experiments/pilot_config.json').read_text())
def evaluate(split,seed,mode,phase=0):
 source=Path(f'private/policy-pilot/{split}-{seed}-recording')
 path=root/f'{split}-{seed}-{mode}-{phase}'
 result=run(RecordingSource(source),path,policy=mode,max_frames=60,
   max_checks=10000 if mode=='always' else 15,fixed_phase=phase)
 rows=list(csv.DictReader((path/'metrics.csv').open()))
 bad=set(config['jump_frames']) if split!='challenge' else set(range(6,60))
 good=set(range(60))-bad;accepted={int(r['sequence']) for r in rows if r['integrated']=='True'}
 return {**result,'split':split,'seed':seed,'phase':phase,'bad_integrated':len(bad&accepted),
  'bad_total':len(bad),'good_integrated':len(good&accepted),'good_total':len(good),
  'check_total_ms':sum(float(r['check_ms']) for r in rows),
  'processing_total_ms':sum(float(r['total_ms']) for r in rows),
  'data_hash':digest_file(source/'manifest.json')}
validation=[evaluate('validation',11,'fixed',phase) for phase in range(4)]
best=min(validation,key=lambda r:(r['bad_integrated'],r['good_total']-r['good_integrated'],r['phase']))['phase']
results=[evaluate(split,seed,mode,best if mode=='fixed' else 0)
 for split,seed in [('test',21),('test',22),('test',23),('challenge',31)]
 for mode in ('none','fixed','rule','always')]
report={'phase_selection':'validation only: minimize bad integration, then good rejection, then phase index',
 'fixed_selected_phase':best,'validation':validation,'results':results,
 'limits':'inspection-count caps, NOT matched wall time or additional-depth allocation; same scene family'}
(root/'results.json').write_text(json.dumps(report,indent=2)+'\n')
print('selected_phase',best)
for r in results:print(r['split'],r['seed'],r['policy'],r['bad_integrated'],r['good_integrated'],r['checks'])
