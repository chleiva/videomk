"""R370: the static Amazon Transcribe custom vocabulary of a recording. docs/STT_VOCABULARY_R370.md.

One vocabulary per language code (Transcribe ties a vocabulary to exactly one language code), made from the file `vocab/<code>.txt` shipped in the Lambda bundle. The name is `vmk-<code>-<hash8>` with the hash of the
file's phrases, so a changed file is a NEW vocabulary and never half-updates a live one. `backend/scripts/stt_vocab_sync.py --apply` creates it per stage. A job uses it ONLY when `GetVocabulary` says READY; anything else
(no file for the language, not created yet, PENDING/FAILED, no permission, any error) means today's call without it: a vocabulary never fails a job. Custom vocabularies have no per-minute surcharge. Cached per container.
"""
import hashlib
import os
import re
import time
from typing import Any, Dict, List, Optional

VOCAB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vocab")
NAME_PREFIX = "vmk-"
PHRASE_RE = re.compile(r"^[A-Za-zÀ-ſ]+(?:['’-][A-Za-zÀ-ſ]+)*$")   # letters, joined by hyphens (or an apostrophe): the list format
NEGATIVE_TTL_S = 300.0     # a vocabulary created after a container started is found within five minutes
_cache: Dict[str, Any] = {}


def enabled() -> bool:
    return os.environ.get("STT_VOCAB", "1") != "0"


def languages() -> List[str]:
    try:
        return sorted(f[:-4] for f in os.listdir(VOCAB_DIR) if f.endswith(".txt"))
    except OSError:
        return []


def load_phrases(lang: str, vocab_dir: Optional[str] = None) -> List[str]:
    """The phrases of `vocab/<lang>.txt` (comments and blank lines dropped, duplicates dropped, order kept); [] when the language has no file."""
    if not re.match(r"^[a-z]{2,3}-[A-Z]{2}$", str(lang or "")):
        return []
    path = os.path.join(vocab_dir or VOCAB_DIR, f"{lang}.txt")
    try:
        with open(path, encoding="utf-8") as f:
            lines = [ln.strip() for ln in f]
    except OSError:
        return []
    return list(dict.fromkeys(ln for ln in lines if ln and not ln.startswith("#")))


def content_hash(phrases: List[str]) -> str:
    return hashlib.sha256("\n".join(phrases).encode("utf-8")).hexdigest()[:8]


def vocab_name(lang: str, vocab_dir: Optional[str] = None) -> Optional[str]:
    """`vmk-es-US-1a2b3c4d`, or None when there is no vocabulary for the language. Allowed characters of a Transcribe vocabulary name: 0-9 a-z A-Z . _ -"""
    ph = load_phrases(lang, vocab_dir)
    return f"{NAME_PREFIX}{lang}-{content_hash(ph)}" if ph else None


def ready_vocabulary(tc: Any, lang: Optional[str], now: Optional[float] = None) -> Optional[str]:
    """The vocabulary name for `lang` when it exists and is READY in the client's region, else None. Never raises. Cached per container (a READY answer for good, a miss for NEGATIVE_TTL_S)."""
    if not lang or not enabled():
        return None
    name = vocab_name(lang)
    if not name:
        return None
    t = time.time() if now is None else now
    hit = _cache.get(name)
    if hit is not None and (hit[0] or t - hit[1] < NEGATIVE_TTL_S):
        return name if hit[0] else None
    ok = False
    try:
        v = tc.get_vocabulary(VocabularyName=name)
        ok = v.get("VocabularyState") == "READY" and v.get("LanguageCode") in (None, lang)
    except Exception:   # noqa: BLE001 - not created, no permission, throttled: today's call
        ok = False
    _cache[name] = (ok, t)
    return name if ok else None


def with_vocabulary(args: Dict[str, Any], tc: Any) -> Optional[str]:
    """Adds `Settings.VocabularyName` to StartTranscriptionJob arguments of a FIXED language (LanguageCode) when its vocabulary is READY; returns the name used, else None and `args` is untouched. (Language identification
    modes are left alone: the vocabulary of a language that is only guessed is not worth a failed job.)"""
    name = ready_vocabulary(tc, args.get("LanguageCode"))
    if name:
        args["Settings"] = {**(args.get("Settings") or {}), "VocabularyName": name}
    return name


def without_vocabulary(args: Dict[str, Any]) -> Dict[str, Any]:
    """The same arguments with no vocabulary (the retry when a job start is refused over it)."""
    out = dict(args)
    st = {k: v for k, v in (out.get("Settings") or {}).items() if k != "VocabularyName"}
    if st:
        out["Settings"] = st
    else:
        out.pop("Settings", None)
    return out
