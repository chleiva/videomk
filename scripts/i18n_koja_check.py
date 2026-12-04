#!/usr/bin/env python3
"""Static checks of the Korean and Japanese interface text on every surface (docs/I18N_KO_JA_GLOSSARY.md, docs/I18N_KO_JA_REVIEW.md). No build, no network.

  python3 scripts/i18n_koja_check.py            # report; exit 1 on errors
  python3 scripts/i18n_koja_check.py --widths   # also list every button/chip wider than its English (width: one CJK character = two Latin)

Errors: a key of English missing in ko or ja (web catalogs, iOS Localizable.xcstrings, Android values-ko / values-ja), an empty text, placeholders that differ
(web `{name}`, iOS `%@` `%lld` `%1$@`, Android `%1$s` `%d` `%%`), a `one` plural branch in ko/ja (no plural forms), invalid JSON or XML, an unescaped apostrophe or
quote in an Android string, Hangul in Japanese or kana in Korean.
Warnings: a text with no Hangul (ko) or kana/kanji (ja) where English has words (allow-list: brand and technical tokens), a button/chip/tab label wider than
1.3 x its English (`--widths` lists them all; the default prints the count and the worst ten).
The server catalog is checked by backend/scripts/i18n_check.py (it runs ko and ja too).
"""
import glob
import json
import os
import re
import sys
import xml.dom.minidom
import xml.etree.ElementTree as ET

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
WEB = os.path.join(ROOT, "frontend", "src", "i18n")
XC = os.path.join(ROOT, "mobile", "ios", "Packages", "VideoMKCore", "Sources", "VideoMKCore", "Strings", "Localizable.xcstrings")
RES = os.path.join(ROOT, "mobile", "android", "app", "src", "main", "res")
LANGS = ("ko", "ja")
HANGUL = re.compile(r"[가-힣]")
KANA_KANJI = re.compile(r"[぀-ヿ一-鿿]")
KANA = re.compile(r"[぀-ヿ]")
WIDE = re.compile(r"[ᄀ-ᅟ⺀-꓏가-힣豈-﫿︰-﹏＀-｠￠-￦]")
# text that may stay Latin in every language (brands, formats, codes, addresses)
ALLOW = re.compile(r"^(?:[\W\d_]|VideoMK|videomk|YouTube|TikTok|Instagram|LinkedIn|Facebook|Google|Apple|Play|Store|App|Stripe|PNG|JPG|JPEG|SVG|MP4|MOV|PDF|PPTX|HD|4K|Pro|Max|"
                   r"English|Español|Wi|Fi|OK|Aa|DELETE|ELIMINAR|X|Shorts|Reels|Polly|PowerPoint|Keynote|GIF|HEIC|URL|AI|ID|https?|mailto|www|com|hello|videomk\.com|\w+@\w+\.\w+|"
                   r"[a-z]{2}(?:-[A-Z]{2})?|Mattia|Matías|yourname)*$")
LABEL = re.compile(r"(button|btn|cta|chip|tab|pill|seg|action|menu_item|_go\b|\.go\b|_cta|_label$|\.label$|_short$)", re.I)

errors, warnings, wide = [], [], []
PENDING = json.load(open(os.path.join(ROOT, "scripts", "i18n_koja_pending.json"), encoding="utf-8"))   # left out of ko/ja until the English rewrite
CREDIT_MINUTE = re.compile(r"분마다|분당|1분 길이|최대 1분|1분에 1|길이로 청구|分ごと|分あたり|最長1分|最大1分|1分につき|長さで請求")


def width(s):
    return sum(2 if WIDE.match(c) else 1 for c in s)


def script_check(where, en, text, lang):
    if CREDIT_MINUTE.search(text):
        errors.append(f"{where}: relates credits to minutes or length (owner, 4 Dec 2026): {text[:60]!r}")
    words = re.sub(r"\{[^{}]*\}|%(?:\d+\$)?[,.\d]*(?:lld|llu|ld|lu|d|@|s|f)|%%", " ", en)
    if lang == "ja" and HANGUL.search(text):
        errors.append(f"{where}: Hangul in Japanese: {text[:60]!r}")
    if lang == "ko" and KANA.search(text):
        errors.append(f"{where}: kana in Korean: {text[:60]!r}")
    if re.fullmatch(r"\s*(?:https?://|mailto:)\S+\s*", text):
        return
    if re.search(r"[A-Za-z]{3,}", words) and not (HANGUL if lang == "ko" else KANA_KANJI).search(text):
        latin = re.sub(r"\{[^{}]*\}|%(?:\d+\$)?[,.\d]*(?:lld|llu|ld|lu|d|@|s|f)|%%", " ", text)
        if not ALLOW.match(re.sub(r"\s+", "", latin)) and not ALLOW.match(latin.strip()):
            warnings.append(f"{where}: no {'Hangul' if lang == 'ko' else 'Japanese'} letters: {text[:70]!r}")


def label_width(where, key, en, text):
    if LABEL.search(key) and len(en) <= 24 and width(text) > 1.3 * max(width(en), 6):
        wide.append((width(text) / max(width(en), 1), f"{where}: {en!r} -> {text!r} ({width(en)} -> {width(text)})"))


# ---------------------------------------------------------------- web
PH_WEB = re.compile(r"\{(\w+)")
PLURAL = re.compile(r"\{(\w+),\s*plural,\s*(?:one\s*\{([^{}]*)\}\s*)?other\s*\{([^{}]*)\}\s*\}")


def web_names(s):
    return sorted(set(PH_WEB.findall(PLURAL.sub(lambda m: "{" + m.group(1) + "}", s))))


def check_web():
    n = 0
    for f in sorted(glob.glob(os.path.join(WEB, "*.en.json"))):
        area = os.path.basename(f)[:-8]
        en = json.load(open(f, encoding="utf-8"))
        for lang in LANGS:
            p = os.path.join(WEB, f"{area}.{lang}.json")
            try:
                tr = json.load(open(p, encoding="utf-8"))
            except (OSError, ValueError) as e:
                errors.append(f"web {area}.{lang}.json: {e}")
                continue
            for k in sorted(set(en) - set(tr) - set(PENDING["web"])):
                errors.append(f"web {area}.{lang}: missing {k}")
            for k in sorted(set(tr) - set(en)):
                errors.append(f"web {area}.{lang}: extra {k}")
            for k, v in en.items():
                t = tr.get(k)
                if t is None:
                    continue
                n += 1
                w = f"web {lang} {k}"
                if not t.strip():
                    errors.append(f"{w}: empty")
                    continue
                if web_names(t) != web_names(v):
                    errors.append(f"{w}: placeholders {web_names(t)} vs {web_names(v)}")
                if re.search(r"plural,\s*one\s*\{", t):
                    errors.append(f"{w}: `one` branch")
                if t.count("{") != t.count("}"):
                    errors.append(f"{w}: unbalanced braces")
                script_check(w, v, t, lang)
                label_width(w, k, v, t)
    return n


# ---------------------------------------------------------------- iOS
PH_IOS = re.compile(r"%(?:\d+\$)?(?:lld|llu|ld|lu|d|@|f|\.\d+f)")


def ios_ph(s):
    return sorted(re.sub(r"^%\d+\$", "%", p) for p in PH_IOS.findall(s))


def check_ios():
    try:
        xc = json.load(open(XC, encoding="utf-8"))
    except ValueError as e:
        errors.append(f"iOS xcstrings is not valid JSON: {e}")
        return 0
    n = 0
    for k, v in xc["strings"].items():
        L = v.get("localizations") or {}
        en = L.get("en")
        if not en or k in PENDING["ios"]:
            continue
        for lang in LANGS:
            w = f"ios {lang} {k}"
            t = L.get(lang)
            if not t:
                errors.append(f"{w}: missing")
                continue
            n += 1
            if "stringUnit" in en:
                if "stringUnit" not in t:
                    errors.append(f"{w}: shape differs from English")
                    continue
                a, b = en["stringUnit"]["value"], t["stringUnit"]["value"]
            else:
                pe, pt = en["variations"]["plural"], (t.get("variations") or {}).get("plural") or {}
                if set(pt) != {"other"}:
                    errors.append(f"{w}: plural forms {sorted(pt)} (want other only)")
                if "other" not in pt:
                    continue
                a, b = pe["other"]["stringUnit"]["value"], pt["other"]["stringUnit"]["value"]
            if not b.strip():
                errors.append(f"{w}: empty")
            if ios_ph(a) != ios_ph(b):
                errors.append(f"{w}: placeholders {ios_ph(b)} vs {ios_ph(a)}")
            script_check(w, a, b, lang)
            label_width(w, k, a, b)
    return n


# ---------------------------------------------------------------- Android
PH_AND = re.compile(r"%(?:\d+\$)?[,\d]*[sdf]|%%")


def and_text(e):
    return "".join(e.itertext())


def check_android():
    n = 0
    for f in sorted(glob.glob(os.path.join(RES, "values", "strings*.xml"))):
        base = os.path.basename(f)
        src = {}
        for e in ET.parse(f).getroot():
            if e.get("translatable") == "false" or e.get("name") in PENDING["android"]:
                continue
            if e.tag == "string":
                src[e.get("name")] = and_text(e)
            elif e.tag == "plurals":
                src[e.get("name")] = {i.get("quantity"): and_text(i) for i in e}
        for lang in LANGS:
            p = os.path.join(RES, f"values-{lang}", base)
            if not os.path.exists(p):
                errors.append(f"android values-{lang}/{base}: missing file")
                continue
            raw = open(p, encoding="utf-8").read()
            try:
                xml.dom.minidom.parseString(raw.encode("utf-8"))
            except Exception as e:  # noqa: BLE001
                errors.append(f"android values-{lang}/{base}: invalid XML: {e}")
                continue
            got = {}
            for e in ET.fromstring(raw.encode("utf-8")):
                if e.tag == "string":
                    got[e.get("name")] = and_text(e)
                elif e.tag == "plurals":
                    got[e.get("name")] = {i.get("quantity"): and_text(i) for i in e}
            for k in sorted(set(src) - set(got)):
                errors.append(f"android {lang} {base}: missing {k}")
            for k in sorted(set(got) - set(src)):
                errors.append(f"android {lang} {base}: extra {k}")
            for k, v in src.items():
                t = got.get(k)
                if t is None:
                    continue
                n += 1
                w = f"android {lang} {k}"
                if isinstance(v, dict):
                    if not isinstance(t, dict) or set(t) != {"other"}:
                        errors.append(f"{w}: plural forms {sorted(t) if isinstance(t, dict) else 'string'} (want other only)")
                        continue
                    a, b = v.get("other") or list(v.values())[-1], t["other"]
                else:
                    if isinstance(t, dict):
                        errors.append(f"{w}: plurals where English has a string")
                        continue
                    a, b = v, t
                if not b.strip():
                    errors.append(f"{w}: empty")
                if sorted(PH_AND.findall(a)) != sorted(PH_AND.findall(b)):
                    errors.append(f"{w}: placeholders {sorted(PH_AND.findall(b))} vs {sorted(PH_AND.findall(a))}")
                if re.search(r"(?<!\\)['\"]", b):
                    errors.append(f"{w}: unescaped apostrophe or quote: {b[:60]!r}")
                plain = b.replace("\\'", "'").replace('\\"', '"').replace("\\n", "\n")
                script_check(w, a, plain, lang)
                label_width(w, k, a, plain)
    return n


def main():
    counts = {"web": check_web(), "ios": check_ios(), "android": check_android()}
    for e in errors:
        print("ERROR  ", e)
    for w in warnings:
        print("WARNING", w)
    wide.sort(reverse=True)
    show = wide if "--widths" in sys.argv else wide[:10]
    for _r, w in show:
        print("WIDE   ", w)
    print(f"checked {counts} (ko+ja entries); {len(errors)} errors, {len(warnings)} warnings, {len(wide)} labels wider than 1.3x English")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
