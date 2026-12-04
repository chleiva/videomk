#!/usr/bin/env python3
"""R458: build the six TALL cartoon backdrops that are drawn in code, and register them (docs/TALL_BACKDROPS_R458.md). Local, deterministic, free: no model, no network, USD 0.00.

  python backend/scripts/tall_backdrops_r458_build.py            # write the packages, the catalog items, the stand zones and the stage plans
  python backend/scripts/tall_backdrops_r458_build.py --check    # compare the shipped packages with what the code draws (exit 1 when they differ), write nothing
  AWS_PROFILE=qa python backend/scripts/tall_backdrops_r458_build.py --vectors [--dry]   # PAID (about USD 0.004): the two Cohere search vectors of each item that has none yet

What is written:
  * `backend/lambdas/engine/assets/tall_backdrops/<id>/`: `manifest.json`, one SVG per depth layer (the art of scripts/tall_backdrops_r458_art.py), `thumb.jpg` (216 x 384) and `meta.json`.
    The packages ship INSIDE the engine code (25 to 60 KB each): no bucket, no fetch (`engine/scenes/elements/vector_scene.package_folder` looks there first).
  * `common/vector_catalog_index.json`: one item per backdrop (aspect 9:16, also served as the centre crop in 4:5). Until the search vectors exist the item carries
    `"vectors": "pending"` and `keywords`: `vector_catalog.search` scores it by those words (no model), so the planner finds a city street for a city topic today.
  * `common/vector_stand_zones.json` and `common/vector_stage_plans.json`: the flat ground of every backdrop (the lower 40 percent, drawn empty on purpose) and, through
    `vector_stage_build.build`, the feet row, the place of 1 to 4 characters and the board, exactly as for every other backdrop.
Idempotent: the same code gives the same bytes; an item that already has its vectors keeps them.
"""
import argparse
import base64
import datetime
import io
import json
import os
import struct
import sys
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

import tall_backdrops_r458_art as art  # noqa: E402

ASSETS = os.path.join(ROOT, "backend", "lambdas", "engine", "assets", "tall_backdrops")
ZONES = os.path.join(ROOT, "backend", "lambdas", "common", "vector_stand_zones.json")
PLANS = os.path.join(ROOT, "backend", "lambdas", "common", "vector_stage_plans.json")
INDEX = os.path.join(ROOT, "backend", "lambdas", "common", "vector_catalog_index.json")
LEDGER = os.path.join(ROOT, "docs", "vector_catalog_spend.jsonl")
THUMB = (216, 384)
GROUND_TOP = 0.605           # the art's ground begins at art.GY / art.H = 0.589; the zone starts a little below it (fence posts, mooring posts and tree feet end by 0.62, behind the feet row)
AVOID = "news, current events, realistic documentary, tragedy and disaster topics"
USD_IMAGE, USD_TEXT = 0.0006, 0.00002

META: Dict[str, Dict[str, Any]] = {
    "tall_city_street": {
        "title": "City street (vertical)", "category": "city", "mood": "lively", "tags": ["city", "street", "shops", "town", "square", "urban", "vertical"],
        "topics": "city life, shops, business-light, money, work, travel, everyday life",
        "description": "a tall vertical composition: a row of colourful shops with striped awnings on a city street, a pale skyline behind, two street lamps, a wide empty paved square in front",
        "palette": ["#7ab9e3", "#dccfb9", "#e08a62", "#7fb6ae", "#f3dfb0"], "use_for": "explainer, business-light, education, travel, lifestyle, kids",
        "keywords": ["city", "cities", "street", "streets", "town", "urban", "shop", "shops", "store", "stores", "shopping", "market", "downtown", "neighbourhood", "neighborhood",
                     "ciudad", "ciudades", "calle", "calles", "tienda", "tiendas", "barrio", "comercio"]},
    "tall_forest_clearing": {
        "title": "Forest clearing (vertical)", "category": "nature", "mood": "calm", "tags": ["forest", "trees", "path", "clearing", "woods", "nature", "vertical"],
        "topics": "nature, animals, hiking, environment, wellness, stories",
        "description": "a tall vertical composition: a sunny forest clearing between two big trees, a wall of pines and soft mountains behind, an earth path across flat grass in front",
        "palette": ["#8cc8ec", "#86bd5c", "#4f9a58", "#e2c48d", "#8a5a3c"], "use_for": "education, explainer, kids, wellness, travel, storytelling",
        "keywords": ["forest", "forests", "woods", "woodland", "tree", "trees", "trail", "hiking", "wildlife", "nature", "animals", "jungle", "camping",
                     "bosque", "bosques", "arbol", "arboles", "árbol", "árboles", "naturaleza", "sendero", "animales", "selva"]},
    "tall_moon_surface": {
        "title": "Moon surface (vertical)", "category": "science", "mood": "wonder", "tags": ["space", "moon", "planet", "rocket", "stars", "night", "vertical"],
        "topics": "space, planets, astronomy, science, the future, exploration",
        "description": "a tall vertical composition: the flat grey surface of a moon with shallow craters, a small rocket and a habitat dome on the horizon, a ringed planet and stars in a dark sky",
        "palette": ["#232a55", "#b8b3cc", "#f0a868", "#8f8ab0", "#f4f1ea"], "use_for": "education, explainer, kids, science, tech, storytelling",
        "keywords": ["space", "moon", "moons", "planet", "planets", "rocket", "rockets", "astronaut", "astronauts", "galaxy", "universe", "stars", "astronomy", "mars", "saturn", "orbit", "spaceship", "cosmos",
                     "espacio", "luna", "planeta", "planetas", "cohete", "cohetes", "astronauta", "astronautas", "galaxia", "universo", "estrellas", "astronomia", "astronomía", "marte"]},
    "tall_classroom": {
        "title": "Classroom (vertical)", "category": "education", "mood": "friendly", "tags": ["classroom", "school", "library", "books", "interior", "learning", "vertical"],
        "topics": "school, learning, study tips, languages, maths, reading, teaching",
        "description": "a tall vertical composition: a warm classroom wall with a window, a clock, a bookshelf, a globe on a cupboard and bunting, a wide empty wooden floor in front",
        "palette": ["#f6e7c6", "#d9a871", "#c98f58", "#7fb6ae", "#a9d8f2"], "use_for": "education, explainer, kids, lifestyle, tutorial, storytelling",
        "keywords": ["school", "schools", "classroom", "class", "lesson", "lessons", "teacher", "teachers", "student", "students", "study", "studying", "homework", "exam", "exams", "library", "book", "books",
                     "reading", "learn", "learning", "maths", "math", "grammar", "education",
                     "escuela", "colegio", "clase", "clases", "aula", "leccion", "lección", "profesor", "profesora", "maestro", "maestra", "estudiante", "estudiantes", "estudiar", "deberes", "examen",
                     "biblioteca", "libro", "libros", "aprender", "educacion", "educación", "matematicas", "matemáticas"]},
    "tall_harbour_quay": {
        "title": "Harbour quay (vertical)", "category": "travel", "mood": "bright", "tags": ["harbour", "sea", "quay", "boats", "lighthouse", "coast", "vertical"],
        "topics": "the sea, boats, travel, holidays, fishing, coast towns",
        "description": "a tall vertical composition: a stone harbour quay with two mooring posts, blue sea with sailing boats, a lighthouse on a green headland, gulls and a sun in the sky",
        "palette": ["#8fcdf0", "#4a9bd1", "#dccaa6", "#d9534f", "#7fb08a"], "use_for": "travel, explainer, education, lifestyle, kids, storytelling",
        "keywords": ["harbour", "harbor", "port", "quay", "dock", "docks", "pier", "boat", "boats", "ship", "ships", "sailing", "sail", "sailor", "lighthouse", "sea", "seaside", "coast", "fishing", "marina",
                     "puerto", "muelle", "barco", "barcos", "velero", "faro", "mar", "costa", "pesca", "marinero"]},
    "tall_mountain_village": {
        "title": "Mountain village (vertical)", "category": "travel", "mood": "peaceful", "tags": ["mountains", "village", "alps", "meadow", "chalets", "countryside", "vertical"],
        "topics": "mountains, villages, countryside, travel, traditions, seasons, wellness",
        "description": "a tall vertical composition: a small village of chalets and a church under three snowy peaks, pines and green hills, a low wooden fence and a flat flowering meadow in front",
        "palette": ["#86c3ea", "#93c765", "#9fb4d6", "#d9584a", "#f6e6c8"], "use_for": "travel, explainer, education, wellness, lifestyle, kids, storytelling",
        "keywords": ["mountain", "mountains", "village", "villages", "alps", "alpine", "countryside", "valley", "meadow", "farm", "rural", "hills", "peak", "peaks", "snow",
                     "montaña", "montañas", "montana", "montanas", "pueblo", "pueblos", "aldea", "campo", "valle", "prado", "granja", "nieve", "alpes"]},
}
ORDER = list(art.SCENES)
PROVENANCE = {"made_by": "drawn in code: backend/scripts/tall_backdrops_r458_art.py", "model": "none", "source": "original artwork written as SVG shapes for VideoMK; no generated picture, no traced or third-party art",
              "licence": "own work (VideoMK)", "size": [art.W, art.H], "run": "tall-backdrops-r458", "date": "2026-12-04", "review_status": "awaiting the owner's look (contact sheet in test-evidence)"}


def files(sid: str) -> Dict[str, bytes]:
    """Every file of the package of one backdrop except the thumbnail (a JPEG is not compared byte for byte): {name: bytes}."""
    layers = art.SCENES[sid]()
    out: Dict[str, bytes] = {}
    man_layers: List[Dict[str, Any]] = []
    for i, lay in enumerate(layers):
        name = f"{i}_{lay['name']}.svg"
        out[name] = lay["svg"].encode("utf-8")
        man_layers.append({"file": name, "name": lay["name"], "z": lay["z"], **{k: lay[k] for k in ("drift", "sway", "bob") if k in lay}})
    man = {"name": sid, "aspect": [9, 16], "source_size": [art.W, art.H], "layers": man_layers, "motion": {}, "catalog": sid}
    out["manifest.json"] = (json.dumps(man, indent=1) + "\n").encode("utf-8")
    m = META[sid]
    motion = sorted({k for lay in layers for k in ("drift", "sway", "bob") if k in lay})
    meta = {"id": sid, "title": m["title"], "category": m["category"], "mood": m["mood"], "tags": m["tags"], "topics": m["topics"], "description": m["description"], "aspects": ["9:16"],
            "orientation": "tall", "palette": m["palette"], "layers": len(layers), "svg_kb": svg_kb(out), "motion": motion, "sprites": [], "use_for": m["use_for"], "avoid_for": AVOID,
            "keywords": m["keywords"], "provenance": PROVENANCE, "stand": zone(sid)}
    out["meta.json"] = (json.dumps(meta, indent=1, ensure_ascii=False) + "\n").encode("utf-8")
    return out


def svg_kb(pkg: Dict[str, bytes]) -> int:
    return max(1, round(sum(len(b) for n, b in pkg.items() if n.endswith(".svg")) / 1024))


def zone(sid: str) -> Dict[str, Any]:
    """The stand zone: the whole lower part of the picture is flat ground, drawn empty; nothing is a hazard (the scenery ends above the ground line)."""
    return {"usable": True, "native": "9:16", "ground": [[[0.0, GROUND_TOP], [1.0, GROUND_TOP], [1.0, 1.0], [0.0, 1.0]]], "hazards": [],
            "reason": "Drawn in code with a flat empty ground across the lower 40 percent (R458).", "model": "none: the ground is the drawing's own (tall_backdrops_r458_build.py)", "model_capacity": 3}


def flat(sid: str, size=THUMB):
    """The picture of a backdrop with every layer at rest, at `size`."""
    import resvg_py
    from PIL import Image

    out = Image.new("RGBA", size, (0, 0, 0, 255))
    for lay in art.SCENES[sid]():
        png = resvg_py.svg_to_bytes(svg_string=lay["svg"], width=size[0], height=size[1])
        out = Image.alpha_composite(out, Image.open(io.BytesIO(bytes(png))).convert("RGBA").resize(size))
    return out.convert("RGB")


def write_packages() -> None:
    for sid in ORDER:
        folder = os.path.join(ASSETS, sid)
        os.makedirs(folder, exist_ok=True)
        pkg = files(sid)
        for old in os.listdir(folder):
            if old not in pkg and old != "thumb.jpg":
                os.remove(os.path.join(folder, old))
        for name, data in pkg.items():
            with open(os.path.join(folder, name), "wb") as f:
                f.write(data)
        flat(sid, (THUMB[0] * 4, THUMB[1] * 4)).resize(THUMB).save(os.path.join(folder, "thumb.jpg"), "JPEG", quality=88)
        print(f"{sid}: {len(pkg) - 2} layers, {svg_kb(pkg)} KB of SVG")


def register() -> None:
    zones = json.load(open(ZONES, encoding="utf-8"))
    index = json.load(open(INDEX, encoding="utf-8"))
    had = {it["id"]: it for it in index["items"] if it["id"] in META}
    index["items"] = [it for it in index["items"] if it["id"] not in META]
    for sid in ORDER:
        m, pkg = META[sid], files(sid)
        zones["zones"][sid] = zone(sid)
        meta = json.loads(pkg["meta.json"])
        item = {"id": sid, "title": m["title"], "category": m["category"], "mood": m["mood"], "tags": m["tags"], "topics": m["topics"], "aspects": ["9:16"], "palette": m["palette"],
                "layers": meta["layers"], "svg_kb": meta["svg_kb"], "use_for": m["use_for"], "avoid_for": AVOID, "motion": meta["motion"], "kind": "drawn", "keywords": m["keywords"]}
        old = had.get(sid, {})
        if "vi" in old and "vt" in old:
            item["vi"], item["vt"] = old["vi"], old["vt"]
        else:
            item["vectors"] = "pending"
        index["items"].append(item)
    zones["zones"] = dict(sorted(zones["zones"].items()))
    index["items"].sort(key=lambda it: it["id"])
    with open(ZONES, "w", encoding="utf-8") as f:
        json.dump(zones, f, separators=(",", ":"))
    with open(INDEX, "w", encoding="utf-8") as f:
        json.dump(index, f, separators=(",", ":"))
    import vector_stage_build as vsb

    vsb.build(ZONES, PLANS, vsb.DEFAULT_OVERRIDES, False)


def check() -> int:
    """The shipped packages are what the code draws (a hand edit of an SVG, or art code changed without a rebuild, fails here)."""
    bad = []
    for sid in ORDER:
        for name, data in files(sid).items():
            p = os.path.join(ASSETS, sid, name)
            if not os.path.isfile(p) or open(p, "rb").read() != data:
                bad.append(f"{sid}/{name}")
        if not os.path.isfile(os.path.join(ASSETS, sid, "thumb.jpg")):
            bad.append(f"{sid}/thumb.jpg")
    print("tall backdrops are", "up to date" if not bad else "STALE: run backend/scripts/tall_backdrops_r458_build.py (" + ", ".join(bad) + ")")
    return 1 if bad else 0


def vectors(dry: bool) -> int:
    """PAID: the same recipe as scripts/vector_catalog_index.py (Cohere Embed v4 through Bedrock, never Titan): the thumbnail as a search_document image, the description as a search_document text."""
    idx = json.load(open(INDEX, encoding="utf-8"))
    todo = [it for it in idx["items"] if it["id"] in META and "vi" not in it]
    print(f"{len(todo)} items without vectors; {2 * len(todo)} embeddings, about USD {len(todo) * (USD_IMAGE + USD_TEXT):.4f}")
    if dry or not todo:
        return 0
    os.environ.setdefault("AWS_REGION", "eu-west-1")
    os.environ.setdefault("BEDROCK_REGION", "eu-west-1")
    from common import library_search

    def enc(v: List[float]) -> str:
        return base64.b64encode(struct.pack(f"<{len(v)}e", *v)).decode("ascii")

    for it in todo:
        m = META[it["id"]]
        text = f"{m['title']}. {m['description']}. Mood: {m['mood']}. Tags: {', '.join(m['tags'])}. Good for: {m['topics']}."[:1800]
        jpg = open(os.path.join(ASSETS, it["id"], "thumb.jpg"), "rb").read()
        it["vi"] = enc(library_search._embed({"input_type": "search_document", "images": ["data:image/jpeg;base64," + base64.b64encode(jpg).decode("ascii")]}))
        it["vt"] = enc(library_search._embed({"input_type": "search_document", "texts": [text]}))
        it.pop("vectors", None)
        print("embedded", it["id"], flush=True)
    with open(INDEX, "w", encoding="utf-8") as f:
        json.dump(idx, f, separators=(",", ":"))
    with open(LEDGER, "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).isoformat() + "Z", "run": "tall-backdrops-r458", "item": "search vectors",
                            "what": f"Cohere Embed v4 (Bedrock) x{2 * len(todo)}: {len(todo)} images and {len(todo)} texts (estimate)", "usd": round(len(todo) * (USD_IMAGE + USD_TEXT), 5)}) + "\n")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--vectors", action="store_true", help="PAID: embed the items that have no search vectors yet")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    if a.check:
        return check()
    if a.vectors:
        return vectors(a.dry)
    write_packages()
    register()
    return 0


if __name__ == "__main__":
    sys.exit(main())
