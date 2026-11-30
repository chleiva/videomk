"""R247: the main stack's side of the digest (common/digest_client.py): one direct invoke per operation, the payloads of the contract, every failure is `DigestUnavailable` (the caller carries on without the digest). No AWS."""
import io
import json

import pytest

from common import digest_client as C


class Lam:
    def __init__(self, answer=None, error=None, raises=None):
        self.calls, self.answer, self.error, self.raises = [], answer if answer is not None else {"ok": True, "results": []}, error, raises

    def invoke(self, FunctionName, InvocationType, Payload):
        if self.raises:
            raise self.raises
        self.calls.append((FunctionName, InvocationType, json.loads(Payload)))
        return {"Payload": io.BytesIO(json.dumps(self.answer).encode()), **({"FunctionError": "Unhandled"} if self.error else {})}


@pytest.fixture(autouse=True)
def fn(monkeypatch):
    monkeypatch.setenv("DIGEST_FUNCTION", "videomk-qa-lvd-api")


def test_each_operation_is_one_invoke_with_the_contracts_payload():
    lam = Lam()
    C.start("u-1234567", [{"ref": "V1", "library_item_id": "a" * 16}], lam)
    C.status("u-1234567", ["dg1"], lam)
    C.get("u-1234567", ["dg1"], inline=True, max_moments=5, max_tokens=900, client=lam)
    C.get("u-1234567", ["dg1"], client=lam)
    C.estimate("u-1234567", [{"duration_s": 12}], lam)
    C.purge("u-1234567", ref="x", client=lam)
    C.purge("u-1234567", all=True, client=lam)
    C.purge("u-1234567", digest_ids=["dg1"], client=lam)
    assert [(c[0], c[1]) for c in lam.calls] == [("videomk-qa-lvd-api", "RequestResponse")] * 8
    assert [c[2] for c in lam.calls] == [
        {"op": "start", "user_id": "u-1234567", "sources": [{"ref": "V1", "library_item_id": "a" * 16}]}, {"op": "status", "user_id": "u-1234567", "digest_ids": ["dg1"]},
        {"op": "get", "user_id": "u-1234567", "digest_ids": ["dg1"], "inline": True, "max_moments": 5, "max_tokens": 900}, {"op": "get", "user_id": "u-1234567", "digest_ids": ["dg1"]},
        {"op": "estimate", "user_id": "u-1234567", "sources": [{"duration_s": 12}]}, {"op": "purge", "user_id": "u-1234567", "ref": "x"}, {"op": "purge", "user_id": "u-1234567", "all": True},
        {"op": "purge", "user_id": "u-1234567", "digest_ids": ["dg1"]}]


def test_every_failure_is_digest_unavailable_so_the_video_carries_on():
    assert C.enabled() is True
    for lam in (Lam(error=True), Lam(answer=["not a dict"]), Lam(answer={"results": []}), Lam(raises=RuntimeError("AccessDenied"))):
        with pytest.raises(C.DigestUnavailable):
            C.start("u-1234567", [], lam)


def test_an_unset_name_is_unavailable_and_disabled(monkeypatch):
    monkeypatch.delenv("DIGEST_FUNCTION")
    assert C.enabled() is False
    with pytest.raises(C.DigestUnavailable):
        C.status("u-1234567", ["x"], Lam())


def test_the_answer_is_returned_as_the_function_gave_it():
    ans = {"ok": False, "code": "too_many_sources", "max": 500}
    assert C.start("u-1234567", [], Lam(answer=ans)) == ans


# ------------------------------------------------------------------------------------------------ the live-check script (its dry run and refusals; the --run path needs QA)
def test_the_live_check_script_plans_refuses_and_never_touches_aws_without_run(tmp_path, monkeypatch, capsys):
    import os
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
    import digest_live_check as S
    from tests import lv_helpers as V
    clip = V.concat_video(str(tmp_path / "c.mp4"), scenes=(("testsrc", 6), ("smptebars", 6)), audio=True)
    notvid = tmp_path / "x.txt"
    notvid.write_text("x")
    run = lambda *args: (monkeypatch.setattr(sys, "argv", ["digest_live_check.py", "--user", "11111111-aaaa-4bbb-8ccc-222222222222", *args]), S.main())[1]   # noqa: E731
    assert run(f"c1={clip}") == 0
    out = capsys.readouterr().out
    assert '"light": true' in out and "dry run: nothing was uploaded or spent" in out
    assert run(f"c1={clip}", "--stage", "prod") == 2                                                    # prod is refused
    assert run(f"x={notvid}") == 2 and run("nopath") == 2
    assert run(f"c1={clip}", "--cap-usd", "0.001") == 3                                                 # the worst case is over the cap: refused before anything
    p = S.plan({"a": clip})
    assert p["sources"][0]["duration_s"] == pytest.approx(12.0, abs=0.3) and p["typical_usd"] < 0.01
