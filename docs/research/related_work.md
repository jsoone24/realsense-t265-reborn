# Focused prior work (accessed 2026-10-02)

These are comparisons of original papers, not reproduced author benchmarks.
No novelty claim follows from porting T265 or implementing reprojection errors.

| Primary source / version | What was read and established | Relation and limits for this project |
|---|---|---|
| [TemporalStereo, arXiv2211.13755v2](https://arxiv.org/html/2211.13755v2), IROS2023 | Sparse coarse-to-fine cost volumes use previous geometry/context. Evaluations include SceneFlow/TartanAir/KITTI; conclusion identifies camera-pose dependence as a limitation. | Reusing previous geometry for stereo is established work. Our pilot screens externally supplied poses before map insertion; it does not implement or outperform temporal stereo. Author network training/weights have not been run. |
| [Reinforcement Learning Meets Visual Odometry, arXiv2407.15626v1](https://arxiv.org/html/2407.15626v1), ECCV2024 | Sec3–4: PPO selects keyframes/grid sizes in SVO/DSO; observations include tracked points and map state. TartanAir training; EuRoC/TUM/KITTI evaluation. Matched ablations use ground-truth initialization; SOTA comparisons use normal initialization. Sec6 notes unstable rewards when VO fails and unseen/static motion limitations. | T265 does not expose equivalent internal VO/keyframe controls. Host verification selection is a different action interface; no RL advantage is established here. Reproducing this work entails more than applying its reward to T265 confidence. [Author code](https://github.com/uzh-rpg/rl_vo) is identified, not executed or incorporated. |
| [IV-SLAM, PMLR155 pp1100–1109](https://proceedings.mlr.press/v155/rabiee21a/rabiee21a.pdf), CoRL2020 proceedings2021 | Paper studies context-dependent feature reprojection noise, autonomous supervision, feature selection and estimation weighting. Evaluated on challenging real robot data. | Reliability-aware feature/mapping treatment is established. Our untrained LK residual is only a consistency test, not calibrated uncertainty. We have not reproduced IV-SLAM training or its real-world performance. |

Our falsifiable difference candidate is allocation between additional depth and
optional host checks with a black-box pose provider and bounded compute. The
current pilot does not yet compare additional depth allocation under equal wall
time, so it cannot establish that difference as a research contribution.
