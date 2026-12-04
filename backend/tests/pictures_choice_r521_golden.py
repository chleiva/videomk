"""R521: the KNOB-OFF GOLDEN of the picture choice. `snapshot()` hashes what the planner, the brief, the record and the price produce for the recorded fixtures (the AI-news video
292666c3 of R516, Silk Road R510 / R490, Apollo 11 R464), with the run's knobs exactly as those videos had them (no `pictures_choice_on`).

The committed fixture (tests/fixtures/pictures_choice_r521/knob_off_golden.json) was made by running THIS file against the code before R521 (`git archive` of origin/main 970169ea,
backend/lambdas only, in a scratch folder):

    python tests/pictures_choice_r521_golden.py <that lambdas folder> > tests/fixtures/pictures_choice_r521/knob_off_golden.json

and tests/test_pictures_choice_r521.py recomputes it on today's code: equal = the knob off is byte for byte what it was. Only APIs that exist on both sides are used. Offline, USD 0.
"""
import copy
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FX = os.path.join(HERE, "fixtures")
DOCS = os.path.join(HERE, "..", "..", "docs", "eval_video_ai_news_r516")
AI_NEWS_PROMPT = ("Explain everything that is happening to AI, you know, check where is the direction for the next upcoming weeks and months. What is new, how AI is shaping the work of people, "
                  "how AI is shaping the jobs, everything.")
PROMPTS = (AI_NEWS_PROMPT, AI_NEWS_PROMPT + " With lots of photos please.", "The history of the Silk Road, no pictures, only text please.",
           "How cats purr, sin fotos por favor", "Use real photos of London for a video about the housing market")


def _h(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def ai_news_sheet():
    ck = json.load(open(os.path.join(DOCS, "v3_checkpoint_292666c3.json")))
    return [json.loads(v["text"]) for v in ck["replies"].values() if v["stage"] == "s1+retry"][0]


def plans():
    out = {"ai_news": json.load(open(os.path.join(DOCS, "plan_r1_292666c3.json")))}
    for name, path in (("silk_r510", "qa_r510/silkroad_r510.json"), ("silk_r490", "qa_r490/silkroad_r490.json"), ("apollo_r464", "qa_r464/apollo_r464.json")):
        out[name] = json.load(open(os.path.join(FX, path)))["plan"]
    return out


def sheet_of(plan):
    return {"legit": True, "title": plan.get("title") or "T", "description": plan.get("description") or "", "mood": "calm", "theme": "midnight", "voices": [{"id": "narrator"}], "sources_used": [],
            "beats": [{"narration": b.get("narration") or "", "scene_type": (b.get("scene") or {}).get("type") or "title", "intent": "x"} for b in plan["beats"]]}


def snapshot(extra_knobs=None):
    from common import ai_knobs, creative_brief, look_choice
    from engine import art_direction
    from engine.v3 import stages
    from engine.v3 import prompts as P

    out = {}
    pl = plans()
    for name, plan in pl.items():
        ai_knobs.set({**(plan.get("ai") or {}), **(extra_knobs or {})})
        web = name == "ai_news"
        aspect = (plan.get("frame") or {}).get("aspect") or "16:9"
        skills = plan.get("skills") or ["history-story"]
        for vis in (False, True):
            case = P.case_from_v2(direction=art_direction.Direction("footage"), options={"aspect": aspect}, minutes=1.0, allow_clips=not web, max_images_per_minute=14.0, language="en")
            run = stages.Run(calls=stages.Calls(None, stages.Ledger()), case=case, language="en", topic=AI_NEWS_PROMPT if web else (plan.get("title") or ""), options={"aspect": aspect},
                             skill_ids=skills, rate=14.0, visual_topic=True if vis else None, allow_clips=not web, minutes=1.0)
            unit = stages.Unit(minutes=1.0, notes="Some notes about the topic.")
            bs = stages.s1_prompt(run, unit)
            out[f"{name}.v{int(vis)}.menu"] = _h(P.scene_menu(case))
            out[f"{name}.v{int(vis)}.guide"] = _h(P.genre_guide(skills, case, visual_topic=True if vis else None))
            out[f"{name}.v{int(vis)}.s1"] = _h([bs.system, bs.user])
            out[f"{name}.v{int(vis)}.schema"] = _h(stages.schema_for(run, unit))
            sheet = ai_news_sheet() if web else sheet_of(plan)
            out[f"{name}.v{int(vis)}.problems"] = _h(stages.sheet_problems(run, unit, copy.deepcopy(sheet)))
        p2 = copy.deepcopy(plan)
        out[f"{name}.measure"] = _h(art_direction.measure(p2, "real"))
        out[f"{name}.enforce"] = _h([art_direction.enforce(p2, art_direction.Direction("footage")), p2.get("look")])
        if plan.get("creative_brief"):
            out[f"{name}.delivery"] = _h(creative_brief.delivery_entries(plan["creative_brief"], plan))
    ai_knobs.set({**(pl["ai_news"].get("ai") or {}), **(extra_knobs or {})})
    creative_brief.use(True)
    for k, pr in enumerate(PROMPTS):
        for opts in ({}, {"look": "real"}, {"aspect": "4:5", "platform": "linkedin"}, {"pictures": "on"}):
            out[f"brief.{k}.{_h(opts)}"] = _h(creative_brief.resolve(pr, opts))
    creative_brief.use(None)
    for body in ({"look": "real"}, {"look": "real", "pictures": "off"}, {"pictures": "on"}, {"ingredients": ["stock_video", "sketch"]}):
        out[f"look_choice.{_h(body)}"] = _h(look_choice.parse(body))
    try:
        import quote_api   # noqa: WPS433 - the price both sides compute (no pictures line with the knob off)
        from common import plans as plans_mod
        cfg = plans_mod.clean_config({})
        out["price.1min"] = _h(quote_api.price_of(1.0, "1080p", None, cfg))
    except Exception as e:   # noqa: BLE001 - recorded, so a missing import shows as a difference, not a silent pass
        out["price.1min"] = "error:" + type(e).__name__
    ai_knobs.set({})
    return out


if __name__ == "__main__":
    lam = os.path.abspath(sys.argv[1])
    sys.path[:0] = [lam, os.path.join(lam, "..")]
    os.environ.pop("PLANS_PICTURES_CHOICE_DEFAULT", None)
    print(json.dumps(snapshot(), indent=1, sort_keys=True))
