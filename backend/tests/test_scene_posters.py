"""R260: a small and a large poster of every scene of a finished video, for the editor's scene list (engine/scene_posters.py).

Real ffmpeg on a tiny test video whose scenes are solid colours (so a poster that came from the wrong second is caught by its colour), fake S3 (moto), no model, no spend."""
import json
import os
import subprocess

import boto3
import pytest
from moto import mock_aws
from PIL import Image

from engine import awsio, media, scene_posters as sp
from engine.handlers import editor_get
from tests.test_engine_e2e import api_event, env, generated, _apply_and_get_state, run_tail  # noqa: F401  (fixtures of the end-to-end suite: a real generated video)

USER, VID, BUCKET = "u1", "vid9", "videomk.com"
COLORS = [(220, 30, 30), (30, 200, 40), (40, 60, 230), (230, 210, 20), (200, 40, 200)]


def _scene(i, start, dur, kind="title", cues=None, props=None):
    return {"id": f"b{i:07d}", "type": kind, "start": start, "duration": dur, "props": props or {"title": f"T{i}"}, "words": [["a", 0.4, 0.8]], "transition": "fade", "cues": cues or []}


def _tl(kinds=("title", "image", "clip", "gallery", "bullets"), dur=3.0, w=640, h=360):
    scenes = [_scene(i, i * dur, dur, k, cues=[0.5, 1.2] if k == "bullets" else []) for i, k in enumerate(kinds)]
    return {"fps": 30, "width": w, "height": h, "theme": "midnight", "captions": True, "language": "en", "duration": dur * len(kinds), "scenes": scenes}


def _video(path, tl, colors=COLORS):
    """One solid colour per scene, exactly as long as the scene: the colour at a scene's poster time says which scene it came from."""
    w, h = tl["width"], tl["height"]
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    for sc, c in zip(tl["scenes"], colors):
        cmd += ["-f", "lavfi", "-i", f"color=c=0x{c[0]:02x}{c[1]:02x}{c[2]:02x}:s={w}x{h}:d={sc['duration']}:r=30"]
    n = len(tl["scenes"])
    cmd += ["-filter_complex", "".join(f"[{i}:v]" for i in range(n)) + f"concat=n={n}:v=1:a=0[v]", "-map", "[v]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-g", "30", "-movflags", "+faststart", path]
    subprocess.run(cmd, check=True)
    return path


def _near(px, c, tol=40):
    return all(abs(a - b) <= tol for a, b in zip(px, c))


@pytest.fixture
def s3(monkeypatch):
    monkeypatch.setenv("ASSETS_BUCKET", BUCKET)
    monkeypatch.setattr(awsio, "_s3", None)
    with mock_aws():
        c = boto3.client("s3", region_name="us-west-2")
        c.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
        monkeypatch.setattr(awsio, "_s3", c)
        yield c
    monkeypatch.setattr(awsio, "_s3", None)


def _keys(c):
    return sorted(o["Key"] for o in c.list_objects_v2(Bucket=BUCKET).get("Contents", []))


def _image(c, key):
    import io
    return Image.open(io.BytesIO(c.get_object(Bucket=BUCKET, Key=key)["Body"].read()))


# ---------------------------------------------------------------- where in a scene the frame is taken
def test_poster_time_per_scene_kind():
    d = 9.0
    t = lambda kind, **k: sp.rel_time(_scene(0, 0, d, kind, **k))   # noqa: E731
    assert t("clip") == pytest.approx(2.7) and t("gallery") == pytest.approx(2.7)   # moving footage and the first photo: early, before the next shot
    assert t("image") == pytest.approx(3.6)                                          # a photo with a slow move: 40 percent in
    assert t("title") == pytest.approx(3.6)                                          # no cues: 40 percent in
    assert t("bullets", cues=[0.5, 2.0, 5.0]) == pytest.approx(6.3)                  # drawn in by cues: just after the last one
    assert t("bullets", cues=[0.5, 8.9]) == pytest.approx(d - 0.6)                   # a late cue never takes the frame into the crossfade to the next scene
    assert t("whiteboard") == pytest.approx(6.75) and t("presenter") == pytest.approx(3.6)
    short = sp.rel_time(_scene(0, 0, 2.8, "clip"))
    assert 0.8 <= short <= 2.8 - 0.6                                                  # a short scene: at least 0.8 s in, never in the last 0.6 s
    for kind in ("title", "bullets", "chart", "image", "clip", "gallery", "stat", "quote", "diagram", "timeline", "vector_scene", "unknown_element"):
        for dur in (0.5, 1.0, 2.8, 4.0, 12.0, 60.0):
            r = sp.rel_time(_scene(0, 0, dur, kind, cues=[0.3, dur * 2, "x", -1]))   # hostile cues are ignored
            assert 0.0 <= r < dur


def test_signature_follows_the_picture_not_the_position():
    tl = _tl()
    a = sp.signature(tl, tl["scenes"][1])
    moved = json.loads(json.dumps(tl))
    moved["scenes"][1]["start"] += 7.0                                # the scene sits later in the video: the same picture
    assert sp.signature(moved, moved["scenes"][1]) == a
    for change in ({"props": {"title": "other"}}, {"duration": 4.0}, {"words": [["b", 0.1, 0.2]]}, {"type": "clip"}):
        other = json.loads(json.dumps(tl))
        other["scenes"][1].update(change)
        assert sp.signature(other, other["scenes"][1]) != a, change
    dark = {**tl, "theme": "sunrise"}
    assert sp.signature(dark, dark["scenes"][1]) != a                 # a look change redraws every scene


# ---------------------------------------------------------------- making them
def test_each_poster_is_cut_from_inside_its_own_scene_in_two_sizes(s3, tmp_path):
    tl = _tl()
    mp4 = _video(str(tmp_path / "v.mp4"), tl)
    m, made, left = sp.generate(mp4, tl, USER, VID, 1, None, max_new=50, budget_s=60)
    assert made == 5 and left == 0 and m["complete"] and m["rev"] == 1
    for i, sc in enumerate(tl["scenes"]):
        e = m["scenes"][sc["id"]]
        assert e["t0"] == pytest.approx(i * 3.0) and e["t1"] == pytest.approx(i * 3.0 + 3.0)
        small, large = _image(s3, e["s"]), _image(s3, e["l"])
        assert max(small.size) == 480 and large.size == (640, 360)                      # the test video is smaller than 1080: never enlarged
        assert _near(small.convert("RGB").getpixel((10, 10)), COLORS[i]) and _near(large.convert("RGB").getpixel((300, 100)), COLORS[i])
        assert e["s"].startswith(f"videos/{USER}/{VID}/scenes/") and e["l"].startswith(f"videos/{USER}/{VID}/scenes/")
    assert json.loads(s3.get_object(Bucket=BUCKET, Key=sp.manifest_key(USER, VID))["Body"].read())["complete"] is True
    assert all(s3.head_object(Bucket=BUCKET, Key=k)["ContentType"] in ("image/jpeg", "application/json") for k in _keys(s3))
    small_bytes = [s3.head_object(Bucket=BUCKET, Key=v["s"])["ContentLength"] for v in m["scenes"].values()]
    assert max(small_bytes) < 40_000                                                    # a list tile is a few KB


def test_large_frames_and_portrait_videos_are_bounded_to_1080(s3, tmp_path):
    tl = _tl(kinds=("title", "image"), w=2160, h=3840)                                  # a 4K portrait frame
    tl["fps"] = 30
    mp4 = _video(str(tmp_path / "p.mp4"), tl, COLORS[:2])
    m, made, _ = sp.generate(mp4, tl, USER, VID, 1, None, max_new=5, budget_s=120)
    e = m["scenes"][tl["scenes"][0]["id"]]
    large, small = _image(s3, e["l"]), _image(s3, e["s"])
    assert made == 2 and large.size[1] == 1080 and large.size[0] < large.size[1] and max(small.size) == 480 and e["h"] == 1080


def test_lazy_generation_is_bounded_per_call_and_finishes_on_the_next(s3, tmp_path):
    tl = _tl()
    mp4 = _video(str(tmp_path / "v.mp4"), tl)
    m, made, left = sp.generate(mp4, tl, USER, VID, 1, None, max_new=2, budget_s=60)
    assert (made, left) == (2, 3) and m["complete"] is False and len(m["scenes"]) == 2
    first = dict(m["scenes"])
    m2, made2, left2 = sp.generate(mp4, tl, USER, VID, 1, sp.load_manifest(USER, VID), max_new=2, budget_s=60)
    assert (made2, left2) == (2, 1) and all(m2["scenes"][k] == v for k, v in first.items())   # what exists is kept, not made again
    m3, made3, left3 = sp.generate(mp4, tl, USER, VID, 1, sp.load_manifest(USER, VID), max_new=2, budget_s=60)
    assert (made3, left3) == (1, 0) and m3["complete"] is True
    puts = len(_keys(s3))
    _, made4, left4 = sp.generate(mp4, tl, USER, VID, 1, sp.load_manifest(USER, VID), max_new=2, budget_s=60)
    assert (made4, left4) == (0, 0) and len(_keys(s3)) == puts


def test_the_time_budget_stops_the_work(s3, tmp_path):
    tl = _tl()
    mp4 = _video(str(tmp_path / "v.mp4"), tl)
    ticks = iter(range(0, 1000, 5))   # every look at the clock is 5 s later
    m, made, left = sp.generate(mp4, tl, USER, VID, 1, None, max_new=50, budget_s=12.0, clock=lambda: float(next(ticks)))
    assert 1 <= made < 5 and left == 5 - made and m["complete"] is False


def test_a_scene_that_cannot_be_cut_is_skipped_and_nothing_raises(s3, tmp_path):
    tl = _tl(kinds=("title", "image"))
    mp4 = _video(str(tmp_path / "v.mp4"), tl, COLORS[:2])
    tl["scenes"][1]["start"] = 500.0                                    # beyond the end of the file: ffmpeg writes no frame
    m, made, left = sp.generate(mp4, tl, USER, VID, 1, None, max_new=5, budget_s=60)
    assert made == 1 and left == 1 and tl["scenes"][1]["id"] not in m["scenes"]
    assert sp.after_final(str(tmp_path / "missing.mp4"), tl, USER, VID, 1) == 0     # the finalize step never fails on a poster
    tl["scenes"][0]["id"] = "../evil"                                    # an id that is not a plain id never reaches a key
    assert sp.todo(tl, None) == [1]


def test_ffmpeg_reads_a_scene_over_https_ranges_without_the_whole_file_and_a_failure_leaks_no_link(s3, tmp_path):
    import functools
    import http.server
    import threading
    tl = _tl(kinds=("title", "image"))
    (tmp_path / "srv").mkdir()
    mp4 = _video(str(tmp_path / "srv" / "v.mp4"), tl, COLORS[:2])
    seen = []

    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, fmt, *a):
            seen.append(self.headers.get("Range"))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=str(tmp_path / "srv")))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        out = str(tmp_path / "o.jpg")
        sp._grab(f"http://127.0.0.1:{srv.server_port}/v.mp4", 4.0, out, portrait=False)
        assert _near(Image.open(out).convert("RGB").getpixel((5, 5)), COLORS[1])
        with pytest.raises(RuntimeError) as e:
            sp._grab(f"http://127.0.0.1:{srv.server_port}/missing.mp4?X-Amz-Signature=SECRET", 1.0, out, portrait=False)
        assert "SECRET" not in str(e.value) and "X-Amz" not in str(e.value)
    finally:
        srv.shutdown()


def test_the_finalize_step_leaves_the_posters_to_the_editor_when_its_time_is_nearly_up(s3, tmp_path):
    tl = _tl(kinds=("title", "image"))
    mp4 = _video(str(tmp_path / "v.mp4"), tl, COLORS[:2])
    assert sp.after_final(mp4, tl, USER, VID, 1, remaining_s=120.0) == 0 and _keys(s3) == []     # under 150 s left: nothing is made and nothing is written
    assert sp.after_final(mp4, tl, USER, VID, 1, remaining_s=400.0) == 2 and sp.load_manifest(USER, VID)["complete"] is True
    assert sp.after_final(mp4, tl, USER, VID, 1) == 0                                             # a second run (a retried step) makes nothing again


# ---------------------------------------------------------------- after an edit is published
def test_a_published_edit_refreshes_only_the_changed_scene(s3, tmp_path):
    tl1 = _tl()
    v1 = _video(str(tmp_path / "r1.mp4"), tl1)
    m1, _, _ = sp.generate(v1, tl1, USER, VID, 1, None, max_new=50, budget_s=60)
    tl2 = json.loads(json.dumps(tl1))
    tl2["scenes"][2]["props"] = {"asset": "new-photo"}                   # the edit: scene 2 shows another picture ...
    for sc in tl2["scenes"][3:]:
        sc["start"] += 1.0                                              # ... and is one second longer, so the scenes after it move
    tl2["scenes"][2]["duration"] += 1.0
    colors2 = list(COLORS)
    colors2[2] = (10, 10, 10)
    v2 = _video(str(tmp_path / "r2.mp4"), tl2, colors2)
    before = _keys(s3)
    m2, made, left = sp.generate(v2, tl2, USER, VID, 2, sp.load_manifest(USER, VID), max_new=50, budget_s=60)
    assert made == 1 and left == 0 and m2["rev"] == 2
    for i in (0, 1, 3, 4):
        sid = tl1["scenes"][i]["id"]
        assert m2["scenes"][sid]["s"] == m1["scenes"][sid]["s"] and m2["scenes"][sid]["l"] == m1["scenes"][sid]["l"]   # the files are the very same objects
    assert m2["scenes"][tl1["scenes"][3]["id"]]["t0"] == pytest.approx(10.0)   # ... only their place in the video moved
    sid = tl1["scenes"][2]["id"]
    assert m2["scenes"][sid]["l"] != m1["scenes"][sid]["l"] and _near(_image(s3, m2["scenes"][sid]["l"]).convert("RGB").getpixel((50, 50)), (10, 10, 10))
    assert len(_keys(s3)) == len(before) + 2                               # one new pair of files; the manifest is overwritten in place


def test_a_removed_or_added_scene_is_followed(s3, tmp_path):
    tl1 = _tl()
    m1, _, _ = sp.generate(_video(str(tmp_path / "a.mp4"), tl1), tl1, USER, VID, 1, None, max_new=50, budget_s=60)
    tl2 = {**tl1, "scenes": [tl1["scenes"][0], tl1["scenes"][4]]}        # three scenes deleted
    tl2["scenes"] = [dict(tl2["scenes"][0]), dict(tl2["scenes"][1], start=3.0)]
    m2, made, _ = sp.generate(_video(str(tmp_path / "b.mp4"), {**tl2, "width": 640, "height": 360}, COLORS[:2]), tl2, USER, VID, 2, sp.load_manifest(USER, VID), max_new=50, budget_s=60)
    assert made == 0 and set(m2["scenes"]) == {tl1["scenes"][0]["id"], tl1["scenes"][4]["id"]} and m2["complete"]


# ---------------------------------------------------------------- the editor's answer, on a real generated video
def _beats(aws_body):
    return {b["id"]: b for b in json.loads(aws_body["body"])["beats"]}


def test_finalize_makes_the_posters_and_the_editor_answer_carries_signed_links(generated):
    aws, state, tl = generated
    r = editor_get.handler(api_event(), None)
    body = json.loads(r["body"])
    assert r["statusCode"] == 200 and body["posters"] == {"rev": 1, "pending": 0}
    s3c = boto3.client("s3", region_name="us-west-2")
    manifest = json.loads(s3c.get_object(Bucket=BUCKET, Key="videos/u1/vid1/scenes/index.json")["Body"].read())
    assert manifest["complete"] and set(manifest["scenes"]) == {s["id"] for s in tl_scenes(s3c)}
    for b in body["beats"]:
        p = b["poster"]
        assert p["small"].startswith("https://") and p["large"].startswith("https://") and "/scenes/" in p["small"] and "X-Amz-Signature" in p["large"] and "Expires" in p["large"].replace("X-Amz-Expires", "Expires")
        assert 0 <= p["t0"] < p["t1"] and p["w"] > 0 and p["h"] > 0
    assert "s3://" not in r["body"] and "index.json" not in r["body"]


def tl_scenes(s3c):
    return json.loads(s3c.get_object(Bucket=BUCKET, Key="generation/v2/vid1/timeline_r1.json")["Body"].read())["scenes"]


def test_an_older_video_gets_its_posters_a_few_at_a_time_and_the_answer_says_how_many_are_left(generated, monkeypatch, tmp_path):
    aws, state, tl = generated
    s3c = boto3.client("s3", region_name="us-west-2")
    local = str(tmp_path / "final.mp4")
    s3c.download_file(BUCKET, "videos/u1/vid1/r1.mp4", local)
    real = sp._grab
    monkeypatch.setattr(sp, "_grab", lambda source, t, out, portrait: real(local if source.startswith("http") else source, t, out, portrait))   # moto's signed link is not reachable by ffmpeg: the file itself
    for k in _keys(s3c):
        if "/scenes/" in k:
            s3c.delete_object(Bucket=BUCKET, Key=k)                     # a video made before posters existed
    monkeypatch.setattr(sp, "MAX_PER_CALL", 3)
    b1 = json.loads(editor_get.handler(api_event(), None)["body"])
    assert b1["posters"] == {"rev": 1, "pending": 1} and sum(1 for b in b1["beats"] if b.get("poster")) == 3
    b2 = json.loads(editor_get.handler(api_event(), None)["body"])
    assert b2["posters"] == {"rev": 1, "pending": 0} and all(b["poster"] for b in b2["beats"])
    s3c.delete_object(Bucket=BUCKET, Key="generation/v2/vid1/timeline_r1.json")      # a finished set is one small read: it needs nothing else
    b3 = json.loads(editor_get.handler(api_event(), None)["body"])
    assert b3["posters"] == {"rev": 1, "pending": 0} and all(b["poster"] for b in b3["beats"])


def test_ownership_is_enforced_and_no_poster_is_signed_for_a_stranger(generated):
    aws, state, tl = generated
    assert editor_get.handler({**api_event(), "requestContext": {}}, None)["statusCode"] == 401
    stranger = editor_get.handler(api_event(user="intruder", path_user="intruder"), None)
    assert stranger["statusCode"] == 403 and "scenes" not in stranger["body"] and "X-Amz" not in stranger["body"]
    assert editor_get.handler(api_event(user="intruder", path_user=USER), None)["statusCode"] == 403


def test_a_manifest_pointing_outside_the_video_folder_is_never_signed(s3):
    fold = sp.folder(USER, VID)
    sign = lambda k: "signed:" + k   # noqa: E731
    good = {"scenes": {"b1": {"s": fold + "b1_x_s.jpg", "l": fold + "b1_x_l.jpg", "t0": 0, "t1": 3, "w": 10, "h": 10}}}
    assert sp.public_view(good, "b1", fold, sign)["small"] == "signed:" + fold + "b1_x_s.jpg"
    for bad in ({"s": "videos/other/v/secret.mp4", "l": fold + "l.jpg"}, {"s": fold + "../../x.jpg", "l": fold + "l.jpg"}, {"s": 5, "l": None}):
        assert sp.public_view({"scenes": {"b1": bad}}, "b1", fold, sign) is None
    assert sp.public_view(good, "nope", fold, sign) is None and sp.public_view(None, "b1", fold, sign) is None
    with pytest.raises(ValueError):
        sp.folder("u/../x", VID)


def test_a_video_without_a_final_file_has_no_posters_and_the_editor_still_works(generated):
    aws, state, tl = generated
    aws.Table("Videos").update_item(Key={"video_id": "vid1"}, UpdateExpression="REMOVE video_uri, final_rev")
    body = json.loads(editor_get.handler(api_event(), None)["body"])
    assert body["posters"] == {"rev": None, "pending": 0} and all("poster" not in b for b in body["beats"])


def test_an_unpublished_edit_keeps_the_old_posters_and_publishing_refreshes_the_changed_scene(generated, monkeypatch):
    aws, state, tl = generated
    ids = [b["id"] for b in json.loads(editor_get.handler(api_event(), None)["body"])["beats"]]
    old = _beats(editor_get.handler(api_event(), None))
    inp = _apply_and_get_state(aws, monkeypatch, [{"op": "set_narration", "id": ids[0], "text": "Here is a brand new opening line about rainbows and how they appear in the sky."}], "preview", 1)
    run_tail(__import__("engine.handlers.edit_prep_handler", fromlist=["handler"]).handler(inp, None))
    mid = _beats(editor_get.handler(api_event(), None))     # previewed, not published: the editor (rev 2) still shows the pictures of the published video (rev 1)
    assert json.loads(editor_get.handler(api_event(), None)["body"])["posters"]["rev"] == 1
    assert all(mid[i]["poster"]["large"].split("?")[0] == old[i]["poster"]["large"].split("?")[0] for i in ids)
    inp2 = _apply_and_get_state(aws, monkeypatch, [], "final", 2)
    from engine.handlers import edit_prep_handler
    run_tail(edit_prep_handler.handler(inp2, None))
    new = _beats(editor_get.handler(api_event(), None))
    assert json.loads(editor_get.handler(api_event(), None)["body"])["posters"] == {"rev": 2, "pending": 0}
    changed = [i for i in ids if new[i]["poster"]["large"].split("?")[0] != old[i]["poster"]["large"].split("?")[0]]
    assert changed == [ids[0]]     # the edited scene has a new picture; the scenes the edit did not touch keep theirs (a longer scene moves its neighbours only in time)


# ---------------------------------------------------------------- deletion and lifecycle
def test_the_posters_live_in_folders_that_deletion_and_the_lifecycle_already_cover(s3, tmp_path, monkeypatch):
    import video_retry
    from common import deletion
    tl = _tl(kinds=("title", "image"))
    sp.generate(_video(str(tmp_path / "v.mp4"), tl, COLORS[:2]), tl, USER, VID, 1, None, max_new=5, budget_s=60)
    s3.put_object(Bucket=BUCKET, Key=f"videos/{USER}/{VID}/r1.mp4", Body=b"x")
    s3.put_object(Bucket=BUCKET, Key=f"videos/{USER}/other/scenes/keep.jpg", Body=b"x")
    posters = [k for k in _keys(s3) if "/scenes/" in k and VID in k]
    assert len(posters) == 5 and all(k.startswith(f"videos/{USER}/{VID}/") for k in posters)
    assert any(f"videos/{{u}}/".format(u=USER) == p.format(u=USER) for p in deletion.ASSET_USER_PREFIXES)    # account deletion: every key under videos/<user>/
    assert all(k.startswith(deletion.ASSET_USER_PREFIXES[0].format(u=USER)) for k in posters)
    monkeypatch.setenv("ASSETS_BUCKET", BUCKET)
    monkeypatch.setattr(video_retry, "_s3", s3)
    video_retry.clear_published(USER, VID)                                                                       # DELETE of one video
    assert _keys(s3) == [f"videos/{USER}/other/scenes/keep.jpg"]
    stack = open(os.path.join(os.path.dirname(__file__), "..", "backend_stack.py")).read()
    assert 'prefix="videos/"' in stack and "tier-finished-videos" in stack                                       # the lifecycle rule that tiers finished videos covers scenes/ too


def test_the_iam_of_the_two_functions_is_exactly_the_posters_folder():
    src = open(os.path.join(os.path.dirname(__file__), "..", "engine_v2.py")).read()
    assert 'self.editor_get_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:PutObject"], resources=[f"arn:aws:s3:::{assets_bucket}/videos/*/scenes/*"]))' in src
    assert 'finalize_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=[f"arn:aws:s3:::{assets_bucket}/videos/*/scenes/index.json"]))' in src
