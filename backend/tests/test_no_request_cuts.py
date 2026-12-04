"""Slice 4 of docs/AI_FLOW_REDESIGN.md (4.7, "a test forbids new ones"): no code under lambdas/ may cut the creator's request to its first characters on the way to a model.
A small step reads the request through `common/creative_brief.small_text(text, limit)` (knob off: the first characters, as before; knob on: the subject, the start AND the end),
the reading call and the writer read it whole. A new `prompt[:600]` fails here; a cut that is NOT a model input (a log line, a display title, a table attribute) is listed
in ALLOWED with its reason."""
import os
import re

ROOT = os.path.join(os.path.dirname(__file__), "..", "lambdas")
# a name that holds the creator's request (or the text made from it), cut by a literal slice: prompt[:600], (prompt or '')[:600], str(request)[:700], topic[:600], brief[:1500]
CUT = re.compile(r"""(?<![\w.])(?:str\()?\(?\s*(?P<name>prompt|own_prompt|full_prompt|request|topic)\b(?:\s+or\s+(?:''|""))?\s*\)?\)?\s*\[\s*:\s*(?P<n>\d{2,5})\s*\]""")

# (file, the matched text): cuts that are not a model input of the request. Every one has a reason.
ALLOWED = {
    ("lv/jobs.py", "prompt[:600]"): "a table attribute of a long-video job row (stored, never sent to a small step from here)",
    ("common/stt.py", "prompt[:400]"): "the vocabulary hint of a dictation (speech to text), not the creator's request",
    ("engine/image_ondemand.py", "prompt[:30000]"): "the image model's own input limit for a picture prompt the engine wrote",
}


def _cuts():
    found = []
    for base, _, files in os.walk(ROOT):
        if any(part in base for part in ("__pycache__", "/layers", "/node_modules")):
            continue
        for name in files:
            if not name.endswith(".py"):
                continue
            path = os.path.join(base, name)
            rel = os.path.relpath(path, ROOT)
            for n, line in enumerate(open(path, encoding="utf-8"), start=1):
                code = line.split("   #")[0]
                for m in CUT.finditer(code):
                    if (rel, m.group(0).strip()) in ALLOWED:
                        continue
                    found.append((rel, n, m.group(0).strip(), code.strip()[:160]))
    return found


def test_the_pattern_sees_the_cuts_this_slice_removed():
    for sample in ("user = f'Request: {text} {prompt[:600]}'", "ask(S, f\"Video request: {(prompt or '')[:600]}\")", "x = str(prompt)[:700]", "ask(q, topic[:600])", "f'{request[:1500]}'", "own_prompt[:400]"):
        assert CUT.search(sample), sample
    for fine in ("creative_brief.small_text(prompt, 600)", "prompt[:prompt_limits.MAX_ALLOWED]", "e.get('prompt', '')[:200]", "title[:80]", "my_prompt_list[:3]"):
        assert not CUT.search(fine), fine


def test_no_request_cut_outside_small_text():
    found = _cuts()
    assert not found, "a request is cut to its first characters; use common/creative_brief.small_text(text, limit) (docs/AI_FLOW_REDESIGN.md 4.7):\n" + "\n".join(f"{f}:{n}: {m}   | {c}" for f, n, m, c in found)


def test_the_small_steps_of_the_design_all_go_through_small_text():
    """The call sites named in appendix A4 (and the ones found beside them): each reads the request through small_text."""
    want = {"engine/v3/small.py": 2, "engine/art_direction.py": 1, "engine/whiteboard_policy.py": 1, "engine/vector_policy.py": 2, "engine/research.py": 1, "engine/skills.py": 1, "engine/language.py": 1,
            "engine/background.py": 1, "engine/polyglot.py": 1, "engine/curate.py": 3, "engine/quality.py": 1, "engine/researcher.py": 1, "engine/whiteboard/retrieval.py": 1}
    for rel, n in want.items():
        src = open(os.path.join(ROOT, rel), encoding="utf-8").read()
        calls = len(re.findall(r"small_text\((?!text: Any|text, limit\))", src))
        assert calls >= n, (rel, calls, n)
