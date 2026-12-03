"""R422 (docs/MEDIA_SOURCING_FALLBACK_R422.md) and R424 (docs/MEDIA_INVARIANT_R424.md): the invariant. A scene the plan says needs a picture (image, clip, gallery) must never reach the renderer as a bare
text card. Before R424 `timeline.build_timeline` turned an image beat whose search found nothing into a `title` scene whose text is the picture's alt (QA, 3 Dec 2026: 'Satellite view of India and South Asia'
on a pale background, nothing else). Deterministic: no model, no network, invented content.

The first test pins the legacy behaviour with the knob `media_invariant_on` OFF (the calm pin: a plan made without the knob renders exactly as before). The second is the rule itself, with the knob ON: it was
xfail(strict) until the build landed (R424 S2) and is a plain test now."""
import pytest

from common import ai_knobs
from engine import timeline as timeline_mod

PLAN = {"title": "T", "language": "en", "frame": {"aspect": "9:16"},
        "beats": [{"id": "b1", "narration": "It stretches roughly three thousand kilometres from north to south.",
                   "scene": {"type": "image", "props": {"image_query": "subcontinent from space", "alt": "Satellite view of a large country", "ken_burns": "in"}}}]}
INFO_NOT_FOUND = [{"duration": 4.0, "asset": None, "no_photo": True, "words": None, "silent": False, "audio_key": "a"}]


@pytest.fixture(autouse=True)
def knobs_reset():
    ai_knobs.set({})
    yield
    ai_knobs.set({})


def scene():
    return timeline_mod.build_timeline(PLAN, INFO_NOT_FOUND, video_id="v", width=1080, height=1920)["scenes"][0]


def test_with_the_knob_off_a_picture_that_was_not_found_is_still_the_legacy_title_card():
    s = scene()
    assert s["type"] == "title" and s["props"] == {"title": "Satellite view of a large country", "subtitle": ""}   # the legacy behaviour, unchanged for a plan without the knob


def test_a_picture_scene_never_renders_as_a_bare_text_card():
    ai_knobs.set({"media_invariant_on": True})
    s = scene()
    bare = s["type"] == "title" and not (s["props"].get("backdrop") or s["props"].get("asset"))
    assert not bare
    assert s["props"].get("title") != "Satellite view of a large country"   # and never the alt of the picture as the text
