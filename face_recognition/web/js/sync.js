// Managed mode: the gallery on this device is a copy of the list the caregiver keeps on the
// Rekindle backend. Relatives record their own face on their own phone (enroll.html); this
// device only DOWNLOADS the resulting profiles. Nothing about the camera is ever sent: the
// only request made here is GET face-api/profiles on the page's own server.
//
// Served without the backend (python web/serve.py) that address answers 404: the page then
// stays standalone and makes no further request.

import * as G from "./gallery.js";

const URL_PROFILES = new URL("../../face-api/profiles", import.meta.url);
const POLL_MS = 60_000;
const K_MANAGED = "rekindle.managed", K_VERSION = "rekindle.version", K_KEY = "rekindle.deviceKey";

export function b64ToBytes(text) {
  const bin = atob(text), out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export function bytesToB64(bytes) {
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}

/** A profile as the server sends it -> the shape gallery.js stores. */
export function fromServer(p, modelVersion) {
  const flat = new Float32Array(b64ToBytes(p.embeddings).buffer);
  return {
    id: p.id, name: p.name, relationship: p.relationship, line: p.line || null, modelVersion, consentAt: p.consent_at,
    thumbnail: b64ToBytes(p.thumbnail),
    embeddings: Array.from({ length: p.count }, (_, i) => flat.slice(i * p.dim, (i + 1) * p.dim)),
  };
}

/** The device key arrives once in the address (#key=...), is kept on the device and removed from the address. */
function deviceKey() {
  const m = /^#key=(.+)$/.exec(location.hash);
  if (m) {
    localStorage.setItem(K_KEY, decodeURIComponent(m[1]));
    history.replaceState(null, "", location.pathname + location.search);
  }
  return localStorage.getItem(K_KEY);
}

/** "standalone" | "offline" | "denied" | "same" | "updated" */
async function pull(modelVersion) {
  const key = deviceKey();
  let res;
  try {
    res = await fetch(URL_PROFILES, { headers: key ? { "X-Device-Key": key } : {}, cache: "no-store" });
  } catch { return "offline"; }
  if (res.status === 404 || res.status === 405) return "standalone";
  if (res.status === 401 || res.status === 503) return "denied";
  if (!res.ok) return "offline";
  const data = await res.json();
  if (data.model_version !== modelVersion) return "offline";        // server and page disagree: keep what we have
  if (data.version === localStorage.getItem(K_VERSION)) return "same";
  await G.replaceAll(data.profiles.map((p) => fromServer(p, modelVersion)));
  localStorage.setItem(K_VERSION, data.version);
  return "updated";
}

/** First sync, then a quiet check every minute. Returns true in managed mode. */
export async function start(modelVersion, onChange) {
  const first = await pull(modelVersion);
  if (first === "standalone") { localStorage.removeItem(K_MANAGED); return false; }
  // The server is unreachable right now: stay managed only if this device was managed before
  if ((first === "offline" || first === "denied") && !localStorage.getItem(K_MANAGED)) return first === "denied";
  if (first !== "denied") localStorage.setItem(K_MANAGED, "1");
  const again = async () => {
    if (document.hidden) return;
    if ((await pull(modelVersion)) === "updated") await onChange();
  };
  setInterval(again, POLL_MS);
  document.addEventListener("visibilitychange", again);
  return true;
}
