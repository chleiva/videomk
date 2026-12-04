#!/usr/bin/env python3
"""Writes frontend/src/lib/understood.fixture.json: REAL answers of the server code for the web tests and the browser check of AI flow slice 5 (docs/UNDERSTOOD_LINES.md).
The `understood` lists are what `common/understood.lines` returns for the requests below (keyword reading, no model); the `delivery` lists are what `common/delivery.view`
returns for records built by `common/delivery.build` from the same briefs and invented plan notes. No model, no AWS, USD 0. Run again after a wording change:
    python backend/scripts/understood_fixture.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
os.environ.setdefault("VIDEO_LANGUAGES", "en,es,fr,de,it,pt,nl,pl,fi")

from common import creative_brief as cb, delivery, understood  # noqa: E402

FLAGS = {"whiteboard": True, "cartoon": True, "presenters": True}
REQUESTS = {
    "none": {"en": "How tides work, explained for a school newsletter", "es": "Cómo funcionan las mareas, para el boletín del colegio"},
    "one": {"en": "How tides work. No music please.", "es": "Cómo funcionan las mareas, sin música por favor."},
    "four": {"en": "Explain photosynthesis for kids. No music, no captions, plain white background, top 5 tips.",
             "es": "Explica la fotosíntesis para niños. Sin música, sin subtítulos, fondo blanco liso, 5 consejos."},
    "offer": {"en": "How tides work, for TikTok. No music please.", "es": "Cómo funcionan las mareas, para TikTok. Sin música por favor."},
    "mixed": {"en": "The life of Marie Curie as a cartoon. No music, no narration, for TikTok.", "es": "La vida de Marie Curie en dibujos animados. Sin música, sin narración, para TikTok."},
    "setting": {"en": "Explain taxes, with subtitles please", "es": "Explica los impuestos, con subtítulos por favor"},
}
FORMS = {"setting": {"captions": False}}


def _record(prompt, plan, notes, grounding):
    brief = cb.resolve(prompt, {}, flags=FLAGS)
    return delivery.build(event={}, plan=plan, warnings=notes, info={"grounding": grounding}, brief_entries=cb.delivery_entries(brief, plan))


def main():
    cb.use(True)
    out = {"note": "Made by backend/scripts/understood_fixture.py from the server code. Never edit by hand.", "understood": {}, "delivery": {}}
    for name, by in REQUESTS.items():
        out["understood"][name] = {loc: {"prompt": text, "options": FORMS.get(name, {}), "understood": understood.lines(text, FORMS.get(name, {}), loc, app_locale=loc, flags=FLAGS)} for loc, text in by.items()}
    title = [{"scene": {"type": "title"}}]
    as_asked = _record("How tides work. No music, no captions, plain white background", {"music": None, "captions": False, "theme": "paper", "beats": title}, [], {"checked": 1, "unchecked": 0})
    adapted = _record("The life of Marie Curie as a whiteboard video, top 5 moments, no music", {"music": None, "captions": True, "beats": title * 3, "look": {"applied": "real"}},
                      [delivery.note("scene_replaced", "beat 1: scene replaced (chart: bad data)", scene=1, asked="chart")], {"checked": 3, "unchecked": 0})
    info = [{"field": "facts", "status": "not_checked", "reason": "fact_check_off"}]
    for name, rec in (("as_asked", as_asked), ("adapted", adapted), ("info_only", info)):
        out["delivery"][name] = {loc: delivery.view({"status": "COMPLETE", "delivery": delivery.dumps(rec)}, loc) for loc in ("en", "es")}
    out["delivery"]["none"] = {"en": {}, "es": {}}
    path = os.path.join(HERE, "..", "..", "frontend", "src", "lib", "understood.fixture.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("wrote", os.path.normpath(path))


if __name__ == "__main__":
    main()
