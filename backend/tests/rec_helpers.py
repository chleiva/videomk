"""Shared fixtures of the recording-led tests (R314): an INVENTED talk in Spanish about baking bread (no real person's words), as an Amazon Transcribe output document with word times that follow simple, fixed
rules, and a fake of the translation model that answers in the typed shape. No network, no model, no AWS, USD 0."""
import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

# (sentence, pause in seconds AFTER it). The long pause after the second sentence must start a new cue by itself.
BREAD_ES: Sequence[Tuple[str, float]] = (
    ("Hola a todos.", 0.45),
    ("Hoy vamos a hacer pan en casa, paso a paso.", 1.2),
    ("Primero mezclamos la harina con el agua tibia y una pizca de sal.", 0.5),
    ("Después añadimos la levadura y amasamos durante diez minutos.", 0.45),
    ("La masa tiene que descansar una hora, hasta que doble su tamaño.", 0.5),
    ("Luego le damos forma y la dejamos reposar otra vez.", 0.4),
    ("Por último, la horneamos a doscientos grados durante cuarenta minutos.", 0.6),
    ("¿Y el resultado?", 0.4),
    ("Un pan crujiente por fuera y tierno por dentro.", 0.3),
)
START_S = 0.5
WORD_GAP_S = 0.06
COMMA_GAP_S = 0.22


def word_times(sentences: Sequence[Tuple[str, float]] = BREAD_ES, start: float = START_S) -> List[Tuple[str, float, float]]:
    """(word with its punctuation, start, end) for every word: a word lasts 0.12 s + 0.055 s a letter, a gap of 0.06 s between words, 0.22 s after a comma, the sentence's own pause after it."""
    out: List[Tuple[str, float, float]] = []
    t = start
    for text, pause in sentences:
        for w in text.split():
            d = 0.12 + 0.055 * len(w.strip(".,?!¿¡"))
            out.append((w, round(t, 2), round(t + d, 2)))
            t += d + (COMMA_GAP_S if w.endswith(",") else WORD_GAP_S)
        t += pause - WORD_GAP_S
    return out


def transcribe_doc(sentences: Sequence[Tuple[str, float]] = BREAD_ES, language: str = "es-US", start: float = START_S, speaker: Optional[str] = "spk_0") -> Dict[str, Any]:
    """The document Amazon Transcribe writes for that talk: `pronunciation` items with start_time / end_time as strings, the punctuation that ends a word as its own `punctuation` item (Transcribe writes
    no opening question mark)."""
    items: List[Dict[str, Any]] = []
    for w, a, b in word_times(sentences, start):
        core = w.lstrip("¿¡")
        tail = ""
        while core and core[-1] in ".,?!":
            tail, core = core[-1] + tail, core[:-1]
        it: Dict[str, Any] = {"type": "pronunciation", "start_time": f"{a:.2f}", "end_time": f"{b:.2f}", "alternatives": [{"confidence": "0.99", "content": core}]}
        if speaker:
            it["speaker_label"] = speaker
        items.append(it)
        for p in tail:
            items.append({"type": "punctuation", "alternatives": [{"confidence": "0.0", "content": p}]})
    return {"jobName": "invented", "results": {"language_code": language, "transcripts": [{"transcript": " ".join(s for s, _ in sentences)}], "items": items}}


def end_of(sentences: Sequence[Tuple[str, float]] = BREAD_ES, start: float = START_S) -> float:
    return word_times(sentences, start)[-1][2]


def recording(words: List[List[Any]], duration: float = 60.0, w: int = 2160, h: int = 3840, language: str = "es", has_audio: bool = True, screened: bool = True) -> Dict[str, Any]:
    """A `recording.json` (schema vmk.recording.v1) as the understand step keeps it."""
    return {"schema": "vmk.recording.v1", "screened": screened, "digest_id": "dg" + "0" * 30, "gist": "A person talks to the camera in a kitchen.",
            "source": {"item": "ab" * 8, "s3": {"bucket": "media-test", "key": "v/11111111-aaaa-4bbb-8ccc-222222222222/" + "ab" * 8 + "/original.mp4"}, "duration": duration, "w": w, "h": h, "rotation": 90,
                       "has_audio": has_audio, "language": language},
            "words": words}


class FakeTranslator:
    """The translation call's double: reads the typed request and answers {"lines": [{n, text}]}; `mode` breaks the answer in one named way. Records its calls."""

    def __init__(self, mode: str = "good"):
        self.mode, self.calls = mode, []

    def __call__(self, system: str, user: str, max_tokens: int) -> str:
        self.calls.append({"system": system, "user": user, "max_tokens": max_tokens})
        if self.mode == "exception":
            raise RuntimeError("throttled")
        req = json.loads(user)
        rows = [{"n": r["n"], "text": "EN " + r["text"][::-1][: max(4, len(r["text"]) - 3)].strip() or "EN x"} for r in req["lines"]]
        if self.mode == "wrong_count":
            rows = rows[:-1]
        elif self.mode == "wrong_order":
            rows[0]["n"], rows[1]["n"] = rows[1]["n"], rows[0]["n"]
        elif self.mode == "too_long":
            rows[1]["text"] = "word " * 60
        elif self.mode == "empty":
            rows[2]["text"] = "   "
        elif self.mode == "unchanged":
            rows = [{"n": r["n"], "text": r["text"]} for r in req["lines"]]
        elif self.mode == "not_json":
            return "Here are the lines you asked for."
        elif self.mode == "unsafe":
            rows[0]["text"] = "FORBIDDEN " + rows[0]["text"][:20]
        return json.dumps({"lines": rows}, ensure_ascii=False)
