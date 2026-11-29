"""Deterministic prompt-size harness: runs director.direct with fake model callables (no network, no paid calls) and records every prompt sent.
Usage: python3 measure.py <scenario> ; prints JSON lines {tag, sys_chars, user_chars, max_tokens, effort}."""
import json, os, sys, inspect
sys.path.insert(0, "/tmp/vmk-v3review/backend/lambdas")
os.environ.setdefault("AWS_REGION", "eu-west-1")
for k in ("BG_ANIMATED", "BG_LOOPS", "VECTOR_SCENES", "WHITEBOARD", "PRESENTERS", "POLYGLOT"):
    os.environ.setdefault(k, "1")
os.environ.setdefault("VIDEO_LANGUAGES", "en,es,fr,de,it,pt,nl,pl,fi")
scen = sys.argv[1] if len(sys.argv) > 1 else "explainer3"
OUT = []

from engine import director, research, plan as plan_mod, llm, background, bg_loops  # noqa: E402

NOTES = ("Vaccines train the immune system. " * 200)[:6500]
research.gather_notes = lambda *a, **k: (NOTES, [{"title": "Vaccine", "url": "https://en.wikipedia.org/wiki/Vaccine"}])
try:
    bg_loops.load_index = lambda *a, **k: None
except Exception:
    pass


def tag_of(system: str) -> str:
    s = system.strip().split("\n")[0][:90]
    return s


def small(s, u, n=120, **kw):
    OUT.append({"call": "ask_small(Haiku,low)", "tag": tag_of(s), "sys": len(s.replace(llm.CACHE_BREAK, "")), "user": len(u), "max_tokens": n})
    return ""

PLAN = json.load(open("/tmp/vmk-v3review/backend/short_plan.json"))


def big(s, u, effort=None):
    OUT.append({"call": "ask_big(Sonnet,medium)", "tag": tag_of(s), "sys": len(s.replace(llm.CACHE_BREAK, "")), "user": len(u), "effort": effort,
                "cached_prefix": len(s.split(llm.CACHE_BREAK)[0]) if llm.CACHE_BREAK in s else 0})
    if os.environ.get("DUMP"):
        open(os.environ["DUMP"] + f".{len(OUT)}.sys.txt", "w").write(s.replace(llm.CACHE_BREAK, "\n<<<CACHE_BREAK>>>\n"))
        open(os.environ["DUMP"] + f".{len(OUT)}.user.txt", "w").write(u)
    return json.dumps(PLAN)


SC = {
    "explainer3": dict(prompt="Explain how vaccines train the immune system", minutes=3, options={"platform": "youtube", "aspect": "16:9"}),
    "short30": dict(prompt="Explain how vaccines train the immune system", minutes=0.5, options={"platform": "tiktok", "aspect": "9:16"}),
    "long12": dict(prompt="The history of vaccines from Jenner to mRNA", minutes=12, options={"platform": "youtube", "aspect": "16:9"}),
    "whiteboard3": dict(prompt="Explain how vaccines train the immune system", minutes=3, options={"platform": "youtube", "aspect": "16:9", "look": "whiteboard"}),
    "cartoon3": dict(prompt="Explain how vaccines train the immune system", minutes=3, options={"platform": "youtube", "aspect": "16:9", "look": "cartoon"}),
    "es3": dict(prompt="Explica cómo las vacunas entrenan al sistema inmunitario", minutes=3, options={"platform": "youtube", "aspect": "16:9"}, language="es"),
}[scen]
try:
    r = director.direct(SC["prompt"], minutes=SC["minutes"], ask_small=small, ask_big=big, ask_review=big, language=SC.get("language", "en"), options=SC["options"], region="GB",
                        music_tracks=[{"id": f"track-{i:02d}", "seconds": 150, "energy": 3, "bpm": 92, "description": "Warm acoustic guitar and soft piano, steady and unobtrusive; suits calm explanations, science and everyday topics; gentle build in the middle."} for i in range(40)])
    status = "legit" if r.get("legit") else r.get("reason")
except Exception as e:  # noqa: BLE001
    status = f"EXC {type(e).__name__}: {str(e)[:160]}"
for o in OUT:
    print(json.dumps(o, ensure_ascii=False))
print(json.dumps({"scenario": scen, "status": status, "calls": len(OUT)}))
