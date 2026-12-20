# Fixed synthetic VO endpoint diagnosis

The original 3mm endpoint requirement **remains FAIL**. Five predeclared component conditions point to the fractional-pixel render/LK subsystem as the dominant supported candidate in this fixture. Rendering interpolation and LK photometric bias have not been separated. Core, calibration, original config/algorithm/assertion, six original artifacts and all real-run results are unchanged.

| Condition | Expected / estimated endpoint X | X error | Interpretation |
|---|---|---|---|
| Actual stereo + actual LK |57 /61.647172mm |+4.647172mm |Original FAIL reproduced exactly |
| Oracle 2m depth + actual LK |57 /61.647407mm |+4.647407mm |Depth replacement barely changes error |
| Actual depth + oracle exact flow |57 /57.004577mm |+0.004577mm |Oracle component, not operational VO |
| Oracle depth + oracle flow |57 /57.000332mm |+0.000332mm |Oracle PnP/composition check |
| Integer 1px render + actual depth/LK |237.5 /237.458370mm |−0.041630mm |Different-motion rendering control |

All conditions tracked 19 steps. The instrumented actual-depth/LK calculation matches the frozen original function at every step with maximum absolute transform difference 0.0, reproducing the prior endpoint 61.64717193370928mm exactly. The original 3mm assertion was not edited or relaxed.

Feature stereo depth averaged 1.999917m, median 2m. Replacing it with exact 2m changed endpoint X by 0.000235mm, retaining the original failure. Supplying exact declared temporal flow (−0.24px/step) while preserving observed depth reduced endpoint X error to 0.004577mm; both oracles reduced it to 0.000332mm. This does not support stereo metric scale or PnP/composition as the dominant cause here, although their behavior under other geometry remains untested.

Observed original LK dx averaged −0.270384px against declared −0.24px. The integer-render control averaged −0.999989px against −1px and yielded 0.041630mm endpoint error. Its motion is 0.0125m/step rather than 0.003m/step, so it is not a repaired or matched-distance version of the original fixture. Mean flow is descriptive; PnP uses the entire correspondence field and can also estimate rotation, so mean-flow bias is not an exact endpoint decomposition.

The same 20 frames, seed 7, 2m plane,192×128 calibration and fixed GFTT/LK/PnP settings were used where applicable. Oracle flow/depth is explicitly a known-input component test: it is never offered as practical VO performance or a new real-run outcome. No GT/pose/IMU was passed to the image-only estimator. Rendering ideal shifts remain a fixture declaration, not a measured optical-flow ground truth from an independent renderer. No float renderer, interpolation correction, LK replacement, sweep or source edit was tested.

The experiment took 0.536s internally, 0.686s with the wrapper, peak RSS 66912KiB, one CPU thread and less than 256KiB new private evidence. The 120s/1GiB execution cap and 16MiB evidence cap were enforced. No downloads, real VO reruns, SDK initialization, T265/Nano/SSH or hardware state changes occurred. The prior 20→22 minute overrun stays in its original evidence; this new task has a separate 10 minute deadline recorded in the protocol and JSON.

Reproduce with the pinned CPU environment; from the worker checkout use the absolute Lead launcher path in private execution.json:

```sh
env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  prlimit --as=1073741824 -- timeout 120s bash scripts/python_legacy.sh -B \
  experiments/research_synthetic_diagnosis.py \
  --output private/research-synthetic-diagnosis/new-run
```

[JSON](research-synthetic-diagnosis.json) contains frozen conditions, code/data/measurement hashes, imported source hashes, budgets, component summaries and limitations. All synthetic per-step transforms/diagnostics remain in private evidence. The [original exploratory report](research-integrity.md) and its failed standalone checks are unchanged.

The narrow conclusion is fractional-render/LK interaction in this one planar seed, with exact depth/flow substitutions showing numerically sound PnP composition under ideal input. It does not establish real-scene integrity, uncertainty calibration, corrected production VO or a reason to enter RL. Any investigation requiring fixture/source/calibration changes must be separately scoped by Lead.
