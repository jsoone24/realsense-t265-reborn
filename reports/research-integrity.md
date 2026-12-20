# Stereo-depth VO motion witness — exploratory measurement

A fixed stereo-depth VO baseline produced connected trajectories on two cached Office runs. **Integrity remains NOT_ESTABLISHED**, and its declared synthetic endpoint gate failed. It is a separate estimator sharing T265 fisheye images and stereo calibration, not an independent sensor or independently failing witness. The frozen wheel-series result is separate.

The algorithm receives SHA-checked stereo pixels, calibration and timestamps only, with pose=None and no IMU. Corrected 90° forward depth at 424×400, 32disparities, block 5,LR check and 8m maximum depth feeds GFTT/LK, forward-backward filtering, EPNP RANSAC and iterative refinement. The 100iterations, 2px, .99 confidence, 12 minimum correspondences/inliers and .5 minimum inlier fraction were fixed before both real runs. No sweep, pose/GT recovery, SDK, camera, Nano or download was used. VO composes the inverse of the previous-optical-to-current-camera transform. [OpenCV4.10 PnP](https://docs.opencv.org/4.10.0/d5/d1f/calib3d_solvePnP.html), [LK API](https://docs.opencv.org/4.10.0/dc/d6b/group__video__track.html).

| Run | Span / pairs | Tracked / failed edges | GT available / missing | VO ATE first / SE3 | Firmware ATE first / SE3 | VO / firmware1s translation RPE |
|---|---|---|---|---|---|---|
| Office1-5 |43.998s /221 |220 /0 |218 /3 |86.39 /58.12mm |105.07 /49.35mm |11.15 /14.25mm |
| Office1-7 |33.599s /169 |168 /0 |169 /0 |50.81 /35.03mm |180.99 /138.88mm |8.94 /19.97mm |

Both have one segment. A rejected edge closes that segment; the next image/depth starts an independent VO origin, and whole-run metrics are invalid across the boundary. No real failure/resumption was observed. The 3 invalid Office1-5 GT brackets stay unlabelled while all 221 images are processed.

GT/firmware are evaluated after the VO trajectory is saved, at the rectified left camera. First-pose SE3 alignment is fixed once; full SE3 alignment has no scale fit. 1s RPE uses native OptiTrack start/end brackets<=25ms. Selected estimates are about 200ms apart with a separate 250ms interpolation bound. Firmware uses nearest recorded pose timestamps and VO uses image timestamps, with maximum offsets 6.71/2.51ms and slightly different RPE sample sets. These are not identical-time controlled comparisons. Office1-5 also shows alignment sensitivity: firmware full SE3 ATE is smaller despite VO first-pose ATE/RPE being smaller.

Local disagreement RMSE is 5.69/4.89mm translation and 0.330/0.103° rotation. The fixed descriptive 0.1m/5° local gate alarms 0, missing 138/71 global firmware GT position labels>0.1m. No measured local firmware step exceeds the 0.1m GT translation label. Local consistency and accumulated global drift are different questions.

After viewing the runs, Lead requested one **post-result exploratory** cumulative comparison of stored trajectories. The gauge uses only the first firmware and VO rectified-camera poses, fixed without GT; thresholds remain 0.1m/5°. GT is loaded afterwards to count label intersections.

| Run | Cumulative disagreement RMSE / max | Bad-label alarms / misses | Good-label alarms / no alarm | GT-missing alarms |
|---|---|---|---|---|
| Office1-5 |164.79 /243.75mm |138 /0 |34 /46 |3 |
| Office1-7 |149.82 /311.82mm |62 /9 |0 /98 |0 |

First alarms occur at 9.9995s/21.8017s; first bad labels at 10.3995s/20.4018s. This supports further investigation of a cumulative-motion witness, with Office1-5 false alerts and Office1-7 delayed misses. It is not held-out validation, calibrated uncertainty,209 independent failures or proof identifying which estimator is wrong. Shared calibration, depth errors, first-gauge orientation and timestamp offsets remain unisolated.

Known nonplanar rigid transform plus 8/80 outliers passes at 1e-6 numerical tolerance; insufficient correspondences return unavailable. The depth+LK/PnP pipeline on the existing 2m plane fails its unchanged 3mm endpoint requirement: 57mm actual X movement becomes 61.65mm. First-pose ATE is 2.61mm; endpoint error 4.65mm. The 20-image fixture is shorter than 1s, so 1s RPE is unavailable. Standalone research checks are **2PASS,1FAIL**, exit1; no skip or expectedFailure. Lead requested moving that unchanged assertion outside product unittest discovery. [JSON](research-integrity.json) records original/moved source hashes, commands and private lineage. Synthetic scale/raster/warp/depth/conditioning causes are not separated.

Median depth+VO step 37.59/37.30ms excludes image SHA/decode, resize, export and GT. Full run 10.83/8.06s, high-water RSS 107740/96932KiB. One CPU thread, 120s/1GiB cap, less than 1MiB new evidence, 0 downloads. One fixed run each cannot establish repeat variation, live 30fps, sensor latency, power, Nano performance or scene generalization.

[Prior D435 agreement](openloris-depth-reference.md) is a sensor reference with unresolved sensor/calibration/occlusion uncertainty, not absolute depth truth. This trial does not reevaluate D435 or isolate depth bias as a trajectory cause. Both runs share one Office environment; no tracking outage was observed. Global first-pose labels are alignment/calibration sensitive, not causal hardware faults.

Reproduce with matching long neutral recording/public extraction and the pinned CPU launcher. From the worker checkout use the absolute Lead launcher path shown in private execution.json.

```sh
env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  prlimit --as=1073741824 -- timeout 120s bash scripts/python_legacy.sh -B \
  experiments/research_integrity_vo.py --recording <private/office1-N-neutral> \
  --input <private/public-source-for-same-run> --output private/research-integrity/new-run
env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  prlimit --as=1073741824 -- timeout 120s bash scripts/python_legacy.sh -B \
  experiments/research_integrity_cumulative.py --recording <same-recording> \
  --input <same-public-source> --vo-result <new-run/result.json> \
  --output private/research-integrity/new-cumulative
bash scripts/python_legacy.sh -B experiments/research_integrity_checks.py -v
```

The final command exits 1 at the preserved endpoint assertion. Public JSON contains exact protocol/input/config/code/import hashes, budgets, failure states and aggregates. Images, per-frame poses/errors and trajectories remain ignored private evidence in the worker worktree.

Do not adopt a core integrity monitor or enter RL from this result. A follow-up needs an independent scene/sequence holdout and a declared cumulative timing/alignment/uncertainty protocol before results, plus synthetic metric-scale diagnosis.
