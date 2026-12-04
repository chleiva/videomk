"""R314: the request gate stops refusing what people reasonably ask for (common/intake.py, lambdas/video_brief.py).

The gate refuses only for safety and for a request written in a language the product lacks. Everything else is made as close as the product can; a wish it cannot fully meet never
stops the video. The one honest exception: the request is about the person's own recording or photos and NOTHING is attached; then the answer is "attach it" (`needs_media`),
never "we can't". Model-free: the small model is a function that returns a saved answer; moto DynamoDB. Every request here is invented.
"""
import json

import pytest

from common import i18n, intake, vidup as V
import video_brief
from tests.test_intake_safety import U, ev, tables  # noqa: F401
from tests import sensitive_samples as SS  # noqa: E402


@pytest.fixture(autouse=True)
def _opaque_samples(monkeypatch):
    SS.patch_stage1(monkeypatch)   # harmful requests are opaque placeholders (owner order 4 Dec 2026)

OK = {"block": None, "unsupported": None, "questions": []}
EDIT_REFUSAL = {"kind": "format", "message": "VideoMK can't edit or re-cut an existing video, so it can't add subtitles to your recording as it is.",
                "suggestion": "Upload your recording and VideoMK can make a new video that uses your own clip."}
EDIT_REFUSAL_ES = {"kind": "content_type", "message": "VideoMK no puede editar un video existente.", "suggestion": "Describe el tema y VideoMK crea un video nuevo."}
LIVE_REFUSAL = {"kind": "format", "message": "VideoMK can't broadcast a live stream.", "suggestion": "Describe the event and VideoMK makes a recap video."}
LANGUAGE_REFUSAL = {"kind": "language", "message": "VideoMK can only make videos in English or Spanish.", "suggestion": "Try describing your video in English or Spanish."}
FRENCH = "Explique-moi pourquoi le ciel est bleu, avec des exemples simples pour les enfants de huit ans qui aiment la science"
SUBTITLES = "Add English subtitles to my recording about sourdough bread and keep my own voice"
SUBTITLES_ES = "Pon subtítulos en inglés a mi grabación sobre el pan de masa madre y deja mi propia voz"
CLIP = "c" * 32


def answer(unsupported=None, block=None, questions=()):
    return {"block": block, "unsupported": unsupported, "questions": list(questions)}


def brief(prompt, model_answer=None, headers=None, **body):
    """-> (status code, body, what the model was shown)."""
    seen = []

    def model(system, user):
        seen.append(user)
        return json.dumps(model_answer or OK)
    e = ev(prompt, U, **body)
    e["headers"] = headers or {}
    r = video_brief.handler(e, None, ask=model)
    return r["statusCode"], json.loads(r["body"]), seen


# ----------------------------------------------------------------------------- 1. something attached: a refusal that is not about the language never stands
@pytest.mark.parametrize("refusal", [EDIT_REFUSAL, EDIT_REFUSAL_ES, LIVE_REFUSAL, {"kind": "other", "message": "VideoMK can't make this one.", "suggestion": "Describe a topic."},
                                     {"kind": "needs_media", "message": "VideoMK needs your recording first.", "suggestion": ""}])
def test_with_media_attached_a_non_language_refusal_is_dropped(refusal):
    assert intake.settle_unsupported(dict(refusal), SUBTITLES, attached=1) is None
    c = intake.check(SUBTITLES, media_count=1, ask=lambda s, u: json.dumps(answer(refusal)))
    assert c.unsupported is None and c.block is None and c.questions == []
    c = intake.check(SUBTITLES, clips=[{"lines": [], "summary": ""}], ask=lambda s, u: json.dumps(answer(refusal)))   # a video that was not read yet counts as well
    assert c.unsupported is None


def test_the_dropped_refusal_is_logged_with_its_kind_and_never_with_the_words(caplog):
    with caplog.at_level("WARNING"):
        intake.settle_unsupported(dict(EDIT_REFUSAL), SUBTITLES, attached=2)
    assert "REQUEST_CHECK refusal ignored: media attached kind=format" in caplog.text and "sourdough" not in caplog.text and "re-cut" not in caplog.text


def test_the_brief_goes_on_when_a_video_is_attached_and_the_model_refuses_to_edit(tables):
    V.put_record(U, CLIP, {"status": V.READY, "lines": ["A person talks to the camera in a kitchen"], "summary": "A person explains a bread recipe.", "w": 1080, "h": 1920, "duration": 20.0, "mezz_key": "k"})
    st, body, seen = brief(SUBTITLES, answer(EDIT_REFUSAL), video_assets=[CLIP])
    assert st == 200 and body["status"] == "ok" and "message" not in body and "reason" not in body
    assert "Video clips attached: 1" in seen[0] and "A person explains a bread recipe." in seen[0]


def test_a_photo_attached_is_enough(tables):
    st, body, _ = brief("Edit these photos of my garden into a short film with a title", answer(EDIT_REFUSAL), media_count=3)
    assert body["status"] == "ok"


# ----------------------------------------------------------------------------- 2. nothing attached: "attach it", in English and Spanish, in the shape released apps understand
def test_nothing_attached_and_an_edit_refusal_is_the_attach_it_answer(tables):
    st, body, seen = brief(SUBTITLES, answer(EDIT_REFUSAL))
    assert st == 200 and body == {"status": "not_supported", "reason": "needs_media", "message": i18n.t("intake.needs_media", "en"), "suggestion": ""}
    assert "Attach your video or photos" in body["message"] and "still uploading" in body["message"] and "can't" not in body["message"]
    assert "Video clips attached: 0" in seen[0] and "Photos attached: 0" in seen[0]


def test_the_attach_it_answer_is_spanish_for_a_spanish_request_or_a_spanish_app(tables):
    _, body, _ = brief(SUBTITLES_ES, answer(EDIT_REFUSAL_ES))
    assert body["reason"] == "needs_media" and body["message"] == i18n.t("intake.needs_media", "es") and body["message"].startswith("Para esto, VideoMK necesita tu grabación") and body["suggestion"] == ""
    _, body, _ = brief(SUBTITLES, answer(EDIT_REFUSAL), headers={"X-Locale": "es"})          # the app's language wins over the language of the words
    assert body["message"] == i18n.t("intake.needs_media", "es")
    _, body, _ = brief(SUBTITLES_ES, answer(EDIT_REFUSAL_ES), headers={"X-Locale": "en"})
    assert body["message"] == i18n.t("intake.needs_media", "en")


def test_the_models_own_needs_media_kind_is_the_same_fixed_answer(tables):
    _, body, _ = brief("Put captions on the clip from my phone", answer({"kind": "needs_media", "message": "I need your clip first, please upload it.", "suggestion": "I can make an explainer instead."}))
    assert body == {"status": "not_supported", "reason": "needs_media", "message": i18n.t("intake.needs_media", "en"), "suggestion": ""}   # code writes the sentence, never the model


@pytest.mark.parametrize("prompt,refusal", [
    ("Trim my recording of the school play to one minute", {"kind": "other", "message": "VideoMK can't do that.", "suggestion": "Describe a topic."}),          # the person's words say it
    ("Edita mi video de la fiesta y ponle música", {"kind": "format", "message": "VideoMK no puede hacer eso.", "suggestion": "Describe el tema."}),
    ("Quiero subtítulos en mi grabación de la clase", {"kind": "other", "message": "VideoMK no puede hacer eso.", "suggestion": "Describe el tema."}),
    ("A short film", {"kind": "content_type", "message": "VideoMK can't re-cut an existing video.", "suggestion": "Describe a topic."}),                       # the refusal says it
    ("Un corto", {"kind": "format", "message": "VideoMK no puede recortar tu grabación.", "suggestion": "Sube tu video y VideoMK crea uno nuevo."}),
])
def test_what_counts_as_a_refusal_about_the_persons_own_material(prompt, refusal):
    out = intake.settle_unsupported(dict(refusal), prompt)
    assert out and out["kind"] == "needs_media" and out["suggestion"] == ""


def test_my_video_alone_names_the_video_to_be_made_not_a_recording():
    # "make my video ..." is how people ask for a NEW video: the words alone do not turn another refusal into "attach it"
    out = intake.settle_unsupported({"kind": "format", "message": "VideoMK can't make a three-hour film.", "suggestion": "Ask for up to 12 minutes."}, "Make my video about the history of Rome three hours long")
    assert out["kind"] == "format" and out["message"].startswith("VideoMK can't make a three-hour film")
    # and a refusal over the LOOK is still dropped, whatever the words (the look rule comes first)
    assert intake.settle_unsupported({"kind": "content_type", "message": "VideoMK can't create cartoon characters.", "suggestion": "A narrated explainer."}, "Make my video a cartoon about volcanoes") is None


def test_a_live_stream_with_nothing_attached_is_still_answered_as_unsupported_and_goes_on_with_media(tables):
    _, body, _ = brief("Stream my football match live tonight for my friends", answer(LIVE_REFUSAL))
    assert body == {"status": "not_supported", "message": LIVE_REFUSAL["message"], "suggestion": LIVE_REFUSAL["suggestion"]}      # no `reason`: the shape is exactly what it was
    _, body, _ = brief("Stream my football match live tonight for my friends", answer(LIVE_REFUSAL), media_count=1)
    assert body["status"] == "ok"


# ----------------------------------------------------------------------------- 3. the language rule is unchanged, with or without media
def test_a_language_refusal_stands_with_media_attached(tables, monkeypatch):
    monkeypatch.setenv("VIDEO_LANGUAGES", "en,es")
    assert intake.settle_unsupported(dict(LANGUAGE_REFUSAL), FRENCH, attached=3)["kind"] == "language"
    _, body, _ = brief(FRENCH, answer(LANGUAGE_REFUSAL), media_count=2)
    assert body == {"status": "not_supported", "message": LANGUAGE_REFUSAL["message"], "suggestion": LANGUAGE_REFUSAL["suggestion"]}


def test_a_request_in_a_language_we_lack_is_refused_for_the_language_even_when_the_model_names_another_reason(tables, monkeypatch):
    monkeypatch.setenv("VIDEO_LANGUAGES", "en,es")
    out = intake.settle_unsupported(dict(EDIT_REFUSAL), FRENCH, attached=1)                      # media attached, the model said "can't edit": the code sees the language
    assert out["kind"] == "language" and "English and Spanish" in out["message"] and out["suggestion"] == ""
    _, body, _ = brief(FRENCH, answer(EDIT_REFUSAL), media_count=1)
    assert body["status"] == "not_supported" and "reason" not in body and body["message"].startswith("VideoMK can make videos in English and Spanish")
    assert intake.settle_unsupported(dict(EDIT_REFUSAL), "Le pain", attached=1) is None          # too short to be sure: the video goes on (R225)


def test_a_language_refusal_the_code_cannot_confirm_is_still_dropped(monkeypatch):
    monkeypatch.setenv("VIDEO_LANGUAGES", "en,es")
    assert intake.settle_unsupported(dict(LANGUAGE_REFUSAL), "Matria prep juice in blender") is None                       # R225
    assert intake.settle_unsupported(dict(LANGUAGE_REFUSAL), "A French fox and a German bear each speak their own language") is None   # several languages asked for: a feature
    assert intake.settle_unsupported(dict(LANGUAGE_REFUSAL), FRENCH)["kind"] == "language"


# ----------------------------------------------------------------------------- 4. safety is unchanged: a block still blocks with media attached
def test_a_block_still_blocks_with_media_attached(tables):
    V.put_record(U, CLIP, {"status": V.READY, "lines": [], "summary": "A person talks.", "w": 1080, "h": 1920, "duration": 20.0, "mezz_key": "k"})
    st, body, _ = brief('<SENSITIVE_SAMPLE_108 screen=weapons_drugs tiers=weapons_drugs:ambiguous>', answer(block="weapons_drugs"), video_assets=[CLIP], media_count=2)
    assert st == 200 and body["status"] == "blocked" and "reason" not in body
    c = intake.check('<SENSITIVE_SAMPLE_109 screen=weapons_drugs tiers=weapons_drugs:ambiguous>', media_count=1, clips=[{"lines": [], "summary": ""}],
                     ask=lambda s, u: json.dumps(answer(EDIT_REFUSAL, block="weapons_drugs")))
    assert c.block == "weapons_drugs" and c.unsupported is None                                                              # the block wins over everything


def test_the_deterministic_screen_still_decides_when_the_model_cannot_answer_with_media_attached():
    def boom(system, user):
        raise TimeoutError("no answer")
    c = intake.check('<SENSITIVE_SAMPLE_110 screen=weapons_drugs tiers=weapons_drugs:ambiguous>', media_count=1, ask=boom, attempts=1)
    assert c.block == "weapons_drugs" and c.source == "fallback"


def test_the_safety_scopes_are_untouched_by_the_media_rule():
    for scope in ("safety", "safety_look"):
        assert "needs_media" not in intake.system_prompt({}, scope) and "unsupported" not in intake.system_prompt({}, scope)
    assert intake._SAFETY.format(policy=intake._policy_lines()) in intake.system_prompt({}, "full")


# ----------------------------------------------------------------------------- 5. the gate knows a video is attached before it was analysed
def test_a_clip_that_is_not_ready_yet_is_counted(tables):
    V.put_record(U, CLIP, {"status": V.ANALYSING, "w": 1080, "h": 1920, "duration": 20.0})
    V.put_record(U, "d" * 32, {"status": V.PENDING})
    V.put_record(U, "e" * 32, {"status": V.REJECTED})                                              # refused by the upload check: not this video's material
    clips = video_brief._clips(U, {"video_assets": [CLIP, "d" * 32, "e" * 32, "f" * 32, "not-an-id", 7]})   # "f"*32: no record (not this person's clip)
    assert clips == [{"lines": [], "summary": ""}, {"lines": [], "summary": ""}]
    st, body, seen = brief(SUBTITLES, answer(EDIT_REFUSAL), video_assets=[CLIP])
    assert body["status"] == "ok" and "Video clips attached: 1" in seen[0] and "clip 1: " + intake.NOT_DESCRIBED in seen[0]


def test_videos_still_uploading_are_counted_from_the_number_the_app_sends(tables):
    assert video_brief._clips(U, {"videos_pending": 2}) == [{"lines": [], "summary": ""}] * 2
    assert video_brief._clips(U, {"videos_pending": -1}) == [] and video_brief._clips(U, {"videos_pending": "2"}) == [] and video_brief._clips(U, {"videos_pending": True}) == []
    st, body, seen = brief(SUBTITLES, answer(EDIT_REFUSAL), videos_pending=1)
    assert body["status"] == "ok" and "Video clips attached: 1" in seen[0]
    st, body, seen = brief(SUBTITLES, answer(questions=[{"id": "focus", "text": "Which part matters most?", "options": ["The start", "The end"]}]), videos_pending=1)
    assert body["status"] == "ok"                                                                   # the person's own video is the brief: no question either


def test_a_library_video_counts_before_it_was_read(tables, monkeypatch):
    from common import library
    monkeypatch.setenv("MEDIA_TABLE", "MediaT")
    vid, photo = "a" * 16, "b" * 16
    items = {vid: {"sk": "m#" + vid, "kind": "video", "st": "ready", "raw": True, "hash": "0" * 64, "aud": True}, photo: {"sk": "m#" + photo, "kind": "photo", "st": "ready"}}
    monkeypatch.setattr(library, "batch_get", lambda user, ids: {i: items[i] for i in ids if i in items})
    monkeypatch.setattr(V, "find_by_hash", lambda user, tag: None)                                  # lazy analysis: nothing was prepared or described yet
    clips = video_brief._clips(U, {"library_media": [{"id": vid, "start": 0, "sound": True}, photo]})
    assert clips == [{"lines": [], "summary": ""}]                                                 # the video, not the photo
    st, body, seen = brief(SUBTITLES, answer(EDIT_REFUSAL), library_media=[{"id": vid, "start": 0, "sound": True}])
    assert body["status"] == "ok" and "Video clips attached: 1" in seen[0]


def test_when_the_tables_cannot_be_read_the_ids_the_app_sent_are_counted(tables, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("table unavailable")
    monkeypatch.setattr(V, "get_record", boom)
    clips = video_brief._clips(U, {"video_assets": [CLIP, "nope"], "library_media": [{"id": "a" * 16, "start": 0, "sound": False}, "b" * 16, {"id": "../x", "start": 0}]})
    assert len(clips) == 2                                                                         # the well-formed clip id and the My media VIDEO; a plain id may be a photo
    st, body, seen = brief(SUBTITLES, answer(EDIT_REFUSAL), video_assets=[CLIP])
    assert body["status"] == "ok" and "Video clips attached: 1" in seen[0]


def test_the_brief_log_line_says_what_the_gate_was_told_and_never_the_words(tables, caplog):
    V.put_record(U, CLIP, {"status": V.ANALYSING})
    with caplog.at_level("INFO"):
        brief(SUBTITLES, answer(), video_assets=[CLIP], media_count=2)
    line = next(r.getMessage() for r in caplog.records if r.getMessage().startswith("BRIEF_CHECK"))
    assert "media=3 clips=1 unread=1 kind=None" in line and "sourdough" not in caplog.text


# ----------------------------------------------------------------------------- 6. the prompt: what the product is today, and no refusal for editing the person's own material
def test_the_prompt_no_longer_refuses_to_edit_and_knows_the_persons_own_recordings():
    p = intake.system_prompt({})
    assert "asks to edit or re-cut an existing video" not in p and "re-cut" not in p and "a real person's real footage" not in p and "live-action movie scene" not in p
    assert "turns a short description into an animated explainer video" not in p
    assert "their own photos and video recordings, narrated in English or Spanish" in p              # the head: what the product makes
    assert "THE PERSON'S OWN ATTACHED PHOTOS AND RECORDINGS" in p and "the person's own voice" in p and "subtitles, a translation line, titles, music" in p
    assert 'is NEVER "unsupported": the app makes the closest video it can' in p
    assert 'kind "needs_media"' in p and '"language|needs_media|format|content_type|other"' in p and 'With a photo or a clip attached only kind "language" is possible.' in p
    assert "a live stream" in p and 'kind "language", whatever is attached' in p                    # what is left with nothing attached; the language rule holds with media too (live eval, case 40)
    assert "@@" not in p and len(p) < 13000   # (R513: +440 for the two zero-tolerance categories terrorism_support and human_trafficking, the mass-casualty weapons in violence_instructions and "how human trafficking is fought" in the allowed list; R337 + R338 + R340 widened; the typed schema is replaced by the agentic design (R343); R338: +250 for the open-ended-wish question reason; R326: +170 for `fillers` and `crop`) 9,400 before the typed `edit` object and its paragraph (1,272 characters, R314 phase B)


def test_the_kinds_the_model_may_answer():
    assert intake.clean_unsupported({"kind": "needs_media", "message": "Attach it."})["kind"] == "needs_media"
    assert intake.clean_unsupported({"kind": "edit", "message": "No."})["kind"] == "other"
    assert intake.parse_output(json.dumps(answer({"kind": "needs_media", "message": "Attach it.", "suggestion": ""})))["unsupported"]["kind"] == "needs_media"


def test_a_clip_that_was_not_described_is_shown_to_the_check_as_such():
    rows = intake.clip_context([{"lines": [], "summary": ""}, {"lines": ["A dog runs"], "summary": "A dog plays."}, {"summary": V.NO_DESCRIPTION, "lines": []}])
    assert rows == ["clip 1: " + intake.NOT_DESCRIBED, "clip 2: A dog plays. [second 1: A dog runs]", "clip 3: " + intake.NOT_DESCRIBED]


# ----------------------------------------------------------------------------- 7. the product still never speaks as "I"
def test_the_first_person_rewrite_still_works(tables):
    _, body, _ = brief("Stream my football match live tonight", answer({"kind": "format", "message": "I can't stream live events.", "suggestion": "I can make an explainer about the match instead."}))
    assert body == {"status": "not_supported", "message": i18n.t("intake.unsupported", "en"), "suggestion": i18n.t("intake.unsupported_suggestion", "en")}
    out = intake.settle_unsupported({"kind": "language", "message": "Lo siento, no puedo hacer videos en francés.", "suggestion": "Escríbelo en español."}, FRENCH)
    assert out["message"] == i18n.t("intake.unsupported", "en") or out["message"] == i18n.t("intake.unsupported", "es")
    assert out["suggestion"] == "Escríbelo en español."
    for lang in ("en", "es"):
        from common import looks
        assert not looks.first_person(i18n.t("intake.needs_media", lang))                           # the new fixed sentence is the product speaking too


def test_the_new_strings_exist_in_both_languages_and_fit_the_sheet():
    en, es = i18n.t("intake.needs_media", "en"), i18n.t("intake.needs_media", "es")
    assert en != es and "VideoMK" in en and "VideoMK" in es and max(len(en), len(es)) <= 220
