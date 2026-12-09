"""Step 8: verification on the OFFICIAL LFW protocol (pairs.txt: 10 folds x 300 same + 300 different).

    python run_lfw_pairs.py --threshold threshold_arcface-w600k_mbf_mediapipe_refine.json
    python run_lfw_pairs.py --threshold threshold.json          # the original FaceNet + MTCNN

Reports the standard "unrestricted" accuracy (threshold picked on 9 folds, tested on the 10th),
ROC AUC, and accuracy at the locked tau. A pair whose image has no detected face scores -1
(counts against same-person pairs: the product would show nothing). Uses the funneled images
scikit-learn downloads (~/scikit_learn_data/lfw_home), read one at a time.
Optional --attributes lfw_attributes.txt (Kumar et al. 2009, per-image attribute scores) adds
accuracy by perceived gender / ethnicity / age group: a rough slice, since the labels are
classifier outputs, not self-reported.
"""
import argparse
import json
import os

import numpy as np
from PIL import Image

LFW = os.path.expanduser("~/scikit_learn_data/lfw_home")


def read_pairs(path):
    lines = open(path).read().strip().split("\n")
    n_folds, n = map(int, lines[0].split())
    pairs, rows = [], lines[1:]
    for f in range(n_folds):
        block = rows[f * 2 * n:(f + 1) * 2 * n]
        for k, ln in enumerate(block):
            t = ln.split("\t")
            if k < n:
                pairs.append((f, 1, t[0], int(t[1]), t[0], int(t[2])))
            else:
                pairs.append((f, 0, t[0], int(t[1]), t[2], int(t[3])))
    return pairs


def img_path(name, k):
    return os.path.join(LFW, "lfw_funneled", name, f"{name}_{k:04d}.jpg")


def tenfold(scores, same, fold):
    accs, thrs = [], []
    cands = np.unique(np.r_[scores, -1.0])
    for f in range(10):
        tr, te = fold != f, fold == f
        acc_tr = [((scores[tr] >= t) == same[tr]).mean() for t in cands]
        t = cands[int(np.argmax(acc_tr))]
        accs.append(((scores[te] >= t) == same[te]).mean())
        thrs.append(float(t))
    return float(np.mean(accs)), float(np.std(accs)), float(np.median(thrs))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold", required=True)
    ap.add_argument("--attributes", help="lfw_attributes.txt for demographic slices")
    ap.add_argument("--rescore", action="store_true", help="reuse saved scores (no re-embedding)")
    a = ap.parse_args()
    cfg = json.load(open(a.threshold))
    tau = cfg.get("tau")
    for k in ("ident_tol", "locked", "tau", "delta", "top_k"):
        cfg.pop(k, None)

    from sklearn.metrics import roc_auc_score
    from rekindle_face.config import run_tag
    from rekindle_face.factory import build_pipeline

    pairs = read_pairs(os.path.join(LFW, "pairs.txt"))
    keys = sorted({(p[2], p[3]) for p in pairs} | {(p[4], p[5]) for p in pairs})
    fold = np.array([p[0] for p in pairs])
    same = np.array([p[1] for p in pairs], bool)
    score_path, missed = f"lfw_pairs_scores{run_tag(cfg)}.npz", None
    if a.rescore:
        with np.load(score_path) as z:
            s = z["scores"]
            missed = int(z["missed"]) if "missed" in z.files else None
    else:
        s, missed = score_pairs(cfg, pairs, keys)
        np.savez(score_path, scores=s, same=same, fold=fold, missed=missed)   # scores only, no images
    acc, sd, thr = tenfold(s, same, fold)
    out = dict(model=cfg.get("model"), detector=cfg.get("detector", "mtcnn"), images=len(keys), missed=missed,
               accuracy_10fold=round(acc, 4), accuracy_sd=round(sd, 4), best_threshold_median=round(thr, 3),
               auc=round(float(roc_auc_score(same, s)), 5),
               genuine_mean=round(float(s[same].mean()), 3), impostor_mean=round(float(s[~same].mean()), 3))
    if tau is not None:
        out.update(locked_tau=tau, same_accepted_at_tau=round(float((s[same] >= tau).mean()), 4),
                   different_accepted_at_tau=round(float((s[~same] >= tau).mean()), 4))
    if a.attributes:
        out["slices_threshold"] = tau if tau is not None else thr
        out["slices"] = slices(a.attributes, pairs, s, same, out["slices_threshold"])
    print(json.dumps(out, indent=1))
    json.dump(out, open(f"lfw_pairs{run_tag(cfg)}.json", "w"), indent=1)


def score_pairs(cfg, pairs, keys):
    from rekindle_face.factory import build_pipeline
    det, emb = build_pipeline(cfg)
    print(f"{cfg.get('model')} + {cfg.get('detector', 'mtcnn')}: {len(pairs)} pairs, {len(keys)} images", flush=True)
    E, missed = {}, 0
    for n, key in enumerate(keys):
        img = np.asarray(Image.open(img_path(*key)).convert("RGB"))
        crop = det.crop(img)
        if crop is None:
            missed += 1
            E[key] = None
        else:
            E[key] = emb.embed(crop[None])[0]
        if (n + 1) % 1000 == 0:
            print(f"  {n + 1}/{len(keys)}", flush=True)
    s = np.array([float(E[(p[2], p[3])] @ E[(p[4], p[5])]) if E[(p[2], p[3])] is not None and E[(p[4], p[5])] is not None
                  else -1.0 for p in pairs])
    return s, missed


def wilson(k, n, z=1.96):
    if n == 0:
        return None
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(float(max(0.0, c - h)), 4), round(float(min(1.0, c + h)), 4)]


def slices(path, pairs, s, same, thr):
    """Per slice (pairs where BOTH images are in the slice), at one global threshold `thr` (the
    product's tau): same-person pairs rejected and different-person pairs accepted, with 95% Wilson
    intervals. Different-person pairs within a slice share e.g. gender, so they are harder ones."""
    import pandas as pd
    lines = open(path).read().split("\n")
    cols = lines[1].lstrip("#").strip().split("\t")
    df = pd.read_csv(path, sep="\t", skiprows=2, names=cols)
    attr = {(r["person"], int(r["imagenum"])): r for r in df.to_dict("records")}
    groups = {
        "male": lambda r: r["Male"] > 0, "female": lambda r: r["Male"] < 0,
        "white": lambda r: r["White"] > 0 and r["White"] >= max(r["Asian"], r["Black"]),
        "black": lambda r: r["Black"] > 0 and r["Black"] >= max(r["Asian"], r["White"]),
        "asian": lambda r: r["Asian"] > 0 and r["Asian"] >= max(r["Black"], r["White"]),
        "senior": lambda r: r["Senior"] > 0, "youth_child": lambda r: r["Youth"] > 0 or r["Child"] > 0,
        "eyeglasses": lambda r: r["Eyeglasses"] > 0, "sunglasses": lambda r: r["Sunglasses"] > 0,
    }
    out = {}
    for g, fn in groups.items():
        idx = []
        for i, p in enumerate(pairs):
            k1, k2 = (p[2].replace("_", " "), p[3]), (p[4].replace("_", " "), p[5])
            if k1 in attr and k2 in attr and fn(attr[k1]) and fn(attr[k2]):
                idx.append(i)
        idx = np.array(idx, int)
        if len(idx) == 0:
            continue
        sm, sc = same[idx], s[idx]
        rej, acc_ = int((sc[sm] < thr).sum()), int((sc[~sm] >= thr).sum())
        out[g] = dict(same_pairs=int(sm.sum()), same_rejected=round(rej / max(sm.sum(), 1), 4),
                      same_rejected_ci=wilson(rej, int(sm.sum())),
                      different_pairs=int((~sm).sum()), different_accepted=round(acc_ / max((~sm).sum(), 1), 4),
                      different_accepted_ci=wilson(acc_, int((~sm).sum())))
    return out


if __name__ == "__main__":
    main()
