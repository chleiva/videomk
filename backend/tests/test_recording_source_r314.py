"""R314, the fix after the first live render (QA, 1 Dec 2026): every recording chunk failed in 0.2 s on the arm64 render functions with
`[tcp] Failed to resolve hostname <bucket>.s3.<region>.amazonaws.com: System error` (the layer's static ffmpeg cannot look a host name up there), and the error text put part of the signed
link into the log.

Deterministic: no AWS, no network beyond 127.0.0.1, no model. The sources are synthetic (a test pattern and a tone made by ffmpeg); the "S3" is a stand-in over local files.

What is proved here:
  * the render functions never hand ffmpeg a host name: a small original is a file in /tmp, a large one is read through an address on 127.0.0.1 behind which Python does ranged reads;
  * that address serves exactly the bytes asked for (whole, open range, closed range, last bytes, past the end), to ffmpeg too: a chunk cut through it is byte for byte the chunk cut from
    the file, for a file whose index lies at its END, and only part of a long file is read;
  * a failed read fails the chunk (never wrong bytes), and the error names no link;
  * no error text and no log line of the recording path carries a signed link, a part of one, or the person's id in a media path, also when ffmpeg times out.
"""
import hashlib
import http.client
import logging
import os
import stat
import subprocess

import pytest

from engine import media
from engine import recording_render as rr
from engine import recording_source as rs
from tests.recording_fakes import FakeS3

FF = media.ffmpeg_bin()
W, H = 360, 640
USER = "0a1b2c3d-1111-2222-3333-444455556666"
KEY = f"v/{USER}/0123456789abcdef/original.mp4"
HOST = "videomk-qa-media-123456789012.s3.eu-west-1.amazonaws.com"
SIGNED = (f"https://{HOST}/{KEY}?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=ASIAEXAMPLEEXAMPLE%2F20261201%2Feu-west-1%2Fs3%2Faws4_request&X-Amz-Date=20261201T141500Z"
          "&X-Amz-Expires=3600&X-Amz-SignedHeaders=host&X-Amz-Security-Token=IQoJb3JpZ2luX2VjEXAMPLETOKENEXAMPLETOKEN&X-Amz-Signature=0123abcd4567ef890123abcd4567ef890123abcd4567ef890123abcd4567ef89")
SECRETS = ("X-Amz-Signature", "0123abcd4567ef89", "X-Amz-Credential", "ASIAEXAMPLE", "IQoJb3JpZ2luX2VjEXAMPLE", USER, "0123456789abcdef/original")


def _sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    """30 s, 360x640, a moving test pattern and a tone; written the way a phone writes it: the index (moov) at the END of the file, so reading it means seeking."""
    p = str(tmp_path_factory.mktemp("recsrc") / "clip.mp4")
    subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=s={W}x{H}:r=30:d=30", "-f", "lavfi", "-i", "sine=f=330:d=30", "-c:v", "libx264", "-preset", "ultrafast",
                    "-b:v", "1500k", "-pix_fmt", "yuv420p", "-g", "30", "-c:a", "aac", "-b:a", "96k", p], check=True, capture_output=True)
    with open(p, "rb") as fh:
        data = fh.read()
    assert data.index(b"moov") > data.index(b"mdat")   # the index is after the pictures
    return p


@pytest.fixture
def win():
    w = rs.RangeServer()
    yield w
    w.close()


def _props(start=12.0, frames=60):
    return {"src": "R1", "src_start": start, "frames": frames, "fit": "fill"}


def _get(url, rng=None, method="GET"):
    host, path = url[len("http://"):].split("/", 1)
    c = http.client.HTTPConnection(host, timeout=10)
    c.request(method, "/" + path, headers={"Range": rng} if rng else {})
    r = c.getresponse()
    body = r.read()
    c.close()
    return r.status, dict((k.lower(), v) for k, v in r.getheaders()), body


# ============================================================================= 1. nothing signed in a text
def test_a_signed_link_and_every_piece_of_one_is_removed_from_a_text():
    live = (f"[tcp @ 0xaaaae6a0] Failed to resolve hostname {HOST}: System error\n[in#0 @ 0xaaaae5f0] Error opening input: Input/output error\nError opening input file {SIGNED}.\n"
            "Error opening input files: Input/output error")
    out = rs.redact(live)
    assert not [s for s in SECRETS if s in out], out
    assert "Failed to resolve hostname" in out and f"https://{HOST}/[link removed]" in out and "Error opening input files" in out   # what went wrong is still readable
    for cut in (SIGNED[40:], SIGNED[-90:], "…" + SIGNED[len(SIGNED) // 2:], SIGNED.replace("https://", "")):        # a text shortened in the middle of a link
        assert not [s for s in SECRETS if s in rs.redact("Error opening input file " + cut)], cut
    assert rs.redact(f"no such key {KEY} in the bucket") == "no such key v/[person]/[item] in the bucket"
    assert rs.redact(f"v/{USER}/0123456789abcdef.mp4") == "v/[person]/[item]"
    assert rs.redact("http://127.0.0.1:43211/" + "A" * 32 + ".mp4: Connection refused") == "http://127.0.0.1:43211/[local].mp4: Connection refused"
    plain = "[libx264 @ 0x1] frame= 300 fps= 30 q=20.0 size= 1024kB time=00:00:10.00 Conversion failed! (1920x1080, yuv420p, a/b ratio 16:9)"
    assert rs.redact(plain) == plain and rs.redact(None) == "" and rs.redact("") == ""


def test_the_text_is_redacted_before_it_is_shortened():
    long = "x" * 350 + " " + SIGNED + " " + "y" * 900 + " tail " + SIGNED[:260]
    out = rs.excerpt(long)
    assert len(out) < 900 and " [...] " in out and not [s for s in SECRETS if s in out]


@pytest.fixture
def failing_ffmpeg(tmp_path, monkeypatch):
    """An ffmpeg that fails the way the live one did: it names the host it could not find and repeats its whole command line (the signed link in it) on stderr."""
    p = tmp_path / "ffmpeg-fails"
    p.write_text(f'#!/bin/sh\ncat >/dev/null 2>&1 &\necho "[tcp @ 0x1] Failed to resolve hostname {HOST}: System error" >&2\necho "Error opening input file $*" >&2\nexit 1\n')
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(media, "ffmpeg_bin", lambda: str(p))
    return str(p)


def test_no_error_of_the_recording_path_carries_the_link(failing_ffmpeg, tmp_path, caplog):
    out = str(tmp_path / "o.ts")
    errors = []
    with pytest.raises(RuntimeError) as e:
        rr._run(rr.segment_command(SIGNED, out, _props(), (W, H), tags={"range": "tv", "colorspace": "bt709", "color_primaries": "bt709", "color_trc": "bt709"}))
    errors.append(str(e.value))
    assert "ffmpeg recording segment failed" in errors[0] and "Failed to resolve hostname" in errors[0]     # a clear message: what failed and why
    with pytest.raises(RuntimeError) as e:
        rr._ff([failing_ffmpeg, "-i", SIGNED, "-f", "null", "-"], 30, "recording audio cut")
    errors.append(str(e.value))
    with pytest.raises(RuntimeError) as e:
        rr.cover_art({"scenes": [{"props": _props()}], "width": W, "height": H, "duration": 20.0, "fps": 30}, SIGNED)
    errors.append(str(e.value))
    with caplog.at_level(logging.DEBUG):
        assert rr.probe(SIGNED) is None and rr.measure_loudness(SIGNED, -16.0) is None
    for text in errors + [r.getMessage() + str(r.exc_text or "") for r in caplog.records] + [caplog.text]:
        assert not [s for s in SECRETS if s in text], text


def test_a_timeout_names_no_link(tmp_path, monkeypatch, caplog):
    p = tmp_path / "ffmpeg-hangs"
    p.write_text("#!/bin/sh\nexec sleep 30\n")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(media, "ffmpeg_bin", lambda: str(p))
    texts = []
    with pytest.raises(RuntimeError) as e:
        rr._ff([str(p), "-i", SIGNED], 1, "recording audio cut")
    texts.append(str(e.value) + repr(e.value.__cause__) + repr(e.value.__context__ if not e.value.__suppress_context__ else None))
    with pytest.raises(RuntimeError) as e:
        rr.cover_art({"scenes": [{"props": _props()}], "width": W, "height": H, "duration": 20.0, "fps": 30}, SIGNED, timeout=1)
    texts.append(str(e.value) + repr(e.value.__cause__) + repr(e.value.__context__ if not e.value.__suppress_context__ else None))
    with pytest.raises(RuntimeError) as e:
        rr._run([str(p), "-i", SIGNED], timeout=1)
    texts.append(str(e.value))
    with caplog.at_level(logging.DEBUG):
        assert rr.probe(SIGNED, timeout=1) is None
    assert "ran past 1 s" in texts[0] and "ran past 1 s" in texts[1] and "ran past 1 s" in texts[2]
    for text in texts + [caplog.text]:
        assert not [s for s in SECRETS if s in text], text


# ============================================================================= 2. the window on 127.0.0.1
def test_the_window_serves_exactly_the_bytes_asked_for(win, clip):
    with open(clip, "rb") as fh:
        data = fh.read()
    n = len(data)
    url = win.add(rs.file_reader(clip), n, ".mp4")
    assert url.startswith(f"http://127.0.0.1:{win.port}/") and url.endswith(".mp4") and win.httpd.server_address[0] == "127.0.0.1"   # the loopback address only
    st, hd, body = _get(url)
    assert st == 200 and body == data and hd["accept-ranges"] == "bytes" and int(hd["content-length"]) == n
    st, hd, body = _get(url, "bytes=1000-")
    assert st == 206 and body == data[1000:] and hd["content-range"] == f"bytes 1000-{n - 1}/{n}"
    st, hd, body = _get(url, "bytes=5-104")
    assert st == 206 and body == data[5:105] and hd["content-range"] == f"bytes 5-104/{n}" and hd["content-length"] == "100"
    st, hd, body = _get(url, f"bytes={n - 10}-{n + 5000}")
    assert st == 206 and body == data[-10:]
    st, hd, body = _get(url, "bytes=-64")
    assert st == 206 and body == data[-64:]
    st, hd, body = _get(url, f"bytes={n}-")
    assert st == 416 and hd["content-range"] == f"bytes */{n}" and body == b""
    assert _get(url, "bytes=9-3")[0] == 416 and _get(url, "lines=1-2")[0] == 416
    st, hd, body = _get(url, method="HEAD")
    assert st == 200 and body == b"" and int(hd["content-length"]) == n
    assert _get(url[:-8] + "XXXX.mp4")[0] == 404 and _get(f"http://127.0.0.1:{win.port}/")[0] == 404        # an address is its token
    win.remove(url)
    assert _get(url)[0] == 404


def test_ffmpeg_cuts_the_same_chunk_through_the_window_as_from_the_file(win, clip, tmp_path, monkeypatch):
    monkeypatch.setattr(rs, "FIRST_BLOCK", 16 * 1024)
    monkeypatch.setattr(rs, "MAX_BLOCK", 64 * 1024)
    size = os.path.getsize(clip)
    url = win.add(rs.file_reader(clip), size)
    args = rr.input_args(url)
    assert args[:2] == ["-protocol_whitelist", "http,tcp"] and "-rw_timeout" in args and "-ca_file" not in args and rr.input_args(clip) == []
    a, b = str(tmp_path / "file.ts"), str(tmp_path / "window.ts")
    props = _props(start=2.0, frames=45)
    rr._run(rr.segment_command(clip, a, props, (W, H)))
    rr._run(rr.segment_command(url, b, props, (W, H)))
    assert os.path.getsize(a) > 10000 and _sha(a) == _sha(b)                         # the very same segment, although the index of the file is at its end (ffmpeg had to seek)
    assert win.errors == 0 and 0 < win.served < 0.6 * size                           # 1.5 s near the start of 30 s: the index and the part that is needed, not the file
    got = rr.probe(url)
    assert got and (got["w"], got["h"], got["has_audio"]) == (W, H, True) and abs(got["duration"] - 30.0) < 0.1


def test_a_whole_chunk_with_captions_is_the_same_through_the_window(win, clip, tmp_path):
    plan = {"kind": "recording", "title": "A neutral title", "theme": "midnight", "frame": {"aspect": "9:16", "resolution": "720p"},
            "sources": [{"id": "R1", "s3": {"bucket": "-", "key": "-"}, "duration": 30.0, "w": W, "h": H, "rotation": 0, "has_audio": True}],
            "spine": [{"src": "R1", "src_start": 0.0, "src_end": 30.0, "out_start": 0.0, "out_end": 30.0}],
            "layers": {"captions": {"language": "en", "from": "translation", "cues": [{"t0": 10.3, "t1": 13.5, "text": "A neutral line of test words for the strip."}]}}}
    tl = rr.build_timeline(plan, video_id="v", width=720, height=1280, frame=plan["frame"])
    tl["frame"] = plan["frame"]
    ct = rr.chunk_timeline(tl, 1, 2)                                                  # the second chunk: 10 s to 20 s of the file
    n = int(ct["scenes"][0]["props"]["frames"])
    a, b = str(tmp_path / "file.ts"), str(tmp_path / "window.ts")
    ia = rr.render_chunk(ct, 0, n, a, source=clip)
    ib = rr.render_chunk(ct, 0, n, b, source=win.add(rs.file_reader(clip), os.path.getsize(clip)))
    assert ia == ib and ia["frames"] == 300 and ia["caption_states"] > 0 and _sha(a) == _sha(b) and win.errors == 0


def test_a_read_that_fails_fails_the_chunk_and_never_gives_wrong_bytes(win, clip, tmp_path, monkeypatch):
    monkeypatch.setattr(rs, "FIRST_BLOCK", 16 * 1024)
    monkeypatch.setattr(rs, "MAX_BLOCK", 64 * 1024)
    monkeypatch.setattr(rs.time, "sleep", lambda s: None)
    good, calls = rs.file_reader(clip), []

    def flaky(a, b):   # every read fails once, then answers: the window tries again
        calls.append((a, b))
        if calls.count((a, b)) == 1:
            raise ConnectionError("reset")
        return good(a, b)
    out = str(tmp_path / "ok.ts")
    ref = str(tmp_path / "ref.ts")
    rr._run(rr.segment_command(clip, ref, _props(2.0, 30), (W, H)))
    rr._run(rr.segment_command(win.add(flaky, os.path.getsize(clip)), out, _props(2.0, 30), (W, H)))
    assert _sha(out) == _sha(ref) and win.errors == 0

    def broken(a, b):   # S3 keeps failing, and its error text names the link
        raise IOError(f"could not read {SIGNED}")
    with pytest.raises(RuntimeError) as e:
        rr._run(rr.segment_command(win.add(broken, os.path.getsize(clip)), str(tmp_path / "bad.ts"), _props(2.0, 30), (W, H)))
    assert "ffmpeg recording segment failed" in str(e.value) and win.errors >= 1
    assert not [s for s in SECRETS if s in str(e.value) + win.last_error]

    def short(a, b):   # fewer bytes than asked for
        return good(a, b)[:-1]
    with pytest.raises(RuntimeError):
        rr._run(rr.segment_command(win.add(short, os.path.getsize(clip)), str(tmp_path / "bad2.ts"), _props(2.0, 30), (W, H)))


def test_the_s3_reader_asks_for_the_range_of_the_same_version(clip):
    s3 = FakeS3({("b", "k.mp4"): clip})
    with open(clip, "rb") as fh:
        data = fh.read()
    assert rs.s3_reader(s3, "b", "k.mp4", '"tag"')(100, 299) == data[100:300]
    assert s3.calls == [("get", "b", "k.mp4", "bytes=100-299", {"IfMatch": '"tag"'})]


# ============================================================================= 3. which way a source is read
@pytest.fixture
def place(tmp_path, monkeypatch, clip):
    monkeypatch.setenv("RECORDING_CACHE_DIR", str(tmp_path / "recsrc"))
    monkeypatch.setenv("MEDIA_BUCKET", "media-bucket")
    monkeypatch.setattr(rs, "_open", {})
    other = str(tmp_path / "other.mov")
    with open(clip, "rb") as fh, open(other, "wb") as out:
        out.write(fh.read()[:200000])
    return FakeS3({("media-bucket", KEY): clip, ("media-bucket", f"v/{USER}/fedcba9876543210/original.mov"): other})


def test_a_small_original_is_a_file_in_tmp_copied_once(place, clip, tmp_path):
    got = rs.open_source(place, "media-bucket", KEY)
    assert got["how"] == "file" and got["bytes"] == os.path.getsize(clip) and os.path.dirname(got["src"]) == str(tmp_path / "recsrc") and got["src"].endswith(".mp4")
    assert _sha(got["src"]) == _sha(clip) and USER not in got["src"] and "0123456789abcdef" not in got["src"]          # the name says nothing about whose it is
    assert rs.open_source(place, "media-bucket", KEY)["src"] == got["src"]                                              # the cover, a second try: the copy is found
    assert [c[0] for c in place.calls] == ["head", "download", "head"]
    nxt = rs.open_source(place, "media-bucket", f"v/{USER}/fedcba9876543210/original.mov")
    assert nxt["how"] == "file" and nxt["src"].endswith(".mov") and os.listdir(str(tmp_path / "recsrc")) == [os.path.basename(nxt["src"])]   # one original at a time
    assert not rr.is_url(nxt["src"]) and rr.input_args(nxt["src"]) == []


def test_an_original_that_does_not_fit_is_read_through_the_window(place, clip, tmp_path, monkeypatch):
    size = os.path.getsize(clip)
    monkeypatch.setattr(rs, "FILE_MAX_BYTES", size - 1)
    got = rs.open_source(place, "media-bucket", KEY)
    assert got["how"] == "window" and rs.is_loopback(got["src"]) and got["bytes"] == size and not os.path.exists(str(tmp_path / "recsrc"))   # nothing written to disk
    assert rs.open_source(place, "media-bucket", KEY)["src"] == got["src"]                                              # the same address for the same file
    out, ref = str(tmp_path / "w.ts"), str(tmp_path / "f.ts")
    rr._run(rr.segment_command(got["src"], out, _props(20.0, 30), (W, H)))
    rr._run(rr.segment_command(clip, ref, _props(20.0, 30), (W, H)))
    assert _sha(out) == _sha(ref)
    gets = [c for c in place.calls if c[0] == "get"]
    assert gets and all(c[4].get("IfMatch") for c in gets) and not [c for c in place.calls if c[0] == "download"]
    rs.window().remove(got["src"])
    # no room beside it in /tmp (a 1 GB disk that is nearly full): the window again, and nothing is removed for a file that will not fit anyway
    monkeypatch.setattr(rs, "FILE_MAX_BYTES", 600 * rs.MB)
    monkeypatch.setattr(rs, "_free", lambda p: size + rs.FILE_RESERVE_BYTES - 1)
    monkeypatch.setattr(rs, "_open", {})
    assert rs.open_source(place, "media-bucket", KEY)["how"] == "window"
    monkeypatch.setattr(rs, "_free", lambda p: size + rs.FILE_RESERVE_BYTES)
    assert rs.open_source(place, "media-bucket", KEY)["how"] == "file"


def test_the_size_rule():
    assert rs.FILE_MAX_BYTES == 600 * rs.MB and rs.FILE_RESERVE_BYTES == 300 * rs.MB                                  # of the 1024 MB the render functions have in /tmp
    assert rs.fits(100 * rs.MB, 1000 * rs.MB) and rs.fits(600 * rs.MB, 900 * rs.MB) and not rs.fits(600 * rs.MB + 1, 5000 * rs.MB)
    assert not rs.fits(600 * rs.MB, 899 * rs.MB) and rs.fits(600 * rs.MB, 400 * rs.MB, held=500 * rs.MB) and not rs.fits(0, 1000 * rs.MB)


def test_a_copy_that_stops_half_way_is_never_read(place, tmp_path):
    def stops(Bucket, Key, Filename, **kw):
        with open(Filename, "wb") as fh:
            fh.write(b"half")
        raise ConnectionError("reset")
    place.download_file = stops
    with pytest.raises(ConnectionError):
        rs.open_source(place, "media-bucket", KEY)
    assert os.listdir(str(tmp_path / "recsrc")) == []

    def wrong_size(Bucket, Key, Filename, **kw):   # the object was replaced while it was copied
        with open(Filename, "wb") as fh:
            fh.write(b"another file")
    place.download_file = wrong_size
    with pytest.raises(IOError):
        rs.open_source(place, "media-bucket", KEY)
    assert os.listdir(str(tmp_path / "recsrc")) == []


# ============================================================================= 4. the render functions
def test_the_render_function_never_hands_ffmpeg_a_host_name(place, clip, monkeypatch):
    from engine import awsio
    from engine.handlers import audio_handler, render_chunk_handler, timeline_handler
    monkeypatch.setattr(awsio, "s3", lambda: place)
    monkeypatch.setattr(awsio, "presign", lambda *a, **k: (_ for _ in ()).throw(AssertionError("a render function made a signed link")))
    src = {"id": "R1", "s3": {"bucket": "media-bucket", "key": KEY}}
    where = render_chunk_handler.make_recording_source("vid")(src)
    assert os.path.isfile(where) and _sha(where) == _sha(clip)
    monkeypatch.setattr(rs, "FILE_MAX_BYTES", 1000)
    where = render_chunk_handler.make_recording_source("vid")(src)
    assert where.startswith("http://127.0.0.1:") and "amazonaws" not in where
    with pytest.raises(rr.RecordingError):                                                       # the place is still checked first
        render_chunk_handler.make_recording_source("vid")({"id": "R1", "s3": {"bucket": "media-bucket", "key": f"v/{USER}/0123456789abcdef/poster.jpg"}})
    code = open(render_chunk_handler.__file__, encoding="utf-8").read()
    assert "source_url" not in code and code.count("source_local(") == 2                         # the chunk and the cover
    # the x86 steps (their ffmpeg reads the link: the live check proved the audio step) are as they were
    assert "source_url" in open(audio_handler.__file__, encoding="utf-8").read() and "source_url" in open(timeline_handler.__file__, encoding="utf-8").read()


def test_the_self_check_proves_the_window_on_the_functions_own_ffmpeg(monkeypatch):
    monkeypatch.setattr(rr, "_selftest_dns", lambda timeout=8: False)                           # what the arm64 functions answer; it is information, the render path does not need it
    res = rr.selftest(seconds=2.0, src_size=(360, 640), out=("9:16", "720p"))
    assert res["ok"] is True and res["ffmpeg_dns"] is False
    w = res["window"]
    assert w["ok"] is True and w["same_segment"] is True and w["errors"] == 0 and 0 < w["bytes"] and w["of"] > 0
    monkeypatch.setattr(rr, "_selftest_window", lambda *a, **k: {"ok": False, "error": "Connection refused"})
    assert rr.selftest(seconds=2.0, src_size=(360, 640), out=("9:16", "720p"))["ok"] is False   # a function whose ffmpeg cannot reach 127.0.0.1 does not pass
