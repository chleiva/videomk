"""The video digest (R247): UNDERSTAND one source video in a few hundred tokens, for the producer to read, never for a person to see (owner, 30 Nov 2026: "to understand a video that is 2 hours long in just a few words, a few tokens").
Pure functions, no AWS, no model: everything that can be decided by code is decided here (docs/VIDEO_DIGEST_CONTRACT_2026-11-30.md).

A digest = a header (length, sound, language, a one-paragraph gist of about 80 tokens) + an ordered list of candidate MOMENTS of 2.5 to 20 s, oversampled (more than a video will use), each with what is SEEN (always, even with no sound),
what is SAID (a short snippet, when there is speech), a score and a reason, and a poster frame. The producer picks, combines, shortens; nothing here renders anything.

Deterministic parts (this module):
  identity / cache key      the source's identity (library item id + size + length, or upload key + ETag + size) and the pipeline version -> `digest_id`; per person, so no digest is ever shared between accounts
  plan_windows              candidate windows from the scene cuts and the speech: each scene is cut into windows of about TARGET_MOMENT_S at sentence ends, scene cuts or pauses (lv.entries.split_points, R231), then every shared
                            boundary that falls inside a spoken word moves to a pause (lv.cutlist.snap_boundary, R213 pauses + R231 word gaps and sentence ends); a window under MIN_MOMENT_S is merged or dropped
  select_pool               how many windows are looked at with a model at all (`POOL_FACTOR` x the cap, time-stratified so a 2-hour video is seen all the way through)
  select_final              the moments kept after the visual description: quality, near-duplicates, then the best by score with a share reserved for coverage (every part of the video is represented)
  budget                    moments cap by length, ~40 tokens a moment, a stored token cap, `view()` trims a stored digest to ANY smaller budget at read time (so the cache never depends on the caller's budget)
  light digest              a source of at most LIGHT_MAX_S seconds is ONE moment (the whole clip)
"""
import hashlib
import json
import math
import os
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lv import cutlist, entries as lventries, pricing, stt as lvstt

SCHEMA = "vmk.digest.v1"
VERSION = "dg1"                 # a change of the algorithm or of the prompts: a new version = new keys = nothing stale is ever reused
ID_RE = re.compile(r"^dg[0-9a-f]{30}$")
WORDS_VERSION = VERSION + "w"   # R314: a digest asked to KEEP THE SPOKEN WORDS (`words.json` beside it, the speech gate skipped) is another digest of the same source: its own id, so a digest made without the words is never
                                # answered from the cache for it, and every id of before is unchanged
WORDS_FILE = "words.json"
WORDS_SCHEMA = "vmk.words.v1"


def _env_f(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


LIGHT_MAX_S = _env_f("DIGEST_LIGHT_MAX_S", 20.0)          # a source this short is ONE moment (the owner's rule, design 3.1: <= 20 s)
MIN_MOMENT_S, TARGET_MOMENT_S, MAX_MOMENT_S = 2.5, 10.0, 20.0
CACHE_DAYS = int(_env_f("DIGEST_CACHE_DAYS", 30))         # how long a digest is reused (the bucket lifecycle and the row TTL; the stack takes the same number)
MAX_SOURCE_S = 4 * 3600.0       # 4 h
MAX_SOURCE_BYTES = 20 * 1024 ** 3
MOMENTS_MAX = int(_env_f("DIGEST_MOMENTS_MAX", 48))       # most moments stored for any source (the 4-hour case)
POOL_FACTOR, POOL_MAX = 3, 150  # candidates looked at with a model: 3 x the cap, at most 150 (15 contact sheets)
COVERAGE_SHARE = 0.5            # half of the kept moments are the best of their part of the video, the other half the best overall
SNAP_WINDOW_S = 6.0             # how far a boundary may move to leave a spoken word (cutlist.snap_boundary; a cut end moves at most 4 s, a moment boundary has more room)
MIN_GAP_S = 20.0                # two "best overall" picks are at least this far apart
STORE_TOKENS_MAX = int(_env_f("DIGEST_STORE_TOKENS_MAX", 3200))   # header (about 90) + 48 moments at about 45: a stored digest never holds more
CHARS_PER_TOKEN = 3.5           # the guard's count everywhere in the repo (lv/passes.py)
SEEN_WORDS, SAID_WORDS, WHY_WORDS, GIST_CHARS = 12, 14, 8, 300   # worst case about 60 tokens a moment by the 3.5-characters rule, about 40 on average (many have no speech)
SPEECH_FRAC_MIN = 0.2           # a moment "has speech" when speech covers this share of it (or three words)


# ------------------------------------------------------------------------------------------------ identity
def source_ident(kind: str, ref: str, size_bytes: int, duration_s: float = 0.0, etag: str = "") -> Dict[str, Any]:
    """What identifies the bytes of a source: a library item (`ref` = item id; items are never overwritten) with its size and length, or an lv upload (`ref` = upload id) with its ETag and size."""
    if kind not in ("library", "upload"):
        raise ValueError("source kind must be library or upload")
    return {"kind": kind, "ref": str(ref), "size_bytes": int(size_bytes or 0), "duration_s": round(float(duration_s or 0.0), 2), "etag": str(etag or "").strip('"')[:64]}


def digest_id(user_id: str, ident: Dict[str, Any], version: str = VERSION) -> str:
    """The cache key: `dg` + 30 hex of sha256(version | person | kind | ref | etag | size | length). Per person (never shared), per pipeline version, per exact bytes."""
    doc = "|".join([version, str(user_id), ident["kind"], ident["ref"], ident.get("etag", ""), str(int(ident.get("size_bytes") or 0)), f"{float(ident.get('duration_s') or 0.0):.2f}"])
    return "dg" + hashlib.sha256(doc.encode("utf-8")).hexdigest()[:30]


def prefix(user_id: str, did: str) -> str:
    """Where a digest lives in the bucket: under the person's own prefix (account deletion removes `dg/<user>/`)."""
    return f"dg/{user_id}/{did}/"


# ------------------------------------------------------------------------------------------------ budgets
def is_light(duration_s: float) -> bool:
    return float(duration_s) <= LIGHT_MAX_S + 1e-9


def moments_cap(duration_s: float) -> int:
    """How many moments are STORED for a source of this length: 1 for a light source, else 2.5 x sqrt(minutes) + 2 (about 4 at 1 minute, 8 at 5, 12 at 16, 29 at 2 hours, 48 from 4 hours), at least 3."""
    if is_light(duration_s):
        return 1
    minutes = max(0.0, float(duration_s)) / 60.0
    return int(max(3, min(MOMENTS_MAX, round(2.5 * math.sqrt(minutes)) + 2)))


def pool_size(cap: int) -> int:
    return int(min(POOL_MAX, max(cap, cap * POOL_FACTOR)))


def est_tokens(text: str) -> int:
    return int(math.ceil(len(text) / CHARS_PER_TOKEN))


def clamp_words(text: Any, n: int) -> str:
    w = re.sub(r"\s+", " ", str(text or "")).strip().split(" ")
    w = [x for x in w if x]
    return " ".join(w[:n]) + ("…" if len(w) > n else "")


def clamp_chars(text: Any, n: int) -> str:
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(" ", 1)[0] if " " in s[:n] else s[:n]
    return cut.rstrip(" ,;:") + "…"


def moment_line(m: Dict[str, Any]) -> str:
    """The line the producer reads for one moment (the same text the token count is made from): `m3 412-421s [speech] seen: ... said: "..." why: ...`."""
    parts = [f"{m['id']} {m['start_s']:g}-{m['end_s']:g}s" + (" speech" if m.get("has_speech") else ""), f"seen: {m.get('what_is_seen', '')}"]
    if m.get("what_is_said"):
        parts.append(f"said: \"{m['what_is_said']}\"")
    if m.get("why"):
        parts.append(f"why: {m['why']}")
    return " | ".join(parts)


def header_line(h: Dict[str, Any]) -> str:
    sound = (f"speech {h['speech_s']:g} s" if h.get("speech_s") is not None else "speech") if h.get("has_speech") else ("sound, no speech" if h.get("has_audio") else "silent")
    lang = f" language {h['language']}" if h.get("language") else ""
    return f"{h.get('duration_s', 0):g} s, {sound}{lang}. {h.get('gist', '')}"


def tokens_of(m: Dict[str, Any]) -> int:
    return est_tokens(moment_line(m))


def digest_tokens(d: Dict[str, Any]) -> int:
    """The token count of the whole digest as the producer reads it (`render_text`)."""
    return est_tokens(render_text(d))


def render_text(d: Dict[str, Any]) -> str:
    """The whole digest as the text the producer reads (header line, then one line per moment): what `digest_tokens` counts."""
    return header_line(d["header"]) + "\n" + "\n".join(moment_line(m) for m in d["moments"])


# ------------------------------------------------------------------------------------------------ windows
def _segs_in(segments: Sequence[Dict[str, Any]], a: float, b: float) -> List[Dict[str, Any]]:
    return [s for s in segments if float(s["end"]) > a and float(s["start"]) < b]


def speech_fraction(segments: Sequence[Dict[str, Any]], a: float, b: float) -> float:
    if b <= a:
        return 0.0
    iv: List[List[float]] = []
    for s in sorted(_segs_in(segments, a, b), key=lambda x: float(x["start"])):
        lo, hi = max(a, float(s["start"])), min(b, float(s["end"]))
        if iv and lo <= iv[-1][1]:
            iv[-1][1] = max(iv[-1][1], hi)
        else:
            iv.append([lo, hi])
    return min(1.0, sum(h - l for l, h in iv) / (b - a))


def said_text(segments: Sequence[Dict[str, Any]], a: float, b: float, max_words: int = SAID_WORDS) -> str:
    """The first words spoken inside [a, b] (a snippet, never the transcript). A speech segment is up to 20 s and may run past the window on either side, so the words are taken in proportion to the time the segment overlaps the
    window (speech is close to even inside one segment; the transcript keeps no word times, only pauses)."""
    parts: List[str] = []
    for s in sorted(_segs_in(segments, a, b), key=lambda x: float(x["start"])):
        text = str(s.get("text") or "").strip()
        words = text.split()
        s0, s1 = float(s["start"]), float(s["end"])
        if not words or s1 <= s0:
            continue
        lo, hi = max(0.0, (max(a, s0) - s0) / (s1 - s0)), min(1.0, (min(b, s1) - s0) / (s1 - s0))
        i, j = int(round(lo * len(words))), int(math.ceil(hi * len(words) - 1e-9))
        if j > i:
            parts.append(" ".join(words[i:j]))
    return clamp_words(" ".join(parts), max_words)


def plan_windows(duration: float, scenes: Sequence[Dict[str, Any]], segments: Sequence[Dict[str, Any]], pauses: Sequence[Sequence[Any]] = (), *, target_s: float = TARGET_MOMENT_S,
                 min_s: float = MIN_MOMENT_S, max_s: float = MAX_MOMENT_S) -> List[Dict[str, Any]]:
    """The candidate windows of a source (every one 2.5 to 20 s, in order, touching or not): no model, no cost.
    1. each scene longer than `target_s` is cut at the best boundary near each ideal point (a sentence end, else a scene cut, else a pause, else the ideal point: lv.entries.split_points, R231), so a silent single-shot hour is cut into even
       parts and a talking head is cut where a sentence ends;
    2. a part shorter than `min_s` joins its shorter neighbour (dropped when that would pass `max_s`: a 1-second flash is not a moment);
    3. every boundary shared by two neighbours that falls inside a spoken word moves to a pause within 4 s (lv.cutlist.snap_boundary: the R213 pause map, R231 word gaps and sentence ends), never closer than `min_s` to its neighbours.
    Returns [{start_s, end_s, speech_frac, at_cut_start, at_cut_end, sentence_start, sentence_end}]."""
    duration = float(duration)
    if duration <= 0:
        return []
    scs = [s for s in (scenes or []) if float(s["t1"]) > float(s["t0"])] or [{"id": 0, "t0": 0.0, "t1": duration}]
    cuts = sorted({round(float(s["t0"]), 3) for s in scs if float(s["t0"]) > 0.0})
    edges = {0.0, round(duration, 3)}
    for s in scs:
        a, b = float(s["t0"]), min(float(s["t1"]), duration)
        edges.add(round(b, 3))
        for p in lventries.split_points(a, b, _segs_in(segments, a, b), cuts, max_s=target_s):
            edges.add(round(p, 3))
    ed = sorted(e for e in edges if 0.0 <= e <= duration)
    win = [[ed[i], ed[i + 1]] for i in range(len(ed) - 1) if ed[i + 1] - ed[i] > 1e-6]
    changed = True
    while changed and len(win) > 1:   # step 2: tiny windows
        changed = False
        for i, w in enumerate(win):
            if w[1] - w[0] >= min_s - 1e-9:
                continue
            nb = [j for j in (i - 1, i + 1) if 0 <= j < len(win)]
            j = min(nb, key=lambda j: win[j][1] - win[j][0])
            if (max(win[j][1], w[1]) - min(win[j][0], w[0])) <= max_s + 1e-9:
                lo, hi = min(win[j][0], w[0]), max(win[j][1], w[1])
                win[min(i, j)] = [lo, hi]
                del win[max(i, j)]
            else:
                del win[i]
            changed = True
            break
    win = [w for w in win if w[1] - w[0] >= min_s - 1e-9] if duration >= min_s else win
    pm = cutlist.PauseMap(pauses, segments)
    if pm:   # step 3: shared boundaries out of spoken words
        for i in range(len(win) - 1):
            b = win[i][1]
            if abs(b - win[i + 1][0]) > 1e-6:
                continue   # a gap was dropped between the two: nothing is shared
            lo, hi = win[i][0] + min_s, win[i + 1][1] - min_s
            if lo <= hi:
                nb = round(cutlist.snap_boundary(b, pm, lo, hi, SNAP_WINDOW_S), 2)
                win[i][1] = win[i + 1][0] = min(max(nb, lo), hi)
        long = [i for i, w in enumerate(win) if w[1] - w[0] > max_s + 1e-9]   # a boundary that moved out can leave a window over max_s: it is cut in equal parts (no snapping: rare)
        for i in reversed(long):
            a, b = win[i]
            n = int(math.ceil((b - a) / max_s - 1e-9))
            win[i:i + 1] = [[round(a + (b - a) * k / n, 2), round(a + (b - a) * (k + 1) / n, 2)] for k in range(n)]
    sent_ends = lventries._sentence_ends(segments)
    ends_pause = sorted(float(p[0]) for p in pauses if len(p) > 2 and int(p[2]))
    near = lambda t, xs: any(abs(t - x) <= 0.6 for x in xs)   # noqa: E731
    out = []
    for a, b in win:
        out.append({"start_s": round(a, 2), "end_s": round(b, 2), "speech_frac": round(speech_fraction(segments, a, b), 3), "at_cut_start": a <= 0.01 or near(a, cuts), "at_cut_end": abs(b - duration) <= 0.01 or near(b, cuts),
                    "sentence_start": a <= 0.01 or near(a, sent_ends + ends_pause), "sentence_end": abs(b - duration) <= 0.01 or near(b, sent_ends + ends_pause)})
    return out


def prior(w: Dict[str, Any], target_s: float = TARGET_MOMENT_S) -> float:
    """A first guess at how usable a window is, from structure alone (0..1): speech, clean start and end, a length near the target."""
    length = float(w["end_s"]) - float(w["start_s"])
    fit = max(0.0, 1.0 - abs(length - target_s) / target_s)
    clean = 0.5 * (1.0 if (w.get("at_cut_start") or w.get("sentence_start")) else 0.0) + 0.5 * (1.0 if (w.get("at_cut_end") or w.get("sentence_end")) else 0.0)
    return round(0.35 * float(w.get("speech_frac") or 0.0) + 0.45 * clean + 0.2 * fit, 4)


def select_pool(windows: Sequence[Dict[str, Any]], n: int, duration: float) -> List[Dict[str, Any]]:
    """The windows a model will look at: at most `n`, the best prior of each of `n` equal parts of the video (time-stratified: a 2-hour source is seen from start to end), topped up with the best of the rest. Time order."""
    ws = [dict(w, prior=prior(w)) for w in windows]
    if len(ws) <= n:
        return ws
    strata: Dict[int, Dict[str, Any]] = {}
    for w in ws:
        k = min(n - 1, int(((w["start_s"] + w["end_s"]) / 2.0) / max(duration, 1e-9) * n))
        if k not in strata or (w["prior"], -w["start_s"]) > (strata[k]["prior"], -strata[k]["start_s"]):
            strata[k] = w
    chosen = list(strata.values())
    if len(chosen) < n:
        rest = sorted((w for w in ws if all(w is not c for c in chosen)), key=lambda w: (-w["prior"], w["start_s"]))
        chosen += rest[: n - len(chosen)]
    return sorted(chosen, key=lambda w: w["start_s"])


def frame_times(w: Dict[str, Any], light: bool = False) -> List[float]:
    """The moments of the video a window is looked at: the middle for a short window, 30 % and 70 % for a window over 10 s, 15 %, 50 % and 85 % for a light source (a whole clip), on a quarter-second grid."""
    a, b = float(w["start_s"]), float(w["end_s"])
    L = b - a
    fr = (0.15, 0.5, 0.85) if (light and L >= 3.0) else ((0.3, 0.7) if L > 10.0 else (0.5,))
    grid = lambda t: min(max(a, round(t * 4) / 4.0), max(a, b - 0.25))   # noqa: E731
    return sorted({round(grid(a + f * L), 2) for f in fr})


# ------------------------------------------------------------------------------------------------ final selection
def final_score(w: Dict[str, Any]) -> float:
    """0..1: the model's interest (1..5) counts 70 %, the structural prior 30 %; without a model answer (a sheet that failed) the prior stands alone, a little lower."""
    if w.get("interest") is None:
        return round(0.8 * float(w.get("prior") or 0.0), 4)
    return round(0.7 * (max(1, min(5, int(w["interest"]))) - 1) / 4.0 + 0.3 * float(w.get("prior") or 0.0), 4)


def select_final(pool: Sequence[Dict[str, Any]], cap: int, duration: float) -> List[Dict[str, Any]]:
    """The moments kept (at most `cap`) from the described pool, in time order, each with `score`. Dropped first: moments the sheet marked excluded or near-duplicate of a better one, and poor-quality ones while enough good ones remain.
    Then the best: `COVERAGE_SHARE` of the cap is the best moment of each part of the video (so the whole source is represented), the rest the best overall, at least MIN_GAP_S from each other."""
    ws = [dict(w, score=final_score(w)) for w in pool if not w.get("exclude")]
    drop_ids = set()
    for w in sorted(ws, key=lambda w: -w["score"]):   # near-duplicates: the better one stays
        if id(w) in drop_ids:
            continue
        for s in w.get("similar") or []:
            for o in ws:
                if o is not w and o.get("n") == s and o["score"] <= w["score"] and id(o) not in drop_ids:
                    drop_ids.add(id(o))
    ws = [w for w in ws if id(w) not in drop_ids]
    good = [w for w in ws if w.get("quality") != "poor"]
    if len(good) >= min(cap, 3):
        ws = good
    if len(ws) <= cap:
        return sorted(ws, key=lambda w: w["start_s"])
    k_cov = max(1, int(round(cap * COVERAGE_SHARE)))
    picked: Dict[int, Dict[str, Any]] = {}
    for w in ws:
        k = min(k_cov - 1, int(((w["start_s"] + w["end_s"]) / 2.0) / max(duration, 1e-9) * k_cov))
        if k not in picked or (w["score"], -w["start_s"]) > (picked[k]["score"], -picked[k]["start_s"]):
            picked[k] = w
    keep = list(picked.values())
    while len(keep) < cap:   # the best overall: among the (nearly) best-scored, the one farthest from what is already kept, so ties do not pile up at the start of the video
        cands = [w for w in ws if not any(w is c for c in keep) and all(abs(w["start_s"] - c["start_s"]) >= MIN_GAP_S or abs(w["end_s"] - c["end_s"]) >= MIN_GAP_S for c in keep)]
        if not cands:
            break
        top = max(w["score"] for w in cands)
        tied = [w for w in cands if w["score"] >= top - 0.02]
        keep.append(max(tied, key=lambda w: (min(abs(w["start_s"] - c["start_s"]) for c in keep) if keep else 0.0, w["score"], -w["start_s"])))
    for w in sorted(ws, key=lambda w: (-w["score"], w["start_s"])):   # still room (a short source, everything closer than MIN_GAP_S): fill by score
        if len(keep) >= cap:
            break
        if not any(w is c for c in keep):
            keep.append(w)
    return sorted(keep, key=lambda w: w["start_s"])


def to_moment(i: int, w: Dict[str, Any], segments: Sequence[Dict[str, Any]], poster_key: str = "") -> Dict[str, Any]:
    """One stored moment from a described window. The poster key is the S3 key of its frame."""
    a, b = float(w["start_s"]), float(w["end_s"])
    said = said_text(segments, a, b)
    has = float(w.get("speech_frac") or 0.0) >= SPEECH_FRAC_MIN or len(said.split()) >= 3
    return {"id": f"m{i}", "start_s": round(a, 2), "end_s": round(b, 2), "what_is_seen": clamp_words(w.get("seen") or "a scene of the video", SEEN_WORDS), "what_is_said": said if has else "",
            "has_speech": bool(has), "score": round(float(w.get("score", final_score(w))), 3), "why": clamp_words(w.get("why") or "", WHY_WORDS), "poster_key": poster_key}


def enforce_store_budget(header: Dict[str, Any], moments: List[Dict[str, Any]], max_tokens: int = STORE_TOKENS_MAX) -> List[Dict[str, Any]]:
    """Drops the lowest-scored moments until the digest fits `max_tokens` (the stored cap), then renumbers nothing (ids are kept; time order kept)."""
    ms = list(moments)
    base = est_tokens(header_line(header))
    while ms and base + sum(tokens_of(m) for m in ms) > max_tokens and len(ms) > 1:
        worst = min(range(len(ms)), key=lambda i: (ms[i]["score"], -ms[i]["start_s"]))
        del ms[worst]
    return ms


def view(d: Dict[str, Any], max_moments: Optional[int] = None, max_tokens: Optional[int] = None) -> Dict[str, Any]:
    """A stored digest cut to a smaller budget AT READ TIME (the cache holds the full digest; every caller has its own budget): the best-scored moments that fit `max_moments` and `max_tokens` (the header counts), in time order.
    The header tells how many were stored (`moments_stored`) and how many are shown (`moments`), and the real token count of the view."""
    ms = list(d["moments"])
    hdr_t = est_tokens(header_line(d["header"]))
    if max_moments is not None or max_tokens is not None:
        order = sorted(range(len(ms)), key=lambda i: (-ms[i]["score"], ms[i]["start_s"]))
        keep: List[int] = []
        used = hdr_t
        for i in order:
            if max_moments is not None and len(keep) >= max(1, int(max_moments)):
                break
            t = tokens_of(ms[i])
            if max_tokens is not None and keep and used + t > int(max_tokens):
                continue
            keep.append(i)
            used += t
        ms = [ms[i] for i in sorted(keep)]
    out = {**d, "moments": ms, "header": {**d["header"], "moments": len(ms), "moments_stored": len(d["moments"])}}
    while max_tokens is not None and len(out["moments"]) > 1 and digest_tokens(out) > int(max_tokens):   # the per-line counts round up: the real count of the whole text decides
        ms = sorted(out["moments"], key=lambda m: (m["score"], -m["start_s"]))[1:]
        out["moments"] = sorted(ms, key=lambda m: m["start_s"])
        out["header"]["moments"] = len(out["moments"])
    out["header"]["tokens"] = digest_tokens(out)
    return out


def light_window(duration: float) -> Dict[str, Any]:
    return {"start_s": 0.0, "end_s": round(float(duration), 2), "speech_frac": 0.0, "at_cut_start": True, "at_cut_end": True, "sentence_start": True, "sentence_end": True}


# ------------------------------------------------------------------------------------------------ the document
def build(did: str, user_id: str, ident: Dict[str, Any], facts: Dict[str, Any], *, gist: str, language: str, has_speech: bool, moments: List[Dict[str, Any]], light: bool, degraded: bool = False,
          now: Optional[float] = None, cost: Optional[Dict[str, Any]] = None, speech: Optional[Dict[str, Any]] = None, notes: Optional[List[str]] = None, speech_s: Optional[float] = None, face: Any = None) -> Dict[str, Any]:
    """The digest document (schema vmk.digest.v1). The header's `tokens` is the real count of `render_text` of the stored digest."""
    import time as _t
    t = _t.time() if now is None else now
    hdr = {"duration_s": round(float(facts.get("duration_s") or 0.0), 2), "has_audio": bool(facts.get("has_audio")), "has_speech": bool(has_speech), "language": language or "", "gist": clamp_chars(gist, GIST_CHARS),
           "kind": "light" if light else "full", "width": int(facts.get("width") or 0), "height": int(facts.get("height") or 0), "degraded": bool(degraded)}
    if speech_s is not None:
        hdr["speech_s"] = round(float(speech_s), 1)   # seconds of speech in the whole source: a trip video with two comments says 6, a talk says 6,000 (`has_speech` alone cannot tell them apart)
    box = _clean_face(face)
    if box:
        hdr["face"] = box   # R337c: where the speaker's head is (engine/face_box.py), shares of the picture; a key only when a clean box was found (a digest without one is exactly what it was: no version change)
    ms = enforce_store_budget(hdr, moments)
    hdr.update(moments=len(ms), moments_stored=len(ms))
    d = {"schema": SCHEMA, "version": VERSION, "digest_id": did, "source": {"kind": ident["kind"], "ref": ident["ref"]}, "header": hdr, "moments": ms,
         "created_at": _iso(t), "expires_at": _iso(t + CACHE_DAYS * 86400), "params": {"light_max_s": LIGHT_MAX_S, "moments_cap": moments_cap(hdr["duration_s"]), "target_moment_s": TARGET_MOMENT_S}}
    if speech:
        d["speech"] = speech
    if notes:
        d["notes"] = notes[:8]
    if cost:
        d["cost"] = cost
    d["header"]["tokens"] = digest_tokens(d)
    return d


def _clean_face(v: Any) -> Optional[Dict[str, float]]:
    try:
        from engine.split_rules import clean_face
        return clean_face(v) if v else None
    except Exception:   # noqa: BLE001 - no checker (an older bundle): no face
        return None


def _iso(t: float) -> str:
    from datetime import datetime, timezone
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def validate(d: Dict[str, Any]) -> List[str]:
    """The problems of a digest document (empty = valid): schema, ordered non-overlapping moments of 2.5 to 20 s inside the video (a light source is one moment of any length), required text, scores 0..1."""
    errs: List[str] = []
    if d.get("schema") != SCHEMA:
        errs.append("schema")
    h = d.get("header") or {}
    for k in ("duration_s", "has_audio", "has_speech", "language", "gist", "kind", "moments", "tokens"):
        if k not in h:
            errs.append(f"header.{k}")
    ms = d.get("moments") or []
    if not ms:
        errs.append("no moments")
    prev = -1.0
    for m in ms:
        for k in ("id", "start_s", "end_s", "what_is_seen", "what_is_said", "has_speech", "score", "why", "poster_key"):
            if k not in m:
                errs.append(f"{m.get('id')}.{k}")
        if not str(m.get("what_is_seen") or "").strip():
            errs.append(f"{m.get('id')}.what_is_seen empty")   # required even with no sound
        a, b = float(m.get("start_s", 0)), float(m.get("end_s", 0))
        L = b - a
        if h.get("kind") != "light" and not (MIN_MOMENT_S - 1e-6 <= L <= MAX_MOMENT_S + 1e-6):
            errs.append(f"{m.get('id')} length {L:g}")
        if a < prev - 1e-6:
            errs.append(f"{m.get('id')} order")
        if a < -1e-6 or b > float(h.get("duration_s", 0)) + 0.05:
            errs.append(f"{m.get('id')} outside the video")
        if not 0.0 <= float(m.get("score", 0)) <= 1.0:
            errs.append(f"{m.get('id')} score")
        prev = b - 1e-6
    return errs


# ------------------------------------------------------------------------------------------------ cost
MODEL_USD_PER_SHEET = 0.0004     # E: one 10-cell sheet through the small vision model (about 750 image + 600 text tokens in, 450 out at Haiku 5.5 list prices), rounded up
GIST_USD_FIXED, GIST_USD_PER_POOL = 0.003, 0.0002   # E: ONE call of the bigger model over the pool lines (about 4,000 tokens in and 1,200 out for the 87 lines of a 2-hour source: 0.02)
SCREEN_USD = 0.002               # E: the safety reading of one contact sheet (+ the second opinion only on an unsafe verdict)
TEXT_CHECK_USD = 0.004           # E: up to two small safety calls over sampled transcript text
CAP_FIXED_USD, CAP_USD_PER_MIN = 0.05, 0.02


def estimate_cost(duration_s: float, has_audio: bool = True, speech: bool = True) -> Dict[str, float]:
    """What a digest of this source is expected to cost us, in USD (E until measured; the live check replaces it): Transcribe per started chunk (only when there is speech), the model sheets and the gist, the compute at the Lambda list
    price. `max_usd` assumes speech everywhere and is what the daily ceiling reserves; `typical_usd` assumes no speech in two thirds of long sources (trip video) and is the one to quote."""
    d = max(0.0, float(duration_s))
    light = is_light(d)
    cap = moments_cap(d)
    sheets = 1 if light else int(math.ceil(pool_size(cap) / 10.0))
    chunks = media_chunks(d)
    stt_full = sum(lvstt.billed_seconds(b - a) for a, b in chunks) / 60.0 * lvstt.LV_TRANSCRIBE_USD_PER_MIN if has_audio else 0.0
    model = SCREEN_USD + sheets * MODEL_USD_PER_SHEET + (0.0 if light else GIST_USD_FIXED + GIST_USD_PER_POOL * pool_size(cap) + TEXT_CHECK_USD)
    per_min = pricing.compute_seconds_per_min("1080p_h264") * pricing.COMPUTE_CALIBRATION * pricing.LAMBDA_USD_PER_S
    compute = (0.0 if light else d / 60.0 * per_min) + (0.00005 * max(1.0, d / 20.0) if light else 0.0) + 0.0006 * sheets + 0.0004
    return {"max_usd": round(stt_full + model + compute, 5), "typical_usd": round((stt_full if speech else 0.0) + model + compute, 5), "transcribe_usd": round(stt_full, 5), "model_usd": round(model, 5),
            "compute_usd": round(compute, 5)}


def media_chunks(duration_s: float) -> List[Tuple[float, float]]:
    from lv import media
    return media.chunk_plan(float(duration_s)) if duration_s > 0 else []


def cap_usd(duration_s: float) -> float:
    """The hard cost cap of one digest on its job row: 0.05 + 0.02 per source minute (about 2.8x the estimate with speech everywhere; the ledger refuses a paid step that would pass it)."""
    return round(CAP_FIXED_USD + CAP_USD_PER_MIN * max(0.0, float(duration_s)) / 60.0, 4)


def cost_record(row: Dict[str, Any]) -> Dict[str, Any]:
    """`c_digest` from the job row's counters (micro-dollars): what this digest really cost, by part. Charged to NO customer here; the caller attributes it to the video row."""
    g = lambda k: float(row.get(k, 0) or 0) / 1e6   # noqa: E731
    tot = g("committed_micros")
    return {"c_digest_usd": round(tot, 6), "transcribe_usd": round(g("usd_transcribe_micros"), 6), "bedrock_usd": round(g("usd_bedrock_micros"), 6), "compute_usd": round(g("usd_compute_micros"), 6),
            "transcribe_seconds": round(g("usd_transcribe_micros") / lvstt.LV_TRANSCRIBE_USD_PER_MIN * 60.0, 1), "model_calls": int(row.get("model_calls", 0) or 0), "images": int(row.get("model_images", 0) or 0), "tokens_in": int(row.get("tokens_in", 0) or 0),
            "tokens_out": int(row.get("tokens_out", 0) or 0)}


def to_json(d: Dict[str, Any]) -> str:
    return json.dumps(d, ensure_ascii=False, separators=(",", ":"))


# ------------------------------------------------------------------------------------------------ R314: the spoken words kept beside a digest
def words_key(user_id: str, did: str) -> str:
    return prefix(user_id, did) + WORDS_FILE


def words_doc(did: str, words: List[List[Any]], *, language: str, duration_s: float, complete: bool, text_checked: bool, now: Optional[float] = None) -> Dict[str, Any]:
    """`dg/<user>/<digest>/words.json` (schema vmk.words.v1): every spoken word of the source as [start, end, text, speaker] in SOURCE seconds, in time order.
    `complete`: every chunk with sound was transcribed (false when a Transcribe job failed: part of the speech is missing). `text_checked`: ALL the words went through the create flow's text check and the model answered
    (false when the check fell back on the word screen or the text was sampled): the caller may only show or play the speech as the person's own when both are true. `has_speech`: at least one word."""
    import time as _t
    t = _t.time() if now is None else now
    return {"schema": WORDS_SCHEMA, "digest_id": did, "language": language or "", "duration_s": round(float(duration_s or 0.0), 2), "has_speech": bool(words), "complete": bool(complete), "text_checked": bool(text_checked),
            "count": len(words), "words": words, "created_at": _iso(t), "expires_at": _iso(t + CACHE_DAYS * 86400)}
