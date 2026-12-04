#!/usr/bin/env python3
"""Checks the Spanish, Korean and Japanese text against the English text (docs/I18N.md, docs/I18N_KO_JA_GLOSSARY.md).

  python backend/scripts/i18n_check.py           # human report; exit 1 on errors
  python backend/scripts/i18n_check.py --strict  # warnings are errors too

Catalogs checked: the server (backend/lambdas/common/i18n.py: EN, ES, KO, JA) and the web (frontend/src/i18n/<area>.<en|es|ko|ja>.json).
Korean and Japanese (4 Dec 2026): a plural block carries only `other` (no plural forms in these languages); a text with no Hangul (ko) or kana/kanji (ja) where English
has words is a warning (untranslated), and the length check counts width (one CJK character = two Latin ones).
Errors: a key missing in either language, placeholder names that differ ({name}, plural arguments; a plural's branch words are not names), an empty string, a plural the
formatters cannot render (only one/other), a number English counts that Spanish does not (Spanish may count more: its words agree with the number).
Warnings: a Spanish text identical to the English one (allowed for a short list of names and numbers), a Spanish text that looks untranslated
(many common English words in it), 'vídeo' with an accent, words the glossary avoids (ordenador, computadora, móvil, celular), or a text more than
1.8 times longer than the English one (Spanish is about 25% longer; a lot more breaks a layout).
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "backend", "lambdas"))

SAME_OK = {"ok", "error", "email", "total", "youtube", "tiktok", "4k", "720p", "1080p", "x", "vertical", "apple", "google", "videomk", "instagram", "linkedin", "english", "español"}   # lower case: names and words that are the same in both languages
AVOID = re.compile(r"\b(ordenador|computadora|móvil|moviles|móviles|celular|vídeo|vídeos)\b", re.I)
EN_WORDS = re.compile(r"\b(the|and|your|you|please|try|again|with|this|that|have|failed|error|video|loading)\b", re.I)
PLURAL_ARG = re.compile(r"\{(\w+),\s*plural,")
MAX_RATIO = 1.8


# the ONE plural form both formatters render (common/i18n.t and frontend/src/lib/i18n.ts `PLURAL`): `{n, plural, one {...} other {...}}`, `#` is the number;
# `one` is optional (Korean and Japanese: `{n, plural, other {#개}}`)
PLURAL_BLOCK = re.compile(r"\{(\w+),\s*plural,\s*(?:one\s*\{([^{}]*)\}\s*)?other\s*\{([^{}]*)\}\s*\}")
ONE_BRANCH = re.compile(r"\{\w+,\s*plural,\s*one\s*\{")
CJK = {"ko": re.compile(r"[\uac00-\ud7a3]"), "ja": re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")}
NAMES = {"es": "Spanish", "ko": "Korean", "ja": "Japanese"}
try:   # keys left out of Korean and Japanese until their English source is rewritten (owner, 4 Dec 2026: no credit-minute relation in any language)
    PENDING = json.load(open(os.path.join(ROOT, "scripts", "i18n_koja_pending.json"), encoding="utf-8"))
except (OSError, ValueError):
    PENDING = {}


def width(text: str) -> int:
    """Display width: a CJK character (Hangul, kana, kanji, full-width forms) counts two."""
    return sum(2 if re.match(r"[\u1100-\u115f\u2e80-\ua4cf\uac00-\ud7a3\uf900-\ufaff\ufe30-\ufe4f\uff00-\uff60\uffe0-\uffe6]", c) else 1 for c in text)


def placeholders(text: str) -> set:
    """The placeholder names of a text, exactly as the web's parity test reads them (frontend/src/lib/i18n.ts `placeholderNames`): a plural block is its number's name and
    its branch texts are words, not names ("add {n, plural, one {it} other {them}}" has the one name `n`; before 4 Dec 2026 `it` and `them` were counted as names)."""
    return set(re.findall(r"\{(\w+)", PLURAL_BLOCK.sub(lambda m: "{" + m.group(1) + "}", text)))


def plural_args(text: str) -> set:
    return set(PLURAL_ARG.findall(text))


def unrenderable_plural(text: str) -> bool:
    """A plural the formatters cannot render (another shape than one/other): it would be shown raw to the person."""
    return bool(PLURAL_ARG.search(PLURAL_BLOCK.sub("", text)))


def compare(name: str, en: dict, es: dict, lang: str = "es"):
    errors, warnings = [], []
    lname = NAMES[lang]
    if lang != "es":
        name = f"{name}/{lang}"
    skip = set(PENDING.get("web" if name.startswith("web") else "server", [])) if lang != "es" else set()   # left out of ko/ja until the English rewrite
    for k in sorted(set(en) - set(es) - skip):
        errors.append(f"{name}: '{k}' is missing in {lname}")
    for k in sorted(set(es) - set(en)):
        errors.append(f"{name}: '{k}' exists only in {lname}")
    for k in sorted(set(en) & set(es)):
        a, b = en[k], es[k]
        if not isinstance(a, str) or not isinstance(b, str):
            errors.append(f"{name}: '{k}' is not a string")
            continue
        if not b.strip():
            errors.append(f"{name}: '{k}' is empty in {lname}")
            continue
        if placeholders(a) != placeholders(b):
            errors.append(f"{name}: '{k}' placeholders differ: en {sorted(placeholders(a))} {lang} {sorted(placeholders(b))}")
        # Plurals: every block must be the one/other form both formatters render, and a number English counts ("1 credit", "2 credits") must be counted in Spanish too
        # (Spanish has the same two forms). Spanish may count a number English does not ("{n} left" / "te queda 1", "te quedan 2": its verbs and adjectives agree with
        # the number, R497); that is the web catalog's own rule (frontend/src/lib/i18n.test.ts, "English '1 changed' reads right either way").
        for tl, txt in (("en", a), (lang, b)):
            if unrenderable_plural(txt):
                errors.append(f"{name}: '{k}' has a plural form the formatter cannot render ({tl}): only one/other")
        if lang in CJK and ONE_BRANCH.search(b):
            errors.append(f"{name}: '{k}' has a `one` branch: {lname} has no plural forms, write `other` only")
        if plural_args(a) - plural_args(b):
            errors.append(f"{name}: '{k}' plural forms differ: English counts {sorted(plural_args(a) - plural_args(b))}, {lname} does not")
        words = re.sub(r"videomk", "", re.sub(r"\{[^{}]*\}", "", a), flags=re.I)   # placeholders and the brand are not translatable text
        if a.strip() == b.strip() and a.strip().lower() not in SAME_OK and len(re.sub(r"[^A-Za-z]", "", words)) > 3:
            warnings.append(f"{name}: '{k}' is identical to English: {a!r}")
        elif lang in CJK and len(re.sub(r"[^A-Za-z]", "", words)) > 3 and not CJK[lang].search(b) and a.strip().lower() not in SAME_OK:
            warnings.append(f"{name}: '{k}' has no {lname} letters: {b!r}")
        elif len(EN_WORDS.findall(re.sub(r"\{[^{}]*\}", "", b))) >= 3:
            warnings.append(f"{name}: '{k}' looks untranslated: {b!r}")
        if lang == "es" and AVOID.search(b):
            warnings.append(f"{name}: '{k}' uses a word the glossary avoids: {b!r}")
        if lang == "es" and len(a) >= 24 and len(b) > MAX_RATIO * len(a):
            warnings.append(f"{name}: '{k}' is {len(b) / len(a):.1f}x longer than English")
        if lang in CJK and len(a) >= 24 and width(b) > MAX_RATIO * width(a):
            warnings.append(f"{name}: '{k}' is {width(b) / width(a):.1f}x wider than English")
    return errors, warnings


def check_all():
    errors, warnings = [], []
    from common import i18n
    for lang in ("es", "ko", "ja"):
        e, w = compare("server", i18n.EN, i18n.CATALOG[lang], lang)
        errors += e
        warnings += w
    web = os.path.join(ROOT, "frontend", "src", "i18n")
    if os.path.isdir(web):
        cats = {"en": {}, "es": {}, "ko": {}, "ja": {}}
        for fn in sorted(os.listdir(web)):   # per-area catalogs (common, marketing, auth, app-create, app-library, app-player): `<area>.<lang>.json`
            for lang, target in cats.items():
                if fn.endswith(f".{lang}.json"):
                    target.update(json.load(open(os.path.join(web, fn), encoding="utf-8")))
        for legacy, target in (("en.json", cats["en"]), ("es.json", cats["es"])):   # the old single files, if a branch still has them
            if os.path.isfile(os.path.join(web, legacy)):
                target.update(json.load(open(os.path.join(web, legacy), encoding="utf-8")))
        for lang in ("es", "ko", "ja"):
            e, w = compare("web", cats["en"], cats[lang], lang)
            errors += e
            warnings += w
    return errors, warnings


def main() -> int:
    strict = "--strict" in sys.argv
    errors, warnings = check_all()
    for line in errors:
        print("ERROR  ", line)
    for line in warnings:
        print("WARNING", line)
    print(f"{len(errors)} errors, {len(warnings)} warnings")
    return 1 if errors or (strict and warnings) else 0


if __name__ == "__main__":
    sys.exit(main())
