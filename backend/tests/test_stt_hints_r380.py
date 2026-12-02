"""R380: per-video STT hints (lv/stt_hints.py) and their hook (understand_media.glossary_words). Recorded transcripts, no AWS or model call."""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "lambdas"))
from lv import stt_hints as H  # noqa: E402
import understand_media as UM  # noqa: E402


def rows(text):
    return [[i * 0.4, i * 0.4 + 0.3, w, "S1"] for i, w in enumerate(text.split())]


def txt(r):
    return " ".join(w[2] for w in r)


def fix(text, prompt="", extra=(), lang="es-US"):
    doc = {"words": rows(text), "language": lang}
    new, fx = UM.glossary_words(doc, prompt, list(extra))
    return txt(new["words"]), fx


def test_owner_sentence_prompt_hint():
    out, fx = fix("Decirle a Cloud que escriba el correo", "Quiero un video sobre Claude, el asistente")
    assert out == "Decirle a Claude que escriba el correo" and fx and fx[0]["original"] == "Cloud"
    assert {"i", "t", "original", "replacement", "reason"} <= set(fx[0])


def test_board_label_cloud_alone():
    out, _ = fix("Cloud", "Cómo usar Claude para trabajar")
    assert out == "Claude"


def test_term_not_in_glossary_list_is_fixed_by_hint():
    # "Perplexity" is in no static list; the transcript heard "Perplexiti"/"Perplexiti,"
    out, fx = fix("Uso Perplexiti, para buscar", "Un video sobre Perplexity y su uso", lang="es-ES")
    assert out == "Uso Perplexity, para buscar" and fx[0]["reason"].startswith("hint:")
    out, _ = fix("Usé Notión para anotar", "Mi flujo con Notion", lang="es-ES")
    assert out == "Usé Notion para anotar"


def test_english_and_other_languages():
    out, _ = fix("I asked Cloud to draft it", "A short video about Claude", lang="en-US")
    assert out == "I asked Claude to draft it"
    out, _ = fix("Hablo de Midjorni mañana", "Prompts en Midjourney", lang="es-ES")
    assert out == "Hablo de Midjourney mañana"
    out, _ = fix("Je parle de Mistrale demain", "Une vidéo sur Mistral AI", lang="fr-FR")
    assert out == "Je parle de Mistral demain"


def test_real_cloud_without_hint_stays():
    for s in ("We moved the servers to the cloud computing platform", "Guardamos todo en la cloud", "The cloud storage is cheap"):
        assert fix(s, "Un video sobre cocina italiana", lang="en-US")[1] == []
        assert fix(s, "", lang="en-US")[1] == []


def test_cloud_with_computing_neighbours_keeps_cloud_for_hints():
    # hint layer alone (the older glossary lets the prompt's own word win): a real "cloud storage" with no AI neighbour stays even with a strong hint
    h = H.extract_hints([("prompt", "Un video sobre Claude")])
    r, fx = H.hint_fix(rows("Pasamos todo al cloud storage de Amazon"), h, "es")
    assert fx == [] and "cloud" in txt(r)
    r, fx = H.hint_fix(rows("Pasamos todo al Cloud, el asistente"), h, "es")
    assert fx and "Claude" in txt(r)


def test_weak_hint_cannot_touch_common_word():
    out, fx = fix("Mira el cloud ahora", "", [("doc", "Presentamos Claude hoy con Anthropic y Claude Code")], lang="es-ES")
    assert out == "Mira el cloud ahora" and fx == []
    out, fx = fix("Habla con cloud el asistente", "", [("doc", "Presentamos Claude hoy con Anthropic y Claude Code")], lang="es-ES")
    assert out == "Habla con Claude el asistente"   # AI neighbour ("asistente") allows a weak hint


def test_hint_words_and_common_words_are_not_changed():
    out, fx = fix("Claude y Claudia hablan del club", "Claude con Claudia", lang="es-ES")
    assert out == "Claude y Claudia hablan del club" and fx == []
    out, fx = fix("Ella es Claudia", "Mi video sobre Claude", lang="es-ES")
    assert out == "Ella es Claudia"          # longer name, not a near match
    out, fx = fix("hace mucho frío en el club", "Video sobre Claude")
    assert fx == []


def test_sentence_initial_only_hint_needs_capitalised_word():
    h = H.extract_hints([("prompt", "Decirle cosas bonitas")])
    assert h["decirle"]["firm"] is False
    r, fx = H.hint_fix(rows("quiero decirlo hoy"), h, "es")
    assert fx == []


def test_extract_hints():
    h = H.extract_hints([("prompt", 'Un video sobre "Notion" y YouTube, con ChatGPT. El plan es de Marta en AWS y la nube.'), ("title", "Mi lanzamiento"),
                         ("doc", "Anthropic lanzó Claude"), ("saved", "Zapier\nVideoMK")])
    for k in ("notion", "youtube", "chatgpt", "aws"[:3], "zapier", "videomk", "anthropic"):
        if len(k) >= H.MIN_HINT_LEN:
            assert k in h, k
    assert h["notion"]["strong"] and not h["anthropic"]["strong"] and h["zapier"]["firm"]
    assert "video" not in h and "plan" not in h
    big = " ".join(f"Marca{chr(97 + i % 26)}{chr(97 + i // 26)}x" for i in range(300))
    assert len(H.extract_hints([("prompt", big * 5)])) <= H.MAX_HINTS


def test_sound_keys():
    assert H.sound_key("Cloud", "es") == H.sound_key("Claude", "es") == H.sound_key("clod", "en") == H.sound_key("claud", "fr")
    assert H.sound_key("", "en") == ""
    assert H.near_match("Cloud", "Claude", "es") and H.near_match("Club", "Claude", "es") is None
    for lang in ("es", "en", "fr", "de", "it", "pt"):
        assert isinstance(H.sound_key("Anthropic", lang), str)


def test_deterministic_pure_and_never_raises():
    w = rows("Decirle a Cloud y Cloud otra vez")
    a = H.hint_fix(w, H.extract_hints([("prompt", "sobre Claude")]), "es")
    b = H.hint_fix(w, H.extract_hints([("prompt", "sobre Claude")]), "es")
    assert a == b and w[2][2] == "Cloud"
    assert H.hint_fix([["bad"], [1, 2, None, 3]], {"x": {}}, "es")[1] == []
    assert H.hint_fix([], {}, "es") == ([], []) and UM.glossary_words(None, "x") == (None, [])


def test_punctuation_kept_and_log_has_time():
    out, fx = fix("Dile a Cloud, por favor.", "Sobre Claude")
    assert out == "Dile a Claude, por favor." and fx[0]["t"] == 0.8


def test_recording_doc_gets_fixes(monkeypatch):
    _, fx = fix("Decirle a Cloud", "Sobre Claude")
    assert fx and fx[0]["original"] == "Cloud"


def test_clip_transcript_text_fix_and_plan_asset_hook():
    from common import vidup
    t, fx = H.fix_text("Dile a Cloud, que  escriba", "Un video sobre Claude")
    assert t == "Dile a Claude, que  escriba" and fx == [{"original": "Cloud,", "replacement": "Claude,"}]
    assert H.fix_text("Todo en el cloud computing", "Un video sobre cocina")[0] == "Todo en el cloud computing"
    rec = {"clip_id": "c1", "w": 10, "h": 10, "duration": 3.0, "audio_used": True, "transcript": "Dile a Cloud que escriba", "lines": [], "summary": "s"}
    assert vidup.assets_for_plan([rec], "Sobre Claude")[0]["speech"] == "Dile a Claude que escriba"
    assert vidup.assets_for_plan([rec])[0]["speech"] == "Dile a Cloud que escriba"


def test_prompt_terms_capped():
    h = H.extract_hints([("prompt", "Hablo de Claude y Anthropic con Perplexity")])
    s = H.prompt_terms(h, 200)
    assert s.startswith("Terms:") and "Claude" in s and len(s) <= 200 and not s.endswith(",")
    assert len(H.prompt_terms(h, 20)) <= 20 and H.prompt_terms({}, 200) == ""
