"""R504 (docs/END_HOLD_AND_PICTURE_LABELS_2026-12-04.md "R504: stock-clip name lines"; deploy log 04d section 4): a stock clip shows a name line ONLY when the label is a proper name its own ledger
record supports. The planner's description of the clip ("close view of a sleeping cat breathing gently") is no name line. Photographs keep their rules. Deterministic: the labels and ledger titles
of the round 5 QA videos (A1, A3, B1, B2, D1), no model, no AWS. USD 0."""
import pytest

from common import ai_knobs
from engine import qa_defects_r487 as q87, style_plan

CATS_TAGS = "cat, kitten, kitty, feline, bed, adorable, close-up, cute, domestic, domestic cat, floor lamp, focus, fur, indoors, lazy"   # A1 and B1 (Pixabay tags)
LAP_TAGS = "cat, sleep, pet, animal, cozyness, white cat, domestic cat"                                                            # B1 / B2
SKY_TAGS = "clouds, cloudscape, wind, nature, blue sky"                                                                           # A3
LONGS = "Lenticular cloud over Longs Peak, Colorado (time lapse)"                                                                # A3 (a NASA/Wikimedia-style title)
BAKERY = "dough, woman, working, equipment, loaf, manufacture, meal, tasty, bake, baker, bakery, bread, closeup, cook, cooking, fl"  # D1


@pytest.fixture(autouse=True)
def knobs():
    ai_knobs.set({"sourcing_v2_on": True})
    yield
    ai_knobs.set({})


def scene(typ, alt, **props):
    return {"id": "c", "type": typ, "start": 0.0, "duration": 6.0, "props": {"asset": "c.mp4" if typ == "clip" else "p.jpg", "alt": alt, "credit": "Video: someone / Pixabay", **props}}


def plan_of(ledgers, language="en", **extra):
    media = {"ledgers": [{"source": "pixabay", "id": str(i), "title": t} for i, t in enumerate(ledgers)]} if ledgers else {}
    return {"visual_style": "editorial", "look": {}, "language": language, "beats": [{"id": "c", "media": media}], **extra}


def strap(typ, alt, ledgers, language="en", **props):
    sc = [scene(typ, alt, **props)]
    style_plan.assign(sc, plan_of(ledgers, language))
    return ((sc[0]["props"].get("overlay") or {}).get("lt") or {}).get("a")


# the straps round 5 drew on stock clips: descriptions, now none
@pytest.mark.parametrize("alt,ledger,lang", [
    ("close view of a sleeping cat breathing gently", CATS_TAGS, "en"),       # A1 (shown on QA)
    ("campo abierto bajo cielo despejado", SKY_TAGS, "es"),                   # A3 (shown on QA)
    ("Domestic cat resting on a person's lap", LAP_TAGS, "en"),               # B1 (shown on QA): a sentence-initial capital is no name
    ("Calm cat being gently petted on a sofa", CATS_TAGS, "en"),              # B1 (shown on QA)
    ("Gato doméstico descansando en el regazo de una persona", LAP_TAGS, "es"),   # B2
    ("hands working dough on floured table in bakery", BAKERY, "en"),         # D1
    ("cima de montaña bajo cielo azul intenso", LONGS, "es"),                 # A3: the record has a name, the label does not
])
def test_a_clip_description_is_no_name_line(alt, ledger, lang):
    assert not q87.clip_name_supported(alt, ledger)
    assert strap("clip", alt, [ledger], lang) is None


@pytest.mark.parametrize("alt,ledgers,shown", [
    ("Golden Gate Bridge in fog", ["golden gate bridge, san francisco, fog"], "Golden Gate Bridge in fog"),   # a proper name the tags support: kept as written
    ("Longs Peak at dusk", [LONGS], "Longs Peak at dusk"),
    ("Lenticular cloud over Longs Peak", [LONGS], "Lenticular cloud over Longs Peak"),
    ("Eiffel Tower at night", ["paris, night", "eiffel tower, illuminated"], "Eiffel Tower at night"),        # a montage: any of its clips' records
    ("Colorado mountains", [LONGS], "Colorado mountains"),                                                   # a lone first word the record writes as a name
])
def test_a_supported_proper_name_is_kept(alt, ledgers, shown):
    assert strap("clip", alt, ledgers) == shown


@pytest.mark.parametrize("alt,ledgers", [
    ("Eiffel Tower at night, Paris", ["paris, night, city, lights"]),   # a name the record does not support (R499 (2))
    ("Paris at night", ["paris, night, city, lights"]),                  # a lone first capital the record writes in small letters: no proof it is a name on this clip
    ("Eiffel Tower at night", []),                                      # no record: nothing supports it
])
def test_an_unsupported_or_unprovable_name_is_dropped_never_swapped(alt, ledgers):
    assert strap("clip", alt, ledgers) is None


def test_an_illustrative_clip_keeps_its_notice():
    assert strap("clip", "close view of a sleeping cat breathing gently", [CATS_TAGS], pic_kind="illustrative") == "Illustrative image"


def test_photographs_keep_their_rules():
    """Round 5's photograph straps are unchanged: a lower-case description on a photograph stays (A3), a record-supported label stays (A2), and R487's swap still works."""
    assert strap("image", "puesta de sol roja en el mar", [], "es", pic_meta="Coastline at sunset").startswith("puesta de sol roja")   # (the editorial preset's word limit shortens it, as before)
    assert strap("image", "Honeycomb with hexagonal cells filled with honey", [],
                 pic_meta="close-up of golden honeycomb hexagon cells filled with thick honey, soft natural light").startswith("Honeycomb with hexagonal cells")
    assert strap("image", "Lunar Module Eagle", ["nothing alike"], pic_meta="Final checkout of Apollo 11 Lunar Module") == "Lunar Module"


def test_the_creators_own_clip_and_the_knob_off_are_untouched():
    assert strap("clip", "close view of a sleeping cat breathing gently", [CATS_TAGS], user_clip="u1") is None   # own clips never get a strap (as before)
    ai_knobs.set({})
    assert strap("clip", "close view of a sleeping cat breathing gently", [CATS_TAGS]).startswith("close view of a sleeping cat")   # rides on sourcing_v2_on, as R499 (2)
