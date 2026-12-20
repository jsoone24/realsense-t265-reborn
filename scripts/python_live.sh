#!/usr/bin/env bash
# Isolated SDK 2.50 + optional project-local ROS2 runtime in one process.
# No global environment, apt or system changes. The ros-viz layer is used when present.
set -euo pipefail
umask 077
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
VENV_SITE=$("$ROOT/.venv/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
PY="$ROOT/install/legacy-2.50.0/python:$ROOT/src:$ROOT/build/native"
LIB="$ROOT/install/legacy-2.50.0/lib"
AMENT=""
for prefix in "$ROOT/.deps/ros-viz/prefix" "$ROOT/.deps/ros/prefix"; do
  if [ -d "$prefix/opt/ros/jazzy" ]; then
    PY="$PY:$prefix/opt/ros/jazzy/lib/python3.12/site-packages:$prefix/opt/ros/jazzy/local/lib/python3.12/dist-packages"
    LIB="$LIB:$prefix/opt/ros/jazzy/lib:$prefix/usr/lib/x86_64-linux-gnu"
    AMENT="${AMENT:+$AMENT:}$prefix/opt/ros/jazzy"
  fi
done
export PYTHONPATH="$PY:$VENV_SITE:/usr/lib/python3/dist-packages"
export LD_LIBRARY_PATH="$LIB"
export AMENT_PREFIX_PATH="$AMENT"
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST ROS_STATIC_PEERS= RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export ROS_DOMAIN_ID="${T265_REBORN_ROS_DOMAIN_ID:-66}"
unset ROS_DISCOVERY_SERVER FASTDDS_DEFAULT_PROFILES_FILE FASTRTPS_DEFAULT_PROFILES_FILE RMW_FASTRTPS_USE_QOS_FROM_XML
export PYTHONDONTWRITEBYTECODE=1
exec "$ROOT/.venv/bin/python" "$@"
