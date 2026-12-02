"""R366: sub- and superscripts, chemical formulas and unit powers, one deterministic place (pure functions, no model, no prompt rule).

The planner writes formulas in whatever form it likes: `CO_{2}` (LaTeX-like), `CO$_2$`, `m^2`, `CO₂` (Unicode), or plain `CO2`. Two surfaces draw them:

  * the sketchboard's hand (engine/whiteboard/hand.py) writes from the HAND font's outlines. Its stroke tables hold only ² ³ ¹; the Unicode subscripts (₂ ...) are NOT in Patrick Hand,
    so a `CO₂` was drawn from a hatch over a missing glyph. `to_markup` turns every form into the hand's own markup (`CO_{2}`, `m^{2}`), which the hand writes as small lowered or
    raised digits of the same font. The markup never reaches the screen as text.
  * the cards (Inter, engine/canvas.py) draw strings with Pillow: Inter has ₀-₉ and ⁰-⁹, so `to_plain` turns the markup into those characters; a character with no such form is
    written plain (digits, never braces, never an underscore or a caret on screen).

Plain `CO2`, `H2O`, `m2`, `E=mc2` are typed by the model without markup: a SMALL whitelist of well-known formulas and unit powers is read as a formula (never a general
"letters then digits" rule: "B2B", "A4", "R2D2", "3D" stay as written).
"""
import re

SUB = {"0": "₀", "1": "₁", "2": "₂", "3": "₃", "4": "₄", "5": "₅", "6": "₆", "7": "₇", "8": "₈", "9": "₉", "+": "₊", "-": "₋", "(": "₍", ")": "₎"}
SUP = {"0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴", "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹", "+": "⁺", "-": "⁻", "(": "⁽", ")": "⁾", "n": "ⁿ"}
_UNSUB = {v: k for k, v in SUB.items()}
_UNSUP = {v: k for k, v in SUP.items()}
_UNSUB_RUN = re.compile("[" + "".join(_UNSUB) + "]+")
_UNSUP_RUN = re.compile("[" + "".join(_UNSUP) + "]+")

# the formulas read from plain text (whole word, case as written): the common chemistry of a school video
FORMULAS = ("CO2", "H2O", "O2", "N2", "H2", "CH4", "NH3", "H2O2", "H2SO4", "HNO3", "H2CO3", "SO2", "NO2", "N2O", "O3", "C6H12O6", "C2H5OH", "CaCO3", "Fe2O3", "Cl2", "CO", "NaHCO3", "Na2CO3", "C2H4", "C3H8")
_FORMULA = re.compile(r"(?<![\w])(" + "|".join(sorted(map(re.escape, FORMULAS), key=len, reverse=True)) + r")(?![\w])")
_UNIT_POWER = re.compile(r"(?<![\w])(mm|cm|km|dm|m|ft|in|mi)([23])(?![\w\d])")
_MC2 = re.compile(r"(?<![\w])(mc)2(?![\w\d])")
# markup: ^{2} _{2} and the single-token forms ^2 _2 (only after a letter, digit or bracket, and only digits/sign: never "snake_case")
_BRACED = re.compile(r"([\^_])\{([^{}]*)\}")
_BARE = re.compile(r"(?<=[A-Za-z0-9)\]])([\^_])(-?[0-9]{1,3}|[+-])(?![A-Za-z0-9])")
_DOLLAR = re.compile(r"\$([^$\n]{0,80})\$")
_PAREN_MATH = re.compile(r"\\\(([^\n]{0,80}?)\\\)")
_TEXTCMD = re.compile(r"\\(?:text|mathrm|mathbf|mathit|textrm)\{([^{}]*)\}")
_FORMULA_DIGITS = re.compile(r"([A-Za-z)])([0-9]+)")


def _quick(s: str) -> bool:
    return any(c in s for c in "_^$\\") or any(c in s for c in SUB.values()) or any(c in s for c in "²³¹⁰⁴⁵⁶⁷⁸⁹⁺⁻ⁿ")


def _unwrap_math(s: str) -> str:
    """`$CO_2$`, `\\(m^2\\)`, `\\text{CO}_2` -> `CO_2`, `m^2`, `CO_2` (the dollar signs and commands are never shown)."""
    s = _DOLLAR.sub(lambda m: m.group(1), s)
    s = _PAREN_MATH.sub(lambda m: m.group(1), s)
    s = _TEXTCMD.sub(lambda m: m.group(1), s)
    return s.replace("\\,", " ").replace("\\ ", " ")


def _braces(s: str) -> str:
    """`_2`, `^2` -> `_{2}`, `^{2}`."""
    return _BARE.sub(lambda m: f"{m.group(1)}{{{m.group(2)}}}", s)


def _formula_markup(word: str) -> str:
    return _FORMULA_DIGITS.sub(lambda m: f"{m.group(1)}_{{{m.group(2)}}}", word)


def to_markup(text: str) -> str:
    """Any form of a formula -> the hand's markup (`CO_{2}`, `H_{2}O`, `m^{2}`, `E=mc^{2}`). A string without any is returned as it is."""
    s = str(text or "")
    plain_hit = bool(_FORMULA.search(s) or _UNIT_POWER.search(s) or _MC2.search(s))
    if not plain_hit and not _quick(s):
        return s
    s = _unwrap_math(s)
    s = _UNSUB_RUN.sub(lambda m: "_{" + "".join(_UNSUB[c] for c in m.group(0)) + "}", s)
    s = _UNSUP_RUN.sub(lambda m: "^{" + "".join(_UNSUP[c] for c in m.group(0)) + "}", s)
    s = _braces(s)
    s = _FORMULA.sub(lambda m: _formula_markup(m.group(1)), s)
    s = _UNIT_POWER.sub(lambda m: f"{m.group(1)}^{{{m.group(2)}}}", s)
    s = _MC2.sub(lambda m: m.group(1) + "^{2}", s)
    return s


def _script(run: str, table) -> str:
    return "".join(table.get(c, "") if c in table else "\0" for c in run)


def to_plain(text: str) -> str:
    """Any form -> text for a Unicode font (Inter): `CO_{2}` -> `CO₂`, `m^{2}` -> `m²`. A run with a character that has no sub or superscript form is written plain after the letters
    (`x^{a/b}` -> `xa/b`). No braces, carets, dollar signs or backslash commands survive."""
    s = to_markup(text)
    if not _quick(s):
        return s
    s = _braces(s)

    def rep(table):
        def f(m):
            run = m.group(2)
            out = _script(run, table)
            return run if "\0" in out else out
        return f

    s = _BRACED.sub(lambda m: rep(SUB if m.group(1) == "_" else SUP)(m), s)
    return s.replace("{", "").replace("}", "") if "_{" in s or "^{" in s else s
