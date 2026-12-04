"""R538 (docs/ANIMATION_SETS_BUILD_R538.md): the KNOB-OFF GOLDEN of the two animation sets. `snapshot()` hashes what the look contract, the capabilities, the art direction
(decision, cast, partners, stand backdrops, full-screen scene menu), the Background choice, the Creative Brief, the delivery record and the price produce for a fixed set of
cartoon and Auto requests, with the run's knobs as a QA cartoon video has them (presenter humans and rooms on) and as production has them (all off), and no `animation_sets_on`.

The committed fixture (tests/fixtures/animation_sets_r538/knob_off_golden.json) was made by running THIS file against the code before R538 (origin/main 0853f958, which has the
knob plumbing only and no reader of it):

    python tests/animation_sets_r538_golden.py <that lambdas folder> > tests/fixtures/animation_sets_r538/knob_off_golden.json

and tests/test_animation_sets_r538.py recomputes it on today's code: equal = the knob off is byte for byte what it was. The catalog search is a deterministic stand-in (keyword
overlap over the shipped index, no embedding call). Offline, USD 0.
"""
import hashlib
import json
import os
import sys
import zlib

ENV = {"PRESENTERS": "1", "VECTOR_SCENES": "1", "WHITEBOARD": "1"}
KNOBS = ({}, {"presenter_humans_on": True, "presenter_backdrops_on": True})
PROMPTS = (
    ("kids", "Explain to kids how bees make honey", ["kids-family"], "en"),
    ("business", "How to run a good sales meeting with a new client", ["finance-business"], "en"),
    ("entrepreneurs", "Entrepreneurs explain their formula for a successful startup", ["finance-business", "inspiration-motivation"], "en"),
    ("ocean", "Why the ocean is salty", ["science-wonder"], "en"),
    ("es_cuento", "Un cuento para niños sobre un zorro valiente", ["kids-family"], "es"),
    ("es_empresa", "Cómo preparar una reunión de ventas con un cliente", ["finance-business"], "es"),
    ("animated", "Animated presenters explain our quarterly results to the team", ["finance-business"], "en"),
    ("animated_kids", "Cartoon characters explain to children why we brush our teeth", ["kids-family"], "en"),
    ("de_team", "Animierte Figuren erklären dem Team die neue Strategie", ["finance-business"], "de"),
)
OPTIONS = (
    {},
    {"look": "cartoon"},
    {"look": "cartoon", "cast": ["fox"]},
    {"look": "cartoon", "cast": ["amara"]},
    {"look": "cartoon", "cast": ["amara", "daniel"]},
    {"look": "cartoon", "cast": ["ines"]},
    {"look": "cartoon", "cast": ["fox", "amara"]},
    {"look": "cartoon", "extras": ["board"]},
    {"style": "cartoon"},
    {"presenter": "kenji"},
    {"look": "cartoon", "backdrop": {"id": "meeting_glass", "scene": "meeting_glass_16x9"}},
)
ASPECTS = ("16:9", "9:16", "1:1", "4:5")


def _h(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def fake_search(query, aspect, k):
    """A deterministic stand-in for the Cohere search: the share of the query's words found in an item's id, title, tags and topics, plus a tiny id-based tie-break. Only items the
    shipped index lists for this run (the catalog's own knob filter applies) and that are drawn for the shape."""
    from common import vector_catalog as vc
    from engine import vector_policy
    shape = vector_policy.SCENE_SHAPE.get(aspect, aspect)
    words = {w.strip(".,:;!?()").lower() for w in str(query or "").split() if len(w) > 2}
    out = []
    for it in vc.load_index()["items"]:
        if shape not in (it.get("aspects") or []):
            continue
        hay = " ".join([str(it.get("id")).replace("_", " "), str(it.get("title") or ""), " ".join(it.get("tags") or []), str(it.get("topics") or "")]).lower()
        hit = sum(1 for w in words if w in hay)
        score = round(0.2 + 0.5 * hit / max(1, len(words)) + (zlib.crc32(str(it["id"]).encode()) % 97) / 10000.0, 6)
        out.append({"id": it["id"], "score": score, "title": it.get("title"), "category": it.get("category"), "mood": it.get("mood")})
    out.sort(key=lambda c: (-c["score"], c["id"]))
    return out[:k]


def fake_ask(system, user):
    if "art director" in system:
        return json.dumps({"direction": "footage", "why": "Real pictures."})
    return json.dumps({"fit": True, "kind": "place", "why": "fits", "scene": "a calm place"})


def _direction_rows(out, tag):
    from engine import art_direction
    for name, prompt, skills, lang in PROMPTS:
        for opts in OPTIONS:
            for minutes in (0.5, 1.0):
                for aspect in ("16:9", "9:16"):
                    o = {**opts, "aspect": aspect}
                    key = f"{tag}.dir.{name}.{_h(opts)}.{minutes}.{aspect}"
                    try:
                        d = art_direction.decide(prompt, options=o, skill_ids=skills, minutes=minutes, language=lang, ask=fake_ask)
                        v, w, p = art_direction.policies(d, prompt, options=o, skill_ids=skills, minutes=minutes, expected_beats=8, language=lang, vector_search=fake_search, ask=fake_ask)
                        out[key] = _h([d.summary(), v.summary(), v.backdrop_ids(), p.cast_ids if hasattr(p, "cast_ids") else None, w.allowed])
                    except Exception as e:   # noqa: BLE001 - recorded, so a new error shows as a difference
                        out[key] = "error:" + type(e).__name__
    for cast in (["fox"], ["amara"], ["kenji"], ["ines"], ["owl"], []):
        for n in (1, 2, 3):
            out[f"{tag}.fill.{'-'.join(cast) or 'auto'}.{n}"] = _h(art_direction.fill_cast(cast, n, "How to run a sales meeting", ["finance-business"], "en"))


def snapshot():
    for k, v in ENV.items():
        os.environ[k] = v
    from common import ai_knobs, creative_brief, delivery, look_choice, stage_background
    from common import vector_catalog as vc
    out = {}
    for i, knobs in enumerate(KNOBS):
        ai_knobs.set(knobs)
        vc.load_index.cache_clear()
        _direction_rows(out, f"k{i}")
    ai_knobs.set({"presenter_humans_on": True, "presenter_backdrops_on": True})
    humans = ("amara", "elena", "daniel", "kenji", "samuel")
    for body in OPTIONS + ({"look": "cartoon", "cast_set": "presenters"}, {"cast_set": "cartoon"}, {"look": "real", "cast_set": "cartoon"}, {"look": "auto"}, {"look": "presenters"},
                           {"look": "characters", "cast": ["owl", "bear"]}):
        for extra in (None, humans):
            try:
                got = look_choice.parse(body, extra)
            except look_choice.Invalid as e:
                got = "invalid:" + str(e)
            out[f"look_choice.{_h(body)}.{extra is not None}"] = _h(got)
    for cfg in ({}, {"stage_background_on": True}, {"stage_background_on": True, "custom_background_on": True}):
        for loc in ("en", "es", "ko", "ja"):
            out[f"backdrop.cap.{_h(cfg)}.{loc}"] = _h(stage_background.capabilities(loc, cfg))
        for raw in ("office_bright", "forest", "auto", {"id": "studio_neutral"}, {"id": "tall_forest_clearing"}, "autumn_forest_path"):
            try:
                got = stage_background.parse({"backdrop": raw}, cfg)
            except stage_background.Invalid as e:
                got = "invalid:" + str(e)
            out[f"backdrop.parse.{_h(cfg)}.{_h(raw)}"] = _h(got)
    for base in stage_background.BACKDROPS:
        for aspect in ASPECTS:
            out[f"backdrop.catalog_id.{base}.{aspect}"] = stage_background.catalog_id(base, aspect)
    members = [{"id": c, "name": c.title(), "role": "r", "thumbnail": None} for c in look_choice.CAST_IDS + humans]
    f = {"cartoon": True, "whiteboard": True, "presenters": True, "bg_animated": False, "bg_loops": False}
    for loc in ("en", "es"):
        out[f"look_choice.cap.{loc}"] = _h(look_choice.capabilities(loc, members, f=f, aspects=list(ASPECTS), plan_max_seconds=600.0))
    creative_brief.use(True)
    for name, prompt, skills, lang in PROMPTS:
        for opts in OPTIONS:
            out[f"brief.{name}.{_h(opts)}"] = _h(creative_brief.resolve(prompt, opts))
    creative_brief.use(None)
    for look in ({"chosen": "cartoon", "applied": "cartoon", "recipe": "presenter", "by": "you", "why": "x", "reason": None, "cast": ["amara"], "extras": []},
                 {"chosen": "auto", "applied": "real", "recipe": "footage", "by": "auto", "why": "x", "reason": None, "cast": [], "extras": []}):
        for loc in ("en", "es", "ko", "ja"):
            rec = delivery.from_request({"look": "cartoon"}, {"beats": []}, {"look": look})
            out[f"delivery.{_h(look)}.{loc}"] = _h([rec, [delivery.line(e, loc) for e in rec]])
    try:
        import quote_api   # noqa: WPS433 - the price both sides compute
        from common import plans as plans_mod
        cfg = plans_mod.clean_config({})
        out["price.1min.cartoon"] = _h(quote_api.price_of(1.0, "1080p", None, cfg, look="cartoon"))
        out["price.1min"] = _h(quote_api.price_of(1.0, "1080p", None, cfg))
    except Exception as e:   # noqa: BLE001 - recorded, so a missing import shows as a difference, not a silent pass
        out["price.1min"] = "error:" + type(e).__name__
    ai_knobs.set({})
    vc.load_index.cache_clear()
    return out


if __name__ == "__main__":
    lam = os.path.abspath(sys.argv[1])
    sys.path[:0] = [lam, os.path.join(lam, "..")]
    os.environ.pop("PLANS_ANIMATION_SETS_DEFAULT", None)
    print(json.dumps(snapshot(), indent=1, sort_keys=True))
