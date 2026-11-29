"""Builds the recorded producer answers of tests/test_v3_treatment.py (no model, no network, USD 0.00). The shape is the real one (engine/v3/schemas.treatment_schema); the content is written by hand
for the EN 3-minute vaccine video of build_fixtures.py (notes with one random page the producer drops), a 12-minute staged video (8 sections, one per outline section) and a video of the person's own
photos and clips with two voices. Run from backend/: `python3 tests/fixtures/v3/build_treatment_fixtures.py`; the JSON files next to it are its output and are committed.

Each file: {"request": {...}, "notes": "...", "treatment": {...}}. (`live_en_3min_treatment.json` is not built here: it is the recorded live answer.)"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def sec(heading, purpose, points, sources, voices=("narrator",), media=(), share=25):
    return {"heading": heading, "purpose": purpose, "points": list(points), "sources": list(sources), "voices": list(voices), "media": [{"id": i, "shows": s} for i, s in media], "share": share}


NOTES_EN = ("## Vaccine\nA vaccine trains the immune system to recognise a pathogen without causing the disease. Smallpox was declared eradicated by the WHO in 1980. Edward Jenner introduced vaccination in 1796. "
            "Measles needs about 95 percent coverage for herd immunity.\n\n## Smallpox\nSmallpox killed an estimated 300 million people in the 20th century.\n\n"
            "## Vacca (disambiguation)\nVacca is a Latin word for cow. Vacca may also refer to a surname, a village in Italy and a 1990s pop band.")

EN = {
    "request": {"prompt": "How vaccines work", "minutes": 3.0, "options": {}},
    "notes": NOTES_EN,
    "treatment": {
        "promise": "Show how a harmless piece of a germ teaches the body to beat the real one, and why that idea wiped out smallpox.",
        "audience": "A curious adult with no biology background, who should leave able to explain a vaccine to a friend.",
        "opening": "Smallpox killed an estimated 300 million people in the 20th century and was declared eradicated by the WHO in 1980: what made the difference?",
        "ending": "Back to smallpox: the same idea protects people today, and about 95 percent coverage stops measles for everyone, including those who cannot be vaccinated.",
        "voices": [{"id": "narrator", "role": "narrator", "says": "tells the whole story in plain words"}],
        "sections": [
            sec("From 300 million deaths to none", "Hook the viewer with the scale of smallpox and its end.", ["Smallpox killed an estimated 300 million people in the 20th century.", "The WHO declared it eradicated in 1980."], ["Smallpox", "Vaccine"], share=15),
            sec("What the immune system does", "Explain the fight a germ meets, so the vaccine idea lands.", ["A germ gets in, a white blood cell spots it, antibodies are built to match it, memory cells remember it.", "The first meeting is slow, which is when people get sick."], ["Vaccine"], share=30),
            sec("What a vaccine teaches", "Show that a harmless piece of the germ trains the body without the disease.", ["A vaccine trains the immune system to recognise a pathogen without causing the disease.", "Edward Jenner introduced vaccination in 1796."], ["Vaccine"], share=30),
            sec("Why many people matter", "Close on herd immunity and the payoff of the opening.", ["Measles needs about 95 percent coverage for herd immunity."], ["Vaccine"], share=25),
        ],
        "dropped": [{"item": "The Vacca (disambiguation) page", "why": "a namesake page about a word and a surname, not about vaccines"}],
    },
}

OUTLINE_TITLES = ["A city on seven hills", "From republic to empire", "How an army ruled the world", "Roads, ports and grain", "Life for ordinary Romans", "The crisis of the third century", "A divided empire", "The fall and what stayed"]
STAGED = {
    "request": {"prompt": "The history of the Roman Empire", "minutes": 12.0, "options": {}},
    "notes": "## Roman Empire\nThe Roman Empire lasted from 27 BC to 476 AD in the west.",
    "treatment": {
        "promise": "Explain how a city on seven hills ruled the Mediterranean for five centuries and why it fell, through its army, its roads and its people.",
        "audience": "A general viewer who knows the name Rome and little else.",
        "opening": "Start with the date 476 AD, the end of the Western empire, and ask how it had lasted since 27 BC.",
        "ending": "End on what stayed after 476: roads, law and language, the answer to the opening question.",
        "voices": [{"id": "narrator", "role": "narrator", "says": "tells the whole history"}],
        "sections": [sec(t, f"Cover {t.lower()} in the story of the empire.", [f"The key fact of {t.lower()}.", f"One example from {t.lower()}."], ["Roman Empire"], share=12.5) for t in OUTLINE_TITLES],
        "dropped": [],
    },
}

OWN = {
    "request": {"prompt": "Our week in Lisbon, told as an interview with my grandmother who lived there as a girl", "minutes": 1.0, "options": {}},
    "notes": "",
    "treatment": {
        "promise": "A grandchild asks his grandmother what Lisbon was like when she was a girl, and the week's photos and videos answer.",
        "audience": "The family.",
        "opening": "The grandchild asks one question: what did this street look like when you were small?",
        "ending": "The grandmother says what has not changed, over the last photo.",
        "voices": [{"id": "ana", "role": "the grandmother", "says": "remembers the streets, the tram and the food"}, {"id": "leo", "role": "the grandchild, who interviews", "says": "asks what each picture brings back"}],
        "sections": [
            sec("The street", "The question and the first memory.", ["Leo asks what the street looked like when Ana was small.", "Ana remembers the tram bells."], [], voices=("leo", "ana"), media=[("P1", "the arrival in the city"), ("V1", "the tram climbing the hill, with its own sound")], share=60),
            sec("What stayed", "The closing answer.", ["Ana says the light on the river is the same."], [], voices=("ana",), media=[("P2", "the sunset over the river"), ("P9", "a photo the person does not have")], share=40),
        ],
        "dropped": [],
    },
}

for name, d in (("treatment_en_3min", EN), ("treatment_staged_12min", STAGED), ("treatment_own_media", OWN)):
    with open(os.path.join(HERE, name + ".json"), "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print("wrote", name)
