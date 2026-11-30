"""The daily cap on photos added to My media follows the plan (owner, 30 Nov 2026): free 2,000 a day, a paid plan 5,000.
The cost per photo is the same at any batch size; the cap only bounds a bug or abuse."""
from common import library as lib
from common import usage
from tests.test_media_library import A, call, env  # noqa: F401  (the fixtures of the library tests)


def test_the_cap_by_plan():
    assert lib.daily_slots("free") == lib.DAILY_SLOTS == 2000
    assert lib.daily_slots("pro") == lib.daily_slots("max") == 5000
    assert lib.daily_slots(None) == lib.daily_slots("something-new") == 2000   # an unknown plan never gets the larger cap


def test_the_upload_route_asks_the_counter_with_the_plans_cap_and_reads_the_plan_once(monkeypatch, env):
    asked, reads = [], []
    real_limits = lib.limits

    def limits(user, now=None):
        reads.append(user)
        out = real_limits(user, now)
        return {**out, "plan": plan["now"]}
    plan = {"now": "free"}
    monkeypatch.setattr(lib, "limits", limits)
    monkeypatch.setattr(usage, "consume", lambda key, limit=None, **k: asked.append((key, limit)) or 1)
    items = [{"size": 10 + i, "sha256": f"{i:064x}"} for i in range(3)]
    status, body = call(A, "POST", "/uploads", body={"items": items})
    assert status == 200 and len(body["uploads"]) == 3
    assert asked == [(f"libup:{A}", 2000)] * 3
    assert reads.count(A) == 2   # once by the slot code itself, once for the cap: not once per photo
    asked.clear()
    plan["now"] = "pro"
    items = [{"size": 100 + i, "sha256": f"{100 + i:064x}"} for i in range(2)]
    assert call(A, "POST", "/uploads", body={"items": items})[0] == 200
    assert asked == [(f"libup:{A}", 5000)] * 2
