# ML workflow: Rekindle face recognition

This file explains how the face-recognition model was chosen, calibrated, tested and shipped to the browser. Results are in [README.md](README.md). The real-data protocol is in [STEP6_PROTOCOL.md](STEP6_PROTOCOL.md).

**No model is trained.** The module uses a pretrained face-embedding network (ArcFace MobileFaceNet, `w600k_mbf`) without changing it. The ML work is:
- choosing the detector and the model;
- calibrating one decision threshold;
- testing, under strict rules, that the system meets its targets.

Recognising a new person means storing a few embeddings of them. Nothing is retrained.

## 1. Overview

```mermaid
flowchart LR
    A[Pick candidates<br/>detectors + embedders] --> B[Stage 1<br/>LFW stills<br/>calibrate τ, δ on VAL]
    B -->|lock τ, δ| C[Stress + occlusion<br/>synthetic conditions]
    C --> D[Stage 2<br/>simulated video<br/>tracker + vote]
    D --> E[Step 7<br/>browser port<br/>parity, privacy, latency]
    E --> F[Step 8<br/>official LFW pairs<br/>demographic slices]
    F --> G[Step 6<br/>real consented clips<br/>go / no-go]
    B -. model / detector change .-> A
```

The test set is used only to report results, never to make a choice. Every threshold, gate and voting rule was chosen on validation identities. If the model or detector changes, Stage 1 is rerun, because thresholds don't carry across models.

## 2. Inference pipeline (what runs on the device)

```mermaid
flowchart LR
    F[Camera frame<br/>10 fps] --> D[BlazeFace detector<br/>+ re-detect on 2.5× crop<br/>+ centre-crop fallback]
    D --> Q{Quality gate<br/>det ≥ 0.7, face ≥ 40 px,<br/>yaw/pitch/roll limits}
    Q -->|fail| X[skip frame]
    Q -->|pass| A[4-point similarity<br/>alignment → 112×112]
    A --> E[MobileFaceNet<br/>512-d L2-normalised<br/>embedding]
    E --> M[Match vs gallery<br/>cosine, top-2 mean per person]
    M --> R{best ≥ τ = 0.28<br/>and margin ≥ δ = 0.05?}
    R -->|no| U[unknown]
    R -->|yes| V[candidate name]
    U --> T[Track + 3-of-5 vote]
    V --> T
    T --> O[Show name<br/>or “I'm not sure who this is”]
```

- **Open-set by default.** "Unknown" is the default answer. A name is shown only when the score clears the threshold, beats the next person by the margin, and wins 3 of the last 5 frames for the same tracked face.
- **Enrollment.** About 10 s of guided video. Frames go through a stricter quality gate. Outlier frames far from the person's medoid are dropped. The best frame per head-pose bin is kept. Farthest-point sampling then keeps 5–8 templates. Only these embeddings and one thumbnail are stored, together with `modelVersion`.

## 3. Data

| Data | Used for | Notes |
|---|---|---|
| LFW (people with ≥ 10 photos: 158 identities, 4,324 images) | Stages 1, 2, stress, occlusion | Split **by identity**: 40% validation (63 people), 60% test (95 people). No person appears in both. |
| Synthetic conditions on LFW (blur, dark, JPEG, low resolution, sunglasses, mask, 25% patch, camera through glasses) | Stress, occlusion, Stage 2 | The sunglasses and mask variants used in enrollment differ from the "_b" variants used in testing, which checks for over-fitting to one occluder. |
| Synthetic video (one still turned into a hand-held clip: drift, rotation, zoom, flicker, noise, blur) | Stage 2 | A proxy only: the head never turns and frames are more alike than real footage. |
| Official LFW `pairs.txt` (6,000 pairs, 10 folds) + LFW attribute labels | Step 8 | Comparable to published numbers. Attribute labels are perceived, not self-reported. |
| Real consented clips | Step 6 | Not collected yet. Consent register, withdrawal deletes everything, never committed. |

## 4. Model selection

| Candidate | Outcome |
|---|---|
| FaceNet (VGGFace2) + MTCNN | Baseline. 97.27% on LFW pairs, and MTCNN missed 14% of faces wearing sunglasses. Dropped. |
| ArcFace R50 + BlazeFace | Most accurate (99.50%), but 167 MB is too large for the browser. Kept as a reference. |
| **ArcFace MobileFaceNet + BlazeFace (re-detect)** | **Shipped.** 99.25% on LFW pairs, 13 MB, runs in the browser. |

BlazeFace was chosen because it runs in the browser (MediaPipe) and misses under 1% of faces wearing sunglasses. The re-detect step and the centre-crop fallback were added because the short-range model missed small faces in 720p frames.

## 5. Calibration (Stage 1)

```mermaid
flowchart TB
    S[VAL identities] --> T[200 random trials:<br/>enroll K = 3–15 people,<br/>5 photos each;<br/>everyone else is a stranger]
    T --> P[Score every probe:<br/>best score s1, margin to 2nd]
    P --> W[Sweep τ 0.05–0.94 × δ ∈ 0, .02, .05, .08, .12]
    W --> K[Keep points that meet the targets with slack:<br/>ident ≥ 92%, false match ≤ 1%, unknown ≥ 97%]
    K --> L[Within 0.5 pt of best identification,<br/>take the lowest false-match rate]
    L --> J[Lock τ, δ in threshold_*.json]
    J --> X[Run once on TEST identities<br/>report with identity-bootstrap CIs]
```

- **Metrics:**
  - identification: an enrolled person gets their own name;
  - false match: any wrong name shown, whether the person is a stranger or enrolled;
  - unknown rate: strangers reported as unknown.
- **The slack** makes the chosen point sit inside the targets (≥ 90%, < 2%, ≥ 95%), not on their edge.
- **The 0.5-point tolerance** avoids picking the edge of a flat plateau, where false matches are highest.
- **Locked values:**
  - MobileFaceNet: τ = 0.28, δ = 0.05.
  - R50: τ = 0.30, δ = 0.05.

## 6. Evaluation ladder

| Step | Question | Method | Pass rule |
|---|---|---|---|
| Stage 1 | Does the threshold hold on unseen people? | Test identities, same trial design as validation | All 3 targets, judged on the 95% CI, not only the point estimate |
| Stress | Does it hold under bad images? | 8 synthetic degradations applied to probes | Targets per condition |
| Occlusion | Do sunglasses and masks work? | Enroll with clean photos, with or without synthetic-occluder templates; test on unseen occluder styles | Targets per condition with **one** global threshold (the device can't tell when a face is occluded) |
| Stage 2 | Does it hold in video? | Synthetic clips, tracker + vote rules compared on VAL, applied to TEST | Per-track targets + name shown within 2 s |
| Step 7 | Is the browser the same model? | Same fixtures through Python and Chrome | Embedding cosine ≥ 0.99 (got ≥ 0.999999), identical decisions; no network traffic or storage beyond the gallery |
| Step 7 | Is it fast enough? | Chrome at 1×, 4× and 6× CPU slowdown, as a stand-in for a mid-range phone | ≤ 2 s to a name |
| Step 8 | Is it comparable to published work, and fair? | Official 10-fold LFW pairs; slices by gender, race, age and eyeglasses with Wilson CIs | Reported; gaps go into the Step 6 recruitment plan |
| Step 6 | Does it work on real people? | Consented clips; leave-one-out (each enrolled person also acts as a stranger); CIs by person | **Go / no-go** |

## 7. Data handling and responsibility

- Embeddings are biometric data. Faces of people who aren't enrolled are never stored or logged: no frames, crops or embeddings. Caches hold numbers from public LFW only.
- Each profile stores `modelVersion`. Embeddings from one model can't be compared with another's, so changing the model means re-enrolling everyone.
- Every participant has a consent record. Withdrawing deletes that person's clips and caches. Real data never goes into git.
- When unsure, the system says "unknown" rather than risk a wrong name. A known gap: women are rejected about 3× as often as men on LFW. Step 6 needs a balanced set of participants.
- The InsightFace weights are licensed for non-commercial research only. A licence decision is needed before any product use.

## 8. Reproducing it

Commands are in the README's **Running** table. In order: Stage 1 with the locked τ and δ, then stress and occlusion (`run_model_all.sh`), then Stage 2, then the web parity and privacy tests, then `run_lfw_pairs_all.sh`. Every run reads the locked `threshold_*.json`, so nothing is re-tuned along the way.
