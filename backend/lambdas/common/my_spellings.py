"""R406: "Remember this spelling for my future videos": the person's own saved wrong -> right pairs (docs/FIX_A_WORD_R406.md).

One row per person in the photo library's table (`MEDIA_TABLE`, key `user_id` + `sk = "vocab"`: no new table or resource), written ONLY when the person turned the toggle on in the fix-a-word sheet.
It holds what they typed and nothing else: {terms: [{w: the spelling the recogniser wrote, r: the spelling they want, at: epoch seconds}]}, at most MAX_TERMS (the oldest goes first).
Use: the words of a later recording are corrected with these pairs before they are used for captions and boards (understand_media._keep_recording, `fix_word.replace_words_doc`), and the right spellings
are hint terms for the speech hints (lv/stt_hints, kind "saved"). The person lists and deletes them from the library prefs call (GET .../library/summary `spellings`, POST .../library/prefs `{spellings: {remove|clear}}`).
The row is part of the account's data export (it is not an internal prefix) and of account deletion (the whole partition goes).
"""
import time
from typing import Any, Dict, List, Tuple

MAX_TERMS = 50
SK = "vocab"


def _tbl():
    from common import library as lib
    return lib.table()


def _user(user: Any) -> str:
    from common import library as lib
    return lib.check_user(user)


def _fold(s: str) -> str:
    from engine import fix_word
    return fix_word.fold(s)


def _rows(user: str) -> List[Dict[str, Any]]:
    item = _tbl().get_item(Key={"user_id": user, "sk": SK}).get("Item") or {}
    out = []
    for t in item.get("terms") or []:
        if isinstance(t, dict) and isinstance(t.get("w"), str) and isinstance(t.get("r"), str):
            out.append({"w": t["w"], "r": t["r"], "at": int(t.get("at") or 0)})
    return out


def listing(user: Any) -> List[Dict[str, str]]:
    """What the app shows: [{wrong, right}], newest first."""
    return [{"wrong": t["w"], "right": t["r"]} for t in sorted(_rows(_user(user)), key=lambda x: -x["at"])]


def pairs(user: Any) -> List[Tuple[str, str]]:
    """(wrong, right) for the corrections of a later recording; [] when nothing is saved. Never raises (a store problem never stops a video)."""
    try:
        return [(t["w"], t["r"]) for t in _rows(_user(user))]
    except Exception:   # noqa: BLE001
        return []


def saved_text(user: Any) -> str:
    """The right spellings as one text for the speech hints (kind "saved")."""
    return " ".join(r for _, r in pairs(user))


def _put(user: str, rows: List[Dict[str, Any]]) -> None:
    if not rows:
        _tbl().delete_item(Key={"user_id": user, "sk": SK})
        return
    _tbl().put_item(Item={"user_id": user, "sk": SK, "terms": rows[-MAX_TERMS:], "updated": int(time.time())})


def add(user: Any, wrong: str, right: str, now: int = 0) -> int:
    """Saves (or replaces) one pair; the typed words must already be checked (fix_word.clean_term). -> how many pairs are saved."""
    u = _user(user)
    rows = [t for t in _rows(u) if _fold(t["w"]) != _fold(wrong)]
    rows.append({"w": wrong, "r": right, "at": int(now or time.time())})
    _put(u, rows)
    return min(len(rows), MAX_TERMS)


def remove(user: Any, wrong: str) -> int:
    u = _user(user)
    rows = [t for t in _rows(u) if _fold(t["w"]) != _fold(str(wrong))]
    _put(u, rows)
    return len(rows)


def clear(user: Any) -> int:
    _put(_user(user), [])
    return 0
