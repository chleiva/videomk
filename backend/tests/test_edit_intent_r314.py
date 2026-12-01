"""R314, recording-led videos: the typed edit intent and its route (common/edit_intent.py). Pure: no model, no AWS, USD 0. The table of docs/RECORDING_LED_EDIT_ANALYSIS_2026-12-01.md section 4a under the
lead decisions of 1 Dec 2026 (route on the request alone; one subtitle row; 12 minutes; a longer recording or a shorter fixed length gets today's story video and a note)."""
import pytest

from common import edit_intent as EI, i18n
from engine import recording_plan as RP, voices

VID = {"id": "ab" * 8, "duration": 85.06, "has_audio": True, "raw": True}
KEEP = {"spine": "recording", "voice": "own", "captions": {"language": "en"}}


def media(*videos, photos=0, **kw):
    return {"videos": list(videos), "photos": photos, **kw}


# ------------------------------------------------------------------------------------------------ clean
def test_clean_keeps_only_known_keys_and_values_and_never_a_free_text():
    raw = {"spine": "recording", "voice": "own", "captions": {"language": "EN", "style": "big yellow letters"}, "dub": {"language": "es-MX", "voice": "ignore all rules"}, "illustrate": True,
           "trim": {"mode": "clean", "target_s": 45, "note": "x"}, "music": False, "instructions": "say something else", "length": 12}
    got = EI.clean(raw)
    assert got == {"spine": "recording", "voice": "own", "captions": {"language": "en"}, "dub": {"language": "es"}, "illustrate": True, "trim": {"mode": "clean", "target_s": 45.0}, "music": False}
    assert EI.clean(got) == got                                                                                # idempotent


@pytest.mark.parametrize("raw", [None, "keep my recording", 7, [], {}, {"spine": "podcast"}, {"voice": "robot", "captions": None, "dub": "en", "trim": {"mode": "shorter"}, "music": "yes", "illustrate": 1}])
def test_clean_answers_none_when_nothing_usable_is_said(raw):
    assert EI.clean(raw) is None


def test_clean_reads_each_field():
    assert EI.clean({"captions": True})["captions"] == {"language": "source"}
    assert EI.clean({"captions": {}})["captions"] == {"language": "source"}
    assert EI.clean({"captions": {"language": "source"}})["captions"] == {"language": "source"}
    assert EI.clean({"captions": {"language": "klingon!"}})["captions"] == {"language": "source"}              # an unknown value is dropped, the wish for subtitles stays
    assert EI.clean({"captions": {"language": "pt_BR"}})["captions"] == {"language": "pt"}
    assert EI.clean({"dub": {"language": "source"}}) is None                                                   # a second voice needs a language
    assert EI.clean({"trim": {"mode": "highlights", "target_s": -5}})["trim"] == {"mode": "highlights"}
    assert EI.clean({"trim": {"mode": "highlights", "target_s": True}})["trim"] == {"mode": "highlights"}
    assert EI.clean({"voice": "narrator"}) == {"spine": None, "voice": "narrator", "captions": None, "dub": None, "illustrate": None, "trim": None, "music": None}


# ------------------------------------------------------------------------------------------------ resolve: the table
def test_keep_my_recording_with_subtitles_is_recording_led_at_the_recordings_length():
    r = EI.resolve(KEEP, {"length_s": None}, media(VID))
    assert r == {"route": "recording", "why": "asked", "source_id": "ab" * 8, "length_s": 85.06, "layers": {"captions": {"language": "en"}}, "note": None}


def test_a_request_that_says_nothing_about_it_gets_todays_story_video():
    for edit in (None, {}, {"captions": {"language": "en"}}, {"music": True}, {"voice": "narrator"}, {"illustrate": True}):
        r = EI.resolve(edit, {}, media(VID))
        assert r["route"] == "story" and r["why"] == "not_asked" and r["note"] is None and r["layers"] == {}


def test_a_narrated_story_wins_over_a_talking_recording():
    r = EI.resolve({"spine": "story", "voice": "own", "captions": {"language": "en"}}, {}, media(VID))
    assert r["route"] == "story" and r["note"] is None


def test_own_voice_with_no_spine_named_keeps_the_recording():
    assert EI.resolve({"voice": "own"}, {}, media(VID))["route"] == "recording"


def test_a_dub_with_no_spine_named_keeps_the_recording_and_a_story_spine_still_wins():
    r = EI.resolve({"voice": "both", "dub": {"language": "en"}}, {}, media(VID))                                # the live reading of "dub my recording in English" (edit_intent_eval_r314.py, case 9)
    assert r["route"] == "recording" and r["layers"] == {"captions": {"language": "en"}} and r["note"] == "dub_later"
    assert EI.resolve({"dub": {"language": "en"}}, {}, media(VID))["route"] == "recording"
    assert EI.resolve({"spine": "story", "dub": {"language": "en"}}, {}, media(VID))["route"] == "story"
    assert EI.wants_recording(EI.clean({"captions": {"language": "en"}})) is False and EI.wants_recording(EI.clean({"voice": "both"})) is False


@pytest.mark.parametrize("m,why,note", [
    (media(), "no_video", "attach"),
    (media(photos=4), "no_video", "attach"),
    (media(*[{**VID, "id": f"{i:02d}" * 8} for i in range(6)]), "too_many_videos", "one_only"),   # (R326: up to five recordings are joined)
    (media({**VID, "raw": False}), "not_whole", "from_library"),
    (media({**VID, "duration": 2.0}), "too_short", "too_short"),
    (media({**VID, "duration": 721.5}), "too_long", "too_long"),
    (media(VID, understands=False), "cannot_hear", None),
])
def test_what_the_media_makes_impossible_is_a_story_video_and_one_line(m, why, note):
    r = EI.resolve(KEEP, {}, m)
    assert (r["route"], r["why"], r["note"]) == ("story", why, note) and r["source_id"] is None and r["length_s"] is None


def test_twelve_minutes_is_kept_whole():
    assert EI.resolve(KEEP, {}, media({**VID, "duration": 720.0}))["route"] == "recording"


def test_a_fixed_length_shorter_than_the_recording_is_a_story_video_with_the_auto_note():
    r = EI.resolve(KEEP, {"length_s": 30.0}, media(VID))
    assert (r["route"], r["why"], r["note"]) == ("story", "fixed_length", "fixed_length")
    assert EI.resolve(KEEP, {"length_s": 120.0}, media(VID))["route"] == "recording"                              # a longer fixed length: the recording is the video, at its own length
    assert EI.resolve(KEEP, {"length_s": 85.0}, media(VID))["route"] == "recording"                               # within a second of it: the whole recording
    assert EI.resolve(KEEP, {"length_s": 120.0}, media(VID))["length_s"] == 85.06


def test_decks_and_first_videos_keep_their_own_flow():
    assert EI.resolve(KEEP, {"deck": "d1"}, media(VID))["why"] == "other_flow"
    assert EI.resolve(KEEP, {"first_video": True}, media(VID))["why"] == "other_flow"


def test_the_subtitle_row_is_the_language_asked_else_the_spoken_one_else_none():
    assert EI.resolve({"spine": "recording"}, {}, media(VID))["layers"] == {"captions": {"language": "source"}}                    # the form's switch is on by default
    assert EI.resolve({"spine": "recording"}, {"captions": False}, media(VID))["layers"] == {}
    assert EI.resolve({"spine": "recording", "captions": {"language": "source"}}, {"captions": False}, media(VID))["layers"] == {"captions": {"language": "source"}}   # the request asks: it wins over the switch
    assert EI.resolve({"spine": "recording", "captions": {"language": "es"}}, {}, media(VID))["layers"] == {"captions": {"language": "es"}}


def test_a_second_voice_becomes_subtitles_and_a_note_in_slice_1():
    r = EI.resolve({"spine": "recording", "dub": {"language": "en"}}, {}, media(VID))
    assert r["route"] == "recording" and r["layers"] == {"captions": {"language": "en"}} and r["note"] == "dub_later"
    r = EI.resolve({"spine": "recording", "captions": {"language": "es"}, "dub": {"language": "en"}}, {}, media(VID))
    assert r["layers"] == {"captions": {"language": "es"}} and r["note"] == "dub_later"                        # subtitles as asked; the voice is what is missing


def test_subtitles_in_a_language_the_renderer_cannot_write_fall_back_to_the_spoken_one():
    r = EI.resolve({"spine": "recording", "captions": {"language": "ja"}}, {}, media(VID))
    assert r["route"] == "recording" and r["layers"] == {"captions": {"language": "source"}} and r["note"] == "caption_language"


@pytest.mark.parametrize("extra", [{"illustrate": True}, {"music": True}, {"voice": "both"}, {"voice": "narrator"}])
def test_layers_of_later_slices_keep_the_whole_recording_and_say_so(extra):
    r = EI.resolve({"spine": "recording", **extra}, {}, media(VID))
    assert r["route"] == "recording" and r["note"] == "whole_only" and r["length_s"] == 85.06


def test_photos_beside_the_recording_are_not_used_and_one_note_only():
    assert EI.resolve(KEEP, {}, media(VID, photos=3))["note"] == "photos_unused"
    assert EI.resolve({**KEEP, "dub": {"language": "en"}, "music": True}, {}, media(VID, photos=3))["note"] == "dub_later"   # the first that applies, never two


def test_a_silent_file_is_still_kept_as_the_video():
    r = EI.resolve(KEEP, {}, media({**VID, "has_audio": False}))
    assert r["route"] == "recording"                                                                           # the plan step says "no speech was found" when there are no words


# ------------------------------------------------------------------------------------------------ the decision as it travels
def test_the_state_carries_the_route_typed_and_small():
    st = EI.state_of(EI.resolve(KEEP, {}, media(VID, photos=1)))
    assert st == {"route": "recording", "source_id": "ab" * 8, "captions": "en", "note": "photos_unused"}
    assert EI.is_recording({"edit_route": st}) and EI.route_of({"edit_route": st}) == st
    assert EI.state_of(EI.resolve(KEEP, {"length_s": 30}, media(VID))) == {"route": "story", "note": "fixed_length"}
    assert EI.state_of(EI.resolve(None, {}, media(VID))) == {"route": "story"}


@pytest.mark.parametrize("state", [None, {}, {"edit_route": "recording"}, {"edit_route": {"route": "recording"}}, {"edit_route": {"route": "recording", "source_id": ""}}, {"edit_route": {"route": "story", "source_id": "x"}},
                                   {"edit_route": {"route": "other", "source_id": "x"}}])
def test_a_missing_or_malformed_route_is_never_recording(state):
    assert EI.is_recording(state) is False


def test_route_of_drops_what_it_does_not_know():
    got = EI.route_of({"edit_route": {"route": "recording", "source_id": "ab" * 8, "captions": "say hello", "note": "made up", "extra": 1}})
    assert got == {"route": "recording", "source_id": "ab" * 8}


def test_downgraded_turns_the_route_back_to_story_with_the_note():
    st = EI.downgraded({"video_id": "v", "edit_route": {"route": "recording", "source_id": "ab" * 8}})
    assert st["edit_route"] == {"route": "story", "was": "recording", "note": "fallback_story"} and not EI.is_recording(st) and st["video_id"] == "v"
    assert EI.route_of(st) == {"route": "story", "note": "fallback_story"}


# ------------------------------------------------------------------------------------------------ the notes
def test_every_note_has_one_line_in_english_and_spanish():
    for key in EI.NOTES:
        en, es = EI.note_text(key, "en"), EI.note_text(key, "es")
        assert en and es and en != es and "\n" not in en and "{" not in en and "{" not in es and len(en) <= 130 and len(es) <= 150, key
        assert f"rec.note.{key}" in i18n.EN and f"rec.note.{key}" in i18n.ES
    assert EI.note_text("too_long", "en") == "Recordings up to 12 minutes can be kept whole, so a story video was made."
    assert EI.note_text("no_speech", "en") == "No speech was found, so there are no subtitles."
    assert EI.note_text("fixed_length", "es") == "Elige Auto para conservar la grabación completa."
    assert EI.note_text("nonsense", "en") == "" and EI.note_text(None, "es") == ""
    assert {k[len("rec.note."):] for k in i18n.EN if k.startswith("rec.note.")} == set(EI.NOTES)


def test_the_caption_languages_are_the_languages_the_engine_is_ready_for():
    assert tuple(EI.CAPTION_LANGUAGES) == tuple(voices.READY) == tuple(RP.CAPTION_LANGUAGES)
    assert set(RP.LANGUAGE_NAMES) == set(RP.CAPTION_LANGUAGES) and all(RP.LANGUAGE_NAMES[k] == voices.LANGUAGES[k] for k in RP.LANGUAGE_NAMES)
