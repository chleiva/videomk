"""R393 (docs/TEMPLATES_R387.md, "slice 1 built"): the TEMPLATE catalog and its server-side expansion. Pure: no model, no AWS call except the optional S3 read of the catalog copy (cached 60 s).

A template is DATA: one entry of the catalog (settings, slots, EN/ES strings, promise, preview keys, gated flag, order, version). Adding or changing a template is CONFIGURATION ONLY while it uses typed fields that
already exist (docs/TEMPLATES_ADD_IN_5_MINUTES.md): `scripts/templates_publish.py` validates and uploads the catalog to the stage's S3 object; the Lambdas read it at runtime (TEMPLATES_CATALOG_BUCKET, key
`templates/catalog.json`, cached TEMPLATES_CACHE_TTL = 60 s, last good copy kept on a read failure) and fall back to the copy bundled in the code (common/data/templates_catalog.json).

The request contract (quote, brief and Create all call `expand`, so the three agree):
    template: {id, version, touched: [setting names]} plus, as ordinary top-level typed fields, the values of the touched settings ONLY (HARD).
    The server fills every other active setting of the template as a SOFT default; a HARD value always wins; an untouched setting must not be sent (400 template_untouched_value).
    `touched` with no value for a setting = "the person chose the plain default": the template value is dropped and nothing is sent to the engine for it.
Active settings are the typed fields the engine supports today. `narration`, `structure`, `titles`, `card_style` are PLANNED (slice 2): reserved in the catalog under `planned`, never sent anywhere.
"""
import copy
import hashlib
import json
import logging
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from common import i18n

logger = logging.getLogger()

SCHEMA = "vmk.templates.v1"
BUNDLED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "templates_catalog.json")
S3_KEY = "templates/catalog.json"
ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")

# setting name -> the top-level request field(s) it fills. Everything here already has a validator (look_choice.parse, music_choice.parse, edit_fields.parse, sf_launcher.validate_options).
ACTIVE: Dict[str, Tuple[str, ...]] = {
    "look": ("look",), "ingredients": ("ingredients",), "sketch_style": ("sketch_style",), "layout": ("layout",), "cutout": ("cutout",), "voice_polish": ("voice_polish",),
    "aspect": ("aspect",), "length": ("target_minutes",), "music": ("music",), "captions": ("captions",), "own_media_only": ("own_media_only",),
}
PLANNED = ("narration", "structure", "titles", "card_style")
LENGTH_SOFT = {"recording": None, "auto_by_media": "auto", "deck_suggested": "auto"}   # `recording`: the recording's own length (nothing sent); the two others use the existing Auto length (R283)
LENGTH_RE = re.compile(r"^(\d+(?:\.\d+)?) ?(s|min)$")
DROP_ORDER = ("cutout", "layout", "sketch_style", "ingredients", "own_media_only", "voice_polish", "look")   # a SOFT value that a HARD one makes invalid is dropped in this order (never an error)
SLOT_KINDS = ("video_own", "photos_clips", "deck", "text", "number")
MEDIA_KEYS = ("media", "library_media", "video_assets")


class TemplateError(Exception):
    """A 400: `code` (machine), `key` (catalog key of the plain sentence), `params`. `body(locale)` is the JSON answer."""

    def __init__(self, code: str, key: str, **params: Any):
        super().__init__(code)
        self.code, self.key, self.params = code, key, params

    def message(self, locale: Optional[str] = None) -> str:
        p = dict(self.params)
        if isinstance(p.get("label"), dict):
            p["label"] = _text(p["label"], _lang(locale or "en"))
        return i18n.t(self.key, locale, **p)

    def body(self, locale: Optional[str] = None) -> Dict[str, Any]:
        return {"code": self.code, "message": self.message(locale), **{k: v for k, v in self.params.items() if k in ("slot", "min", "max", "have", "current_version", "fields") and not isinstance(v, dict)}}


# ------------------------------------------------------------------------------------------------ validation (the publish script and the loader use this one function)
def length_value(v: Any) -> Tuple[bool, Optional[Any]]:
    """(valid, what is sent as `target_minutes`): None = nothing, "auto" = Auto length, a number = minutes."""
    if not isinstance(v, str):
        return False, None
    if v in LENGTH_SOFT:
        return True, LENGTH_SOFT[v]
    m = LENGTH_RE.match(v)
    if not m:
        return False, None
    mins = float(m.group(1)) * (1.0 if m.group(2) == "min" else 1.0 / 60.0)
    return (0.25 <= mins <= 12.0), round(mins, 4)


def settings_to_fields(settings: Dict[str, Any]) -> Dict[str, Any]:
    """The template's active settings as top-level request fields (what the apps would send): the same typed names the validators know."""
    out: Dict[str, Any] = {}
    for name, value in settings.items():
        if name == "length":
            ok, sent = length_value(value)
            if ok and sent is not None:
                out["target_minutes"] = sent
        elif name in ACTIVE:
            out[ACTIVE[name][0]] = copy.deepcopy(value)
    return out


def _typed_errors(fields: Dict[str, Any]) -> List[str]:
    """The existing validators run over the fields; their message is the error."""
    from common import edit_fields, look_choice, music_choice
    errs: List[str] = []
    for fn in (look_choice.parse, music_choice.parse, edit_fields.parse):
        try:
            fn(fields)
        except ValueError as e:
            errs.append(str(e))
    try:
        from engine import format_options
        if fields.get("aspect") is not None and fields["aspect"] not in format_options.ASPECT_IDS:
            errs.append("'aspect' must be one of: " + ", ".join(format_options.ASPECT_IDS))
    except ImportError:   # pragma: no cover - the Lambdas that serve templates ship the engine's format_options
        pass
    for f in ("captions", "own_media_only"):
        if f in fields and not isinstance(fields[f], bool):
            errs.append(f"'{f}' must be true or false")
    return errs


def validate_template(t: Any, *, strict_previews: bool = False) -> List[str]:
    """Every problem of ONE catalog entry, in plain words (empty = valid)."""
    if not isinstance(t, dict):
        return ["a template must be an object"]
    tid = t.get("id")
    p = f"template {tid!r}: "
    errs: List[str] = []
    if not isinstance(tid, str) or not ID_RE.match(tid):
        return [p + "id must be lowercase letters, digits and _ (2 to 40 characters, starting with a letter)"]
    if not isinstance(t.get("version"), int) or isinstance(t.get("version"), bool) or t["version"] < 1:
        errs.append(p + "version must be a whole number from 1")
    if not isinstance(t.get("order"), int) or isinstance(t.get("order"), bool):
        errs.append(p + "order must be a whole number")
    if not isinstance(t.get("gated"), bool):
        errs.append(p + "gated must be true or false")
    for k in ("name", "promise", "scaffold"):
        v = t.get(k)
        if not isinstance(v, dict) or not all(isinstance(v.get(l), str) and v[l].strip() for l in ("en", "es")):
            errs.append(p + f"{k} needs non-empty text in en and es")
    kw = t.get("keywords")
    if not isinstance(kw, dict) or not all(isinstance(kw.get(l), list) and all(isinstance(x, str) and x.strip() for x in kw[l]) for l in ("en", "es")):
        errs.append(p + "keywords needs lists of words in en and es")
    s = t.get("settings")
    if not isinstance(s, dict) or not s:
        errs.append(p + "settings must be an object with at least one setting")
        s = {}
    unknown = sorted(set(s) - set(ACTIVE))
    if unknown:
        errs.append(p + "settings has fields the engine does not support yet: " + ", ".join(unknown) + (" (planned ones go under `planned`)" if set(unknown) & set(PLANNED) else ""))
    if "length" in s and not length_value(s["length"])[0]:
        errs.append(p + "length must be recording, auto_by_media, deck_suggested or a number like '45 s' or '1 min' (15 s to 12 min)")
    fields = settings_to_fields({k: v for k, v in s.items() if k in ACTIVE})
    errs += [p + e for e in _typed_errors(fields)]
    planned = t.get("planned", {})
    if not isinstance(planned, dict) or set(planned) - set(PLANNED):
        errs.append(p + "planned may only hold: " + ", ".join(PLANNED))
    for k in ("changeable", "adaptable"):
        v = t.get(k, [])
        if not isinstance(v, list) or not set(v) <= set(s):
            errs.append(p + f"{k} must list active settings of this template")
    if isinstance(t.get("changeable"), list) and len(t["changeable"]) > 3:
        errs.append(p + "changeable is at most three rows")
    if not isinstance(t.get("accepts", []), list) or not all(isinstance(x, int) and 1 <= x < t.get("version", 1) for x in t.get("accepts", [])):
        errs.append(p + "accepts must list older version numbers")
    slots = t.get("slots")
    if not isinstance(slots, list) or not slots:
        errs.append(p + "slots must be a list with at least one slot")
        slots = []
    ids = set()
    for sl in slots:
        sid = sl.get("id") if isinstance(sl, dict) else None
        if not isinstance(sid, str) or sid in ids:
            errs.append(p + "every slot needs its own id")
            continue
        ids.add(sid)
        if sl.get("kind") not in SLOT_KINDS:
            errs.append(p + f"slot {sid}: kind must be one of " + ", ".join(SLOT_KINDS))
        if not isinstance(sl.get("required"), bool):
            errs.append(p + f"slot {sid}: required must be true or false")
        lab = sl.get("label")
        if not isinstance(lab, dict) or not all(isinstance(lab.get(l), str) and lab[l].strip() for l in ("en", "es")):
            errs.append(p + f"slot {sid}: label needs text in en and es")
        if sl.get("kind") in ("video_own", "photos_clips", "deck"):
            lo, hi = sl.get("min", 1), sl.get("max", 1)
            if not (isinstance(lo, int) and isinstance(hi, int) and 0 <= lo <= hi <= 500):
                errs.append(p + f"slot {sid}: min and max must be whole numbers with 0 <= min <= max <= 500")
            if sl.get("kind") == "video_own" and isinstance(hi, int) and hi > 6:
                errs.append(p + f"slot {sid}: at most 6 own videos")
    if slots and not any(sl.get("required") is True for sl in slots if isinstance(sl, dict)):
        errs.append(p + "at least one slot must be required")
    if any(isinstance(sl, dict) and sl.get("kind") == "video_own" for sl in slots) is False and (s.get("cutout") in ("key", "person") or s.get("layout") == "split"):
        errs.append(p + "cutout and split layout need a video_own slot")
    pv = t.get("preview")
    if not isinstance(pv, dict):
        errs.append(p + "preview must be an object {image, loop, placeholder}")
    elif not pv.get("placeholder"):
        for k in ("image", "loop"):
            if not (isinstance(pv.get(k), str) and pv[k].strip() and ".." not in pv[k] and not pv[k].startswith("/")):
                errs.append(p + f"preview.{k} must be a relative asset key (or set placeholder true)")
    elif strict_previews:
        errs.append(p + "preview is still a placeholder")
    return errs


def validate_catalog(cat: Any, *, strict_previews: bool = False) -> List[str]:
    if not isinstance(cat, dict) or cat.get("schema") != SCHEMA:
        return [f"schema must be {SCHEMA}"]
    ts = cat.get("templates")
    if not isinstance(ts, list) or not (1 <= len(ts) <= 24):
        return ["templates must be a list of 1 to 24 entries"]
    errs: List[str] = []
    if not isinstance(cat.get("catalog_version"), int) or cat["catalog_version"] < 1:
        errs.append("catalog_version must be a whole number from 1")
    ids = [t.get("id") if isinstance(t, dict) else None for t in ts]
    if len(set(ids)) != len(ids):
        errs.append("duplicate template ids")
    orders = [t.get("order") for t in ts if isinstance(t, dict)]
    if len(set(orders)) != len(orders):
        errs.append("duplicate order numbers")
    for t in ts:
        errs += validate_template(t, strict_previews=strict_previews)
    return errs


def fingerprint(t: Dict[str, Any]) -> str:
    """What must bump `version` when it changes: the settings, the slots and the planned settings (strings, previews and order may change freely)."""
    core = {"settings": t.get("settings"), "slots": [{k: v for k, v in sl.items() if k != "label"} for sl in t.get("slots", [])], "planned": t.get("planned", {})}
    return hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()[:12]


def version_problems(new: Dict[str, Any], old: Optional[Dict[str, Any]]) -> List[str]:
    """A template whose settings or slots changed with the same version number (the price token and the stats would lie), or whose version went down."""
    errs: List[str] = []
    olds = {t["id"]: t for t in (old or {}).get("templates", [])}
    for t in new.get("templates", []):
        o = olds.get(t["id"])
        if o is None:
            continue
        if t["version"] < o["version"]:
            errs.append(f"template {t['id']!r}: version {t['version']} is lower than the published {o['version']}")
        elif t["version"] == o["version"] and fingerprint(t) != fingerprint(o):
            errs.append(f"template {t['id']!r}: settings or slots changed, so version must go up from {o['version']} (put {o['version']} in `accepts` only if the old apps stay valid)")
    return errs


# ------------------------------------------------------------------------------------------------ the catalog at runtime (S3 copy per stage, bundled fallback)
_cache: Dict[str, Any] = {"at": 0.0, "cat": None, "src": "bundled"}
_override: Optional[Dict[str, Any]] = None   # tests
_reader = None                               # tests: a function (bucket, key) -> bytes


def set_override(cat: Optional[Dict[str, Any]]) -> None:
    global _override
    _override = cat
    _cache.update(at=0.0, cat=None, src="bundled")


def bundled() -> Dict[str, Any]:
    with open(BUNDLED, encoding="utf-8") as fh:
        return json.load(fh)


def _read_s3(bucket: str, key: str) -> bytes:
    if _reader is not None:
        return _reader(bucket, key)
    import boto3
    return boto3.client("s3").get_object(Bucket=bucket, Key=key)["Body"].read()


def catalog(now: Optional[float] = None) -> Dict[str, Any]:
    """The catalog this stage serves: the stage's S3 copy when TEMPLATES_CATALOG_BUCKET is set and the copy is valid, else the last good copy, else the bundled one. Never raises."""
    if _override is not None:
        return _override
    now = time.time() if now is None else now
    ttl = float(os.environ.get("TEMPLATES_CACHE_TTL", "60"))
    if _cache["cat"] is not None and now - _cache["at"] <= ttl:
        return _cache["cat"]
    bucket = os.environ.get("TEMPLATES_CATALOG_BUCKET", "")
    if bucket:
        try:
            cat = json.loads(_read_s3(bucket, os.environ.get("TEMPLATES_CATALOG_KEY", S3_KEY)).decode("utf-8"))
            bad = validate_catalog(cat)
            if bad:
                raise ValueError("; ".join(bad[:3]))
            _cache.update(at=now, cat=cat, src="s3")
            return cat
        except Exception:   # noqa: BLE001 - a catalog read must never stop Create
            logger.exception("TEMPLATES_CATALOG_READ_FAILED (keeping %s)", "the last good copy" if _cache["cat"] is not None else "the bundled copy")
            if _cache["cat"] is not None:
                _cache["at"] = now
                return _cache["cat"]
    cat = bundled()
    _cache.update(at=now, cat=cat, src="bundled")
    return cat


def source() -> str:
    if _cache["cat"] is None:
        catalog()
    return _cache["src"]


def find(tid: Any, cat: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    for t in (cat or catalog())["templates"]:
        if t["id"] == tid:
            return t
    return None


# ------------------------------------------------------------------------------------------------ visibility (server-side gate)
def stage_missing(t: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """Why this stage cannot make the template (a setting names something the stage has not switched on), or None. A template like that is simply not listed."""
    s = t["settings"]
    from common import looks, plans
    f = looks.flags()
    cfg = plans.config() if cfg is None else cfg
    sketch = s.get("look") == "whiteboard" or "sketch" in (s.get("ingredients") or [])
    if sketch and not f["whiteboard"]:
        return "whiteboard"
    if s.get("cutout") == "person" and cfg.get("cutout_person_enabled") is not True:
        return "cutout_person"
    if s.get("voice_polish") == "on" and cfg.get("voice_polish_enabled") is not True:
        return "voice_polish"
    if any(sl["kind"] == "deck" for sl in t["slots"]) and os.environ.get("DECKS_ENABLED") != "1":
        return "decks"
    try:
        from engine import format_options
        if s.get("aspect") and s["aspect"] not in format_options.ready_aspects():
            return "aspect"
    except ImportError:   # pragma: no cover
        pass
    return None


def visible(t: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None) -> bool:
    """Listed and usable on this stage: the master knob `templates_enabled`, not in `templates_off`, a gated template only when its id is in `templates_gated_on` (its golden sample passed here), and the stage has what it needs."""
    from common import plans
    cfg = plans.config() if cfg is None else cfg
    if cfg.get("templates_enabled") is not True or t["id"] in (cfg.get("templates_off") or []):
        return False
    if t.get("gated") and t["id"] not in (cfg.get("templates_gated_on") or []):
        return False
    return stage_missing(t, cfg) is None


def visible_templates(cfg: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    return sorted((t for t in catalog()["templates"] if visible(t, cfg)), key=lambda t: t["order"])


# ------------------------------------------------------------------------------------------------ capabilities
def _lang(loc: str) -> str:
    """en, es, ko or ja (anything else is English). ko and ja texts are optional in the catalog (the validator requires en and es only): `_text` falls back to English."""
    l = str(loc or "").lower()
    return next((x for x in ("es", "ko", "ja") if l.startswith(x)), "en")


def _text(v: Dict[str, Any], l: str) -> Any:
    return v.get(l) or v["en"]


def capabilities(loc: str, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`capabilities.templates`: {available, catalog_version, items: [...]} in the person's language. Hidden templates are absent (no `gated` ones leak). `planned` fields are listed under `planned` only."""
    from common import plans
    cfg = plans.config() if cfg is None else cfg
    l = _lang(loc)
    base = os.environ.get("TEMPLATES_PREVIEW_BASE", "").rstrip("/")
    items = []
    for t in visible_templates(cfg):
        pv = t.get("preview") or {}
        url = (lambda k: (f"{base}/{k}" if base and k else None))
        items.append({
            "id": t["id"], "version": t["version"], "order": t["order"], "name": _text(t["name"], l), "promise": _text(t["promise"], l), "gated": bool(t.get("gated")), "experimental": bool(t.get("experimental")),
            "slots": [{"id": s["id"], "kind": s["kind"], "required": s["required"], **{k: s[k] for k in ("min", "max", "max_chars", "needs_speech", "min_s", "max_s") if k in s}, "label": _text(s["label"], l)} for s in t["slots"]],
            "settings": copy.deepcopy(t["settings"]), "changeable": list(t.get("changeable", [])), "planned": copy.deepcopy(t.get("planned", {})), "planned_active": False,
            "scaffold": _text(t["scaffold"], l), "keywords": list(_text(t["keywords"], l)),
            "keywords_all": {"en": list(t["keywords"]["en"]), "es": list(t["keywords"]["es"])},   # R402: `keywords` stays the request-locale list (built clients, ko and ja included); `keywords_all` has en and es (the clients' word matcher reads Latin words only)
           
            "preview": {"image": url(pv.get("image")), "loop": url(pv.get("loop")), "placeholder": bool(pv.get("placeholder"))},
            "request": {"field": "template", "shape": {"id": t["id"], "version": t["version"], "touched": []}},
        })
    return {"available": bool(items), "enabled": cfg.get("templates_enabled") is True, "catalog_version": catalog().get("catalog_version"), "items": items,
            "request_note": "Send template {id, version, touched} plus ONLY the touched settings as ordinary top-level fields; the server fills the rest."}


# ------------------------------------------------------------------------------------------------ expansion (the one function quote, brief and Create share)
class Expansion(Dict[str, Any]):
    """info of an expanded request: id, version, touched, hard {setting: value}, soft {setting: value}, dropped [setting], fields {field: value} (what the template added to the body), key (price text)."""


def _shape(raw: Any) -> Tuple[str, int, List[str]]:
    if not isinstance(raw, dict) or set(raw) - {"id", "version", "touched"}:
        raise TemplateError("template_invalid", "tpl.err.invalid")
    tid, ver, touched = raw.get("id"), raw.get("version"), raw.get("touched", [])
    if not isinstance(tid, str) or not isinstance(ver, int) or isinstance(ver, bool) or not isinstance(touched, list) or not all(isinstance(x, str) for x in touched) or len(touched) > 20:
        raise TemplateError("template_invalid", "tpl.err.invalid")
    return tid, ver, sorted(set(touched))


def _coherent(fields: Dict[str, Any], hard: set) -> Tuple[Dict[str, Any], List[str]]:
    """Drops SOFT fields a HARD one makes invalid or flips (never an error, never the person's value). Returns the fields and the dropped setting names."""
    from common import look_choice
    fields, dropped = dict(fields), []
    soft_of = {ACTIVE[s][0]: s for s in ACTIVE}
    if "layout" in hard and fields.get("layout") in (None, "auto"):   # a cut-out needs the split layout: the person turned it off
        if "cutout" in fields and "cutout" not in hard:
            fields.pop("cutout")
            dropped.append("cutout")
    for _ in range(len(DROP_ORDER) + 1):
        try:
            parsed = look_choice.parse(fields)
        except look_choice.Invalid:
            parsed = None
        hard_look = fields.get("look") if "look" in hard else None
        flipped = parsed is not None and hard_look not in (None, "auto") and parsed.get("look") != hard_look
        if parsed is not None and not flipped:
            break
        for name in DROP_ORDER:
            field = ACTIVE[name][0]
            if name in hard or field not in fields:
                continue
            fields.pop(field)
            dropped.append(name)
            break
        else:
            break
    return fields, dropped


def expand(body: Dict[str, Any], *, cfg: Optional[Dict[str, Any]] = None, cat: Optional[Dict[str, Any]] = None) -> Tuple[Dict[str, Any], Optional[Expansion]]:
    """(the body with the template laid under the person's values, info) or (body, None) when no `template` was sent. Raises TemplateError (a 400). The returned body has no `template` key."""
    if not isinstance(body, dict) or body.get("template") is None:
        return body, None
    from common import plans
    cfg = plans.config() if cfg is None else cfg
    tid, ver, touched = _shape(body["template"])
    if cfg.get("templates_enabled") is not True:
        raise TemplateError("template_unknown", "tpl.err.unknown")
    t = find(tid, cat)
    if t is None or not visible(t, cfg):   # a gated template that is not switched on looks exactly like an unknown id
        raise TemplateError("template_unknown", "tpl.err.unknown")
    if ver != t["version"]:
        if ver < t["version"] and ver in t.get("accepts", []):
            pass   # the catalog says the old apps stay valid (config-only migration)
        elif ver < t["version"]:
            raise TemplateError("template_version_old", "tpl.err.version_old", current_version=t["version"])
        else:
            raise TemplateError("template_unknown", "tpl.err.unknown")
    bad = [x for x in touched if x not in t["settings"]]
    if bad:
        raise TemplateError("template_touched_invalid", "tpl.err.touched", fields=", ".join(bad))
    out = {k: v for k, v in body.items() if k != "template"}
    soft_fields = settings_to_fields(t["settings"])
    hard: Dict[str, Any] = {}
    stray = []
    for name in t["settings"]:
        keys = ACTIVE[name]
        if name in touched:
            for k in keys:   # HARD: the person's value stays as sent; none sent = the plain default (the template value is not used)
                if k in out and out[k] is not None:
                    hard[name] = out[k]
                soft_fields.pop(k, None)
        elif any(out.get(k) is not None for k in keys):
            stray.append(name)
    if stray:
        raise TemplateError("template_untouched_value", "tpl.err.untouched_value", fields=", ".join(stray))
    merged = {**out, **soft_fields}
    merged_fields = {k: merged[k] for k in merged if k in {f for ks in ACTIVE.values() for f in ks}}
    kept, dropped = _coherent(merged_fields, {n for n in touched if n in t["settings"]})
    for k in merged_fields:
        if k not in kept:
            merged.pop(k, None)
    applied = {k: v for k, v in kept.items() if k in soft_fields}
    key = price_key(tid, t["version"], touched, kept)
    info = Expansion(id=tid, version=t["version"], touched=touched, hard=hard, soft={n: t["settings"][n] for n in t["settings"] if n not in touched and n not in dropped}, dropped=dropped, fields=applied, key=key,
                     name=t["name"], experimental=bool(t.get("experimental")))
    return merged, info


def price_key(tid: str, version: int, touched: List[str], fields: Dict[str, Any]) -> str:
    """The text added to the price inputs: binds the price token to the template id and version, which settings the person touched, and a hash of the EXPANDED typed settings (R340 re-review)."""
    h = hashlib.sha256(json.dumps(fields, sort_keys=True, default=str).encode()).hexdigest()[:8]
    return f"template={tid}@{version};touched={','.join(sorted(touched))};expanded={h}"


def join_key(*parts: str) -> str:
    return ";".join(p for p in parts if p)


# ------------------------------------------------------------------------------------------------ slots (before pricing)
def counts_of(body: Dict[str, Any], declared: Optional[Dict[str, Any]] = None) -> Dict[str, int]:
    """What the request attaches, from the ids it sends (the quote adds `declared`, attachments still uploading). `library` ids may be photos or videos: they count toward totals and as possible videos."""
    n = {k: len(body.get(k)) if isinstance(body.get(k), list) else 0 for k in MEDIA_KEYS}
    dv = len((declared or {}).get("videos") or [])
    dp = int((declared or {}).get("photos") or 0)
    return {"photos": n["media"] + dp, "library": n["library_media"], "videos": n["video_assets"] + dv, "deck": 1 if body.get("deck") else 0,
            "total": n["media"] + n["library_media"] + n["video_assets"] + dv + dp}


def check_slots(tid: str, counts: Dict[str, int], cat: Optional[Dict[str, Any]] = None) -> None:
    """Raises TemplateError with a plain code when a media slot is not met: template_slot_missing | template_slot_too_many | template_slot_kind. Text slots are the prompt's business (not checked here).
    Durations and speech (`needs_speech`, `min_s`, `max_s`) are NOT checked in slice 1: the recording route and the suggestion judge them."""
    t = find(tid, cat)
    if t is None:
        return
    kinds = {sl["kind"] for sl in t["slots"]}
    if "deck" in kinds and "photos_clips" not in kinds and (counts["total"] > 0 and counts["deck"] > 0):
        raise TemplateError("template_slot_kind", "tpl.err.slot_kind", slot="deck")
    if "deck" not in kinds and counts["deck"] > 0:
        raise TemplateError("template_slot_kind", "tpl.err.slot_kind", slot=next((s["id"] for s in t["slots"] if s["kind"] in ("video_own", "photos_clips")), "media"))
    for sl in t["slots"]:
        if sl["kind"] not in ("video_own", "photos_clips", "deck"):
            continue
        lo, hi = int(sl.get("min", 1)), int(sl.get("max", 1))
        label = sl["label"]
        if sl["kind"] == "deck":
            have, possible = counts["deck"], counts["deck"]
        elif sl["kind"] == "video_own":
            have, possible = counts["videos"], counts["videos"] + counts["library"]
        else:
            have = possible = counts["total"]
        if not sl["required"] and possible == 0:
            continue
        if possible < max(lo, 1 if sl["required"] else 0):
            raise TemplateError("template_slot_missing", "tpl.err.slot_missing", slot=sl["id"], min=lo, max=hi, have=possible, label=label)
        if have > hi:
            raise TemplateError("template_slot_too_many", "tpl.err.slot_too_many", slot=sl["id"], min=lo, max=hi, have=have, label=label)


# ------------------------------------------------------------------------------------------------ the decided block for the request check, the HARD note, the adaptation record
FIELD_LABEL = {"look": "look", "ingredients": "ingredients", "sketch_style": "sketch style", "layout": "layout", "cutout": "cut-out", "voice_polish": "voice polish", "aspect": "shape", "length": "length", "music": "music",
               "captions": "subtitles", "own_media_only": "own media only"}


def _show(v: Any) -> str:
    return ",".join(map(str, v)) if isinstance(v, list) else str(v)


def decided_block(info: Dict[str, Any], body: Optional[Dict[str, Any]] = None) -> str:
    """The 'decided settings' block appended to the USER part of the request check's input (the system prompt, `_EDIT_READ`, is untouched: it is at its size guard). Short (under 700 characters), typed names and values only,
    never the person's text. Locked = touched (HARD); decided = the template's soft values. Slice 2 adds the `adapt` answer; here it is information for the reading only."""
    hard = ", ".join(f"{k}={_show(v)}" for k, v in sorted(info["hard"].items())) or "none"
    soft = " ".join(f"{k}={_show(v)}" for k, v in info["soft"].items() if k in ACTIVE)
    return (f'DECIDED SETTINGS (template "{info["name"]["en"]}" v{info["version"]})\nlocked by the person (never change): {hard}\n'
            f'decided by the template (the words may refine them; say nothing about them): {soft}')[:700]


def hard_conflicts(info: Dict[str, Any], edit: Optional[Dict[str, Any]]) -> List[str]:
    """The HARD (touched) settings that the request check's typed reading of the WORDS tried to change (deterministic comparison of typed values; the words themselves are never used here). Names, sorted."""
    if not info or not isinstance(edit, dict):
        return []
    hard, out = info["hard"], set()
    cut = edit.get("cutout")
    if "cutout" in info["touched"] and cut in ("key", "person") and hard.get("cutout", "off") != cut:
        out.add("cutout")
    if "layout" in info["touched"] and edit.get("layout") == "full" and hard.get("layout") == "split":
        out.add("layout")
    look = edit.get("look")
    if "sketch_style" in info["touched"] and look in ("paper", "night", "neon") and hard.get("sketch_style", look) != look:
        out.add("sketch_style")
    if "music" in info["touched"] and edit.get("music") is True and hard.get("music") == "off":
        out.add("music")
    orient = {"landscape": ("16:9",), "portrait": ("9:16",), "square": ("1:1", "4:5")}.get(edit.get("orientation"))
    if "aspect" in info["touched"] and orient and hard.get("aspect") not in orient:
        out.add("aspect")
    cap = edit.get("captions")
    if "captions" in info["touched"] and cap and hard.get("captions") is False:
        out.add("captions")
    target = (edit.get("trim") or {}).get("target_s") if isinstance(edit.get("trim"), dict) else None
    if "length" in info["touched"] and target and isinstance(hard.get("length"), (int, float)) and abs(float(target) - float(hard["length"]) * 60.0) > 2.0:
        out.add("length")
    return sorted(out)


def notes(info: Optional[Dict[str, Any]], edit: Optional[Dict[str, Any]], loc: str) -> List[Dict[str, Any]]:
    """The plain notes for the answer: `template_hard_kept` when the words tried to change something the person set. (`template_adapted`, a soft field changed by the words, is slice 2: see `adapted_record`.)"""
    if not info:
        return []
    fields = hard_conflicts(info, edit)
    if not fields:
        return []
    names = ", ".join(i18n.t(f"tpl.field.{f}", loc) for f in fields)
    return [{"key": "template_hard_kept", "text": i18n.t("tpl.note.template_hard_kept", loc, fields=names), "fields": fields}]


def adapted_record(field: str, to: Any, quote: str) -> Dict[str, Any]:
    """Slice 2 data path: one planner adaptation of a SOFT field. `quote` = the person's own words that asked for it. Validated by `validate_adaptations`; kept on the video row as counts and names only (never the quote)."""
    return {"field": field, "to": to, "quote": quote}


def validate_adaptations(info: Dict[str, Any], adapt: Any, cat: Optional[Dict[str, Any]] = None) -> Tuple[List[Dict[str, Any]], List[str]]:
    """(accepted, dropped field names). A field must be in the template's `adaptable`, not HARD (touched), have a quote, and its value must pass the field's own validator. Pure; used by slice 2."""
    t = find(info["id"], cat)
    ok, dropped = [], []
    for a in adapt if isinstance(adapt, list) else []:
        f = a.get("field") if isinstance(a, dict) else None
        if not t or f not in t.get("adaptable", []) or f in info["touched"] or not (isinstance(a.get("quote"), str) and a["quote"].strip()):
            dropped.append(str(f))
            continue
        fields = settings_to_fields({**t["settings"], f: a.get("to")})   # the whole template with ONE setting changed: a value that only fits another look is refused
        if not settings_to_fields({f: a.get("to")}) and f != "length" or _typed_errors(fields) or (f == "length" and not length_value(a.get("to"))[0]):
            dropped.append(str(f))
            continue
        ok.append(adapted_record(f, a["to"], a["quote"]))
    return ok, dropped


# ------------------------------------------------------------------------------------------------ the video row and the counts-only statistics
def row_fields(info: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The video row's stats-only fields (template id, version, the NAMES of the touched settings). Nothing else; empty without a template."""
    if not info:
        return {}
    return {"template_id": info["id"], "template_version": info["version"], "template_touched": list(info["touched"])}


STATS_PARTITION = "tpl:"
RETENTION_DAYS = 90


def stats_row(info: Dict[str, Any], event: str, video_id: str, locale: str = "", platform: str = "", now: Optional[float] = None) -> Dict[str, Any]:
    """One usage-table item, counts only (R385 rules): partition `tpl:<UTC day>`, sort key = first 16 hex of sha256(event + video id) (the video id is never stored), `ttl` 90 days. Kept: template id, version, the event
    name, the touched setting NAMES, locale (en|es|ko|ja), platform (web|ios|android|''). NOT kept: the account id, prompt text, file names, name or role text."""
    now = time.time() if now is None else now
    h = hashlib.sha256(f"{event}:{video_id}".encode()).hexdigest()[:16]
    return {"user_id": STATS_PARTITION + time.strftime("%Y-%m-%d", time.gmtime(now)), "day": h, "ttl": int(now) + RETENTION_DAYS * 86400, "tpl": info["id"], "tpl_v": int(info["version"]), "ev": event,
            "touched": list(info["touched"]), "loc": next((x for x in ("es", "ko", "ja") if str(locale).startswith(x)), "en"), **({"pf": platform} if platform in ("web", "ios", "android") else {})}


def record_stats(info: Optional[Dict[str, Any]], event: str, video_id: str, user_id: str, *, locale: str = "", platform: str = "", put=None, is_test=None) -> bool:
    """Writes the row; never raises; test and staff accounts (the unlimited flag, R356) are never counted."""
    try:
        if not info:
            return False
        table = os.environ.get("USAGE_TABLE", "")
        if put is None and not table:
            return False
        if is_test is None:
            from common import wallet
            is_test = wallet.is_unlimited
        if is_test(user_id):
            return False
        item = stats_row(info, event, video_id, locale, platform)
        if put is None:
            import boto3
            put = boto3.resource("dynamodb").Table(table).put_item
        put(Item=item)
        return True
    except Exception:   # noqa: BLE001 - statistics never fail or delay a video
        logger.warning("TEMPLATE_STATS_NOT_SAVED")
        return False
