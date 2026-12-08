# Rekindle face recognition: browser version (Step 7)

The same pipeline as the Python harness, running entirely in the browser:
1. MediaPipe BlazeFace detection, with the centre-square fallback and the re-detect refinement.
2. 4-point alignment to 112×112.
3. MobileFaceNet (`w600k_mbf.onnx`) on onnxruntime-web (WASM).
4. The locked matching rule (tau 0.28, delta 0.05, top-2), with a 3-of-5 vote.

`js/locked.js` is generated from the Python threshold file. Nothing is tuned in the browser.

## Run

```
cd web
npm install                       # once: onnxruntime-web + @mediapipe/tasks-vision
node tools/vendor.mjs             # copies runtime files + models into web/, writes js/locked.js
python serve.py                   # http://localhost:8000
```

- Open http://localhost:8000. The camera works on localhost without HTTPS.
- To use a phone on the same Wi-Fi, run `python serve.py --https --host 0.0.0.0`. Then open `https://<computer's LAN IP>:8000` on the phone and accept the self-signed certificate.
- To measure latency on the device itself, open `bench.html`. It needs no camera.

## Tests

Run these from the project root, inside `.venv`:

| Command | What it checks |
|---|---|
| `node --test web/tests/` | The JS decision logic, pose, matcher and enrollment selection against Python. Fed Python's own observations, the results must be identical. |
| `python -m pytest -q web/tests/test_web.py` | Headless Chrome. **Parity:** embedder cosine ≥ 0.99, identical alignment, identical overlay decisions on two clips. **Privacy, end to end:** a fake camera enrolls a person, recognises them, shows a stranger and deletes the person. Every network request and storage area is checked. |
| `python web/tools/run_bench.py` | Latency at 1×, 4× and 6× CPU slowdown, as a phone proxy. |
| `python web/tools/make_fixtures.py` | Rebuilds the Python reference fixtures (LFW). Run it after any change to the Python pipeline. |

## Privacy design

- **Camera frames:**
  - Frames are read into one reused canvas and processed in memory.
  - The canvas is overwritten by the next frame and cleared when the camera stops.
  - The camera also stops when the tab is hidden.
- **What is stored:** only profiles that a consenting person creates. Each profile lives in IndexedDB on the device and holds the selected embeddings (5–8 × 512 floats), the model version, the consent time and one 112×112 thumbnail.
  - Deleting a profile removes all of it.
  - Profiles made with a different model are flagged for re-recording, never matched.
- **Server headers:**
  - `serve.py` sends a Content-Security-Policy that allows loading and connecting **only** to the page's own origin.
  - All libraries and models are served locally; there's no CDN and no analytics.
  - The end-to-end test confirms that no request leaves the origin, that none happen at all after start-up, and that a `fetch` to another site is blocked.

## Licences

The InsightFace model weights (`w600k_mbf.onnx`) are licensed for **non-commercial research only**. That covers this prototype, but shipping it needs a licence decision. MediaPipe and onnxruntime-web are Apache-2.0 and MIT.
