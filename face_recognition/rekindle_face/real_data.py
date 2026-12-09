"""Step 6 real-clip dataset: consent register + clip layout.

    real_data/
      consent.csv                                 one row per participant (CONSENT_FIELDS)
      clips/<person_id>/enroll.mp4                guided enrollment clip (~10 s, front/left/right/up/down)
      clips/<person_id>/<condition>_<NN>.mp4      probe clips: clean_01.mp4, sunglasses_02.mp4, ...
      cache/<model tag>/<person_id>/<clip>.npz    per-frame embeddings + quality numbers (no pixels)
      results/                                    evaluation tables (person ids only, no names)

Rules enforced here:
  * a clip is opened only if its person has consent == "yes" and is not withdrawn;
    folders of anyone else are reported and skipped, never decoded;
  * `withdraw` deletes the person's clips and cached embeddings and keeps only the
    register row (marked withdrawn, with the date) as the record that the data was deleted.
"""
from __future__ import annotations

import csv
import datetime as _dt
import os
import re
import shutil

import pandas as pd

CONSENT_FIELDS = ["person_id", "display_name", "relationship", "role", "consent", "consent_date",
                  "form_ref", "withdrawn"]
ROLES = ("enroll", "stranger")      # enroll: may be enrolled (and is a stranger in other rotations)
                                    # stranger: only ever an unregistered face
CONDITIONS = {                      # condition -> what the participant does in the clip
    "clean": "Look toward the camera naturally, no glasses or mask",
    "glasses": "Wear clear prescription glasses",
    "sunglasses": "Wear sunglasses",
    "mask": "Wear a face mask over nose and mouth",
    "cap": "Wear a cap or hat with a brim",
    "headturn": "Talk naturally and turn your head side to side, up and down",
    "walkin": "Start out of frame, walk in, stop about 1-2 m away and look at the camera",
    "lowlight": "Dim room light (one lamp)",
    "backlight": "Stand with a window or bright light behind you",
    "far": "Stand 3-4 m from the camera",
}
VIDEO_EXT = (".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v")
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_CLIP_RE = re.compile(r"^(?P<cond>[a-z0-9]+)(?:_(?P<n>\d+))?$")


def consent_path(root: str) -> str:
    return os.path.join(root, "consent.csv")


def clips_dir(root: str, person_id: str | None = None) -> str:
    return os.path.join(root, "clips", *([person_id] if person_id else []))


def cache_dir(root: str, tag: str, person_id: str | None = None) -> str:
    return os.path.join(root, "cache", tag, *([person_id] if person_id else []))


def read_register(root: str) -> pd.DataFrame:
    p = consent_path(root)
    if not os.path.exists(p):
        return pd.DataFrame(columns=CONSENT_FIELDS)
    df = pd.read_csv(p, dtype=str, keep_default_na=False)
    missing = set(CONSENT_FIELDS) - set(df.columns)
    if missing:
        raise ValueError(f"{p}: missing columns {sorted(missing)}")
    return df[CONSENT_FIELDS]


def _write_register(root: str, df: pd.DataFrame) -> None:
    os.makedirs(root, exist_ok=True)
    tmp = consent_path(root) + ".tmp"
    df[CONSENT_FIELDS].to_csv(tmp, index=False, quoting=csv.QUOTE_MINIMAL)
    os.replace(tmp, consent_path(root))


def active_participants(root: str) -> pd.DataFrame:
    """Participants whose clips may be used: consent yes, not withdrawn, valid role."""
    df = read_register(root)
    ok = (df.consent.str.lower() == "yes") & (df.withdrawn.str.strip() == "") & df.role.isin(ROLES)
    return df[ok].reset_index(drop=True)


def add_participant(root: str, person_id: str, display_name: str, relationship: str, role: str,
                    form_ref: str, consent_date: str | None = None) -> None:
    if not _ID_RE.match(person_id):
        raise ValueError("person_id: letters, digits, _ or - only (use a code like p01, not a real name)")
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    if not form_ref.strip():
        raise ValueError("form_ref is required: the reference of the signed consent form")
    df = read_register(root)
    if (df.person_id == person_id).any():
        raise ValueError(f"{person_id} is already in the register")
    row = dict(person_id=person_id, display_name=display_name, relationship=relationship, role=role,
               consent="yes", consent_date=consent_date or _dt.date.today().isoformat(),
               form_ref=form_ref, withdrawn="")
    _write_register(root, pd.concat([df, pd.DataFrame([row])], ignore_index=True))


def withdraw(root: str, person_id: str) -> list[str]:
    """Delete every clip and cached embedding of the person; mark the register row withdrawn.
    Returns the deleted paths."""
    df = read_register(root)
    if not (df.person_id == person_id).any():
        raise ValueError(f"{person_id} is not in the register")
    deleted = []
    for d in [clips_dir(root, person_id)] + [os.path.join(root, "cache", t, person_id)
                                             for t in _subdirs(os.path.join(root, "cache"))]:
        if os.path.isdir(d):
            deleted += [os.path.join(dp, f) for dp, _, fs in os.walk(d) for f in fs]
            shutil.rmtree(d)
    df.loc[df.person_id == person_id, "withdrawn"] = _dt.date.today().isoformat()
    _write_register(root, df)
    return deleted


def _subdirs(p: str) -> list[str]:
    return sorted(d for d in os.listdir(p) if os.path.isdir(os.path.join(p, d))) if os.path.isdir(p) else []


def parse_clip_name(filename: str) -> tuple[str, str] | None:
    """'enroll.mp4' -> ('enroll', 'enroll'); 'sunglasses_02.mp4' -> ('probe', 'sunglasses')."""
    stem, ext = os.path.splitext(os.path.basename(filename))
    if ext.lower() not in VIDEO_EXT:
        return None
    m = _CLIP_RE.match(stem.lower())
    if not m:
        return None
    cond = m.group("cond")
    return ("enroll", "enroll") if cond == "enroll" else ("probe", cond)


def discover_clips(root: str, log=print) -> pd.DataFrame:
    """Clips of active participants only. Columns: person_id, role, kind, condition, clip, path."""
    active = active_participants(root).set_index("person_id")
    rows = []
    for pid in _subdirs(clips_dir(root)):
        if pid not in active.index:
            log(f"  skipping clips/{pid}/: no active consent in the register (not opened)")
            continue
        for f in sorted(os.listdir(clips_dir(root, pid))):
            parsed = parse_clip_name(f)
            if parsed is None:
                log(f"  skipping clips/{pid}/{f}: name is not enroll.<ext> or <condition>_<NN>.<ext>")
                continue
            kind, cond = parsed
            if kind == "enroll" and active.loc[pid, "role"] != "enroll":
                log(f"  skipping clips/{pid}/{f}: {pid} has role 'stranger' (never enrolled)")
                continue
            if kind == "probe" and cond not in CONDITIONS:
                log(f"  note: clips/{pid}/{f}: condition '{cond}' is not a standard one; kept as is")
            rows.append(dict(person_id=pid, role=active.loc[pid, "role"], kind=kind, condition=cond,
                             clip=os.path.splitext(f)[0], path=os.path.join(clips_dir(root, pid), f)))
    return pd.DataFrame(rows, columns=["person_id", "role", "kind", "condition", "clip", "path"])


def next_clip_path(root: str, person_id: str, condition: str, ext: str = ".mp4") -> str:
    d = clips_dir(root, person_id)
    os.makedirs(d, exist_ok=True)
    if condition == "enroll":
        return os.path.join(d, "enroll" + ext)
    taken = {parse_clip_name(f) and os.path.splitext(f)[0] for f in os.listdir(d)}
    n = 1
    while f"{condition}_{n:02d}" in taken:
        n += 1
    return os.path.join(d, f"{condition}_{n:02d}{ext}")
