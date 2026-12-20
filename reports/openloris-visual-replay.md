# Existing Office1-7 recording: current offline mapping display

2026-10-04 KST — PASS_EXISTING_REAL_RECORDING_LOCAL_GUI. Visual replay only:
v0.1 algorithms, required-gate status, wheel SCENE-DEPENDENT and integrity/depth
accuracy NOT_ESTABLISHED are unchanged. No hardware, SSH, new download,
firmware run, calibration/reset or recording conversion.

Reused private/openloris-geometric/long-total-budget/office1-7-neutral.
The existing manifest SHA256 is
3b216d15bff9c12064700a9ceadca133cf762cfa2a4dd50ef77f786b654511a6.
Its actual OpenLORIS fisheye pairs are associated with new physical T265 firmware
raw-1 poses, not bag poses, wheel poses or GT. Existing conversion/capture hashes
and the seven unchanged current source hashes are in the adjacent JSON.

Current ResizedSource → centered 90° StereoDepth → pipeline.run → OctomapMapper
processed all 169 pairs at 424×400, desktop profile, no optional geometric policy.
Relative sensor timestamps 0.802625179–34.401153087s span 33.598527908s;
the already selected input samples every sixth original pair, about 5 Hz.
Mean depth validity 76.3204%, last frame 74.5537%; map accepted 163/169, cells 7,395.
The six omitted frames are capacity resets, with no pose epoch change.

**The final bounded map retains only 10 integrated frames from 32.601325988s
through 34.401153087s.** Erased earlier submaps are not shown as if still present.
All 169 same-epoch poses remain visible separately. Invalid depth is not filled,
and the existing epoch filter/world transform is preserved.

The private display wrapper uses the existing Plotly build_figure and actual
last DepthResult/frames/exports. It adds the absent right-fisheye and optical
depth-cloud panes for this artifact; no product source was edited. Last-frame
cloud is stride 2 / 31,629 points. World transformation is exactly
T_world_pose × T_pose_left × R_rect_left.T; the last calibrated camera frustum/
forward direction are drawn. Browser world view is Y-up; optical cloud is
X-right/Y-down/Z-forward. No arbitrary coordinate flip or host SLAM.

Output:
private/openloris-visual/office1-7-20261004/424x400/replay.html
(11,130,738 B; SHA256 03ec5f24f391bb54c97d27e725c67da235c6025051d36056a30ed60758cb5575).
The unchanged stock GUI is preserved alongside it as replay-core.html.
Both include Plotly JS; no server/CDN is needed. Static image/cloud is the last
actual frame; trajectory and map summarize processing, not video playback.

Existing Windows Edge 154.0.4258.53 rendered the actual HTML in an isolated local
headless profile: four image/depth/validity heatmaps and two live 3D canvases,
169 trajectory points, 7,395 map points and 31,629 cloud points. JavaScript errors 0,
external resource requests 0. Local screenshot numerical checks found 20,768/
19,116 colored pixels in the two 3D regions; raw screenshots/media never left
private evidence or went to an AI image service. A normal visible Edge window
was subsequently requested; human visual confirmation is not claimed.
Initial wrapper parse and UNC RemoteSigned denial are preserved in the JSON.
The locally authored PS1 was then run from an allowed local workspace, under
the unchanged execution policy; no safety/Zone checks were disabled.

WSL processing 10.974 s, maximum RSS 203,376 KiB, hard timeout 240 s / AS 2 GiB / one OpenCV
thread. This is one replay/display run, not a comparative performance benchmark.
The unchanged source does not warrant repeating previously passed regressions.
212×200 was unnecessary for this bounded11-second display task.

Already measured D435 reference across 64 samples: median absolute difference
210–260 mm, RMSE767–803 mm. This is sensor agreement, not absolute depth or
SLAM/map accuracy; no reference evaluation was expanded here.

WSL open command:

    explorer.exe "$(wslpath -w <project>/private/openloris-visual/office1-7-20261004/424x400/replay.html)"

Windows PowerShell:

    Start-Process '\\wsl.localhost\Ubuntu\home\<user>\realsense-t265-reborn\private\openloris-visual\office1-7-20261004\424x400\replay.html'

Private evidence includes processing-evidence.json, metrics/trajectory/depth/map,
browser-render.json, browser-pixel-verification.json, browser-render.png and
visible-browser-open.json. This output demonstrates **T265 firmware pose +
host stereo-depth mapping**, with the stated bounded-map limits; it establishes
neither a new SLAM system nor trajectory/map accuracy.
