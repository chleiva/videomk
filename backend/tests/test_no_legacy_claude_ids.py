"""No pre-5 Claude model id (Claude 2, Instant, 3, 3.5, 3.7, 4.x) may appear in source code (owner, 2 Dec 2026: Haiku 3 was found twice and removed).
Docs, changelogs, test evidence and audit runs are history and are not scanned. No model, no AWS call."""
import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[2]
# anthropic.claude-3-haiku..., claude-3-5-sonnet, claude-v2, claude-instant, claude-sonnet-4-5, claude-opus-4-1, claude-haiku-4-5, ...
LEGACY = re.compile(r"claude[-_.](?:v?[1-4](?![0-9])|instant|(?:sonnet|haiku|opus)[-_.][1-4](?![0-9]))", re.I)
CODE_EXT = {".py", ".ts", ".tsx", ".js", ".jsx", ".json", ".yml", ".yaml", ".sh", ".kt", ".java", ".swift", ".dart", ".toml", ".cfg", ".txt"}
SKIP_DIRS = ("docs/", "test-evidence/", "node_modules/", "cdk.out/")
SELF = "backend/tests/test_no_legacy_claude_ids.py"


def _files():
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    for f in out:
        if f and pathlib.Path(f).suffix in CODE_EXT and not f.startswith(SKIP_DIRS) and f != SELF:
            yield f


def test_scanner_pattern_catches_old_ids_and_spares_new_ones():
    for bad in ("anthropic.claude-3-haiku-20240307-v1:0", "claude-3-5-sonnet", "claude-v2", "claude-instant-v1",
                "us.anthropic.claude-sonnet-4-6", "claude-haiku-4-5-2025", "claude-opus-4-8"):
        assert LEGACY.search(bad), bad
    for good in ("global.anthropic.claude-haiku-5-5", "global.anthropic.claude-sonnet-5-5", "claude-opus-5", "claude-fable-5"):
        assert not LEGACY.search(good), good


def test_no_pre5_claude_model_id_in_code():
    hits = []
    for f in _files():
        try:
            text = (ROOT / f).read_text(errors="ignore")
        except OSError:
            continue
        for i, line in enumerate(text.split("\n"), 1):
            if LEGACY.search(line):
                hits.append(f"{f}:{i}: {line.strip()[:120]}")
    assert not hits, "pre-5 Claude model ids found:\n" + "\n".join(hits)
