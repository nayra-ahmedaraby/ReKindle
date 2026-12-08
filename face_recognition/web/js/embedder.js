// MobileFaceNet (w600k_mbf.onnx) on onnxruntime-web, WASM backend. Preprocessing as in
// rekindle_face/embed.py: aligned 112x112 RGB, (x - 127.5) / 127.5, NCHW, then L2-normalised.

import * as ort from "../vendor/ort/ort.wasm.min.mjs";
import { l2normalize } from "./matcher.js";

const ROOT = new URL("../", import.meta.url);
ort.env.wasm.wasmPaths = new URL("vendor/ort/", ROOT).href;

export class Embedder {
  static async create({ model = "models/w600k_mbf.onnx", threads } = {}) {
    // Multi-threaded WASM needs cross-origin isolation (serve.py sends COOP/COEP).
    ort.env.wasm.numThreads = threads ?? (self.crossOriginIsolated ? Math.min(4, navigator.hardwareConcurrency || 1) : 1);
    const session = await ort.InferenceSession.create(new URL(model, ROOT).href,
      { executionProviders: ["wasm"], graphOptimizationLevel: "all" });
    return new Embedder(session, model);
  }

  constructor(session, model) {
    this.session = session;
    this.inputName = session.inputNames[0];
    this.outputName = session.outputNames[0];
    this.modelVersion = "arcface-" + model.split("/").pop().replace(/\.onnx$/, "");
    this.threads = ort.env.wasm.numThreads;
  }

  /** crop: RGB Uint8Array 112*112*3 -> L2-normalised Float32Array(512). */
  async embed(crop) {
    const n = 112 * 112, x = new Float32Array(3 * n);
    for (let i = 0; i < n; i++) {
      x[i] = (crop[i * 3] - 127.5) / 127.5;
      x[n + i] = (crop[i * 3 + 1] - 127.5) / 127.5;
      x[2 * n + i] = (crop[i * 3 + 2] - 127.5) / 127.5;
    }
    const out = await this.session.run({ [this.inputName]: new ort.Tensor("float32", x, [1, 3, 112, 112]) });
    return l2normalize(out[this.outputName].data);
  }
}
