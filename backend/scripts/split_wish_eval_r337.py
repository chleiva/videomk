#!/usr/bin/env python3
"""R337: a small LIVE eval of how the request check reads the wish for the SPLIT layout (typed `edit.layout`, `edit.orientation`, `edit.motion`). Paid: one small-model call per phrasing (about USD 0.003).

  AWS_PROFILE=qa python backend/scripts/split_wish_eval_r337.py --json out.json
  python backend/scripts/split_wish_eval_r337.py --report out.json        # the table again, no call

Rules (AGENTS.md "Spend rules"): each phrasing runs once, one call at a time, `attempts=1`, no retry; stops at --cap USD (default 0.05) and at once when the model cannot be reached. Every phrasing is invented
and neutral (a talk about baking bread); nothing is stored. Expected: layout split_left | split_right (the side said) or split (none said); orientation landscape; motion true when a zoom or rotation is named.
"""
import argparse
import json
import os
import sys

FORM = {"platform": "youtube", "aspect": "9:16", "resolution": "1080p", "captions": True, "language": "auto", "target_minutes": 1}
DESC = [{"lines": ["a person talks to the camera in a kitchen", "they hold a bowl of dough"], "summary": "a vertical selfie recording of someone explaining something"}]
# (id, prompt, want layout side or "split", want orientation, want motion)
CASES = [
    (1, "I want a video with this speaker, same audio, horizontal, with a sketch next to me explaining everything I explain", "split", "landscape", False),
    (2, "Landscape video: my video on the left, and on the right a sketchboard that explains what I say", "split_left", "landscape", False),
    (3, "Put my video on one side with a slow zoom and a little rotation, and a whiteboard sketch explaining it on the other side, horizontal", "split", "landscape", True),
    (4, "Video horizontal para YouTube, yo a la derecha y a la izquierda una pizarra que dibuje lo que explico", "split_right", "landscape", False),
    (5, "Make it for YouTube, me on one side moving a bit (zoom and rotate) and a sketch explaining everything on the other", "split", "landscape", True),
    (6, "Keep my recording as it is, vertical, add subtitles", None, "portrait", False),
]


def run(a):
    for k in ("AWS_REGION", "AWS_DEFAULT_REGION", "BEDROCK_REGION"):
        os.environ.setdefault(k, "eu-west-1")
    os.environ.setdefault("VIDEO_LANGUAGES", "en,es")
    sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "lambdas")))
    from common import intake  # noqa: E402
    rows, spent = [], 0.0
    for n, prompt, lay, ori, mot in CASES:
        if spent >= a.cap:
            print(f"STOPPED at the cap: {spent:.4f} USD")
            break
        c = intake.check(prompt, options=FORM, media_count=1, clips=[dict(DESC[0])], attempts=1, scope="full")
        spent += c.cost_usd
        if not rows and c.source != "model":
            print("The model could not be reached from here. Stopping.")
            sys.exit(2)
        e = c.edit or {}
        got = e.get("layout")
        ok = ((got in ("split_left", "split_right")) if lay == "split" else got == lay if lay else got in (None, "full")) and e.get("orientation") == ori and (bool(e.get("motion")) == mot)
        rows.append({"n": n, "prompt": prompt, "want": [lay, ori, mot], "got": [got, e.get("orientation"), e.get("motion")], "ok": ok, "edit": e, "questions": bool(c.questions), "cost_usd": round(c.cost_usd, 6)})
        print(f"{n:>2} {'ok ' if ok else 'WRONG'} want {lay}/{ori}/{mot}  got {got}/{e.get('orientation')}/{e.get('motion')}  {c.cost_usd:.5f}  {prompt[:70]}")
    out = {"spent_usd": round(spent, 5), "calls": len(rows), "rows": rows}
    if a.json:
        json.dump(out, open(a.json, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(f"\ncalls {len(rows)}  spent USD {out['spent_usd']}  read right {sum(r['ok'] for r in rows)}/{len(rows)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--cap", type=float, default=0.05)
    ap.add_argument("--report")
    a = ap.parse_args()
    if a.report:
        d = json.load(open(a.report, encoding="utf-8"))
        for r in d["rows"]:
            print(r["n"], "ok" if r["ok"] else "WRONG", r["want"], r["got"], r["prompt"][:70])
    else:
        run(a)
