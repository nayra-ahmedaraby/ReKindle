#!/bin/bash
# Step 3 runs for ArcFace R50 + BlazeFace, one at a time (each loads LFW, ~10 GB RAM). ROS kept out.
cd "$(dirname "$0")"
E="env -u PYTHONPATH -u AMENT_PREFIX_PATH -u COLCON_PREFIX_PATH -u ROS_DISTRO -u ROS_VERSION -u ROS_PYTHON_VERSION"
T=threshold_arcface-w600k_r50_mediapipe.json
$E .venv/bin/python run_occlusion.py --threshold $T --ident-tol 0.005 > occlusion_log_arcface_mediapipe.txt 2>&1
echo "occlusion exit $?" > blazeface_status.txt
$E .venv/bin/python run_stress.py --threshold $T --quick --ident-tol 0.005 > stress_log_arcface_mediapipe.txt 2>&1
echo "stress exit $?" >> blazeface_status.txt
