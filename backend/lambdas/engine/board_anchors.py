"""R215: tie each item of a cartoon presenter's hand-drawn board to the narration word that NAMES it (docs/BOARD_ANCHORS_AND_DRAWINGS_2026-11-29.md).

The planner writes a `say` word for every board item, and for a quarter of them the word is one the narrator says well before (or after) the thing is named:
the bee drawn at "Tula", the hive at "tiny". The timeline then completes each drawing on its `say` word, so the bee appears 1.2 s before anyone says "bee".

`reanchor` fixes that after the plan and the word timings exist, with no model and no prompt:
  1. an item whose `say` word already names it keeps it (the planner's choice is respected);
  2. every other item with a label (the text it writes, its drawing's name, its own id) is moved to the narration word that names it, searched in this beat's narration only:
     the exact word or its plural/verb form (3), the head noun of a compound ("hive" for "beehive") (2), a word the library knows the drawing by ("sunshine" for the sun) (1);
     a written phrase finishes on the last of its words said together ("little water" -> "water");
  3. nothing is named -> the planner's anchor stays when it does not break the order the narrator names the other things in, else the item follows its neighbour;
  4. the board is put in narration order (an arrow or a mark never before what it points at, a heading never after the first drawing), what is still untied gets a free word between
     its neighbours, and the word positions go straight to the timeline's cue maths (sync.anchor_times `positions`), so a name said twice is tied to the right saying.
`board_report` is the metric: for every item that has a label, how far its reveal is from the word that names it (the sync check of engine/sync.py only compares an item with its own `say`).
Same languages as the rest of the engine (accent and plural tolerant, the library's English and Spanish names). Deterministic, no model.
"""
import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import sync

Word = Tuple[str, float, float]

EARLY_S = 0.5            # the sync check's own limit: a reveal more than this before the word that names it is "early"
GENERIC_IDS = frozenset("title list pic item thing text label note box head heading line mark arrow circle underline tick cross".split())
_SUFFIXES = ("ing", "ed", "es", "s", "ly")


def stem(token: str) -> str:
    """Accent, case, plural, -ing/-ed tolerant form of one word ("Bees" "bee", "sipping" "sip", "flores" "flor")."""
    t = unicodedata.normalize("NFKD", str(token).lower())
    t = re.sub(r"[^a-z0-9]", "", "".join(c for c in t if not unicodedata.combining(c)))
    for suf in _SUFFIXES:
        if len(t) - len(suf) >= 3 and t.endswith(suf):
            t = t[: -len(suf)]
            break
    if len(t) >= 4 and t[-1] == t[-2] and t[-1] not in "aeiouls":      # sipp -> sip
        t = t[:-1]
    return t


def _parts(text: str) -> List[str]:
    out = []
    for raw in re.findall(r"[^\W_]+", unicodedata.normalize("NFKD", str(text or "").lower()), flags=re.UNICODE):
        s = stem(raw)
        if s.isdigit() or len(s) < 3 or s in sync._STOP or raw in sync._STOP:
            continue
        out.append(s)
    return out


def _level(label_stem: str, word_stem: str) -> int:
    """3 the same word, 2 the head noun of a compound ("hive" in "beehive"), 0 no."""
    if not label_stem or not word_stem:
        return 0
    if label_stem == word_stem:
        return 3
    if len(word_stem) >= 4 and len(label_stem) >= len(word_stem) + 2 and label_stem.endswith(word_stem):
        return 2
    return 0


def _synonyms(oid: str) -> List[str]:
    """Single words a library drawing is known by, English and Spanish, apart from its tags (a tag is a topic, not a name)."""
    try:
        from .whiteboard import library
    except Exception:   # noqa: BLE001
        return []
    for it in library.index()["items"]:
        if it["id"] == oid:
            names = [it.get("title") or "", it.get("title_es") or ""] + list(it.get("synonyms_en") or []) + list(it.get("synonyms_es") or [])
            return sorted({p for n in names if len(_parts(n)) == 1 for p in _parts(n)})
    return []


def labels(it: Dict[str, Any]) -> Dict[str, Any]:
    """What an item is called: `primary` (words that name it), `loose` (modifiers: "honey" of the honey jar), `syn` (the library's other names), `phrase` (a written line's
    words, in order). Empty for an arrow, a mark, a chart and a bare "?"."""
    out: Dict[str, Any] = {"primary": [], "loose": [], "syn": [], "phrase": []}
    if it.get("connect") or it.get("mark") or it.get("chart"):
        return out
    if it.get("write") and not it.get("boxed"):
        out["phrase"] = _parts(str(it["write"]).replace("\n", " "))
        return out
    name_parts = _parts(str(it.get("asked") or it.get("write") or str(it.get("draw") or "").replace("_", " ")))
    own = [p for p in _parts(str(it.get("id") or "").replace("_", " ")) if str(it.get("id") or "") not in GENERIC_IDS and p not in GENERIC_IDS]
    out["primary"] = list(dict.fromkeys(own + name_parts[-1:]))
    out["loose"] = [p for p in name_parts[:-1] if p not in out["primary"]]
    if it.get("draw") and not it.get("boxed"):
        out["syn"] = [s for s in _synonyms(str(it["draw"])) if s not in out["primary"]]
    return out


def _candidates(lab: Dict[str, Any], narr: List[str]) -> List[Tuple[int, int, int]]:
    """[(level, tokens_in_phrase, position)]: every narration word that names the item. The position is where the item is finished: the last label word of a phrase said together."""
    out: List[Tuple[int, int, int]] = []
    if lab["phrase"]:
        toks = lab["phrase"]
        for p, w in enumerate(narr):
            hit0 = [t for t in toks if _level(t, w)]
            if not hit0:
                continue
            seen, end = {hit0[0]}, p
            for q in range(p + 1, min(len(narr), p + len(toks) + 3)):      # the label's other words, said right after
                new_t = [t for t in toks if t not in seen and _level(t, narr[q])]
                if new_t:
                    seen.add(new_t[0])
                    end = q
            out.append((max(_level(t, w) for t in hit0), len(seen), end))
        return sorted(set(out), key=lambda c: (c[2], -c[0]))
    for group, rank in ((lab["primary"], "primary"), (lab["loose"], "loose"), (lab["syn"], "syn")):
        for p, w in enumerate(narr):
            lv = max((_level(t, w) for t in group), default=0)
            if lv:
                out.append((lv if rank == "primary" else (2 if lv == 3 else 1) if rank == "loose" else 1, 1, p))
    return sorted(set(out), key=lambda c: (c[2], -c[0]))


def _pick(cands: List[Tuple[int, int, int]], claimed: set, planner_pos: Optional[int]) -> Optional[int]:
    free = [c for c in cands if c[2] not in claimed]
    if not free:
        return None
    best_level = max(c[0] for c in free)
    top = [c for c in free if c[0] == best_level]
    need = max(c[1] for c in top)                               # a phrase: the tightest cluster that says most of it, but a single word of a longer phrase is enough
    pool = [c for c in top if c[1] >= max(1, (need + 1) // 2)]
    if planner_pos is not None:
        for c in pool:
            if c[2] == planner_pos:
                return planner_pos
    return min(pool, key=lambda c: c[2])[2]


def planner_positions(says: Sequence[str], nstem: Sequence[str]) -> List[Optional[int]]:
    """The word each planner `say` points at: its first saying after the previous item's word (the order the planner listed them in), else its first saying at all. A say that
    the retie step shortened ("someth") matches the start of the word."""
    out: List[Optional[int]] = []
    prev = -1
    for text in says:
        parts = _parts(text)
        want = parts[-1] if parts else ""
        hit: Optional[int] = None
        if want:
            same = lambda w: bool(w) and (w == want or (len(want) >= 4 and w.startswith(want)))   # noqa: E731
            hit = next((p for p in range(prev + 1, len(nstem)) if same(nstem[p])), None)
            if hit is None:
                hit = next((p for p in range(0, prev + 1) if same(nstem[p])), None)
        out.append(hit)
        if hit is not None and hit > prev:
            prev = hit
    return out


def _targets(it: Dict[str, Any]) -> List[str]:
    return [str(it[f]) for f in ("from", "to", "on", "near") if it.get(f)]


def _after(it: Dict[str, Any]) -> List[str]:
    """What must be drawn before this item: what an arrow joins and what a mark is on, and a drawing's own host. A written label next to a drawing (R220) is NOT held behind it: the
    narrator names the label ("runny") before the drawing ("juice") and the label is written on that word, the drawing follows on its own."""
    fields = ("from", "to", "on") if it.get("write") and not it.get("boxed") else ("from", "to", "on", "near")
    return [str(it[f]) for f in fields if it.get(f)]


def reanchor(board: Dict[str, Any], words: Sequence[Word]) -> Tuple[Dict[str, int], List[int]]:
    """Re-ties `board["items"]` (reordered in place when the narrator names things in another order) to the words of this beat's narration, as explicit word positions.
    -> (stats {"kept", "moved", "unnamed", "reordered", "placed", "untied"}, the word index of every item that has a tie, in the items' final order)."""
    items: List[Dict[str, Any]] = board.get("items") or []
    stats = {"kept": 0, "moved": 0, "unnamed": 0, "reordered": 0, "placed": 0, "untied": 0}
    if not items or not words:
        return stats, []
    nstem = [(_parts(w[0]) or [""])[0] for w in words]
    n = len(items)
    planner = planner_positions([str(it.get("say") or "") for it in items], nstem)    # where each planner `say` lands, in list order
    labs = [labels(it) for it in items]
    cands = [_candidates(lab, nstem) if any(lab.values()) else [] for lab in labs]
    pos: List[Optional[int]] = [None] * n
    claimed: set = set()
    for i in range(n):                                          # 1. the planner's word already names it
        if cands[i] and planner[i] is not None and any(c[2] == planner[i] for c in cands[i]):
            pos[i] = planner[i]
            claimed.add(planner[i])
            stats["kept"] += 1
    for i in sorted((i for i in range(n) if pos[i] is None and cands[i]), key=lambda i: (0 if items[i].get("draw") else 1, i)):   # 2. drawings choose first, then written lines
        p = _pick(cands[i], claimed, planner[i])
        if p is not None:
            pos[i] = p
            claimed.add(p)
            stats["moved"] += 1
    _heading_yields(items, pos, cands, labs, claimed)
    _heading_first(items, pos, planner, claimed)
    stats["unnamed"] = sum(1 for i in range(n) if pos[i] is None and any(labs[i].values()))
    # 3. the order things are drawn in: narration order for the tied ones; an item with no word of its own stays behind the one it followed; never before what it points at
    key: List[float] = []
    last = -1.0
    for i in range(n):
        last = float(pos[i]) if pos[i] is not None else max(last + 1e-3, float(planner[i]) if planner[i] is not None else -1.0)   # R220: an item with no word of its own keeps the place of the planner's word
        key.append(last)
    order = sorted(range(n), key=lambda i: (key[i], i))
    placed: List[int] = []
    waiting = list(order)
    while waiting:
        ids = {items[k]["id"] for k in placed}
        k = next((k for k in waiting if all(t in ids for t in _after(items[k]))), waiting[0])
        placed.append(k)
        waiting.remove(k)
    stats["reordered"] = sum(1 for a_, b_ in zip(placed, range(n)) if a_ != b_)
    items[:] = [items[k] for k in placed]
    pos = [pos[k] for k in placed]
    planner = [planner[k] for k in placed]
    # 4. what is not tied yet (arrows, marks, drawings the narrator never names): the planner's word when it fits between its neighbours, else a free word between them
    for i in range(n):
        if pos[i] is not None or not items[i].get("say"):       # tied already, or never had a tie (it is drawn right after the previous item)
            continue
        lo = max((pos[j] for j in range(i) if pos[j] is not None), default=-1)
        for j in range(i):                                      # it also comes after what it points at, whatever the narrator says
            if items[j]["id"] in _targets(items[i]) and pos[j] is not None:
                lo = max(lo, pos[j])
        hi = min((pos[j] for j in range(i + 1, n) if pos[j] is not None), default=len(words))
        p = planner[i]
        if p is None or not (lo < p < hi) or p in claimed:
            run = 1
            while i + run < n and pos[i + run] is None and items[i + run].get("say"):
                run += 1
            aim = lo + (hi - lo) / (run + 1)
            free = [q for q in range(lo + 1, hi) if q not in claimed and sync.content_tokens(words[q][0])]
            p = min(free, key=lambda q: abs(q - aim)) if free else None
            stats["placed"] += 1 if p is not None else 0
        if p is not None:
            pos[i] = p
            claimed.add(p)
        else:
            stats["untied"] += 1
    out: List[int] = []
    for it, p in zip(items, pos):
        if p is not None:
            it["say"] = _say_word(words[p][0]) or it.get("say") or ""
            out.append(p)
        else:
            it.pop("say", None)
    return stats, out


def _is_heading(it: Dict[str, Any]) -> bool:
    return bool(it.get("write")) and not it.get("boxed") and str(it.get("zone") or "").startswith("top")


def _heading_yields(items: List[Dict[str, Any]], pos: List[Optional[int]], cands: List[List[Tuple[int, int, int]]], labs: List[Dict[str, Any]], claimed: set) -> None:
    """R220: the heading must not consume the mention a labelled item that comes after it names ("Runny to thick?" took the first "runny", so the label "runny" waited behind the drawing
    for the planner's 'turn', 3.2 s later). An item (not a heading, with a `say`) that is left with no word because the heading has the only saying of its label takes that saying; the heading moves to the last
    unused mention of its own words before the first thing drawn, else to the start of the beat. The heading is still never after the first drawing (`_heading_first`)."""
    if not items or not _is_heading(items[0]) or pos[0] is None:
        return
    n = len(items)
    for i in range(1, n):
        it = items[i]
        if _is_heading(it) or not it.get("say") or not cands[i]:
            continue
        if pos[i] is not None or not any(c[2] == pos[0] for c in cands[i]):
            continue                                            # only an item the heading left with no word at all, and only the heading's word
        pos[i] = pos[0]
        first = min(p for j, p in enumerate(pos) if j and p is not None)
        mine = [c[2] for c in cands[0] if c[2] < first and c[2] not in claimed]
        free = [q for q in range(0, first) if q not in claimed]
        new = max(mine) if mine else (free[0] if free else None)
        if new is not None:
            pos[0] = new
            claimed.add(new)
        return


def _heading_first(items: List[Dict[str, Any]], pos: List[Optional[int]], planner: List[Optional[int]], claimed: set) -> None:
    """A heading (the first item, a written line at the top) is the name of the board: it is never drawn after the first thing drawn below it, even when the narrator names its
    words later. It keeps the planner's word when that comes first, else it is tied to the word just before the first drawing."""
    if not items or not _is_heading(items[0]) or pos[0] is None:
        return
    others = [p for j, p in enumerate(pos) if j and p is not None]
    if not others or pos[0] <= min(others):
        return
    first = min(others)
    for cand in (planner[0], first - 1):
        if cand is not None and 0 <= cand < first and cand not in claimed:
            claimed.discard(pos[0])
            claimed.add(cand)
            pos[0] = cand
            return


def _say_word(raw: str) -> str:
    toks = sync.content_tokens(raw)
    return toks[0] if toks else re.sub(r"[^\w]", "", raw)[:40]


def reanchor_props(props: Dict[str, Any], words: Sequence[Word]) -> Optional[Tuple[List[int], Dict[str, int]]]:
    """The timeline's call (engine/sync.py `apply`): re-ties the board of a presenter scene on a COPY (the plan's own board is left as the planner wrote it).
    -> (the word index of every item that has a tie, in the board's final order, the stats of `reanchor`); None when the board is left alone (a board that only repeats the one a previous beat drew,
    `held`, keeps its ties)."""
    board = props.get("board")
    if props.get("held") or not isinstance(board, dict) or not isinstance(board.get("items"), list) or not words:
        return None
    board = {**board, "items": [dict(it) for it in board["items"]]}
    stats, positions = reanchor(board, words)
    props["board"] = board
    return positions, stats


# ----------------------------------------------------------------------------- the metric
def board_report(timeline: Dict[str, Any]) -> Dict[str, Any]:
    """The sync check for boards, measured against the word that NAMES each item (engine/sync.py's `report` compares an item only with its own `say`): for every presenter
    board item that has a label, its reveal (the cue the timeline wrote) minus the narration word that names it, the nearest one when the name is said more than once.
    `early` = more than EARLY_S before every word that names it; `late` = more than 0.4 s after; `named` = items whose label is said at all. A heading kept ahead of its words
    on purpose (`heading_first`: the board's name is up before the first drawing) is counted apart: `early` leaves it out, `early_all` has it."""
    rows: List[Dict[str, Any]] = []
    for sc in timeline.get("scenes") or []:
        props, words = sc.get("props") or {}, [tuple(w) for w in sc.get("words") or []]
        board = props.get("board")
        if sc.get("type") != "presenter" or not isinstance(board, dict) or not words or props.get("held"):
            continue
        cues = props.get("cues") or []
        nstem = [(_parts(w[0]) or [""])[0] for w in words]
        k = 0
        for j, it in enumerate(board["items"]):
            if not it.get("say"):
                continue
            cue = cues[k] if k < len(cues) else None
            k += 1
            lab = labels(it)
            if cue is None or not any(lab.values()):
                continue
            cs = _candidates(lab, nstem)
            row = {"scene": sc.get("id"), "item": it["id"], "cue": round(float(cue), 2), "named": None, "delta": None, "heading_first": j == 0 and _is_heading(it)}
            if cs:
                best = max(c[0] for c in cs)
                near = min((c for c in cs if c[0] == best), key=lambda c: abs(words[c[2]][1] - float(cue)))
                row.update(named=round(words[near[2]][1], 2), delta=round(float(cue) - words[near[2]][1], 2))
            rows.append(row)
    deltas = [r["delta"] for r in rows if r["delta"] is not None]
    early_all = [r for r in rows if r["delta"] is not None and r["delta"] < -EARLY_S]
    return {"labelled": len(rows), "named": len(deltas), "early": sum(1 for r in early_all if not r["heading_first"]), "early_all": len(early_all),
            "late": sum(1 for d in deltas if d > 0.4), "mean_abs_delta": round(sum(abs(d) for d in deltas) / len(deltas), 3) if deltas else None, "rows": rows}
