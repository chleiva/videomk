"""R292 (owner, 30 Nov 2026): a Create with a video attached straight from the phone stayed on "Waiting to send". The launcher restarts the clock of such a video
(`library_video_raw.touch_use`), but it may only READ the media table: the write was refused (AccessDenied), the error went up and the request answered 500, so the app
waited and tried again. The clock is a courtesy: whatever the table answers, the Create goes on."""
import pytest
from botocore.exceptions import ClientError

from common import library_video_raw as raw


class _Table:
    def __init__(self, error):
        self.error, self.calls = error, 0

    def update_item(self, **kw):
        self.calls += 1
        raise self.error


def _client_error(code):
    return ClientError({"Error": {"Code": code, "Message": "x"}}, "UpdateItem")


@pytest.mark.parametrize("error", [_client_error("AccessDeniedException"), _client_error("ProvisionedThroughputExceededException"), _client_error("ConditionalCheckFailedException"), RuntimeError("anything")])
def test_a_refused_or_failed_clock_write_never_raises(monkeypatch, error):
    t = _Table(error)
    monkeypatch.setattr(raw.lib, "table", lambda: t)
    raw.touch_use("u1", "0123456789abcdef", {"transient": True})   # must not raise
    assert t.calls == 1


def test_a_library_video_is_not_written_at_all(monkeypatch):
    t = _Table(RuntimeError("must not be called"))
    monkeypatch.setattr(raw.lib, "table", lambda: t)
    raw.touch_use("u1", "0123456789abcdef", {"transient": False})
    assert t.calls == 0
