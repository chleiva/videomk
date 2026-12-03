"""R451 (docs/QA_DEFECTS3_R451.md): deterministic helpers for the defects the R449 verification video showed (docs/QA_VERIFY_R449.md, N1 to N6). No model, no network, USD 0. Everything here is read only behind the
existing knobs (`sourcing_v2_on`, with `scene_i18n_on` for the words); with the knobs off nothing in this module runs.

  file_id / dedupe_infos   N1   one sharp use of a picture FILE in a video (the same Commons file stored once per beat is one file): a gallery never shows a file twice, a second beat that got the same file loses it
  names_subject            N1   a gallery shot about one person looks first at the pictures that name that person, the group portrait after them
  notice                   N2   the "Illustrative image" words, in the video's language (engine/scene_i18n.py when its knob is on)
  people_picture           N3   a picture of people (its own title, caption or the scene's words say so): the big number goes to the lower band, never across the faces
  confirmed                N4   a second choice whose own record names the video's mission (and passed the year guard) is a genuine picture of it: no notice
  stage_label              N5   a "liftoff" label on a photograph whose own caption says rollout, checkout or assembly says what the photograph shows
(N6, the years read out of id numbers, is fixed where the years are read: engine/qa_defects_r440.years_of.)
"""
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import qa_defects_r440 as qd
from . import query_rewrite as qr

# ----------------------------------------------------------------------------- N1: one file, one sharp use
_HASHED = re.compile(r"(?:^|/)img_[^/]*_([0-9a-f]{8})\.jpe?g$")


def file_id(asset: Any) -> str:
    """The identity of a stored picture: the content hash the beat step puts at the end of its key (`img_<beat>_<sha1[:8]>.jpg`: the same file fetched for two beats has two keys and ONE hash). "" for a key that carries none
    (a person's own photo, a library picture, a clip): such a key is only ever equal to itself."""
    m = _HASHED.search(str(asset or ""))
    return m.group(1) if m else ""


def ident(asset: Any) -> str:
    """`file_id` when the key has one, else the key itself."""
    return file_id(asset) or str(asset or "")


def _exact(kind: Any) -> int:
    return 0 if not kind else 1


def dedupe_infos(plan: Dict[str, Any], infos: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """One sharp use per picture file in the video. -> (infos, record); the infos are copies where something changed. A file that several beats were given (the crew portrait for the opening picture AND for each astronaut of
    the gallery) is kept ONCE:
      * a gallery that shows two or more OTHER pictures gives its copy up first (nothing is lost but the repeat);
      * else the beat that got it as an exact picture keeps it before one that got it only as an illustration, the earlier use on a tie;
      * every other use is removed: a gallery shows its remaining shots (one shot: a single picture; none: the beat has no picture), an image beat has no picture, and the timeline then does what it does for any picture
        that was not found, except that it is marked `no_repeat`: the repair never hands it a neighbour's picture (engine/media_repair.py), so it is a calm text scene over a backdrop, never the same photograph again.
    The person's own photos are never touched (they asked for them), nor a picture a person CHOSE for a beat in the editor (`pick`: it stays, and it stays even twice; the copies nobody chose go), and only stored
    pictures with a content hash count (see `file_id`)."""
    beats = list(plan.get("beats") or [])
    out = [dict(x) for x in infos]
    try:   # R464 (D2): another scan of one photograph (the crew portrait from two sources) is the same picture: engine/qa_defects_r464.clusters reads the signatures the beat step stored ({} when there are none)
        from . import qa_defects_r464
        twin = qa_defects_r464.clusters(plan)
    except Exception:   # noqa: BLE001 - never loses the timeline
        twin = {}
    file_of = (lambda a: twin.get(file_id(a), file_id(a))) if twin else file_id
    uses: Dict[str, List[Tuple[int, Optional[int]]]] = {}
    for i, (b, info) in enumerate(zip(beats, out)):
        sc = b.get("scene") or {}
        t, p = sc.get("type"), sc.get("props") or {}
        if t in ("image", "clip") and not p.get("photo") and not p.get("user_clip") and not (t == "clip" and info.get("clip_asset")):
            f = file_of(info.get("asset"))
            if f:
                uses.setdefault(f, []).append((i, None))
        elif t == "gallery" and not p.get("photos") and isinstance(info.get("gallery"), list):
            for k, g in enumerate(info["gallery"]):
                f = file_of((g or {}).get("asset")) if isinstance(g, dict) and not g.get("photo") else ""
                if f:
                    uses.setdefault(f, []).append((i, k))
    chosen_by_hand = {i for i, b in enumerate(beats) if b.get("pick") or (infos[i] if i < len(infos) else {}).get("pick")}
    drop_single: List[int] = []
    drop_shot: Dict[int, set] = {}

    dropped: List[Dict[str, Any]] = []
    for f, us in uses.items():
        if len(us) < 2:
            continue
        def rank(u: Tuple[int, Optional[int]], f: str = f) -> Tuple[int, int, int, int]:
            i, k = u
            if k is None:
                return (0, _exact(out[i].get("pic_kind")), i, 0)
            shots = [g for g in (out[i].get("gallery") or []) if isinstance(g, dict) and g.get("asset")]
            others = {file_of(g["asset"]) or ident(g["asset"]) for g in shots} - {f}
            return (1 if len(others) >= 2 else 0, _exact((out[i]["gallery"][k] or {}).get("pic_kind")), i, k)

        keep = min(us, key=rank)
        mine = [u for u in us if u[1] is None and u[0] in chosen_by_hand]
        for u in us:
            if u in mine or (not mine and u == keep):
                continue
            i, k = u
            if k is None:
                drop_single.append(i)
            else:
                drop_shot.setdefault(i, set()).add(k)
            dropped.append({"id": str(beats[i].get("id") or "s%d" % (i + 1)), "file": f, **({"shot": k} if k is not None else {})})
    if not dropped:
        return list(infos), {"dropped": 0}
    for i in drop_single:
        out[i]["asset"] = None
        out[i]["no_repeat"] = True
        for key in ("credit", "pic_kind", "pic_meta", "pic_caption"):
            out[i].pop(key, None)
    for i, ks in drop_shot.items():
        out[i]["gallery"] = [g for k, g in enumerate(out[i].get("gallery") or []) if k not in ks]
        if not any(isinstance(g, dict) and g.get("asset") for g in out[i]["gallery"]):
            out[i]["no_repeat"] = True
    return out, {"dropped": len(dropped), "at": dropped[:12]}


def dedupe_shots(shots: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The shots of one gallery without a file shown twice (the first use stays): the same `chosen` candidate or the same stored bytes."""
    seen: set = set()
    out: List[Dict[str, Any]] = []
    for g in shots:
        keys = {k for k in (str(g.get("chosen") or ""), file_id(g.get("asset"))) if k}
        if keys & seen:
            continue
        seen |= keys
        out.append(g)
    return out


def names_subject(terms: Sequence[str], text: str) -> bool:
    """`text` (a candidate's own title and id) names one of the shot's subjects: every word of it ("Neil Armstrong"), or the last word of a name of two or more words when it is a real word of five letters or more
    ("Aldrin" in "Apollo 11 Aldrin in White Room")."""
    have = set(qr.norm(text).split())
    for t in terms:
        ws = [w for w in qr.norm(t).split() if w]
        if not ws:
            continue
        if all(w in have for w in ws) or (len(ws) >= 2 and len(ws[-1]) >= 5 and ws[-1] in have):
            return True
    return False


# ----------------------------------------------------------------------------- N2: the notice
def notice(lang: Any, i18n: bool = False) -> str:
    """"Illustrative image" in the video's language: the nine languages of engine/scene_i18n.py when its knob is on (`i18n`), else the six of R440 (a plan made without the knob is drawn as before)."""
    if i18n:
        from . import scene_i18n
        got = scene_i18n.text("illustrative", lang)
        if got:
            return got
    return qd.illustrative_text(str(lang or "en"))


# ----------------------------------------------------------------------------- N3: a number is never drawn across faces
_PEOPLE = frozenset("""crew crews portrait portraits astronaut astronauts cosmonaut cosmonauts president presidents minister king queen emperor empress pope family families team teams group people person persons man men woman women
child children boy boys girl girls officials members soldiers troops workers scientist scientists engineer engineers pilot pilots commander speaker speech crowd crowds audience selfie face faces smiling smiles pose poses posed
posing headshot leader leaders students teacher teachers doctor doctors nurse nurses farmer farmers athlete athletes player players singer singers actor actors actress author authors""".split())


def people_picture(*texts: Any) -> bool:
    """The picture shows people, as far as words can tell: its own title or caption, or the scene's query and alt, says crew, portrait, astronauts, president, family, people ... (no face detector: the project never
    looks for faces in a picture; this only decides where a big number is NOT drawn)."""
    words = set(qr.norm(" ".join(qd.clean_text(t) for t in texts if t)).split())
    return bool(words & _PEOPLE)


# ----------------------------------------------------------------------------- N4: a genuine picture of the mission is not "illustrative"
def confirmed(anc: Dict[str, Any], cand_text: str) -> bool:
    """The candidate's own record (title, id, date, caption, and the question it was found for) names the video's mission with its number ("Apollo 11"): together with a clean guard (no other mission number, no year
    3 or more away) the programme and the year are confirmed. A record that names only the programme ("Saturn Apollo Program") or nothing is not."""
    if not anc:
        return False
    nums = qd.missions(cand_text).get(str(anc.get("prog") or ""))
    return bool(nums) and anc.get("num") in nums


# ----------------------------------------------------------------------------- N5: the label says what the photograph shows
_SAYS_LAUNCH = re.compile(r"\b(lift-?offs?|lifts? off|lifted off|lifting off|blast(?:s|ed)?[- ]?off|launched|launches|launching)\b|\blaunch\b(?!\s+(?:pad|complex|site|vehicle|tower|control|umbilical|director|team|area|day|"
                          r"window|escape|facility|facilities|center|centre|operations|preparations|rehearsal|readiness))", re.I)
_LABEL_LAUNCH = re.compile(r"\b(lift-?off|blast-?off|launching|launch)\b", re.I)
# what the file's own words say it shows instead, most telling first
_STAGES: Tuple[Tuple[str, "re.Pattern[str]"], ...] = (
    ("rollout", re.compile(r"\b(roll-?outs?|rolls? out|rolled out|rolling out|crawler(?:way)?|crawler-transporter|transporter)\b", re.I)),
    ("checkout", re.compile(r"\b(check-?outs?|checked out|countdown demonstration|pre-?launch tests?)\b", re.I)),
    ("assembly", re.compile(r"\b(assembly|assembled|assembling|stacking|stacked|mating|mated)\b", re.I)),
)


def stage_of(file_text: str) -> str:
    """"rollout", "checkout" or "assembly" when the photograph's own title or caption says so and does NOT say launch or liftoff ("Launch Complex 39A" and "launch pad" are places, not a launch); else ""."""
    t = qd.clean_text(file_text)
    if not t or _SAYS_LAUNCH.search(t):
        return ""
    for name, rx in _STAGES:
        if rx.search(t):
            return name
    return ""


def stage_label(label: str, file_text: str) -> str:
    """The label with its launch word replaced by what the file shows ("Saturn V liftoff" over the rollout photograph of 20 May 1969 is "Saturn V rollout, 1969": the year when the file names exactly one). "" when the label
    claims no launch, or the file does not say it shows another stage."""
    lab = " ".join(str(label or "").split())
    if not lab or not _LABEL_LAUNCH.search(lab):
        return ""
    stage = stage_of(file_text)
    if not stage:
        return ""

    def swap(m: "re.Match[str]") -> str:
        return stage.capitalize() if m.group(0)[:1].isupper() else stage

    out = _LABEL_LAUNCH.sub(swap, lab, count=1)
    years = sorted(y for y in qd.years_of(qd.clean_text(file_text)) if 1800 <= y <= 2100)
    if len(years) == 1 and str(years[0]) not in out:
        out = f"{out}, {years[0]}"
    return out
