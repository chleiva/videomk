"""R393: backend/scripts/templates_publish.py: dry run by default, validation, version bumps, previews, apply (history first), rollback. A fake store, no AWS, USD 0."""
import copy
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import templates_publish as TP  # noqa: E402
from common import templates  # noqa: E402


class Fake(TP.Store):
    def __init__(self):
        self.o = {}

    def get(self, key): return self.o.get(key)
    def put(self, key, data, content_type): self.o[key] = data
    def has(self, key): return key in self.o
    def list(self, prefix): return sorted(k for k in self.o if k.startswith(prefix))


def write(tmp_path, cat, name="c.json"):
    p = tmp_path / name
    p.write_text(json.dumps(cat), encoding="utf-8")
    return str(p)


def run(args, store):
    return TP.main(args, store=store)


def test_dry_run_is_the_default_and_uploads_nothing(tmp_path, capsys):
    s = Fake()
    assert run(["--stage", "qa"], s) == 0 and s.o == {} and "dry run: nothing uploaded" in capsys.readouterr().out


def test_offline_validates_the_bundled_catalog(capsys):
    assert TP.main(["--offline"]) == 0 and "valid" in capsys.readouterr().out
    assert TP.main(["--offline", "--apply"]) == 2


def test_apply_writes_history_first_then_live_and_rollback_restores_the_previous(tmp_path, capsys):
    s = Fake()
    assert run(["--apply"], s) == 0
    assert TP.LIVE in s.o and len([k for k in s.o if k.startswith(TP.HISTORY)]) == 1
    v1 = s.o[TP.LIVE]
    new = copy.deepcopy(templates.bundled())
    cv = new["catalog_version"] + 1
    new["catalog_version"] = cv
    new["templates"][0]["name"]["en"] = "Talking head"
    assert run(["--file", write(tmp_path, new), "--apply"], s) == 0
    assert json.loads(s.o[TP.LIVE])["catalog_version"] == cv and len([k for k in s.o if k.startswith(TP.HISTORY)]) == 2
    assert run(["--rollback"], s) == 0 and json.loads(s.o[TP.LIVE])["catalog_version"] == cv   # a rollback dry run changes nothing
    assert run(["--rollback", "--apply"], s) == 0 and s.o[TP.LIVE] == v1


def test_refuses_a_change_without_version_bumps(tmp_path, capsys):
    s = Fake()
    run(["--apply"], s)
    new = copy.deepcopy(templates.bundled())
    new["templates"][0]["settings"]["aspect"] = "1:1"
    assert run(["--file", write(tmp_path, new)], s) == 1
    out = capsys.readouterr().out
    assert "version must go up" in out and "catalog_version must go up" in out
    new["catalog_version"] += 1
    assert run(["--file", write(tmp_path, new)], s) == 1                                     # catalog_version up, template version not
    new["templates"][0]["version"] += 1
    assert run(["--file", write(tmp_path, new)], s) == 0


def test_refuses_invalid_catalogs_with_plain_errors(tmp_path, capsys):
    bad = copy.deepcopy(templates.bundled())
    bad["templates"][0]["settings"]["look"] = "neon"
    bad["templates"][1]["name"]["es"] = ""
    bad["templates"][2]["id"] = "lightboard"
    assert run(["--file", write(tmp_path, bad)], Fake()) == 1
    out = capsys.readouterr().out
    assert "REFUSED" in out and "'look' must be one of" in out and "name needs non-empty text in en and es" in out and "duplicate template ids" in out


def test_previews_must_exist_and_are_uploaded_before_the_catalog(tmp_path, capsys):
    new = copy.deepcopy(templates.bundled())
    for t in new["templates"]:
        t["preview"] = {"image": None, "loop": None, "placeholder": True}
    new["templates"][0]["preview"] = {"image": "previews/a.jpg", "loop": "previews/a.mp4", "placeholder": False}
    f = write(tmp_path, new)
    assert run(["--file", f], Fake()) == 1 and "preview image 'previews/a.jpg' not found" in capsys.readouterr().out
    d = tmp_path / "pv" / "previews"
    d.mkdir(parents=True)
    (d / "a.jpg").write_bytes(b"jpg")
    (d / "a.mp4").write_bytes(b"mp4")
    s = Fake()
    assert run(["--file", f, "--previews-dir", str(tmp_path / "pv"), "--apply"], s) == 0
    assert s.o["templates/previews/a.jpg"] == b"jpg" and s.o["templates/previews/a.mp4"] == b"mp4" and TP.LIVE in s.o
    assert templates.validate_catalog(json.loads(s.o[TP.LIVE])) == []


def test_strict_refuses_placeholders_for_prod(tmp_path, capsys):
    new = copy.deepcopy(templates.bundled())
    new["templates"][0]["preview"] = {"image": None, "loop": None, "placeholder": True}
    assert TP.main(["--offline", "--strict", "--file", write(tmp_path, new)]) == 1 and "placeholder" in capsys.readouterr().out
    assert TP.main(["--offline", "--strict"]) == 0   # the bundled catalog has the real golden previews (templates-golden, 2 Dec 2026)
