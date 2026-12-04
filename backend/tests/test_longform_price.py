"""4 Dec 2026 (owner order: every voice at the best Polly engine; R358): the long-form voice surcharge (quote_api.longform_voice / longform_ref / with_longform, knob
`voice_longform_on`, rate `longform_credits_per_minute`). Deterministic: no AWS, no model, no Polly call.

Cost model (list prices per 1M characters, 4 Dec 2026, to be verified by the lead with the AWS Price List API: neural 16, generative 30, long-form 100): the surcharge covers the
EXTRA of long-form over generative (the class price already covers generative speech). P90 1,100 characters a spoken minute (catalogue, measured 4 Dec 2026: Gregory 1,022,
Patrick 990, Raul 962, Alba 954 cpm; the fastest voice of the catalogue 1,268) x 1.5 (repair rounds; long-form has no register retakes) x USD 70 per 1M = USD 0.1155 a started minute.
Prices verified with the AWS Price List API on 4 Dec 2026. OPT-IN ONLY (lead decision of 4 Dec 2026): only a Studio voice the creator picks or names pays it."""
import math

import pytest

from common import plans, pricing
import quote_api

LIST_USD_PER_M = {"neural": 16.0, "generative": 30.0, "long-form": 100.0}
P90_CHARS_PER_MIN = 1100.0
RETRY_FACTOR = 1.5
EXTRA_PER_MIN = P90_CHARS_PER_MIN * RETRY_FACTOR * (LIST_USD_PER_M["long-form"] - LIST_USD_PER_M["generative"]) / 1e6
NET_CREDIT_SCALE1 = 0.354        # plans knob net_credit_value_usd: the lowest paid credit (Max yearly) after the store cut
TYPICAL_MARGIN_MAX = 0.65        # AGENTS.md (R358): Max about 65 % after the 15 % store cut
V1 = {}                          # today's live model (v1, scale 1)
V2 = {"pricing_model": "v2", "credit_scale": 10, "credits_per_output_minute_long": 12, "credits_4k_per_minute_long": 60}
ON = {"voice_longform_on": True}


def test_the_cost_model_sizes_the_default_knob():
    assert abs(EXTRA_PER_MIN - 0.1155) < 1e-9
    per_min_ref = plans.KNOBS["longform_credits_per_minute"][0]
    assert per_min_ref == 10.0 and plans.KNOBS["voice_longform_on"][0] is False
    # one started minute of surcharge, in scale-1 credits, nets at least the extra cost / (1 - typical margin)
    assert per_min_ref / 10.0 * NET_CREDIT_SCALE1 * (1 - TYPICAL_MARGIN_MAX) >= EXTRA_PER_MIN


@pytest.mark.parametrize("minutes", [0.25, 1, 3, 6, 12])
@pytest.mark.parametrize("base", [V1, V2])
def test_price_against_cost_at_every_length(minutes, base):
    cfg = plans.clean_config({**base, **ON})
    ref = quote_api.longform_ref(minutes, "Gregory", cfg)
    plain = quote_api.price_of(minutes, None, None, cfg)
    lf = quote_api.price_of(minutes, None, None, cfg, lf_ref=ref, lf_voice="Gregory")
    scale = int(plain["scale"])
    added = lf["credits"] - plain["credits"]
    assert added == math.ceil(pricing.started_minutes(minutes) * 10 * scale / 10 - 1e-9) and added > 0
    revenue = added * NET_CREDIT_SCALE1 / scale
    cost = pricing.started_minutes(minutes) * EXTRA_PER_MIN       # P90, and by started minute (a 15 s video costs far less: conservative)
    assert 1 - cost / revenue >= TYPICAL_MARGIN_MAX, (minutes, base, revenue, cost)
    line = [x for x in lf["lines"] if x["key"] == "voice_longform"]
    assert len(line) == 1 and line[0]["credits"] == added and line[0]["detail"] == {"voice": "Gregory"} and line[0]["label_key"] == "credits.line.voice_longform"
    assert line[0]["unit"] == "credit" and line[0]["quantity"] * line[0]["rate"] >= added and "minute" not in str(line[0])   # this video's credits only, no per-minute rate
    assert [p for p in lf["parts"] if p["kind"] == "voice_longform"] == [{"kind": "voice_longform", "credits": float(added)}]


def test_the_knob_off_changes_nothing():
    for base in (V1, V2):
        cfg = plans.clean_config(base)
        assert quote_api.longform_voice({"voice": "Alba"}, "How do rainbows form?", "ES", cfg) is None
        assert quote_api.longform_voice({}, "How do rainbows form?", "US", cfg) is None
        assert quote_api.longform_ref(3, None, cfg) == 0
        for m in (0.25, 1, 3, 6, 12):
            a, b = quote_api.price_of(m, None, None, cfg), quote_api.price_of(m, None, None, cfg, lf_ref=0, lf_voice=None)
            assert a == b and pricing.fingerprint(a) == pricing.fingerprint(b)


def test_only_an_explicit_studio_voice_pays_it_while_the_knob_is_on(monkeypatch):
    monkeypatch.setenv("VIDEO_LANGUAGES", "en,es,fr")
    cfg = plans.clean_config(ON)
    assert quote_api.longform_voices() == {"Gregory", "Patrick", "Alba", "Raul"}               # Ruth and Danielle speak generative: never charged
    for picked in ("Gregory", "Alba", "Raul"):
        assert quote_api.longform_voice({"voice": picked}, "", None, cfg) == picked             # picked in the voice picker
    for picked in ("Ruth", "Matthew", "Lupe", "Sergio", "Lucia", "Amy", "none"):
        assert quote_api.longform_voice({"voice": picked}, "", "ES", cfg) is None
    # nothing picked: the default casting never gives a Studio voice, so no surcharge, for any language and region
    for lang, region in (("en", "US"), ("en", "GB"), ("es", "ES"), ("es", "MX"), ("es", "FR"), ("fr", "FR"), (None, None)):
        assert quote_api.longform_voice({"language": lang} if lang else {}, "How do rainbows form?", region, cfg) is None, (lang, region)
    # named in the words with a voice cue: the opt-in by words
    assert quote_api.longform_voice({}, "Explain how trains run, narrated by Raul", "ES", cfg) == "Raul"
    assert quote_api.longform_voice({}, "Cómo se hace el pan, con la voz de Alba", "ES", cfg) == "Alba"
    assert quote_api.longform_voice({}, "Use Gregory for a video about clouds", "US", cfg) == "Gregory"
    # a bare name is not a voice request
    assert quote_api.longform_voice({}, "The story of St Patrick's Day parades", "US", cfg) is None
    assert quote_api.longform_voice({}, "Wines of the Alba region in Italy", "IT", cfg) is None
    assert quote_api.longform_voice({"voice": "Matthew"}, "narrated by Raul", "US", cfg) is None   # the picker wins over the words
    assert quote_api.longform_ref(0.25, "Alba", cfg) == 10 and quote_api.longform_ref(12, "Alba", cfg) == 120 and quote_api.longform_ref(3, None, cfg) == 0


def test_one_pick_adds_exactly_one_line():
    for base in (V1, V2):
        cfg = plans.clean_config({**base, **ON})
        voice = quote_api.longform_voice({"voice": "Raul"}, "", "ES", cfg)
        r = quote_api.price_of(3, None, None, cfg, lf_ref=quote_api.longform_ref(3, voice, cfg), lf_voice=voice)
        assert [x["key"] for x in r["lines"]].count("voice_longform") == 1
        none = quote_api.longform_voice({}, "How do rainbows form?", "US", cfg)
        plain = quote_api.price_of(3, None, None, cfg, lf_ref=quote_api.longform_ref(3, none, cfg), lf_voice=none)
        assert plain == quote_api.price_of(3, None, None, cfg) and "voice_longform" not in [x["key"] for x in plain["lines"]]


def test_the_quote_token_binds_the_surcharge():
    cfg = plans.clean_config({**V2, **ON})
    lf = quote_api.price_of(2, None, None, cfg, lf_ref=20, lf_voice="Alba")
    assert pricing.fingerprint(lf) != pricing.fingerprint(quote_api.price_of(2, None, None, cfg))
    assert lf["inputs"]["voice_longform"] == 20 and lf["inputs"]["longform_voice"] == "Alba"


def test_the_line_has_words_in_english_and_spanish():
    from common import pricing_labels
    assert pricing_labels.EN["credits.line.voice_longform"] and pricing_labels.ES["credits.line.voice_longform"]
    assert not any(ch.isdigit() for ch in pricing_labels.EN["credits.line.voice_longform"] + pricing_labels.ES["credits.line.voice_longform"])


def test_the_margin_report_groups_speech_by_engine():
    import importlib.util
    import os
    spec = importlib.util.spec_from_file_location("margin_report", os.path.join(os.path.dirname(__file__), "..", "scripts", "margin_report.py"))
    mr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mr)
    row = {"status": "COMPLETE", "duration_s": 120, "credits_charged": 4, "credit_scale": 1}
    rows = [{**row, "c_speech": 0.054}, {**row, "c_speech": 0.06},
            {**row, "speech_engine": "long-form", "c_speech": 0.2, "price_longform": 2}, {**row, "speech_engine": "long-form", "c_speech": 0.19}]
    got = mr.speech_engine_line(rows)
    assert set(got["engines"]) == {"generative", "long-form"} and got["engines"]["long-form"]["n"] == 2
    assert got["longform"]["charged"] == 1 and got["longform"]["absorbed"] == 1 and got["longform"]["verdict"] == "ok"
    assert mr.speech_engine_line([{**row, "c_speech": 0.05}])["longform"] == {"n": 0, "verdict": "no data"}
