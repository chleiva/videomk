"""R428: the SHIPPED library files (engine/assets/sfx/) are what the docs say they are: small, clean in name, licensed, loudness-matched, aligned with the search index, and nothing tonal or "weird" got in by name.
Offline, no model, no network. The index rows are recorded Cohere embeddings, so the search test uses them as the recorded queries."""
import json
import os
import re
import subprocess

import numpy as np
import pytest

from engine import audio, media
from engine import sfx_library as S

D = S.ASSET_DIR
MAN = os.path.join(D, "manifest.json")
pytestmark = pytest.mark.skipif(not os.path.exists(MAN), reason="library not built")
FORBIDDEN = re.compile(r"\b(bell|bells|chime|chimes|ding|sparkle|ping(?! pong)|boing|cartoon|stinger|jingle|beep|siren|scream|laugh|creepy|glitch)\b", re.I)


def clips():
    return json.load(open(MAN))["clips"]


def test_manifest_is_complete_and_licensed():
    man = json.load(open(MAN))
    cs = man["clips"]
    assert len(cs) >= 200
    assert len({c["id"] for c in cs}) == len(cs)
    for c in cs:
        for k in ("id", "concept", "group", "tier", "title", "description", "event", "intensity", "mood", "seconds", "lufs", "source", "licence", "prompt", "seed", "file", "bytes"):
            assert k in c and c[k] not in (None, ""), (c["id"], k)
        assert c["source"] == "stabilityai/stable-audio-3-small-sfx" and c["licence"] == "stability-community-output"
        assert c["tier"] in ("core", "content") and c["intensity"] in ("soft", "medium", "firm")
        assert os.path.exists(os.path.join(D, c["file"])) and os.path.getsize(os.path.join(D, c["file"])) == c["bytes"]
    assert os.path.exists(os.path.join(D, "NOTICE.txt"))
    assert "Stability AI Community License" in open(os.path.join(D, "NOTICE.txt")).read() and "Gemma Terms of Use" in open(os.path.join(D, "NOTICE.txt")).read()


def test_the_audio_stays_small():
    total = sum(os.path.getsize(os.path.join(D, f)) for f in os.listdir(D))
    assert total < 15 * 1024 * 1024, total      # the engine zip has about 64 MB of headroom under Lambda's 250 MB (docs/SFX_LIBRARY_R428.md)


def test_no_tonal_or_weird_word_in_any_name_or_description():
    for c in clips():
        text = " ".join([c["id"], c["concept"], c["title"], c["description"], c["event"], " ".join(c["mood"])])
        text = re.sub(r"\b(no|never a|never|not)\s+\w+", " ", text, flags=re.I)   # "no beep", "never a bell": saying what a sound is NOT is how the descriptions keep it clean
        assert not FORBIDDEN.search(text), (c["id"], FORBIDDEN.search(text).group(0))


def test_loudness_is_matched_and_peaks_are_low():
    for c in clips():
        assert -35.0 <= c["lufs"] <= -22.5, (c["id"], c["lufs"])   # stored at -24; a spiky click is held under -3 dBFS peak, so it can sit up to ten LU lower, which only makes it quieter
        assert c["peak_db"] <= -2.5, (c["id"], c["peak_db"])
        assert 0.05 <= c["seconds"] <= 4.0


def test_index_is_aligned_unit_float16_and_finds_each_clip_by_its_own_vector():
    p = os.path.join(D, "index.npy")
    assert os.path.exists(p)
    v = np.load(p)
    assert v.dtype == np.float16 and v.shape == (len(clips()), 1024)
    S.reset()
    lib = S.load()
    assert lib["vectors"] is not None
    n = np.linalg.norm(lib["vectors"], axis=1)
    assert np.allclose(n, 1.0, atol=1e-3)
    for i in range(0, len(clips()), max(1, len(clips()) // 25)):   # a sample of rows as recorded queries
        top = S.search("x", k=1, embed=lambda q, i=i: lib["vectors"][i], asset_dir=D)
        assert top[0]["id"] == clips()[i]["id"]


def test_every_event_has_a_clean_clip_or_stays_silent():
    S.reset()
    lib = S.load()
    have = {k: len(S.candidates_for(k, lib)) for k in S.EVENT_CONCEPTS}
    assert have["chapter_start"] >= 2 and have["scene_cut"] >= 1      # what the Documentary and every other policy needs at least
    for k, n in have.items():
        for c in S.candidates_for(k, lib):
            assert c["tier"] == "core"               # events only ever use the core groups


def test_core_clips_decode_and_do_not_clip(tmp_path):
    cs = [c for c in clips() if c["tier"] == "core"][:: max(1, len([c for c in clips() if c["tier"] == "core"]) // 20)]
    for c in cs:
        x = S.decode(os.path.join(D, c["file"]), 44100, media.ffmpeg_bin())
        assert x.size > 0 and float(np.max(np.abs(x))) < 0.8, c["id"]
        assert abs(x.size / 44100 - c["seconds"]) < 0.12
