"""R385: the MISS LOG for drawings. Free, deterministic, counts only.

Every time a board item or a card word has NO confident drawing it becomes a written label, a type-only card, or an on-demand drawing request. This module notes the single
missed word (or short phrase) so the owner can see which drawings the library lacks, without ever keeping what a person wrote.

What is kept (and nothing else):
    per video, ONE row in the usage table (no new resource): partition `drawmiss:<UTC day>`, sort key = first 16 hex of sha256(video id) (so a plan that is run twice writes the row twice, not two rows;
    the video id itself is never stored), `ttl` = 90 days (the table's own TTL attribute deletes it), and
        t   a list of "<source>|<lang>|<term>"   source = board | card | ondemand; lang = the plan's primary language subtag; term = ONE missed word or phrase
        cards, cards_type_only, scenes_type   how many cards the video had, how many of them had no confident drawing, how many card scenes became type scenes
Not kept: the account id, the prompt, the script, any sentence, any term that looks personal. A term is dropped when it has a digit, an e-mail or a URL, is longer than 40 characters or 4 words,
has a capitalised word after its first in a mixed-case phrase (a name), or the privacy filter (`catalog_privacy.personal_reason`: first names, family, possessives, "my ...", titles, addresses) refuses it.
The report shows only terms seen at least twice by default, so a rare one-off wording never surfaces.
Test and staff accounts (the unlimited flag, R356) are never counted. Everything here is best effort: it never raises, and it is one write per video at plan time (the render path is not touched).
"""
import hashlib
import logging
import os
import re
import time
import unicodedata
from typing import Any, Dict, Iterable, List, Optional

RETENTION_DAYS = 90
MAX_CHARS = 40
MAX_WORDS = 4
MAX_TERMS = 60            # per video: a row stays far below the 400 KB item limit
SOURCES = ("board", "card", "ondemand", "pick")      # pick (R417): a drawing named by the planner that did not belong to its label and was not drawn: "<label> ~ <object>"
PARTITION = "drawmiss:"

_BAD = re.compile(r"\d|@|://|www\.|\.(com|org|net|io)\b", re.I)
_WORD = re.compile(r"^[^\W\d_]{2,}$", re.U)


def clean_term(raw: Any) -> Optional[str]:
    """The one missed word or phrase as it may be kept (lower case, letters and single spaces), or None when it must be dropped (see the module notes)."""
    try:
        text = unicodedata.normalize("NFKC", str(raw or "")).replace("_", " ").replace("-", " ").strip()
        if not text or _BAD.search(text) or "'" in text or "’" in text:
            return None
        words = [w.strip(".,;:!?\"()[]{}") for w in text.split()]
        if not words or len(words) > MAX_WORDS or any(not _WORD.match(w) for w in words):
            return None
        if any(w[0].isupper() for w in words[1:]) and not all(w[0].isupper() for w in words):      # "visit Maria": a name inside a phrase (a fully Title Case label is only a heading)
            return None
        term = " ".join(w.lower() for w in words)
        if len(term) > MAX_CHARS:
            return None
        from common import catalog_privacy

        if catalog_privacy.personal_reason(term):
            return None
        return term
    except Exception:   # noqa: BLE001 - when in doubt the term is dropped
        return None


def lang_of(plan: Any) -> str:
    code = str((plan or {}).get("language") or "") if isinstance(plan, dict) else ""
    m = re.match(r"[A-Za-z]{2,3}", code)
    return m.group(0).lower() if m else "und"


def _board_items(plan: Dict[str, Any]) -> Iterable[Dict[str, Any]]:
    for b in plan.get("beats") or []:
        sc = (b or {}).get("scene") or {}
        if sc.get("type") == "whiteboard":
            for it in (sc.get("props") or {}).get("items") or []:
                if isinstance(it, dict):
                    yield it
    split = ((plan.get("layers") or {}).get("split") or {}) if isinstance(plan.get("layers"), dict) else {}      # R417: the sketchboards beside a recording
    for bd in (split.get("boards") or []) if isinstance(split, dict) else []:
        for it in ((bd or {}).get("props") or {}).get("items") or []:
            if isinstance(it, dict):
                yield it


def pick_term(miss: Any) -> Optional[str]:
    """R417: '<label> ~ <object>' for a drawing dropped because it did not belong to its label (both parts cleaned like any term), or None."""
    if not isinstance(miss, dict):
        return None
    label, obj = clean_term(miss.get("label")), clean_term(miss.get("object"))
    return f"{label} ~ {obj}" if label and obj else None


def _card_scenes(plan: Dict[str, Any]) -> Iterable[List[Dict[str, Any]]]:
    for b in plan.get("beats") or []:
        sc = (b or {}).get("scene") or {}
        if sc.get("type") == "icons":
            yield [i for i in (sc.get("props") or {}).get("items") or [] if isinstance(i, dict)][:6]


def collect(plan: Any, match=None) -> Dict[str, Any]:
    """Pure, no I/O: {"t": [(source, term), ...] distinct, "cards": n, "cards_type_only": n, "scenes_type": n} for a finished plan.
    board: a boxed item (asked for a drawing, written instead). ondemand: a drawing drawn from an unsure match by meaning only (its own drawing would be requested on demand).
    card: a card of an `icons` scene with no confident drawing, by the SAME rule the renderer uses (`card_style.match_illustration`, lexical; `match` is for tests)."""
    out: Dict[str, Any] = {"t": [], "cards": 0, "cards_type_only": 0, "scenes_type": 0}
    if not isinstance(plan, dict):
        return out
    seen = set()

    def add(src: str, raw: Any) -> None:
        term = clean_term(raw)
        if term and (src, term) not in seen and len(seen) < MAX_TERMS:
            seen.add((src, term))
            out["t"].append((src, term))

    try:
        for it in _board_items(plan):
            if it.get("pick_miss") and pick_term(it["pick_miss"]):
                term = pick_term(it["pick_miss"])
                if ("pick", term) not in seen and len(seen) < MAX_TERMS:
                    seen.add(("pick", term))
                    out["t"].append(("pick", term))
            elif it.get("boxed") and it.get("write"):
                add("board", it["write"])
            elif it.get("draw") and it.get("asked"):
                add("ondemand", it["asked"])
        if match is None:
            from engine import card_style      # the renderer's own rule (lazy: `common` does not depend on `engine` otherwise)
            match = card_style.match_illustration
        for items in _card_scenes(plan):
            misses = 0
            for it in items:
                out["cards"] += 1
                label, hint = str(it.get("label") or ""), str(it.get("icon") or "")
                if match(label, hint, None) is None:
                    misses += 1
                    word = hint if hint and clean_term(hint) else " ".join(label.split()[:1])
                    add("card", word)
            out["cards_type_only"] += misses
            if items and misses * 2 > len(items):    # fewer than half have a picture: the whole scene is a type scene (R376)
                out["scenes_type"] += 1
    except Exception:   # noqa: BLE001
        logging.warning("DRAWING_MISSES_COLLECT_FAILED", exc_info=True)
    return out


def video_hash(video_id: str) -> str:
    return hashlib.sha256(str(video_id).encode()).hexdigest()[:16]


def row(found: Dict[str, Any], lang: str, video_id: str, now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """The usage-table item for one video, or None when there is nothing to note."""
    if not found or not (found.get("t") or found.get("cards")):
        return None
    now = time.time() if now is None else now
    item: Dict[str, Any] = {"user_id": PARTITION + time.strftime("%Y-%m-%d", time.gmtime(now)), "day": video_hash(video_id),
                            "ttl": int(now) + RETENTION_DAYS * 86400, "cards": int(found.get("cards", 0)),
                            "cards_type_only": int(found.get("cards_type_only", 0)), "scenes_type": int(found.get("scenes_type", 0))}
    if found.get("t"):
        item["t"] = [f"{s}|{lang}|{t}" for s, t in found["t"]]
    return item


def record(plan: Any, video_id: str, user_id: str, *, found: Optional[Dict[str, Any]] = None, put=None, is_test=None) -> bool:
    """Write the video's ONE row. Never raises, never slows the video beyond one small write; True when a row was written. `found` is the snapshot taken earlier in the plan step
    (before on-demand drawings change it); `put` and `is_test` are for tests."""
    try:
        table = os.environ.get("USAGE_TABLE", "")
        if put is None and not table:
            return False
        if is_test is None:
            from common import wallet
            is_test = wallet.is_unlimited
        if is_test(user_id):      # R356: test and staff accounts are not in any statistic (an error here also means: not counted)
            return False
        item = row(found if found is not None else collect(plan), lang_of(plan), video_id)
        if item is None:
            return False
        if put is None:
            import boto3
            put = boto3.resource("dynamodb").Table(table).put_item
        put(Item=item)
        return True
    except Exception:   # noqa: BLE001 - a miss log never fails or delays a video
        logging.warning("DRAWING_MISSES_NOT_SAVED video=%s", video_id)
        return False
