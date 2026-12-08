// Landmark alignment to the ArcFace 112x112 template. Port of rekindle_face/align.py.
// The warp reproduces PIL's Image.transform(AFFINE, BILINEAR) sample-for-sample (pixel-centre
// convention, edge clamping, black outside the frame) so browser crops match the Python crops
// the thresholds were locked on. Canvas drawImage is NOT used: its smoothing is browser-specific.

export const ARCFACE_5PT = [[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
                            [41.5493, 92.3655], [70.7299, 92.2041]];
export const ARCFACE_4PT = [ARCFACE_5PT[0], ARCFACE_5PT[1], ARCFACE_5PT[2],
                            [(ARCFACE_5PT[3][0] + ARCFACE_5PT[4][0]) / 2, (ARCFACE_5PT[3][1] + ARCFACE_5PT[4][1]) / 2]];

export function templateFor(n, size = 112) {
  const base = n === 5 ? ARCFACE_5PT : n === 4 ? ARCFACE_4PT : null;
  if (!base) throw new Error(`need 4 or 5 landmarks, got ${n}`);
  return base.map(([x, y]) => [x * size / 112, y * size / 112]);
}

/** Least-squares similarity (rotation + uniform scale + shift), no reflection: the closed form
 *  of Umeyama's solution in 2-D. Returns M (2x3) with dst ~= M [src; 1]. */
export function estimateSimilarity(src, dst) {
  const n = src.length;
  let msx = 0, msy = 0, mdx = 0, mdy = 0;
  for (let i = 0; i < n; i++) { msx += src[i][0]; msy += src[i][1]; mdx += dst[i][0]; mdy += dst[i][1]; }
  msx /= n; msy /= n; mdx /= n; mdy /= n;
  let num_a = 0, num_b = 0, den = 0;
  for (let i = 0; i < n; i++) {
    const sx = src[i][0] - msx, sy = src[i][1] - msy, dx = dst[i][0] - mdx, dy = dst[i][1] - mdy;
    num_a += sx * dx + sy * dy;
    num_b += sx * dy - sy * dx;
    den += sx * sx + sy * sy;
  }
  const a = num_a / den, b = num_b / den;
  return [[a, -b, mdx - (a * msx - b * msy)],
          [b, a, mdy - (b * msx + a * msy)]];
}

/** rgba: Uint8ClampedArray/Uint8Array (width*height*4, e.g. ImageData.data). Returns RGB
 *  Uint8Array (size*size*3) of the image warped by forward map M (src -> dst). */
export function warp(rgba, width, height, M, size) {
  const [[a, b, c], [d, e, f]] = M;
  const det = a * e - b * d;
  const i00 = e / det, i01 = -b / det, i10 = -d / det, i11 = a / det;   // inverse of the 2x2 part
  const t0 = -(i00 * c + i01 * f), t1 = -(i10 * c + i11 * f);
  const out = new Uint8Array(size * size * 3);
  const xmax = width - 1;
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      let xin = i00 * (x + 0.5) + i01 * (y + 0.5) + t0;
      let yin = i10 * (x + 0.5) + i11 * (y + 0.5) + t1;
      const o = (y * size + x) * 3;
      if (xin < 0 || xin >= width || yin < 0 || yin >= height) continue;   // PIL leaves 0
      xin -= 0.5; yin -= 0.5;
      const xf = Math.floor(xin), yf = Math.floor(yin);
      const dx = xin - xf, dy = yin - yf;
      const x0 = Math.min(Math.max(xf, 0), xmax), x1 = Math.min(Math.max(xf + 1, 0), xmax);
      const r0 = Math.min(Math.max(yf, 0), height - 1) * width;
      const hasY1 = yf + 1 >= 0 && yf + 1 < height;
      const r1 = hasY1 ? (yf + 1) * width : r0;
      for (let ch = 0; ch < 3; ch++) {
        const p00 = rgba[(r0 + x0) * 4 + ch], p01 = rgba[(r0 + x1) * 4 + ch];
        const v1 = p00 + (p01 - p00) * dx;
        let v2 = v1;
        if (hasY1) {
          const p10 = rgba[(r1 + x0) * 4 + ch], p11 = rgba[(r1 + x1) * 4 + ch];
          v2 = p10 + (p11 - p10) * dx;
        }
        out[o + ch] = PIL_ROUND(v1 + (v2 - v1) * dy);
      }
    }
  }
  return out;
}

// PIL's 8-bit bilinear filter converts the double result to UINT8; set by the parity test.
let PIL_ROUND = (v) => Math.min(255, Math.max(0, Math.floor(v)));
export function _setRounding(fn) { PIL_ROUND = fn; }

export function alignFace(rgba, width, height, landmarks, size = 112) {
  const M = estimateSimilarity(landmarks, templateFor(landmarks.length, size));
  return warp(rgba, width, height, M, size);
}
