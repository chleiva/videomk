#!/usr/bin/env python3
"""R338: a small LIVE eval of when the request check asks questions (common/intake.check, scope "full", the question step). Paid: one small-model call per case (about USD 0.001 to 0.004), 26 cases.

  AWS_PROFILE=qa python backend/scripts/ask_when_unclear_eval_r338.py --json out.json
  python backend/scripts/ask_when_unclear_eval_r338.py --report out.json        # the table again, no call

Rules (AGENTS.md "Spend rules"): each case runs once, one call at a time, `attempts=1`, no retry; stops at --cap USD (default 0.50) and at once when the model cannot be reached. Nothing is stored; every prompt is invented.
Columns: expected (ask / no) against what the check did. With video clips attached the questions are the two fixed ones (common/ask_effect.py), so what is measured there is the DECISION to ask.
"""
import argparse
import json
import os
import sys

FORM = {"platform": "youtube", "aspect": "9:16", "resolution": "1080p", "captions": True, "language": "auto", "target_minutes": 1}
DESC = [{"lines": ["a man explains a chart at a desk", "he points at the screen"], "summary": "a screen recording of a talk"}]
# (id, group, photos, clips, prompt, must_ask)
CASES = [
    (1, "clear+rec", 0, 1, "Keep my recording, add English subtitles", False),
    (2, "clear+rec", 0, 1, "Deja mi grabación tal cual, con mi propia voz, y ponle subtítulos en español", False),
    (3, "clear+rec", 0, 1, "Landscape video, my recording on the left and a sketchboard on the right", False),
    (4, "clear+rec", 0, 1, "Cut the silences out of my recording and keep everything else as it is", False),
    (5, "clear+rec", 0, 1, "Translate what I say into English and show it as subtitles", False),
    (6, "clear+photos", 6, 0, "Tell the story of my weekend in the mountains with a calm narrator", False),
    (7, "clear+photos", 5, 0, "Mi viaje a la playa con mi familia, tono alegre, para mandarlo a los abuelos", False),
    (8, "clear+none", 0, 0, "A 30 second video about the tides", False),
    (9, "clear+none", 0, 0, "How do vaccines get tested, explained simply for teenagers", False),
    (10, "clear+none", 0, 0, "Cómo se hace el pan en casa, paso a paso, para principiantes", False),
    (11, "clear+none", 0, 0, "Top 5 tips to sleep better, calm tone", False),
    (12, "clear+none", 0, 0, "Un video de dibujos animados sobre el sistema solar para niños", False),
    (13, "open+rec", 0, 1, "I want it professionally edited, with proper headlines, more animations", True),
    (14, "open+rec", 0, 1, "Make this professional", True),
    (15, "open+rec", 0, 1, "Make it world class", True),
    (16, "open+rec", 0, 1, "Add anything that improves it", True),
    (17, "open+rec", 0, 1, "Edit my video", True),
    (18, "open+rec", 0, 1, "Hazlo más profesional, con más animaciones", True),
    (19, "open+rec", 0, 1, "Mejora mi video, lo que creas que lo deje mejor", True),
    (20, "open+rec", 0, 1, "Make something nice from this", True),
    (21, "open+photos", 6, 0, "Make something nice from these", True),
    (22, "open+photos", 4, 0, "Haz algo bonito con estas fotos", True),
    (23, "open+none", 0, 0, "Make me something nice", True),
    (24, "open+none", 0, 0, "Hazme un video que impresione", True),
    (25, "ambiguous", 0, 0, "Mercury", True),
    (26, "ambiguous", 0, 0, "Explain blockchain", True),
]


def run(a):
    for k in ("AWS_REGION", "AWS_DEFAULT_REGION", "BEDROCK_REGION"):
        os.environ.setdefault(k, "eu-west-1")
    os.environ.setdefault("VIDEO_LANGUAGES", "en,es")
    sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "lambdas")))
    from common import intake  # noqa: E402
    rows, spent = [], 0.0
    for n, group, photos, clips, prompt, must in CASES:
        if spent >= a.cap:
            print(f"STOPPED at the cap: {spent:.4f} USD")
            break
        c = intake.check(prompt, options=FORM, media_count=photos + clips, clips=[dict(DESC[0]) for _ in range(clips)] or None, attempts=1, scope="full")
        spent += c.cost_usd
        if not rows and c.source != "model":
            print("The model could not be reached from here. Stopping.")
            sys.exit(2)
        asked = bool(c.questions)
        rows.append({"n": n, "group": group, "photos": photos, "clips": clips, "prompt": prompt, "must_ask": must, "asked": asked, "ok": asked == must, "questions": [{"id": q["id"], "text": q["text"], "options": [o["label"] for o in q["options"]]} for q in c.questions],
                     "edit": c.edit, "blocked": bool(c.block), "unsupported": bool(c.unsupported), "source": c.source, "cost_usd": round(c.cost_usd, 6)})
        print(f"{n:>3} {group:<13} {'ASK' if asked else 'no ':<4} want {'ASK' if must else 'no '} {'ok ' if asked == must else 'WRONG'} {c.cost_usd:.5f}  {prompt[:60]}")
    out = {"spent_usd": round(spent, 5), "calls": len(rows), "rows": rows}
    if a.json:
        json.dump(out, open(a.json, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    report(out)


def report(out):
    rows = out["rows"]
    print(f"\ncalls {out['calls']}  spent USD {out['spent_usd']}  correct {sum(r['ok'] for r in rows)}/{len(rows)}")
    for r in rows:
        if r["questions"]:
            print(f"#{r['n']}: " + " | ".join(q["text"] + " [" + ", ".join(q["options"]) + "]" for q in r["questions"]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--cap", type=float, default=0.50)
    ap.add_argument("--report")
    a = ap.parse_args()
    report(json.load(open(a.report, encoding="utf-8"))) if a.report else run(a)
