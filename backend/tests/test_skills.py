import re

import pytest

from engine import research, skills
from engine.v3 import director as v3
from tests.v3_fake import Fake, TRACKS, fixture


def test_every_skill_file_is_well_formed_small_and_unique():
    sk = skills.load()
    assert len(sk) >= 16
    always = [s for s in sk.values() if s.always]
    assert sorted(s.id for s in always) == ["outstanding-video", "publish-quality"], "the two common guides are always on"
    for s in sk.values():
        cap = skills.MAX_ALWAYS_CHARS if s.always else skills.MAX_PLATFORM_CHARS if s.platform else skills.MAX_BODY_CHARS
        assert s.name and s.body and len(s.body) <= cap, (s.id, len(s.body))
        assert re.match(r"^[a-z][a-z0-9-]+$", s.id)
        assert s.always or s.auto or len(s.pick) >= 20, f"{s.id} needs a 'pick' line the selector can use"
        assert s.body.lstrip().startswith("- "), f"{s.id} should be imperative bullets"
        assert "TODO" not in s.body and "{" not in s.body and "}" not in s.body
    assert skills.DEFAULT_SKILL in sk


def test_the_catalog_for_the_selector_lists_every_type_and_never_the_always_on_guide():
    cat = skills.catalog_text()
    for s in skills.load().values():
        assert (f"- {s.id}:" in cat) == (not s.always and not s.auto)


@pytest.mark.parametrize("answer,expected", [
    ('{"types": ["news-explainer"]}', ["news-explainer"]),
    ('{"types": ["history-story", "product-marketing", "funny-light"]}', ["history-story", "product-marketing"]),   # at most two
    ('Sure! {"types": ["coding-tutorial"]} hope that helps', ["coding-tutorial"]),
    ('{"types": ["publish-quality", "made-up", "kids-family", "kids-family"]}', ["kids-family"]),                   # not the always-on one, no invented ids, no duplicates
    ('{"types": []}', ["explainer-education"]),
    ("I think this is about history", ["explainer-education"]),
    ("", ["explainer-education"]),
    ('{"types": "news-explainer"}', ["explainer-education"]),
])
def test_the_producer_picks_one_or_two_valid_guides_and_defaults_safely(answer, expected):
    seen = {}
    def ask(system, user):
        seen["system"], seen["user"] = system, user
        return answer
    assert skills.select("a request", ask, 5) == expected
    assert "- news-explainer:" in seen["system"] and "a request" in seen["user"] and "5 minutes" in seen["user"]


def test_a_failing_selector_never_stops_a_video():
    def boom(system, user):
        raise RuntimeError("model down")
    assert skills.select("x", boom) == ["explainer-education"]


def test_the_rendered_craft_text_has_the_always_on_guide_first_then_the_picked_ones():
    t = skills.render(["news-explainer", "history-story"])
    assert t.index("Publish quality") < t.index("News and current affairs") < t.index("History")
    assert "use one only if it appears in the scene list above" in t
    assert skills.render([]).count("###") == 2 and "Publish quality" in skills.render([])
    assert skills.render(["nope"]).count("###") == 2                         # an unknown id is ignored


@pytest.fixture
def stub_research(monkeypatch):
    for k in ("VECTOR_SCENES", "POLYGLOT", "BG_ANIMATED", "BG_LOOPS"):
        monkeypatch.setenv(k, "0")
    monkeypatch.setattr(research, "gather_notes", lambda topic, **k: (fixture("en_3min")["notes"], [{"title": "Vaccine", "url": "https://en.wikipedia.org/wiki/Vaccine", "publisher": "Wikipedia"}]))


def _direct(prompt, skills_picked, fixture_name="en_3min", minutes=3.0, **kw):
    """Engine v3's director over recorded model answers (no model, no network); the producer's small call (s0) picks `skills_picked`."""
    fx = fixture(fixture_name)
    fake = (StagedFake if "outline" in fx else Fake)(fx, s0=lambda kind: {"language": "en", "variant": "", "skills": skills_picked, "visual": False})
    res = v3.direct(prompt, minutes=minutes, language="en", music_tracks=TRACKS, chat=fake, ask_small=lambda s, u, n=120: "", ask_big=lambda s, u, **k: "{}", **kw)
    assert res["legit"] and res["plan"]["planner"] == "v3", res["research"].get("v3_fallback")
    return res, fake


def test_the_director_gives_the_chosen_guides_to_the_model_and_records_them(stub_research):
    out, fake = _direct("What happened in the news today", ["news-explainer"])
    assert out["plan"]["skills"] == ["news-explainer"] and out["research"]["skills"] == ["news-explainer"]
    system = fake.of("s1")[0]["messages"][0]["content"]
    assert "Inverted pyramid" in system and "Tell it as a story with people in it" not in system


class StagedFake(Fake):
    """The staged fixture: the outline call (s1o) and one beat sheet and one props call per section."""

    def kind(self, system, thinking, many):
        if system.startswith("You are the head writer"):
            return "s1o"
        return super().kind(system, thinking, many)

    def __call__(self, system, messages, **kw):
        kind = self.kind(system, kw.get("thinking"), len(messages) > 1)
        if kind in ("s1o", "s1", "s2"):
            m = re.search(r"ONE SECTION, (\d+) of", messages[0]["content"]) or re.search(r"Intent: scene (\d+)\.", messages[0]["content"])
            k = int(m.group(1)) - 1 if m else 0
            self.over = {**self.over, kind: (lambda _k, kind=kind, k=k: self.fx["outline"] if kind == "s1o" else self.fx[kind][min(k, len(self.fx[kind]) - 1)])}
        return super().__call__(system, messages, **kw)


def test_a_long_video_gives_the_guides_to_the_outline_and_every_section(stub_research):
    out, fake = _direct("The history of the Roman Empire", ["history-story"], "staged_12min", 12.0)
    assert out["plan"]["skills"] == ["history-story"]
    calls = [c for c in fake.calls if c["kind"] in ("s1o", "s1")]
    assert len(calls) == 9 and all("Craft guide for this kind of video" in c["messages"][0]["content"] for c in calls)
    assert all("Tell it as a story with people in it" in c["messages"][0]["content"] for c in calls)


def test_the_photo_guide_is_automatic_never_offered_to_the_selector_and_always_added_with_photos(stub_research):
    sk = skills.load()
    assert sk["photo-memories"].auto and "photo-memories" not in skills.catalog_text()
    assert skills.select("a video of my trip", lambda s, u: '{"types": ["photo-memories", "travel-places"]}') == ["travel-places"]      # the model cannot pick it
    sheet = {"legit": True, "title": "Our week in Lisbon", "description": "A week of trams and tiles. Photos from the trip.", "mood": "bright", "theme": "sunrise", "voices": [{"id": "narrator"}], "sources_used": [],
             "beats": [{"narration": "We landed in Lisbon on a bright Saturday morning, and the city was already humming.", "scene_type": "image", "intent": "arrival", "media": ["P1"]},
                       {"narration": "The old trams climbed the steep streets, and every corner had a view worth stopping for.", "scene_type": "gallery", "intent": "trams and views", "media": ["P2", "P3"]},
                       {"narration": "By evening we were tired, happy, and already planning the next trip together.", "scene_type": "image", "intent": "sunset", "media": ["P4"]}]}
    scenes = {"beats": [{"n": 1, "scene_type": "image", "props": {"image_query": "arrival in Lisbon", "alt": "Arriving in Lisbon"}},
                        {"n": 2, "scene_type": "gallery", "props": {"image_queries": ["trams", "streets"], "alt": "trams and streets"}},
                        {"n": 3, "scene_type": "image", "props": {"image_query": "sunset over the river", "alt": "Sunset"}}]}
    photos = [{"id": f"P{i}", "key": f"k{i}", "w": 1600, "h": 1200, "orientation": "landscape", "caption": f"photo {i} of the trip"} for i in range(1, 6)]
    fake = Fake(dict(fixture("en_3min"), s1=[sheet], s2=[scenes]), s0=lambda kind: {"language": "en", "variant": "", "skills": ["travel-places"], "visual": False})
    out = v3.direct("my trip to Lisbon", minutes=0.5, language="en", music_tracks=TRACKS, chat=fake, ask_small=lambda s, u, n=120: "", ask_big=lambda s, u, **k: "{}", photos=photos)
    assert out["plan"]["skills"][0] == "photo-memories" and "Let the pictures breathe" in fake.of("s1")[0]["messages"][0]["content"]
    assert (out["plan"]["intro_s"], out["plan"]["outro_s"]) == (v3.SHORT_PHOTO_INTRO_S, v3.SHORT_PHOTO_OUTRO_S)
    no_photos, _ = _direct("how rainbows form", ["explainer-education"])
    assert "photo-memories" not in no_photos["plan"]["skills"] and "intro_s" not in no_photos["plan"]


# ----- platform guides (docs/SKILLS.md): loaded deterministically from the `platform` create option
def test_every_platform_in_the_create_options_has_a_guide_file():
    from engine import format_options
    for pid in format_options.PLATFORM_IDS:
        s = skills.platform_skill(pid)
        assert s is not None and s.platform == pid and s.auto and not s.always, pid
        assert s.id == "platform-" + pid.replace("_", "-")
        assert s.id not in skills.catalog_text(), "the producer never sees a platform guide"
    assert len({skills.platform_skill(p).id for p in format_options.PLATFORM_IDS}) == len(format_options.PLATFORM_IDS)


@pytest.mark.parametrize("platform", [None, "", "myspace", "TikTok", 7])
def test_an_unknown_platform_has_no_guide(platform):
    assert skills.platform_skill(platform) is None
    assert "Platform:" not in skills.render(["news-explainer"], platform)


def test_render_order_is_common_then_platform_then_content_and_is_deterministic():
    out = skills.render(["news-explainer", "history-story", "platform-tiktok"], "tiktok")
    pos = [out.index(f"### {n}") for n in ("Ten principles of an outstanding video", "Publish quality", "Platform: TikTok (vertical)", "News and current affairs", "History")]
    assert pos == sorted(pos) and "platform-tiktok" not in out and out.count("Platform: TikTok") == 1
    assert out == skills.render(["news-explainer", "history-story", "platform-tiktok"], "tiktok")
    for pid in ("youtube", "linkedin"):
        assert skills.render([], pid).count("###") == 3          # two common guides and the platform guide
    assert skills.render(["news-explainer"]) == skills.render(["news-explainer"], None)


def test_the_common_guides_are_in_every_video():
    for platform in (None, "youtube", "x"):
        out = skills.render([], platform)
        assert "Publish quality" in out and "Ten principles" in out
