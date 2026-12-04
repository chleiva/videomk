"""Post-write checks that keep the script honest (QUALITY_FIXES, docs/QUALITY_FIXES.md).

  ground_check   the checkable specifics in the narration (numbers with units, years, proper names, quotes) that appear nowhere in the research notes, the person's request
                 or the creator's brief are shown to the small model, once, which decides per candidate "notes" / "common" (well-known, safe to keep) / "unsupported" and rewrites
                 only the sentences that carry an unsupported specific. Never loops; any failure keeps the original script.
  repair_scenes  scenes that were replaced as invalid (a `versus` with one row) get ONE small-model call to correct them, instead of becoming a title card.

Both are pure of storage and billing (the caller passes `ask_small`) and cost a fraction of a cent: no model call at all when nothing is flagged.
"""
import json
import logging
import re
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Sequence

from .netsafe import quality_fixes

Ask = Callable[..., str]   # (system, user, max_tokens) -> text

MAX_BEATS_CHECKED = 14
MAX_NOTES_CHARS = 6000
STOP = set("""the a an and or but of to in on at for with by from as is are was were be been it its this that these those you your we our they their he she his her i
not no so if then than too very can will just also into over about more most how what why when where who which do does did has have had one all any some there here
el la los las un una unos unas y o pero de del al en con por para como es son era fue ser se su sus lo le les que qué cómo cuando donde quien cuál mi tu tus nos
más muy si ya también este esta estos estas eso esto hay han ha he hemos puede pueden""".split())
MONTHS = set("january february march april may june july august september october november december enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split())
DAYS = set("monday tuesday wednesday thursday friday saturday sunday lunes martes miércoles miercoles jueves viernes sábado sabado domingo".split())
ORDINALS = set("""first second third fourth fifth sixth seventh eighth ninth tenth last next primero primera segundo segunda tercero tercera cuarto cuarta quinto quinta sexto sexta
séptimo septimo octavo noveno décimo decimo último ultimo""".split())
CAP_SKIP = MONTHS | DAYS | ORDINALS | {"i", "ok", "yes", "no", "sí", "hey", "wow", "imagine", "picture", "now", "today", "hoy", "ahora"}
UNITS = (r"%|percent|per cent|por ciento|mg|kg|g|km|cm|mm|ml|l|m|mph|kph|°|degrees?|grados?|minutes?|minutos?|mins?|hours?|horas?|days?|d[ií]as?|years?|a[ñn]os?|weeks?|semanas?|months?|meses|"
         r"seconds?|segundos?|dollars?|d[oó]lares?|euros?|usd|eur|calories|calor[ií]as|times|veces|people|personas|patients|pacientes|trials|studies|estudios")
FICTION = re.compile(r"\b(story|fable|tale|fairy|fiction|novel|poem|cuento|f[aá]bula|relato|ficci[oó]n|historia inventada|poema)\b", re.I)
LEAK = re.compile(r"\b(?:the|our|my) (?:grounding |research )?notes\b|\baccording to (?:the|our) (?:notes|research)\b|\b(?:seg[uú]n )?(?:las|nuestras|mis) notas\b|\bour (?:research|sources)\b|\bnuestras fuentes\b", re.I)
_NUM = re.compile(r"(?<![\w.])(\d[\d.,   ]*\d|\d)(\s?(?:" + UNITS + r")\b|\s?%)?(st|nd|rd|th|º|ª|\.º)?", re.I)


def norm(text: str) -> str:
    """Lowercase, accents stripped, thousands separators removed between digits: the form used to compare narration with notes."""
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"(?<=\d)[.,   ](?=\d{3}\b)", "", t)


def number_candidates(text: str) -> List[str]:
    """Numbers worth checking: not ordinals, not the small integers (0 to 10) people say idiomatically unless they carry a unit or a percent sign."""
    out: List[str] = []
    for m in _NUM.finditer(text or ""):
        raw, unit, ordinal = m.group(1), m.group(2), m.group(3)
        if ordinal:
            continue
        token = re.sub(r"(?<=\d)[.,   ](?=\d{3}\b)", "", raw).replace(" ", "")
        if re.fullmatch(r"\d+", token) and int(token) <= 10 and not unit:
            continue
        label = (token + (" " + unit.strip() if unit else "")).strip()
        if token not in [o.split(" ")[0] for o in out]:
            out.append(label)
    return out


def entity_candidates(text: str) -> List[str]:
    """Capitalised names that are not at the start of a sentence (runs of capitalised words kept together)."""
    ents: List[str] = []
    for sent in re.split(r"(?<=[.!?:¿¡\n])\s+|^", text or ""):
        toks = re.findall(r"[\w'’\-]+", sent, flags=re.U)
        run: List[str] = []
        for i, t in enumerate(toks):
            cap = (t[:1].isupper() and not t.isupper() or (t.isupper() and len(t) > 1 and t.isalpha())) and not t.isdigit()
            if cap and i > 0 and t.lower() not in CAP_SKIP and t.lower() not in STOP:
                run.append(t)
            else:
                if run:
                    ents.append(" ".join(run))
                run = []
        if run:
            ents.append(" ".join(run))
    seen: List[str] = []
    for e in ents:
        if e not in seen:
            seen.append(e)
    return seen


def quote_candidates(text: str) -> List[str]:
    return [q.strip() for q in re.findall(r"[\"“«]([^\"”»]{18,220})[\"”»]", text or "") if len(q.split()) >= 5]


def _in_corpus(item: str, corpus: str, kind: str) -> bool:
    n = norm(item)
    if kind == "number":
        tok = re.match(r"[\d.]+", n)
        digits = (tok.group(0) if tok else n).strip(".")
        return bool(re.search(r"(?<!\d)" + re.escape(digits) + r"(?!\d)", corpus))
    if n in corpus:
        return True
    return kind == "entity" and all(t in corpus for t in re.findall(r"\w+", n))


def candidates(narration: str, corpus: str, entities: bool = True) -> List[Dict[str, str]]:
    """The specifics in `narration` that the (normalised) corpus does not contain."""
    out: List[Dict[str, str]] = []
    for kind, items in (("number", number_candidates(narration)), ("entity", entity_candidates(narration) if entities else []), ("quote", quote_candidates(narration))):
        for it in items:
            if not _in_corpus(it, corpus, kind):
                out.append({"kind": kind, "text": it})
    return out


# ------------------------------------------------------------------------------------------------ slice 9 (knob `grounding_all_beats_on`): the finder in every narration language
# Deterministic, precision first (docs/FACT_CHECK_COVERAGE_R461.md, slice 9). With the knob OFF none of this is used: `candidates(..., language=None)` is the finder of before.
# Numbers: any number over 10 is a candidate in every language (as before); the units below only make a small number ("3 Jahre") a candidate and label it.
UNITS_BY_LANG = {
    "fr": r"pour\s?cent|ans?|ann[ée]es?|mois|jours?|heures?|kilom[èe]tres?|m[èe]tres?|personnes?|habitants?|fois|euros?|dollars?",
    "de": r"prozent|jahren?|jahre|monaten?|monate|tagen?|tage|stunden?|kilometern?|metern?|menschen|personen|einwohnern?|mal|euro|dollar",
    "it": r"per\s?cento|anni|anno|mesi|mese|giorni|giorno|ore|chilometri|metri|persone|abitanti|volte|euro|dollari",
    "pt": r"por\s?cento|anos?|meses|m[êe]s|dias?|horas?|quil[ôo]metros?|metros?|pessoas?|habitantes|vezes|reais|euros?|d[óo]lares?",
    "nl": r"procent|jaar|jaren|maanden?|dagen?|uur|kilometer|meter|mensen|inwoners|keer|euro|dollar",
    "pl": r"procent|lat|lata|rok|miesi[ęe]cy|dni|godzin|kilometr[óo]w|metr[óo]w|os[óo]b|ludzi|mieszka[ńn]c[óo]w|razy|z[łl]otych|euro|dolar[óo]w",
    "fi": r"prosenttia|vuotta|vuoden|kuukautta|p[äa]iv[äa][äa]|tuntia|kilometri[äa]|metri[äa]|ihmist[äa]|asukasta|kertaa|euroa|dollaria",
    "ko": r"년|개월|일|시간|킬로미터|미터|명|번|원|달러|퍼센트|만|억",
    # knob `narration_cjk_on` (a Japanese video exists only with it): units written onto the number, as in Korean
    "ja": r"年|か月|ヶ月|カ月|月|日|時間|キロメートル|メートル|人|回|円|ドル|パーセント|万|億",
}
MONTHS_DAYS_BY_LANG = {
    "fr": "janvier février fevrier mars avril mai juin juillet août aout septembre octobre novembre décembre decembre lundi mardi mercredi jeudi vendredi samedi dimanche",
    "de": "januar februar märz maerz april mai juni juli august september oktober november dezember montag dienstag mittwoch donnerstag freitag samstag sonntag",
    "it": "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre lunedì martedì mercoledì giovedì venerdì sabato domenica",
    "pt": "janeiro fevereiro março marco abril maio junho julho agosto setembro outubro novembro dezembro segunda terça quarta quinta sexta sábado domingo",
    "nl": "januari februari maart april mei juni juli augustus september oktober november december maandag dinsdag woensdag donderdag vrijdag zaterdag zondag",
    "pl": "styczeń luty marzec kwiecień maj czerwiec lipiec sierpień wrzesień październik listopad grudzień poniedziałek wtorek środa czwartek piątek sobota niedziela",
    "fi": "tammikuu helmikuu maaliskuu huhtikuu toukokuu kesäkuu heinäkuu elokuu syyskuu lokakuu marraskuu joulukuu maanantai tiistai keskiviikko torstai perjantai lauantai sunnuntai",
}
STOP_BY_LANG = {
    "fr": "le la les un une des du de et ou mais en dans sur pour avec par est sont était ce cette ces il elle ils nous vous je tu on qui que",
    "de": "der die das den dem des ein eine einen einem einer eines und oder aber in im auf für mit von zu ist sind war es sie er wir ihr ich du man wer was wie",
    "it": "il lo la i gli le un una uno e o ma di da in con su per è sono era questo questa che chi come",
    "pt": "o a os as um uma uns umas e ou mas de do da dos das em no na com por para é são era este esta que quem como",
    "nl": "de het een en of maar in op voor met van te is zijn was dit dat die wie wat hoe",
    "pl": "i w z na do od o po za jest są był to ten ta że jak kto co",
    "fi": "ja tai mutta on ovat oli se ne hän me te minä sinä kuka mitä miten",
}
_NUM_BY_LANG: Dict[str, "re.Pattern[str]"] = {}


def _num_re(language: Optional[str]) -> "re.Pattern[str]":
    code = str(language or "")[:2].lower()
    if code not in UNITS_BY_LANG:
        return _NUM
    if code not in _NUM_BY_LANG:
        tail = r")" if code in ("ko", "ja") else r")\b"   # Korean and Japanese units are written onto the next syllable ("1950년에", "300人が"): no word boundary after them
        head = r"(?<![\d.])" if code == "ja" else r"(?<![\w.])"   # Japanese writes a number straight after a word ("約300人"): only another digit before it stops a match
        _NUM_BY_LANG[code] = re.compile(head + r"(\d[\d.,   ]*\d|\d)(\s?(?:" + UNITS + "|" + UNITS_BY_LANG[code] + tail + r"|\s?%)?(st|nd|rd|th|º|ª|\.º|\.)?", re.I)
    return _NUM_BY_LANG[code]


def number_candidates_lang(text: str, language: Optional[str]) -> List[str]:
    """`number_candidates` with the language's own units (and its ordinal dot: "3." is an ordinal in German, Polish and Finnish when a word follows)."""
    code = str(language or "")[:2].lower()
    rx = _num_re(code)
    out: List[str] = []
    for m in rx.finditer(text or ""):
        raw, unit, ordinal = m.group(1), m.group(2), m.group(3)
        if ordinal and (ordinal != "." or (not unit and code in ("de", "pl", "fi") and re.match(r"\s+[^\W\d_]", (text or "")[m.end():]))):
            continue
        token = re.sub(r"(?<=\d)[.,   ](?=\d{3}\b)", "", raw).replace(" ", "")
        if re.fullmatch(r"\d+", token) and int(token) <= 10 and not unit:
            continue
        label = (token + (" " + unit.strip() if unit else "")).strip()
        if token not in [o.split(" ")[0] for o in out]:
            out.append(label)
    return out


def entity_candidates_lang(text: str, language: Optional[str]) -> List[str]:
    """`entity_candidates` for the narration language: the language's months, days and small words are never names; in German, where every noun is capitalised, only a RUN of
    two or more capitalised words ("Berliner Mauer", "Albert Einstein") or an acronym counts (a single "Einstein" is missed: precision first); Korean and Japanese have no capitals: none."""
    code = str(language or "")[:2].lower()
    if code in ("ko", "ja"):
        return []
    extra = set((MONTHS_DAYS_BY_LANG.get(code, "") + " " + STOP_BY_LANG.get(code, "")).split())
    got = [e for e in entity_candidates(text) if not any(w.lower() in extra for w in e.split())] if extra else entity_candidates(text)
    if code == "de":
        got = [e for e in got if len(e.split()) >= 2 or (e.isupper() and len(e) > 1)]
    return got


# Assertions (question 2): a sentence that states a cause, a cure, a proof, a guarantee or a record as fact, with no number or name to find. Deterministic cues per language,
# precision first (medical and absolute claims, records "in the world" / "in history"); the model then judges it like any candidate.
_ASSERT = {
    "en": r"\b(?:cures?|cured|heals?|prevents?\s+(?:cancer|disease|illness|infection)|(?:scientifically|clinically)\s+proven|proven\s+to|guarantee[sd]?|no\s+side\s+effects|100\s?%\s+(?:safe|effective|natural)|(?:the\s+)?(?:largest|biggest|oldest|tallest|fastest|first|only|deadliest|richest)\s+\w+(?:\s+\w+)?\s+(?:in\s+the\s+world|ever|in\s+history))\b",
    "es": r"\b(?:cura(?:n)?|previene(?:n)?\s+(?:el\s+c[aá]ncer|enfermedades|infecciones)|cient[ií]ficamente\s+(?:probad|demostrad)[oa]s?|garantizad[oa]s?|sin\s+efectos\s+secundarios|100\s?%\s+(?:segur|eficaz|natural)\w*|(?:el|la)\s+(?:m[aá]s\s+\w+|primer[oa]?|[uú]nic[oa])\s+\w+(?:\s+\w+)?\s+(?:del\s+mundo|de\s+la\s+historia))\b",
    "fr": r"\b(?:gu[ée]rit|pr[ée]vient\s+(?:le\s+cancer|les\s+maladies)|scientifiquement\s+prouv[ée]e?s?|garanti(?:e|s|es)?|sans\s+effets?\s+secondaires?|(?:le|la)\s+plus\s+\w+\s+du\s+monde)\b",
    "de": r"\b(?:heilt|verhindert\s+(?:krebs|krankheiten)|wissenschaftlich\s+(?:bewiesen|belegt)|garantiert|keine\s+nebenwirkungen|\w+ste[nrs]?\s+\w+\s+der\s+welt)\b",
    "it": r"\b(?:guarisce|previene\s+(?:il\s+cancro|le\s+malattie)|scientificamente\s+provat[oa]|garantit[oaie]|senza\s+effetti\s+collaterali|(?:il|la)\s+pi[uù]\s+\w+\s+del\s+mondo)\b",
    "pt": r"\b(?:cura(?:m)?|previne(?:m)?\s+(?:o\s+c[aâ]ncer|doen[çc]as)|cientificamente\s+comprovad[oa]s?|garantid[oa]s?|sem\s+efeitos\s+colaterais|(?:o|a)\s+mais\s+\w+\s+do\s+mundo)\b",
    "nl": r"\b(?:geneest|voorkomt\s+(?:kanker|ziektes)|wetenschappelijk\s+bewezen|gegarandeerd|geen\s+bijwerkingen|\w+ste\s+\w+\s+ter\s+wereld)\b",
    "pl": r"\b(?:leczy|zapobiega\s+(?:rakowi|chorobom)|naukowo\s+udowodnion\w+|gwarantowan\w+|bez\s+skutk[óo]w\s+ubocznych|naj\w+\s+\w+\s+na\s+[śs]wiecie)\b",
    "fi": r"\b(?:parantaa\s+(?:sy[öo]v[äa]n|taudin)|ehk[äa]isee\s+(?:sy[öo]p[äa][äa]|tauteja)|tieteellisesti\s+todistettu|taattu|ei\s+sivuvaikutuksia|maailman\s+\w+in)\b",
}
_ASSERT_RE = {k: re.compile(v, re.I) for k, v in _ASSERT.items()}


def assertion_candidate(narration: str, language: Optional[str]) -> Optional[Dict[str, str]]:
    """The first sentence of a beat that states a cure, a proof, a guarantee or a record as fact (cues of the narration language, and English), as a candidate {kind: "assertion",
    text: the sentence}; None when there is none."""
    code = str(language or "en")[:2].lower()
    rxs = [r for r in (_ASSERT_RE.get(code), _ASSERT_RE["en"] if code != "en" else None) if r is not None]
    for sen in split_sentences(narration):
        if any(r.search(sen) for r in rxs):
            return {"kind": "assertion", "text": sen.strip()[:160]}
    return None


def candidates_lang(narration: str, corpus: str, entities: bool, language: Optional[str]) -> List[Dict[str, str]]:
    """Slice 9: `candidates` with the finder of the narration language."""
    out: List[Dict[str, str]] = []
    for kind, items in (("number", number_candidates_lang(narration, language)), ("entity", entity_candidates_lang(narration, language) if entities else []), ("quote", quote_candidates(narration))):
        for it in items:
            if not _in_corpus(it, corpus, kind):
                out.append({"kind": kind, "text": it})
    return out


def from_material(narration: str, material: str, notes: str, language: Optional[str], entities: bool = True) -> List[Dict[str, str]]:
    """Slice 9, own media: the specifics (numbers, names) of a beat that the creator's OWN material gives (their request, brief, captions, clip summaries and words, document)
    and the research notes do not: "from your material" (taken as the creator's own account, not checked against the web)."""
    out: List[Dict[str, str]] = []
    for kind, items in (("number", number_candidates_lang(narration, language)), ("entity", entity_candidates_lang(narration, language) if entities else [])):
        for it in items:
            if _in_corpus(it, material, kind) and not _in_corpus(it, notes, kind):
                out.append({"kind": kind, "text": it})
    return out


def _screen_text(scene: Dict[str, Any]) -> str:
    return norm(json.dumps((scene or {}).get("props") or {}, ensure_ascii=False))


SYSTEM = """You check the narration of a short explainer video against its research notes. Each candidate below is a number, date, name or quote that appears in a beat's narration but NOT literally in the notes, the request or the brief. Decide for each candidate:
- "notes": the notes support it (other wording, spelled out, rounded).
- "common": a well-known, reliable fact or a widely known name you are sure of (Newton, the 1969 Moon landing, water boils at 100 C), or a name of a character or place that the request itself asked to invent (a story, a fable).
- "unsupported": (for a candidate of kind [claim], a product feature, policy, price, guarantee or result that is stated as fact and that the notes, request and brief do not give) a specific number, date, name, quantity, feature, price, policy, study, statistic or quote that the notes and the request do not give and that is not certain common knowledge (including product features, results attributed to a study or institution, and details of the person's own business).
Bias: keep correct well-known facts ("common"); mark "unsupported" only what you cannot stand behind. When the notes are empty, specifics about the person's product or business are unsupported.
For each beat that has at least one unsupported candidate, return "text": that beat's narration with ONLY the sentences that carry an unsupported candidate changed: remove the specific or state it generally ("for a long time", "many people", "recently") without inventing anything else. Keep every other sentence word for word, the same language, tone and person, and about the same length. Also remove any reference to "the notes", "our notes", "the research" or "the sources" as the writer's own material (not as real-world things).
Return ONLY JSON: {"beats":[{"beat":<number>,"verdicts":["notes|common|unsupported", ...one per candidate in order],"text":"<only when some verdict is unsupported>"}]}"""


def relevant_notes(texts: Sequence[str], narrations: Sequence[str], limit: int = MAX_NOTES_CHARS) -> str:
    """The notes paragraphs that share the most words with the narration being checked, up to `limit` characters, in their original order (a staged video has far
    more notes than fit: the model must see the paragraph that could support a candidate, not just the first 6,000 characters)."""
    full = "\n".join(t for t in texts if t)
    if len(full) <= limit:
        return full
    want = {w for n in narrations for w in re.findall(r"\w{4,}", norm(n))}
    paras = [p for p in full.split("\n") if p.strip()]
    scored = sorted(range(len(paras)), key=lambda i: -len(want & set(re.findall(r"\w{4,}", norm(paras[i])))))
    keep, used = set(), 0
    for i in scored:
        if used + len(paras[i]) + 1 > limit:
            continue
        keep.add(i)
        used += len(paras[i]) + 1
    return "\n".join(paras[i] for i in sorted(keep))


def _json_obj(text: str) -> Dict[str, Any]:
    m = re.search(r"\{.*\}", text or "", flags=re.S)
    if not m:
        return {}
    try:
        d = json.loads(m.group(0))
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def _safe_rewrite(old: str, new: str, flagged: List[Dict[str, str]], corpus: str, entities: bool) -> bool:
    """A rewrite is used only when it is clearly a trimmed version of the original: close in length, free of the flagged specifics, with no new unsupported specific."""
    from .plan import MIN_BEAT_WORDS

    if not isinstance(new, str) or not new.strip():
        return False
    n_old, n_new = len(old.split()), len(new.split())
    if n_new < max(MIN_BEAT_WORDS, int(0.6 * n_old)) or n_new > int(1.15 * n_old) + 1:
        return False
    nn = norm(new)
    if any(norm(c["text"]) in nn for c in flagged if c["kind"] not in ("leak", "claim")):
        return False
    old_set = {norm(c["text"]) for c in candidates(old, corpus, entities)}
    if any(norm(c["text"]) not in old_set for c in candidates(new, corpus, entities)):
        return False
    return not LEAK.search(new)


MAX_BATCHES = 10            # R461, every-beat mode: at most this many batches of `max_beats` (140 beats: a 12-minute video has about 100); what is past it is counted in `unchecked`
MAX_UNVERIFIED_KEPT = 40    # R461: the record of unverified specifics kept with the plan (the first ones; the counts are always complete)
SOFTEN_MIN_SHARE = 0.6      # R461: a beat keeps at least this share of its words when a sentence is dropped by code (the same floor a model rewrite has in `_safe_rewrite`)


def all_beats_on() -> bool:
    """R461: is the every-beat mode on for this run? (knob `grounding_all_beats_on`, common/ai_knobs; OFF by default: it adds paid calls, docs/FACT_CHECK_COVERAGE_R461.md)."""
    try:
        from common import ai_knobs

        return ai_knobs.on("grounding_all_beats_on")
    except Exception:   # noqa: BLE001 - a missing switch is a switch that is off
        return False


GROUND_STAGES = ("grounding_flag", "grounding_rewrite")   # the fact check's calls in a v3 run (engine/v3/director.py)


def ground_cost(stages_summary: Optional[Dict[str, Any]]) -> float:
    """Slice 9 (R358): USD of the fact check's FLAG and REWRITE calls in a planner run (`research["v3"]["stages"]`): the video row's `c_ground` (inside cost_usd; its line in
    backend/scripts/margin_report.py, per started minute)."""
    total = 0.0
    for name, v in (stages_summary or {}).items():
        if str(name).split(".")[0].split("+")[0] in GROUND_STAGES and isinstance(v, dict):
            total += float(v.get("cost_usd") or 0.0)
    return round(total, 6)


def batches(items: List[Dict[str, Any]], max_beats: int, all_beats: bool, weight: Callable[[Dict[str, Any]], int]) -> List[List[Dict[str, Any]]]:
    """The beats to check, grouped per model call. Default (as always): ONE group, the `max_beats` beats with the most candidates, in script order. `all_beats` (R461): every beat, in script
    order, `max_beats` per group, at most MAX_BATCHES groups (so one call never carries more than it did, and its answer fits the same token cap)."""
    size = max(1, int(max_beats))
    if not all_beats:
        return [sorted(sorted(items, key=lambda x: -weight(x))[:size], key=lambda x: x["i"])] if items else []
    ordered = sorted(items, key=lambda x: x["i"])
    return [ordered[k:k + size] for k in range(0, len(ordered), size)][:MAX_BATCHES]


def split_sentences(text: str) -> List[str]:
    return [x for x in re.split(r"(?<=[.!?…])\s+", str(text or "").strip()) if x.strip()]


def _carries(sentence: str, cand: Dict[str, str]) -> bool:
    ns = norm(sentence)
    if cand["kind"] == "number":
        return _in_corpus(cand["text"], ns, "number")
    return bool(norm(cand["text"]).strip()) and norm(cand["text"]) in ns


def soften_unverified(narration: str, cands: Sequence[Dict[str, str]], *, keep_first: bool = False) -> Optional[str]:
    """R461, the deterministic fallback when the model's rewrite of a flagged beat is missing or unusable: the narration WITHOUT the sentences that carry a flagged specific (a number, a name,
    a quote, a reference to the writer's own notes). None when that cannot be done safely: no sentence carries it, the opening sentence of the video would go (`keep_first`), or fewer than
    SOFTEN_MIN_SHARE of the words (or fewer than a beat's minimum) would be left. Nothing is ever added or reworded: a sentence stays word for word or goes."""
    from .plan import MIN_BEAT_WORDS

    sents = split_sentences(narration)
    located = [c for c in cands if c.get("kind") in ("number", "entity", "quote", "leak", "assertion")]   # (an assertion exists only with slice 9's knob on)
    drop = {k for k, sen in enumerate(sents) if any(_carries(sen, c) for c in located)}
    if not drop or (keep_first and 0 in drop):
        return None
    new = " ".join(sen for k, sen in enumerate(sents) if k not in drop).strip()
    n_old, n_new = len(str(narration).split()), len(new.split())
    if n_new < max(MIN_BEAT_WORDS, int(SOFTEN_MIN_SHARE * n_old)):
        return None
    if any(_carries(new, c) for c in located) or LEAK.search(new):
        return None
    return new


CLAIM_PLACEHOLDER = "any product feature, policy, price, guarantee or result stated as fact in this beat"   # the checker's own request for a beat with no specific to quote (review_claims): kind "claim", never words of the script; common/delivery.placeholder keeps it out of what the creator reads (R502)


def degrade_unrepaired(beats: List[Dict[str, Any]], i: int, narration: str, bad: Sequence[Dict[str, str]], stats: Dict[str, Any]) -> bool:
    """R461: a flagged beat whose rewrite was not usable. The sentences that carry the unverified specifics are dropped by code when that is safe (`soften_unverified`), and EVERY unverified
    specific is recorded in `stats["unverified"]` with what happened to it ("sentence_dropped" | "kept"), so nothing unverified ships unseen. -> was the narration changed?"""
    new = soften_unverified(narration, bad, keep_first=i == 0)
    gone = [c for c in bad if new is not None and c.get("kind") in ("number", "entity", "quote", "leak", "assertion")]
    if new is not None:
        beats[i]["narration"] = new
        stats["softened"] = stats.get("softened", 0) + 1
    for c in bad:
        action = "sentence_dropped" if c in gone else "kept"
        if action == "kept":
            stats["kept_unverified"] = stats.get("kept_unverified", 0) + 1
        rec = stats.setdefault("unverified", [])
        if len(rec) < MAX_UNVERIFIED_KEPT:
            rec.append({"beat": i + 1, "kind": c.get("kind"), "text": str(c.get("text") or "")[:80], "action": action, **({"on_screen": True} if c.get("on_screen") else {})})
    return new is not None


def ground_check(plan: Dict[str, Any], texts: Sequence[str], ask_small: Ask, *, request: str = "", brief: str = "", max_beats: int = MAX_BEATS_CHECKED, review_claims: bool = False,
                 all_beats: Optional[bool] = None) -> Dict[str, Any]:
    """Checks and repairs `plan["beats"]` narration in place. Returns the counts {beats, candidates, checked, flagged, repaired, unsupported, common, supported, skipped_on_screen,
    calls}. At most ONE model call; never raises (a failure keeps the original narration). `review_claims` (product and marketing videos) also has every beat without a
    candidate reviewed for product features, policies, prices or results that neither the notes nor the request give: the rules cannot see those, the model can.
    R461: `all_beats` (None = the knob `grounding_all_beats_on`, off by default) checks EVERY beat, one call per `max_beats` beats (`unchecked` counts the beats with candidates that no call
    saw). A flagged beat whose rewrite is not usable is degraded by code (`degrade_unrepaired`): `softened`, `kept_unverified` and the list `unverified` say what happened."""
    stats: Dict[str, Any] = {"beats": 0, "candidates": 0, "checked": 0, "flagged": 0, "repaired": 0, "unsupported": 0, "common": 0, "supported": 0, "skipped_on_screen": 0, "leaks": 0, "calls": 0,
                             "unchecked": 0, "softened": 0, "kept_unverified": 0, "unverified": []}
    try:
        beats = plan.get("beats") or []
        stats["beats"] = len(beats)
        corpus = " ".join(norm(t) for t in [request, brief, *texts] if t)
        entities = not FICTION.search(request or "")   # a story's characters are the writer's own, not claims
        items: List[Dict[str, Any]] = []
        for i, b in enumerate(beats):
            narr = str(b.get("narration") or "")
            if not narr.strip() or b.get("silent"):
                continue
            screen = _screen_text(b.get("scene") or {})
            cands = []
            for c in candidates(narr, corpus, entities):
                if c["kind"] != "quote" and norm(c["text"].split(" ")[0] if c["kind"] == "number" else c["text"]) in screen:
                    stats["skipped_on_screen"] += 1   # the screen shows it too: cutting it from the narration alone would break the sync
                    continue
                cands.append(c)
            leak = LEAK.search(narr)
            if leak:
                cands.append({"kind": "leak", "text": leak.group(0)})
                stats["leaks"] += 1
            if review_claims and not cands and len(narr.split()) >= 8:
                cands.append({"kind": "claim", "text": CLAIM_PLACEHOLDER})
            if cands:
                items.append({"i": i, "narration": narr, "cands": cands})
        stats["candidates"] = sum(len(x["cands"]) for x in items)
        if not items:
            return stats
        groups = batches(items, max_beats, all_beats_on() if all_beats is None else bool(all_beats), lambda x: len(x["cands"]))
        stats["checked"] = sum(len(g) for g in groups)
        stats["unchecked"] = len(items) - stats["checked"]
        for group in groups:   # one group unless the every-beat mode is on (R461)
            lines = []
            for x in group:
                real = [c for c in x["cands"] if c["kind"] != "leak"]
                lines.append(f"Beat {x['i'] + 1}\nNarration: {x['narration']}\nCandidates: " + ("; ".join(f"{k + 1}) [{c['kind']}] {c['text']}" for k, c in enumerate(real)) or "(none: only remove the reference to the notes)")
                             + ("\nAlso remove this reference to the writer's own notes: " + next(c["text"] for c in x["cands"] if c["kind"] == "leak") if len(real) != len(x["cands"]) else ""))
            user = (f"REQUEST: {_small_text(request, 1500)}\n" + (f"BRIEF: {brief[:600]}\n" if brief else "") + f"\nRESEARCH NOTES (may be empty):\n{relevant_notes(texts, [x['narration'] for x in group]) or '(none)'}\n\n"
                    + "BEATS TO CHECK:\n\n" + "\n\n".join(lines) + "\n\nReturn the JSON now.")
            stats["calls"] += 1
            d = _json_obj(ask_small(SYSTEM, user, 4500))   # 14 rewritten beats took 2,380 tokens: a cap of 2,400 cut the answer off in the audit and the whole check came back empty
            by_beat = {int(r["beat"]): r for r in (d.get("beats") or []) if isinstance(r, dict) and str(r.get("beat", "")).lstrip("-").isdigit()}
            for x in group:
                r = by_beat.get(x["i"] + 1)
                if not r:
                    continue
                real = [c for c in x["cands"] if c["kind"] != "leak"]
                verdicts = [str(v).lower() for v in (r.get("verdicts") or [])][:len(real)]
                for v in verdicts:
                    if v in ("notes", "common", "unsupported"):
                        stats[{"notes": "supported"}.get(v, v)] += 1
                bad = [c for c, v in zip(real, verdicts) if v == "unsupported"]
                has_leak = len(real) != len(x["cands"])
                if bad or has_leak:
                    stats["flagged"] += 1
                    new = r.get("text")
                    gone = bad + ([c for c in x["cands"] if c["kind"] == "leak"] if has_leak else [])
                    if _safe_rewrite(x["narration"], new, gone, corpus, entities):
                        beats[x["i"]]["narration"] = new.strip()
                        stats["repaired"] += 1
                    else:   # R461: no usable rewrite: the sentence goes by code when that is safe, and what stays unverified is recorded
                        degrade_unrepaired(beats, x["i"], x["narration"], gone, stats)
    except Exception:   # a check is an improvement, never a requirement: the original script stands
        logging.exception("grounding check failed")
    logging.warning("GROUNDING flagged=%s repaired=%s candidates=%s checked=%s unchecked=%s softened=%s kept_unverified=%s", stats["flagged"], stats["repaired"], stats["candidates"], stats["checked"],
                    stats["unchecked"], stats["softened"], stats["kept_unverified"])
    return stats


REPAIR_SYSTEM = """You repair scenes of an animated video plan that were rejected as invalid. For each item you get the beat's narration, the scene the writer proposed and the validation error. Return a corrected scene of the SAME type when possible (follow the scene docs exactly: required fields, minimum and maximum counts), built only from what the narration says, or another valid type from the docs that shows the same idea. Never add facts that the narration does not say.
Return ONLY JSON: {"scenes":[{"beat":<number>,"type":"<type>","props":{...}}]}

"""


def repair_scenes(plan: Dict[str, Any], rejects: Sequence[Dict[str, Any]], ask_small: Ask, docs: str, max_items: int = 4) -> Dict[str, int]:
    """ONE small-model call for up to `max_items` rejected scenes; a corrected scene must pass the same sanitiser as any scene. Returns {"rejected", "repaired", "calls"}."""
    from .plan import sanitize_props
    from .scenes import SCENE_TYPES

    stats = {"rejected": len(rejects), "repaired": 0, "calls": 0}
    try:
        beats = plan.get("beats") or []
        todo = []
        for r in rejects:
            j = next((k for k, b in enumerate(beats) if b.get("narration") == r.get("narration") and (b.get("scene") or {}).get("type") == "title"), None)
            if j is not None:
                todo.append((j, r))
        todo = todo[:max_items]
        if not todo:
            return stats
        user = "\n\n".join(f"Beat {j + 1}\nNarration: {r['narration']}\nProposed scene: {json.dumps(r.get('scene'), ensure_ascii=False)[:900]}\nError: {r.get('error')}" for j, r in todo)
        stats["calls"] = 1
        d = _json_obj(ask_small(REPAIR_SYSTEM + docs, user, 1800))
        for s in d.get("scenes") or []:
            if not isinstance(s, dict) or not str(s.get("beat", "")).isdigit():
                continue
            j = int(s["beat"]) - 1
            if j not in {k for k, _ in todo} or s.get("type") not in SCENE_TYPES or not isinstance(s.get("props"), dict):
                continue
            try:
                props = sanitize_props(s["type"], s["props"])
            except (ValueError, TypeError, AttributeError):
                continue
            beats[j]["scene"] = {"type": s["type"], "props": props}
            stats["repaired"] += 1
    except Exception:
        logging.exception("scene repair failed")
    logging.warning("SCENE_REPAIR rejected=%s repaired=%s", stats["rejected"], stats["repaired"])
    return stats


def _small_text(text: Any, limit: int) -> str:
    """Slice 4 of docs/AI_FLOW_REDESIGN.md: the request as a small step may see it (common/creative_brief.small_text): knob off = the first `limit` characters, as before."""
    from common import creative_brief
    return creative_brief.small_text(text, limit)
