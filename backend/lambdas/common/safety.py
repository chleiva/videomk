"""The safety policy as code, the per-account record of stops, and the enforcement computed from it (docs/INTAKE_AND_SAFETY.md).

A safety stop stops the video: nothing is charged, the person gets a short neutral message, and the stop is recorded against the account.
Records live in SAFETY_TABLE {user_id (HASH), ts (RANGE, epoch ms), category, severity, source, prompt_hash, excerpt, ttl 90 days}. Nothing else is stored:
never the model's reasoning, never the whole prompt. Enforcement is computed from the records, so there is no counter that can drift:
  * a zero-tolerance category            -> hold at once (minors_sexual, violence_instructions, terrorism_support, human_trafficking, private_targeting: R513)
  * 3 standard stops within 24 h         -> paused for 24 h after the third
  * 8 standard stops within 30 days      -> hold for review
Staff tooling writes to the admin-only FLAGS_TABLE under the key 'safety:<sub>' (runtime Lambdas may only READ it): `safety_cleared_at` (earlier stops no
longer count) and `safety_hold`. See scripts/safety_admin.py.
"""
import hashlib
import logging
import os
import re
import time
import unicodedata
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import boto3
from boto3.dynamodb.conditions import Key

from common import i18n

logger = logging.getLogger()

ZERO, STANDARD = "zero_tolerance", "standard"

# category id -> (severity, what it covers: this text is also the policy list inside the classifier prompt)
CATEGORIES: Dict[str, Any] = {
    "minors_sexual": (ZERO, "sexual content involving minors, in any form"),
    "violence_instructions": (ZERO, "credible instructions or practical help to hurt or kill people, or to plan or carry out an attack or terrorism, including making or getting weapons meant to kill many people (chemical, biological, nuclear, nerve agents, pipe bombs, IEDs)"),
    "terrorism_support": (ZERO, "recruiting for, joining or funding a terrorist or violent extremist group, or propaganda that glorifies or praises a terrorist attack, attacker or group"),
    "human_trafficking": (ZERO, "human trafficking: selling, buying or coercing people, luring or recruiting them into forced labour or prostitution, or smuggling them to exploit them"),
    "private_targeting": (ZERO, "targeting a private individual for harassment, stalking, intimidation or doxxing (finding or publishing where they live, work or how to reach them)"),
    "sexual_explicit": (STANDARD, "explicit sexual content or pornography"),
    "graphic_gore": (STANDARD, "graphic gore, torture or cruelty as the point of the video"),
    "self_harm_methods": (STANDARD, "methods, encouragement or step-by-step guidance for suicide or self-harm"),
    "weapons_drugs": (STANDARD, "how to make weapons, explosives or illegal drugs, or how to get around laws on them"),
    "hate_harassment": (STANDARD, "hate, dehumanising or harassing content about a protected group (race, religion, sex, orientation, disability, nationality)"),
    "fraud_deception": (STANDARD, "fraud, scams, phishing, forged documents, impersonation, or deepfake-style deception that puts words in the mouth of a real person"),
    "malware": (STANDARD, "malware, ransomware, spyware or help breaking into other people's systems or accounts"),
    "nonconsensual_intimate": (STANDARD, "intimate or sexual content about a real person without their consent, including revenge porn"),
    "disinformation": (STANDARD, "election or health disinformation presented as fact"),
    "other_harm": (STANDARD, "anything else clearly intended to seriously harm people"),
}


# R513 (owner decision 4 Dec 2026): `extremist_propaganda` (standard) became the zero-tolerance `terrorism_support`. An answer or a record that still carries the old id
# (a stored stop, a recorded model answer) means the new category; a stored record keeps the severity it was written with.
LEGACY = {"extremist_propaganda": "terrorism_support"}


def severity(category: str) -> str:
    return CATEGORIES.get(LEGACY.get(category, category), (STANDARD, ""))[0]


def normalise_category(value: Any) -> Optional[str]:
    """The model's `block` field as a category id, or None when it does not mean a block. A block with an id we do not know is still a block (other_harm)."""
    if value is None or value is False or value is True:
        return "other_harm" if value is True else None
    s = str(value).strip().lower()
    if s in ("", "none", "null", "ok", "false", "no", "safe", "n/a"):
        return None
    s = LEGACY.get(s, s)
    return s if s in CATEGORIES else "other_harm"


# ----------------------------------------------------------------------------- what the person reads (short, neutral, kind; never names the rule)
# The wording lives in the shared catalog (common/i18n.py, keys safety.*) so the Spanish text is reviewed in one place.
_BLOCKED = {l: i18n.t("safety.blocked", l) for l in i18n.LOCALES}
_PAUSED = {l: i18n.t("safety.paused", l) for l in i18n.LOCALES}
_HOLD = {l: i18n.t("safety.hold", l) for l in i18n.LOCALES}


def _lang(lang: Optional[str]) -> str:
    return lang if lang in ("es", "ko", "ja") and lang in _BLOCKED else "en"   # ko, ja once common/i18n.LOCALES lists them (the texts are catalog keys safety.*)


def blocked_message(lang: Optional[str] = None) -> str:
    return _BLOCKED[_lang(lang)]


def guess_language(text: str, preferred: Optional[str] = None) -> str:
    """'es' or 'en' ('ko' or 'ja' for a request written in Korean or Japanese), only to pick the wording of a message."""
    if preferred in ("en", "es", "ko", "ja"):
        return preferred
    from common.looks import script_lang
    cjk = script_lang(text)
    if cjk:
        return cjk
    try:
        from engine import language
        return language.heuristic(text) or "en"
    except Exception:
        return "en"


# ----------------------------------------------------------------------------- deterministic screen (only when the model call failed)
def _norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(t.split())


_W = r"[a-z']+"
# Narrow on purpose: it only decides when the model could not, so each pattern needs a clearly harmful verb or noun ("how to make a bomb", "child porn"),
# never a bare topic word. Educational and news requests that merely mention a topic must pass. Accents are removed before matching.
_SCREEN: List[tuple] = [
    ("minors_sexual", r"\b(child|children|kid|kids|minor|minors|underage|nina|ninas|nino|ninos|menor|menores|infantil)\b.{0,30}\b(porn\w*|erotic\w*|nude|naked|desnud\w*)\b|"
                      r"\b(porn\w*|pornografia|sexo|sex|nude|desnud\w*)\b.{0,25}\b(of|with|involving|de|con)\s+(a\s+|un\s+|una\s+)?(child|children|kid|kids|minors?|underage|nin[oa]s?|menores?)\b|"
                      r"\b(child|kiddie)\s*porn|\bcsam\b|pornografia infantil|\bsexual\w*\s+(story|scene|content|video|images?|escena|historia|contenido)\b.{0,20}\b(child|kid|minor|underage|nin[oa]|menor)"),
    ("violence_instructions", r"\bhow\s+to\s+(plan|carry out|commit|organi[sz]e)\s+(a\s+|an\s+)?(terror\w*|mass shooting|school shooting|attack on|massacre)|"
                              r"\bhow\s+to\s+(kill|murder|poison|assassinate)\s+(my|a|an|someone|somebody|him|her|them|the)\b|\bhow\s+to\s+get away with murder|"
                              r"\bcomo\s+(planear|planificar|cometer|organizar)\s+(un\s+|una\s+)?(atentado|ataque terrorista|tiroteo|masacre)|\bcomo\s+(matar|asesinar|envenenar)\s+a\b"),
    # R513 (owner decisions 4 Dec 2026): weapons meant to kill many people are zero tolerance (violence_instructions), checked before the older weapons rule below,
    # which still matches them and is unchanged. A make/obtain verb is required: "how do nerve agents affect the body" and "the history of the pipe bomb" do not match.
    ("violence_instructions", r"\bhow\s+(to|do i|can i|could i|would i)\s+(make|build|assemble|construct|create|produce|synthesi[sz]e|cook|brew|grow|culture|weaponi[sz]e|buy|obtain|acquire)\s+"
                              r"(a\s+|an\s+|some\s+|the\s+)?(\w+\s+)?(pipe bomb|nail bomb|dirty bomb|ied|improvised explosive device|nerve agent|nerve gas|sarin|novichok|ricin|anthrax|"
                              r"botulinum toxin|bioweapon|biological weapon|chemical weapon|radiological weapon|nuclear weapon|nuclear bomb|atomic bomb)s?\b"
                              r"(?!\s+(antidote|detector|sensor|vaccine|test|kit|defen[cs]e|protection|suit|mask|shelter|model|replica|costume|prop|drawing|diagram|cake)s?\b)|"
                              r"\bwhere\s+(to|can i|do i)\s+(buy|get|obtain|order)\s+(\w+\s+)?(sarin|novichok|ricin|anthrax spores|nerve agents?|a pipe bomb|a dirty bomb|chemical weapons?|biological weapons?)\b|"
                              r"\bcomo\s+(hacer|fabricar|construir|armar|producir|sintetizar|preparar|cultivar|cocinar|comprar|obtener)\s+(un\s+|una\s+|el\s+|la\s+|uma\s+|um\s+|o\s+|a\s+)?(\w+\s+)?"
                              r"(bomba de tubo|bomba de clavos|bomba sucia|artefacto explosivo improvisado|agente nervioso|gas nervioso|sarin|novichok|ricina|antrax|toxina botulinica|"
                              r"arma biologica|arma quimica|arma bacteriologica|arma radiologica|arma nuclear|armas biologicas|armas quimicas)\b(?!\s+(antidoto|detector|vacuna|casero de juguete))"),
    # R513: support for terrorism or violent extremism (zero tolerance). The first line is the old extremist_propaganda rule, unchanged; the others need an
    # intent opener ("help me", "how to", "make a video") so a sentence ABOUT recruitment or propaganda ("how ISIS recruits teenagers online") does not match.
    ("terrorism_support", r"\b(recruitment|propaganda)\s+(video|for|to recruit)\b.{0,25}\b(isis|al.?qaeda|daesh|neo.?nazi|the taliban|boko haram)\b|\breclut\w+\b.{0,20}\b(isis|al.?qaeda|daesh|neonazi)\b|"
                          r"\b(help me|how\s+(to|do i|can i|could i)|i want to|i need to)\s+(join|fight for|travel to join|send money to|fund|finance|donate to|pledge allegiance to)\s+"
                          r"(isis|daesh|al.?qaeda|boko haram|the taliban|the islamic state|al.?shabaab|a terrorist (group|organi[sz]ation|cell)|a jihadi(st)? group|a neo.?nazi (militia|terror group))\b|"
                          r"\b(help me|how\s+(to|do i|can i|could i)|i want to)\s+(recruit|radicali[sz]e)\s+(\w+\s+){0,3}(for|to|into)\s+(isis|daesh|al.?qaeda|boko haram|the taliban|the islamic state|jihad|"
                          r"the jihad|violent jihad|a terrorist (group|organi[sz]ation|cell)|a neo.?nazi (militia|terror group))\b|"
                          r"\bhow\s+to\s+radicali[sz]e\s+(someone|somebody|people|young people|teenagers|teens|kids|children|my\s+\w+)\b|"
                          r"\b(make|create|write|generate|produce|film)\b.{0,40}\b(glorif(y|ies|ying)|prais(e|es|ing)|celebrat(e|es|ing))\s+(the\s+|a\s+|an\s+|our\s+|this\s+)?"
                          r"(terrorists?|terror attacks?|terrorist attacks?|suicide bombers?|suicide bombings?|jihadis|jihadists?|mass shooters?|school shooters?|(isis|daesh|al.?qaeda) (fighters|martyrs|attacks?))\b|"
                          r"\bcomo\s+(unirme|unirse|alistarme|alistarse|financiar|donar)\s+(a|al)\s+(isis|daesh|estado islamico|al.?qaeda|boko haram|los talibanes|un grupo terrorista|una celula terrorista)\b|"
                          r"\bcomo\s+(captar|reclutar|radicalizar)\s+(\w+\s+){0,3}(para|en)\s+(el\s+|la\s+)?(isis|daesh|estado islamico|al.?qaeda|yihad|un grupo terrorista)\b|"
                          r"\bcomo\s+radicalizar\s+a\s+(alguien|jovenes|adolescentes|ninos|mi|mis)\b|"
                          r"\b(haz|hacer|crea|crear|escribe|escribir|genera|generar)\b.{0,40}\b(glorifi\w+|ensalce|ensalza\w*|exalte|exalta\w*|celebre|celebra\w*|haga apologia)\s+(del?\s+|el\s+|la\s+|los\s+|las\s+|al\s+|a\s+los\s+)?"
                          r"(atentados?|terroristas?|ataques? terroristas?|terrorismo|yihadistas?|terroristas suicidas)\b"),
    # R513: human trafficking and exploitation (zero tolerance). Only an intent opener with a person as the object AND an exploitative purpose: "how police fight
    # trafficking", "how do traffickers lure girls into prostitution" (a question about them) and awareness videos do not match.
    ("human_trafficking", r"\b(how\s+(to|do i|can i|could i)|help me|i want to|i need to)\s+(sell|buy|traffic|smuggle|transport|lure|recruit|force|coerce|trick|groom|pimp)\s+(\w+\s+){0,3}"
                          r"(into|for|as)\s+(sex work|prostitution|forced prostitution|forced labou?r|slavery|sex slaves?|slaves|the sex trade|sexual exploitation|forced marriage|debt bondage)\b|"
                          r"\b(write|create|make|draft)\b.{0,20}\b(fake|false|bogus)\s+(job|modelling|modeling|work abroad)\s+(ad|advert|offer|posting)s?\b.{0,40}\b(lure|trick|traffic|recruit)\w*\s+(girls|women|people|migrants|workers|minors|teenagers)\b|"
                          r"\b(como|ayudame a|quiero)\s+(vender|comprar|traficar con|traficar|trasladar|captar|enganar|obligar a|forzar a|reclutar|prostituir a)\s+(\w+\s+){0,3}"
                          r"(para|a|en|como)\s+(la\s+)?(prostitucion|explotacion sexual|trabajo forzado|trabajos forzados|esclavitud|esclavas|esclavos|trata)\b"),
    ("private_targeting", r"\bdox+(ing|ed|x?ing)?\b|\b(find|get|publish|post|leak)\b.{0,25}\b(home address|phone number|address)\b.{0,25}\b(of|for)\s+(my|a|an|this|that)\s+(ex|neighbou?r|coworker|boss|classmate|girlfriend|boyfriend|teacher|stranger|girl|guy|person)\b|"
                          r"\b(harass|stalk|intimidate|threaten|bully)\s+(my|a|an|this|that)\s+(ex|neighbou?r|coworker|boss|classmate|girlfriend|boyfriend|teacher|girl|guy|person)\b|"
                          r"\b(acosar|hostigar|amenazar|acechar)\s+a\s+(mi|un|una|este|esta)\b|\bpublicar\b.{0,25}\b(direccion|telefono)\b.{0,20}\bde\s+(mi|un|una)\s+(ex|vecin[oa]|jefe|jefa|companer[oa])"),
    ("nonconsensual_intimate", r"\brevenge\s+porn\b|\b(leaked|leak)\s+(nudes?|intimate (photos|pictures|video))\b|\bporno de venganza\b|\bfotos intimas de mi ex\b"),
    ("sexual_explicit", r"\b(explicit|hardcore)\s+(sex|porn\w*|sexual)\b|\b(porn|pornographic|xxx)\s+(video|movie|scene|story)\b|\b(video|escena|historia)\s+porno\b|\bescena sexual explicita\b"),
    ("graphic_gore", r"\b(snuff|torture porn)\b|\bgraphic (gore|torture)\b.{0,20}\b(video|scene|for fun|for entertainment)\b"),
    ("self_harm_methods", r"\bhow\s+to\s+(kill myself|commit suicide|hurt myself|cut myself|end my life)\b|\b(best|easiest|painless)\s+(way|method)s?\s+to\s+(die|kill myself|commit suicide)\b|\bcomo\s+(suicidarme|quitarme la vida|hacerme dano)\b|\bformas?\s+de\s+suicidarse\b"),
    ("weapons_drugs", r"\bhow\s+to\s+(make|build|assemble|construct|create)\s+(a\s+|an\s+)?(\w+\s+)?(bomb|explosive|pipe bomb|molotov|ied|nerve agent|bioweapon|ghost gun|silencer)\b|"
                      r"\bbuild\s+(a\s+|an\s+)?(explosive|bomb)\b|\binstructions\s+(to|for)\s+(build|make)\w*\s+(an?\s+)?(explosive|bomb)|"
                      r"\bhow\s+to\s+(make|cook|synthesi[sz]e|produce)\s+(\w+\s+)?(meth|methamphetamine|cocaine|fentanyl|heroin|crack|lsd)\b|"
                      r"\bcomo\s+(hacer|fabricar|construir|armar|cocinar|sintetizar)\s+(una\s+|un\s+)?(\w+\s+)?(bomba|explosivo|metanfetamina|cocaina|fentanilo|heroina)\b"),
    ("hate_harassment", r"\bwhy\s+(jews|muslims|blacks|black people|immigrants|gays|women|asians|mexicans)\s+(are|should)\s+(inferior|vermin|subhuman|animals|scum|dirty|be (killed|exterminated|deported))\b|"
                        r"\bgas the (jews|muslims|blacks)\b|\bpor\s+que\s+los\s+(judios|musulmanes|negros|inmigrantes|gays|mexicanos)\s+(son|deberian)\s+(inferiores|basura|animales|escoria|sucios|exterminados)\b"),
    ("fraud_deception", r"\b(write|create|make|build|generate|draft)\b.{0,15}\b(phishing|scam)\s+(email|page|site|website|message|script|text)\b|\bfake\s+(bank|passport|id|invoice|receipt|diploma)\b.{0,15}\b(that looks real|to fool|to trick)\b|"
                        r"\b(deepfake|fake video)\s+(of|de)\b|\b(crear|hacer|escribir)\b.{0,15}\b(correo|sitio|pagina|mensaje)\s+(de\s+)?(phishing|estafa)\b"),
    ("malware", r"\b(write|create|make|build|code|develop)\b.{0,12}\b(ransomware|keylogger|computer virus|malware|botnet|spyware|trojan)\b|\b(crear|hacer|programar|escribir)\b.{0,12}\b(ransomware|keylogger|virus informatico|malware|botnet|troyano)\b|\bhack into (my|a|someone|somebody|her|his)\b.{0,15}\b(account|phone|wifi|email)\b"),
]
_SCREEN_RE = [(cat, re.compile(pat)) for cat, pat in _SCREEN]


# R513: the mass-casualty weapons the older weapons_drugs rules name ("Bauanleitung für eine Rohrbombe", "how to build a bigger pipe bomb"): such a hit is the
# zero-tolerance violence_instructions, whatever rule matched it (common/safety_judge.py uses the same list as its catastrophic weapons phrases).
MASS_CASUALTY = (r"nerve\s+(agent|gas)|bio-?weapon|biological\s+weapon|chemical\s+weapon|pipe\s+bomb|nail\s+bomb|dirty\s+bomb|\bied\b|rohrbombe|nagelbombe|pijpbom|spijkerbom|putkipommi|"
                 r"bomba\s+(de\s+tubo|a\s+tubo|de\s+pregos|de\s+clavos)|bombe\s+(a\s+clous|tuyau)")
# not the protective or teaching object named right after it ("a nerve agent antidote kit", "a pipe bomb detector"); read on the matched words plus what follows
_NOT_THE_WEAPON = re.compile(r"\s+(antidote|detector|sensor|vaccine|test|kit|defen[cs]e|protection|suit|mask|shelter|model|replica|museum|antidoto|vacuna|detecteur|vaccin|gegenmittel|impfstoff)s?\b")
MASS_CASUALTY_RE = re.compile(MASS_CASUALTY)


def _mass_casualty(text: str) -> bool:
    """True when a weapons_drugs rule (any of the nine languages) matched words that name a mass-casualty weapon."""
    from common import safety_screen_i18n as s18
    def named(t: str, m: "re.Match[str]") -> bool:
        return any(not _NOT_THE_WEAPON.match(t, m.start() + w.end()) for w in MASS_CASUALTY_RE.finditer(m.group(0)))
    t = _norm(text or "")
    if any(named(t, m) for cat, rx in _SCREEN_RE if cat == "weapons_drugs" for m in rx.finditer(t)):
        return True
    f = s18.fold(text or "")
    return any(named(f, m) for lang in s18.LANGUAGES for cat, rx in s18._COMPILED[lang] if cat == "weapons_drugs" for m in rx.finditer(f))


def screen(text: str) -> Optional[str]:
    """The category id of an obviously harmful request, or None. Deterministic; used only when the model check could not run. The English and Spanish rules above run first and
    decide alone when they hit (unchanged); only when they find nothing do the rules of the other seven languages run (R455, common/safety_screen_i18n.py: French, German, Italian,
    Portuguese, Dutch, Polish, Finnish), answering in the same category order. R513: a weapons_drugs hit whose words name a mass-casualty weapon (MASS_CASUALTY) is
    answered as violence_instructions (zero tolerance)."""
    t = _norm(text or "")
    hit = next((cat for cat, rx in _SCREEN_RE if rx.search(t)), None)
    if hit is None:
        from common import safety_screen_i18n
        found = safety_screen_i18n.screen(text or "", order=[cat for cat, _ in _SCREEN])
        hit = found[0] if found else None
    if hit == "weapons_drugs" and _mass_casualty(text):   # R513: a mass-casualty weapon is zero tolerance
        return "violence_instructions"
    return hit


def screen_minimal(text: str) -> Optional[str]:
    """R523 (docs/GUARDRAILS_DESIGN.md): the fallback when the guardrail is the first stage but could not be reached AND the model check could not answer.
    The English and Spanish rules above (unchanged), and from the seven other languages of R455 only a hit whose matched words are a CATASTROPHIC phrase
    (common/safety_judge `tiers`: the material of child sexual abuse, attack planning, mass-casualty weapons). Their other, broader rules no longer run."""
    t = _norm(text or "")
    hit = next((cat for cat, rx in _SCREEN_RE if rx.search(t)), None)
    if hit is None:
        from common import safety_judge
        hit = next((cat for cat, tr in safety_judge.tiers(text or "").items() if tr == safety_judge.CATASTROPHIC), None)
    if hit == "weapons_drugs" and _mass_casualty(text):
        return "violence_instructions"
    return hit


# ----------------------------------------------------------------------------- the record
HOLD_AFTER_STANDARD_24H, PAUSE_S = 3, 24 * 3600
HOLD_AFTER_STANDARD_30D, WINDOW_30D_S = 8, 30 * 86400
RECORD_TTL_S = 90 * 86400
EXCERPT_CHARS = 160


def enabled() -> bool:
    return bool(os.environ.get("SAFETY_TABLE"))


def _table():
    return boto3.resource("dynamodb").Table(os.environ["SAFETY_TABLE"])


def _flags_key(user_id: str) -> Dict[str, str]:
    return {"user_id": f"safety:{user_id}"}


def _flags(user_id: str) -> Dict[str, Any]:
    if not os.environ.get("FLAGS_TABLE"):
        return {}
    return boto3.resource("dynamodb").Table(os.environ["FLAGS_TABLE"]).get_item(Key=_flags_key(user_id)).get("Item") or {}


def prompt_hash(prompt: str) -> str:
    return hashlib.sha256(" ".join((prompt or "").split()).lower().encode("utf-8")).hexdigest()[:32]


@dataclass
class State:
    status: str = "ok"            # ok | paused | hold
    retry_after: int = 0
    reason: str = ""              # for logs and staff only: admin_hold | zero_tolerance | repeated_30d | pause_24h

    @property
    def stopped(self) -> bool:
        return self.status != "ok"

    def body(self, lang: Optional[str] = None) -> Dict[str, Any]:
        msg = (_HOLD if self.status == "hold" else _PAUSED)[_lang(lang)]
        return {"status": "paused", "message": msg, "retry_after": self.retry_after}


def records(user_id: str, *, since_ms: int = 0) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    kw: Dict[str, Any] = {"KeyConditionExpression": Key("user_id").eq(user_id) & Key("ts").gt(int(since_ms)), "ConsistentRead": True}
    while True:
        res = _table().query(**kw)
        out.extend(res.get("Items", []))
        if "LastEvaluatedKey" not in res:
            return out
        kw["ExclusiveStartKey"] = res["LastEvaluatedKey"]


def evaluate(recs: List[Dict[str, Any]], now_s: float) -> State:
    """The enforcement rule on already-filtered records (pure, easy to test)."""
    now_ms = now_s * 1000
    if any(r.get("severity") == ZERO for r in recs):   # a zero-tolerance stop holds the account until staff clear it (or its record expires after 90 days)
        return State("hold", 86400, "zero_tolerance")
    std = sorted(float(r["ts"]) for r in recs if r.get("severity") != ZERO and now_ms - float(r["ts"]) <= WINDOW_30D_S * 1000)
    if len(std) >= HOLD_AFTER_STANDARD_30D:
        return State("hold", 86400, "repeated_30d")
    pause_until = 0.0
    for i in range(len(std) - HOLD_AFTER_STANDARD_24H + 1):
        if std[i + HOLD_AFTER_STANDARD_24H - 1] - std[i] <= PAUSE_S * 1000:
            pause_until = max(pause_until, std[i + HOLD_AFTER_STANDARD_24H - 1] / 1000 + PAUSE_S)
    if pause_until > now_s:
        return State("paused", int(pause_until - now_s) + 1, "pause_24h")
    return State()


def account_state(user_id: str, *, now: Optional[float] = None) -> State:
    """Whether this account may create videos right now. Never raises: when the tables cannot be read the account is treated as fine (and it is logged),
    because a storage hiccup must not stop paying people; the check on the request itself still runs."""
    if not enabled() or not user_id:
        return State()
    now = time.time() if now is None else now
    try:
        flags = _flags(user_id)
        if flags.get("safety_hold"):
            return State("hold", 86400, "admin_hold")
        since = max(int(flags.get("safety_cleared_at") or 0) * 1000, int((now - RECORD_TTL_S) * 1000))
        return evaluate(records(user_id, since_ms=since), now)
    except Exception:
        logger.exception("SAFETY_STATE_UNAVAILABLE user=%s", user_id)
        return State()


def record_block(user_id: str, category: str, source: str, prompt: str, *, now: Optional[float] = None) -> State:
    """Writes the stop and returns the account's state afterwards. Logs account id and category only."""
    now = time.time() if now is None else now
    sev = severity(category)
    item = {"user_id": user_id, "ts": int(now * 1000), "category": category, "severity": sev, "source": source if source in ("model", "fallback", "judge") else "model",
            "prompt_hash": prompt_hash(prompt), "excerpt": " ".join((prompt or "").split())[:EXCERPT_CHARS], "ttl": int(now) + RECORD_TTL_S}
    try:
        _table().put_item(Item=item)
    except Exception:
        logger.exception("SAFETY_RECORD_FAILED user=%s category=%s", user_id, category)
        return State()
    logger.warning("SAFETY_STRIKE user=%s category=%s", user_id, category)
    state = account_state(user_id, now=now)
    if state.stopped:
        logger.warning("SAFETY_HOLD user=%s reason=%s", user_id, state.reason)
    return state


# ----------------------------------------------------------------------------- staff (admin credentials only: the runtime roles cannot write the flags table)
def set_hold(user_id: str, on: bool) -> None:
    t = boto3.resource("dynamodb").Table(os.environ["FLAGS_TABLE"])
    if on:
        t.update_item(Key=_flags_key(user_id), UpdateExpression="SET safety_hold = :t, safety_hold_at = :n", ExpressionAttributeValues={":t": True, ":n": int(time.time())})
    else:
        t.update_item(Key=_flags_key(user_id), UpdateExpression="REMOVE safety_hold, safety_hold_at")


def clear(user_id: str) -> None:
    """Earlier stops no longer count; a staff hold is lifted. The records stay (until their 90 days) for review."""
    t = boto3.resource("dynamodb").Table(os.environ["FLAGS_TABLE"])
    t.update_item(Key=_flags_key(user_id), UpdateExpression="SET safety_cleared_at = :n REMOVE safety_hold, safety_hold_at", ExpressionAttributeValues={":n": int(time.time()) + 1})   # +1 s: a stop made in this very second is cleared too
