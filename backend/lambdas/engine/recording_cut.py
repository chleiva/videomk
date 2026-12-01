"""R326(a), recording-led videos, slice 4: CUT the person's own recording (docs/RECORDING_LED_SLICE4_CUT.md).

Pure and deterministic: no model, no AWS, no network. Input: the spoken words with their times (`recording.json`), the length of the file and, when the caller has it, the loudness of the sound
(`energy_db`). Output: the pieces of the source that are KEPT, in source seconds, on the 30 fps grid; `spine_of` turns them into the plan's spine (the one structure every layer follows).

  clean_keeps        dead air and long silences out; fillers (um, eh) out when asked, from the word list only; cuts fall in the silence between two words, never on a word;
  highlight_keeps    "the best parts" / a target length: sentences scored by speech density, loudness, sentence ending and length, chosen greedily to fit the target, played in the original order;
  spine_of           kept pieces of one or several sources -> spine entries (frame exact, output times continuous).

What the render does with the result needs nothing new: every spine entry is one render chunk (frame-exact re-encode from the original, the same encoder arguments as every other segment, so the
stream-copy stitch holds), the sound is cut along the same entries with a 20 ms fade in and out of each piece (no click), and every layer follows the cuts through `to_output` / `retime`.
"""
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

FPS = 30
Span = Tuple[float, float]
Word = List[Any]   # [t0, t1, text, speaker] as `recording_plan.clean_words` gives them

# ---- dead air (seconds)
LONG_GAP_S = 0.9            # a silence between two words this long is dead air
PAD_GAP_S = 0.20            # what stays of it on each side (the person's own breath), so a pause is shortened to 0.4 s, never removed
PAD_FILLER_S = 0.15         # around a removed filler
LEAD_KEEP_S = 0.30          # silence kept before the first word
TAIL_KEEP_S = 0.60          # and after the last one
MIN_REMOVE_S = 0.30         # a smaller cut is not worth a join
MIN_KEEP_S = 1.0            # a piece shorter than this between two cuts is not made: the pause beside it stays (fewer, longer render chunks)
MIN_RESULT_S = 3.0          # a cut shorter than this is not a video: the recording stays whole
MAX_CUTS = 120              # a render chunk per cut: the longest pauses are cut first
SPEECH_GAP_S = 0.7          # a silence this long ends a sentence for the highlight scorer (as the cue builder's PAUSE_BREAK_S)

# ---- fillers: whole tokens only, from the word list; never a word that has a meaning in the language ("este", "so")
FILLERS: Dict[str, Tuple[str, ...]] = {
    "en": ("um", "umm", "uh", "uhh", "uhm", "er", "erm", "hmm", "mm", "mmm"),
    "es": ("eh", "ehh", "em", "emm", "ehm", "mm", "mmm", "hmm", "um", "uh"),
}
FILLER_MAX_S = 1.2          # a "filler" that lasts longer is a mis-heard word

# ---- highlights
MIN_UNIT_S, MAX_UNIT_S = 1.5, 14.0
UNIT_PAD_S = 0.15
JOIN_GAP_S = 0.5            # chosen units this close are one piece
DEFAULT_SHARE, DEFAULT_MIN_S, DEFAULT_MAX_S = 0.4, 20.0, 60.0
MIN_HIGHLIGHT_SOURCE_S = 25.0   # a shorter recording has no "best parts"
WEIGHTS = {"density": 0.35, "energy": 0.30, "length": 0.20, "ending": 0.15}
FILLER_PENALTY = 0.5
SENT_END = (".", "?", "!", "。", "？", "！", "…")
_TOKEN = re.compile(r"[^\w]+", re.UNICODE)

HOP_S = 0.02                # energy frames


# ------------------------------------------------------------------------------------------------ small helpers
def _snap_up(t: float) -> float:
    return math.ceil(t * FPS - 1e-6) / FPS


def _snap_down(t: float) -> float:
    return math.floor(t * FPS + 1e-6) / FPS


def norm(text: Any) -> str:
    return _TOKEN.sub("", str(text or "").lower())


def is_filler(word: Sequence[Any], lang: str) -> bool:
    toks = FILLERS.get(str(lang or "").split("-")[0].lower())
    if not toks:
        return False
    return norm(word[2]) in toks and 0 < float(word[1]) - float(word[0]) <= FILLER_MAX_S


def merge(spans: Sequence[Span], gap: float = 0.0) -> List[Span]:
    out: List[List[float]] = []
    for a, b in sorted((float(a), float(b)) for a, b in spans if float(b) > float(a)):
        if out and a <= out[-1][1] + gap + 1e-9:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def complement(removed: Sequence[Span], duration: float) -> List[Span]:
    """The pieces of [0, duration] that are not in `removed`."""
    out: List[Span] = []
    at = 0.0
    for a, b in merge(removed):
        if a > at:
            out.append((at, a))
        at = max(at, b)
    if duration > at:
        out.append((at, duration))
    return out


def intersect(xs: Sequence[Span], ys: Sequence[Span]) -> List[Span]:
    out: List[Span] = []
    ys = merge(ys)
    for a, b in merge(xs):
        for c, d in ys:
            lo, hi = max(a, c), min(b, d)
            if hi - lo > 1e-9:
                out.append((lo, hi))
    return out


def total(spans: Sequence[Span]) -> float:
    return round(sum(b - a for a, b in spans), 3)


# ------------------------------------------------------------------------------------------------ the sound (optional)
def energy_db(samples: Any, sr: int, hop_s: float = HOP_S) -> List[float]:
    """Loudness per frame of `hop_s` seconds, in dB (RMS of mono samples in -1..1; -90 for digital silence). numpy only; the caller decodes the sound (see `read_energy`)."""
    import numpy as np
    x = np.asarray(samples, dtype=np.float32)
    n = max(1, int(round(sr * hop_s)))
    k = len(x) // n
    if k == 0:
        return []
    frames = x[: k * n].reshape(k, n).astype(np.float64)
    rms = np.sqrt((frames ** 2).mean(axis=1))
    return [round(float(v), 2) for v in 20.0 * np.log10(np.maximum(rms, 10 ** (-90 / 20)))]


def read_energy(ffmpeg: str, src: str, *, input_args: Sequence[str] = (), timeout: int = 120, sr: int = 8000) -> List[float]:
    """The sound of `src` as `energy_db` frames: one ffmpeg process decodes mono 8 kHz and the numbers are made here. [] when the file has no sound (the cut then uses the words alone)."""
    import subprocess

    import numpy as np
    proc = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", *input_args, "-i", src, "-vn", "-sn", "-dn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
                          capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
    if proc.returncode != 0 or not proc.stdout:
        return []
    return energy_db(np.frombuffer(proc.stdout, dtype="<i2").astype(np.float32) / 32768.0, sr)


def _pct(vals: Sequence[float], p: float) -> float:
    s = sorted(vals)
    return s[min(len(s) - 1, max(0, int(round(p * (len(s) - 1)))))] if s else -90.0


def _frames(db: Sequence[float], a: float, b: float, hop: float = HOP_S) -> List[float]:
    return list(db[max(0, int(a / hop)): max(0, int(math.ceil(b / hop)))])


def speech_threshold(db: Sequence[float]) -> float:
    """Below this a frame is silence for the cut: 22 dB under the loud end of the recording (the 90th percentile of the frames that are not digital silence)."""
    live = [v for v in db if v > -80.0]
    return _pct(live, 0.9) - 22.0 if live else -90.0


def quiet(db: Sequence[float], a: float, b: float, thr: Optional[float] = None) -> bool:
    """Is [a, b] silence in the sound: nearly all of its frames (90 %) under the threshold. True with no sound to look at."""
    if not db:
        return True
    fr = _frames(db, a, b)
    if not fr:
        return True
    return _pct(fr, 0.9) <= (speech_threshold(db) if thr is None else thr)


def snap_quiet(t: float, lo: float, hi: float, db: Sequence[float], radius: float = 0.08) -> float:
    """The quietest instant (a frame of the grid) within `radius` of `t`, kept inside [lo, hi]; `t` itself with no sound or no room."""
    if not db or hi <= lo:
        return t
    best, best_v = t, None
    steps = int(radius * FPS) + 1
    for i in range(-steps, steps + 1):
        c = round(t * FPS) / FPS + i / FPS
        if c < lo or c > hi:
            continue
        fr = _frames(db, c - 0.01, c + 0.01)
        v = sum(fr) / len(fr) if fr else 0.0
        if best_v is None or v < best_v - 1e-9 or (abs(v - best_v) <= 1e-9 and abs(c - t) < abs(best - t)):
            best, best_v = c, v
    return best


# ------------------------------------------------------------------------------------------------ clean: dead air, long silences, fillers
def removals(words: Sequence[Word], duration: float, *, lang: str = "", fillers: bool = False, long_gap: float = LONG_GAP_S, db: Sequence[float] = ()) -> List[Span]:
    """The silences of the source to take out, sorted, on the frame grid, every one BETWEEN two words (or before the first / after the last): a word is never cut and never touched. A silence
    keeps PAD_GAP_S of itself on each side. With `db` a span is also looked at in the sound: it is cut only where the sound is quiet, and its two ends move to the quietest instant beside them."""
    spoken = [w for w in words if not (fillers and is_filler(w, lang))]
    if not spoken:
        return []
    out: List[Span] = []

    def put(a: float, b: float, lo: float, hi: float) -> None:
        a, b = _snap_up(max(a, lo)), (duration if hi >= duration - 1e-9 else _snap_down(min(b, hi)))   # a cut to the end of the file takes the last fraction of a frame too
        if db:
            a = _snap_up(snap_quiet(a, lo, b, db))
            b = b if b >= duration - 1e-9 else _snap_down(snap_quiet(b, a, hi, db))
            if b - a >= MIN_REMOVE_S and not quiet(db, a, b):   # sound where the words say silence (laughter, music, a missed word): left alone
                return
        if b - a >= MIN_REMOVE_S:
            out.append((a, b))

    first, last = spoken[0], spoken[-1]
    lead_end = float(first[0]) - LEAD_KEEP_S
    if lead_end >= MIN_REMOVE_S:
        put(0.0, lead_end, 0.0, lead_end)
    tail_start = float(last[1]) + TAIL_KEEP_S
    if duration - tail_start >= MIN_REMOVE_S:
        put(tail_start, duration, tail_start, duration)
    for a, b in zip(spoken, spoken[1:]):
        g0, g1 = float(a[1]), float(b[0])
        has_filler = fillers and any(g0 - 1e-6 <= float(w[0]) and float(w[1]) <= g1 + 1e-6 for w in words if w is not a and w is not b and is_filler(w, lang))
        if g1 - g0 >= long_gap:
            put(g0 + PAD_GAP_S, g1 - PAD_GAP_S, g0, g1)
        elif has_filler and g1 - g0 >= 2 * PAD_FILLER_S + MIN_REMOVE_S:
            put(g0 + PAD_FILLER_S, g1 - PAD_FILLER_S, g0, g1)
    return merge(out)


def _enforce(removed: List[Span], duration: float) -> List[Span]:
    """MIN_KEEP_S and MAX_CUTS: a kept piece shorter than MIN_KEEP_S between two cuts is not made (the shorter cut beside it is dropped); at most MAX_CUTS cuts (the longest stay)."""
    rem = sorted(removed)
    changed = True
    while changed and rem:
        changed = False
        bounds = [0.0] + [x for r in rem for x in r] + [duration]
        for i in range(len(rem) + 1):
            a, b = bounds[2 * i], bounds[2 * i + 1]
            if 1e-9 < b - a < MIN_KEEP_S - 1e-9:   # (an empty piece beside a cut at the very start or end is no piece)
                cand = [j for j in (i - 1, i) if 0 <= j < len(rem)]
                if cand:
                    rem.pop(min(cand, key=lambda j: rem[j][1] - rem[j][0]))
                    changed = True
                    break
    if len(rem) > MAX_CUTS:
        rem = sorted(sorted(rem, key=lambda r: -(r[1] - r[0]))[:MAX_CUTS])
    return rem


def _filler_cuts(words: Sequence[Word], lang: str, db: Sequence[float]) -> List[Span]:
    out: List[Span] = []
    for i, w in enumerate(words):
        if not is_filler(w, lang):
            continue
        lo = float(words[i - 1][1]) if i else 0.0
        hi = float(words[i + 1][0]) if i + 1 < len(words) else float(w[1]) + 0.5
        a, b = _snap_up(max(float(w[0]) - 0.02, lo + 0.04)), _snap_down(min(float(w[1]) + 0.02, hi - 0.04))
        if db:
            a = _snap_up(snap_quiet(a, lo, b, db, 0.04))
            b = _snap_down(snap_quiet(b, a, hi, db, 0.04))
        if b - a >= 0.10:
            out.append((a, b))
    return out


def clean_keeps(words: Sequence[Word], duration: float, *, lang: str = "", fillers: bool = False, long_gap: float = LONG_GAP_S, db: Sequence[float] = ()) -> Dict[str, Any]:
    """-> {keep: [(a, b)], removed_s, cuts, fillers}: the recording with its dead air (and fillers, when asked) out. No words: nothing is cut. A result under MIN_RESULT_S: nothing is cut."""
    whole = {"keep": [(0.0, round(duration, 3))], "removed_s": 0.0, "cuts": 0, "fillers": 0}
    if not words or duration <= 0:
        return whole
    rem = removals(words, duration, lang=lang, fillers=fillers, long_gap=long_gap, db=db)
    if fillers:
        rem = merge([*rem, *_filler_cuts(words, lang, db)])
    rem = _enforce(rem, duration)
    keep = [(round(a, 3), round(b, 3)) for a, b in complement(rem, duration)]
    if not rem or total(keep) < MIN_RESULT_S:
        return whole
    n_fill = sum(1 for w in words if fillers and is_filler(w, lang) and any(a - 1e-6 <= float(w[0]) + 0.02 and float(w[1]) - 0.02 <= b + 1e-6 for a, b in rem))
    return {"keep": keep, "removed_s": round(duration - total(keep), 3), "cuts": len(rem), "fillers": n_fill}


# ------------------------------------------------------------------------------------------------ highlights
def sentences(words: Sequence[Word]) -> List[List[Word]]:
    """Words -> sentences: a sentence ends at a sentence mark or a silence of SPEECH_GAP_S; one longer than MAX_UNIT_S is cut at its longest silence."""
    out: List[List[Word]] = []
    cur: List[Word] = []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        if nxt is None or str(w[2]).rstrip().endswith(SENT_END) or float(nxt[0]) - float(w[1]) >= SPEECH_GAP_S:
            out.append(cur)
            cur = []
    res: List[List[Word]] = []
    for s in out:
        stack = [s]
        while stack:
            u = stack.pop(0)
            if len(u) > 3 and float(u[-1][1]) - float(u[0][0]) > MAX_UNIT_S:
                k = max(range(1, len(u)), key=lambda j: (float(u[j][0]) - float(u[j - 1][1]), -abs(j - len(u) / 2)))
                stack[0:0] = [u[:k], u[k:]]
            else:
                res.append(u)
    return res


def units(words: Sequence[Word]) -> List[List[Word]]:
    """Sentences grouped into units of MIN_UNIT_S..MAX_UNIT_S (a short sentence joins the next), each one starting and ending on a word."""
    out: List[List[Word]] = []
    cur: List[Word] = []
    for s in sentences(words):
        cur = cur + s
        if float(cur[-1][1]) - float(cur[0][0]) >= MIN_UNIT_S:
            out.append(cur)
            cur = []
    if cur:
        if out and float(cur[-1][1]) - float(out[-1][0][0]) <= MAX_UNIT_S:
            out[-1] = out[-1] + cur
        else:
            out.append(cur)
    return out


def _length_score(d: float) -> float:
    """1 for a unit of 4..9 s, falling to 0 at MIN_UNIT_S / MAX_UNIT_S."""
    if 4.0 <= d <= 9.0:
        return 1.0
    return max(0.0, (d - MIN_UNIT_S) / (4.0 - MIN_UNIT_S)) if d < 4.0 else max(0.0, (MAX_UNIT_S - d) / (MAX_UNIT_S - 9.0))


def score_units(us: Sequence[Sequence[Word]], *, lang: str = "", db: Sequence[float] = ()) -> List[Dict[str, Any]]:
    """[{a, b, score, parts}] for every unit. density = words per second against the recording's median (capped at 1.5x); energy = the unit's mean level between the recording's quiet and loud
    ends (left out with no sound: its weight goes to the others); ending = the unit ends on a sentence mark (1) or on a silence (0.6); length = `_length_score`; fillers take FILLER_PENALTY x their share."""
    rows: List[Dict[str, Any]] = []
    dens = [len(u) / max(0.2, float(u[-1][1]) - float(u[0][0])) for u in us]
    med = sorted(dens)[len(dens) // 2] if dens else 1.0
    live = [v for v in db if v > -80.0]
    lo, hi = (_pct(live, 0.1), _pct(live, 0.9)) if live else (0.0, 0.0)
    w = dict(WEIGHTS)
    if not (db and hi - lo > 3.0):
        extra = w.pop("energy")
        for k in w:
            w[k] += extra / len(w)
    for u, dn in zip(us, dens):
        a, b = float(u[0][0]), float(u[-1][1])
        parts = {"density": min(dn / med, 1.5) / 1.5 if med > 0 else 0.0, "length": _length_score(b - a), "ending": 1.0 if str(u[-1][2]).rstrip().endswith(SENT_END) else 0.6}
        if "energy" in w:
            fr = _frames(db, a, b)
            parts["energy"] = min(1.0, max(0.0, ((sum(fr) / len(fr)) - lo) / (hi - lo))) if fr else 0.5
        s = sum(w[k] * parts[k] for k in w)
        fill = sum(1 for x in u if is_filler(x, lang)) / max(1, len(u))
        rows.append({"a": a, "b": b, "score": round(s - FILLER_PENALTY * fill, 4), "parts": {k: round(v, 3) for k, v in parts.items()}})
    return rows


def default_target(duration: float) -> float:
    return round(min(duration, max(DEFAULT_MIN_S, min(DEFAULT_MAX_S, duration * DEFAULT_SHARE))), 1)


def highlight_keeps(words: Sequence[Word], duration: float, target_s: Optional[float] = None, *, lang: str = "", db: Sequence[float] = ()) -> Dict[str, Any]:
    """-> {keep: [(a, b)], removed_s, cuts, units, chosen, target_s, reached}: the best parts, in the order they were said, together at most `target_s` long (no target: 40 % of the recording,
    20 to 60 s). The choice is greedy by score (ties: the earlier unit); a unit is cut at its word edges plus UNIT_PAD_S of the silence beside it (never past the middle of the silence), so
    no neighbouring word is touched. No words, a recording under MIN_HIGHLIGHT_SOURCE_S, or a target that is the whole recording: the recording stays whole."""
    whole = {"keep": [(0.0, round(duration, 3))], "removed_s": 0.0, "cuts": 0, "units": 0, "chosen": 0, "target_s": round(duration, 1), "reached": 1.0}
    if not words or duration < MIN_HIGHLIGHT_SOURCE_S:
        return whole
    target = float(target_s) if target_s else default_target(duration)
    if target >= duration - 1.0:
        return whole
    us = units(words)
    rows = score_units(us, lang=lang, db=db)
    ends = [(float(w[0]), float(w[1])) for w in words]

    def padded(u: Sequence[Word]) -> Span:
        a, b = float(u[0][0]), float(u[-1][1])
        before = max([e for s, e in ends if e <= a + 1e-6] or [0.0])
        after = min([s for s, e in ends if s >= b - 1e-6] or [duration])
        return max(a - UNIT_PAD_S, (before + a) / 2.0), min(b + UNIT_PAD_S, (b + after) / 2.0, duration)   # (the grid is `spine_of`'s: a cut is within one frame of where it is put)
    cand = [(r, padded(u)) for r, u in zip(rows, us)]
    order = sorted(range(len(cand)), key=lambda i: (-cand[i][0]["score"], cand[i][0]["a"]))
    chosen: List[int] = []
    keep: List[Span] = []
    for i in order:
        a, b = cand[i][1]
        if b - a < 0.5:
            continue
        tentative = merge([*keep, (a, b)], gap=JOIN_GAP_S)
        if total(tentative) > target + 1e-9:
            continue
        chosen.append(i)
        keep = tentative
        if total(keep) >= target - 0.05:
            break
    if not chosen:
        return {**whole, "units": len(us)}
    keep = [(round(a, 3), round(b, 3)) for a, b in keep]
    if total(keep) < MIN_RESULT_S:
        return {**whole, "units": len(us)}
    cuts = len(keep) - 1 + (1 if keep[0][0] > 0 else 0) + (1 if keep[-1][1] < duration else 0)
    return {"keep": keep, "removed_s": round(duration - total(keep), 3), "cuts": cuts, "units": len(us), "chosen": len(chosen), "target_s": round(target, 1), "reached": round(total(keep) / target, 3)}


# ------------------------------------------------------------------------------------------------ the spine
def spine_of(parts: Sequence[Tuple[str, Sequence[Span], float]], reason: str = "cut") -> List[Dict[str, Any]]:
    """Kept pieces of one or several sources, in the order given -> the plan's spine: [{src, src_start, src_end, out_start, out_end, reason}]. `parts`: [(source id, [(a, b)], source length)].
    Pieces are put on the 30 fps grid (start to the nearest frame, length a whole number of frames, never past the file); output times are continuous. A piece under one frame is dropped."""
    spine: List[Dict[str, Any]] = []
    f = 0
    for sid, keeps, length in parts:
        for a, b in keeps:
            a0 = max(0.0, round(float(a) * FPS) / FPS)
            n = int(math.floor((min(float(b), float(length)) - a0) * FPS + 1e-6))
            if n < 1:
                continue
            spine.append({"src": sid, "src_start": round(a0, 6), "src_end": round(a0 + n / FPS, 6), "out_start": round(f / FPS, 6), "out_end": round((f + n) / FPS, 6), "reason": reason})
            f += n
    return spine


def stats_of(spine: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    pieces = [round(float(e["out_end"]) - float(e["out_start"]), 3) for e in spine]
    return {"pieces": len(pieces), "seconds": round(sum(pieces), 3), "shortest": min(pieces) if pieces else 0.0}
