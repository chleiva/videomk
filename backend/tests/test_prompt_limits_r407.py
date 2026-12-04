"""R407 slice A: the request text limit is ONE server knob (common/prompt_limits), default 10,000, published in capabilities; no other number is left in the server paths."""
import json
import re
from pathlib import Path

import pytest

from common import intake, prompt_limits

LAMBDAS = Path(__file__).resolve().parents[1] / "lambdas"


def test_default_and_clamping(monkeypatch):
    monkeypatch.delenv("PROMPT_MAX_CHARS", raising=False)
    assert prompt_limits.max_chars() == 10_000
    monkeypatch.setenv("PROMPT_MAX_CHARS", "12000")
    assert prompt_limits.max_chars() == 12_000
    for bad, want in (("5", 2_000), ("999999999", 50_000), ("abc", 10_000), ("", 10_000)):
        monkeypatch.setenv("PROMPT_MAX_CHARS", bad)
        assert prompt_limits.max_chars() == want


def test_paste_threshold_is_a_knob_below_the_max(monkeypatch):
    monkeypatch.delenv("PASTE_TO_FILE_CHARS", raising=False)
    monkeypatch.delenv("PROMPT_MAX_CHARS", raising=False)
    assert prompt_limits.paste_to_file_chars() == 5_000
    monkeypatch.setenv("PASTE_TO_FILE_CHARS", "40000")
    assert prompt_limits.paste_to_file_chars() == prompt_limits.max_chars()


def test_capabilities_publish_both(monkeypatch):
    from engine import format_options
    monkeypatch.delenv("PROMPT_MAX_CHARS", raising=False)
    body = format_options.capabilities("en")
    assert body["prompt_max_chars"] == 10_000 and body["paste_to_file_chars"] == 5_000
    monkeypatch.setenv("PROMPT_MAX_CHARS", "8000")
    assert format_options.capabilities("es")["prompt_max_chars"] == 8_000


def test_intake_accepts_a_long_script_and_refuses_over_the_knob(monkeypatch):
    monkeypatch.delenv("PROMPT_MAX_CHARS", raising=False)
    script = ("Panel one: the cat looks at the moon. " * 400)[:4848]   # the owner's wife's paste was 4,848 characters
    assert intake.clean_prompt(script) == " ".join(script.split())
    assert len(intake.clean_prompt("a " * 4999)) == 9_997
    with pytest.raises(intake.Invalid):
        intake.clean_prompt("x" * 10_001)
    monkeypatch.setenv("PROMPT_MAX_CHARS", "3000")
    with pytest.raises(intake.Invalid):
        intake.clean_prompt("x" * 3_001)


def test_launcher_validate_prompt_uses_the_knob(monkeypatch, aws):
    import sf_launcher as launcher
    monkeypatch.delenv("PROMPT_MAX_CHARS", raising=False)
    assert len(launcher.validate_prompt({"prompt": "word " * 1999})) == 9_994
    with pytest.raises(launcher.BadRequest) as e:
        launcher.validate_prompt({"prompt": "x" * 10_001})
    assert "10000" in str(e.value)


def test_no_hard_coded_2000_left_on_the_prompt_paths():
    """The old limit must not live anywhere else in the server code that touches the request text."""
    for rel in ("sf_launcher.py", "common/intake.py", "engine/handlers/plan_handler.py", "quote_api.py", "video_brief.py"):
        src = (LAMBDAS / rel).read_text()
        for n, line in enumerate(src.splitlines(), 1):
            if re.search(r"prompt[^\n]*\[:2000\]|MAX_PROMPT_CHARS\s*=\s*2000|10,\s*2000", line):
                pytest.fail(f"{rel}:{n} still has the old 2,000 limit: {line.strip()}")


def test_plan_handler_passes_the_prompt_whole():
    src = (LAMBDAS / "engine/handlers/plan_handler.py").read_text()
    assert 'event.get("prompt", ""))[:prompt_limits.MAX_ALLOWED]' in src


def test_a_10k_prompt_fits_the_video_record():
    """A 10,000-character prompt is about 10 KB on the Videos row: far below the 150,000-byte inline limit of common/exec_input."""
    from common import exec_input
    item = {"prompt": "é" * 10_000}
    assert len(json.dumps(item, ensure_ascii=False).encode()) < exec_input.REQUEST_BYTES


def test_the_api_edge_does_not_keep_the_old_limit():
    """The API Gateway request model rejected a prompt over 2,000 characters before any Lambda ran: it now holds only the hard ceiling of prompt_limits (the knob is the launcher's)."""
    src = (LAMBDAS.parent / "backend_stack.py").read_text()
    m = re.search(r'"prompt": apigw\.JsonSchema\(type=apigw\.JsonSchemaType\.STRING, max_length=(\d+)\)', src)
    assert m and int(m.group(1)) == prompt_limits.MAX_ALLOWED


def test_the_api_edge_has_no_minimum_for_the_prompt():
    """R490: an empty or short prompt with own media is valid (the launcher fills in a default); a minimum at the edge made API Gateway answer the generic "Invalid request body" before any Lambda ran."""
    src = (LAMBDAS.parent / "backend_stack.py").read_text()
    m = re.search(r'"prompt": apigw\.JsonSchema\(([^)]*)\)', src)
    assert m and "min_length" not in m.group(1)
