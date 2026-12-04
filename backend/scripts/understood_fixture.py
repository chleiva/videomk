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

from common import creative_brief as cb, delivery, script_mode as sm, understood  # noqa: E402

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
    # slice 7, script mode (docs/SCRIPT_MODE.md): the lines the review adds from the price's own decision (common/understood.with_script over common/script_mode.decide)
    script = {"en": ("Our bakery opened in 1998 with one oven and a borrowed table. Every morning at four, Maria lit the fire and kneaded the dough by hand. The first customers were "
                     "the night nurses from the hospital across the street. They told their friends, and their friends told theirs. Today we bake two thousand loaves a day, but the "
                     "recipe has not changed. Flour, water, salt and time. Come and taste the difference this weekend. We will be waiting for you with a warm loaf."),
              "es": ("Hola a todos y bienvenidos de nuevo. Hoy les quiero contar cómo empezó nuestra panadería. Mi abuelo llegó a Madrid en 1962 con una maleta y una receta. "
                     "Durante diez años trabajó de noche en un horno ajeno. Cuando por fin abrió su propio local, solo vendía tres tipos de pan. Los vecinos hacían cola antes de que "
                     "saliera el sol. Hoy seguimos usando la misma masa madre. Pasen a probarla este fin de semana, los estaremos esperando.")}
    lead = {"en": "No music. Read this exactly: ", "es": "Sin música. Léelo tal cual: "}
    cases = {"script_ask": (lambda loc: script[loc], "auto"), "script_as_written": (lambda loc: script[loc], "as_written"), "script_words": (lambda loc: lead[loc] + script[loc], "auto")}
    for name, (text_of, answer) in cases.items():
        out["understood"][name] = {}
        for loc in ("en", "es"):
            text = text_of(loc)
            d = sm.decide(text, form=answer, on=True)
            opts = {"script_mode": answer} if answer != "auto" else {}
            lines = understood.with_script(understood.lines(text, opts, loc, app_locale=loc, flags=FLAGS, script=True), d.view(), loc, d.evidence)
            out["understood"][name][loc] = {"prompt": text, "options": opts, "understood": lines, "script_mode": d.view()}
    long_d = sm.decide("Read this exactly: " + " ".join([script["en"]] * 30), on=True)
    out["understood"]["script_too_long"] = {loc: {"prompt": "(a 30-paragraph text)", "options": {}, "understood": understood.with_script([], long_d.view(), loc, long_d.evidence), "script_mode": long_d.view()} for loc in ("en", "es")}
    title = [{"scene": {"type": "title"}}]
    as_asked = _record("How tides work. No music, no captions, plain white background", {"music": None, "captions": False, "theme": "paper", "beats": title}, [], {"checked": 1, "unchecked": 0})
    adapted = _record("The life of Marie Curie as a whiteboard video, top 5 moments, no music", {"music": None, "captions": True, "beats": title * 3, "look": {"applied": "real"}},
                      [delivery.note("scene_replaced", "beat 1: scene replaced (chart: bad data)", scene=1, asked="chart")], {"checked": 3, "unchecked": 0})
    info = [{"field": "facts", "status": "not_checked", "reason": "fact_check_off"}]
    as_written = delivery.build(event={"script_mode": {"mode": "creator_text", "source": "form"}}, plan={"beats": title * 4, "script_mode": {"mode": "creator_text", "verified": True}},
                                warnings=[], info={"grounding": {"checked": 4, "unchecked": 0}})
    for name, rec in (("as_asked", as_asked), ("adapted", adapted), ("info_only", info), ("script_as_written", as_written)):
        out["delivery"][name] = {loc: delivery.view({"status": "COMPLETE", "delivery": delivery.dumps(rec)}, loc) for loc in ("en", "es")}
    out["delivery"]["none"] = {"en": {}, "es": {}}
    path = os.path.join(HERE, "..", "..", "frontend", "src", "lib", "understood.fixture.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("wrote", os.path.normpath(path))


if __name__ == "__main__":
    main()
