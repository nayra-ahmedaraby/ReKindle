// On-device gallery in IndexedDB. A profile holds ONLY: id, name, relationship, the selected
// embeddings, the model version they were made with, the consent time, and one 112x112
// thumbnail of the (consenting) person. No video, no frames, nothing about other faces.

const DB = "rekindle", STORE = "profiles", VERSION = 1;

function open() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB, VERSION);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE, { keyPath: "id" });
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function tx(mode, fn) {
  const db = await open();
  try {
    return await new Promise((resolve, reject) => {
      const t = db.transaction(STORE, mode);
      const out = fn(t.objectStore(STORE));
      t.oncomplete = () => resolve(out?.result ?? out);
      t.onerror = () => reject(t.error);
    });
  } finally { db.close(); }
}

export async function saveProfile({ id, name, relationship, embeddings, modelVersion, thumbnail }) {
  const dim = embeddings[0].length;
  const flat = new Float32Array(embeddings.length * dim);
  embeddings.forEach((e, i) => flat.set(e, i * dim));
  const rec = { id, name, relationship, modelVersion, consentAt: new Date().toISOString(),
                dim, count: embeddings.length, embeddings: flat, thumbnail };
  await tx("readwrite", (s) => s.put(rec));
  return rec;
}

/** Profiles usable with `modelVersion` (others need re-enrollment: embeddings are not portable). */
export async function loadProfiles(modelVersion) {
  const all = await tx("readonly", (s) => s.getAll());
  return all.map((r) => ({
    id: r.id, name: r.name, relationship: r.relationship, modelVersion: r.modelVersion,
    consentAt: r.consentAt, thumbnail: r.thumbnail, compatible: r.modelVersion === modelVersion,
    embeddings: Array.from({ length: r.count }, (_, i) => r.embeddings.slice(i * r.dim, (i + 1) * r.dim)),
  }));
}

export async function deleteProfile(id) {
  await tx("readwrite", (s) => s.delete(id));
}

export async function deleteAll() {
  await tx("readwrite", (s) => s.clear());
}
