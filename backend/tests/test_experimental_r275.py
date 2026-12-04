"""R275 (docs/EXPERIMENTAL_FEATURES_2026-11-30.md): the "Experimental" label is server driven. The knob `experimental_looks` (default cartoon, empty = no label), the
`capabilities.experimental` block, the tag on the picker tiles, and `experimental: true` on a video record whose look is in the list. Label only: no price or flow change.
Fake AWS, no model call, nothing is paid."""
import json

import pytest

import capabilities_api
import get_video
import list_videos
from common import experimental, i18n, look_choice, plans
from tests.test_plans import OPEN, USER, app_event, body_of, plans_on  # noqa: F401  (fixtures)

ALL_ON = {"cartoon": True, "whiteboard": True, "bg_animated": True, "bg_loops": True, "presenters": True}


def knobs(**kw):
    plans.set_config({**OPEN, **kw})


def caps(**kw):
    return body_of(capabilities_api.handler(app_event(user=USER, **kw), None))


# ------------------------------------------------------------------------- the knob
def test_the_knob_defaults_to_cartoon_and_takes_a_comma_list_or_nothing():
    assert plans.KNOBS["experimental_looks"][0] == ["cartoon"]
    assert plans.clean_config({})["experimental_looks"] == ["cartoon"]
    assert plans._coerce("experimental_looks", "cartoon, whiteboard") == ["cartoon", "whiteboard"]   # what `plans_admin.py config set` passes
    assert plans._coerce("experimental_looks", "") == [] and plans._coerce("experimental_looks", []) == []
    assert plans._coerce("experimental_looks", "Cartoon cartoon") == ["cartoon"]
    for bad in ("sparkles", "cartoon,3d", 7, [1]):
        with pytest.raises(ValueError):
            plans._coerce("experimental_looks", bad)
    assert plans.clean_config({"experimental_looks": "sparkles"})["experimental_looks"] == ["cartoon"]   # a bad stored value falls back to the default, like every knob


def test_the_default_default_is_not_shared_between_reads():
    a = plans.clean_config({})["experimental_looks"]
    a.append("real")
    assert plans.clean_config({})["experimental_looks"] == ["cartoon"]


# ------------------------------------------------------------------------- capabilities
def test_capabilities_say_which_looks_are_experimental_with_a_calm_line(plans_on):  # noqa: F811
    knobs()
    c = caps()
    # R360 (2b7608ed, 1 Dec 2026): the person cut-out is experimental too (knob `experimental_cutouts`, default `person`: hair is weak), so the same answer names it with its own calm line
    assert c["experimental"] == {"looks": ["cartoon"], "label": "Experimental", "notes": {"cartoon": "Cartoon is experimental. Results can vary."}, "note": "Cartoon is experimental. Results can vary.",
                                 "cutouts": ["person"], "cutout_note": "Cutting you out of your background is experimental: hair and fine edges can vary."}
    tiles = {t["id"]: t for t in c["looks"]["look"]["options"]}
    assert tiles["cartoon"]["experimental"] is True and all("experimental" not in tiles[k] for k in ("auto", "real", "whiteboard"))
    es = caps(headers={"Accept-Language": "es"})["experimental"]
    assert es["label"] == "Experimental" and es["note"] == "Animado es experimental. Los resultados pueden variar." and len(es["note"]) < 60
    assert es["cutouts"] == ["person"] and es["cutout_note"] == "Recortarte del fondo es experimental: el pelo y los bordes finos pueden variar."


def test_an_empty_knob_removes_every_label(plans_on):  # noqa: F811
    knobs(experimental_looks=[])
    c = caps()
    assert c["experimental"]["looks"] == [] and c["experimental"]["note"] is None and c["experimental"]["notes"] == {}
    assert not any("experimental" in t for t in c["looks"]["look"]["options"])


def test_another_look_can_be_labelled_with_no_release(plans_on):  # noqa: F811
    knobs(experimental_looks=["whiteboard"])
    c = caps()
    assert c["experimental"]["looks"] == ["whiteboard"]
    assert [t["id"] for t in c["looks"]["look"]["options"] if t.get("experimental")] == ["whiteboard"]


def test_the_label_changes_nothing_else_in_the_picker(plans_on):  # noqa: F811
    knobs()
    with_label = caps()
    knobs(experimental_looks=[])
    without = caps()
    for c in (with_label, without):
        c.pop("experimental")
        for t in c["looks"]["look"]["options"]:
            t.pop("experimental", None)
    assert with_label == without     # prices, plan limits, availability: identical


def test_a_broken_knob_read_never_stops_the_picker(monkeypatch):
    monkeypatch.setattr(plans, "config", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("ssm down")))
    assert experimental.looks() == []
    assert not any("experimental" in t for t in look_choice.capabilities("en", [], f=ALL_ON)["look"]["options"])


def test_every_experimental_line_is_short_plain_and_free_of_the_banned_words():
    banned = ("beta", "preview", "test", "coming soon", "próximamente", "prueba", "—", "–")
    for loc in ("en", "es"):
        for look in plans.LOOK_IDS:
            line = experimental.note(look, loc)
            assert len(line) < 60 and not any(w in line.lower() for w in banned), line
        assert not any(w in i18n.t("cap.experimental.label", loc).lower() for w in banned)


# ------------------------------------------------------------------------- the video record
def test_a_record_is_experimental_when_the_look_it_got_is_in_the_list():
    cartoon = {"look": {"chosen": "auto", "applied": "cartoon", "recipe": "presenter", "by": "auto"}}   # picked by "auto": the tag shows too
    assert experimental.of_item(cartoon, {"experimental_looks": ["cartoon"]}) == {"experimental": True}
    assert experimental.of_item({"look": {"chosen": "cartoon", "applied": "auto"}}, {"experimental_looks": ["cartoon"]}) == {}   # asked for cartoon, got another look: no tag
    assert experimental.of_item(cartoon, {"experimental_looks": []}) == {}
    assert experimental.of_item({"look": {"applied": "real"}}, {"experimental_looks": ["cartoon"]}) == {}
    assert experimental.of_item({}, {"experimental_looks": ["cartoon"]}) == {} and experimental.of_item({"look": "x"}, {"experimental_looks": ["cartoon"]}) == {}   # a video made before the stamp: never a tag


class _Table:
    def __init__(self, item):
        self.item = item

    def get_item(self, **kw):
        return {"Item": self.item}


class _S3:
    def generate_presigned_url(self, *a, **k):
        return "https://example.org/v.mp4"


def _get(monkeypatch, item):
    ddb = type("D", (), {"Table": lambda self, n: _Table(item)})()
    monkeypatch.setattr(get_video.boto3, "resource", lambda *a, **k: ddb)
    monkeypatch.setattr(get_video.boto3, "client", lambda *a, **k: _S3())
    monkeypatch.setattr(get_video, "_bucket_region", lambda b: "us-east-1")
    monkeypatch.setenv("VIDEOS_TABLE", "Videos")
    monkeypatch.delenv("PLANS_CONFIG_PARAM", raising=False)
    ev = {"pathParameters": {"user_id": USER, "video_id": "v1"}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": USER}}}}
    r = get_video.handler(ev, None)
    return r["statusCode"], json.loads(r["body"])


def test_the_single_video_answer_carries_the_flag_only_for_an_experimental_look(monkeypatch):
    base = {"user_id": USER, "video_id": "v1", "status": "COMPLETED", "video_uri": "s3://bucket/videos/v1.mp4", "title": "Rain"}
    code, body = _get(monkeypatch, {**base, "look": {"chosen": "auto", "applied": "cartoon", "recipe": "presenter", "by": "auto"}})
    assert code == 200 and body["experimental"] is True and body["look"]["applied"] == "cartoon"
    code, body = _get(monkeypatch, {**base, "look": {"chosen": "real", "applied": "real", "recipe": "footage", "by": "you"}})
    assert code == 200 and "experimental" not in body
    code, body = _get(monkeypatch, base)   # no look on the record
    assert code == 200 and "experimental" not in body


def test_the_list_module_reads_the_same_helper():
    assert list_videos.experimental is experimental and get_video.experimental is experimental
