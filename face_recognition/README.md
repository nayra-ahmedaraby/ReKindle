# Rekindle face recognition module

Rekindle's simulated smart glasses use this module to recognise familiar people for someone living with Alzheimer's.
- When a person is recognised, the screen shows a green overlay with their name and relationship.
- In every other case it shows a grey "I'm not sure who this is". The module never guesses a name.
- Everything runs on the device. Camera frames are never stored or uploaded.

The module has two parts:
- a **Python evaluation harness** (`rekindle_face/`, `run_stage*.py`), where the pipeline was designed and the thresholds were locked;
- a **browser app** (`web/`) that runs the same pipeline. A parity test proves it matches Python.

How the model was chosen, calibrated and tested: [ML_WORKFLOW.md](ML_WORKFLOW.md).

## Pipeline

```
camera frame → BlazeFace detection (MediaPipe)
             → if no face: retry on the centre of the frame (catches people farther away)
             → re-detect on a crop around the face (sharper landmarks)
             → 4-point alignment to 112×112
             → quality gate (detector confidence, size, pose)
             → MobileFaceNet embedding (512-d, ONNX)
             → per-person score: mean of the top 2 cosine similarities
             → name only if score ≥ tau (0.28) AND lead over the next person ≥ delta (0.05)
             → 3-of-5 frame vote per tracked face
             → overlay
```

**Enrollment:**
1. A consenting person records a guided 10-second clip.
2. The app keeps 5–8 views, picked by quality and pose, and drops frames that look like someone else.
3. It checks that the kept views are consistent with each other.
4. It checks that the person isn't already enrolled. If they are, the new recording replaces the old one. Two profiles of one person would score the same, fail the margin rule, and leave that person "unknown" for good.
5. It keeps only those embeddings plus one 112×112 thumbnail. Deleting the profile removes both.

## Results

Two caveats apply to all of these:
- **Simulated conditions.** Everything except the live browser test ran on LFW still photos. Motion, masks and sunglasses were added synthetically.
- **Thresholds are per model.** Embeddings and thresholds can't be carried across models.

**Targets:**
- Identification ≥ 90%.
- False matches (a wrong name shown) < 2%.
- Strangers reported as unknown ≥ 95%.
- Time to a name ≤ 2 s.

| Stage | Setup | Result |
|---|---|---|
| 1: single images, test identities | MobileFaceNet + BlazeFace, tau 0.28 | Identification 99.3%, false matches 0.47% (95% CI 0.25–0.80%), unknown 99.5% |
| 1: synthetic occlusion | same | Every condition passes, worst 92.2% identification |
| 2: simulated video, per tracked face | MobileFaceNet + BlazeFace without re-detect, 3-of-5 vote | Identification 94.3–99.2% (sunglasses lowest). False matches 0.3–1.1%; clean is 1.11%, CI up to 1.84%. Unknown ≥ 98.8%. Name shown after a median 0.32 s. |
| 7: browser vs Python | Chrome, WASM | Alignment pixel-identical, embedding cosine ≥ 0.999999, overlay decisions 100% identical on 119 frames |
| 7: browser latency | laptop, and Chrome's 4× / 6× CPU slowdown as a phone proxy | 60 ms per 720p frame on a laptop. 4×: 244–341 ms; 6×: 380–512 ms. About 2 s to a name in the worst case. |
| 8: official LFW pairs (6,000 pairs, 10-fold) | MobileFaceNet + BlazeFace | Accuracy 99.25% ± 0.30, AUC 0.996, 0 missed faces. At tau 0.28: 98.1% of same-person pairs accepted, 0.03% of different-person pairs. R50: 99.50%. Original FaceNet + MTCNN: 97.27%. |
| 8: slices by perceived attribute (LFW attribute labels), at tau 0.28 | MobileFaceNet | Women's same-person pairs rejected 3.3% (95% CI 2.2–5.0) vs men 1.1% (0.8–1.7): a safe failure ("unknown"), but lower availability for women. Too few Black (60) and Asian (135) same-person pairs, and too few different-person pairs per group, to judge false matches by group. |

### Detailed results

**Stage 1: single images, test identities.** MobileFaceNet + BlazeFace with re-detect (`mediapipe_refine`), τ = 0.28, δ = 0.05. The confidence intervals come from bootstrapping over identities. AUC and TAR are measured on pairs drawn from this split, not on the official LFW pairs (for those, see Step 8).

| Metric | Result | 95% CI | Target | Status |
|---|---|---|---|---|
| Identification | 99.34% | 98.91–99.70% | ≥ 90% | Pass |
| False matches (all probes) | 0.47% | 0.25–0.80% | < 2% | Pass |
| Strangers reported unknown | 99.49% | 99.13–99.73% | ≥ 95% | Pass |
| Verification AUC | 0.9941 | — | — | — |
| TAR @ FAR = 1% | 98.76% | — | — | — |
| TAR @ FAR = 0.1% | 98.24% | — | — | — |
| Images with no face detected | 0 / 4,324 | — | — | — |

**Stage 2: simulated video, per tracked face.** Test split: 95 enrolled identities, 3-of-5 vote. This run used plain BlazeFace, before the re-detect step was added. Confidence intervals are bootstrapped over identities. Time to a name is counted in clip time at 10 fps, starting when the face first appears; it is not processing latency (see the Step 7 latency row above).

| Condition | Identification (95% CI) | False matches (95% CI) | Strangers unknown | Named within 2 s | Time to name, median | Time to name, 95th pct |
|---|---|---|---|---|---|---|
| clean | 99.00% (97.20–100%) | 1.11% (0.49–1.84%) | 98.76% | 99.00% | 0.32 s | 0.32 s |
| blur_s2 | 99.00% (97.22–100%) | 0.96% (0.46–1.65%) | 98.92% | 99.00% | 0.32 s | 0.33 s |
| dark_mid | 98.50% (95.98–100%) | 0.70% (0.28–1.27%) | 99.22% | 98.50% | 0.31 s | 0.32 s |
| jpeg_q15 | 99.17% (97.40–100%) | 0.86% (0.36–1.52%) | 99.04% | 99.17% | 0.32 s | 0.32 s |
| lowres_0.3 | 99.17% (97.40–100%) | 0.93% (0.44–1.63%) | 98.96% | 99.17% | 0.32 s | 0.32 s |
| sunglasses | 94.33% (90.61–97.21%) | 0.30% (0.11–0.59%) | 99.67% | 94.33% | 0.32 s | 0.79 s |
| mask | 95.17% (91.82–97.79%) | 0.74% (0.30–1.34%) | 99.18% | 94.50% | 0.32 s | 0.42 s |
| patch_25pct | 94.50% (91.18–97.35%) | 0.67% (0.27–1.17%) | 99.25% | 94.50% | 0.32 s | 0.49 s |
| glasses_cam | 96.33% (93.42–98.78%) | 0.98% (0.45–1.58%) | 98.90% | 96.33% | 0.32 s | 0.33 s |

Occlusion leaves the median time almost unchanged but lengthens the slowest cases (95th percentile up to 0.79 s with sunglasses).

**Step 8: slices of the official LFW pairs**, by perceived attribute (LFW attribute labels), MobileFaceNet + BlazeFace with re-detect, τ = 0.28. The confidence intervals are Wilson intervals. A different-person pair counts only if both photos are in the slice.

| Slice | Same / different pairs | Same-person rejected (95% CI) | Different-person accepted (95% CI) | Note |
|---|---|---|---|---|
| male | 2,031 / 1,649 | 1.13% (0.76–1.69%) | 0.00% (0.00–0.23%) | |
| female | 636 / 173 | 3.30% (2.17–4.99%) | 0.58% (0.10–3.20%) | |
| white | 1,995 / 1,497 | 1.60% (1.14–2.26%) | 0.00% (0.00–0.26%) | |
| black | 60 / 7 | 1.67% (0.29–8.86%) | 0.00% (0.00–35.4%) | small sample |
| asian | 135 / 17 | 1.48% (0.41–5.24%) | 5.88% (1.05–26.98%) | small sample (1 of 17) |
| senior | 328 / 84 | 1.22% (0.48–3.09%) | 0.00% (0.00–4.37%) | |
| youth_child | 382 / 178 | 1.83% (0.89–3.73%) | 0.00% (0.00–2.11%) | |
| eyeglasses | 325 / 70 | 1.54% (0.66–3.55%) | 0.00% (0.00–5.20%) | |

Women's same-person pairs are rejected about 3× as often as men's, and the confidence intervals don't overlap. The failure is the safe kind ("unknown", never a wrong name), but women will be recognised less reliably. LFW has too few different-person pairs per group to say anything about false matches by race. A 0% with an upper bound of 35% is not evidence of no false matches. Step 6 needs a balanced set of participants to answer that.

**Other findings:**
- **Detector choice.** ArcFace R50 is as accurate on clean faces, but at 167 MB it is too large for the browser. The old MTCNN detector missed 14% of faces with sunglasses; BlazeFace misses under 1%.
- **Remaining false matches** come from a few strangers who look like an enrolled person. Stricter voting doesn't remove them.

**Not yet done:**
- real consented clips (Step 6, the go/no-go test; see [STEP6_PROTOCOL.md](STEP6_PROTOCOL.md)), which must also check demographic slices that LFW can't (balanced participants);
- latency on a real phone;
- a licence decision on the model weights.

## Setup

1. Create the environment:

   ```
   python -m venv .venv && . .venv/bin/activate
   pip install -r requirements.txt          # use --only-binary=:all: if mediapipe tries to build from source
   ```

2. Put the models in this folder. They are not committed.

   | Model | Source | File |
   |---|---|---|
   | MobileFaceNet | `buffalo_s.zip` from https://github.com/deepinsight/insightface/releases/tag/v0.7 | `w600k_mbf.onnx` |
   | ArcFace R50 (optional reference) | `buffalo_l.zip`, same release | `w600k_r50.onnx` |
   | BlazeFace | https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite | `blaze_face_short_range.tflite` |

## Running

| What | Command |
|---|---|
| Stage 1 (LFW, locked operating point) | `python run_stage1.py --embedder arcface --arcface-path w600k_mbf.onnx --detector mediapipe_refine --tau 0.28 --delta 0.05` |
| Stress and occlusion | `./run_model_all.sh w600k_mbf.onnx 0.28 0.05` |
| Stage 2 (simulated video) | `python run_stage2.py --threshold threshold_arcface-w600k_mbf_mediapipe.json` |
| Step 6 data collection and evaluation | `python capture_clips.py ...`, then `python run_stage3.py --threshold threshold_arcface-w600k_mbf_mediapipe_refine.json` |
| Browser app | see [web/README.md](web/README.md) |
| Step 8: official LFW pairs and slices | download `lfw_attributes.txt` from https://www.cs.columbia.edu/CAVE/databases/pubfig/download/lfw_attributes.txt, then `./run_lfw_pairs_all.sh` |
| Tests | `python -m pytest -q tests/` · `node --test web/tests/*.mjs` · `python -m pytest -q web/tests/test_web.py` (after `python web/tools/make_fixtures.py`) |

Machine notes:
- Loading LFW takes about 10 GB of RAM, so run the stage scripts one at a time.
- If ROS is installed, clear `PYTHONPATH`. Its Python packages otherwise shadow the virtual environment's.

## Privacy and data rules

- Camera frames, crops and the faces of unregistered people are never logged or stored.
- Profiles hold only embeddings, a thumbnail, the model version and the consent time.
- With the Rekindle backend (`../RUN_ALL.md`), a relative records on their own phone from a link and the profile (embeddings + thumbnail, never video or frames) is stored on the Rekindle server; the patient's device downloads it. Served alone (`web/serve.py`), profiles stay on the device.
- Real participant data lives only in `real_data/`. That folder is git-ignored, consent-gated in code and deleted when a participant withdraws.
- Embeddings are biometric data and are tied to one model. Profiles made with another model are flagged for re-recording, never matched.
- Licences: the InsightFace weights are **non-commercial research only**. MediaPipe is Apache-2.0 and onnxruntime is MIT. LFW is used for research evaluation only.
