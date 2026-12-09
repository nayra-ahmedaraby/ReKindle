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
