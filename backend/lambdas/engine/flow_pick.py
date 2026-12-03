"""R431 (docs/FLOW_V2_R431.md): WHICH flow variant a `diagram` scene gets. Pure and deterministic: no model, no canvas, no clock, no network. A function of the scene's props (nodes, edges, title),
the frame's aspect and the video's visual style, so the same plan always draws the same way and a re-render never changes the look.

    features(props)                       -> what the content is (a chain, a star, a loop, or a free graph; dates in the labels; growth words; long or short labels)
    candidates(feat, aspect, style)       -> the variants to try, best first (the renderer lays out the first that fits its text; none fits: today's diagram)
    split_date(label)                     -> ("1453", "Fall of Constantinople") when a label carries a year, century or era; else ("", label)
    hint_icon(label)                      -> a Lucide icon name for the words a label names ("port", "empire", "harvest" ...), else ""

The six variants (drawn by engine/scenes/flow_v2.py):
    journey   a winding route with numbered waypoints and a travelling dot       places, eras, people, empires, short stops
    ribbon    a ribbon timeline with era chips (landscape) / a vertical timeline    dated events, long labels
    stairs    ascending blocks (landscape) / growing bars (tall)                     progress, growth, levels, stages
    radial    one hub with spokes, or a loop around an ellipse                       one thing that connects to many, cycles
    cards     vertical story cards on a thread                                       sentence-like steps in tall and square frames
    glass     a minimal chain of frosted chips over a real backdrop                  the editorial (formal) style
A free graph (branches that merge, several starts) keeps today's layered diagram.
"""
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

VARIANTS = ("journey", "ribbon", "stairs", "radial", "cards", "glass")
MIN_NODES, MAX_NODES = 2, 8

_YEAR = r"(?:c\.\s?)?(?:\d{1,2}(?:st|nd|rd|th)[ -]century(?:\s(?:BC|BCE|AD|CE))?|siglo\s[IVXLC]+|\d{3,4}\s?(?:BC|BCE|AD|CE|a\.\s?C\.|d\.\s?C\.)?(?:\s?[–-]\s?\d{2,4}(?:\s?(?:BC|BCE|AD|CE))?)?|\d{1,4}\s?(?:BC|BCE|AD|CE))"
DATE_RE = re.compile(r"(?<![\w.])" + _YEAR + r"(?![\w])", re.I)
GROWTH = frozenset("""grow grows growth growing scale scales scaling level levels stage stages tier tiers rise rises rising climb climbs climbing ladder progress progression mature maturity evolve evolves evolution
expand expands expansion increase increases advance advances upgrade mastery milestone milestones crecer crecimiento nivel niveles etapa etapas escala ascenso progreso avance evoluciona""".split())
_SEP = " \t,;:–—-|·()[]"

# words a label names -> the Lucide icon of the bundled set that shows it (every name is checked against the index by the tests)
HINTS: Dict[str, str] = {
    "empire": "crown", "empires": "crown", "dynasty": "crown", "kingdom": "crown", "king": "crown", "queen": "crown", "monarchy": "crown", "caliphate": "crown", "sultanate": "crown",
    "imperio": "crown", "reino": "crown", "dinastia": "crown",
    "port": "anchor", "ports": "anchor", "harbour": "anchor", "harbor": "anchor", "puerto": "anchor", "ship": "ship", "ships": "ship", "voyage": "sailboat", "sea": "waves", "ocean": "waves",
    "caravan": "route", "route": "route", "road": "route", "roads": "route", "path": "route", "ruta": "route", "camino": "route",
    "trade": "handshake", "trader": "handshake", "traders": "handshake", "merchant": "store", "merchants": "store", "market": "store", "markets": "store", "bazaar": "store", "mercado": "store",
    "comercio": "handshake", "silk": "scroll", "spice": "sprout", "spices": "sprout", "gold": "coins", "coins": "coins", "tax": "coins", "taxes": "coins", "money": "banknote", "dinero": "banknote",
    "city": "landmark", "capital": "landmark", "ciudad": "landmark", "castle": "castle", "fort": "castle", "fortress": "castle", "temple": "landmark", "church": "church", "cathedral": "church",
    "mountain": "mountain", "mountains": "mountain", "pass": "mountain", "desert": "sun", "river": "waves", "valley": "mountain", "map": "map", "province": "map", "provinces": "map",
    "war": "swords", "battle": "swords", "conquest": "swords", "army": "swords", "guerra": "swords", "batalla": "swords",
    "farm": "wheat", "farming": "wheat", "harvest": "wheat", "crop": "wheat", "crops": "wheat", "wheat": "wheat", "grain": "wheat", "rain": "cloud-rain", "drought": "sun", "famine": "wheat",
    "seed": "sprout", "plant": "sprout", "grow": "sprout", "factory": "factory", "industry": "factory", "industrial": "factory", "machine": "cog", "machines": "cog", "engine": "cog",
    "steam": "flame", "fire": "flame", "energy": "zap", "power": "zap", "electricity": "zap", "oil": "droplet", "water": "droplet", "agua": "droplet",
    "book": "book-open", "books": "book-open", "school": "graduation-cap", "university": "graduation-cap", "learn": "graduation-cap", "research": "search", "idea": "lightbulb", "ideas": "lightbulb",
    "science": "flask-conical", "experiment": "flask-conical", "lab": "flask-conical", "launch": "rocket", "rocket": "rocket", "space": "rocket", "code": "database", "data": "database", "server": "server",
    "chip": "cpu", "network": "network", "security": "shield", "lock": "lock", "key": "key-round", "product": "package", "package": "package", "shipping": "truck", "delivery": "truck", "truck": "truck",
    "customer": "users", "customers": "users", "people": "users", "team": "users", "user": "user", "users": "users", "citizens": "users", "health": "heart-pulse", "doctor": "stethoscope",
    "medicine": "pill", "hospital": "hospital", "virus": "microscope", "cell": "microscope", "dna": "dna", "gene": "dna", "tree": "tree-pine", "forest": "tree-pine", "leaf": "leaf",
    "birth": "baby", "born": "baby", "death": "hourglass", "time": "hourglass", "history": "history", "future": "telescope", "goal": "target", "win": "trophy", "victory": "trophy",
}
STOP_HINT = frozenset({"the", "of", "and", "to", "in", "a", "an", "for"})
# R440 (D10): a physical stack, the parts of a thing or a hierarchy is not a chain of steps ("On top rode the command module, the service module and the lunar module" was drawn as an arrow chain with arbitrary icons).
STACK_WORDS = frozenset("""stack stacked layers layer parts components component anatomy structure hierarchy pyramid assembly composition makeup""".split())
PART_HEADS = frozenset("module modules section sections component components segment segments unit units layer layers part parts".split())


def _tokens(text: str) -> List[str]:
    return re.findall(r"[a-zA-Záéíóúñü]+", str(text or "").lower())


def hint_icon(label: str) -> str:
    """The icon the label's own words name (the first word the table knows), or ''."""
    for w in _tokens(label):
        if w in HINTS:
            return HINTS[w]
    return ""


def split_date(label: str) -> Tuple[str, str]:
    """("1453", "Fall of Constantinople") for "1453: Fall of Constantinople" or "Fall of Constantinople (1453)"; the date only when it opens or closes the label and something else is left."""
    text = " ".join(str(label or "").split())
    for m in DATE_RE.finditer(text):
        before, after = text[:m.start()], text[m.end():]
        if not before.strip(_SEP) and after.strip(_SEP):
            return m.group(0).strip(), after.strip(_SEP)
        if not after.strip(_SEP) and before.strip(_SEP):
            return m.group(0).strip(), before.strip(_SEP)
    return "", text


# ----------------------------------------------------------------------------- content
def _nodes_edges(props: Dict[str, Any]) -> Tuple[List[str], List[str], List[Tuple[str, str, str]]]:
    nodes = [n for n in (props.get("nodes") or []) if isinstance(n, dict) and "id" in n][:MAX_NODES + 2]
    ids = [str(n["id"]) for n in nodes]
    labels = [" ".join(str(n.get("label") or n["id"]).split()) for n in nodes]
    seen, edges = set(), []
    for e in props.get("edges") or []:
        if isinstance(e, (list, tuple)) and len(e) >= 2:
            a, b = str(e[0]), str(e[1])
            if a in ids and b in ids and a != b and (a, b) not in seen:
                seen.add((a, b))
                edges.append((a, b, str(e[2]) if len(e) >= 3 and e[2] else ""))
    return ids, labels, edges


def topology(ids: Sequence[str], edges: Sequence[Tuple[str, str, str]]) -> Tuple[str, List[str]]:
    """("chain" | "star_out" | "star_in" | "loop" | "graph", the node ids in their natural order: path, hub first / hub last, around the loop)."""
    n = len(ids)
    if not edges:
        return "chain", list(ids)
    out: Dict[str, List[str]] = {i: [] for i in ids}
    inn: Dict[str, List[str]] = {i: [] for i in ids}
    for a, b, _ in edges:
        out[a].append(b)
        inn[b].append(a)
    if len(edges) == n - 1:
        for hub in ids:
            if len(out[hub]) >= 3 and len(out[hub]) == n - 1:
                return "star_out", [hub] + [i for i in ids if i != hub]
            if len(inn[hub]) >= 3 and len(inn[hub]) == n - 1:
                return "star_in", [i for i in ids if i != hub] + [hub]
        starts = [i for i in ids if not inn[i]]
        if len(starts) == 1 and all(len(out[i]) <= 1 and len(inn[i]) <= 1 for i in ids):
            path, cur = [starts[0]], starts[0]
            while out[cur]:
                cur = out[cur][0]
                if cur in path:
                    break
                path.append(cur)
            if len(path) == n:
                return "chain", path
    if n >= 3 and len(edges) == n and all(len(out[i]) == 1 and len(inn[i]) == 1 for i in ids):
        path, cur = [ids[0]], ids[0]
        while True:
            cur = out[cur][0]
            if cur == ids[0]:
                break
            if cur in path:
                return "graph", []
            path.append(cur)
        if len(path) == n:
            return "loop", path
    return "graph", []


def features(props: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """What the scene's content is, or None when the scene is not for v2 (fewer than 2 or more than 8 nodes)."""
    ids, labels, edges = _nodes_edges(props)
    n = len(ids)
    if n < MIN_NODES or n > MAX_NODES:
        return None
    topo, order = topology(ids, edges)
    words = [len(l.split()) for l in labels]
    toks = _tokens(" ".join(labels) + " " + str(props.get("title") or ""))
    dated = sum(1 for l in labels if split_date(l)[0])
    heads = sum(1 for l in labels if any(t in PART_HEADS for t in _tokens(l)))
    stack = n >= 3 and (any(t in STACK_WORDS for t in _tokens(str(props.get("title") or ""))) or heads * 3 >= n * 2)   # the parts of one thing, or a stack: shown as blocks, never as arrows
    return {"n": n, "ids": ids, "labels": labels, "edges": edges, "topology": topo, "order": order, "stack": stack,
            "date_frac": dated / n, "growth": props.get("style") == "ladder" or any(t in GROWTH for t in toks),
            "long": max((len(l) for l in labels), default=0) >= 38 or sum(words) / n >= 4.0, "short": max(words, default=0) <= 2 and max((len(l) for l in labels), default=0) <= 22,
            "edge_labels": any(lab for _, _, lab in edges)}


def candidates(feat: Dict[str, Any], aspect: str, style: str) -> List[str]:
    """The variants to try, best first. The renderer lays each out with the real font and takes the first whose text fits without losing a word; if none does the scene keeps today's diagram."""
    topo = feat["topology"]
    if topo in ("star_out", "star_in", "loop"):
        return ["radial"]
    if topo != "chain":
        return []
    if feat.get("stack"):   # R440: blocks (labelled, one on the other), never a journey of arrows
        return ["stairs"] if aspect == "16:9" else ["stairs", "cards"]
    land = aspect == "16:9"
    c: List[str] = []
    if style == "editorial":
        c.append("glass")
    if feat["growth"]:
        c.append("stairs")
    if feat["date_frac"] >= 0.6:
        c.append("ribbon")
    if feat["long"]:
        c += ["ribbon"] if land else ["cards"]
    if not land and style == "social":
        c.append("cards")
    c += ["journey", "ribbon", "cards"]
    if style == "editorial":
        c.append("glass")
    out: List[str] = []
    for v in c:
        if v not in out and not (v == "stairs" and not feat["growth"]):
            out.append(v)
    if feat["edge_labels"]:   # a connector label needs a connector the label can sit beside: the staircase and the cards have none
        out = [v for v in out if v not in ("stairs", "cards")]
    return out
