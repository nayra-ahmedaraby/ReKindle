# Step 6: real-clip test protocol

This is the go/no-go test on real people. Everything before it used LFW photos with synthetic motion and occluders.

**The rule:** thresholds stay locked (MobileFaceNet tau 0.28, delta 0.05, 3-of-5 vote). Nothing is tuned on these clips. If you change anything, record a new set of clips to test the change.

## 1. Who to record

| | Minimum | Better |
|---|---|---|
| `enroll` participants: enrolled, and also tested as strangers by rotation | 8 | 12+ |
| `stranger` participants: never enrolled | 4 | 8+ |

- Mix ages, skin tones and glasses wearers. Include at least one pair who look alike, such as siblings.
- Participants must be adults who consent for themselves.
- With fewer than about 20 people, the confidence intervals stay wide. The evaluator prints the bounds.

## 2. Consent before any recording

1. Each participant signs a consent form. It should say:
   - what is recorded;
   - that the clips are used only to test the recognizer;
   - that the clips stay on this machine;
   - that they can withdraw at any time, and their clips and derived data are then deleted.
2. Register them, using a code instead of their real name as the id:

   ```
   python capture_clips.py consent --person p01 --name "Sara" --relationship daughter --role enroll --form-ref F-001
   ```

The tools refuse to record, import or evaluate anyone who isn't in the register.

## 3. Clips per participant

The recorder shows prompts on screen and gives a 3-second countdown that isn't recorded. Each clip is 8 s unless noted.

| Condition | What the person does | Command |
|---|---|---|
| enroll (`enroll` role only) | Guided, 11 s: straight, left, right, up, down, centre | `python capture_clips.py record --person p01 --condition enroll` |
| clean ×2 | Look toward the camera naturally | `... --condition clean` |
| sunglasses | Wear sunglasses | `... --condition sunglasses` |
| mask | Mask over nose and mouth | `... --condition mask` |
| headturn | Talk and turn the head naturally | `... --condition headturn` |
| walkin | Start out of frame, walk in, stop 1–2 m away | `... --condition walkin` |
| *optional:* glasses, cap, lowlight, backlight, far | See `capture_clips.py record --help` | |

Recording tips:
- Record the enroll clip and the probe clips at **different times or in different rooms**, so the test isn't just the same frames again.
- Put the camera at eye height, about 1–2 m away. That is roughly what the glasses would see.
- Phone clips work too, and are closer to a head-worn view:

  ```
  python capture_clips.py import --person p01 --condition walkin clip.mp4
  ```
- Only one person should be in each clip. Clips with two people come later.

To check progress, run `python capture_clips.py status`.

## 4. Running the evaluation

```
python run_stage3.py --threshold threshold_arcface-w600k_mbf_mediapipe_refine.json
python run_stage3.py --threshold ... --pad-gallery 10
```

`--pad-gallery 10` also enrolls 10 LFW identities, so strangers face a realistically sized gallery.

How the evaluation works:
- Each participant is held out once (leave-one-out). In that rotation they count as a stranger; in the others they count as enrolled.
- Each clip counts as one encounter. A clip is **correct** if the right name is shown and no wrong name ever is. It is **wrong** if any wrong name is ever shown. Otherwise it is **unknown**.

The evaluator reports:
- results per condition, with confidence intervals by person;
- time until the name appears;
- latency per frame;
- which quality-gate checks the real frames fail. This shows whether the pose limits need recalibrating; LFW couldn't test them.
- the people a stranger was mistaken for.

Results go to `real_data/results/` and identify people only by id.

## 5. Pass criteria (per clip, every condition)

| Measure | Target |
|---|---|
| Enrolled people named correctly | ≥ 90% |
| Wrong name ever shown (false match) | < 2% |
| Strangers left as "unknown" | ≥ 95% |
| Time until the name appears | ≤ 2 s |

## 6. Data handling

- All data stays in `real_data/`: clips, the consent register, cached embeddings and results. Keep that folder out of git, cloud sync and backups.
- The caches hold embeddings and quality numbers, not pixels. Embeddings are still biometric data.
- If someone withdraws, run:

  ```
  python capture_clips.py withdraw --person p01
  ```

  This deletes their clips and cached embeddings. Their register row stays, marked withdrawn, as the record that the data was deleted.
- When the study ends, delete `real_data/` completely.
