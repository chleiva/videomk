"""R296 (docs/TIMELINE_AND_REPEATS_2026-11-30.md): the capture time rule, the order, the moments, the repeats, the catalogue layout and the repairs of a plan. No model, no AWS, invented content only
(a made-up weekend at a lake and a harbour)."""
import copy
import io
import json
import random
import time

import pytest
from PIL import Image

from common import photo_ids, timeline as T
from engine import curate, timeline_plan as TP, usermedia
from engine.v3.prompts import snippets
from tests.test_hardening import _event, launcher  # noqa: F401  (launcher is a fixture)

NOW = 1_795_000_000.0   # 2026-11-18: a fixed "now" for the believable-time checks


def st(**f):
    return T.stamp(f, now=NOW)


# ------------------------------------------------------------------------------------------------ 1. one rule for the capture time
def test_exif_wins_and_keeps_its_offset():
    s = st(exif="2026:06:05 09:10:00", exif_offset="+02:00", gallery="2026-06-05T07:10:00", taken="2026-06-05T01:00:00")
    assert (s["at"], s["src"], s["conf"], s["tz"]) == ("2026-06-05T09:10:00", "exif", "high", "+02:00")


def test_the_order_of_trust_gallery_then_stored_then_container_then_name_then_nothing():
    assert st(gallery="2026-06-05T09:00:00", container="2026-06-05T01:00:00")["src"] == "gallery"
    assert st(taken="2026-06-05T09:00:00", container="2026-06-05T01:00:00")["src"] == "stored"
    assert st(taken="2026-06-05T09:00:00", src="exif")["src"] == "exif"
    assert st(container="2026-06-05T07:00:00Z", name="IMG_20260605_090000.jpg")["src"] == "container"
    n = st(name="PXL_20260605_090000123.mp4")
    assert (n["at"], n["src"], n["conf"]) == ("2026-06-05T09:00:00", "name", "low")
    assert st()["src"] == "order" and st()["at"] is None and st()["conf"] == "none"


def test_a_container_time_is_utc_and_is_moved_with_a_zone_when_one_is_known():
    assert st(container="2026-06-05T07:10:00", tz="+02:00")["at"] == "2026-06-05T09:10:00"
    assert st(container="2026-06-05T07:10:00", tz=120)["at"] == "2026-06-05T09:10:00"
    assert st(container="2026-06-05T07:10:00Z")["at"] == "2026-06-05T07:10:00" and st(container="2026-06-05T07:10:00Z")["utc"] is True      # no zone: kept as UTC, flagged, low
    fixed = T.stamp({"container": "2026-06-05T07:10:00"}, now=NOW, fallback_tz=120)
    assert fixed["at"] == "2026-06-05T09:10:00" and fixed["conf"] == "medium" and fixed["utc"] is False
    assert T.common_tz([{"tz": "+02:00"}, {"tz": "+02:00"}, {}]) == 120
    assert T.common_tz([{"tz": "+02:00"}, {"tz": "-05:00"}]) is None and T.common_tz([{}]) is None   # two zones in play: none is guessed


def test_the_moment_a_clip_was_cut_or_sent_is_not_the_moment_it_was_filmed():
    sent = "2026-11-17T20:22:00"
    assert st(container="2026-11-17T20:20:45", added=sent)["at"] is None                       # within an hour of the send: the cut's time, not the filming's
    assert st(container="2026-06-05T07:10:00", added=sent)["at"] == "2026-06-05T07:10:00"
    assert st(taken="2026-11-17T20:20:45", src="gallery", added=sent)["at"] == "2026-11-17T20:20:45"   # a time the phone SENT is its own claim and stands
    assert st(container="2026-11-17T20:20:45", added=1_794_000_000 + 1)["at"] == "2026-11-17T20:20:45"   # (an epoch send time far away: no suspicion)


def test_times_that_cannot_be_true_are_skipped():
    for bad in ("1970-01-01T00:00:00", "1904-01-01T00:00:00", "1999-12-31T23:59:59", "2031-01-01T00:00:00", "not a date", "2026-13-45T00:00:00"):
        assert st(exif=bad)["at"] is None, bad
    assert st(exif="0000:00:00 00:00:00", gallery="2026-06-05T10:00:00")["src"] == "gallery"      # the next source is used


def test_a_date_with_no_clock_is_the_day_not_midnight():
    d = st(exif="2026:06:05")
    assert d["at"] == "2026-06-05T12:00:00" and d["prec"] == "day"
    assert st(name="IMG-20260605-WA0004.jpg")["prec"] == "day"


@pytest.mark.parametrize("name,expect", [("IMG_20260605_143000.jpg", "2026-06-05T14:30:00"), ("PXL_20260605_143000123.jpg", "2026-06-05T14:30:00"), ("2026-06-05 14.30.00.jpg", "2026-06-05T14:30:00"),
                                         ("Screenshot_2026-06-05-14-30-00.png", "2026-06-05T14:30:00"), ("VID_20260605_143000.mp4", "2026-06-05T14:30:00")])
def test_dates_in_file_names(name, expect):
    assert T.name_time(name)[0] == expect and T.name_time(name)[1] == "second"


def test_names_without_a_date_and_the_name_is_never_kept():
    assert T.name_time("holiday.jpg") is None and T.name_time("IMG_00004.jpg") is None
    m = photo_ids.valid_media_meta({"0123456789abcdef": {"taken": "2026-06-05T09:00:00", "src": "gallery", "tz": "+02:00", "gallery": "2026-06-05T09:00:00", "name": "Private Name 20260605_090000.jpg"}}, ["0123456789abcdef"])
    row = m["0123456789abcdef"]
    assert row["name_taken"] == "2026-06-05T09:00:00" and row["src"] == "gallery" and row["tz"] == "+02:00" and "name" not in row and "Private" not in json.dumps(row)
    bad = photo_ids.valid_media_meta({"0123456789abcdef": {"taken": "2026-06-05T09:00:00", "src": "gps", "tz": "later", "gallery": "yesterday"}}, ["0123456789abcdef"])
    assert bad["0123456789abcdef"] == {"taken": "2026-06-05T09:00:00"}                                # malformed extras are dropped, never an error


# ------------------------------------------------------------------------------------------------ 2. one total order
def items_of(spec):
    """[(id, time or None)] -> timeline items with attach order idx."""
    return [{"id": i, "at": t, "idx": n} for n, (i, t) in enumerate(spec)]


def test_order_is_by_time_and_an_undated_item_sits_by_its_neighbours_in_the_order_attached():
    # c is attached right after b (09:00): it sits right after b. e and f follow d (12:00).
    spec = [("a", "2026-06-05T18:00:00"), ("b", "2026-06-05T09:00:00"), ("c", None), ("d", "2026-06-05T12:00:00"), ("e", None), ("f", None)]
    assert T.order(items_of(spec)) == ["b", "c", "d", "e", "f", "a"]
    # an undated item attached before every dated one sits in front of the first dated item attached after it (y), which in time order comes after z
    assert T.order(items_of([("x", None), ("y", "2026-06-05T10:00:00"), ("z", "2026-06-05T08:00:00")])) == ["z", "x", "y"]
    # nothing dated: the attach order
    assert T.order(items_of([("p", None), ("q", None), ("r", None)])) == ["p", "q", "r"]
    # equal times: the attach order breaks the tie
    assert T.order(items_of([("p", "2026-06-05T10:00:00"), ("q", "2026-06-05T10:00:00")])) == ["p", "q"]


def test_order_is_total_stable_and_the_same_on_every_run():
    rnd = random.Random(7)
    spec = [(f"i{n}", None if rnd.random() < 0.2 else f"2026-06-0{rnd.randint(1, 3)}T{rnd.randint(8, 22):02d}:{rnd.randint(0, 59):02d}:00") for n in range(120)]
    first = T.order(items_of(spec))
    assert sorted(first) == sorted(i for i, _ in spec) and len(set(first)) == 120                 # every item once
    shuffled = items_of(spec)
    random.Random(1).shuffle(shuffled)                                                             # the same items given in another list order (same idx): the same order
    assert T.order(shuffled) == first
    assert all(T.order(items_of(spec)) == first for _ in range(3))
    dated = [i for i in first if dict(spec)[i]]
    assert [dict(spec)[i] for i in dated] == sorted(dict(spec)[i] for i in dated)                  # the dated ones never out of time order


def test_two_cameras_with_different_clocks_are_merged_by_their_own_clocks_and_never_shifted():
    # camera A's clock is right, camera B's clock runs an hour behind: B's shots of the same minute carry an hour earlier. We do NOT guess a correction: each camera's own order is exact; the merge
    # is by the clocks as written, and the interleaving between the two is as wrong as the clocks are.
    a = [(f"A{n}", f"2026-06-05T10:{n * 10:02d}:00") for n in range(1, 5)]
    b = [(f"B{n}", f"2026-06-05T09:{n * 10:02d}:00") for n in range(1, 5)]
    out = T.order(items_of([x for pair in zip(a, b) for x in pair]))
    assert [i for i in out if i[0] == "A"] == ["A1", "A2", "A3", "A4"] and [i for i in out if i[0] == "B"] == ["B1", "B2", "B3", "B4"]   # each device keeps its order
    assert out == ["B1", "B2", "B3", "B4", "A1", "A2", "A3", "A4"]                                  # merged by the written times, nothing shifted
    s = [T.stamp({"taken": t}, now=NOW)["at"] for _, t in a + b]
    assert s == [t for _, t in a + b]                                                              # the stamps keep the written time (no correction)


def test_500_items_in_under_a_second():
    rnd = random.Random(3)
    photos = [{"id": f"P{n}", "taken": f"2026-06-0{1 + n // 170}T{8 + (n % 170) // 12:02d}:{(n % 12) * 5:02d}:{rnd.randint(0, 59):02d}", "taken_src": "exif", "ph": "%016x" % rnd.getrandbits(64), "quality": "ok"} for n in range(450)]
    clips = [{"id": f"V{n}", "duration": 5.0, "taken": f"2026-06-0{1 + n % 3}T12:{n % 60:02d}:00", "taken_src": "stored"} for n in range(1, 51)]
    t0 = time.perf_counter()
    tl = T.build(photos, clips)
    took = time.perf_counter() - t0
    assert tl["n_items"] == 500 and len(tl["order"]) == 500 and took < 1.0, took


# ------------------------------------------------------------------------------------------------ 3. the moments
def ordered(spec):
    """[(id, time, place, kind)] -> ordered items for groups()."""
    return [{"id": i, "at": t, "where": w, "kind": k} for i, t, w, k in spec]


def test_moments_split_by_day_part_of_day_gap_and_place():
    g = T.groups(ordered([("P1", "2026-06-05T09:00:00", "Lakeside", "photo"), ("P2", "2026-06-05T09:40:00", "Lakeside", "photo"), ("P3", "2026-06-05T11:50:00", "Lakeside", "photo"),
                          ("P4", "2026-06-05T12:10:00", "Lakeside", "photo"), ("P5", "2026-06-05T12:30:00", "near Old Harbour", "photo"), ("P6", "2026-06-05T13:10:00", "near Old Harbour", "photo"),
                          ("V1", "2026-06-05T13:15:00", None, "video"), ("P7", "2026-06-06T09:00:00", None, "photo")]))
    assert [(x["day"], x["part"], x["ids"]) for x in g] == [("2026-06-05", "morning", ["P1", "P2", "P3"]), ("2026-06-05", "afternoon", ["P4"]), ("2026-06-05", "afternoon", ["P5", "P6", "V1"]), ("2026-06-06", "morning", ["P7"])]
    assert g[2]["place"] == "Old Harbour" and g[2]["photos"] == 2 and g[2]["videos"] == 1 and g[0]["place"] == "Lakeside"   # (P4 -> P5: the place changed 20 minutes later: a new moment)


def test_a_long_gap_inside_one_part_of_the_day_is_two_moments_and_a_short_walk_between_places_is_not():
    g = T.groups(ordered([("P1", "2026-06-05T13:00:00", "Lakeside", "photo"), ("P2", "2026-06-05T16:30:00", "Lakeside", "photo"),                       # 3 h 30 min: two
                          ("P3", "2026-06-05T16:35:00", "Old Harbour", "photo")]))                                                                            # place changed 5 min later: still one
    assert [x["ids"] for x in g] == [["P1"], ["P2", "P3"]]


def test_a_trip_over_midnight_a_party_that_goes_on_past_midnight_is_one_moment_on_one_date():
    g = T.groups(ordered([("P1", "2026-06-05T22:10:00", None, "photo"), ("P2", "2026-06-05T23:50:00", None, "photo"), ("P3", "2026-06-06T00:20:00", None, "photo"), ("P4", "2026-06-06T01:40:00", None, "photo"),
                          ("P5", "2026-06-06T09:00:00", None, "photo")]))
    assert [(x["day"], x["part"], x["ids"]) for x in g] == [("2026-06-05", "night", ["P1", "P2", "P3", "P4"]), ("2026-06-06", "morning", ["P5"])]
    assert T.header(g[0]).startswith("G1: Fri 05 Jun 2026, night")                                   # the evening's date, said once
    assert T.part_of_day(4) == "night" and T.part_of_day(5) == "morning" and T.part_of_day(12) == "afternoon" and T.part_of_day(18) == "evening" and T.part_of_day(22) == "night"


def test_undated_items_stay_with_the_item_before_them_and_a_request_with_no_time_is_one_moment():
    g = T.groups(ordered([("P0", None, None, "photo"), ("P1", "2026-06-05T09:00:00", None, "photo"), ("P2", None, None, "photo"), ("P3", "2026-06-05T20:00:00", None, "photo")]))
    assert [x["ids"] for x in g] == [["P0", "P1", "P2"], ["P3"]] and g[0]["undated"] == 2
    none = T.groups(ordered([("P1", None, None, "photo"), ("P2", None, None, "photo")]))
    assert len(none) == 1 and none[0]["day"] is None and "no capture time" in T.header(none[0])


def test_the_header_carries_the_date_once_and_the_counts():
    g = T.groups(ordered([("P1", "2026-06-05T09:00:00", "Lakeside", "photo")] + [("P%d" % n, "2026-06-05T09:%02d:00" % n, "Lakeside", "photo") for n in range(2, 13)] + [("V1", "2026-06-05T09:30:00", None, "video"), ("V2", "2026-06-05T09:31:00", None, "video")]))
    assert T.header(g[0]) == "G1: Fri 05 Jun 2026, morning, Lakeside (12 photos, 2 videos)"
    day_only = T.groups([{"id": "P1", "at": "2026-06-05T12:00:00", "prec": "day", "kind": "photo"}])
    assert T.header(day_only[0]) == "G1: Fri 05 Jun 2026 (1 photo)"                                   # no part of the day when no item has a time of day


# ------------------------------------------------------------------------------------------------ 4. repeats
def hexhash(bits):
    return int(bits, 2)


BASE = 0xF0F0_F0F0_F0F0_F0F0


def test_the_same_picture_from_two_roads_and_burst_shots_are_one_moment_but_two_places_apart_in_time_are_not():
    items = [{"id": "P1", "kind": "photo", "at": "2026-06-05T09:00:00", "ph": BASE, "idx": 0},
             {"id": "P2", "kind": "photo", "at": "2026-06-05T09:00:02", "ph": BASE ^ 0b1111, "idx": 1},                 # burst: 4 bits, 2 s
             {"id": "P3", "kind": "photo", "at": "2026-06-05T09:00:03", "ph": BASE ^ 0b111111, "idx": 2},               # burst: 6 bits, 3 s
             {"id": "P4", "kind": "photo", "at": "2026-06-05T09:00:05", "ph": BASE ^ (0b1111111 << 8), "idx": 3},        # 7 bits: a different shot
             {"id": "P5", "kind": "photo", "at": "2026-06-05T17:00:00", "ph": BASE ^ 0b11, "idx": 4},                    # the same picture 8 h later (a copy from My media): exact, any time
             {"id": "P6", "kind": "photo", "at": "2026-06-05T17:10:00", "ph": BASE ^ (0b1111 << 20), "idx": 5},          # 4 bits from the others but 10 minutes from P5: not a burst
             {"id": "P7", "kind": "photo", "at": None, "ph": BASE ^ (0b1111 << 30), "idx": 6}]                           # no time, 4 bits: not enough alone
    assert T.clusters(items) == [["P1", "P2", "P3", "P5"]]


def test_a_video_attached_twice_is_one_but_the_moments_of_one_long_video_are_not_repeats():
    items = [{"id": "V1", "kind": "video", "at": "2026-06-05T09:00:00", "dur": 8.0, "idx": 0}, {"id": "V2", "kind": "video", "at": "2026-06-05T09:00:00", "dur": 8.2, "idx": 1},
             {"id": "V3", "kind": "video", "at": "2026-06-05T09:00:00", "dur": 12.0, "idx": 2}, {"id": "V4", "kind": "video", "at": "2026-06-05T10:00:00", "hash": "abc", "idx": 3},
             {"id": "V5", "kind": "video", "at": "2026-06-05T11:00:00", "hash": "abc", "idx": 4}, {"id": "V6", "kind": "video", "at": "2026-06-05T09:00:00", "dur": 8.0, "moment": True, "idx": 5}]
    assert T.clusters(items) == [["V1", "V2"], ["V4", "V5"]]


def test_the_representative_is_the_best_quality_then_the_earliest():
    m = [{"id": "P3", "quality": "ok", "at": "2026-06-05T09:00:00", "idx": 2}, {"id": "P1", "quality": "poor", "at": "2026-06-05T08:59:00", "idx": 0}, {"id": "P2", "quality": "good", "at": "2026-06-05T09:00:05", "idx": 1}]
    assert T.representative(m) == "P2"
    assert T.representative([{"id": "P9", "at": "2026-06-05T09:00:05", "idx": 5}, {"id": "P8", "at": "2026-06-05T09:00:01", "idx": 9}]) == "P8"


def jpeg(color, size=(640, 480), exif=None):
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, "JPEG", **({"exif": exif} if exif else {}))
    return b.getvalue()


def noise(seed, size):
    """A picture made of 9 x 8 random blocks, drawn at any size: the same picture at two sizes."""
    rnd = random.Random(seed)
    small = Image.new("L", (9, 8))
    small.putdata([rnd.randint(0, 255) for _ in range(72)])
    out = io.BytesIO()
    small.resize(size, Image.BICUBIC).convert("RGB").save(out, "JPEG", quality=92)
    return out.getvalue()


def test_the_difference_hash_is_the_same_for_the_same_picture_at_two_sizes_and_differs_for_another():
    a = usermedia.normalize(noise(1, (1600, 1200)))[2]["ph"]
    b = usermedia.normalize(noise(1, (800, 600)))[2]["ph"]
    c = usermedia.normalize(noise(2, (800, 600)))[2]["ph"]
    assert len(a) == 16 and T.hamming(int(a, 16), int(b, 16)) <= T.EXACT_BITS and T.hamming(int(a, 16), int(c, 16)) > T.NEAR_BITS


# ------------------------------------------------------------------------------------------------ 5. the photos' own order and times in prepare
IDS = ["%016x" % n for n in range(1, 9)]


def test_prepare_reads_the_exif_time_of_a_photo_no_time_was_sent_for_and_uses_one_zone_for_a_container_time():
    ex = Image.Exif()
    ex[306] = "2026:06:05 07:30:00"
    ex.get_ifd(0x8769).update({36867: "2026:06:05 07:30:00", 36881: "+02:00"})
    files = {IDS[0]: jpeg((10, 20, 30), exif=ex.tobytes()), IDS[1]: jpeg((90, 20, 30)), IDS[2]: jpeg((10, 90, 30))}
    meta = {IDS[1]: {"taken": "2026-06-05T09:00:00", "src": "exif", "tz": "+02:00"}, IDS[2]: {"taken": "2026-06-05T05:00:00", "src": "container"}}
    ids, stamps = usermedia.order_media(IDS[:3], meta, head=lambda i: files[i])
    assert stamps[IDS[0]]["src"] == "exif" and stamps[IDS[0]]["tz"] == "+02:00" and stamps[IDS[0]]["at"] == "2026-06-05T07:30:00"
    assert stamps[IDS[2]]["src"] == "container" and stamps[IDS[2]]["at"] == "2026-06-05T07:00:00" and stamps[IDS[2]]["utc"] is False   # UTC 05:00 + the one zone every item that knows its zone shares
    assert ids == [IDS[2], IDS[0], IDS[1]]                                                         # 07:00 (the container's 05:00 UTC), 07:30, 09:00
    photos, _, skipped = usermedia.prepare("v", "u", IDS[:3], get=lambda k: files[k.split("/")[-1][:-4]], put=lambda k, b: None, delete=lambda k: None, asset_prefix="a/", meta=meta, head=lambda k: files[k.split("/")[-1][:-4]])
    assert [p["src"] for p in photos] == [IDS[2], IDS[0], IDS[1]] and [p["taken_src"] for p in photos] == ["container", "exif", "exif"] and not skipped
    assert photos[0]["id"] == "P1" and photos[0]["key"].endswith("user_P1.jpg") and all(len(p["ph"]) == 16 for p in photos)


def test_prepare_without_any_time_keeps_the_attach_order_and_marks_the_source_as_order():
    photos, _, _ = usermedia.prepare("v", "u", IDS[:3], get=lambda k: jpeg((5, 5, 5)), put=lambda k, b: None, delete=lambda k: None, asset_prefix="a/", meta={})
    assert [p["src"] for p in photos] == IDS[:3] and all("taken" not in p or p["taken"] is None for p in photos)


# ------------------------------------------------------------------------------------------------ 6. the catalogue
def weekend():
    photos = [{"id": "P1", "caption": "a boat on the water", "subject": "landscape", "taken": "2026-06-05T09:10:00", "taken_src": "exif", "where": "Lakeside", "quality": "good", "ph": "%016x" % (BASE ^ 1)},
              {"id": "P2", "caption": "a boat on the water, closer", "subject": "landscape", "taken": "2026-06-05T09:10:02", "taken_src": "exif", "where": "Lakeside", "quality": "ok", "ph": "%016x" % BASE},
              {"id": "P3", "caption": "a market stall", "subject": "city", "taken": "2026-06-05T15:20:00", "taken_src": "gallery", "where": "Old Harbour", "quality": "good"},
              {"id": "P4", "caption": "fireworks over the pier", "subject": "event", "taken": "2026-06-05T23:50:00", "taken_src": "exif", "where": "Old Harbour", "quality": "good"},
              {"id": "P5", "caption": "the last fireworks", "subject": "event", "taken": "2026-06-06T00:20:00", "taken_src": "exif", "where": "Old Harbour", "quality": "good"},
              {"id": "P6", "caption": "a quiet breakfast", "subject": "food", "taken": "2026-06-06T08:05:00", "taken_src": "exif", "quality": "good"}]
    clips = [{"id": "V1", "summary": "waves at the pier", "duration": 8.0, "audio": True, "taken": "2026-06-05T15:40:00", "taken_src": "container", "taken_tz": "+02:00", "w": 1920, "h": 1080}]
    return photos, clips


def test_the_catalogue_lists_the_moments_in_time_order_one_header_each_and_no_date_on_the_items():
    photos, clips = weekend()
    tl = curate.timeline_of(photos, clips)
    assert tl["clusters"] == [["P1", "P2"]] and tl["dated_share"] == 1.0
    alt = curate.alternates_of(tl, {p["id"]: p for p in photos})
    assert alt == {"P1": ["P2"]}                                                                 # P1 is good, P2 ok: P1 is shown, P2 waits as its alternate
    shown = [p for p in photos if p["id"] != "P2"]
    text = curate.timeline_catalogue_text(curate.timeline_of(shown, clips), shown, clips, {"P1": 1})
    assert text == "\n".join([
        "G1: Fri 05 Jun 2026, morning, Lakeside (1 photo)",
        "  P1: a boat on the water | landscape | GPS place: Lakeside | the same moment as 1 more shot not listed",
        "G2: Fri 05 Jun 2026, afternoon, Old Harbour (1 photo, 1 video)",
        "  P3: a market stall | city | GPS place: Old Harbour",
        "  V1: waves at the pier; 8 s clip",
        "G3: Fri 05 Jun 2026, night, Old Harbour (2 photos)",
        "  P4: fireworks over the pier | event | GPS place: Old Harbour",
        "  P5: the last fireworks | event | GPS place: Old Harbour",
        "G4: Sat 06 Jun 2026, morning (1 photo)",
        "  P6: a quiet breakfast | food"])
    assert "taken" not in text


def test_the_plain_catalogue_is_unchanged_for_the_old_path():
    photos, clips = weekend()
    assert "P1: a boat on the water | landscape | taken Fri 05 Jun 09:10 | GPS place: Lakeside" in curate._catalogue_text(photos)
    assert "V1: waves at the pier; 8 s clip, taken Fri 05 Jun 15:40" in curate.clip_catalogue_text(clips)


def story_of(photos, ids_by_moment):
    return {"story": "A weekend.", "voice": "narrator", "tone": "warm", "chapters": [{"title": f"Part {k}", "summary": "", "moments": [{"photos": ids, "layout": "single" if len(ids) == 1 else "sequence", "role": "detail", "note": ""}]}
                                                                                         for k, ids in enumerate(ids_by_moment, start=1)], "unused": []}


def test_the_director_sees_one_header_per_moment_and_no_taken_on_each_photo():
    photos, clips = weekend()
    shown = [p for p in photos if p["id"] != "P2"]
    story = story_of(shown, [["P1"], ["P3", "P4"], ["P5"], ["P6"]])
    tl = curate.timeline_of(shown)
    plain = snippets.photos_snippet(shown, story, 1.0, None)
    grouped = snippets.photos_snippet(shown, story, 1.0, None, tl)
    assert "taken 2026-06-05T09:10:00" in plain and "taken" not in grouped.split("MOMENTS, in order")[1]
    assert grouped.count("G1: Fri 05 Jun 2026, morning, Lakeside (1 photo)") == 1 and "G2: Fri 05 Jun 2026, afternoon, Old Harbour (1 photo)" in grouped and "G3: Fri 05 Jun 2026, night, Old Harbour (2 photos)" in grouped
    assert grouped.index("G1:") < grouped.index("G2:") < grouped.index("G3:") < grouped.index("G4:")
    assert "RULES for photo beats" in grouped and plain.split("MOMENTS")[0] == grouped.split("MOMENTS")[0]   # the rules and the story text are untouched: data and layout only
    across = snippets.photos_snippet(shown, story_of(shown, [["P1"], ["P3"], ["P4", "P5", "P6"]]), 1.0, None, tl)   # one scene across midnight names both moments, in time order
    assert across.index("G3: Fri 05 Jun 2026, night") < across.index("G4: Sat 06 Jun 2026, morning") < across.index("photos P4, P5, P6")


# ------------------------------------------------------------------------------------------------ 7. curate: one picture per moment goes to the story
class FakeVision:
    def __call__(self, system, user, images):
        import re
        a, b = (int(x) for x in re.search(r"numbered (\d+) to (\d+)", user).groups())
        return json.dumps({"photos": [{"n": n, "caption": f"photo {n}", "place": "", "subject": "landscape", "people": False, "quality": "good" if n != 2 else "poor", "similar": [], "exclude": False} for n in range(a, b + 1)]})


def test_curate_gives_the_story_one_shot_per_moment_and_keeps_the_others_as_alternates():
    photos, _ = weekend()
    for p in photos:
        p.pop("quality", None)
    seen = {}

    def ask_text(system, user):
        seen["user"], seen["system"] = user, system
        shown = [f"P{n}" for n in range(1, 7) if f"P{n}" in user]
        return json.dumps({"story": "A weekend.", "voice": "narrator", "tone": "", "title_idea": "", "chapters": [{"title": "All", "summary": "", "moments": [{"photos": [i], "layout": "single", "role": "detail", "note": ""} for i in shown]}], "unused": []})
    flagged, story = curate.curate(photos, [b"\0"] * len(photos), "a weekend at the lake", 2.0, ask_vision=FakeVision(), ask_text=ask_text, mode="on")
    assert story["alternates"] == {"P1": ["P2"]}
    assert "P2:" not in seen["user"] and "G1: Fri 05 Jun 2026, morning, Lakeside (1 photo)" in seen["user"] and "Groups by day" not in seen["user"]
    assert {"id": "P2", "reason": "same moment"} in story["unused"] and "P2" not in [i for ch in story["chapters"] for m in ch["moments"] for i in m["photos"]]
    assert curate.story_ids(story)["alternates"] == {"P1": ["P2"]}
    assert "never reorder" in seen["system"]                                                       # the system prompt is the one it always was (grouped text: the clock decides the order)
    # the knob off: the old catalogue, nothing hidden, no alternates
    flagged, old = curate.curate(copy.deepcopy(photos), [b"\0"] * len(photos), "a weekend at the lake", 2.0, ask_vision=FakeVision(), ask_text=ask_text, mode="on", timeline_on=False)
    assert "P2:" in seen["user"] and "Groups by day and session" in seen["user"] and "alternates" not in old


# ------------------------------------------------------------------------------------------------ 8. the repairs of a plan (saved plans, counted)
def ph(i, t, q="ok", h=None):
    d = {"id": f"P{i}", "taken": t, "taken_src": "exif", "quality": q}
    if h is not None:
        d["ph"] = "%016x" % h
    return d


def beat(i, photos=None, clip=None, nar="", **kw):
    pr = {}
    if photos is not None:
        pr["photos"] = list(photos)
    if clip:
        pr["user_clip"] = clip
    return {"id": f"b{i}", "narration": nar, "scene": {"type": "clip" if clip else "gallery", "props": pr}, **kw}


def ids_of_plan(plan):
    return [TP.item_ids(b) for b in plan["beats"]]


DAY1, DAY2, DAY3 = "2026-06-05", "2026-06-06", "2026-06-07"
PHOTOS = [ph(1, f"{DAY1}T09:00:00"), ph(2, f"{DAY1}T09:00:03", h=BASE), ph(3, f"{DAY1}T09:00:04", h=BASE ^ 1), ph(4, f"{DAY1}T09:30:00"), ph(5, f"{DAY1}T09:40:00"),
          ph(6, f"{DAY2}T10:00:00"), ph(7, f"{DAY2}T10:05:00"), ph(8, f"{DAY3}T10:00:00"), ph(9, f"{DAY3}T10:10:00")]


def run(beats, photos=None, clips=None, story=None):
    plan = {"legit": True, "beats": copy.deepcopy(beats)}
    rep = TP.apply(plan, copy.deepcopy(photos or PHOTOS), clips, story)
    return plan, rep


def test_a_plan_already_true_to_time_is_not_touched():
    beats = [beat(1, ["P1", "P4"], nar="We arrived."), beat(2, ["P6"], nar="A calm morning."), beat(3, ["P8", "P9"], nar="Home.")]
    plan, rep = run(beats)
    assert plan["beats"] == beats and all(rep[k] == 0 for k in rep if k not in ("groups", "clusters", "scenes", "chronological")) and rep["groups"] == 3 and rep["scenes"] == 3


def test_repair_a_second_shot_of_a_moment_already_shown_is_swapped_for_the_closest_unused_photo_of_the_group():
    # P3 is the same moment as P2 (burst) and P2 is already shown: the alternates of P3 are used up, so the unused photo of the moment closest in time takes its place (P1, 4 s away)
    plan, rep = run([beat(1, ["P2"]), beat(2, ["P3"]), beat(3, ["P6"])])
    assert (rep["repeat_swapped"], rep["repeat_dropped"], rep["repeat_kept"], rep["reordered"]) == (1, 0, 0, 0) and ids_of_plan(plan) == [["P2"], ["P1"], ["P6"]]


def test_repair_never_swaps_in_another_shot_of_a_moment_that_is_already_shown_and_offers_the_representative_not_its_alternates():
    plan, rep = run([beat(1, ["P2"]), beat(2, ["P2"]), beat(3, ["P6"])])
    assert rep["repeat_swapped"] == 1 and ids_of_plan(plan) == [["P2"], ["P1"], ["P6"]]            # P3 is P2's own shot: showing it would be the same moment again; P1 is the closest other photo
    plan, rep = run([beat(1, ["P1"]), beat(2, ["P1"]), beat(3, ["P6"])])                            # P1 twice: P2 and P3 are one moment (a burst): the swap-in is its representative P2, one of them
    assert ids_of_plan(plan) == [["P1"], ["P2"], ["P6"]]


def test_repair_the_very_same_photo_twice_is_swapped_for_the_closest_unused_photo_of_its_group():
    plan, rep = run([beat(1, ["P4"]), beat(2, ["P4"]), beat(3, ["P6"])])
    assert rep["repeat_swapped"] == 1 and ids_of_plan(plan) == [["P4"], ["P5"], ["P6"]]            # P5 is 10 minutes from P4, P3 is 30: the closest unused photo of its moment


def test_repair_repeat_with_nothing_to_swap_is_dropped_from_a_gallery_and_kept_in_a_single_scene():
    photos = [ph(1, f"{DAY1}T09:00:00"), ph(2, f"{DAY1}T09:05:00")]
    plan, rep = run([beat(1, ["P1", "P2"]), beat(2, ["P1", "P2"], nar="x")], photos)
    assert (rep["repeat_dropped"], rep["repeat_kept"]) == (1, 1) and ids_of_plan(plan)[1] == ["P2"]   # a gallery gives up one picture and keeps at least one
    plan, rep = run([beat(1, ["P1"]), beat(2, ["P2"]), beat(3, ["P1"], nar="x")], photos)
    assert rep["repeat_swapped"] == 0 and rep["repeat_kept"] == 1 and ids_of_plan(plan)[2] == ["P1"]  # nothing is left to show and the scene keeps its picture
    plan, rep = run([beat(1, ["P1"]), beat(2, ["P1", "P2"], nar="x")], photos)
    assert rep["repeat_dropped"] == 1 and ids_of_plan(plan)[1] == ["P2"]


def test_a_repeat_inside_one_gallery_of_the_same_moment_is_swapped_so_the_gallery_keeps_its_size():
    plan, rep = run([beat(1, ["P2", "P3", "P1"])])
    assert ids_of_plan(plan) == [["P2", "P4", "P1"]] and rep["repeat_swapped"] == 1               # P3 is P2's moment: swapped for P4 (30 min from P3; P5 is 40)


def test_not_a_repeat_a_clip_in_two_beats_in_a_row_and_a_marked_callback():
    clips = [{"id": "V1", "duration": 6.0, "taken": f"{DAY1}T09:50:00", "taken_src": "stored"}]
    beats = [beat(1, ["P1"]), beat(2, clip="V1", nar="lead-in"), beat(3, clip="V1"), beat(4, ["P6"])]
    plan, rep = run(beats, clips=clips)
    assert rep["repeat_kept"] == 0 and ids_of_plan(plan) == [["P1"], ["V1"], ["V1"], ["P6"]]
    plan, rep = run([beat(1, ["P1"]), beat(2, ["P6"]), {**beat(3, ["P1"]), "callback": True}, beat(4, ["P8"])])
    assert ids_of_plan(plan) == [["P1"], ["P6"], ["P1"], ["P8"]] and rep["repeat_swapped"] == 0 and rep["reordered"] == 0   # a callback is neither swapped nor moved
    plan, rep = run([beat(1, clip="V1"), beat(2, ["P1"]), beat(3, clip="V1")], clips=clips)       # the same clip far apart: kept (a clip is never swapped for a photo), counted
    assert rep["repeat_kept"] == 1 and ids_of_plan(plan) == [["V1"], ["P1"], ["V1"]]


def test_repair_a_scene_from_moments_two_apart_swaps_in_a_photo_of_its_own_moment_or_drops_the_stranger():
    plan, rep = run([beat(1, ["P1", "P9"]), beat(2, ["P6"])])                                      # P9 is two moments away from P1's
    assert (rep["span_swapped"], rep["span_dropped"], rep["span_kept"]) == (1, 0, 0) and ids_of_plan(plan)[0] == ["P1", "P5"]   # P5 is the unused photo of P1's moment closest in time to P9
    photos = [ph(1, f"{DAY1}T09:00:00"), ph(2, f"{DAY2}T10:00:00"), ph(3, f"{DAY3}T10:00:00")]
    plan, rep = run([beat(1, ["P1", "P3"]), beat(2, ["P2"])], photos)                               # nothing unused in P1's moment: the stranger is taken out
    assert (rep["span_swapped"], rep["span_dropped"], rep["span_kept"]) == (0, 1, 0) and ids_of_plan(plan) == [["P1"], ["P2"]]
    plan, rep = run([beat(1, ["P1", "P2"]), beat(2, ["P3"])], photos)                               # neighbouring moments are allowed
    assert rep["span_swapped"] + rep["span_dropped"] + rep["span_kept"] == 0 and ids_of_plan(plan) == [["P1", "P2"], ["P3"]]


def test_repair_the_per_photo_lists_stay_in_step_when_a_photo_is_taken_out():
    b = beat(1, ["P1", "P3"])
    b["scene"]["props"].update(captions=["one", "three"], image_queries=["q1", "q3"])
    photos = [ph(1, f"{DAY1}T09:00:00"), ph(2, f"{DAY2}T10:00:00"), ph(3, f"{DAY3}T10:00:00")]
    plan, rep = run([b], photos)
    pr = plan["beats"][0]["scene"]["props"]
    assert pr["photos"] == ["P1"] and pr["captions"] == ["one"] and pr["image_queries"] == ["q1"] and rep["span_dropped"] == 1


def test_repair_scenes_in_time_order_only_the_scenes_out_of_order_move_and_the_others_keep_their_places():
    beats = [beat(1, ["P1"], nar="We arrived at the lake."), beat(2, ["P8"], nar="A morning by the water."), beat(3, ["P4"], nar="Lunch by the pier."), beat(4, ["P6"], nar="Market day."),
             beat(5, [], nar="A title."), beat(6, ["P9"], nar="The closing view.")]
    plan, rep = run(beats)
    assert rep["reordered"] == 1 and rep["reorder_kept_narration"] == 0
    got = ids_of_plan(plan)
    assert got == [["P1"], ["P4"], ["P6"], ["P8"], [], ["P9"]]                                    # P8 (day 3) moved to its place; the scene with no picture stays at index 4
    assert [b["id"] for b in plan["beats"]] == ["b1", "b3", "b4", "b2", "b5", "b6"]
    assert plan["beats"][3]["narration"] == "A morning by the water."                              # the narration travels with its scene


def test_repair_a_scene_whose_narration_leans_on_its_place_is_not_moved_and_the_opening_and_closing_scenes_keep_their_places():
    beats = [beat(1, ["P1"], nar="We arrived."), beat(2, ["P8"], nar="The next day we went out."), beat(3, ["P4"], nar="Lunch."), beat(4, ["P6"], nar="Closing.")]
    plan, rep = run(beats)
    assert rep["reordered"] == 0 and rep["reorder_kept_narration"] == 1 and [b["id"] for b in plan["beats"]] == ["b1", "b2", "b3", "b4"]
    beats = [beat(1, ["P8"], nar="Opening."), beat(2, ["P1"], nar="Lunch."), beat(3, ["P4"], nar="Dinner.")]
    plan, rep = run(beats)
    assert rep["reordered"] == 0 and plan["beats"][0]["id"] == "b1"                                 # the opening scene stays the opening scene
    beats = [beat(1, ["P1"], nar="Opening."), beat(2, ["P8"], nar="Day three."), beat(3, ["P4"], nar="Lunch."), beat(4, ["P6"], nar="Closing.")]
    plan, rep = run(beats)
    assert [b["id"] for b in plan["beats"]][0] == "b1" and [b["id"] for b in plan["beats"]][-1] == "b4" and rep["reordered"] == 1
    es = [beat(1, ["P1"], nar="Llegamos."), beat(2, ["P8"], nar="Luego salimos al lago."), beat(3, ["P4"], nar="Comida."), beat(4, ["P6"], nar="Fin.")]
    plan, rep = run(es)
    assert rep["reorder_kept_narration"] == 1


def test_repair_a_chapter_title_belongs_to_its_place_in_the_video_not_to_the_scene_that_moved():
    beats = [beat(1, ["P1"], nar="a", chapter="The lake"), beat(2, ["P8"], nar="b"), beat(3, ["P6"], nar="c", chapter="The market"), beat(4, ["P9"], nar="d")]
    plan, rep = run(beats)
    assert [b["id"] for b in plan["beats"]] == ["b1", "b3", "b2", "b4"] and rep["reordered"] == 1
    assert [b.get("chapter") for b in plan["beats"]] == ["The lake", None, "The market", None]       # the titles stay at their places (slots 0 and 2)


def test_a_request_that_is_not_a_story_of_time_is_not_reordered():
    undated = [{"id": f"P{n}", "quality": "ok"} for n in range(1, 6)]
    plan, rep = run([beat(1, ["P3"]), beat(2, ["P1"]), beat(3, ["P5"]), beat(4, ["P2"])], undated)
    assert rep["chronological"] is False and rep["reordered"] == 0 and ids_of_plan(plan) == [["P3"], ["P1"], ["P5"], ["P2"]]


def test_a_plan_with_no_pictures_of_the_person_is_left_alone():
    plan = {"legit": True, "beats": [{"id": "b1", "narration": "x", "scene": {"type": "title", "props": {"text": "Hi"}}}]}
    rep = TP.apply(plan, [], None, None)
    assert rep["scenes"] == 0 and plan["beats"][0]["id"] == "b1"


def test_the_counts_of_every_repair_on_one_saved_plan():
    photos = PHOTOS + [ph(10, f"{DAY2}T10:20:00"), ph(11, f"{DAY2}T10:30:00")]
    beats = [beat(1, ["P1"], nar="Start."), beat(2, ["P2"], nar="Boat."), beat(3, ["P3"], nar="Boat."),                       # P3 is P2's moment again -> swapped for P4 (closest unused of the moment)
             beat(4, ["P6", "P5", "P9"], nar="Day two."),                                                                      # P9 is two moments from P5 and no photo of P5's moment is left: taken out
             beat(5, ["P8"], nar="Day three."), beat(6, ["P7"], nar="Back to day two."), beat(7, ["P10"], nar="End.")]         # b5 (day three) is before b6 (day two): b5 moves; b7 is the closing scene and stays
    plan, rep = run(beats, photos)
    assert (rep["repeat_swapped"], rep["repeat_dropped"], rep["repeat_kept"]) == (1, 0, 0)
    assert (rep["span_swapped"], rep["span_dropped"], rep["span_kept"]) == (0, 1, 0)
    assert (rep["reordered"], rep["reorder_kept_narration"]) == (1, 0)
    assert ids_of_plan(plan) == [["P1"], ["P2"], ["P4"], ["P6", "P5"], ["P7"], ["P8"], ["P10"]] and [b["id"] for b in plan["beats"]] == ["b1", "b2", "b3", "b4", "b6", "b5", "b7"]
    shown = [i for ids in ids_of_plan(plan) for i in ids]
    assert len(shown) == len(set(shown))                                                                                     # nothing twice


# ------------------------------------------------------------------------------------------------ 9. the pieces the apps and the library feed
def test_a_clip_asset_takes_the_library_time_and_drops_the_cut_time():
    from common import vidup
    lib = vidup._taken_fields({"taken": "2026-06-05T09:00:00", "tsrc": "gallery", "created": 1_795_000_000, "created_tag": "2026-11-18T10:00:00"})
    assert lib == {"taken": "2026-06-05T09:00:00", "taken_src": "gallery"}
    cut = vidup._taken_fields({"created": 1_795_000_000, "created_tag": "2026-11-18T10:30:00"})       # the clip was cut and sent at about the time of its container date (36 minutes before it was sent)
    assert cut == {}
    old = vidup._taken_fields({"created": 1_795_000_000, "created_tag": "2026-06-05T07:00:00"})
    assert old["taken"] == "2026-06-05T07:00:00" and old["taken_src"] == "container" and old["taken_utc"] is True
    assert vidup._taken_fields({"taken": "2026-06-05T07:00:00", "tsrc": "container", "tz": "+02:00", "created": 1})["taken"] == "2026-06-05T09:00:00"


def test_a_long_video_is_one_item_and_its_moments_stay_together_with_its_time():
    clips = [{"id": "V1", "duration": 6.0, "summary": "a", "moment": {"src": 1, "start": 0.0, "end": 6.0, "taken": "2026-06-05T15:00:00", "taken_src": "stored"}, "source_header": {"n": 1, "of": 1, "taken": "2026-06-05T15:00:00"}},
             {"id": "V2", "duration": 6.0, "summary": "b", "moment": {"src": 1, "start": 90.0, "end": 96.0, "taken": "2026-06-05T15:01:30", "taken_src": "stored"}}]
    photos = [ph(1, "2026-06-05T09:00:00"), ph(2, "2026-06-05T20:00:00")]
    tl = T.build(photos, clips)
    assert tl["order"] == ["P1", "V1", "V2", "P2"] and [g["ids"] for g in tl["groups"]] == [["P1"], ["V1", "V2"], ["P2"]]


def test_a_container_utc_moment_follows_the_zone_the_photos_agree_on():
    photos = [{"id": "P1", "taken": "2026-06-05T09:00:00", "taken_src": "exif", "taken_tz": "+02:00"}]
    clips = [{"id": "V1", "duration": 5.0, "taken": "2026-06-05T07:30:00", "taken_src": "container", "taken_utc": True}]
    tl = T.build(photos, clips)
    assert tl["by_id"]["V1"]["at"] == "2026-06-05T09:30:00" and tl["order"] == ["P1", "V1"]
    two = T.build(photos + [{"id": "P2", "taken": "2026-06-06T09:00:00", "taken_src": "exif", "taken_tz": "-05:00"}], clips)
    assert two["by_id"]["V1"]["at"] == "2026-06-05T07:30:00"                                       # two zones in play: nothing is guessed for the video


def test_the_knob_is_on_by_default_and_a_library_slot_keeps_where_its_time_came_from():
    from common import library, plans
    assert plans.KNOBS["timeline_order_on"][0] is True
    slot = library.valid_slot({"size": 1000, "sha256": "a" * 64, "taken": "2026-06-05T09:00:00", "src": "gallery", "tz": "+02:00", "name": "IMG_20260101_000000.jpg"})
    assert slot["taken"] == "2026-06-05T09:00:00" and slot["tsrc"] == "gallery" and slot["tz"] == "+02:00"
    only_name = library.valid_slot({"size": 1000, "sha256": "b" * 64, "name": "PXL_20260605_090000123.jpg"})
    assert only_name["taken"] == "2026-06-05T09:00:00" and only_name["tsrc"] == "name"


# ------------------------------------------------------------------------------------------------ 10. in the planner's assemble step, and the knob
WORDS = ["We reached the lake early and the water was calm and bright.", "Later we wandered through a quiet market full of small wooden stalls.", "The afternoon belonged to a slow lunch beside the old stone pier.",
         "A long walk along the shore followed under a wide pale sky.", "We stayed out until the evening light turned everything gold.", "Home again with a camera full of good pictures and tired feet."]


def assembled(options):
    from engine.v3 import prompts as P, stages
    r = stages.Run(calls=stages.Calls(None, stages.Ledger()), case=P.Case(), minutes=1.0, photos=copy.deepcopy(PHOTOS), options=options)
    raw = [{"narration": WORDS[n - 1], "scene": {"type": "image", "props": {"image_query": "x", "alt": "x", "photo": p}}} for n, p in enumerate(["P1", "P8", "P4", "P6", "P2", "P2"], start=1)]
    return stages.assemble(r, {"title": "T", "voices": {}}, copy.deepcopy(raw), 1.0)


def shown_photos(plan):
    return [i for b in plan["beats"] for i in TP.item_ids(b)]


def test_assemble_repairs_the_plan_in_code_and_reports_counts_only():
    plan, warns, _ = assembled({})
    rep = plan["timeline_report"]
    assert (rep["repeat_swapped"], rep["reordered"], rep["reorder_kept_narration"]) == (1, 1, 1)
    assert any("timeline: 2 repairs, 1 left as written" in w for w in warns)
    got = shown_photos(plan)
    assert len(got) == len(set(got)) == 9 and got.index("P4") < got.index("P6")                      # nothing twice, day one before day two
    assert got[1] == "P8"                                                                            # the scene whose narration says 'Later' is where the writer put it
    assert json.dumps(rep).count("P") == 0                                                           # counts, never content


def test_with_the_knob_off_the_plan_is_exactly_what_the_writer_made():
    plan, warns, _ = assembled({"timeline_off": True})
    assert "timeline_report" not in plan and not any("timeline" in w for w in warns)
    got = shown_photos(plan)
    assert got[:6] == ["P1", "P8", "P4", "P6", "P2", "P2"]                                          # repeat and wrong order untouched


def test_the_launcher_says_off_only_when_the_knob_is_off_and_never_takes_it_from_the_body(launcher):
    from common import plans
    body = {"prompt": "A short explainer about how black holes form", "target_minutes": 0.5}
    r = launcher.handler(_event(body={**body, "client_request_id": "r296-knob-on", "timeline_off": True}), None)
    assert r["statusCode"] == 202 and "timeline_off" not in json.loads(launcher.fake.calls[-1]["input"])      # on by default; a body cannot switch it off
    plans.set_config({"timeline_order_on": False})
    try:
        r = launcher.handler(_event(body={**body, "client_request_id": "r296-knob-off"}), None)
        assert r["statusCode"] == 202 and json.loads(launcher.fake.calls[-1]["input"])["timeline_off"] is True
    finally:
        plans.set_config(None)


# ------------------------------------------------------------------------------------------------ 11. undated videos are neutral (the owner's 5-minute video: 31 of 52 videos had no time)
def undated_clip(n, dur=6.0):
    return {"id": f"V{n}", "duration": dur, "summary": "a clip"}


def test_videos_with_no_time_do_not_make_a_dated_trip_undated_and_form_their_own_last_moment():
    photos = [ph(n, f"{DAY1}T{9 + n // 4:02d}:{(n * 7) % 60:02d}:00") for n in range(1, 9)]
    clips = [undated_clip(n) for n in range(1, 4)]
    tl = T.build(photos, clips)
    assert tl["dated_share"] == 1.0 and tl["n_dated"] == 8 and tl["n_items"] == 11
    last = tl["groups"][-1]
    assert last["day"] is None and last["ids"] == ["V1", "V2", "V3"] and "no capture time" in T.header(last) and all(tl["group_of"][v] == len(tl["groups"]) - 1 for v in ("V1", "V2", "V3"))
    assert [i for g in tl["groups"][:-1] for i in g["ids"]] == [f"P{n}" for n in range(1, 9)]


def test_an_undated_video_sits_by_the_dated_video_attached_before_it_not_by_a_photo():
    photos = [ph(1, f"{DAY1}T09:00:00"), ph(2, f"{DAY2}T09:00:00")]
    clips = [{"id": "V1", "duration": 6.0, "taken": f"{DAY1}T10:00:00", "taken_src": "stored"}, undated_clip(2), {"id": "V3", "duration": 6.0, "taken": f"{DAY2}T10:00:00", "taken_src": "stored"}]
    tl = T.build(photos, clips)
    assert tl["order"] == ["P1", "V1", "V2", "P2", "V3"]                                           # V2 follows V1 (its neighbour in the videos' list), whatever the photos are


def test_scenes_of_undated_pictures_are_never_moved_by_the_order_repair():
    clips = [undated_clip(n) for n in range(1, 4)]
    beats = [beat(1, ["P1"], nar="Start."), beat(2, clip="V1"), beat(3, ["P6"], nar="Day two."), beat(4, clip="V2"), beat(5, ["P4"], nar="Back at the lake."), beat(6, clip="V3"), beat(7, ["P8"], nar="End.")]
    plan, rep = run(beats, clips=clips)
    got = ids_of_plan(plan)
    assert got[1] == ["V1"] and got[3] == ["V2"] and got[5] == ["V3"]                              # the undated clips keep the places the writer gave them
    assert [i for ids in got for i in ids if i[0] == "P"] == ["P1", "P4", "P6", "P8"]              # the dated scenes around them are in time order


def test_the_check_of_one_scene_ignores_pictures_with_no_time():
    clips = [undated_clip(1)]
    plan, rep = run([beat(1, ["P1"]), {**beat(2, ["P8"]), "scene": {"type": "gallery", "props": {"photos": ["P8"], "user_clip": "V1"}}}], clips=clips)
    assert rep["span_swapped"] + rep["span_dropped"] + rep["span_kept"] == 0


# ------------------------------------------------------------------------------------------------ 12. the roads: a clip cut from a video of My media, a long video's time, the raw video's source
def test_a_clip_cut_from_a_my_media_video_gets_the_library_time_in_the_planner_assets(monkeypatch):
    import sf_launcher
    sent = 1_795_000_000
    rec = {"w": 1920, "h": 1080, "duration": 6.0, "audio_used": False, "mezz_key": "m.mp4", "src": "media", "src_lib": "0123456789abcdef", "created": sent, "created_tag": "2026-11-18T10:30:00", "summary": "waves", "lines": [], "transcript": ""}

    class S3:
        def copy_object(self, **kw):
            pass

        def put_object(self, **kw):
            pass
    monkeypatch.setattr(sf_launcher, "_s3", S3())
    for k in ("MEDIA_BUCKET", "VIDUP_BUCKET", "ASSETS_BUCKET"):
        monkeypatch.setenv(k, "b")
    monkeypatch.setattr(sf_launcher.vidup, "get_record", lambda u, c: dict(rec))
    monkeypatch.setattr(sf_launcher.vidup, "usable", lambda r: True)
    monkeypatch.setattr(sf_launcher.vidup, "claim_cost", lambda *a: False)
    monkeypatch.setattr(sf_launcher.library, "batch_get", lambda u, ids: {"0123456789abcdef": {"taken": "2026-06-05T09:00:00", "tsrc": "gallery"}})
    opts = {"video_assets": ["a" * 32]}
    bad, extra = sf_launcher.bring_video_clips("u", "vid-1", opts, "en")
    assert bad is None
    a = opts["video_assets"][0]
    assert a["taken"] == "2026-06-05T09:00:00" and a["taken_src"] == "gallery"                      # the library's time, not the cut's (the container said 2026-11-18, 36 minutes before it was sent)
    monkeypatch.setattr(sf_launcher.library, "batch_get", lambda u, ids: {})                          # the library has nothing: the cut's time is dropped, the clip has no time (and says so by having none)
    opts = {"video_assets": ["a" * 32]}
    sf_launcher.bring_video_clips("u", "vid-2", opts, "en")
    assert "taken" not in opts["video_assets"][0]


def test_a_raw_video_row_keeps_where_the_phone_said_its_time_came_from(monkeypatch):
    from common import library_video_raw as raw
    from common import video_meta
    assert raw._time_source({"src": "gallery", "tz": "+02:00"}) == ("gallery", "+02:00")
    assert raw._time_source({"src": "gps", "tz": "later"}) == (None, None)
    assert raw.capture_time({"taken": "2026-06-05T09:00:00"}, {"created": "2026-06-05T07:00:00"}) == "2026-06-05T09:00:00"       # what the phone sent wins over the container
    # R351 (commit e106f57c, 1 Dec 2026): the container's own time is time metadata, used only with the photo time/place consent (default OFF); without it, or with no account, the add time is used
    monkeypatch.setattr(video_meta, "allowed", lambda user: False)
    assert raw.capture_time({}, {"created": "2026-06-05T07:00:00"}, "u") is None
    assert raw.capture_time({}, {"created": "2026-06-05T07:00:00"}) is None
    monkeypatch.setattr(video_meta, "allowed", lambda user: True)
    assert raw.capture_time({}, {"created": "2026-06-05T07:00:00"}, "u") == "2026-06-05T07:00:00"                                  # with consent: the container's (UTC): the row says `tsrc: container` when it is stored


def test_a_long_video_carries_where_its_time_came_from_into_its_moments():
    from common import understand as U
    doc = {"header": {"duration_s": 60.0, "has_audio": False, "width": 1920, "height": 1080}, "moments": [{"id": "m1", "start_s": 0.0, "end_s": 6.0, "what_is_seen": "waves"}]}
    ms = U.moment_assets(1, 1, "src", doc, 1, sound=False, taken="2026-06-05T07:00:00", taken_meta={"src": "container", "tz": None})
    assert ms[0]["moment"]["taken"] == "2026-06-05T07:00:00" and ms[0]["moment"]["taken_src"] == "container" and "taken_tz" not in ms[0]["moment"]
    tl = T.build([ph(1, "2026-06-05T09:00:00")] + [], ms)
    assert tl["by_id"]["V1"]["utc"] is True and tl["by_id"]["V1"]["at"] == "2026-06-05T07:00:00"       # no zone anywhere: kept as UTC, flagged
    with_tz = [dict(ph(1, "2026-06-05T09:00:00"), taken_tz="+02:00")]
    assert T.build(with_tz, ms)["by_id"]["V1"]["at"] == "2026-06-05T09:00:00"                          # the photos' zone moves it to local time
