"""Occlusion-reliability experiment (sunglasses + masks in scope, targets unchanged).

Levers tested (none retrain the model):
  enrollment  clean_only  : 5 clean templates per person
              with_aug    : 5 clean + `n_aug_per_type` synthetic-sunglasses + same for mask
                            (still 5-10 stored embeddings per person)
  threshold   fixed       : the clean-validation operating point from Stage 1
              global      : ONE (tau, delta) tuned on a clean+sunglasses+mask probe mixture
                            (realistic: the device does not know whether a face is occluded)
              oracle      : separate (tau, delta) per condition (ceiling; needs an occlusion
                            detector the device doesn't have yet)
Probe conditions
  SEEN    sunglasses, mask                       -> same occluder style used for augmentation
  UNSEEN  sunglasses_b, mask_b, patch_25pct      -> different style / position / colour
In every condition BOTH registered and unregistered probes are occluded, so occluded
impostors can match other people's occluded templates; that is the key false-match risk.

Pass criterion for "reliable": the targets hold in EVERY condition, including UNSEEN,
under the `global` policy. Synthetic occluders are a proxy; real occluded clips are the
actual go/no-go.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import evaluate as ev

SEEN = ("sunglasses", "mask")
UNSEEN = ("sunglasses_b", "mask_b", "patch_25pct")


def run(e0: np.ndarray, lab: np.ndarray, cond: dict[str, np.ndarray], tau0: float, delta0: float, *,
        aug_names=SEEN, n_trials=100, n_enroll=5, n_aug_per_type=2, seed=0, val_frac=0.4, ident_tol=0.0) -> pd.DataFrame:
    """e0: clean embeddings of the image subset (N, D); lab: (N,);
    cond: {condition: (N, D) embeddings of the same images under that condition}."""
    val_ids, test_ids = ev.split_identities(lab, val_frac, seed)
    probes = {"clean": e0, **cond}
    tune_set = ("clean",) + tuple(aug_names)
    rows = []
    for mode, aug in (("clean_only", None), ("with_aug", [cond[n] for n in aug_names])):
        kw = dict(n_trials=n_trials, n_enroll=n_enroll, aug_embs=aug, n_aug_per_type=n_aug_per_type)
        val = {c: ev.build_probe_table(e0, lab, val_ids, seed=seed + 1, probe_embs=p, **kw) for c, p in probes.items()}
        test = {c: ev.build_probe_table(e0, lab, test_ids, seed=seed + 2, probe_embs=p, **kw) for c, p in probes.items()}

        g, _ = ev.pick_threshold(ev.sweep(ev.concat_tables([val[c] for c in tune_set])), ident_tol=ident_tol)
        policies = {
            "fixed": {c: (tau0, delta0) for c in probes},
            "global": {c: (float(g.tau), float(g.delta)) for c in probes},
            "oracle": {c: tuple(float(x) for x in ev.pick_threshold(ev.sweep(val[c]), ident_tol=ident_tol)[0][["tau", "delta"]])
                       for c in probes},
        }
        for pol, th in policies.items():
            for c in probes:
                m = ev.metrics(test[c], *th[c])
                rows.append(dict(enrollment=mode, policy=pol, probe=c, tau=th[c][0], delta=th[c][1],
                                 ident=m["ident"], fm_all=m["fm_all"], unknown_rate=m["unknown_rate"],
                                 reg_unknown=m["reg_unknown"], reg_wrong_name=m["reg_wrong_name"],
                                 meets=all(ev.meets_targets(m).values())))
            if pol != "oracle":   # mixture view under one threshold
                m = ev.metrics(ev.concat_tables([test[c] for c in tune_set]), *th["clean"])
                rows.append(dict(enrollment=mode, policy=pol, probe="mix(clean+seen)", tau=th["clean"][0],
                                 delta=th["clean"][1], ident=m["ident"], fm_all=m["fm_all"],
                                 unknown_rate=m["unknown_rate"], reg_unknown=m["reg_unknown"],
                                 reg_wrong_name=m["reg_wrong_name"], meets=all(ev.meets_targets(m).values())))
    return pd.DataFrame(rows)


def summarize(df: pd.DataFrame, seen=SEEN, unseen=UNSEEN) -> pd.DataFrame:
    """One line per (enrollment, policy): do the targets hold in every condition?"""
    d = df[~df.probe.str.startswith("mix")]
    out = []
    for (mode, pol), g in d.groupby(["enrollment", "policy"], sort=False):
        ok = g.set_index("probe").meets
        present = lambda names: [n for n in names if n in ok.index]
        out.append(dict(
            enrollment=mode, policy=pol, clean_ok=bool(ok["clean"]),
            seen_ok=bool(ok[present(seen)].all()), unseen_ok=bool(ok[present(unseen)].all()),
            worst_ident=g.ident.min(), worst_fm_all=g.fm_all.max(), worst_unknown=g.unknown_rate.min(),
            worst_probe_by_ident=g.loc[g.ident.idxmin(), "probe"]))
    return pd.DataFrame(out)
