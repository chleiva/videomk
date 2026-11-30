"""R264: the render chunk stamps its own start (`making_rs`) before it spends anything, so the staged cancel counts a chunk as due from the moment its function begins (engine/making_progress.chunk_started)."""
from common import making  # noqa: E402
from engine import making_progress  # noqa: E402
from tests.test_making_status import VID as MAKING_VID, _item as making_item, _put as making_put, cloud  # noqa: E402,F401  (cloud is a fixture)


def test_a_render_chunk_stamps_its_start_before_it_spends_and_only_while_the_video_is_made(cloud):  # noqa: F811
    making_put(cloud)
    for k in (2, 0, 2):                                           # out of order, one twice: a set that only grows
        making_progress.chunk_started(MAKING_VID, k)
    assert {int(x) for x in making_item(cloud)[making.ATTR_RS]} == {0, 2}
    for status in ("COMPLETE", "FAILED", "CANCELLED"):
        making_put(cloud, status=status)
        making_progress.chunk_started(MAKING_VID, 1)
        assert making.ATTR_RS not in making_item(cloud), status
    making_progress.chunk_started("no-such-video", 1)             # never raises
    assert making.ATTR_RS in making.ATTRS and making.ATTR_RS in making.STAMPS                 # removed with the rest when the video is complete or a new attempt begins


def test_the_render_function_stamps_the_start_of_a_chunk_that_is_not_a_draft():
    import os
    rc = open(os.path.join(os.path.dirname(__file__), "..", "lambdas", "engine", "handlers", "render_chunk_handler.py"), encoding="utf-8").read()
    assert "_chunk_started(video_id, k, draft)" in rc and rc.index("_chunk_started(video_id, k, draft)") < rc.index("costs.check_total(video_id)") and "making_progress.chunk_started(video_id, k)" in rc
    assert rc.index("def _chunk_started") < rc.index("    if draft:\n        return\n    try:\n        from .. import making_progress\n        making_progress.chunk_started")
