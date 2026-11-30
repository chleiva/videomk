"""R273: the library search must answer. A place no photo carries, a month without photos, a collection named like the question and a filter that would leave nothing
must never end in the unfiltered timeline (the owner's Android report: "switzerland", "Wengen", "May" did nothing)."""
import pytest

from common import library as lib
from common import library_search as search
from tests.test_media_library import A, B, env, upload  # noqa: F401  (the fixtures and the whole upload path of the library tests)

NO_MODEL = '{"text": "", "from": null, "to": null, "places": []}'   # what the small model really answers for "switzerland" when the library has no place


@pytest.fixture
def meaning(monkeypatch, env):
    """A fake embedder with a little meaning: 'swiss' and 'snow' are red pictures, 'sea' is blue."""
    def vec(t):
        t = t.lower()
        r = 1.0 if any(w in t for w in ("red", "switz", "snow", "wengen", "peak")) else 0.0
        b = 1.0 if "sea" in t else 0.0
        return [r, 0.0, b] + [0.01] * 5
    monkeypatch.setattr(search, "embed_text", vec)
    return env


def _library_without_places():
    ids = {}
    ids["snow1"] = upload(A, taken="2026-05-10T10:00:00", color=(255, 0, 0))
    ids["snow2"] = upload(A, taken="2026-05-11T10:00:00", color=(250, 5, 5))
    ids["sea"] = upload(A, taken="2026-10-02T10:00:00", color=(0, 0, 255))
    ids["other"] = upload(A, taken="2022-08-02T10:00:00", color=(30, 30, 30))
    return ids


@pytest.mark.parametrize("q", ["switzerland", "Wengen", "snow peaks in Switzerland"])
def test_a_place_no_photo_carries_is_searched_as_meaning_not_answered_with_the_whole_timeline(meaning, q):
    ids = _library_without_places()
    out = search.search(A, q, ask=lambda s, u: NO_MODEL, kind="all")
    assert out["mode"] == "semantic"
    assert [i["id"] for i in out["items"]][:2] and {i["id"] for i in out["items"][:2]} == {ids["snow1"], ids["snow2"]}
    assert out["understood"]["text"] and any(c["kind"] == "topic" for c in out["understood"]["chips"])
    assert out["counts"]["all"] == 4 and out["items"][0]["score"] > out["items"][-1]["score"]


def test_the_same_without_the_model(meaning):
    ids = _library_without_places()
    out = search.search(A, "Switzerland", ask=lambda s, u: (_ for _ in ()).throw(RuntimeError("down")), kind="all")
    assert out["mode"] == "semantic" and {i["id"] for i in out["items"][:2]} == {ids["snow1"], ids["snow2"]}


def test_dropping_the_topic_chip_goes_back_to_the_timeline_and_generic_words_alone_are_the_timeline(meaning):
    _library_without_places()
    dropped = search.search(A, "switzerland", ask=lambda s, u: NO_MODEL, drop=["switzerland"], kind="all")
    assert dropped["mode"] == "timeline" and len(dropped["items"]) == 4
    generic = search.search(A, "my photos and holidays", ask=lambda s, u: NO_MODEL, kind="all")
    assert generic["mode"] == "timeline" and len(generic["items"]) == 4


def test_a_month_with_photos_is_the_filtered_timeline_and_a_month_without_is_an_honest_empty_answer(meaning):
    ids = _library_without_places()
    may = search.search(A, "May", ask=lambda s, u: '{"text": "", "from": "2026-05-01", "to": "2026-05-31", "places": []}', kind="all")
    assert may["mode"] == "timeline" and {i["id"] for i in may["items"]} == {ids["snow1"], ids["snow2"]} and may["counts"]["all"] == 2
    assert {"kind": "date", "label": "May 2026"} in may["understood"]["chips"]
    march = search.search(A, "March", ask=lambda s, u: '{"text": "", "from": "2026-03-01", "to": "2026-03-31", "places": []}', kind="all")
    assert march["mode"] == "timeline" and march["items"] == [] and march["counts"]["all"] == 0 and march["understood"]["from"] == "2026-03-01"
    nomodel = search.search(A, "May 2026", ask=None, kind="all")   # no model: the year is read by pattern, the month word is not text
    assert nomodel["mode"] == "timeline"


def test_a_date_that_leaves_nothing_is_let_go_and_the_words_are_searched_as_meaning(meaning):
    ids = _library_without_places()
    out = search.search(A, "snow peaks in 2030", ask=lambda s, u: '{"text": "snow peaks", "from": "2030-01-01", "to": "2030-12-31", "places": []}', kind="all")
    assert out["mode"] == "semantic" and {i["id"] for i in out["items"][:2]} == {ids["snow1"], ids["snow2"]}
    assert out["understood"]["relaxed"] == ["2030"] and out["understood"]["from"] is None and all(c["kind"] != "date" for c in out["understood"]["chips"])
    kept = search.search(A, "snow peaks in 2026", ask=lambda s, u: '{"text": "snow peaks", "from": "2026-01-01", "to": "2026-12-31", "places": []}', kind="all")
    assert kept["understood"]["relaxed"] == [] and kept["understood"]["from"] == "2026-01-01" and ids["other"] not in [i["id"] for i in kept["items"]]


def test_a_place_that_leaves_nothing_is_let_go_too(meaning):
    upload(A, taken="2024-07-14T10:00:00", lat=7.88, lon=98.39, color=(255, 0, 0))     # Phuket, Thailand
    out = search.search(A, "red things in Thailand in 2030", ask=lambda s, u: '{"text": "red things", "from": "2030-01-01", "to": "2030-12-31", "places": ["Thailand"]}', kind="all")
    assert out["mode"] == "semantic" and len(out["items"]) == 1
    assert out["understood"]["relaxed"] == ["Thailand", "2030"] and out["understood"]["places"] == []


def test_a_collection_named_like_the_question_comes_first_and_can_be_dropped(meaning):
    ids = _library_without_places()
    col = lib.create_collection(A, "Switzerland")
    lib.change_collection(A, col["id"], add=[ids["other"], ids["sea"]])   # not red at all: only the name puts them first
    lib.create_collection(B, "Switzerland")
    for q, ask in (("Switzerland", NO_MODEL), ("snow peaks in switzerland", '{"text": "snow peaks", "from": null, "to": null, "places": []}')):
        out = search.search(A, q, ask=lambda s, u, a=ask: a, kind="all")
        assert {i["id"] for i in out["items"][:2]} == {ids["other"], ids["sea"]} and out["items"][0]["score"] == 1.0
        labels = [(c["kind"], c["label"].lower()) for c in out["understood"]["chips"]]
        assert ("collection", "switzerland") in labels or labels == [("topic", "switzerland")]      # one chip when the topic IS the collection's name, both otherwise
        if q.startswith("snow"):
            assert ("collection", "switzerland") in labels and ("topic", "snow peaks") in labels
        assert {ids["snow1"], ids["snow2"]} <= {i["id"] for i in out["items"]}      # the meaning matches follow
    dropped = search.search(A, "snow peaks in switzerland", ask=lambda s, u: '{"text": "snow peaks", "from": null, "to": null, "places": []}', drop=["Switzerland"], kind="all")
    assert {i["id"] for i in dropped["items"][:2]} == {ids["snow1"], ids["snow2"]} and all(c["kind"] != "collection" for c in dropped["understood"]["chips"])
    unrelated = search.search(A, "sea", ask=lambda s, u: '{"text": "sea", "from": null, "to": null, "places": []}', kind="all")
    assert all(c["kind"] != "collection" for c in unrelated["understood"]["chips"])


def test_another_persons_collection_never_surfaces(meaning):
    _library_without_places()
    theirs = upload(B, color=(255, 0, 0))
    col = lib.create_collection(B, "Switzerland")
    lib.change_collection(B, col["id"], add=[theirs])
    out = search.search(A, "switzerland", ask=lambda s, u: NO_MODEL, kind="all")
    assert theirs not in [i["id"] for i in out["items"]] and all(c["kind"] != "collection" for c in out["understood"]["chips"])


def test_the_kind_filter_still_applies_to_the_answer(meaning):
    _library_without_places()
    assert search.search(A, "switzerland", ask=lambda s, u: NO_MODEL, kind="video")["items"] == []   # the library has no video: an empty answer, not the photos
    assert len(search.search(A, "switzerland", ask=lambda s, u: NO_MODEL, kind="photo")["items"]) == 4


def test_a_question_that_is_only_a_date_never_asks_the_model_and_always_reads_the_same(meaning):
    """Live on QA the small model read "May" as a month in one run and as the word "may" in the next: a bare month or year is read by pattern."""
    ids = _library_without_places()

    def never(system, user):
        raise AssertionError("a date-only question must not call the model")
    for q in ("May", "may 2026", "photos from May", "2026"):
        out = search.search(A, q, ask=never, today="2026-11-30", kind="all")
        assert out["mode"] == "timeline" and out["understood"]["from"] is not None, q
    may = search.search(A, "May", ask=never, today="2026-11-30", kind="all")
    assert {i["id"] for i in may["items"]} == {ids["snow1"], ids["snow2"]}
    asked = []
    search.search(A, "may flowers", ask=lambda s, u: asked.append(1) or NO_MODEL, today="2026-11-30", kind="all")   # other words: the model still reads the question
    assert asked
