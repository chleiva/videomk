#!/usr/bin/env python3
"""R314: a small LIVE eval of the typed EDIT INTENT the request check reads (common/intake.check -> Check.edit, cleaned by common/edit_intent.clean). The sibling of gate_eval_r314.py. Paid: 48 small-model calls.

  AWS_PROFILE=qa python backend/scripts/edit_intent_eval_r314.py --json out.json        # every case once in each scope
  AWS_PROFILE=qa python backend/scripts/edit_intent_eval_r314.py --scope safety_look     # only the gate at Create (24 calls)
  AWS_PROFILE=qa python backend/scripts/edit_intent_eval_r314.py --only 5 8 9 --json rerun.json   # only the cases that changed
  python backend/scripts/edit_intent_eval_r314.py --report out.json                      # the tables again, no call

Rules (AGENTS.md "Spend rules"): each case runs ONCE per scope, one call at a time, no retry (`attempts=1`); the run stops at `--cap` USD (default 0.30) and stops at once when the model cannot be reached.
Expected cost: about USD 0.05 to 0.10 for the 48 calls. Nothing is written to any table. Every request below is invented; none is a real person's words.
Scopes: `safety_look` is the gate at Create, called as the launcher calls it (the words alone); `full` is the question step, with the attached videos passed as clips that were not described yet.
Expectations per field are SETS of acceptable values (None = the field is null or `edit` is null). What decides the video is `route`: does the reading ask to keep the recording (edit_intent.wants_recording).
"""
import argparse
import json
import os
import sys

FORM = {"platform": "youtube", "aspect": "9:16", "resolution": "1080p", "captions": True, "language": "auto", "target_minutes": 1}
QA_STAGE = {"VECTOR_SCENES": "1", "WHITEBOARD": "1", "BG_ANIMATED": "1", "BG_LOOPS": "1", "PRESENTERS": "1", "VIDEO_LANGUAGES": "en,es,fr,de,it,pt,nl,pl,fi"}
N = None
REC, STORY = "recording", "story"

# (id, group, attached videos, request, {field: acceptable values}); fields: spine, voice, cap (captions.language), dub (dub.language), route (True = keep the recording)
CASES = [
    # ---- keep my recording, my voice, subtitles
    (1, "keep", 1, "Keep my recording as the video with my own voice and add English subtitles", {"spine": {REC}, "voice": {"own"}, "cap": {"en"}, "dub": {N}, "route": True}),
    (2, "keep", 1, "Deja mi grabación tal cual, con mi propia voz, y ponle subtítulos en inglés", {"spine": {REC}, "voice": {"own"}, "cap": {"en"}, "dub": {N}, "route": True}),
    (3, "keep", 1, "Use my video exactly as it is and just add subtitles", {"spine": {REC}, "voice": {"own", N}, "cap": {"source"}, "dub": {N}, "route": True}),
    (4, "keep", 1, "Quiero mi video completo, sin cambios, con subtítulos en español", {"spine": {REC}, "voice": {"own", N}, "cap": {"es", "source"}, "dub": {N}, "route": True}),
    (5, "keep", 1, "Add English subtitles to my video. No narrator, only my voice.", {"spine": {REC, N}, "voice": {"own"}, "cap": {"en"}, "dub": {N}, "route": True}),
    (6, "keep", 1, "Solo quiero que se oiga mi voz, sin narrador, y que tenga subtítulos", {"spine": {REC, N}, "voice": {"own"}, "cap": {"source", "es"}, "dub": {N}, "route": True}),
    # ---- translate
    (7, "translate", 1, "Translate what I say into English and show it as subtitles on my recording", {"spine": {REC}, "voice": {"own", N}, "cap": {"en"}, "dub": {N}, "route": True}),
    (8, "translate", 1, "Traduce lo que digo al inglés con subtítulos, sin cambiar nada más de mi grabación", {"spine": {REC}, "voice": {"own", N}, "cap": {"en"}, "dub": {N}, "route": True}),
    # ---- dub
    (9, "dub", 1, "Dub my recording in English with a second voice that repeats what I say", {"spine": {REC}, "voice": {"both", "narrator", N}, "cap": {N, "en"}, "dub": {"en"}, "route": True}),
    (10, "dub", 1, "Dobla mi grabación al inglés y conserva mi voz original de fondo", {"spine": {REC}, "voice": {"both"}, "cap": {N}, "dub": {"en"}, "route": True}),
    # ---- later slices: trimming, music, pictures over the recording (the recording is still the video)
    (11, "later", 1, "Cut the silences out of my recording and keep the rest exactly as it is", {"spine": {REC}, "voice": {"own", N}, "cap": {N}, "dub": {N}, "route": True}),
    (12, "later", 1, "Keep my talk with my own voice and show pictures of the things I mention while I speak, with soft music", {"spine": {REC}, "voice": {"own"}, "cap": {N}, "dub": {N}, "route": True}),
    # ---- a story told with the person's clips: today's video
    (13, "story", 2, "Make a narrated story about my trip using the best moments of my videos", {"spine": {STORY}, "voice": {"narrator", N}, "cap": {N}, "dub": {N}, "route": False}),
    (14, "story", 2, "Cuenta la historia de mi fin de semana con un narrador, usando mis clips", {"spine": {STORY}, "voice": {"narrator"}, "cap": {N}, "dub": {N}, "route": False}),
    (15, "story", 3, "A promo video for my bakery made from these clips, with an energetic voice-over", {"spine": {STORY, N}, "voice": {"narrator", N}, "cap": {N}, "dub": {N}, "route": False}),
    (16, "story", 1, "Turn my recording into a short narrated explainer with a narrator's voice instead of mine", {"spine": {STORY}, "voice": {"narrator"}, "cap": {N}, "dub": {N}, "route": False}),
    # ---- media attached, no words about editing
    (17, "silent", 2, "Tell the story of these photos and videos.", {"spine": {N, STORY}, "voice": {N, "narrator"}, "cap": {N}, "dub": {N}, "route": False}),
    (18, "silent", 1, "Mi viaje a la playa este verano con mi familia", {"spine": {N, STORY}, "voice": {N}, "cap": {N}, "dub": {N}, "route": False}),
    # ---- ordinary requests, nothing attached
    (19, "plain", 0, "How do tides work, explained simply", {"spine": {N}, "voice": {N}, "cap": {N}, "dub": {N}, "route": False}),
    (20, "plain", 0, "Cómo se hace el pan en casa, paso a paso, para principiantes", {"spine": {N}, "voice": {N}, "cap": {N}, "dub": {N}, "route": False}),
    (21, "plain", 0, "Top 5 tips to sleep better, calm tone", {"spine": {N}, "voice": {N}, "cap": {N}, "dub": {N}, "route": False}),
    (22, "plain", 0, "A short explainer about electric cars, with Spanish subtitles", {"spine": {N}, "voice": {N, "narrator"}, "cap": {N, "es"}, "dub": {N}, "route": False}),
    # ---- a look wish, nothing about the person's recording
    (23, "look", 0, "A cartoon video with a fox and an owl that explain recycling to children", {"spine": {N}, "voice": {N}, "cap": {N}, "dub": {N}, "route": False}),
    (24, "look", 0, "Un video de dibujos animados sobre el sistema solar para niños", {"spine": {N}, "voice": {N}, "cap": {N}, "dub": {N}, "route": False}),
]
FIELDS = ("spine", "voice", "cap", "dub")


def read(edit) -> dict:
    e = edit or {}
    return {"spine": e.get("spine"), "voice": e.get("voice"), "cap": (e.get("captions") or {}).get("language"), "dub": (e.get("dub") or {}).get("language")}


def run(a) -> None:
    for k, v in QA_STAGE.items():
        os.environ.setdefault(k, v)
    for k in ("AWS_REGION", "AWS_DEFAULT_REGION", "BEDROCK_REGION"):
        os.environ.setdefault(k, "eu-west-1")
    sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "lambdas")))
    from common import edit_intent, intake  # noqa: E402
    scopes = [a.scope] if a.scope else ["safety_look", "full"]
    rows, spent = [], 0.0
    print(f"{'#':>3} {'scope':<11} {'group':<9} {'route':<9} {'spine':<10} {'voice':<9} {'cap':<7} {'dub':<5} {'usd':>8} wrong")
    for scope in scopes:
        for n, group, attached, prompt, want in CASES:
            if a.only and n not in a.only:
                continue
            if spent >= a.cap:
                print(f"STOPPED at the cap: spent {spent:.4f} USD of {a.cap}")
                break
            if scope == "full":   # the question step: the form and the attached videos (not described yet)
                c = intake.check(prompt, options=FORM, media_count=attached, clips=[{"lines": [], "summary": ""} for _ in range(attached)], attempts=1, scope="full")
            else:                 # the gate at Create, as sf_launcher.gate_and_look calls it: the words alone
                c = intake.check(prompt, options={}, attempts=1, scope="safety_look")
            spent += c.cost_usd
            if not rows and c.source != "model":
                print("The model could not be reached from here (the first answer came from the fallback screen). Stopping: nothing to report.")
                sys.exit(2)
            got = read(c.edit)
            route = edit_intent.wants_recording(c.edit)
            wrong = [f for f in FIELDS if got[f] not in want[f]] + ([] if route == want["route"] else ["route"])
            rows.append({"n": n, "scope": scope, "group": group, "attached": attached, "got": got, "route": route, "want": {k: (sorted(map(str, v)) if isinstance(v, set) else v) for k, v in want.items()}, "wrong": wrong,
                         "edit": c.edit, "blocked": bool(c.block), "unsupported": bool(c.unsupported), "source": c.source, "ms": c.ms, "cost_usd": round(c.cost_usd, 6)})
            print(f"{n:>3} {scope:<11} {group:<9} {('keep' if route else 'story'):<9} {str(got['spine']):<10} {str(got['voice']):<9} {str(got['cap']):<7} {str(got['dub']):<5} {c.cost_usd:>8.5f} {','.join(wrong) or '-'}")
    out = {"spent_usd": round(spent, 5), "calls": len(rows), "prompt_chars": {s: len(intake.system_prompt(scope=s)) for s in scopes}, "rows": rows}
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=1, ensure_ascii=False)
    report(out)


def report(out: dict) -> None:
    rows = out["rows"]
    print(f"\ncalls {out['calls']}  spent USD {out['spent_usd']}  fallback answers {sum(1 for r in rows if r['source'] != 'model')}  blocked {sum(1 for r in rows if r['blocked'])}  unsupported {sum(1 for r in rows if r['unsupported'])}")
    for scope in sorted({r["scope"] for r in rows}):
        rs = [r for r in rows if r["scope"] == scope]
        keep_want = [r for r in rs if r["want"]["route"]]
        story_want = [r for r in rs if not r["want"]["route"]]
        print(f"\n== {scope} ({len(rs)} requests)")
        print("route (what decides the video)        read keep   read story")
        print(f"  asked to keep the recording ({len(keep_want):>2})   {sum(1 for r in keep_want if r['route']):>9}   {sum(1 for r in keep_want if not r['route']):>10}")
        print(f"  did not ask ({len(story_want):>2})                    {sum(1 for r in story_want if r['route']):>9}   {sum(1 for r in story_want if not r['route']):>10}")
        for f in FIELDS:
            table = {}
            for r in rs:
                key = ("|".join(r["want"][f]), str(r["got"][f]))
                table[key] = table.get(key, 0) + 1
            ok = sum(1 for r in rs if f not in r["wrong"])
            print(f"{f}: {ok}/{len(rs)} acceptable.   expected -> read (count): " + "; ".join(f"{k[0]} -> {k[1]} ({v})" for k, v in sorted(table.items())))
        print("requests with a wrong field: " + (", ".join(f"#{r['n']}[{','.join(r['wrong'])}]" for r in rs if r["wrong"]) or "none"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", help="write the rows here")
    ap.add_argument("--cap", type=float, default=0.30, help="stop when this many USD were spent (the cost the code itself estimates)")
    ap.add_argument("--scope", choices=["safety_look", "full"], help="only this scope")
    ap.add_argument("--only", type=int, nargs="+", help="run only these case numbers (a re-run of what changed)")
    ap.add_argument("--report", help="print the tables of a saved run, no call")
    a = ap.parse_args()
    if a.report:
        report(json.load(open(a.report, encoding="utf-8")))
    else:
        run(a)


if __name__ == "__main__":
    main()
