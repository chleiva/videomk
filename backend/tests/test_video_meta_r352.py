"""R352: a video's capture time and place from its container tags. Invented videos made by ffmpeg in the test (a made-up trip: Rome and Zermatt); no model, no AWS."""
import shutil
import subprocess

import pytest

from common import ffmpeg_tools, library_video_raw as raw, timeline as T, understand, video_meta as VM, vidup_media as M

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg needed")


def make(tmp_path, name, meta, movflags=None):
    out = tmp_path / name
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=10:d=1", "-pix_fmt", "yuv420p"]
    if movflags:
        cmd += ["-movflags", movflags]
    for k, v in meta.items():
        cmd += ["-metadata", f"{k}={v}"]
    subprocess.run(cmd + [str(out)], check=True)
    return str(out)


def test_iso6709_forms():
    assert VM.parse_iso6709("+41.9028+012.4964/") == (41.9028, 12.4964)
    assert VM.parse_iso6709("+46.0207+007.7491+1608.000/") == (46.0207, 7.7491)
    assert VM.parse_iso6709("-33.8688+151.2093/") == (-33.8688, 151.2093)
    for bad in (None, "", "garbage", "+91.0000+010.0000/", "+00.0000+000.0000/"):
        assert VM.parse_iso6709(bad) is None


def test_android_style_location_and_utc_time(tmp_path):
    f = make(tmp_path, "a.mp4", {"creation_time": "2026-07-04T13:12:00Z", "location": "+41.9028+012.4964/"})
    info = M.probe(f)
    assert info["tags"]["lat"] == 41.9 and info["tags"]["lon"] == 12.5   # rounded to 2 decimals (about 1 km), like a photo
    assert info["created"].startswith("2026-07-04T13:12:00")


def test_iphone_style_local_time_and_quicktime_location(tmp_path):
    f = make(tmp_path, "i.mov", {"com.apple.quicktime.location.ISO6709": "+46.0207+007.7491+1608.000/", "com.apple.quicktime.creationdate": "2026-07-05T09:30:00+0200"}, "use_metadata_tags")
    t = M.probe(f)["tags"]
    assert (t["lat"], t["lon"]) == (46.02, 7.75)
    c = VM.capture(t)
    assert c == {"container": "2026-07-05T07:30:00", "tz": "+02:00"}   # UTC plus the zone, the library's container convention
    s = T.stamp({**c}, now=1_795_000_000.0 + 86400 * 400)
    assert s["at"] == "2026-07-05T09:30:00" and s["tz"] == "+02:00" and not s["utc"]   # the wall clock the person saw


def test_ffmpeg_text_path_reads_the_same_tags(tmp_path):
    """The Lambda layer has no ffprobe: the `ffmpeg -i` text must give the same answer."""
    f = make(tmp_path, "t.mov", {"com.apple.quicktime.location.ISO6709": "+41.9028+012.4964/", "location": "+41.9028+012.4964/", "creation_time": "2026-07-04T13:12:00Z"}, "use_metadata_tags")
    text = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", f], capture_output=True).stderr.decode()
    assert ffmpeg_tools.parse_ffmpeg_text(text)["tags"]["lat"] == 41.9
    # the stream's own Metadata block must not be taken for the container's
    assert "handler_name" not in VM.tags_from_text(text)


def test_no_tags_no_place(tmp_path):
    f = make(tmp_path, "n.mp4", {})
    assert "lat" not in M.probe(f)["tags"]


def test_copy_keeps_location_and_a_reencode_does_too(tmp_path):
    """What the server's own steps do to a file must not lose the place (evidence for the audit): stream copy and a default re-encode both keep `location`."""
    f = make(tmp_path, "k.mov", {"location": "+41.9028+012.4964/"})
    for name, args in (("copy.mp4", ["-c", "copy"]), ("enc.mp4", ["-c:v", "libx264"])):
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", f, *args, str(tmp_path / name)], check=True)
        assert M.probe(str(tmp_path / name))["tags"].get("lat") == 41.9, name
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", f, "-map_metadata", "-1", "-c", "copy", str(tmp_path / "strip.mp4")], check=True)
    assert "lat" not in M.probe(str(tmp_path / "strip.mp4"))["tags"]


def test_capture_time_prefers_local_container_time_over_utc():
    facts = {"created": "2026-07-04T13:12:00.000000Z", "tags": {"local": "2026-07-04T15:12:00+0200"}}
    assert raw.capture_time({}, facts) == "2026-07-04T13:12:00"   # stored as UTC; mark_ready stores tz +02:00 beside it, so the timeline shows 15:12
    assert raw.capture_time({"taken": "2026-01-01T10:00:00"}, facts) == "2026-01-01T10:00:00"   # the phone's own time still wins
    assert raw.capture_time({}, {"created": "2026-07-04T13:12:00Z", "tags": {}}) == "2026-07-04T13:12:00"   # the old behaviour


def test_place_named_like_a_photo_and_gated_by_consent(monkeypatch):
    facts = {"tags": {"lat": 41.9, "lon": 12.5}}
    got = raw.capture_place("u" * 8, {}, facts)
    assert got.get("pl") and "Rome" in got["pl"]
    assert "lat" not in got and "lon" not in got   # coordinates are never stored
    monkeypatch.setattr(VM, "allowed", lambda user: False)   # no consent: the place is dropped on the server
    assert raw.capture_place("u" * 8, {}, facts) == {}
    monkeypatch.setattr(VM, "allowed", lambda user: True)
    assert raw.capture_place("u" * 8, {"pl": "Paris, France"}, facts) == {}   # a place the phone already sent stays


def test_place_reaches_the_planner_asset_and_the_timeline():
    doc = {"header": {"width": 320, "height": 240, "has_audio": False}, "moments": [{"id": "m1", "start_s": 0, "end_s": 3}]}
    a = understand.moment_assets(1, 1, "x", doc, 1, sound=False, taken="2026-07-04T15:12:00", taken_meta={"src": "container", "tz": "+02:00", "where": "Rome, Italy"})[0]
    assert a["where"] == "Rome, Italy"
    assert T.item_of(a, kind="video", idx=0)["where"] == "Rome, Italy"


def test_slot_place_from_the_phone_rounded_named_and_gated(monkeypatch):
    got = raw.slot_place("u" * 8, {"lat": 41.90283, "lon": 12.49641})
    assert "Rome" in got["pl"]
    assert raw.slot_place("u" * 8, {"lat": 41.9}) == {} and raw.slot_place("u" * 8, {"lat": 999, "lon": 1}) == {}   # one number, or out of range: no place, no error
    monkeypatch.setattr(VM, "allowed", lambda user: False)
    assert raw.slot_place("u" * 8, {"lat": 41.9, "lon": 12.5}) == {}   # no consent: dropped on the server


def test_clip_asset_carries_the_place():
    from common import vidup
    rec = {"id": "c", "w": 320, "h": 240, "duration": 3.0, "pl": "Rome, Italy"}
    assert vidup.assets_for_plan([rec])[0]["where"] == "Rome, Italy"


@pytest.fixture(autouse=True)
def _consent_given_r351(monkeypatch):
    """R351: video_meta.allowed is the photo time/place consent (default OFF). These tests are about what is read from the file WITH it; tests/test_consents_r351.py proves the refusal with the real consent store."""
    monkeypatch.setattr(VM, "allowed", lambda user: True)
