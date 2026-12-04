"""R503 (deploy log 04c, V3): "2014-10-18 Suckling His Blankey", the record title of an Openverse photograph (its uploader's date-prefixed file name), was drawn as the picture's name line in a
video about cats. File names, date-prefixed titles, camera and phone file patterns and camera models never become on-screen text. Deterministic: the saved QA timeline of V3, replayed
through engine/style_plan.assign (the lower third). No model, no render, USD 0."""
import copy
import json
import os

import pytest

from common import ai_knobs
from engine import qa_defects_r440 as qd, qa_defects_r487 as q87, style_plan

HERE = os.path.dirname(os.path.abspath(__file__))
V3 = json.load(open(os.path.join(HERE, "fixtures", "r503_raw_titles", "v3_cats_timeline.json"), encoding="utf-8"))
RAW = ["2014-10-18 Suckling His Blankey", "18.10.2014 beach day", "Kitten 2014-10-18", "2019_07_12 picnic", "IMG_2041", "IMG 2041", "DSC01234.JPG", "DSCN0042", "PXL_20230512_101112",
       "MVIMG_20200101", "WhatsApp Image 2023-05-01 at 10.11.12", "Screenshot 2024", "Captura de pantalla", "Canon EOS 5D Mark II", "iPhone 12 Pro", "Nikon D750", "Samsung Galaxy S21",
       "holiday photo.heic.jpg"]
NAMES = ["Kennedy Space Center, 1969", "Apollo 11 launch", "Golden Gate Bridge at night.jpg", "Andromeda Galaxy M31", "Mount Fuji 2019", "Boeing 747 landing", "Canon in D", "Sony headquarters",
         "Suckling His Blankey", "2020 Olympics", "Saturn V rollout", "Neil Armstrong with Jack Reeder.jpg"]


@pytest.fixture(autouse=True)
def knobs():
    ai_knobs.set({"sourcing_v2_on": True})
    yield
    ai_knobs.set({})


@pytest.mark.parametrize("t", RAW)
def test_a_files_or_a_cameras_name_is_raw(t):
    assert qd.raw_title(t) and qd.real_caption(t, 5) == "" and q87.record_label(t, 5) == ""


@pytest.mark.parametrize("t", NAMES)
def test_real_titles_are_not(t):
    assert not qd.raw_title(t)


def scenes():
    out = []
    for s in copy.deepcopy(V3["scenes"]):
        s.pop("overlay_on_qa")
        out.append(s)
    return out


def plan():
    return {**V3["plan"], "beats": [{"id": i} for i in V3["beat_ids"]]}


def straps(sc):
    return [((s["props"].get("overlay") or {}).get("lt") or {}).get("a") for s in sc]


def test_v3_qa_drew_the_file_title_and_the_replay_no_longer_does():
    assert [((s["overlay_on_qa"] or {}).get("lt") or {}).get("a") for s in V3["scenes"]][2] == "2014-10-18 Suckling His Blankey"
    sc = scenes()
    style_plan.assign(sc, plan())
    got = straps(sc)
    assert got[0] is None   # QA drew the planner's "Domestic cat resting on a person's lap" on the clip; since R504 a stock clip's description is no name line
    assert not any(a and qd.raw_title(a) for a in got) and got[2] in (None, "")
    assert all("2014" not in json.dumps(s["props"].get("overlay") or {}) for s in sc)


@pytest.mark.parametrize("title", RAW)
def test_no_raw_title_reaches_the_strap_of_a_picture_whatever_the_planner_wrote(title):
    for alt in ("Cat kneading a blanket, making biscuits", "Golden Gate Bridge in fog", title):
        sc = scenes()
        sc[2]["props"].update(alt=alt, pic_meta=title)
        style_plan.assign(sc, plan())
        a = straps(sc)[2]
        assert not (a and qd.raw_title(a)), (alt, title, a)


def test_a_good_record_title_still_makes_a_label():
    """Nothing else changed: a label the record supports stays, and a real record title is still a label of its own (R487's fallback)."""
    sc = scenes()
    sc[2]["props"].update(alt="Golden Gate Bridge in fog", pic_meta="Golden Gate Bridge in fog, San Francisco")
    style_plan.assign(sc, plan())
    assert straps(sc)[2] == "Golden Gate Bridge in fog"
    assert q87.record_label("Apollo 11 Recovery Area - GPN-2002-000051") == "Apollo 11 Recovery Area" and q87.record_label("Neil Armstrong with Jack Reeder.jpg") == "Neil Armstrong with Jack Reeder"
    assert qd.real_caption("Golden Gate Bridge in fog, San Francisco", 5) == "Golden Gate Bridge in fog"
