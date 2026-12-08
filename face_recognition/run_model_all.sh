#!/bin/bash
# Stage 1 + occlusion + stress for one ArcFace-family model with BlazeFace, run one at a time
# (each loads LFW, ~10 GB RAM). ROS kept out.   Usage: ./run_model_all.sh w600k_mbf.onnx [tau] [delta]
set -u
cd "$(dirname "$0")"
M=$1; TAU=${2:-0.30}; DELTA=${3:-0.05}; TAG=arcface-$(basename "$M" .onnx)_mediapipe; S=status_$TAG.txt
E="env -u PYTHONPATH -u AMENT_PREFIX_PATH -u COLCON_PREFIX_PATH -u ROS_DISTRO -u ROS_VERSION -u ROS_PYTHON_VERSION"
rm -f "$S"
$E .venv/bin/python run_stage1.py --embedder arcface --arcface-path "$M" --detector mediapipe --ident-tol 0.005 --tau $TAU --delta $DELTA > stage1_log_$TAG.txt 2>&1
echo "stage1 exit $?" >> "$S"
$E .venv/bin/python run_occlusion.py --threshold threshold_$TAG.json --ident-tol 0.005 > occlusion_log_$TAG.txt 2>&1
echo "occlusion exit $?" >> "$S"
$E .venv/bin/python run_stress.py --threshold threshold_$TAG.json --quick --ident-tol 0.005 > stress_log_$TAG.txt 2>&1
echo "stress exit $?" >> "$S"
