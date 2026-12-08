"""Step 6 data collection: consent register + guided webcam recording + import of phone clips.

    python capture_clips.py consent  --person p01 --name "Sara" --relationship daughter --role enroll --form-ref F-001
    python capture_clips.py record   --person p01 --condition enroll        # guided ~11 s clip
    python capture_clips.py record   --person p01 --condition sunglasses    # 8 s probe clip
    python capture_clips.py import   --person p01 --condition walkin  my_phone_clip.mp4
    python capture_clips.py status
    python capture_clips.py withdraw --person p01                           # deletes their clips + cache

Recording is refused for anyone without an active consent entry. Only the recorded clip is
written; the countdown preview is not recorded. See STEP6_PROTOCOL.md.
"""
import argparse
import os
import shutil
import sys
import time

from rekindle_face import real_data as rd

ENROLL_SCRIPT = [   # (start second, prompt) for the guided enrollment clip
    (0.0, "Look straight at the camera"),
    (2.5, "Slowly turn your head to YOUR LEFT"),
    (4.5, "Slowly turn your head to YOUR RIGHT"),
    (6.5, "Tilt your head slightly UP"),
    (8.0, "Tilt your head slightly DOWN"),
    (9.5, "Back to the centre"),
]
ENROLL_SECONDS, PROBE_SECONDS = 11.0, 8.0


def _require_active(root, pid):
    act = rd.active_participants(root)
    if not (act.person_id == pid).any():
        sys.exit(f"{pid}: no active consent entry in {rd.consent_path(root)}; run `consent` first")
    return act.set_index("person_id").loc[pid]


def cmd_consent(a):
    print("Before adding a participant, confirm ALL of the following:\n"
          "  1. they signed the consent form (reference: %s);\n"
          "  2. they were told the clips are used only to test the Rekindle recognizer,\n"
          "     stay on this machine, and are deleted when they ask (withdraw);\n"
          "  3. they are an adult able to consent for themselves." % a.form_ref)
    if not a.yes and input("Type yes to confirm: ").strip().lower() != "yes":
        sys.exit("not added")
    rd.add_participant(a.data, a.person, a.name, a.relationship, a.role, a.form_ref)
    print(f"added {a.person} ({a.role})")


def _prompt(condition, t):
    if condition == "enroll":
        return [p for s, p in ENROLL_SCRIPT if t >= s][-1]
    return rd.CONDITIONS.get(condition, condition)


def cmd_record(a):
    import cv2

    row = _require_active(a.data, a.person)
    if a.condition == "enroll" and row.role != "enroll":
        sys.exit(f"{a.person} has role 'stranger': strangers are never enrolled")
    if a.condition != "enroll" and a.condition not in rd.CONDITIONS:
        print(f"note: '{a.condition}' is not a standard condition ({', '.join(rd.CONDITIONS)})")
    out = rd.next_clip_path(a.data, a.person, a.condition)
    if os.path.exists(out) and input(f"{out} exists, overwrite? [y/N] ").strip().lower() != "y":
        sys.exit("kept the existing clip")
    seconds = a.seconds or (ENROLL_SECONDS if a.condition == "enroll" else PROBE_SECONDS)

    cap = cv2.VideoCapture(a.camera, cv2.CAP_V4L2) if sys.platform.startswith("linux") else cv2.VideoCapture(a.camera)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, a.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, a.height)
    cap.set(cv2.CAP_PROP_FPS, a.fps)
    if not cap.isOpened():
        sys.exit(f"cannot open camera {a.camera}")
    ok, frame = cap.read()
    if not ok:
        sys.exit("camera gives no frames")
    h, w = frame.shape[:2]
    show = not a.no_preview
    win = "Rekindle capture (ESC = cancel)"

    def overlay(img, lines, colour):
        v = cv2.flip(img, 1)                                  # mirror view, like a mirror; file is not mirrored
        for n, s in enumerate(lines):
            cv2.putText(v, s, (20, 45 + 40 * n), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 5, cv2.LINE_AA)
            cv2.putText(v, s, (20, 45 + 40 * n), cv2.FONT_HERSHEY_SIMPLEX, 1.0, colour, 2, cv2.LINE_AA)
        cv2.imshow(win, v)
        return cv2.waitKey(1) & 0xFF

    print(f"{a.person} / {a.condition}: {_prompt(a.condition, 0)} | {seconds:.0f} s | {w}x{h}")
    t_end = time.time() + a.countdown
    while time.time() < t_end:                                # countdown preview, not recorded
        ok, frame = cap.read()
        if show and ok and overlay(frame, [f"Starting in {t_end - time.time():.0f}",
                                           _prompt(a.condition, 0)], (255, 255, 255)) == 27:
            cap.release(); cv2.destroyAllWindows(); sys.exit("cancelled")
        if not show:
            time.sleep(0.03)

    tmp = out + ".part.mp4"
    writer = cv2.VideoWriter(tmp, cv2.VideoWriter_fourcc(*"mp4v"), a.fps, (w, h))
    t0, n, cancelled = time.time(), 0, False
    while (t := time.time() - t0) < seconds:
        ok, frame = cap.read()
        if not ok:
            break
        writer.write(frame)
        n += 1
        if show and overlay(frame, [f"REC {seconds - t:4.1f}s", _prompt(a.condition, t)], (0, 0, 255)) == 27:
            cancelled = True
            break
    writer.release()
    cap.release()
    if show:
        cv2.destroyAllWindows()
    real_fps = n / max(time.time() - t0, 1e-6)
    if cancelled or n == 0:
        os.remove(tmp)
        sys.exit("cancelled, nothing kept")
    if abs(real_fps - a.fps) > 3:                             # camera delivered a different rate: fix timing
        _retime(tmp, real_fps)
    if not a.yes and input(f"keep this clip ({n} frames, {real_fps:.1f} fps)? [Y/n] ").strip().lower() == "n":
        os.remove(tmp)
        sys.exit("discarded")
    os.replace(tmp, out)
    print(f"saved {out}")


def _retime(path, fps):
    import cv2
    cap = cv2.VideoCapture(path)
    fixed = path + ".fix.mp4"
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    wr = cv2.VideoWriter(fixed, cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    while True:
        ok, f = cap.read()
        if not ok:
            break
        wr.write(f)
    wr.release(); cap.release()
    os.replace(fixed, path)


def cmd_import(a):
    import cv2

    _require_active(a.data, a.person)
    ext = os.path.splitext(a.file)[1].lower()
    if ext not in rd.VIDEO_EXT:
        sys.exit(f"unsupported file type {ext}")
    cap = cv2.VideoCapture(a.file)
    ok = cap.isOpened() and cap.read()[0]
    cap.release()
    if not ok:
        sys.exit(f"cannot decode {a.file}")
    out = rd.next_clip_path(a.data, a.person, a.condition, ext)
    if os.path.exists(out) and input(f"{out} exists, overwrite? [y/N] ").strip().lower() != "y":
        sys.exit("kept the existing clip")
    shutil.copyfile(a.file, out)
    print(f"saved {out}")


def cmd_status(a):
    reg = rd.read_register(a.data)
    if reg.empty:
        print(f"no participants yet ({rd.consent_path(a.data)})"); return
    clips = rd.discover_clips(a.data, log=lambda *_: None)
    print(reg[["person_id", "role", "relationship", "consent_date", "form_ref", "withdrawn"]].to_string(index=False))
    if clips.empty:
        print("\nno clips yet"); return
    t = clips.pivot_table(index="person_id", columns="condition", values="clip", aggfunc="count", fill_value=0)
    print("\nclips per person and condition:\n" + t.to_string())
    n_enr = int((clips.kind == "enroll").sum())
    n_str = clips.person_id.nunique()
    print(f"\n{n_enr} enrolled, {n_str} people with clips. Protocol minimum: 8 enrolled + 4 stranger-role "
          "people, each with clean, sunglasses, mask, headturn and walkin clips.")


def cmd_withdraw(a):
    if not a.yes and input(f"Delete ALL clips and cached data of {a.person}? Type the id to confirm: ").strip() != a.person:
        sys.exit("nothing deleted")
    gone = rd.withdraw(a.data, a.person)
    print(f"{a.person} withdrawn; deleted {len(gone)} files")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default="real_data")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("consent"); p.set_defaults(fn=cmd_consent)
    p.add_argument("--person", required=True, help="a code such as p01, never a real name")
    p.add_argument("--name", required=True, help="display name shown by the overlay (may be a pseudonym)")
    p.add_argument("--relationship", default="")
    p.add_argument("--role", choices=rd.ROLES, default="enroll")
    p.add_argument("--form-ref", required=True, help="reference of the signed consent form")
    p.add_argument("--yes", action="store_true")

    p = sub.add_parser("record"); p.set_defaults(fn=cmd_record)
    p.add_argument("--person", required=True)
    p.add_argument("--condition", required=True, help="enroll or one of: " + ", ".join(rd.CONDITIONS))
    p.add_argument("--camera", type=int, default=0)
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--height", type=int, default=720)
    p.add_argument("--fps", type=float, default=30.0)
    p.add_argument("--seconds", type=float)
    p.add_argument("--countdown", type=float, default=3.0)
    p.add_argument("--no-preview", action="store_true")
    p.add_argument("--yes", action="store_true", help="keep the clip without asking")

    p = sub.add_parser("import"); p.set_defaults(fn=cmd_import)
    p.add_argument("--person", required=True)
    p.add_argument("--condition", required=True)
    p.add_argument("file")

    p = sub.add_parser("status"); p.set_defaults(fn=cmd_status)

    p = sub.add_parser("withdraw"); p.set_defaults(fn=cmd_withdraw)
    p.add_argument("--person", required=True)
    p.add_argument("--yes", action="store_true")

    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
