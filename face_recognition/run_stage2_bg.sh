#!/bin/bash
# Detached Stage 2 run (survives session restarts). ROS kept out.  Usage: ./run_stage2_bg.sh <threshold.json> <val|test> [extra args]
cd "$(dirname "$0")"
T=$1; SPLIT=$2; shift 2
TAG=$(basename "$T" .json | sed 's/^threshold//')
env -u PYTHONPATH -u AMENT_PREFIX_PATH -u COLCON_PREFIX_PATH -u ROS_DISTRO -u ROS_VERSION -u ROS_PYTHON_VERSION \
  .venv/bin/python run_stage2.py --threshold "$T" --split "$SPLIT" "$@" > "stage2_log${TAG}_${SPLIT}.txt" 2>&1
echo "exit $?" > "stage2_status${TAG}_${SPLIT}.txt"
