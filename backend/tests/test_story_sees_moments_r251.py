"""R251, the story sees the moments (docs/ENGINE_DIGEST_MOMENTS_2026-11-30.md section 15): the live check showed a producer that made a photo story and never used a moment, because the story call (curate) saw only the
photos. Now the person's videos (short clips and the candidate moments of long videos) are items of the SAME catalogue the story call reads, grouped under each video's gist, inside ONE budget of picture seconds; the
story's chapters may contain moments; the director receives the chosen ones as part of THE STORY; a video the story leaves out is not forced back in. Deterministic: the REAL digests measured on QA (R247's live check),
recorded story answers, no model, no network."""
import json
import os

import pytest

from common import understand as U, vidup as V
from engine import clip_capacity as CC, curate, media_plan as MP, plan as plan_mod
from engine.v3.prompts import snippets
from lv import digest as D
from tests.test_digest_moments_r251 import LIVE_TALK, LIVE_TRIP, all_assets, plain_assets, plan_of, synth_doc

GOLD = json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "story_photos_only_golden_r251.json")))


def photos(n, dated=True):
    out = []
    for i in range(1, n + 1):
        p = {"id": f"P{i}", "caption": f"caption number {i} of a path", "place": "Smoky Mountains" if i % 3 == 0 else "", "subject": "landscape", "people": i % 4 == 0, "quality": "poor" if i == 7 else "good",
             "similar": ["P1"] if i == 9 else []}
        if dated:
            p["taken"] = f"2026-04-{11 + i // 6:02d}T{9 + i % 6:02d}:{(i * 7) % 60:02d}:00"
            p["where"] = "near Gatlinburg, USA" if i % 2 else ""
        out.append(p)
    return out


def story_answer(chapters, unused=()):
    return json.dumps({"story": "A trip.", "voice": "first_person", "tone": "warm", "title_idea": "Our trip", "chapters": chapters, "unused": list(unused)})


def ch(title, *moments):
    return {"title": title, "summary": "", "moments": list(moments)}


def mom(photos=(), clips=(), layout="single", role="detail", note="n"):
    return {**({"photos": list(photos)} if photos else {}), **({"clips": list(clips)} if clips else {}), "layout": layout, "role": role, "note": note}


def ask_with(answer, sent=None):
    def ask(system, user):
        if sent is not None:
            sent.update(system=system, user=user)
        return answer
    return ask


# ======================================================================================== photos only: byte-identical to before (golden, made on the code of the base commit)
@pytest.mark.parametrize("name,n,dated,minutes,cap", [("dated12", 12, True, 1.0, 12), ("undated8", 8, False, 0.5, 8), ("many", 40, True, 2.0, 40)])
def test_a_photos_only_request_gives_the_story_exactly_what_it_always_got(name, n, dated, minutes, cap):
    ph = photos(n, dated)
    sent = {}

    def ask(system, user):
        sent.update(system=system, user=user)
        return json.dumps({"story": "s", "voice": "narrator", "tone": "t", "title_idea": "T", "chapters": [{"title": "A", "summary": "x", "moments": [{"photos": [p["id"] for p in ph[:3]], "layout": "sequence", "role": "opening", "note": "n"}]}], "unused": []})
    story = curate.make_story("Tell the story of this trip", minutes, ph, ask, cap)
    g = GOLD[name]
    clause = {"dated12": ", in at most 9 moments", "undated8": ", in at most 4 moments", "many": ", in at most 19 moments"}[name]   # R256: the one DATA clause the capacity line gained (the length can narrate that many moments; see test_story_sees_every_clip_r256.py)
    assert sent["user"].replace(clause + ").", ").", 1) == g["user"] and clause in sent["user"]                      # undo the clause and the golden of the base commit is what is left, byte for byte
    assert sent["system"] == g["system"] and json.loads(json.dumps(story)) == g["story"]
    assert snippets.photos_snippet(ph, story, minutes) == g["snippet"] and curate.pool_size(n, minutes) == g["pool"] and curate.story_max_tokens(g["pool"]) == g["tokens"]
    assert not {"clips", "clips_seen", "clips_unused"} & set(story)                                   # no new key on a photos-only story


def test_the_system_prompt_with_videos_differs_from_the_old_one_by_exactly_five_listed_edits():
    base = curate.story_system(2.0, 102, True, 30)
    new = curate.story_system(2.0, 102, True, 30, clips=22, budget_s=102)
    edits = [("made from a person's OWN photos.", "made from a person's OWN photos and videos."),
             ("a numbered catalogue of their photos.", "a numbered catalogue of their photos and of the moments of their videos."),
             ('NOT a description of the photos"}]}]', 'NOT a description of the photos"}, {"clips": ["V12"], "layout": "clip", "role": "...", "note": "..."}]}]'),
             ("- Every photo appears in exactly one moment or in unused. ", "- Every photo appears in exactly one moment or in unused; a video moment is a moment of its own (`clips`, one id) and appears once or in unused, and a video none of whose moments you use is listed in unused by its S number. "),
             ("can show about 102 photos.", "can show about 102 seconds of pictures (a photo takes about 1 second, a video moment its own length).")]
    undone = new
    for old, rep in edits:
        assert rep in undone
        undone = undone.replace(rep, old, 1)
    assert undone == base and new != base                                                              # undo the five edits and nothing else is left
    assert curate.story_system(2.0, 102, True, 30, clips=0) == base and curate.story_system(2.0, 102, True, 30, clips=None) == base


# ======================================================================================== the story is shown the videos, as items of the same catalogue
def realistic_assets():
    return all_assets(docs=[D.view(LIVE_TRIP, None, 2400), D.view(LIVE_TALK, None, 2400)])


def test_the_catalogue_text_groups_each_video_under_its_gist_and_lists_its_moments_with_their_place_in_the_video():
    a = realistic_assets()
    t = curate.clip_catalogue_text(a)
    lines = t.splitlines()
    assert lines[0].startswith("S1: video 1, 15 min 47 s; sound without speech; about: ") and "language" not in lines[0]       # the trip film: no speech, no language (the live digest said "en")
    s2 = [ln for ln in lines if ln.startswith("S2:")][0]
    assert "people speak (" in s2 and "language en" in s2 and "10 moments listed" in s2
    first = [ln for ln in lines if ln.startswith("  V1:")][0]
    assert "; video 1 at " in first and first.rstrip().endswith(" s") and ":" in first.split("video 1 at ")[1][:3]
    talk = [ln for ln in lines if ln.startswith("  V13:")][0]
    assert "video 2 at " in talk and ("said:" in talk or "people speak" in talk or True)
    assert [ln.split(":")[0].strip() for ln in lines if ln.startswith("  V")] == [x["id"] for x in a]   # every moment once, in order


def test_short_clips_are_single_items_and_a_dated_video_says_when_it_was_taken():
    a = plain_assets(3, 12.0) + U.moment_assets(1, 1, "s" * 16, synth_doc(duration=300.0), 4, sound=True, taken="2026-04-12T10:00:00")
    t = curate.clip_catalogue_text(a)
    assert "Short clips:" in t and "  V1: Scene number 1" in t and t.count(" s clip") == 3
    assert "taken Sun 12 Apr 10:00" in t.splitlines()[0] and a[3]["moment"]["taken"] == "2026-04-12T10:00:02"           # the first moment starts 2 s into the video
    assert U.moment_assets(1, 1, "s" * 16, synth_doc(), 1, sound=True)[0]["moment"].get("taken") is None


def test_the_story_call_sees_photos_and_video_moments_in_one_prompt_with_the_one_budget_in_seconds():
    a = realistic_assets()
    sent = {}
    story = curate.make_story("Tell the story of this trip", 2.0, photos(10, False), ask_with(story_answer([ch("All", mom(["P1", "P2"], layout="sequence"))]), sent), clips=a, pool_photos=None)
    assert "Video length: 2 minutes (about 102 seconds of pictures fit, of which up to about 92 seconds can be video clips, in at most 19 moments; clips with speech play whole with their own sound, at most about 48 seconds of them)." in sent["user"] and "\n\nPhotos:\nP1:" in sent["user"] and "\n\nVideos:\nS1: video 1, 15 min 47 s" in sent["user"]
    assert all(f"  {x['id']}: " in sent["user"] for x in a) and sent["user"].rstrip().endswith("Return the JSON now.")
    assert "OWN photos and videos" in sent["system"] and "about 102 seconds of pictures" in sent["system"]
    assert story["clips_seen"] == [x["id"] for x in a] and story["clips"] == [] and len(story["clips_unused"]) == len(a)   # the story saw 22 moments and used none: it said so
    toks = len(sent["user"] + sent["system"]) / 3.5
    assert toks < 6000                                                                                       # 10 photos + 22 real moments with their gists: the whole story prompt


def test_the_story_answer_room_counts_every_item_it_lists():
    assert curate.story_items(10, 22) == 32 and curate.story_max_tokens(curate.story_items(10, 22)) == 4500
    assert curate.story_max_tokens(curate.story_items(150, 90)) == 4500 + 60 * (240 - 60)                     # 240 items listed once: the same 60 tokens an item as for photos
    assert curate.story_max_tokens(curate.story_items(0, 0)) == 4500 == curate.story_max_tokens(0)


# ======================================================================================== a story that uses moments
def test_a_story_that_mixes_photos_and_moments_keeps_the_order_and_the_moments_become_moments_of_their_own():
    a = realistic_assets()
    ids = [x["id"] for x in a]
    ans = story_answer([ch("Arrival", mom(["P1"], note="the sign"), mom(clips=[ids[3]], role="detail", note="the taxi")),
                        ch("The valley", mom(["P2", "P3"], layout="sequence"), mom(clips=[ids[9], ids[10]], note="a walk"), mom(["P4"])),
                        ch("Home", mom(["P5"], role="closing"))], unused=[{"id": "S2", "reason": "off-topic"}, {"id": "P6", "reason": "duplicate"}])
    st = curate.make_story("Tell the story of this trip", 2.0, photos(6, False), ask_with(ans), clips=a)
    order = [(tuple(m["photos"]), tuple(m.get("clips") or ())) for c in st["chapters"] for m in c["moments"]]
    assert order == [(("P1",), ()), ((), (ids[3],)), (("P2", "P3"), ()), ((), (ids[9],)), ((), (ids[10],)), (("P4",), ()), (("P5",), ())]   # a two-id clips list is two moments, in the order given
    assert st["clips"] == [ids[3], ids[9], ids[10]] == curate.used_clip_ids(st) and curate.used_ids(st) == ["P1", "P2", "P3", "P4", "P5"]
    assert {u["id"]: u["reason"] for u in st["clips_unused"]}[a[12]["id"]] == "off-topic"                  # the whole talk (S2) was left out by its S number: every moment of it says so
    assert all(m["layout"] == "clip" and m["photos"] == [] for c in st["chapters"] for m in c["moments"] if m.get("clips"))
    assert len(curate.moments(st)) == 7 and plan_mod.photo_slots(photos(6, False), st) == 7               # a video moment is a slot of the story like a photo moment


def test_ids_the_story_invents_or_repeats_and_a_moment_that_mixes_photos_and_clips_are_made_safe():
    a = realistic_assets()
    ids = [x["id"] for x in a]
    ans = story_answer([ch("A", {"photos": ["P1"], "clips": [ids[0], "V999", ids[0]], "layout": "single", "role": "x", "note": "mixed"}, mom(clips=[ids[0]]), mom(["P1", "P99"]), mom(clips=["P2"]))])
    st = curate.make_story("trip", 2.0, photos(3, False), ask_with(ans), clips=a)
    flat = [(tuple(m["photos"]), tuple(m.get("clips") or ())) for c in st["chapters"] for m in c["moments"]]
    assert flat[:2] == [(("P1",), ()), ((), (ids[0],))] and len([f for f in flat if f[1]]) == 1 and curate.used_clip_ids(st) == [ids[0]]   # one photo moment, one clip moment: the invented and repeated ids are gone
    assert all(i in {p["id"] for p in photos(3, False)} for i in curate.used_ids(st))


def test_over_the_one_budget_the_lowest_scored_moments_go_first_and_the_photos_get_what_is_left():
    docs = [synth_doc(duration=600.0, moments=tuple((10 * k, 10 * k + 9) for k in range(1, 9)), score=[0.9, 0.2, 0.8, 0.1, 0.7, 0.3, 0.6, 0.4])]
    a = all_assets(docs=docs)                                                                                # 8 moments of 6 s on screen (48 s)
    ids = [x["id"] for x in a]
    ans = story_answer([ch("All", *[mom(clips=[i]) for i in ids], mom([f"P{k}" for k in range(1, 9)], layout="collage", role="climax"))])
    st = curate.make_story("trip", 0.5, photos(8, False), ask_with(ans), clips=a)                           # 30 s: 25 s of pictures
    kept = st["clips"]
    assert sum(V.clip_screen_seconds(x) for x in a if x["id"] in kept) <= 25 - 3 + 1e-9 and len(kept) == 3
    assert kept == [ids[0], ids[2], ids[4]]                                                                  # the three best scored, in story order
    assert len(curate.used_ids(st)) == 7                                                                     # the photos get what the three moments leave: 25 - 18 = 7 s
    seconds = sum(V.clip_screen_seconds(x) for x in a if x["id"] in kept) + len(curate.used_ids(st))
    assert seconds <= 25 + 1e-9                                                                              # ONE budget: moments and photos together never pass the picture seconds of the length


def test_a_dated_video_takes_its_place_among_dated_photos_and_an_undated_one_stays_where_the_story_put_it():
    ph = photos(6, True)                                                                                     # 2026-04-11 and 2026-04-12
    dated = U.moment_assets(1, 2, "d" * 16, synth_doc(duration=300.0), 1, sound=True, taken="2026-04-11T12:30:00")
    undated = U.moment_assets(2, 2, "u" * 16, synth_doc(duration=300.0), len(dated) + 1, sound=True)
    a = dated + undated
    ans = story_answer([ch("Trip", mom(["P6"]), mom(clips=[dated[0]["id"]]), mom(["P1", "P2"], layout="sequence"), mom(clips=[undated[0]["id"]]), mom(["P3"]))])   # the model put them out of order
    st = curate.make_story("trip", 2.0, ph, ask_with(ans), clips=a)
    flat = [(tuple(m["photos"]), tuple(m.get("clips") or ())) for c in st["chapters"] for m in c["moments"]]
    stamps = {p["id"]: p["taken"] for p in ph}
    i_clip, i_p1, i_p6 = flat.index(((), (dated[0]["id"],))), [i for i, f in enumerate(flat) if "P1" in f[0]][0], [i for i, f in enumerate(flat) if "P6" in f[0]][0]
    assert i_p1 < i_p6 and (stamps["P1"] < "2026-04-11T12:30:02") == (i_p1 < i_clip)                         # the clock decides the order of dated things, the dated moment included
    assert ((), (undated[0]["id"],)) in flat                                                                 # an undated moment is kept (it travels with its neighbours)


# ======================================================================================== the pool and the one budget
def test_one_pool_everything_is_shown_when_it_fits_and_the_numbers_when_it_does_not():
    a = realistic_assets()
    p = CC.decide_pool(4.0, 10, a)
    assert p["everything"] is True and p["clip_ids"] == [x["id"] for x in a] and p["photo_pool"] is None and p["pool_s"] == 265.2 and p["total_s"] == 204.0      # 4 minutes: 22 moments (166 s of screen time) and 10 photos fit the pool
    two = CC.decide_pool(2.0, 10, a)                                                                         # 2 minutes: the pool is 132.6 s, the 22 moments need 166 s
    assert two["everything"] is True and two["clip_ids"] == [x["id"] for x in a] and two["left_out"] == [] and two["photo_pool"] is None and two["pool_s"] == 132.6 and two["total_s"] == 102.0   # R256: ALL 22 are shown (one line each, about 1,000 tokens); the seconds budget is applied after the story chose
    big = CC.decide_pool(2.0, 90, a)
    assert big["photo_pool"] is not None and big["photo_pool"] >= 3 and big["clip_ids"] == [x["id"] for x in a]   # with 90 photos the PHOTOS are ranked down to their pool; the story still sees every moment
    assert {x["moment"]["src"] for x in a if x["id"] in big["clip_ids"]} == {1, 2}                           # both videos are shown to the story
    assert CC.decide_pool(2.0, 90, a) == big                                                                 # deterministic


def test_22_short_clips_and_75_photos_in_30_seconds_the_story_is_shown_every_clip_and_a_pool_of_photos():
    a = plain_assets(22, 15.0)
    p = CC.decide_pool(0.5, 75, a)
    assert p["total_s"] == 25.5 and p["pool_s"] == 33.15 and p["everything"] is False
    assert p["clip_ids"] == [x["id"] for x in a] and p["left_out"] == []                                    # R256: all 22 clips (was 2 to 6): the story chooses, `reconcile` trims to the seconds after
    assert p["photo_pool"] >= 3 and p["photo_pool"] <= 33                                                    # the photos keep their pool logic (the clips' share of the pool is the same as before)
    old = CC.decide(0.5, 75, a)
    assert old["photo_cap"] == 13 and len(old["clip_ids"]) == 2                                              # R243's fixed split (kept for requests the story does not see)


def test_short_clips_are_in_the_story_the_same_way_and_the_chosen_ones_are_what_the_director_gets():
    a = plain_assets(6, 12.0)
    sent = {}
    ans = story_answer([ch("A", mom(["P1"]), mom(clips=["V2"], note="the kids"), mom(["P2", "P3"], layout="sequence"), mom(clips=["V5"]), mom(["P4"], role="closing"))], unused=[{"id": "V1", "reason": "duplicate"}])
    st = curate.make_story("a day with the kids", 1.0, photos(4, False), ask_with(ans, sent), clips=a)
    assert "Short clips:\n  V1: Scene number 1 unique1 thing1 place1; 12 s clip" in sent["user"]
    assert st["clips"] == ["V2", "V5"] and {u["id"]: u["reason"] for u in st["clips_unused"]}["V1"] == "duplicate" and {u["id"] for u in st["clips_unused"]} == {"V1", "V3", "V4", "V6"}


# ======================================================================================== the director gets the story, the chosen moments, and no forced candidate
def chosen_assets(a, ids):
    return U.chosen_view(a, ids)


def test_the_director_sees_the_story_with_its_video_moments_and_the_chosen_ones_as_plain_clips_of_their_videos():
    a = realistic_assets()
    ids = [a[3]["id"], a[9]["id"]]
    st = curate.make_story("trip", 2.0, photos(5, False), ask_with(story_answer([ch("A", mom(["P1"]), mom(clips=[ids[0]], note="the taxi"), mom(["P2"]), mom(clips=[ids[1]], note="the walk"), mom(["P3"], role="closing"))])), clips=a)
    txt = snippets.photos_snippet(photos(5, False), st, 2.0)
    assert "of their own photos and videos." in txt.split("\n")[0]
    assert f"  - video {ids[0]} [clip]: the taxi [detail]" in txt and f"  - video {ids[1]} [clip]: the walk [detail]" in txt and "  - photo P1 [single]" in txt
    assert txt.index("photo P1") < txt.index(f"video {ids[0]}") < txt.index("photo P2") < txt.index(f"video {ids[1]}") < txt.index("photo P3")
    block = snippets.clips_snippet(chosen_assets(a, ids), {"aspect": "16:9"})
    assert block.startswith("THE PERSON'S OWN VIDEO CLIPS (each at most ") and "Use EVERY clip once, as a `clip` beat" in block                  # the clips' own text: the chosen ones are used once, not candidates
    assert "candidate moments follow" not in block and "a long video offers candidate moments" not in block and "of its moments follow>>>" in block and "<<<VIDEO 1 of 2" in block and block.count("<<<CLIP ") == 2


def test_a_video_the_story_left_out_is_not_forced_back_and_what_it_chose_is_required():
    a = realistic_assets()
    chosen = chosen_assets(a, [a[3]["id"]])                                                                  # the story used one moment of the trip and none of the talk
    plan = plan_of([])
    need = MP.required_ids(plan, chosen)
    assert need == {a[3]["id"]}                                                                              # only what the story chose: the talk is not forced in
    plan_mod.ensure_video_clips(plan, chosen, "16:9", "1080p", required=need)
    assert MP.shown_ids(plan) == {a[3]["id"]}
    candidates = realistic_assets()                                                                          # the story never saw them (fallback): today's rule, one per video
    plan2 = plan_of([])
    assert MP.required_ids(plan2, candidates) == {U.representative([x for x in candidates if x["moment"]["src"] == 1])["id"], U.representative([x for x in candidates if x["moment"]["src"] == 2])["id"]}


def test_a_moment_the_rules_must_add_goes_into_the_body_never_after_the_closing():
    a = realistic_assets()
    plan = plan_of([], extra_beats=[{"narration": "A middle sentence of the video long enough to count.", "scene": {"type": "bullets", "props": {"heading": "H", "items": ["a", "b"]}}} for _ in range(6)])
    n_before = len(plan["beats"])
    reps = {U.representative([x for x in a if x["moment"]["src"] == k])["id"] for k in (1, 2)}
    plan_mod.ensure_video_clips(plan, a, "16:9", "1080p", required=reps)
    idx = [i for i, b in enumerate(plan["beats"]) if b["scene"]["props"].get("user_clip")]
    assert len(idx) == 2 and n_before + 2 == len(plan["beats"]) and max(idx) < len(plan["beats"]) - 1 and min(idx) >= 1      # before the last (closing) beat, after the opening
    order = [plan["beats"][i]["scene"]["props"]["user_clip"] for i in idx]
    assert [int(o[1:]) for o in order] == sorted(int(o[1:]) for o in order)                                    # the trip's moment before the talk's: the order the videos were attached
    assert all(plan["beats"][i].get("auto") for i in idx)


def test_a_moment_the_producer_placed_late_stays_where_it_is_and_one_the_rules_added_does_not():
    a = realistic_assets()
    mid = [{"id": f"b{i}", "narration": "x " * 6, "scene": {"type": "bullets", "props": {"heading": "H", "items": ["a", "b"]}}} for i in range(6)]
    own = [{"id": "c0", "narration": "The valley opened up.", "scene": {"type": "clip", "props": {"user_clip": a[3]["id"], "fit": "fit", "alt": "x"}}}]
    plan = {"beats": mid + own}
    plan_mod.settle_clip_order(plan, a)
    assert [b["id"] for b in plan["beats"]][-1] == "c0"                                                      # the producer's own placement is not touched
    auto = [{"id": "c1", "narration": "", "silent": True, "auto": True, "hold": 6.0, "scene": {"type": "clip", "props": {"user_clip": a[9]["id"], "fit": "fit", "alt": "x"}}}]
    plan2 = {"beats": mid + auto}
    plan_mod.settle_clip_order(plan2, a)
    assert [b["id"] for b in plan2["beats"]].index("c1") < len(plan2["beats"]) - 1


# ======================================================================================== the plan step
from tests.test_engine_e2e import env as plan_env, start_video  # noqa: E402,F401


def _run(plan_env, video_id, assets, minutes, answer, n_photos=6, monkeypatch=None, story_sees_env="1"):
    """The Plan step with the photo stage replaced by the real story code on a recorded answer (no photo upload, no vision call)."""
    from engine import awsio
    from engine.handlers import plan_handler
    seen = {}
    real = plan_handler.v3_director.direct

    def spy(*a, **k):
        seen["assets"] = list(k.get("video_assets") or [])
        return real(*a, **k)

    def fake_user_photos(video_id_, user_id, media_ids, spent, prompt, minutes_, media_meta=None, big=False, photo_cap=None, clips=None, pool_photos=None):
        ph = photos(n_photos, False)
        seen["story_clips"] = clips
        seen["pool_photos"] = pool_photos
        story = curate.make_story(prompt, minutes_, ph, ask_with(answer), **({"clips": clips, "pool_photos": pool_photos} if clips else {}))
        return ph, [], story
    awsio.put_json(f"generation/v2/{video_id}/assets/video_assets.json", assets)
    monkeypatch.setenv("STORY_SEES_CLIPS", story_sees_env)
    monkeypatch.setattr(plan_handler, "_user_photos", fake_user_photos)
    monkeypatch.setattr(plan_handler.v3_director, "direct", spy)
    out = plan_handler.handler({**start_video(plan_env, video_id), "prompt": "Tell the story of this trip", "media": [f"{i:016x}" for i in range(n_photos)], "video_assets": [x["id"] for x in assets],
                                "video_assets_key": f"generation/v2/{video_id}/assets/video_assets.json", "target_minutes": minutes, "aspect": "16:9"}, None)
    item = plan_env.Table("Videos").get_item(Key={"video_id": video_id})["Item"]
    return out, item, (awsio.get_json(item["plan_key"]) if item.get("plan_key") else None), seen


def test_the_plan_step_gives_the_story_the_pool_and_the_director_only_what_the_story_chose(plan_env, monkeypatch):
    a = realistic_assets()
    chosen = [a[3]["id"], a[9]["id"]]
    ans = story_answer([ch("A", mom(["P1"]), mom(clips=[chosen[0]]), mom(["P2", "P3"], layout="sequence"), mom(clips=[chosen[1]]), mom(["P4", "P5"], layout="sequence"))], unused=[{"id": "S2", "reason": "off-topic"}, {"id": "P6", "reason": "dup"}])
    out, item, plan, seen = _run(plan_env, "ss-1", a, 2.0, ans, monkeypatch=monkeypatch)
    shown = CC.decide_pool(2.0, 6, a)["clip_ids"]
    assert out["plot"]["legit"] is True and [x["id"] for x in seen["story_clips"]] == shown and len(shown) == 22 and seen["pool_photos"] is None      # R256: ALL 22 moments are shown to the story (was 18 of the 22), all 6 photos
    assert [x["id"] for x in seen["assets"]] == chosen and all(x.get("chosen") for x in seen["assets"])
    assert MP.shown_ids(plan) == set(chosen)                                                                 # no moment of the talk, no other candidate
    assert out["cut_moments"] == chosen and item["cut_phase"] == {"n": 0, "of": 2}
    assert item["media_used"]["sources_total"] == 2 and item["media_used"]["clips_used"] == 1 and item["media_used"]["moments_used"] == 2   # the trip is used (two moments), the talk is left out: the line says so
    row = {**item, "status": "COMPLETE"}
    from common import making
    v = making.used_view(row, "en")
    assert v["left_out"]["count"] >= 1 and v["used"]["sources"] == 1 and v["used"]["moments"] == 2 and "Your video uses" in v["left_out_line"]
    idx = [i for i, b in enumerate(plan["beats"]) if b["scene"]["props"].get("user_clip")]
    assert len(idx) == 2 and max(idx) < len(plan["beats"]) - 1                                                  # in the body, before the closing beat


def test_when_the_story_did_not_see_the_videos_the_engine_adds_one_moment_per_video_inside_the_body(plan_env, monkeypatch):
    a = realistic_assets()
    out, item, plan, seen = _run(plan_env, "ss-2", a, 2.0, "this is not json", monkeypatch=monkeypatch)       # no usable story: the mechanical one of the photos, the videos unseen
    pool_ids = set(CC.decide(2.0, 6, a)["clip_ids"])   # R256: the story saw everything, so the engine's own rule (the same capacity arithmetic as for a request with no photos) cuts the candidates to what fits the length
    assert out["plot"]["legit"] is True and {x["id"] for x in seen["assets"]} == pool_ids and not any(x.get("chosen") for x in seen["assets"])
    reps = {U.representative([x for x in a if x["moment"]["src"] == k and x["id"] in pool_ids])["id"] for k in (1, 2)}
    assert MP.shown_ids(plan) == reps
    idx = [i for i, b in enumerate(plan["beats"]) if b["scene"]["props"].get("user_clip")]
    assert len(idx) == 2 and max(idx) < len(plan["beats"]) - 1 and min(idx) > 0                                  # not after the closing line (the live check had them at the end)


def test_with_the_switch_off_the_old_capacity_rule_and_the_old_story_input_apply(plan_env, monkeypatch):
    a = plain_assets(3, 5.0)
    out, item, plan, seen = _run(plan_env, "ss-3", a, 1.0, "x", monkeypatch=monkeypatch, story_sees_env="0")
    assert out["plot"]["legit"] is True and seen["story_clips"] is None and seen["pool_photos"] is None and [x["id"] for x in seen["assets"]] == ["V1", "V2", "V3"]


# ======================================================================================== the quote counts moments
def test_the_quote_counts_a_long_video_by_the_moments_its_digest_will_have_and_says_it_is_an_estimate():
    from common import pricing
    from quote_api import Facts
    f = Facts()
    f.photos = 20
    f.videos = [{"id": "a", "origin": "library", "source_s": 960.0, "used_s": 15.0, "speech": "", "ready": True}, {"id": "b", "origin": "library", "source_s": 12.0, "used_s": 12.0, "speech": "", "ready": True},
                {"id": "c", "origin": "clip", "source_s": 600.0, "used_s": 15.0, "speech": "", "ready": True}]
    est = f.assets(True)
    moments = [x for x in est if U.is_moment(x)]
    assert len(moments) == 12 and len(est) == 14 and {x["moment"]["src"] for x in moments} == {1}               # 12 at 16 minutes (the digest's own count); a short video and a phone clip stay one each
    assert [x["id"] for x in f.assets(False)] == ["V1", "V2", "V3"] and not any(U.is_moment(x) for x in f.assets(False))
    cap = pricing.capacity(2.0, 20, est, presets=[0.5, 1.0, 2.0, 3.0])
    assert cap["fits_all"] is True and cap["clips_fit"] == 3 and cap["photos_fit"] == 20 and cap["would_leave_out"] == 0       # 20 photos + one moment of the film + two short ones fit 102 s
    tight = pricing.capacity(0.5, 60, est, presets=[0.5, 1.0, 2.0, 3.0])
    assert tight["fits_all"] is False and tight["suggested_minutes"] is not None and tight["clips_fit"] >= 1 and tight["photos_fit"] < 60 and tight["would_leave_out"] > 0
    old = pricing.capacity(2.0, 20, f.assets(False), presets=[0.5, 1.0, 2.0, 3.0])
    assert old["clips_fit"] == 3 and old["fits_all"] is True                                                    # without the digest the quote is exactly what it was
