// BlazeFace (MediaPipe Tasks, short range) with the crop-and-redetect refinement of
// rekindle_face/detect.py (MediaPipeDetector(refine=True)). Input is an ImageData-like
// {data: RGBA, width, height}; the frame never leaves this function except as numbers.

import { FaceDetector, FilesetResolver } from "../vendor/mediapipe/vision_bundle.mjs";

const ROOT = new URL("../", import.meta.url);

export class BlazeFace {
  // delegate CPU: matches the Python reference exactly (parity test). The GPU delegate was 5-8x
  // slower in headless Chrome and moved landmarks by up to 10 px: do not switch without re-running parity.
  static async create({ delegate = "CPU", refine = true, refineScale = 2.5, minConfidence = 0.5,
                        centerFallback = [1.0, 0.5] } = {}) {
    const fileset = await FilesetResolver.forVisionTasks(new URL("vendor/mediapipe/wasm", ROOT).href);
    const det = await FaceDetector.createFromOptions(fileset, {
      baseOptions: { modelAssetPath: new URL("models/blaze_face_short_range.tflite", ROOT).href, delegate },
      runningMode: "IMAGE",
      minDetectionConfidence: minConfidence,
    });
    return new BlazeFace(det, refine, refineScale, centerFallback);
  }

  constructor(det, refine, refineScale, centerFallback) {
    Object.assign(this, { det, refine, refineScale, centerFallback });
  }

  /** -> {box: [x0,y0,x1,y1], landmarks: [[x,y] x4], score} | null (largest face). */
  detect(img) {
    const { width: w, height: h } = img;
    let d = this.detectOnce(img);
    if (!d) {
      // No face in the whole frame: retry on centred squares (a small face is ~2x larger there).
      for (const frac of this.centerFallback) {
        const side = Math.floor(Math.min(h, w) * frac);
        if ((side === h && side === w) || side < 240) continue;
        const x0 = Math.floor((w - side) / 2), y0 = Math.floor((h - side) / 2);
        const c = this.detectOnce(cropPadded(img, x0, y0, side));
        if (c) { d = shift(c, x0, y0); break; }
      }
    }
    if (!d || !this.refine) return d;
    const side = Math.round(Math.max(d.box[2] - d.box[0], d.box[3] - d.box[1]) * this.refineScale);
    if (side >= 0.9 * Math.min(h, w)) return d;         // face already large in the frame
    const cx = (d.box[0] + d.box[2]) / 2, cy = (d.box[1] + d.box[3]) / 2;
    const x0 = Math.round(cx - side / 2), y0 = Math.round(cy - side / 2);
    const crop = cropPadded(img, x0, y0, side);
    const d2 = this.detectOnce(crop);
    return d2 ? shift(d2, x0, y0) : d;
  }

  /** Every face (multi-person page) -> [{box, landmarks, score}], largest first, at most maxFaces.
   *  Same steps as detect() per face: full frame, centre fallback if nothing is found, then a
   *  re-detect on a crop around each face. In the crop the face nearest the centre is kept (not the
   *  largest), so a neighbour's face in the same crop can't replace it. detect() is unchanged. */
  detectAll(img, maxFaces = 4) {
    const { width: w, height: h } = img;
    let found = this.detectOnceAll(img);
    if (!found.length) {
      for (const frac of this.centerFallback) {
        const side = Math.floor(Math.min(h, w) * frac);
        if ((side === h && side === w) || side < 240) continue;
        const x0 = Math.floor((w - side) / 2), y0 = Math.floor((h - side) / 2);
        found = this.detectOnceAll(cropPadded(img, x0, y0, side)).map((c) => shift(c, x0, y0));
        if (found.length) break;
      }
    }
    found.sort((a, b) => boxArea(b.box) - boxArea(a.box));
    found = found.slice(0, maxFaces);
    if (this.refine) found = found.map((d) => this.refineOne(img, d));
    const kept = [];
    for (const d of found.sort((a, b) => b.score - a.score))
      if (!kept.some((k) => iouBox(k.box, d.box) > 0.5)) kept.push(d);
    return kept.sort((a, b) => boxArea(b.box) - boxArea(a.box));
  }

  refineOne(img, d) {
    const { width: w, height: h } = img;
    const side = Math.round(Math.max(d.box[2] - d.box[0], d.box[3] - d.box[1]) * this.refineScale);
    if (side >= 0.9 * Math.min(h, w)) return d;
    const cx = (d.box[0] + d.box[2]) / 2, cy = (d.box[1] + d.box[3]) / 2;
    const x0 = Math.round(cx - side / 2), y0 = Math.round(cy - side / 2);
    let best = null, bestDist = Infinity;
    for (const c of this.detectOnceAll(cropPadded(img, x0, y0, side))) {
      const dist = Math.hypot((c.box[0] + c.box[2]) / 2 - side / 2, (c.box[1] + c.box[3]) / 2 - side / 2);
      if (dist < bestDist) { best = c; bestDist = dist; }
    }
    if (!best) return d;
    const r = shift(best, x0, y0);
    return iouBox(r.box, d.box) >= 0.3 ? r : d;          // must still be the same face
  }

  /** All detections in one pass, in pixel coordinates. */
  detectOnceAll(img) {
    const res = this.det.detect(toImageData(img));
    return (res.detections || []).map((d) => toFace(d, img.width, img.height));
  }

  detectOnce(img) {
    const res = this.det.detect(toImageData(img));
    if (!res.detections || !res.detections.length) return null;
    let d = res.detections[0];
    const area = (x) => x.boundingBox.width * x.boundingBox.height;
    for (const x of res.detections) if (area(x) > area(d)) d = x;
    const { width: w, height: h } = img;
    const kp = d.keypoints.slice(0, 4).map((k) => [k.x * w, k.y * h]);   // eyeA, eyeB, nose, mouth
    if (kp[0][0] > kp[1][0]) [kp[0], kp[1]] = [kp[1], kp[0]];
    const b = d.boundingBox;
    return { box: [b.originX, b.originY, b.originX + b.width, b.originY + b.height], landmarks: kp,
             score: d.categories[0].score };
  }

  close() { this.det.close(); }
}

function toFace(d, w, h) {
  const kp = d.keypoints.slice(0, 4).map((k) => [k.x * w, k.y * h]);
  if (kp[0][0] > kp[1][0]) [kp[0], kp[1]] = [kp[1], kp[0]];
  const b = d.boundingBox;
  return { box: [b.originX, b.originY, b.originX + b.width, b.originY + b.height], landmarks: kp,
           score: d.categories[0].score };
}

const boxArea = (b) => Math.max(0, b[2] - b[0]) * Math.max(0, b[3] - b[1]);

function iouBox(a, b) {
  const inter = boxArea([Math.max(a[0], b[0]), Math.max(a[1], b[1]), Math.min(a[2], b[2]), Math.min(a[3], b[3])]);
  const union = boxArea(a) + boxArea(b) - inter;
  return union > 0 ? inter / union : 0;
}

function shift(d, x0, y0) {
  return { box: [d.box[0] + x0, d.box[1] + y0, d.box[2] + x0, d.box[3] + y0],
           landmarks: d.landmarks.map(([x, y]) => [x + x0, y + y0]), score: d.score };
}

function toImageData(img) {
  return img instanceof ImageData ? img : new ImageData(new Uint8ClampedArray(img.data.buffer, img.data.byteOffset,
    img.data.byteLength), img.width, img.height);
}

/** Square side x side crop at (x0, y0), zero (black) where it leaves the frame. Exact pixel copy. */
export function cropPadded(img, x0, y0, side) {
  const out = new Uint8ClampedArray(side * side * 4);
  for (let i = 3; i < out.length; i += 4) out[i] = 255;   // opaque black
  const sx0 = Math.max(x0, 0), sy0 = Math.max(y0, 0);
  const sx1 = Math.min(x0 + side, img.width), sy1 = Math.min(y0 + side, img.height);
  for (let y = sy0; y < sy1; y++) {
    const src = (y * img.width + sx0) * 4;
    out.set(img.data.subarray(src, src + (sx1 - sx0) * 4), ((y - y0) * side + (sx0 - x0)) * 4);
  }
  return new ImageData(out, side, side);
}

// MediaPipe's face detector uploads every frame through WebGL, even with the CPU delegate.
// Without WebGL it fails later with "reading 'activeTexture'", so every page checks up front.
export function hasWebGL() {
  try {
    const c = typeof OffscreenCanvas !== "undefined" ? new OffscreenCanvas(1, 1) : document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch { return false; }
}

export const WEBGL_HELP = "this browser has WebGL turned off, and the face detector needs it. " +
  "Firefox: open about:config, set webgl.force-enabled to true, and restart (about:support → Graphics shows the WebGL status). " +
  "Chrome: Settings → System → turn on \"Use graphics acceleration when available\" and relaunch; " +
  "if chrome://gpu still shows WebGL as unavailable, start Chrome with --ignore-gpu-blocklist.";
