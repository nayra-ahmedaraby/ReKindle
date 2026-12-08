// One camera frame -> observation (no pixels). Port of FrameProcessor in rekindle_face/stream.py.

import { alignFace } from "./align.js";
import * as Q from "./quality.js";

export class FrameProcessor {
  /** gate: frames failing it are not embedded (saves time) unless embedRejected. */
  constructor(detector, embedder, gate = Q.LIVE_GATE, { embedRejected = false, keepCrop = false } = {}) {
    Object.assign(this, { detector, embedder, gate, embedRejected, keepCrop });
  }

  /** img: ImageData (RGBA). Returns {t, box, quality, emb, ms, crop?}. The frame is not kept. */
  async process(img, t = 0) {
    const t0 = performance.now();
    const det = this.detector.detect(img);
    const t1 = performance.now();
    if (!det) return { t, box: null, quality: null, emb: null, ms: { detect: t1 - t0, align: 0, embed: 0, total: t1 - t0 } };
    const crop = alignFace(img.data, img.width, img.height, det.landmarks, 112);
    const quality = Q.assess(crop, det.box, det.landmarks, det.score);
    const t2 = performance.now();
    let emb = null;
    if (this.embedRejected || Q.check(quality, this.gate).length === 0) emb = await this.embedder.embed(crop);
    const t3 = performance.now();
    return {
      t, box: det.box, landmarks: det.landmarks, quality, emb,
      ms: { detect: t1 - t0, align: t2 - t1, embed: t3 - t2, total: t3 - t0 },
      crop: this.keepCrop ? crop : null,
    };
  }
}
