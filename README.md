# T265 Reborn

T265 Reborn computes depth from stereo images and builds maps on Linux. Start with synthetic frames on the CPU or connect a RealSense T265 using the [hardware setup guide](docs/reproduce.md). The Python package reads synthetic frames, neutral recordings and SDK streams through a common interface. The geometry header also works in a C++17 project.

[한국어 시작 안내](START_HERE.md) · [API](docs/api.md) · [Compatibility](docs/compatibility.md) · [Known issues](docs/known-issues.md)

This independent project has no affiliation with Intel or RealSense. Original project code is available under the [MIT License](LICENSE). [SDK and USB/IP patches](patches/README.md) have separate Apache-2.0 and GPL-3.0-only terms. See [third-party terms](THIRD_PARTY_NOTICES.md) before using the patches.

**Source distribution only.** Optional T265 builds can embed proprietary firmware.
Do not publish locally built SDK binaries, staged libraries, firmware caches or
system images on the strength of the source license. See the [firmware boundary](THIRD_PARTY_NOTICES.md#firmware-and-compiled-artifacts).

## Check the geometry header

With a C++17 compiler, run this standalone check from the repository root. It requires no Python environment, SDK or camera.

```bash
mkdir -p private
c++ -std=c++17 -Iinclude examples/geometry.cpp -o private/geometry-example
./private/geometry-example
```

Look for `geometry PASS`. This checks disparity correction and projection with known inputs. See [verification status](STATUS.md) for the hardware tests that remain open.

## Try the CPU pipeline

Use x86-64 Linux, Python 3.12 with development headers and venv support, a C++17 compiler and OctoMap 1.9.7 development files. The commands below need neither USB access nor firmware. Run them from the project root in Bash.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements-desktop.lock
python -m pip install cmake==3.28.3 ninja==1.11.1.4 pybind11==2.13.6
python -m pip install --no-build-isolation --no-deps -e .
bash scripts/build_core.sh
python -B -m unittest discover -s tests -v
python -B examples/depth_only.py
```

The example prints the depth backend, the median distance in metres and the fraction of valid pixels. To record 30 synthetic frames and inspect their reconstruction, run the following in the same shell.

```bash
umask 077
mkdir -p private
run=$(mktemp -d private/demo.XXXXXXXX)
python -B examples/replay.py --write-recording "$run/recording" \
  --output "$run/replay" --frames 30 --profile edge --html
echo "$run/replay/replay.html"
```

Open the printed file locally. The page embeds Plotly and works offline. Synthetic inputs exercise the pipeline but cannot measure real tracking accuracy.

## Choose a workflow

| Task | Start here | Boundary |
|---|---|---|
| Implement a source or depth backend | [API guide](docs/api.md), [architecture](docs/architecture.md) | CPU replay needs no SDK |
| Connect a camera | [Reproduction guide](docs/reproduce.md), [feature matrix](docs/feature-matrix.md) | Legacy SDK 2.50.0 and modern 2.58.4 use separate processes |
| Publish poses and depth in ROS 2 | [Jazzy replay](docs/ros2-jazzy.md), [live mapper](docs/ros2-live.md) | Requires a ROS runtime |
| Compare desktop and Nano | [Measurements](reports/current-pipeline-desktop-nano.md) | Lab helpers and hardware are external |
| Evaluate wheel fusion | [Recorded trials](reports/openloris-wheel-series.md) | Benefits varied by scene |

## Evidence and limitations

The v0.2 evaluation closed on 4 October 2026. Native Ubuntu 24.04 camera testing remains open. See [status](STATUS.md) for the distinction between historical device runs and current CPU checks. The reports include negative results and performance limits. Do not rely on this research software for safety-critical navigation or authentication.

Keep recordings, indoor maps, device IDs and raw logs under the ignored `private/` directory. Review the [data handling notes](PRIVACY.md) before sharing results.
