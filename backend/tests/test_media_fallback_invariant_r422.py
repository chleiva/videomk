"""R422 (docs/MEDIA_SOURCING_FALLBACK_R422.md): documents the missing invariant. A scene the plan says needs a picture (image, clip, gallery) must never reach the
renderer as a bare text card. Today `timeline.build_timeline` turns an image beat whose search found nothing into a `title` scene whose text is the picture's alt
(QA, 3 Dec 2026: 'Satellite view of India and South Asia' on a pale background, nothing else). Deterministic: no model, no network, invented content.

The first test PASSES and pins today's behaviour (the gap). The second is xfail(strict): it states the rule, and starts failing (XPASS) the day the build lands, which is the
signal to remove the marker and delete the first test."""
import pytest

from engine import timeline as timeline_mod

PLAN = {"title": "T", "language": "en", "frame": {"aspect": "9:16"},
        "beats": [{"id": "b1", "narration": "It stretches roughly three thousand kilometres from north to south.",
                   "scene": {"type": "image", "props": {"image_query": "subcontinent from space", "alt": "Satellite view of a large country", "ken_burns": "in"}}}]}
INFO_NOT_FOUND = [{"duration": 4.0, "asset": None, "no_photo": True, "words": None, "silent": False, "audio_key": "a"}]


def scene():
    return timeline_mod.build_timeline(PLAN, INFO_NOT_FOUND, video_id="v", width=1080, height=1920)["scenes"][0]


def test_today_a_picture_that_was_not_found_becomes_a_bare_title_card():
    s = scene()
    assert s["type"] == "title" and s["props"] == {"title": "Satellite view of a large country", "subtitle": ""}   # the gap, as the owner saw it


@pytest.mark.xfail(strict=True, reason="R422: no invariant yet; the build (docs/MEDIA_SOURCING_FALLBACK_R422.md part 4, slice 1) makes a picture scene resolve, merge or carry a real backdrop")
def test_a_picture_scene_never_renders_as_a_bare_text_card():
    s = scene()
    bare = s["type"] == "title" and not (s["props"].get("backdrop") or s["props"].get("asset"))
    assert not bare
