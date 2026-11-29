"""Builds the recorded model answers of tests/test_v3_director.py (no model, no network, USD 0.00). The shapes are the real ones (the BeatSheet and Scenes schemas of engine/v3/stages.py), the
narration is written by hand (the EN and ES explainers, the short, the whiteboard, the cartoon) or composed from sentence banks (the 12-minute staged video, whose text only has to have the right
sizes). Run it from backend/: `python3 tests/fixtures/v3/build_fixtures.py`; the JSON files next to it are its output and are committed.

Each file: {"request": {...what direct() is called with...}, "notes": "...", "outline": {...staged only}, "s1": [one beat sheet per call], "s2": [one scenes answer per call]}"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "lambdas"))
from engine import plan as plan_mod   # noqa: E402  (the counts the fixtures must hit are v2's own)


def w(text):
    return len(text.split())


def beat(narration, scene_type, intent, props, **extra):
    return {"b": {"narration": narration, "scene_type": scene_type, "intent": intent, **extra}, "p": props}


def pack(beats, **head):
    sheet = {"legit": True, "sources_used": [], **head, "beats": [x["b"] for x in beats]}
    scenes = {"beats": [{"n": i + 1, "scene_type": x["b"]["scene_type"], "props": x["p"]} for i, x in enumerate(beats)]}
    return sheet, scenes


def head(title, description, mood="calm", theme="midnight", voices=None, sources_used=None):
    return {"title": title, "description": description, "mood": mood, "theme": theme, "voices": voices or [{"id": "narrator"}], "sources_used": sources_used or ["Vaccine"]}


def img(q, alt=None, **k):
    return {"image_query": q, "alt": alt or q, **k}


# ------------------------------------------------------------------------------------------------------------------------------ EN, 3 minutes, real look
EN = [
    beat("Smallpox killed roughly three hundred million people in the twentieth century. Then it vanished, and the reason fits inside a tiny needle.", "image", "an old photograph of a smallpox ward",
         img("smallpox hospital ward old photograph")),
    beat("The World Health Organization declared smallpox gone in 1980, the only human disease ever wiped out on purpose. One simple idea made that possible.", "stat", "the year smallpox was declared gone",
         {"value": "1980", "label": "smallpox declared gone"}),
    beat("Every day your immune system fights invaders you never notice, from door handles to crowded trains.", "clip", "commuters in a busy train", {"clip_query": "crowded train commuters", "alt": "people on a busy subway"}),
    beat("Here is the fight in four moves. A germ gets in, a white blood cell spots it, antibodies are built to match it, and memory cells remember it for years.", "diagram", "the four moves of an immune response",
         {"title": "How the body fights", "nodes": [{"id": "g", "label": "Germ"}, {"id": "w", "label": "White blood cell"}, {"id": "a", "label": "Antibodies"}, {"id": "m", "label": "Memory cells"}],
          "edges": [["g", "w"], ["w", "a"], ["a", "m"]]}),
    beat("The first time is slow. Meeting a new germ, the body needs days to learn its shape, and that is when people get sick.", "image", "a child resting in bed with a cold",
         img("child resting in bed with a cold")),
    beat("So what is inside a vaccine? A harmless piece of the germ, a little water and salts, and a tiny amount of stabiliser to keep it fresh.", "bullets", "the contents of a vaccine",
         {"heading": "Inside a vaccine", "items": ["A harmless piece of the germ", "Water and salts", "A tiny amount of stabiliser"]}),
    beat("No live disease is needed. The body sees the harmless piece, treats it as an enemy, and builds its defences in a quiet week.", "clip", "a quiet laboratory", {"clip_query": "scientist working in laboratory", "alt": "researcher with a microscope"}),
    beat("Look at measles in the United States. In 1960 there were hundreds of thousands of cases, by 1980 far fewer, and by 2000 almost none.", "chart", "measles cases falling over time",
         {"kind": "bar", "title": "US measles cases", "labels": ["1960", "1980", "2000"], "values": [441, 13.5, 0.1], "unit": "k"}),
    beat("Then comes the real meeting. Months later the real germ arrives, and your memory cells answer in hours instead of days.", "image", "a nurse preparing a syringe", img("nurse preparing a vaccine syringe")),
    beat("The idea is old. Jenner's first vaccine came in 1796, Pasteur's rabies vaccine in 1885, Salk's polio vaccine in 1955, and smallpox declared gone in 1980.", "timeline", "four milestones of vaccination",
         {"title": "Milestones", "events": [{"date": "1796", "label": "Jenner's first vaccine"}, {"date": "1885", "label": "Pasteur's rabies vaccine"}, {"date": "1955", "label": "Salk's polio vaccine"},
                                           {"date": "1980", "label": "Smallpox declared gone"}]}),
    beat("But one person's shield also protects others. When enough people are immune, a germ runs out of hosts.", "image", "a crowd of people in a city square",
         img("crowd of people in a city square")),
    beat("For measles about ninety-five percent of people need protection to stop it spreading, which is why a high rate matters so much.", "stat", "the protection rate needed for measles",
         {"value": "95%", "label": "protected to stop measles"}),
    beat("Side effects are real but usually mild, a sore arm or a day of tiredness. Serious reactions are rare and are tracked closely.", "image", "a person rubbing their upper arm", img("person rubbing sore upper arm")),
    beat("Behind every vaccine are years of trials with thousands of volunteers, checked again and again before a dose reaches a clinic.", "clip", "researchers reviewing data", {"clip_query": "doctors reviewing papers at a desk", "alt": "medical team in a meeting"}),
    beat("From Boston to Delhi, nurses now give billions of doses a year in clinics, schools and pop-up tents.", "gallery", "vaccination in different places",
         {"image_queries": ["nurse vaccinating child in Boston clinic", "school vaccination day in Delhi", "pop-up vaccination tent"], "alt": "vaccination around the world"}),
    beat("Not every vaccine is a perfect lock. Some, like the flu shot, need updating every year because the virus keeps changing its coat.", "image", "flu virus under a microscope", img("influenza virus electron microscope")),
    beat("To remember: a vaccine shows your body a harmless picture of the enemy, and your memory cells keep the lesson.", "image", "a family walking together",
         img("family walking together in a park")),
    beat("So the next time you roll up your sleeve, remember that it is a rehearsal for a fight your body will win.", "image", "a sleeve rolled up for a shot", img("rolled up sleeve before vaccination")),
]
EN_NOTES = ("## Vaccine\nA vaccine trains the immune system to recognise a pathogen without causing the disease. Smallpox was declared eradicated by the WHO in 1980. Edward Jenner introduced vaccination in 1796. "
            "Measles needs about 95 percent coverage for herd immunity.\n## Smallpox\nSmallpox killed an estimated 300 million people in the 20th century.")


# ------------------------------------------------------------------------------------------------------------------------------ ES, 3 minutes, real look
ES = [
    beat("La viruela mató a unos trescientos millones de personas en el siglo veinte. Luego desapareció, y la razón cabe dentro de una aguja diminuta.", "image", "una fotografía antigua de una sala de viruela",
         img("smallpox hospital ward old photograph", "sala de hospital antigua")),
    beat("La OMS declaró erradicada la viruela en 1980, la única enfermedad humana eliminada a propósito. Una idea sencilla lo logró.", "stat", "el año en que se erradicó la viruela",
         {"value": "1980", "label": "viruela erradicada"}),
    beat("Cada día tu sistema inmune combate invasores que ni notas, desde un pomo de puerta hasta un tren lleno de gente.", "clip", "pasajeros en un tren lleno",
         {"clip_query": "crowded train commuters", "alt": "people on a busy subway"}),
    beat("Así es la pelea. Entra un germen, un glóbulo blanco lo detecta, se fabrican anticuerpos a su medida y las células de memoria lo recuerdan durante años.", "diagram", "los cuatro pasos de la defensa",
         {"title": "Cómo se defiende el cuerpo", "nodes": [{"id": "g", "label": "Germen"}, {"id": "w", "label": "Glóbulo blanco"}, {"id": "a", "label": "Anticuerpos"}, {"id": "m", "label": "Células de memoria"}],
          "edges": [["g", "w"], ["w", "a"], ["a", "m"]]}),
    beat("La primera vez es la lenta. Ante un germen nuevo, el cuerpo necesita días para aprender su forma, y justo entonces la gente enferma.", "image", "un niño en cama con fiebre", img("child resting in bed with a cold")),
    beat("¿Qué lleva una vacuna? Un trozo inofensivo del germen, un poco de agua y sales, y una pizca de estabilizante para que se conserve fresca.", "bullets", "el contenido de una vacuna",
         {"heading": "Dentro de una vacuna", "items": ["Un trozo inofensivo del germen", "Agua y sales", "Una pizca de estabilizante"]}),
    beat("No hace falta una enfermedad real. El cuerpo ve el trozo inofensivo, lo trata como enemigo y construye sus defensas en una semana tranquila.", "clip", "un laboratorio tranquilo",
         {"clip_query": "scientist working in laboratory", "alt": "researcher with a microscope"}),
    beat("Mira el sarampión en Estados Unidos. En 1960 hubo cientos de miles de casos, en 1980 muchos menos, y en 2000 casi ninguno.", "chart", "los casos de sarampión bajando",
         {"kind": "bar", "title": "Casos de sarampión en EE. UU.", "labels": ["1960", "1980", "2000"], "values": [441, 13.5, 0.1], "unit": "k"}),
    beat("Después llega el encuentro de verdad. Meses más tarde aparece el germen real, y tus células de memoria responden en horas en lugar de días.", "image", "una enfermera preparando una jeringa",
         img("nurse preparing a vaccine syringe")),
    beat("La primera vacuna de Jenner llegó en 1796, la de la rabia de Pasteur en 1885, la de la polio de Salk en 1955, y la viruela quedó erradicada en 1980.", "timeline", "cuatro hitos de la vacunación",
         {"title": "Hitos", "events": [{"date": "1796", "label": "Primera vacuna de Jenner"}, {"date": "1885", "label": "Vacuna de la rabia de Pasteur"}, {"date": "1955", "label": "Vacuna de la polio de Salk"},
                                      {"date": "1980", "label": "Viruela erradicada"}]}),
    beat("Pero el escudo de una persona también protege a otras. Con suficiente gente inmune, el germen se queda sin huéspedes.", "image", "gente en una plaza",
         img("crowd of people in a city square")),
    beat("Para frenar el sarampión hace falta proteger a cerca del noventa y cinco por ciento de la gente, por eso importa tanto.", "stat", "la cobertura necesaria",
         {"value": "95%", "label": "protegidos para frenar el sarampión"}),
    beat("Los efectos secundarios existen pero suelen ser leves, un brazo dolorido o un día de cansancio. Las reacciones graves son raras.", "image", "una persona tocándose el brazo",
         img("person rubbing sore upper arm")),
    beat("Detrás de cada vacuna hay años de ensayos con miles de voluntarios, revisados muchas veces antes de que llegue una dosis.", "clip", "médicos revisando datos",
         {"clip_query": "doctors reviewing papers at a desk", "alt": "medical team in a meeting"}),
    beat("De Boston a Delhi, las enfermeras ponen hoy miles de millones de dosis al año en clínicas, escuelas y carpas improvisadas.", "gallery", "vacunación en distintos lugares",
         {"image_queries": ["nurse vaccinating child in Boston clinic", "school vaccination day in Delhi", "pop-up vaccination tent"], "alt": "vacunación en el mundo"}),
    beat("No toda vacuna es una cerradura perfecta. Algunas, como la de la gripe, se actualizan cada año porque el virus cambia de abrigo.", "image", "el virus de la gripe", img("influenza virus electron microscope")),
    beat("Para recordar: una vacuna muestra a tu cuerpo un retrato inofensivo del enemigo, y tus células de memoria guardan la lección.", "image", "una familia paseando",
         img("family walking together in a park")),
    beat("Así que la próxima vez que te arremangues, recuerda que es un ensayo para una pelea que tu cuerpo va a ganar.", "image", "una manga arremangada", img("rolled up sleeve before vaccination")),
]


# ------------------------------------------------------------------------------------------------------------------------------ TikTok, 30 seconds, 9:16
TIKTOK = [
    beat("Your cat is not just happy when it purrs. It is healing itself, because that low hum vibrates at the frequency bones like.", "clip", "a cat purring on a lap", {"clip_query": "cat purring on lap", "alt": "close up of a cat"}),
    beat("A purr hums at twenty-five to fifty hertz, the range doctors use to speed up bone repair.", "stat", "the purr frequency", {"value": "25-50 Hz", "label": "the healing range of a purr"}),
    beat("So when your cat climbs on you at three in the morning, it is giving you a free repair session.", "image", "a cat asleep on a person", img("cat sleeping on a person in bed")),
]
TIKTOK_NOTES = "## Purr\nCats purr at frequencies between 25 and 150 Hz. Frequencies of 25 to 50 Hz are associated with bone healing."


# ------------------------------------------------------------------------------------------------------------------------------ whiteboard, 1 minute, 9:16 (the narration and boards are a saved v2 plan)
def whiteboard():
    plan = json.load(open(os.path.join(HERE, "..", "whiteboard_plans", "vaccine_es_916_qa_2026-11-28.json"), encoding="utf-8"))
    beats = []
    for b in plan["beats"]:
        items = b["scene"]["props"]["items"]
        title = next((i["write"] for i in items if i.get("write")), "la vacuna")
        beats.append({"b": {"narration": b["narration"], "scene_type": "whiteboard", "intent": f"el tablero de {title}"}, "board": {"board": b["scene"]["props"].get("board", "new"), "items": items}})
    return beats


# ------------------------------------------------------------------------------------------------------------------------------ cartoon, 2 minutes, one presenter
CARTOON = [
    ("Hello, explorers! Today we ask a big question: why is the sky blue? Let's find out together!", {"heading": "Why is the sky blue?"}),
    ("Sunlight looks white, but it is secretly every colour at once, like a rainbow squeezed into a single beam.", {"heading": "Sunlight", "points": ["Looks white", "Is every colour"]}),
    ("When that beam enters the air, it bumps into tiny gas molecules, much smaller than a grain of dust, floating all around us.", {"heading": "Tiny molecules"}),
    ("Red light slides past them almost untouched, but blue light gets knocked around in every direction, again and again.", {"heading": "Red and blue", "points": ["Red goes straight", "Blue scatters"]}),
    ("Scientists call this scattering, and blue scatters about ten times more than red, so blue reaches your eyes from the whole sky.", {"heading": "Scattering", "chart": {"labels": ["Red", "Blue"], "values": [1, 10], "unit": "x"}}),
    ("Now picture the sky at sunset. The light has to travel through much more air, so most of the blue is scattered away before it reaches you.", {"heading": "Sunset"}),
    ("What is left are the oranges and reds, which is why the evening sky can look like it is on fire.", {"heading": "Oranges and reds", "points": ["Blue is gone", "Red remains"]}),
    ("You might wonder why the sky is not violet, since violet scatters even more. Our eyes are simply less sensitive to it.", {"heading": "Why not violet?"}),
    ("On the Moon there is no air at all, so there is nothing to scatter the light, and the sky is black even at noon.", {"heading": "The Moon", "points": ["No air", "Black sky"]}),
    ("Other planets have other skies. Mars has a butterscotch sky, because its thin air is full of fine reddish dust.", {"heading": "Mars"}),
    ("So the next time you look up, remember that you are seeing sunlight bounce off the air itself, one tiny molecule at a time.", {"heading": "Look up!"}),
    ("That is the secret of the blue sky. Thank you for exploring with me, and see you next time. Goodbye, friends!", {"heading": "Goodbye!"}),
]


# ------------------------------------------------------------------------------------------------------------------------------ staged, 12 minutes
SUBJECTS = ["Augustus", "the Senate", "a legion in Gaul", "the grain fleet", "Trajan", "a merchant in Ostia", "the Praetorian Guard", "Hadrian", "a farmer near Capua", "the engineers of Rome"]
ACTIONS = ["raised the taxes on the eastern provinces", "built a new road across the Alps", "paid the soldiers a bonus in silver", "opened the granaries to the poor", "rebuilt the harbour after a storm",
           "sent an envoy to negotiate a border treaty", "repaired the aqueduct that fed the capital", "reorganised the army into smaller units", "freed a thousand captives after a victory", "doubled the watch on the northern wall"]
RESULTS = ["which kept the city fed for a generation", "and trade doubled within ten years", "so the frontier stayed quiet for decades", "though the costs weighed on the next ruler",
           "and ordinary families felt the difference at the market", "which later historians called the turning point"]
SECTIONS = ["A city on seven hills", "From republic to empire", "How an army ruled the world", "Roads, ports and grain", "Life for ordinary Romans", "The weight of the frontier", "Crisis and division", "What Rome left behind"]


def sentence(k):
    return f"In {27 + 11 * k} BC, {SUBJECTS[k % 10]} {ACTIONS[(k * 3) % 10]}, {RESULTS[(k * 5) % 6]}."


def staged_fixture():
    out = {"sections": [], "s1": [], "s2": []}
    k = 0
    for si, title in enumerate(SECTIONS):
        beats = []
        for j in range(9):
            text = sentence(k)
            k += 1
            while w(text) < 21:
                text = text[:-1] + ", and that mattered."
            t = ["image", "clip", "stat", "image", "quote", "image", "clip", "image", "stat"][j]
            if t == "image":
                p = img(f"roman {SUBJECTS[k % 10].lower()} {j} illustration")
            elif t == "clip":
                p = {"clip_query": f"ancient ruins landscape {j}", "alt": f"ruins {j}"}
            elif t == "stat":
                p = {"value": f"{10 + k}%", "label": f"of section {si + 1} point {j}"}
            else:
                p = {"text": f"Rome was not built in a day, section {si + 1}", "attribution": "Proverb"}
            beats.append(beat(text, t, f"scene {si + 1}.{j + 1}", p))
        sheet, scenes = pack(beats, sources_used=["Roman Empire"])
        sheet = {"legit": True, "sources_used": ["Roman Empire"], "beats": sheet["beats"]}
        out["s1"].append(sheet)
        out["s2"].append(scenes)
        out["sections"].append({"title": title, "goal": f"Explain {title.lower()} with concrete examples.", "key_points": ["the key people", "the numbers", "the consequences"], "queries": [f"roman empire {title.lower()}"],
                                "minutes": 1.5})
    out["outline"] = {"legit": True, "title": "How Rome ruled the world", "description": "The rise, the rule and the fall of the Roman Empire. A story told through its roads, armies and ordinary people.",
                      "mood": "calm", "theme": "sunrise", "voices": [{"id": "narrator"}], "sections": out["sections"]}
    return out


def write(name, request, notes, s1, s2, **extra):
    data = {"request": request, "notes": notes, "s1": s1, "s2": s2, **extra}
    with open(os.path.join(HERE, name + ".json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    words = sum(w(b["narration"]) for sh in s1 for b in sh["beats"])
    print(f"{name}: {sum(len(sh['beats']) for sh in s1)} beats, {words} words")


def main():
    sheet, scenes = pack(EN, **head("How vaccines work: the rehearsal inside your body", "Vaccines teach your immune system to beat a germ before it attacks. A short story from smallpox to the shot in your arm.", "calm", "midnight"))
    write("en_3min", {"prompt": "How vaccines work", "minutes": 3.0, "options": {}}, EN_NOTES, [sheet], [scenes])
    sheet, scenes = pack(ES, **head("Cómo funcionan las vacunas: el ensayo dentro de tu cuerpo", "Las vacunas enseñan a tu sistema inmune a vencer un germen antes de que ataque. Un viaje de la viruela a la inyección en tu brazo.", "calm", "midnight"))
    write("es_3min", {"prompt": "Cómo funcionan las vacunas", "minutes": 3.0, "options": {}, "language": "es"}, EN_NOTES, [sheet], [scenes])
    sheet, scenes = pack(TIKTOK, **head("Why your cat's purr heals", "A cat's purr hums at the frequency of bone repair. Here is why that matters to you.", "bright", "sunrise", sources_used=["Purr"]))
    write("tiktok_30s", {"prompt": "Why cats purr", "minutes": 0.5, "options": {"aspect": "9:16", "platform": "tiktok"}}, TIKTOK_NOTES, [sheet], [scenes])
    wb = whiteboard()
    sheet = {"legit": True, **head("Cómo te protege una vacuna", "Una vacuna enseña a tu cuerpo a defenderse. Un tablero con dibujos que lo explica paso a paso.", "calm", "paper"), "beats": [b["b"] for b in wb]}
    write("whiteboard_1min", {"prompt": "Cómo funcionan las vacunas, en un tablero blanco", "minutes": 1.0, "options": {"aspect": "9:16", "look": "whiteboard"}, "language": "es"}, EN_NOTES, [sheet],
          [{"beats": [{"beat": i + 1, "board": b["board"]["board"], "items": b["board"]["items"]} for i, b in enumerate(wb)]}])
    cb = [beat(t, "presenter", p["heading"], p) for t, p in CARTOON]
    sheet, scenes = pack(cb, **head("Why the sky is blue", "A friendly fox explains why the sky is blue. Light, air and a little scattering.", "bright", "sunrise", voices=[{"id": "fox"}], sources_used=["Rayleigh scattering"]))
    write("cartoon_2min", {"prompt": "Why the sky is blue, explained by a fox", "minutes": 2.0, "options": {"look": "cartoon", "cast": ["fox"]}}, "## Rayleigh scattering\nBlue light is scattered by air molecules about ten times more than red light.",
          [sheet], [scenes])
    st = staged_fixture()
    write("staged_12min", {"prompt": "The history of the Roman Empire", "minutes": 12.0, "options": {}}, "## Roman Empire\nThe Roman Empire lasted from 27 BC to 476 AD in the west.", st["s1"], st["s2"], outline=st["outline"])


if __name__ == "__main__":
    main()
