"""The Director's plan: LLM output is untrusted input. Everything is whitelisted, clamped and
normalised here before it can reach the renderer, S3 paths or the database."""
import hashlib
import json
import math
import re
import uuid
from typing import Any, Dict, List, Optional, Tuple

from .scenes import ELEMENTS, SCENE_TYPES
from .scenes.style_kit import sanitize_style_props
from .card_style import confident_glyph
from .scenes.diagram_fit import EDGE_LABEL_MAX, NODE_LABEL_MAX, clamp_words
from .theme import THEMES
from common import ai_knobs as _ai_knobs
from . import degrade as _degrade   # slice 6 of docs/AI_FLOW_REDESIGN.md: the degrade ladder (knob `degrade_ladder_on`; off: never called)
from common.delivery import note as _note   # slice 1 of docs/AI_FLOW_REDESIGN.md: a warning is the same sentence as before and also carries a typed code
from . import library as library_mod
from . import pronounce
from . import numfmt
from . import vector_policy
from . import whiteboard_policy
from . import presenter_policy
from . import voices as voice_mod
from .audio import PLANNER_SFX
from .netsafe import quality_fixes
from .usermedia import PHOTO_ID_RE

MAX_BEATS = 90
MIN_BEAT_WORDS, MAX_BEAT_WORDS = 6, 70
MAX_MONTAGE_NARRATION_WORDS = 45   # a montage (2-4 clips in sequence inside one beat) covers about 18 s of narration, each clip about 4-6 s
MAX_MONTAGE_CLIPS, WORDS_PER_MONTAGE_CLIP = 4, 6   # at most 4 clips, and at least about 6 spoken words (2.5 s) behind each
MAX_CLIP_NARRATION_WORDS = 36   # about 15 s spoken: stock footage of that length is rare (and is never looped); longer narration gets a photograph
# A silent beat has no narration: it holds a picture for a few seconds while the music carries it (the breath between two spoken ideas).
SILENT_SCENES = ("image", "gallery", "clip", "title", "quote", "stat")
MIN_HOLD_S, MAX_HOLD_S, DEFAULT_HOLD_S = 2.5, 8.0, 4.0
MAX_WORD_CHARS = 24









DEFAULT_MAX_IMAGES_PER_MINUTE = 10.0
MAX_IMAGES_PER_MINUTE = 10.0


def image_rate(per_minute: Optional[float]) -> float:
    """Stock photographs per minute the video may use. A request that asks for the standard rate (or none) gets `stock_images_per_minute` (R359 knob, 10 to 16) when it is on; a request that asked
    for fewer, or for none, keeps its own number. Off: exactly min(MAX_IMAGES_PER_MINUTE, per_minute) as before."""
    from common import ai_knobs

    top = ai_knobs.stock_images_per_minute(MAX_IMAGES_PER_MINUTE)
    if per_minute is None:
        return top if top > DEFAULT_MAX_IMAGES_PER_MINUTE else DEFAULT_MAX_IMAGES_PER_MINUTE
    v = max(0.0, float(per_minute))
    return top if (v >= DEFAULT_MAX_IMAGES_PER_MINUTE and top > DEFAULT_MAX_IMAGES_PER_MINUTE) else min(MAX_IMAGES_PER_MINUTE, v)


def image_budget(minutes: float, per_minute: float) -> int:
    """The most stock photographs a video of this length may carry (user photos never count)."""
    budget = max(0, int(float(per_minute) * float(minutes) + 1e-9))
    if 0 < float(minutes) < 1 and float(per_minute) >= 1:
        # A short video is cut fast: a photo every 1.5 s or so, never more than a full minute's allowance. Without this a 15 s video got 2 photos even when the person
        # asked for "many many photos", and the rest of its scenes became text cards (owner, 2026-11-25).
        budget = max(budget, min(int(float(per_minute)), math.ceil(float(minutes) * 60 / 1.5)))
    return budget




MUSIC_CHOICE_RULE = ("  How to choose: first decide the video's dominant feeling and purpose (inform calmly, excite, warn, amuse, reflect, inspire, reassure), then pick the recording whose "
                     "description names that feeling and kind of topic. The topic's words alone mislead: a news item about a tragedy wants a solemn bed, not an upbeat newsroom one; a coding "
                     "tutorial wants steady and unobtrusive, not dramatic. Match energy to the pace of the script (calm explanation 1-2, everyday topics 3, announcements, sport or launches 4-5). "
                     "Vary your choices from video to video. A track shorter than the video loops smoothly. Change track at most twice, only at a real shift of mood or chapter, never within "
                     "the first 12 seconds; a pause (a silent beat) is a good place for a change.")


def music_rules(tracks: Optional[List[Dict[str, Any]]] = None) -> str:
    sfx = ("- Sound effects are optional and sparse (at most one beat in three): a beat may carry \"sfx\": one of "
           + ", ".join(f"{k} ({v})" for k, v in PLANNER_SFX.items()) + ", or \"none\" to keep that beat's transition silent. Leave it out on most beats. Never use bells, dings, chimes or musical sounds: the music carries the feeling.")
    if not tracks:   # no library, no music: there is no synthesised fallback
        return sfx
    return ("- Music: add a \"music\" object to the plan: {\"track\": \"<id>\", \"changes\": optional [{\"beat\": <1-based beat number>, \"track\": \"<id>\"}]}. "
            "Choose from this curated library of recordings (id, length, energy 1-5, tempo, then what to expect):\n" + library_mod.prompt_list(tracks) + "\n"
            + MUSIC_CHOICE_RULE + "\n" + sfx)


MAX_MUSIC_SEGMENTS = 3   # the first track plus at most two changes















_PLATFORM_NAMES = {"youtube": "YouTube", "shorts": "Shorts", "tiktok": "TikTok", "reels": "Reels", "instagram_feed": "the Instagram feed", "linkedin": "LinkedIn", "x": "X"}
_BRIEF_KEYS = ("audience", "tone", "focus", "notes")




def platform_hint(platform: Optional[str]) -> str:
    """The platform's recommended length and style in one compact line (the chosen length always wins over the recommendation)."""
    from .format_options import PLATFORMS, PLATFORM_STYLE
    p = next((x for x in PLATFORMS if x["id"] == platform), None)
    if not p or platform == "other":
        return ""
    rec = float(p.get("recommended_minutes") or 0)
    rec_txt = f"{int(round(rec * 60))} seconds" if rec < 1 else (f"{rec:g} minute" + ("s" if rec != 1 else ""))
    return f" Platform default about {rec_txt} (the length asked for wins); style: {PLATFORM_STYLE.get(platform, '')}."




def photo_slots(photos: Optional[List[Dict[str, Any]]], story: Optional[Dict[str, Any]] = None) -> int:
    """How many beats the photos call for: one per moment of the story, else one per photo."""
    if story and story.get("chapters"):
        from . import curate
        return len(curate.moments(story))
    return len(photos or [])






SPOKEN_WORDS_PER_S = 2.4      # measured on real videos (326 words took 136 s of speech)
BEAT_OVERHEAD_S = 0.95        # lead-in and tail of every spoken beat
MIN_LENGTH_SHARE = 0.93       # a script under this share of the words the length needs is sent back, then accepted (the timeline makes up the rest, never shorter than asked)


BEAT_S_VISUAL = 7.0           # R430 (knob `sourcing_v2_on`, a video of no uploaded photos, a minute or more): one beat, one new picture or scene, per about 7 seconds. The owner's Silk Road video had 6 beats in 63 s and 2 picture scenes.
BEAT_S = 10.0                 # one beat (one scene) per about 10 seconds from a minute up: it was 14, and a new picture only every 13 to 15 s was the main brake on visual change (docs/QUALITY_REVIEW.md backlog 1)
PHOTO_BEAT_S = 14.0           # videos of the person's own photos: unchanged
SHORT_FORM_MINUTES = 1.0      # under a minute (15, 30, 45 s) the video is "short-form": its own beat and word budgets, framing and repair thresholds (docs/SHORT_VIDEOS.md)
SHORT_BEAT_S = 10.0           # one beat per about 10 seconds in short-form (2 beats at 15 s, 3 at 30 s, 4 at 45 s)
SHORT_WORDS_CALIBRATION = 0.94   # measured on QA (docs/SHORT_VIDEOS.md): the writer lands 8 to 10 percent over any stated word count in 15 to 45 s, so the count asked for is a little lower
# R500 follow-up (knob `short_budget_up_on`, docs/END_HOLD_AND_PICTURE_LABELS_2026-12-04.md "R500 (1), measured rate"): the short-form English/Spanish budget counted at the MEASURED
# speaking rate of short explainers, sized so the speech fills about 0.80 of the asked length. The flat x1.15 of the first try failed its QA check (deploy log 04c: speech share 0.70 /
# 0.77 / 0.70) because the voices say 3.0 to 3.2 words a second in a short explainer, where the budget counted 2.4 x 0.94 x 1.15 = 2.6.
# Measured (QA, plain speech, words / seconds of the beats' media): Amy 3.03 (V5 cats 64/21.13), 2.80 (V6 bees 97/34.70), 3.10 (V1 90/28.99), 3.06 (V3 69 words, 22.53 s before the x1.15
# stretch), 2.83 (round 3 video E 56/19.76): median 3.03, mean 2.96; Sergio 3.19 (V7 67/21.01), Carlos 3.02 (engine/length.EXTEND_FAST). The 174-video median 2.63 (length.WORDS_PER_S) is of
# long videos: longer sentences, more pauses.
SHORT_WORDS_PER_S: Dict[str, float] = {"en": 3.15, "es": 3.2}   # English: 3.15 since the round 5 QA re-check (deploy log 04d: the cats video, 72 words at Amy's 3.21 a second, filled 0.747 against the 0.75 floor; it was 3.0, Amy's round 4 median 3.03 rounded down; Ruth is fitted 2 % faster by characters); Spanish: Sergio (Spain's default) 3.19; Carlos 3.02 and Lupe (the Latin American default, about 8 % slower by her character fit) get a slightly fuller script, which the cap below keeps uncut
SHORT_SPEECH_SHARE = 0.80     # the speech the budget asks for, as a share of the asked length; the writer lands at 0.94 to 0.97 of its count (64/66, 97/103 on QA), so the speech fills about 0.76 to 0.80
SHORT_ESTIMATE_MARGIN = 1.05  # the character estimate of `length.fit_script` runs up to 5 % over Amy's measured speech (measured / estimated 0.949 to 0.993 on V1, V3, V5, V6): the cap leaves it that room
SHORT_BUDGET_UP_LANGS = tuple(SHORT_WORDS_PER_S)
SHORT_END_S = 1.4             # the final fade (timeline.END_HOLD) is not narration; in a long video it is lost in the rounding, in 15 seconds it is a tenth of the video


def is_short(target_minutes: float) -> bool:
    return float(target_minutes) < SHORT_FORM_MINUTES - 1e-9


def expected_beats(target_minutes: float, n_photos: int = 0) -> int:
    if is_short(target_minutes):
        return max(2, round(target_minutes * 60 / SHORT_BEAT_S), n_photos)
    # a video of the person's photos keeps the calmer rhythm (the pictures set the pace; fewer photos than beats would only add cards between them)
    return max(4, round(target_minutes * 60 / (PHOTO_BEAT_S if n_photos else (BEAT_S_VISUAL if _ai_knobs.on("sourcing_v2_on") else BEAT_S))), n_photos)


PHOTO_FRAME_S = 6.0           # a video of the person's photos opens and ends on music alone (director.PHOTO_INTRO_S + PHOTO_OUTRO_S): that time is not narration
SHORT_PHOTO_FRAME_S = 2.5     # under a minute the opening and the ending are 1.0 s and 1.5 s (director.SHORT_PHOTO_INTRO_S + SHORT_PHOTO_OUTRO_S)


def photo_frame_s(target_minutes: float) -> float:
    return SHORT_PHOTO_FRAME_S if is_short(target_minutes) else PHOTO_FRAME_S


def words_per_s(language: str = "en") -> float:
    """The words a second the budget counts on, in this language. English and Spanish: SPOKEN_WORDS_PER_S, as always. The other languages say more or
    fewer WORDS in the same time (French 3.41 a second, Finnish 1.95, measured: engine/length.WORDS_PER_S), so the same budget in words gave a French video
    whose narration ended 10 s early and would give a Finnish one that has to be cut: their budget is the English one in the proportion of the real rates."""
    from . import length

    lang = str(language or "en").lower()[:2]
    real = length.WORDS_PER_S.get(lang)
    base = SPOKEN_WORDS_PER_S if lang in ("en", "es") or not real else SPOKEN_WORDS_PER_S * real / length.WORDS_PER_S["en"]
    tempo, voiceless = length.run_settings()   # slice 8 (docs/NARRATION_PACE.md): a faster pace says more words in the same time; no narration keeps the narrated budget (the reading time)
    return base if voiceless or tempo == 1.0 else base * tempo


def expected_words(target_minutes: float, n_photos: int = 0, language: str = "en", silent_s: float = 0.0, silent_beats: int = 0) -> int:
    """The narration words that make a video `target_minutes` long: the speaking time left after every beat's lead-in and tail, at the measured speaking rate
    (of the language: `words_per_s`). R256: `silent_s` is the time the person's own sound plays ALONE (a clip or moment with speech plays whole, nobody talks over it) in `silent_beats` beats: that time is not
    narration and those beats have no lead-in or tail. With 0 and 0 (a photos-only video, every video before R256) the number is exactly what it was.
    R500 (knob `short_budget_up_on`): a short-form English or Spanish video with no uploaded photos is counted by `measured_short_words` instead."""
    short = is_short(target_minutes)
    if short and short_budget_up(language, n_photos):
        return measured_short_words(target_minutes, language, silent_s, silent_beats)
    narrated = max(1, expected_beats(target_minutes, n_photos) - max(0, int(silent_beats)))
    left = target_minutes * 60 - (photo_frame_s(target_minutes) if n_photos else (SHORT_END_S if short else 0.0)) - max(0.0, float(silent_s)) - narrated * BEAT_OVERHEAD_S
    return max(20 if short else 60, int(left * words_per_s(language) * (SHORT_WORDS_CALIBRATION if short else 1.0)))


def short_budget_up(language: str = "en", n_photos: int = 0) -> bool:
    """R500: True when the short-form budget of this video is counted at the measured rate (`measured_short_words`): the knob `short_budget_up_on` is on, the language is English or Spanish
    and the video has no uploaded photos. False: the budget of before, byte for byte. Photo videos are paced by their photos and the other languages are lengthened by `length.extend_script`."""
    return bool(_ai_knobs.on("short_budget_up_on") and not n_photos and str(language or "en").lower()[:2] in SHORT_BUDGET_UP_LANGS)


def short_speech_seconds(target_minutes: float, silent_s: float = 0.0, silent_beats: int = 0) -> float:
    """R500: the seconds of speech the measured short-form budget asks for: SHORT_SPEECH_SHARE of the asked length, never more than what fits under `length.CUT_ABOVE` when the writer uses ONE
    MORE beat than asked (each with its lead-in and tail) and the closing fade, with the estimate's own margin (SHORT_ESTIMATE_MARGIN), so a script written to the budget is never cut by
    `length.fit_script`. 15 s: 10.7 s (the cap: the pauses of three beats and the fade are a third of the video), 30 s: 24.0 s, 45 s: 36.0 s."""
    from . import length

    secs = float(target_minutes) * 60
    narrated = max(1, expected_beats(target_minutes) - max(0, int(silent_beats)))
    cap = (secs * length.CUT_ABOVE - max(0.0, float(silent_s)) - (narrated + 1) * BEAT_OVERHEAD_S - SHORT_END_S) / SHORT_ESTIMATE_MARGIN
    return max(0.0, min(secs * SHORT_SPEECH_SHARE - max(0.0, float(silent_s)), cap))


def short_words_per_s(language: str = "en") -> float:
    """R500: the measured words a second of a short explainer in this language (SHORT_WORDS_PER_S), times the run's pace (slice 8: a faster voice says more words in the same seconds, a slower one
    fewer; a video with no narration keeps the narrated count, its captions are timed to the reading)."""
    from . import length

    base = SHORT_WORDS_PER_S.get(str(language or "en").lower()[:2], SHORT_WORDS_PER_S["en"])
    tempo, voiceless = length.run_settings()
    return base if voiceless or tempo == 1.0 else base * tempo


def measured_short_words(target_minutes: float, language: str = "en", silent_s: float = 0.0, silent_beats: int = 0) -> int:
    """R500: the short-form budget at the measured rate: `short_speech_seconds` x `short_words_per_s`. English at normal pace (en 3.15): 15 s 33 words, 30 s 75, 45 s 113 (it was 26 / 58 / 89,
    30 / 66 / 103 with the flat x1.15, 32 / 72 / 108 at en 3.0); Spanish 34 / 76 / 115. Faster (x1.15): 30 s 86 words in English, 88 in Spanish; Slower (/1.15): 65 / 66."""
    return max(20, int(short_speech_seconds(target_minutes, silent_s, silent_beats) * short_words_per_s(language)))


MOMENT_WORDS = 12              # R256: the fewest words a narrated moment is given when the story is sized (the photo-beat rule asks for 12 to 20 words; the writer's own floor is MIN_BEAT_WORDS)


def moment_capacity(target_minutes: float, language: str = "en", silent_s: float = 0.0, has_photos: bool = True) -> int:
    """R256: how many NARRATED moments a video of this length can hold with at least MOMENT_WORDS words each, from the same arithmetic as `expected_words` (the frame, the lead-in and tail of every spoken
    beat, the measured speaking rate): n x (MOMENT_WORDS / rate + BEAT_OVERHEAD_S) <= the speaking time. 1 minute: 9, 2 minutes: 19, 3 minutes: 29, 5 minutes: 49 (English, no own sound). At least 3.
    The 17 moments in a minute that left 3.5 s each and 90 words (R255) were above it by eight."""
    short = is_short(target_minutes)
    cal = SHORT_WORDS_CALIBRATION if short else 1.0
    rate = words_per_s(language) * cal
    speaking = target_minutes * 60 - (photo_frame_s(target_minutes) if has_photos else (SHORT_END_S if short else 0.0)) - max(0.0, float(silent_s))
    return max(3, int(speaking * rate / (MOMENT_WORDS + BEAT_OVERHEAD_S * rate)))


def spoken_words(beats: List[Dict[str, Any]]) -> int:
    """The words of the spoken beats; a Korean or Japanese script in word-equivalents (engine/cjk_text: characters spoken in the time of one English word), every other exactly `split()`."""
    from . import cjk_text
    return sum(cjk_text.count_words(b.get("narration", "")) for b in beats if not b.get("silent"))


def _cjk_count(words: float, language: str) -> str:
    """A word-equivalent count of a Korean or Japanese script as the characters the writer counts."""
    from . import cjk_text
    return f"{cjk_text.to_chars(words, language)} characters"


def cjk_wording(text: str, language: str) -> str:
    """A repair message of the writer with every count of words said in characters, for a Korean or Japanese script ("narration has 20 words; a narrated beat has 6 to 70
    words" -> "... 59 characters; ... 18 to 208 characters"). Any other language: the text unchanged."""
    if language not in ("ko", "ja"):
        return text
    c = lambda m: str(int(round(int(m) * _cjk_ratio(language))))   # noqa: E731
    text = re.sub(r"\b(\d+) to (\d+) words\b", lambda m: f"{c(m.group(1))} to {c(m.group(2))} characters", text)
    text = re.sub(r"\b(\d+) words\b", lambda m: f"{c(m.group(1))} characters", text)
    return re.sub(r"\babout (\d+) (with|asked)\b", lambda m: f"about {c(m.group(1))} characters {m.group(2)}", text)


def _cjk_ratio(language: str) -> float:
    from . import cjk_text
    return cjk_text.chars_per_word(language)


CJK_UNIT_NOTE = "count characters: every Hangul syllable, kana and kanji is one, spaces and punctuation are not counted"


def length_problem(plan: Dict[str, Any], target_minutes: float, n_photos: int = 0, language: str = "en", silent_s: float = 0.0, silent_beats: int = 0) -> Optional[str]:
    """A message when the script is too short for the length that was asked for (and paid for); None when it is fine or the video is short anyway."""
    target = expected_words(target_minutes, n_photos, language, silent_s, silent_beats)
    short = is_short(target_minutes)
    if target < 250 and not short:  # about a minute and a half or less: the plan lands close enough, and short test plans are common
        return None
    have = spoken_words(plan.get("beats") or [])
    if have >= (SHORT_LOW_SHARE if short else MIN_LENGTH_SHARE) * target:
        return None
    lang = str(language or "en").lower()[:2]
    if lang in ("ko", "ja"):   # knob `narration_cjk_on`: the same rule, told in characters (CJK_UNIT_NOTE)
        c = lambda n: _cjk_count(n, lang)   # noqa: E731
        return (f"the narration totals {c(have)} but a {length_label(target_minutes)} video needs about {c(target)} ({CJK_UNIT_NOTE}). "
                f"Lengthen the beats (about {c(target // expected_beats(target_minutes, n_photos))} each) with new, concrete material until the total is about {c(target)}; keep what already works")
    if short:
        return (f"the narration totals {have} words but a {length_label(target_minutes)} video needs about {target} words (between {int(target * SHORT_ASK_LOW)} and {int(target * SHORT_ASK_HIGH)}) in {beats_phrase(expected_beats(target_minutes, n_photos), True)}. "
                f"Add the missing {target - have} words by making the beats a little fuller with concrete material, not by adding filler or a recap; keep the hook and what already works")
    return (f"the narration totals {have} words but a {target_minutes:g}-minute video needs about {target} words in at least {expected_beats(target_minutes, n_photos)} beats. "
            f"Lengthen the beats (about {target // expected_beats(target_minutes, n_photos)} words each) and add beats with new, concrete material until the total is about {target} words; keep what already works")


MAX_LENGTH_SHARE = 1.12       # QUALITY_FIXES: a script over this share of the words the length needs is sent back once, to be trimmed (the audit: short videos ran 1.18 to 1.23x)
SHORT_LOW_SHARE, SHORT_HIGH_SHARE = 0.88, 1.08   # (the writer lands about 8 percent over a stated range, so short-form asks for 0.90 to 1.00 and accepts up to 1.08)
SHORT_ASK_LOW, SHORT_ASK_HIGH = 0.90, 1.00   # short-form repair thresholds (a few words are a big share): a script outside them is sent back once
TARGET_HIGH, TARGET_LOW = 1.05, 0.92   # the range the writer is asked for (it was 0.9 to 1.1, and the writer lands at the top of any range)


def length_phrase(target_minutes: float) -> str:
    return f"{int(round(target_minutes * 60))} seconds" if is_short(target_minutes) else f"{target_minutes:g} minute(s)"


def length_label(target_minutes: float) -> str:
    """'30-second' under a minute, '2-minute' otherwise."""
    return f"{int(round(target_minutes * 60))}-second" if is_short(target_minutes) else f"{target_minutes:g}-minute"


def beats_phrase(beats: int, short: bool = False) -> str:
    """"at least N beats" let the writer add beats until the script ran 20 percent long; with QUALITY_FIXES the count is a range (N to N+1 in short-form: each beat is a big share of the video)."""
    if short:
        return f"{beats} to {beats + 1} beats"
    return f"{beats} to {beats + 2} beats" if quality_fixes() else f"at least {beats} beats"


def long_problem(plan: Dict[str, Any], target_minutes: float, n_photos: int = 0, language: str = "en", silent_s: float = 0.0, silent_beats: int = 0) -> Optional[str]:
    """A message when the script would make a longer video than the one asked for (QUALITY_FIXES only); None otherwise. Photo videos are paced by their photos."""
    if not quality_fixes() or (n_photos and not is_short(target_minutes)):
        return None
    target = expected_words(target_minutes, n_photos, language, silent_s, silent_beats)
    have = spoken_words(plan.get("beats") or [])
    if have <= (SHORT_HIGH_SHARE if is_short(target_minutes) else MAX_LENGTH_SHARE) * target:
        return None
    n = max(1, len(plan.get("beats") or []))
    beats = expected_beats(target_minutes, n_photos)
    lang = str(language or "en").lower()[:2]
    if lang in ("ko", "ja"):   # knob `narration_cjk_on`: the same rule, told in characters
        c = lambda x: _cjk_count(x, lang)   # noqa: E731
        return (f"the narration totals {c(have)} in {n} beats but a {length_label(target_minutes)} video needs about {c(target)} ({CJK_UNIT_NOTE}). Cut about {c(have - target)}: "
                f"{beats} to {beats + 1 if is_short(target_minutes) else beats + 2} beats of about {c(max(6, target // max(beats, 1)))} each, one idea, shorter sentences; keep the hook and the last line")
    if is_short(target_minutes):
        return (f"the narration totals {have} words in {n} beats but a {length_label(target_minutes)} video needs about {target} (between {int(target * SHORT_ASK_LOW)} and {int(target * SHORT_ASK_HIGH)}). Cut about {have - target} words: "
                f"{beats_phrase(beats, True)} of about {max(6, target // max(beats, 1))} words each (you averaged {have // n}; count the words of every beat), one idea, no preamble and no recap; keep the hook and the last line")
    return (f"the narration totals {have} words in {n} beats but a {target_minutes:g}-minute video needs about {target} (at most {int(target * TARGET_HIGH)}). Cut about {have - target} words: "
            f"write {beats} to {beats + 2} beats of at most {max(10, int(target * 1.05 / max(beats, 1) * 1.15))} words each (you averaged {have // n}), shorter sentences, drop the least important details; "
            f"keep the hook, the key points and the ending, and do not go under {int(target * TARGET_LOW)} words")




# ----------------------------------------------------------------------------- parsing
def parse_plan_json(text: str) -> Dict[str, Any]:
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S).strip()
    try:
        data = json.loads(t)
    except json.JSONDecodeError:
        # the model sometimes adds a remark or a second object after the plan: take the first complete JSON object that is a plan, ignore the rest
        data, dec, i = None, json.JSONDecoder(), t.find("{")
        for _ in range(6):
            if i < 0:
                break
            try:
                cand, _end = dec.raw_decode(t[i:])
                if isinstance(cand, dict) and ("beats" in cand or "legit" in cand or "sections" in cand):
                    data = cand
                    break
            except json.JSONDecodeError:
                pass
            i = t.find("{", i + 1)
        if data is None:
            raise ValueError("no JSON object in model output")
    if not isinstance(data, dict):
        raise ValueError("plan is not a JSON object")
    return data


# ----------------------------------------------------------------------------- ids / hashes
_ID_RE = re.compile(r"^[0-9a-f]{8}$")


def new_beat_id(existing: Any = None, taken: Optional[set] = None) -> str:
    """Stable 8-hex beat id. Used in S3 keys, so only this exact shape is ever accepted from outside."""
    if isinstance(existing, str) and _ID_RE.match(existing) and not (taken and existing in taken):
        return existing
    while True:
        cand = uuid.uuid4().hex[:8]
        if not (taken and cand in taken):
            return cand


def tts_hash(plan: Dict[str, Any], beat: Dict[str, Any]) -> str:
    """Content address of a beat's narration audio: same text+voice => same wav, never re-synthesised."""
    if beat.get("silent"):  # nothing is synthesised: the "audio" is just how long the picture is held
        return hashlib.sha1(json.dumps(["silent", beat.get("hold", DEFAULT_HOLD_S)]).encode("utf-8")).hexdigest()[:16]
    if plan.get("narration") == "none":   # slice 8: no narration: nothing is synthesised; the scene shows its words for their reading time
        return hashlib.sha1(json.dumps(["voiceless", beat.get("narration", ""), plan.get("language", "en")], ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
    cfg = plan.get("tts", {})
    parts = [cfg.get("provider", ""), voice_mod.beat_voice(plan, beat), cfg.get("style", ""), pronounce.spoken(plan, beat) if plan.get("say") else beat["narration"]]   # R297: the text the voice is GIVEN (a foreign name written as the video's language says it); a plan without `say` hashes exactly as before
    if cfg.get("engine"):  # a different engine sounds different; plans made before engines were recorded keep their old hashes
        parts += [cfg["engine"], cfg.get("region", "")]
    if cfg.get("rate"):    # full-band audio is another sound: plans made before the sample rate was recorded keep their hashes (and their 16 kHz audio)
        parts.append(int(cfg["rate"]))
    eng_of = (cfg.get("engines") or {}).get(parts[1]) if isinstance(cfg.get("engines"), dict) else None
    if eng_of:   # 4 Dec 2026: a voice that speaks with another engine than the plan's (long-form, Japanese neural): another sound; a plan without `engines` hashes exactly as before
        parts.append(eng_of)
    if voice_mod.beat_rate(plan, beat):   # a voice two characters share is said at its own speaking rate (R297): another sound; every other plan keeps its hash
        parts.append(voice_mod.beat_rate(plan, beat))
    tempo = (plan.get("pace_choice") or {}).get("tempo") if isinstance(plan.get("pace_choice"), dict) else None
    if tempo:   # slice 8 (docs/NARRATION_PACE.md): the stretched speech is another sound; every other plan keeps its hash
        parts.append(["tempo", float(tempo)])
    raw = json.dumps(parts, ensure_ascii=False)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def clip_queries(props: Dict[str, Any]) -> List[str]:
    """The queries of a clip scene: `clip_queries` (a montage: 2-4 clips in sequence across one beat) or the single `clip_query`."""
    qs = [q for q in (props.get("clip_queries") or []) if isinstance(q, str) and q.strip()]
    return qs if len(qs) >= 2 else [str(props.get("clip_query") or (qs[0] if qs else ""))]


def clip_signature(props: Dict[str, Any]) -> str:
    return "|".join(clip_queries(props))


def needs_media(plan: Dict[str, Any], beat: Dict[str, Any]) -> bool:
    """True when the beat's audio/photo must be (re)made: new beat, edited text/voice, new image query or picked photo."""
    m = beat.get("media") or {}
    if m.get("tts_hash") != tts_hash(plan, beat) or (not m.get("audio_key") and not beat.get("silent") and not m.get("voiceless")) or not m.get("duration"):
        return True
    if beat["scene"]["type"] == "gallery":
        if m.get("query") != "|".join(beat["scene"]["props"]["image_queries"]) or m.get("photos") != beat["scene"]["props"].get("photos") or (not m.get("gallery") and not m.get("no_photo")):
            return True
    if beat["scene"]["type"] == "clip":
        if m.get("query") != clip_signature(beat["scene"]["props"]) or (not m.get("clip_asset") and not m.get("asset") and not m.get("no_photo")):
            return True
    if beat["scene"]["type"] == "image":
        if m.get("query") != beat["scene"]["props"].get("image_query") or m.get("pick") != beat.get("pick") or m.get("photo") != beat["scene"]["props"].get("photo"):
            return True
        if not m.get("asset") and not m.get("no_photo"):
            return True
    return False


# ----------------------------------------------------------------------------- sanitising
def _s(v: Any, n: int) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()[:n]


def _list(v: Any, lo: int, hi: int) -> List[Any]:
    if not isinstance(v, list):
        raise ValueError("expected a list")
    v = v[:hi]
    if len(v) < lo:
        raise ValueError(f"expected at least {lo} items")
    return v


DIAGRAM_MAX_NODES = 8


def _clean_id(v: Any) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "", str(v))[:12]


def _diagram_nodes_kept(p: Dict[str, Any]) -> List[Any]:
    """R528 (docs/DIAGRAMS_SMALL_FIXES_R528.md): the raw nodes the sanitizer keeps, at most 8, in the writer's order. A star written spokes first puts its hub after the 8th node; cutting
    at 8 dropped the hub and left 8 unrelated names (docs/DIAGRAMS_REVIEW_R522.md). Now the node with the most connections (3 or more) is kept in place of the last spoke when it falls beyond
    the cut. Nothing changes for a diagram of 8 nodes or fewer."""
    raw = p.get("nodes")
    kept = _list(raw, 2, DIAGRAM_MAX_NODES)
    if len(raw) <= DIAGRAM_MAX_NODES:
        return kept
    deg: Dict[str, int] = {}
    for e in p.get("edges") or []:
        if isinstance(e, (list, tuple)) and len(e) >= 2:
            a, b = _clean_id(e[0]), _clean_id(e[1])
            if a and b and a != b:
                deg[a] = deg.get(a, 0) + 1
                deg[b] = deg.get(b, 0) + 1
    ids = [_clean_id(n.get("id", "")) if isinstance(n, dict) else "" for n in raw]
    best = max(range(len(raw)), key=lambda i: (deg.get(ids[i], 0), -i))
    if deg.get(ids[best], 0) < 3 or best < DIAGRAM_MAX_NODES or ids[best] in ids[:DIAGRAM_MAX_NODES]:
        return kept
    return kept[:DIAGRAM_MAX_NODES - 1] + [raw[best]]


def _num(v: Any) -> float:
    if isinstance(v, bool):
        raise ValueError("not a number")
    x = numfmt.parse_float(v)   # locale-aware: '3,3' is 3.3 in a Spanish video (it was 33)
    if x != x or x in (float("inf"), float("-inf")):
        raise ValueError("not finite")
    return x


def _is_own_clip_id(value: Any) -> bool:
    from common import vidup   # the one definition of an own clip's id: V1 ... V999 (common/vidup.CLIP_ID_RE)
    return vidup.is_clip_id(value)


def sanitize_props(stype: str, p: Dict[str, Any]) -> Dict[str, Any]:
    if stype == "title":
        out = {"title": _s(p.get("title"), 70), "subtitle": _s(p.get("subtitle"), 110)}
        if not out["title"]:
            raise ValueError("title is empty")
        return out
    if stype == "bullets":
        items = [clamp_words(i, 80) for i in _list(p.get("items"), 2, 5) if _s(i, 80)]   # R235: cut at a word, never in the middle of one
        if len(items) < 2:
            raise ValueError("bullets need 2+ items")
        out = {"heading": _s(p.get("heading"), 50), "items": items}
        return sanitize_style_props("bullets", p, out, len(items))
    if stype == "diagram":
        nodes, seen = [], set()
        for n in _diagram_nodes_kept(p):
            nid = re.sub(r"[^A-Za-z0-9_]", "", str(n.get("id", "")))[:12]
            if not nid or nid in seen:
                continue
            seen.add(nid)
            node = {"id": nid, "label": clamp_words(n.get("label") or nid, NODE_LABEL_MAX)}   # R235: words are never cut (it was 26 characters, mid-word); the renderer fits the box to the words
            ic = confident_glyph(n.get("icon"), node["label"]) if isinstance(n.get("icon"), str) else ""   # R528: only a sure icon (its name or a curated synonym); 'alert' no longer becomes the rss glyph
            if ic:
                node["icon"] = ic
            nodes.append(node)
        if len(nodes) < 2:
            raise ValueError("diagram needs 2+ nodes")
        edges = []
        for e in (p.get("edges") or [])[:12]:
            if isinstance(e, (list, tuple)) and len(e) >= 2:
                a, b = re.sub(r"[^A-Za-z0-9_]", "", str(e[0]))[:12], re.sub(r"[^A-Za-z0-9_]", "", str(e[1]))[:12]
                if a in seen and b in seen and a != b:
                    edges.append([a, b] + ([clamp_words(e[2], EDGE_LABEL_MAX)] if len(e) >= 3 and clamp_words(e[2], EDGE_LABEL_MAX) else []))
        return sanitize_style_props("diagram", p, {"title": _s(p.get("title"), 50), "nodes": nodes, "edges": edges}, len(nodes))
    if stype == "chart":
        labels = [_s(x, 16) for x in _list(p.get("labels"), 2, 8)]
        values = [_num(x) for x in _list(p.get("values"), 2, 8)]
        n = min(len(labels), len(values))
        if n < 2:
            raise ValueError("chart needs 2+ points")
        kind = "line" if str(p.get("kind")) == "line" else "bar"
        out: Dict[str, Any] = {"kind": kind, "title": _s(p.get("title"), 50), "labels": labels[:n], "values": values[:n], "unit": _s(p.get("unit"), 6)}
        if isinstance(p.get("highlight"), int) and 0 <= p["highlight"] < n:
            out["highlight"] = p["highlight"]
        return out
    if stype == "timeline":
        ev = [{"date": _s(e.get("date"), 12), "label": clamp_words(e.get("label"), 80)} for e in _list(p.get("events"), 2, 6) if isinstance(e, dict)]   # R235: 55 characters cut mid-word; the card now grows to the words
        ev = [e for e in ev if e["label"]]
        if len(ev) < 2:
            raise ValueError("timeline needs 2+ events")
        return {"title": _s(p.get("title"), 50), "events": ev}
    if stype == "stat":
        out = {"value": _s(p.get("value"), 12), "label": _s(p.get("label"), 70)}
        if not out["value"]:
            raise ValueError("stat value is empty")
        return out
    if stype == "quote":
        out = {"text": _s(p.get("text"), 180), "attribution": _s(p.get("attribution"), 50)}
        if not out["text"]:
            raise ValueError("quote is empty")
        return out
    if stype == "gallery":
        own = [str(i).strip().upper() for i in (p.get("photos") if isinstance(p.get("photos"), list) else [])]
        own = [i for i in dict.fromkeys(own) if PHOTO_ID_RE.match(i)]
        if len(own) >= 2:   # a gallery of the user's own photos (validate_plan checks they exist and fills in the captions)
            return {"photos": own[:6], "alt": _s(p.get("alt") or "", 70), **_word_prop(p)}
        qs = p.get("image_queries")
        if not isinstance(qs, list):
            raise ValueError("image_queries must be a list")
        clean: List[str] = []
        for q in qs:
            q = _s(q, 80) if isinstance(q, str) else ""
            if q and q.lower() not in {c.lower() for c in clean}:
                clean.append(q)
        if len(clean) < 2:
            raise ValueError("a gallery needs at least 2 different image queries")
        return {"image_queries": clean[:6], "alt": _s(p.get("alt") or clean[0], 70), **_word_prop(p)}
    if stype == "clip" and _is_own_clip_id(p.get("user_clip")):   # the person's own uploaded clip (docs/VIDEO_UPLOAD_2026-11-28.md): ids are checked by ensure_video_clips. It was ^V[1-9]$: V10 and up became stock footage (R243)
        from . import own_media   # the optional effects of an own clip (a still frame, reuse at another time, backwards, repeated): docs/OWN_MEDIA_ONLY.md
        return {"user_clip": str(p["user_clip"]).strip().upper(), "fit": _s(p.get("fit"), 8).lower(), "alt": _s(p.get("alt") or "My video clip", 70), **_word_prop(p), **own_media.clip_fx(p)}
    if stype == "clip":
        many: List[str] = []   # a montage: 2-4 generic wordings of what is being talked about, in order, one clip each
        for q in (p.get("clip_queries") if isinstance(p.get("clip_queries"), list) else []):
            q = _s(q, 80)
            if q and q.lower() not in {c.lower() for c in many}:
                many.append(q)
        q = many[0] if len(many) >= 2 else (_s(p.get("clip_query"), 80) or (many[0] if many else "") or _s(p.get("alt"), 80))
        if not q:
            raise ValueError("clip_query is empty")
        return {"clip_query": q, **({"clip_queries": many[:MAX_MONTAGE_CLIPS]} if len(many) >= 2 else {}), "alt": _s(p.get("alt") or q, 70), **_word_prop(p)}
    if stype == "image":
        q = _s(p.get("image_query"), 80) or (_s(p.get("alt"), 80) if PHOTO_ID_RE.match(str(p.get("photo") or "").strip().upper()) else "")
        if not q:
            raise ValueError("image_query is empty")
        out = {"image_query": q, "alt": _s(p.get("alt") or q, 70), "ken_burns": "in", **_word_prop(p)}
        photo = str(p.get("photo") or "").strip().upper()
        if PHOTO_ID_RE.match(photo):
            out["photo"] = photo  # one of the user's own photos; validate_plan checks it exists
        return out
    if stype in ELEMENTS:   # an element module (scenes/elements/) owns its props
        return ELEMENTS[stype].sanitize(p)
    raise ValueError(f"unknown scene type {stype!r}")


# Words about the pause or the sound itself ("SILENCE" printed over a picture is the planner naming the pause, not saying anything about the subject)
META_WORDS = {"silence", "silent", "pause", "paused", "quiet", "hush", "listen", "breathe", "breathing", "breath", "music", "sound", "stillness",
              "silencio", "silencioso", "pausa", "calla", "escucha", "respira", "musica", "música", "sonido", "silence", "écoute", "respire", "musique",
              "stille", "schweigen", "stillstand", "pause", "hör", "atme", "musik", "silêncio", "ouça", "respire", "silenzio", "ascolta", "respira"}


def about_the_pause(word: str) -> bool:
    return any(t.strip(".,!?…:;\"'()-").lower() in META_WORDS for t in word.split())


def _word_prop(p: Dict[str, Any]) -> Dict[str, str]:
    """The big word shown over a picture (a silent beat's one word): short, one line, and about the subject, never about the pause."""
    w = _s(p.get("word"), 60)
    if w and about_the_pause(w):
        return {}
    return {"word": w[:MAX_WORD_CHARS].rstrip()} if w else {}


def clamp_hold(raw: Any, top: float = MAX_HOLD_S) -> float:
    try:
        return round(min(top, max(MIN_HOLD_S, float(raw))), 2)
    except (TypeError, ValueError):
        return DEFAULT_HOLD_S


def map_cap(short: bool) -> int:
    """R425: how many `map` scenes a video may have (3 as always; 5 long and 2 short-form with the knob `maps_v2_on`). See engine/place_nouns.py."""
    from . import place_nouns
    return place_nouns.map_cap(short)


SHORT_WORDS = 150   # about a minute of narration: under it a video is short-form when the caller does not say


def enforce_elements(beats: List[Dict[str, Any]], short: Optional[bool] = None) -> List[str]:
    """Heavy elements have a budget per video (`max_per_video`): the extra ones become title cards. The same element twice in a row only earns a warning.
    R425: the budget of `map` is `map_cap(short)` (3 while the knob `maps_v2_on` is off); a map the v2 pass or the v2 planner made (`props.v2`) never counts against the old budget of an edit."""
    warns: List[str] = []
    used: Dict[str, int] = {}
    prev = ""
    if short is None:
        short = sum(len(str(b.get("narration") or "").split()) for b in beats) <= SHORT_WORDS
    for i, b in enumerate(beats):
        t = b["scene"]["type"]
        el = ELEMENTS.get(t)
        if el is not None:
            limit = el.max_per_video
            if t == "map":
                if map_cap(short) == 3 and (b["scene"].get("props") or {}).get("v2"):
                    limit = None   # knob off (an edit of a v2 video): its v2 maps are kept as they were made
                else:
                    limit = map_cap(short)
            used[t] = used.get(t, 0) + 1
            if t != "vector_scene" and limit is not None and used[t] > limit:   # vector_scene has its own share cap (vector_policy.enforce)
                step = _degrade.scene(t, b["scene"].get("props"), b["narration"], start="other_visual") if _degrade.on() else None   # slice 6 (knob `degrade_ladder_on`): a map or an equation over its number keeps its information (the place as a photograph, the formula as text); the card is the last rung
                if step is not None and step[1]["kind"] != "text_card":
                    b["scene"] = step[0]
                    warns.append(_degrade.scene_note(i, t, step[1], f"at most {limit} per video", budget=True))
                    t = step[0]["type"]
                    prev = t
                    continue
                b["scene"] = _fallback_scene(b["narration"])
                warns.append(_note("scene_over_element_budget", f"beat {i}: {t} replaced by a title card (at most {limit} per video)", scene=i, asked=t))
                t = "title"
            elif t == prev:
                warns.append(_note("repeat_in_a_row", f"beat {i}: {t} twice in a row", scene=i, asked=t))
        prev = t
    return warns


def enforce_silence(beats: List[Dict[str, Any]], share: float = 0.25) -> List[str]:
    """Silent beats are seasoning: never first or last, never two in a row, at most `share` of the beats (one in four; one in three for videos of the user's photos). A beat that breaks a rule is dropped (it is only a picture)."""
    warns: List[str] = []
    cap = max(1, int(len(beats) * share + 1e-9))
    out: List[Dict[str, Any]] = []
    used = 0
    for i, b in enumerate(beats):
        if b.get("silent"):
            why = ("it is the first beat" if not out else "it is the last beat" if i == len(beats) - 1 else "two silent beats in a row" if out[-1].get("silent")
                   else "too many silent beats" if used >= cap else "")
            if why:
                warns.append(f"beat {i}: silent beat dropped ({why})")
                continue
            used += 1
        out.append(b)
    beats[:] = out
    return warns


def sanitize_music(raw: Any, n_beats: int, known: Optional[set] = None) -> Optional[Dict[str, Any]]:
    """The planner's (or an editor's) music choice -> {"track", "changes"}, or None when there is nothing usable. `known` (the catalogue's ids) drops unknown tracks."""
    if not isinstance(raw, dict):
        return None
    def ok(t: str) -> bool:
        return bool(library_mod.ID_RE.match(t)) and (known is None or t in known)
    track = str(raw.get("track") or "").strip().lower()
    if not ok(track):
        return None
    out: Dict[str, Any] = {"track": track}
    changes: List[Dict[str, Any]] = []
    for ch in raw.get("changes") if isinstance(raw.get("changes"), list) else []:
        try:
            beat, ct = int(ch["beat"]), str(ch.get("track") or "").strip().lower()
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if ok(ct) and 2 <= beat <= n_beats:
            changes.append({"beat": beat, "track": ct})
    if changes:
        out["changes"] = sorted(changes, key=lambda c: c["beat"])[: MAX_MUSIC_SEGMENTS - 1]
    return out


def sanitize_sfx(raw: Any) -> Optional[str]:
    name = str(raw or "").strip().lower()
    return name if name in PLANNER_SFX or name == "none" else None


def _fallback_scene(narration: str) -> Dict[str, Any]:
    return {"type": "title", "props": {"title": card_text(narration), "subtitle": ""}}


def card_text(narration: str, max_words: int = 10) -> str:
    """A short, COMPLETE thought for a fallback text card: the first sentence if it is short, else its first clause, else its first words with an ellipsis. Never a sentence cut
    mid-way without a sign (a card once read 'Wander Montmartre and Le Marais. Paris is best when')."""
    text = " ".join(str(narration or "").split())
    first = re.split(r"(?<=[.!?…。！？])\s+", text, 1)[0].strip()
    if first and len(first.split()) <= max_words:
        return first.rstrip(".。").rstrip(",;:") if first[-1:] in ".。" else first
    clause = re.split(r"\s*[,;:\u2014\u2013]\s+|\s+-\s+", first or text, 1)[0].strip()
    if clause and 2 <= len(clause.split()) <= max_words:
        return clause
    words = (first or text).split()
    return " ".join(words[:max_words - 2]).rstrip(",;:.") + "…" if words else ""


def _validate_plan(plan: Dict[str, Any], *, max_beats: int = MAX_BEATS, language: str = "en", region: Optional[str] = None, photo_ids: Optional[List[str]] = None, photo_captions: Optional[Dict[str, str]] = None, silence_share: float = 0.25, max_images: Optional[int] = None, allow_clips: bool = True, rejects: Optional[List[Dict[str, Any]]] = None) -> Tuple[Dict[str, Any], List[str]]:
    """Returns (clean_plan, warnings). Raises ValueError when nothing usable remains. `rejects` collects the scenes that were replaced (narration, the model's scene, the error) so a caller can ask once for a corrected scene. `max_images` caps stock photographs (galleries count each photo)."""
    warnings: List[str] = []
    if plan.get("legit") is not True:
        return {"legit": False, "reason": _s(plan.get("reason") or "This request can't be turned into a video.", 300)}, warnings

    beats_in = plan.get("beats")
    if not isinstance(beats_in, list) or not beats_in:
        raise ValueError("plan has no beats")
    beats: List[Dict[str, Any]] = []
    for i, b in enumerate(beats_in[:max_beats]):
        if not isinstance(b, dict):
            warnings.append(_note("beat_dropped", f"beat {i}: not an object, dropped", scene=i))
            continue
        narration = _s(b.get("narration"), 700)
        nwords = len(narration.split())
        silent = bool(b.get("silent")) or (nwords == 0 and b.get("hold") is not None)
        if silent:
            narration, nwords = "", MIN_BEAT_WORDS
        if nwords < (3 if (b.get("speaker") and _ai_knobs.on("brief_reader_on")) else MIN_BEAT_WORDS):   # R559: a short turn of a dialogue the creator wrote ("What do you mean?") is a line, not a beat to drop
            warnings.append(_note("beat_dropped", f"beat {i}: narration too short, dropped", scene=i))
            continue
        if nwords > MAX_BEAT_WORDS:
            if _ai_knobs.on("ai_sentence_trim"):   # R308 (audit F4): cut at a sentence end (or a clause break), not in the middle of a thought at word 70
                from . import length as _length
                narration = _length.trim_to_words(narration, MAX_BEAT_WORDS)
            else:
                narration = " ".join(narration.split()[:MAX_BEAT_WORDS])
            warnings.append(_note("narration_truncated", f"beat {i}: narration truncated", scene=i))
        scene_in = b.get("scene") if isinstance(b.get("scene"), dict) else {}
        stype = str(scene_in.get("type", ""))
        try:
            if stype not in SCENE_TYPES:
                raise ValueError(f"unknown scene type {stype!r}")
            props_in = scene_in.get("props")
            if not isinstance(props_in, dict):  # the model sometimes flattens the props onto the scene itself
                props_in = {k: v for k, v in scene_in.items() if k != "type"}
            if stype == "whiteboard" and not whiteboard_policy.allowed():   # the whiteboard look: only in a video the policy made a whiteboard video (engine/whiteboard_policy.py)
                raise ValueError("whiteboard is not available for this video")
            if stype == "presenter" and not presenter_policy.allowed(plan):   # a presenter: only in a video the policy gave one (engine/presenter_policy.py), or one that already has it (an edit)
                raise ValueError("presenter is not available for this video")
            if stype == "vector_scene":   # the cartoon scenes: only when the policy for THIS video offered them, and only the catalog ids it listed (engine/vector_policy.py)
                scene = {"type": stype, "props": vector_policy.sanitize(props_in)}
            else:
                scene = {"type": stype, "props": sanitize_props(stype, props_in)}
        except (ValueError, TypeError, AttributeError) as e:
            step = _degrade.scene(stype, scene_in.get("props") if isinstance(scene_in.get("props"), dict) else {k: v for k, v in scene_in.items() if k != "type"}, narration) if _degrade.on() and not silent else None   # slice 6 (knob `degrade_ladder_on`): the ladder of a chart, map, equation or diagram; None for every other type and with the knob off
            if step is not None:
                warnings.append(_degrade.scene_note(i, stype, step[1], str(e)))
            else:
                warnings.append(_note("scene_replaced", f"beat {i}: scene replaced ({e})", scene=i, asked=stype if stype in SCENE_TYPES else None))
            if rejects is not None and not silent:
                rejects.append({"narration": narration, "scene": scene_in, "error": str(e)[:200]})
            scene = step[0] if step is not None else _fallback_scene(narration)
        if scene["type"] == "clip" and not allow_clips and not scene["props"].get("user_clip"):  # current events: generic footage would mislead, so the beat becomes a photograph of the same subject
            q = scene["props"]["clip_query"]
            scene = {"type": "image", "props": {"image_query": q, "alt": scene["props"].get("alt") or q, "ken_burns": "in"}}
            warnings.append(_note("clip_to_image_news", f"beat {i}: clip replaced by an image (no stock footage for current events)", scene=i))
        if scene["type"] == "clip" and not silent and not scene["props"].get("user_clip"):
            qs = clip_queries(scene["props"])
            if len(qs) >= 2 and nwords < 2 * WORDS_PER_MONTAGE_CLIP:   # too little narration for a sequence: one clip
                scene["props"].pop("clip_queries", None)
                warnings.append(_note("montage_reduced", f"beat {i}: montage reduced to one clip (narration too short)", scene=i))
            elif len(qs) >= 2 and nwords < len(qs) * WORDS_PER_MONTAGE_CLIP:   # about 6 spoken words (2.5 s) behind each clip
                keep = max(2, nwords // WORDS_PER_MONTAGE_CLIP)
                scene["props"]["clip_queries"] = qs[:keep]
                warnings.append(_note("montage_reduced", f"beat {i}: montage reduced to {keep} clips (narration too short)", scene=i))
            limit = MAX_MONTAGE_NARRATION_WORDS if len(clip_queries(scene["props"])) >= 2 else MAX_CLIP_NARRATION_WORDS
            if nwords > limit:   # footage is never looped and a long scene would freeze on its last frame: long narration gets a photograph
                q = scene["props"]["clip_query"]
                scene = {"type": "image", "props": {"image_query": q, "alt": scene["props"].get("alt") or q, "ken_burns": "in"}}
                warnings.append(_note("clip_to_image_long", f"beat {i}: clip replaced by an image (narration of {nwords} words is too long for stock footage)", scene=i))
        if scene["type"] == "image" and scene["props"].get("photo") and scene["props"]["photo"] not in (photo_ids or []):
            scene["props"].pop("photo")  # the model named a photo that doesn't exist: it becomes an ordinary stock-photo scene
        if scene["type"] == "gallery" and scene["props"].get("photos"):
            ids = [x for x in scene["props"]["photos"] if x in (photo_ids or [])]
            caps = [((photo_captions or {}).get(x) or x)[:80] for x in ids]
            if len(ids) >= 2:   # captions double as the words each photo is tied to in the narration
                scene["props"].update({"photos": ids, "image_queries": caps, "alt": scene["props"].get("alt") or caps[0][:70]})
            elif ids:
                scene = {"type": "image", "props": {"image_query": caps[0], "alt": caps[0][:70], "ken_burns": "in", "photo": ids[0]}}
            else:
                scene = _fallback_scene(narration)
                warnings.append(_note("photo_missing", f"beat {i}: gallery named photos that do not exist, replaced", scene=i, asked="gallery"))
        if scene["type"] in ELEMENTS and (scene["props"].get("photos") or scene["props"].get("photo")):   # an element about the user's photos: only real ones, with their captions (they time the reveals)
            ps = [x for x in (scene["props"].get("photos") or []) if x in (photo_ids or [])]
            if scene["props"].get("photos"):
                if len(ps) < 2:
                    scene = _fallback_scene(narration) if not ps else {"type": "image", "props": {"image_query": ((photo_captions or {}).get(ps[0]) or ps[0])[:80], "alt": ((photo_captions or {}).get(ps[0]) or "")[:70], "ken_burns": "in", "photo": ps[0]}}
                    warnings.append(_note("photo_missing", f"beat {i}: {b.get('scene', {}).get('type')} named photos that do not exist, replaced", scene=i))
                else:
                    scene["props"]["photos"] = ps
                    scene["props"]["captions"] = [((photo_captions or {}).get(x) or "")[:80] for x in ps]
            elif scene["props"].get("photo") not in (photo_ids or []):
                scene = _fallback_scene(narration)
                warnings.append(_note("photo_missing", f"beat {i}: {b.get('scene', {}).get('type')} named a photo that does not exist, replaced", scene=i))
            else:
                scene["props"]["captions"] = [((photo_captions or {}).get(scene["props"]["photo"]) or "")[:80]]
        if silent and scene["type"] not in SILENT_SCENES:
            warnings.append(_note("beat_dropped", f"beat {i}: silent beat dropped (a {scene['type']} scene needs narration)", scene=i))
            continue
        beat = {"id": new_beat_id(b.get("id")), "narration": narration, "scene": scene}
        if silent:
            beat["silent"], beat["hold"] = True, clamp_hold(b.get("hold"))
            if _s(b.get("why"), 160):
                beat["why"] = _s(b.get("why"), 160)   # the director's reason for the pause (kept for review, never shown)
        if sanitize_sfx(b.get("sfx")):
            beat["sfx"] = sanitize_sfx(b.get("sfx"))
        sp = voice_mod.speaker_id(b.get("speaker"))
        if sp:
            beat["speaker"] = sp
        if _s(b.get("translation"), 400) and not silent:   # a line of a multilingual conversation, said again in the video's language (engine/polyglot.py); no other plan has one
            beat["translation"] = _s(b.get("translation"), 400)
        if _s(b.get("chapter"), 60):
            beat["chapter"] = _s(b.get("chapter"), 60)
        beats.append(beat)
    if not beats:
        raise ValueError("no usable beats in plan")
    warnings += enforce_silence(beats, silence_share)
    warnings += enforce_elements(beats)
    if not beats:
        raise ValueError("no usable beats in plan")
    if max_images is not None:
        warnings += enforce_image_budget(beats, max_images)

    cast, voice_notes = voice_mod.cast_voices(plan.get("voices"), language, region)   # what the director wanted for each speaker -> the closest voice there is
    asked = plan.get("voices") if isinstance(plan.get("voices"), dict) else {}
    if len({voice_mod.speaker_id(k) for k in asked if voice_mod.speaker_id(k)}) > len(cast):
        warnings.append(_note("voices_adjusted", "voices adjusted (more than 3 speakers)"))
    warnings += [_note("voices_adjusted", f"voice: {n}") for n in voice_notes]
    for b in beats:  # a speaker with no voice speaks as the narrator
        if b.get("speaker") not in cast:
            b.pop("speaker", None)

    title = _s(plan.get("title"), 60) or " ".join(beats[0]["narration"].split()[:5])
    return (
        {
            "legit": True,
            "title": title,
            "description": _s(plan.get("description"), 400),
            "mood": plan.get("mood") if plan.get("mood") in ("calm", "bright", "tense") else "calm",
            "theme": plan.get("theme") if plan.get("theme") in THEMES else "midnight",
            **({"sources_used": [_s(x, 120) for x in plan["sources_used"][:12] if isinstance(x, str)]} if isinstance(plan.get("sources_used"), list) else {}),
            "language": language,
            "voices": cast,
            **({"voice_notes": voice_notes} if voice_notes else {}),   # what was substituted, in plain words (a wish the catalogue could not meet exactly)
            "beats": beats,
            **({"music": sanitize_music(plan.get("music"), len(beats))} if sanitize_music(plan.get("music"), len(beats)) else {}),
        },
        warnings,
    )


_OPENING_STOP = frozenset("a an the of in on at to for from by with and or but is are was were be been it its this that these those how why what when where who which do does did "
                          "can could will would should your you our we my i not no vs than then so as into about el la los las un una unos unas de del en y o que por para con se es son "
                          "como qué por cómo cuándo dónde su sus al lo más".split())
MAX_KINETIC_PER_VIDEO = 3


def opening_query(title: str, narration: str = "") -> str:
    """A stock-photo search (2 to 6 plain words) for the subject of an opening card: the card's own words without the little ones, else the first words of the narration."""
    for text in (title, narration):
        words = [w for w in re.findall(r"[^\W\d_]{3,}", str(text or ""), re.UNICODE) if w.lower() not in _OPENING_STOP]
        if len(words) >= 2:
            return " ".join(words[:6]).lower()
    return ""


def enforce_opening(beats: List[Dict[str, Any]], budget: Optional[int] = None) -> List[str]:
    """Beat 1 is never a title card (docs/QUALITY_REVIEW.md: most openings were a title with a subtitle held 6 to 12 s under a good hook line). The writer is told so; this is
    the backstop for the plans that do it anyway, including a first scene that was invalid and fell back to a card. Called by the director for a NEW video only
    (never by the plan validation itself, which also runs on every edit: an edit must not change the opening of a finished video). The narration is not touched, so the voice, the captions
    and the timing stay as written: only the picture changes, to a photograph of the subject when the photo budget has room, else to the card's own line as big moving words."""
    if not beats:
        return []
    first = beats[0]
    scene = first.get("scene") or {}
    if scene.get("type") != "title" or first.get("silent"):
        return []
    props = scene.get("props") or {}
    title = _s(props.get("title"), 140)
    query = opening_query(title, first.get("narration", ""))
    used = sum(count_images(b) for b in beats)
    if query and (budget is None or used < budget):
        first["scene"] = {"type": "image", "props": {"image_query": query, "alt": title[:70] or query}}
        return ["beat 0: the opening title card became a photograph of the subject"]
    line = title or card_text(first.get("narration", ""))
    if line and sum(1 for b in beats if b["scene"]["type"] == "kinetic_text") < MAX_KINETIC_PER_VIDEO:
        first["scene"] = {"type": "kinetic_text", "props": {"text": line}}
        return ["beat 0: the opening title card became moving words"]
    return ["beat 0: the video opens on a title card (no photo budget and no room for moving words)"]


def count_images(beat: Dict[str, Any]) -> int:
    sc = beat["scene"]
    if sc["type"] == "image" and not sc["props"].get("photo"):
        return 1
    if sc["type"] == "gallery":
        return 0 if sc["props"].get("photos") else len(sc["props"]["image_queries"])   # the user's own photos never count
    return 0


def enforce_image_budget(beats: List[Dict[str, Any]], budget: int) -> List[str]:
    """Keep the first stock photographs up to the budget; a gallery is trimmed (to a single image when one is left), anything beyond becomes a plain card."""
    warns: List[str] = []
    used = 0
    for i, b in enumerate(beats):
        n = count_images(b)
        if not n:
            continue
        left = budget - used
        if n <= left:
            used += n
            continue
        sc = b["scene"]
        if sc["type"] == "gallery" and left >= 2:
            sc["props"]["image_queries"] = sc["props"]["image_queries"][:left]
            used += left
            warns.append(_note("gallery_trimmed", f"beat {i}: gallery trimmed to {left} photographs (image budget)", scene=i))
        elif sc["type"] == "gallery" and left == 1:
            q = sc["props"]["image_queries"][0]
            b["scene"] = {"type": "image", "props": {"image_query": q, "alt": sc["props"].get("alt") or q, "ken_burns": "in"}}
            used += 1
            warns.append(_note("gallery_trimmed", f"beat {i}: gallery reduced to one photograph (image budget)", scene=i))
        else:
            b["scene"] = _fallback_scene(b["narration"])
            warns.append(_note("scene_over_image_budget", f"beat {i}: scene replaced (image budget of {budget} reached)", scene=i, asked=sc["type"]))
    return warns


def validate_plan(plan: Dict[str, Any], **kw: Any) -> Tuple[Dict[str, Any], List[str]]:
    """`_validate_plan` with the video's language in scope, so every number the director wrote ('3,3', '1.234') is read the way that language writes it."""
    with numfmt.language_scope(kw.get("language", "en")):
        return _validate_plan(plan, **kw)








CLIP_FRONT_SHARE = 2.0 / 3.0   # the person's clips are the point of the video: every one is shown before the last third of it


def _is_clip_beat(b: Dict[str, Any]) -> bool:
    sc = b.get("scene") or {}
    return sc.get("type") == "clip" and bool((sc.get("props") or {}).get("user_clip"))


def settle_clip_order(plan: Dict[str, Any], assets: List[Dict[str, Any]], user_text: str = "") -> List[str]:
    """Model-free placement rules for the person's clips: a clip beat that sits in the last third of the video (or was only added by the rules at the end) moves forward to its share of
    the first two thirds, in clip order; the opening and closing beats stay where they are. Then each clip's beat is checked against the story: a spoken clip beat that shares no word with the
    request or with what the clip shows is reported (not changed). Returns warnings."""
    beats = plan["beats"]
    n = len(beats)
    warns: List[str] = []
    clip_idx = [i for i, b in enumerate(beats) if _is_clip_beat(b)]
    own_moment = {a["id"] for a in assets if isinstance(a.get("moment"), dict) or a.get("chosen")}   # R251: a moment of a long video is where the producer put it (a talk summed up in time order ends with its last moment): never moved forward. R256: so is a clip the STORY chose (it decided where it goes, by the clock when the clip is dated); only clips the rules had to add are placed by them
    late = [i for i in clip_idx if n >= 3 and i >= int(n * CLIP_FRONT_SHARE + 0.999) and i > 0 and (beats[i]["scene"]["props"]["user_clip"] not in own_moment or beats[i].get("auto"))]   # R251: a moment the PRODUCER placed stays; one the rules had to add (`auto`) goes into the body like any added clip, never after the closing
    if late:   # R246: the silent clip beats right before the first late one go with it (the rules add the clips the planner left out in a row at the end: leaving the first of them behind put the others before it)
        run = late[0]
        while run - 1 > 0 and _is_clip_beat(beats[run - 1]) and beats[run - 1].get("silent") and (run - 1) not in late:
            run -= 1
            late = [run] + late
        moved = [beats[i] for i in late]   # R246: the director's own order stays; only the silent beats (the clips the rules added) take the order the person attached them in, among their own places
        order = {a["id"]: k for k, a in enumerate(assets)}
        quiet = sorted((b for b in moved if b.get("silent")), key=lambda b: order.get(b["scene"]["props"]["user_clip"], len(order)))   # (numeric: with more than 99 clips a default of 99 sorted wrongly)
        it = iter(quiet)
        moved = [next(it) if b.get("silent") else b for b in moved]
        rest = [b for i, b in enumerate(beats) if i not in set(late)]
        room = max(1, int(len(rest) * CLIP_FRONT_SHARE))   # slots 1..room of the rest (never before the opening beat)
        floor = max([i for i, b in enumerate(rest) if _is_clip_beat(b)], default=-1)   # R246: a clip that was after the other clips stays after them: moving forward never passes another clip of the person
        for k, b in enumerate(moved):
            at = max(1, min(len(rest) - 1, int(round((k + 1) * room / (len(moved) + 1)))), floor + 1)
            rest.insert(min(at, len(rest)), b)
            floor = at
        plan["beats"] = rest
        warns.append("video clips moved before the last third of the video: " + ", ".join(b["scene"]["props"]["user_clip"] for b in moved))
    by_id = {a["id"]: a for a in assets}
    from common import vidup
    mine = set(vidup._words(user_text))
    for b in plan["beats"]:
        if not _is_clip_beat(b) or b.get("silent") or not str(b.get("narration") or "").strip():
            continue
        a = by_id.get(b["scene"]["props"]["user_clip"])
        known = mine | {w for u in vidup.description_units([a] if a else []) for w in u}
        if known and not (set(vidup._words(b["narration"])) & known) and len(known) > 2:
            warns.append(f"beat {b['id']}: narration of clip {a['id'] if a else '?'} shares no word with the request or the clip")
    return warns


def slot_added_by_order(plan: Dict[str, Any], added: List[Dict[str, Any]], assets: List[Dict[str, Any]]) -> None:
    """R246: a clip the rules add (the planner left it out) goes where the person's order puts it among the clips already in the plan: right after the nearest clip (in plan order) that was
    attached BEFORE it, else right before the first clip attached after it. The order the person attached their clips in is never reversed by an insertion. With no other clip in the plan the
    beats stay at the end (settle_clip_order spreads them in attach order). `added` is in attach order."""
    order = {a["id"]: k for k, a in enumerate(assets)}
    key = lambda b: order.get(b["scene"]["props"]["user_clip"], len(order))   # noqa: E731
    waiting = {id(b) for b in added}
    for b in added:
        waiting.discard(id(b))
        beats = [x for x in plan["beats"] if x is not b]
        others = [(i, x) for i, x in enumerate(beats) if _is_clip_beat(x) and id(x) not in waiting]
        before = [i for i, x in others if key(x) < key(b)]
        after = [i for i, x in others if key(x) > key(b)]
        if before:
            at = before[-1] + 1
        elif after:
            at = after[0]
        else:
            continue
        beats.insert(at, b)
        plan["beats"] = beats


class ClipDropped(RuntimeError):
    """A clip the person attached is not in the plan that is about to be rendered. Never swallowed: the video must fail before the render, not be made without their footage."""


def clips_missing(plan: Dict[str, Any], assets: List[Dict[str, Any]], required: Optional[set] = None) -> List[str]:
    """The ids of attached clips that no beat of the plan shows (a `clip` scene naming the clip). Model-free; empty when the guarantee holds.
    R251: `required` (ids) limits the guarantee to those clips: the candidate moments of a long video are not all required (media_plan.required_ids: a video is represented by at least one of its moments)."""
    shown = {b["scene"]["props"].get("user_clip") for b in plan.get("beats") or [] if _is_clip_beat(b)}
    return [a["id"] for a in assets if a["id"] not in shown and (required is None or a["id"] in required)]


def ensure_video_clips(plan: Dict[str, Any], assets: List[Dict[str, Any]], aspect: str = "16:9", resolution: Optional[str] = "1080p", user_text: str = "", own_media_only: bool = False,
                       required: Optional[set] = None) -> List[str]:
    """After the plan is valid: every `user_clip` scene names a clip that exists (else it becomes the stock clip of its alt text), its `fit` is the planner's choice when that is
    sensible and the rule's otherwise (common/vidup.settle_fit: never a blurry full-frame clip), and every clip the person gave is used (a clip nobody placed gets a beat of its
    own before the closing one: their footage is never dropped). A clip nobody placed goes right after the narrated beat that talks about what it shows (engine/own_media.place_with_match),
    else where the rules below place every clip. `own_media_only`: a clip shown again stays the person's own (a still frame, set by engine/own_media.convert) and is never swapped for stock footage. Returns warnings.
    R251: `required` (a set of ids, default: every asset) names the clips the rules must show; the others of `assets` are only known (their ids are valid, their descriptions guard the narration) and are never added: a long
    video's candidate moments are not all required (engine/media_plan.required_ids)."""
    from common import vidup
    by_id = {a["id"]: a for a in assets}
    warns: List[str] = []
    for b in plan["beats"]:   # the description is context for the planner, never narration or captions: a sentence that copies it (or the clip's transcript) is removed
        clean, dropped = vidup.scrub_narration(b.get("narration") or "", assets, user_text)
        if dropped:
            b["narration"] = clean
            warns.append(f"beat {b['id']}: narration copied the clip description, removed: " + " | ".join(d[:60] for d in dropped))
    used: set = set()
    for b in plan["beats"]:
        sc = b["scene"]
        if sc["type"] != "clip" or "user_clip" not in sc["props"]:
            continue
        pr = sc["props"]
        a = by_id.get(pr["user_clip"])
        if a is not None and own_media_only and pr["user_clip"] in used:   # a clip shown again: still the person's own (the effect props say how it differs)
            pr["fit"] = vidup.settle_fit(pr.get("fit"), a["w"], a["h"], aspect, resolution)
            continue
        if a is None or pr["user_clip"] in used:   # an unknown or repeated clip: ordinary stock footage of what the alt says
            alt = str(pr.get("alt") or "").strip()
            b["scene"] = {"type": "clip", "props": {"clip_query": alt, "alt": alt[:70]}} if alt else {"type": "title", "props": {"title": "", "subtitle": ""}}
            warns.append(f"beat {b['id']}: video clip {pr['user_clip']} is unknown or repeated")
            continue
        used.add(pr["user_clip"])
        pr["fit"] = vidup.settle_fit(pr.get("fit"), a["w"], a["h"], aspect, resolution)
        pr["user_clip"] = a["id"]
        if b.get("silent") and str(a.get("speech") or "").strip():   # R243: people speak in this clip and the beat has no narration (its own sound is the point): the clip plays whole, up to its length (a pause is at most 8 s otherwise)
            b["hold"] = max(float(b.get("hold") or 0.0), clamp_hold(vidup.clip_screen_seconds(a), vidup.HARD_MAX_USED_SECONDS))
    missing = [a for a in assets if a["id"] not in used and (required is None or a["id"] in required)]
    added_beats: List[Dict[str, Any]] = []
    if missing:   # a clip nobody placed gets a silent beat of its own (never a made-up sentence), put where the rules below place every clip
        taken = {b["id"] for b in plan["beats"]}
        for a in missing:
            bid = new_beat_id(None, taken)
            taken.add(bid)
            said = (a.get("summary") or "").strip().rstrip(".")
            sc = {"type": "clip", "props": {"user_clip": a["id"], "fit": vidup.settle_fit(None, a["w"], a["h"], aspect, resolution), "alt": (said or "My video clip")[:70]}}
            added_beats.append({"id": bid, "narration": "", "silent": True, "auto": True, "hold": clamp_hold(vidup.clip_screen_seconds(a), vidup.HARD_MAX_USED_SECONDS), "scene": sc})
            plan["beats"].append(added_beats[-1])
        warns.append("added scenes for unused video clips: " + ", ".join(a["id"] for a in missing))
        slot_added_by_order(plan, added_beats, assets)
    warns += settle_clip_order(plan, assets, user_text)
    if added_beats:   # R193: a clip is shown where the story talks about it, not at a share of the video (the beat about "car number 86" came 30 s after the footage of it)
        from . import own_media
        warns += own_media.place_with_match(plan, added_beats, assets)
    plan["video_assets"] = [{k: a.get(k) for k in ("id", "key", "audio_key", "w", "h", "duration", "audio")} for a in assets]
    return warns
