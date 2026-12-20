#!/usr/bin/env bash
# Optional project-local Jazzy prefix; no global environment or apt changes.
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
ROS_PREFIX="$ROOT/.deps/ros/prefix"
VENV_SITE=$("$ROOT/.venv/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
export PYTHONPATH="$ROS_PREFIX/opt/ros/jazzy/lib/python3.12/site-packages:$ROS_PREFIX/opt/ros/jazzy/local/lib/python3.12/dist-packages:$ROOT/src:$ROOT/build/native:$VENV_SITE:/usr/lib/python3/dist-packages"
export LD_LIBRARY_PATH="$ROS_PREFIX/opt/ros/jazzy/lib:$ROS_PREFIX/usr/lib/x86_64-linux-gnu"
export AMENT_PREFIX_PATH="$ROS_PREFIX/opt/ros/jazzy"
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST ROS_STATIC_PEERS= RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export ROS_DOMAIN_ID="${T265_REBORN_ROS_DOMAIN_ID:-66}"
unset ROS_DISCOVERY_SERVER FASTDDS_DEFAULT_PROFILES_FILE FASTRTPS_DEFAULT_PROFILES_FILE RMW_FASTRTPS_USE_QOS_FROM_XML
export PYTHONDONTWRITEBYTECODE=1
exec "$ROOT/.venv/bin/python" "$@"
