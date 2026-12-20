#!/usr/bin/env bash
# Project-local Jazzy visualization layer (.deps/ros-viz) over the base runtime
# (.deps/ros). No global environment, apt/dpkg or system configuration changes.
# Usage: scripts/ros_viz.sh python ARGS...   (rclpy + tf2/nav/visualization msgs)
#        scripts/ros_viz.sh rviz2 ARGS...    (RViz2 with rviz_default_plugins)
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
BASE="$ROOT/.deps/ros/prefix"
VIZ="$ROOT/.deps/ros-viz/prefix"
for prefix in "$BASE" "$VIZ"; do
  [[ -d "$prefix/opt/ros/jazzy" ]] || { echo "missing prefix: $prefix (run scripts/fetch_dependencies.py --extract)" >&2; exit 3; }
done
J=opt/ros/jazzy
VENV_SITE=$("$ROOT/.venv/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
export PYTHONPATH="$VIZ/$J/lib/python3.12/site-packages:$BASE/$J/lib/python3.12/site-packages:$BASE/$J/local/lib/python3.12/dist-packages:$ROOT/src:$ROOT/build/native:$VENV_SITE:/usr/lib/python3/dist-packages"
export LD_LIBRARY_PATH="$VIZ/$J/lib:$VIZ/$J/opt/rviz_ogre_vendor/lib:$VIZ/$J/opt/gz_math_vendor/lib:$VIZ/$J/opt/gz_utils_vendor/lib:$VIZ/usr/lib/x86_64-linux-gnu:$BASE/$J/lib:$BASE/usr/lib/x86_64-linux-gnu"
export AMENT_PREFIX_PATH="$VIZ/$J:$BASE/$J"
# Locally extracted Qt5 SVG plugins (libqt5svg5); host Qt default plugin dirs remain searched.
export QT_PLUGIN_PATH="$VIZ/usr/lib/x86_64-linux-gnu/qt5/plugins"
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST ROS_STATIC_PEERS= RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export ROS_DOMAIN_ID="${T265_REBORN_ROS_DOMAIN_ID:-66}"
unset ROS_DISCOVERY_SERVER FASTDDS_DEFAULT_PROFILES_FILE FASTRTPS_DEFAULT_PROFILES_FILE RMW_FASTRTPS_USE_QOS_FROM_XML
export PYTHONDONTWRITEBYTECODE=1
# ROS logs stay inside the repo-ignored private tree unless the caller chose a path.
export ROS_LOG_DIR="${ROS_LOG_DIR:-$ROOT/private/ros-viz/ros-log}"
mode="${1:-}"; shift || true
case "$mode" in
  python) exec "$ROOT/.venv/bin/python" "$@" ;;
  rviz2)
    # RViz2 writes $HOME/.rviz2/persistent_settings; keep it project-local by default.
    export HOME="${T265_REBORN_RVIZ_HOME:-$ROOT/private/ros-viz/home}"
    mkdir -p "$HOME"
    # GL selection (process-local): auto = Mesa d3d12 GPU driver when WSL /dev/dxg exists
    # (host Mesa otherwise picked llvmpipe under WSLg); software = llvmpipe; system = untouched.
    case "${T265_REBORN_RVIZ_GL:-auto}" in
      auto) [[ -e /dev/dxg && -z "${GALLIUM_DRIVER:-}${LIBGL_ALWAYS_SOFTWARE:-}" ]] && export GALLIUM_DRIVER=d3d12 ;;
      d3d12) unset LIBGL_ALWAYS_SOFTWARE; export GALLIUM_DRIVER=d3d12 ;;
      software) unset GALLIUM_DRIVER; export LIBGL_ALWAYS_SOFTWARE=1 ;;
      system) ;;
      *) echo "T265_REBORN_RVIZ_GL must be auto|d3d12|software|system" >&2; exit 2 ;;
    esac
    exec "$VIZ/$J/lib/rviz2/rviz2" "$@" ;;
  *) echo "usage: $0 {python|rviz2} [args...]" >&2; exit 2 ;;
esac
