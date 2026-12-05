"""R546 (QA failure, 4 Dec 2026, video 5b161b6a): a 12-minute Spanish video ('La hora de dormir sin batallas') ended TIMED_OUT after exactly one hour.

What the Step Functions history and the logs say (USD 0 here: the timeline is the saved one, nothing is called):
* render chunk 11 is ONE 35 s scene (a "versus" scene, 1,048 frames). Every other chunk of the video took 0.12 to 0.40 s a frame on the 4 GB render function; this one took 0.57 s a frame,
  so it needed more than the function's 600 s. Three identical tries (Step Functions retried the time limit), 30 minutes, memory 755 MB (not an out-of-memory).
* Recover re-entered with 18 minutes left; one stock-footage search stood still for the beat function's 300 s, twice; the second render came with 10 minutes left and chunk 11 again
  needed more than that. The execution limit (60 minutes) ended the run: TIMED_OUT, which the app shows as the generic "continue" card.
Fixes: an ordinary chunk is cut into even pieces above CHUNK_MAX_FRAMES_HD frames; a render time limit is not retried identically and the recovery halves the pieces; a stock search and a
download body have a wall-clock limit."""
import json
import os
import time

import pytest

from engine import clips, netsafe
from engine.handlers import recover_handler, timeline_handler
from engine.timeline import chunk_plan

from tests.test_video_recovery import _making, _row, env, stacks, _machine   # noqa: F401  (fixtures and helpers of the recovery tests)

HERE = os.path.dirname(__file__)
TL = json.load(open(os.path.join(HERE, "fixtures", "r546", "timeline_failed_video.json"), encoding="utf-8"))
# What the failed run measured on the 4 GB render function: (frames, seconds) of chunk 11 (three times) and the worst finished chunk.
CHUNK_11 = {"k": 11, "frames": 1048, "seconds": [602, 600, 603]}
WORST_FINISHED_S_PER_FRAME = 0.4
SLOWEST_S_PER_FRAME = 0.574
LAMBDA_LIMIT_S = 600


def _old_plan():
    return chunk_plan(TL, timeline_handler.CHUNK_SECONDS, draft=False, max_frames=0)


def test_the_failed_video_had_one_chunk_that_could_not_end_in_time():
    old = _old_plan()
    c11 = old[11]
    assert c11["frames"] == CHUNK_11["frames"] and (c11["lo"], c11["hi"]) == (11, 12)   # the recorded plan: scene 11 alone
    assert c11["frames"] * SLOWEST_S_PER_FRAME > LAMBDA_LIMIT_S - 10   # 601 s at the rate it was measured: over the function's 600


def test_no_chunk_of_the_video_is_now_longer_than_the_cap_and_the_slowest_frame_ends_with_room():
    big, chunks = timeline_handler.plan_chunks(TL, "final")
    assert big is False
    assert max(c["frames"] for c in chunks) <= timeline_handler.CHUNK_MAX_FRAMES_HD
    assert max(c["frames"] for c in chunks) * SLOWEST_S_PER_FRAME < 0.8 * LAMBDA_LIMIT_S   # the slowest frame ever seen, with a fifth of the limit to spare
    assert sum(c["frames"] for c in chunks) == sum(c["frames"] for c in _old_plan())   # every frame is still drawn, once


def test_a_chunk_within_the_cap_keeps_its_hash_so_cached_segments_and_calm_videos_are_untouched():
    old = {(c["lo"], c["hi"]): c for c in _old_plan()}
    new = timeline_handler.plan_chunks(TL, "final")[1]
    kept = [c for c in new if "f0" not in c]
    assert kept and all(old[(c["lo"], c["hi"])]["hash"] == c["hash"] and old[(c["lo"], c["hi"])]["frames"] == c["frames"] for c in kept)
    split = [c for c in new if "f0" in c]
    assert {(c["lo"], c["hi"]) for c in split} == {k for k, c in old.items() if c["frames"] > timeline_handler.CHUNK_MAX_FRAMES_HD}
    assert len({c["hash"] for c in new}) == len(new)   # a piece has its own hash, so cached pieces are reused and never mixed up
    pieces = [c for c in new if (c["lo"], c["hi"]) == (11, 12)]
    assert [c["frames"] for c in pieces] == [524, 524] and [c.get("f0") for c in pieces] == [0, 524]   # even halves


def test_a_video_of_short_scenes_gets_exactly_the_old_plan():
    tl = json.loads(json.dumps(TL))
    scenes = tl["scenes"][:10]
    t = 0.0
    for s in scenes:
        s["duration"], s["start"] = 10.0, t
        t += 10.0
    tl["scenes"], tl["duration"] = scenes, t
    assert timeline_handler.plan_chunks(tl, "final")[1] == chunk_plan(tl, timeline_handler.CHUNK_SECONDS, draft=False, max_frames=0)


def test_previews_and_4k_keep_their_own_plans():
    assert timeline_handler.plan_chunks(TL, "preview")[1] == chunk_plan(TL, timeline_handler.CHUNK_SECONDS, draft=True, max_frames=0)
    assert timeline_handler.hd_cap(TL, "preview") == 0


def test_the_timeline_remembers_a_smaller_cap_so_every_reader_finds_the_same_segments():
    tl = dict(TL, chunk_max_frames=300)
    chunks = timeline_handler.plan_chunks(tl, "final")[1]
    assert max(c["frames"] for c in chunks) <= 300
    assert timeline_handler.hd_cap(tl) == 300 and timeline_handler.hd_cap(TL) == timeline_handler.CHUNK_MAX_FRAMES_HD


def test_the_knob_can_switch_the_split_off(monkeypatch):
    monkeypatch.setattr(timeline_handler, "CHUNK_MAX_FRAMES_HD", 0)
    assert timeline_handler.plan_chunks(TL, "final")[1] == _old_plan()


def test_a_cartoon_video_keeps_the_smaller_of_its_two_caps():
    tl = json.loads(json.dumps(TL))
    tl["scenes"][0]["type"] = "vector_scene"
    assert max(c["frames"] for c in timeline_handler.plan_chunks(tl, "final")[1]) <= timeline_handler.CHUNK_MAX_FRAMES_VECTOR


# ----------------------------------------------------------------------------- recovery: a time limit is answered with smaller pieces
TIMEOUT = {"Error": "Sandbox.Timedout", "Cause": json.dumps({"errorType": "Sandbox.Timedout", "errorMessage": "RequestId: 279bdee8-2214-432a-a745-3e9880698fa8 Error: Task timed out after 600.00 seconds"})}


def test_each_render_timeout_halves_the_pieces_down_to_a_floor():
    item = {}
    got = []
    for _ in range(6):
        cap = recover_handler.smaller_pieces(item, {"failed_state": "Render", "error": TIMEOUT})
        got.append(cap)
        item = {"chunk_cap": cap}
    assert got == [400, 200, 120, 120, 120, 120]


@pytest.mark.parametrize("state,err", [("Beats", TIMEOUT), ("Finalize", TIMEOUT), ("Render", {"Error": "States.TaskFailed", "Cause": "x"}), ("Render", {"Error": "ThrottlingException"})])
def test_only_a_render_time_limit_changes_the_pieces(state, err):
    assert recover_handler.smaller_pieces({}, {"failed_state": state, "error": err}) == 0


def test_the_recovery_stores_the_smaller_pieces_and_the_next_attempt_gets_them(env):   # noqa: F811
    vid = _making(env)
    out = recover_handler.decide({"video_id": vid, "failed_state": "Render", "error": TIMEOUT}, None)
    assert out["again"] is True
    assert _row(env, vid)["chunk_cap"] == 400
    assert recover_handler.prep({"video_id": vid}, None)["chunk_cap"] == 400
    out2 = recover_handler.decide({"video_id": vid, "failed_state": "Render", "error": {**TIMEOUT, "Cause": "again"}}, None)
    assert out2["again"] is True and _row(env, vid)["chunk_cap"] == 200


def test_a_video_that_never_timed_out_has_no_cap_and_its_reentry_is_unchanged(env):   # noqa: F811
    vid = _making(env)
    assert "chunk_cap" not in recover_handler.prep({"video_id": vid}, None)


def test_the_timeline_step_writes_the_cap_only_when_asked():
    src = open(os.path.join(HERE, "..", "lambdas", "engine", "handlers", "timeline_handler.py"), encoding="utf-8").read()
    assert 'tl["chunk_max_frames"] = int(event["chunk_cap"])' in src and 'if int(event.get("chunk_cap") or 0) > 0:' in src


# ----------------------------------------------------------------------------- the state machine
@pytest.mark.parametrize("state", ["V2RenderChunk", "V2RenderChunkHd"])
def test_a_render_time_limit_is_never_retried_identically(stacks, state):   # noqa: F811
    def find(states):
        for k, v in states.items():
            if k == state:
                return v
            for sub in (v.get("ItemProcessor") or v.get("Iterator") or {}, *(v.get("Branches") or [])):
                hit = find(sub.get("States") or {})
                if hit:
                    return hit
        return None

    s = find(_machine(stacks["on"])[0]["States"])
    retriers = s["Retry"]
    timed = next(r for r in retriers if r["ErrorEquals"] == ["Sandbox.Timedout"])
    failed = next(r for r in retriers if r["ErrorEquals"] == ["States.TaskFailed"])
    assert timed["MaxAttempts"] == 0 and retriers.index(timed) < retriers.index(failed)   # the first matching retrier wins


# ----------------------------------------------------------------------------- a search or a download that stands still
def test_a_stock_search_that_stands_still_is_given_up_not_waited_for():
    t0 = time.time()
    assert clips.bounded(lambda: time.sleep(5), seconds=0.3, default="none") == "none"
    assert time.time() - t0 < 2


def test_a_search_that_ends_in_time_returns_its_answer_and_its_errors():
    assert clips.bounded(lambda: {"mp4": b"x"}, seconds=5) == {"mp4": b"x"}
    with pytest.raises(ValueError):
        clips.bounded(lambda: (_ for _ in ()).throw(ValueError("boom")), seconds=5)
    assert clips.bounded(lambda: 7, seconds=0) == 7   # 0 = no limit


class _Trickle:
    """A body that sends a little at a time and never ends (what a throttled file host did)."""

    def __init__(self):
        self.n = 0

    def read1(self, k):   # what an HTTP response gives: the few bytes that have arrived
        self.n += 1
        return b"x" * min(k, 10)


def test_a_body_that_trickles_in_ends_at_its_deadline():
    ticks = iter(range(0, 1000))
    with pytest.raises(netsafe.FetchError) as e:
        netsafe._read_within(_Trickle(), 15_000_001, 5, clock=lambda: next(ticks))
    assert "Timeout" in str(e.value) and e.value.status == 0


def test_a_body_that_arrives_in_time_is_returned_whole():
    class Body:   # a plain `read` (no read1): short only at the end
        def __init__(self, data):
            self.data, self.i = data, 0

        def read(self, k):
            out = self.data[self.i:self.i + k]
            self.i += len(out)
            return out

    data = os.urandom(1_000_000)
    assert netsafe._read_within(Body(data), 15_000_001, time.monotonic() + 30) == data
    assert len(netsafe._read_within(Body(data), 1000, time.monotonic() + 30)) == 1000   # `read(limit)` semantics: at most `limit` bytes
