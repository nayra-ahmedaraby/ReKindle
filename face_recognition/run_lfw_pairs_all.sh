#!/usr/bin/env bash
# Step 8: official LFW pairs for the shipping model, the R50 reference and the original FaceNet.
cd "$(dirname "$0")"
for t in ${@:-threshold_arcface-w600k_mbf_mediapipe_refine.json threshold_arcface-w600k_r50_mediapipe.json threshold.json}; do
  echo "=== $t"; .venv/bin/python run_lfw_pairs.py --threshold "$t" --attributes lfw_attributes.txt 2>&1 | grep -v "onnxruntime\|W0000\|I0000\|INFO\|E0000"
done
echo DONE
