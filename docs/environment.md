# Environment evidence — 2026-10-02

Core development: WSL Ubuntu24.04.5, kernel6.18.33.2-microsoft-standard-WSL2, x86_64, GCC13.3.0, CMake3.28.3, Ninja1.11.1, Python3.12.3. User hardware:5600X/RTX3070/32GB; observed WSL allocation23GiB/12 logical CPUs. Workspace free space remained above850GiB during these runs. Builds use local prefixes and bounded parallelism, normally2–4 jobs.

Nine original diagnostic tests pass. Optional processing tests require the project venv/native module. The restricted sandbox hid USB/GPU capabilities; actual SDK and GPU probes used authorized normal WSL execution. Doctor output is capability discovery, not camera/CUDA/GUI validation.

WSLg original Viewer window creation and normal WM_DELETE close passed. The research HTML was actually rendered with the existing Windows Edge headless client using only synthetic data and a separate local profile. Its computation and HTML generation were in WSL. No camera screenshot was sent externally; original camera display remains blocked.

usbipd-win5.3.0 was installed after explicit approval, with official hash/signature verification. T265-only bind/attach and udev owner-only access (mode 0600) rules were approved/applied. Official runtime firmware upload succeeds with an opt-in64KiB chunk patch, but runtime USB attachment resets the camera. See STATUS and known issues; the earlier absence of usbipd is historical, not current state. No host reboot, WSL shutdown, kernel/NVIDIA update or permanent camera firmware flash occurred.

Actual Nano: original4GB board, stock4.9.337/L4T32.7.6. Shared strict SSH identity/serial lock was reused from the active JetPack project. CPU Python3.12 processing runs in an isolated Noble userspace slice; optional GPU geometry uses stock CUDA Driver API10020. Neither is whole-system Noble boot evidence. No Nano OS/power/driver configuration was changed by this project.

Private evidence: private/diagnostics/, private/build-logs/, private/nano*/. Anonymous timing/quality summaries: reports/. No general Windows user-directory or environment dump was taken.
