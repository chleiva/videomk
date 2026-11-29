"""Planner v3, the whiteboard look (WP4; docs/ENGINE_V3_WHITEBOARD.md, docs/ENGINE_V3_REVIEW_2026-11-29.md sections 4.1, 5 and 8).

    S2   BOARD PASS   Sonnet 5.5 medium, the WP1 board prompt (prompts/whiteboard.py) + the retrieved drawings, free JSON read tolerantly   (`board_pass`)
                      (the items are free-form: a strict schema cannot say them, and the API limits one request to 24 optional fields and a compiled-grammar size; WP3 measured both)
         clean-up     v2's own deterministic steps run first (validate_plan, enforce, settle: compose, retie, keep_busy) in the director
    S2r  SCORE LOOP   v2's deterministic quality score (engine/whiteboard/score.py) is the guard                                          (`review`)
                      1. the model-free repairs (`whiteboard_policy._repair`: make_safe, make_clean, fill_out, mend) run first, exactly as in v2
                      2. only the boards that still fail for a reason only the model can mend are written again, in the SAME conversation as the board pass (the prefix is a cache read),
                         Sonnet 5.5 medium (low was measured worse for spatial layout), at most 2 rounds
                      3. a rewrite is kept only if the whole video then scores at least as well as before (v2's `score.better`, the same rule v2 applies to its one rewrite)
                      4. what still fails after the rounds gets v2's behaviour for that board: the final model-free repair (`_repair(..., words=True)`, `fill_words`) and its complaint in the notes

No prompt text of v2 is read here: the patch message is written in this file and the system prompt is the WP1 one (the same text as the board pass, so the cache prefix is shared).
v2's deterministic helpers (sanitize, compose, retie, keep_busy, score, mend, repair, loose_json) are used unchanged: a board that v3 writes and v2 writes goes through the same checks, and the
score thresholds are the bar for both.
"""
import copy
import json
import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .. import llm, quality, whiteboard_policy as wp
from . import hooks, prompts as P, stages
from .prompts import whiteboard as wb_prompt

MAX_PATCH_ROUNDS = 2          # review 4.5: one patch round per stage in general; the whiteboard is the exception the review names (spatial layout), at most two, then v2's own final repair
PATCH_EFFORT = "medium"       # review section 5: "Whiteboard board repair: Sonnet medium (low was measured worse)"


# ---------------------------------------------------------------------------------------------- the board pass conversation
@dataclass
class BoardSession:
    """The conversation of ONE board pass (system prompt, the beats asked, the model's answer), kept so the patch rounds continue it: same system, same earlier turns, cache read.
    `narrations` is what the model was told for each beat number, so a later change (the grounding rewrite, a cut) makes the earlier turns unusable and the patch starts a fresh conversation
    with the same system prompt (still a cache read for the system part)."""
    system: str
    messages: List[Dict[str, Any]]
    narrations: Dict[int, str]
    staged: bool = False

    def usable(self, plan: Dict[str, Any]) -> bool:
        """Do the beat numbers of the conversation still mean the same beats of the plan (single-unit videos only; a section's numbers are its own)?"""
        if self.staged or not self.messages:
            return False
        beats = plan.get("beats") or []
        for n, text in self.narrations.items():
            if n - 1 >= len(beats) or (beats[n - 1].get("scene") or {}).get("type") != "whiteboard" or str(beats[n - 1].get("narration") or "") != text:
                return False
        return True


def board_system(run: stages.Run) -> str:
    return P.board_pass_system(run.case.aspect, hooks.whiteboard_menu(), new_drawings=hooks.new_drawings_allowed())


def board_pass(run: stages.Run, unit: stages.Unit, sheet: Dict[str, Any], idxs: List[int], per_beat_tokens: int = 3200) -> Tuple[Dict[int, Dict[str, Any]], List[Dict[str, Any]], int]:
    """S2 of a whiteboard video: the boards of the beats `idxs` (0-based) in one call (a board spans two or three beats, so the model plans the whole picture). -> (usable props by beat number,
    problems left, patch rounds used). The answer is JSON read tolerantly; a beat whose board the whiteboard element's sanitizer refuses is asked for again in the same conversation
    (at most MAX_ROUNDS), and the conversation is kept on `run.board_sessions` for the score loop."""
    notes = quality.relevant_notes([unit.notes], [str(sheet["beats"][i].get("narration") or "") for i in idxs], limit=4000) if unit.notes else ""
    user = ("Beats to draw (the narration is final):\n\n" + "\n\n".join(stages.beat_info(run, sheet, i) for i in idxs)
            + (f"\n\nGrounding notes (numbers and names to write on the boards):\n{notes}" if notes else ""))
    system = board_system(run)
    messages: List[Dict[str, Any]] = [{"role": "user", "content": user}]
    budget = min(32000, 6000 + per_beat_tokens * max(1, (len(idxs) + 1) // 2))
    good: Dict[int, Dict[str, Any]] = {}
    problems: List[Dict[str, Any]] = []
    rounds = 0
    wanted = list(idxs)
    last = ""
    while True:
        reply = run.calls.call(("s2" if rounds == 0 else "s2r") + unit.tag + ".board", system, messages, schema=None, model=llm.PRIMARY_MODEL, effort="medium", max_tokens=budget)
        last = reply.text
        try:
            data = hooks.whiteboard_parse(reply.text)
        except ValueError as e:
            if rounds == 0:
                raise stages.V3Failure(f"s2{unit.tag}.board: {e}") from e
            data = {}
        rows: Dict[int, Any] = {}
        for row in (data.get("beats") if isinstance(data, dict) else None) or []:
            k = row.get("beat", row.get("n")) if isinstance(row, dict) else None
            if isinstance(k, int) and not isinstance(k, bool):
                rows.setdefault(k, row)
        problems = []
        for i in wanted:
            n = i + 1
            row = rows.get(n)
            try:
                if row is None:
                    raise ValueError("no board for this beat")
                props = row["props"] if isinstance(row.get("props"), dict) else {"items": row.get("items"), "board": row.get("board")}
                hooks.whiteboard_sanitize(props.get("items"), props.get("board"))
                good[n] = props
            except (ValueError, TypeError, KeyError, AttributeError) as ex:
                problems.append(stages._problem(n, "props", f"unusable: {ex}"))
        if not problems or rounds >= stages.MAX_ROUNDS:
            break
        rounds += 1
        run.calls.ledger.note("s2_patch_round")
        wanted = [p["beat"] - 1 for p in problems]
        messages = messages + [{"role": "assistant", "content": reply.text},
                               {"role": "user", "content": "These boards could not be used. Answer with ONLY the same JSON for exactly these beats " + str([i + 1 for i in wanted])
                                + ":\n" + "\n".join(f"- beat {p['beat']}: {p['error']}" for p in problems)}]
    if last.strip():
        run.board_sessions.append(BoardSession(system, messages + [{"role": "assistant", "content": last}], {i + 1: str(sheet["beats"][i].get("narration") or "") for i in idxs}, staged=unit.section is not None))
    return good, problems, rounds


# ---------------------------------------------------------------------------------------------- the score loop
def _boards_message(plan: Dict[str, Any], asked: Sequence[Dict[str, Any]], *, rnd: int, why: Optional[str]) -> str:
    """The user turn of a patch round. `why` (rounds after the first): "worse" (the last rewrite scored no better, the old boards stand), "unusable" (nothing in it could be used), None (it was kept and boards still fail)."""
    beats = plan["beats"]
    before = {"worse": "Your rewrite scored no better than the boards it replaced, so those boards stand. These are the complaints about the boards as they stand now. ",
              "unusable": "Nothing in your last answer could be used, so the boards stand as they were. These are the complaints about them. "}.get(why or "", "After your rewrite these boards still fail. ")
    head = wb_prompt.PATCH_NOTE if rnd == 1 else before + "Write them again, keeping everything that works (the same ids where the item stays); the items of a beat are in the order its narration says their words."
    parts = [head]
    for s in asked:
        parts.append(f"BOARD {s['board']} (beats {', '.join(str(i) for i in s['beats'])}). Complaints:\n" + "\n".join(f"- {c}" for c in s["complaints"]))
        for i in s["beats"]:
            pr = beats[i - 1]["scene"]["props"]
            parts.append(f"Beat {i}. Narration (final): {json.dumps(beats[i - 1].get('narration') or '', ensure_ascii=False)}\n"
                         f"Its board now: {json.dumps({'board': pr.get('board', 'new'), 'items': pr.get('items')}, ensure_ascii=False)}")
    want = sorted({i for s in asked for i in s["beats"]})
    parts.append("Answer ONLY the JSON {\"beats\": [{\"beat\": <number>, \"board\": \"new\"|\"same\", \"items\": [...]}]} for exactly these beats, in order: " + ", ".join(map(str, want)) + ".")
    return "\n\n".join(parts)


def _read_rows(text: str) -> Dict[int, Dict[str, Any]]:
    data = hooks.whiteboard_parse(text)
    if not isinstance(data, dict):
        raise ValueError("the answer is not a JSON object")
    rows: Dict[int, Dict[str, Any]] = {}
    for row in data.get("beats") or []:
        if isinstance(row, dict) and isinstance(row.get("items"), list):
            try:
                rows.setdefault(int(row.get("beat", 0)), row)
            except (TypeError, ValueError):
                continue
    return rows


def _ask_boards(calls: stages.Calls, system: str, messages: List[Dict[str, Any]], *, stage: str, budget: int) -> Tuple[Dict[int, Dict[str, Any]], str]:
    """The model's rewrite as {beat number: row} and its raw text. An answer that is not JSON is asked for once more (what was wrong said plainly), never more: then the error is raised."""
    reply = calls.call(stage, system, messages, schema=None, model=llm.PRIMARY_MODEL, effort=PATCH_EFFORT, max_tokens=budget)
    try:
        return _read_rows(reply.text), reply.text
    except ValueError as e:
        again = messages + [{"role": "assistant", "content": reply.text or "{}"},
                            {"role": "user", "content": f"Your last answer could not be read as JSON ({str(e)[:100]}). Answer again with ONLY the JSON object, no talk, every comma in place."}]
        reply = calls.call(stage + ".retry", system, again, schema=None, model=llm.PRIMARY_MODEL, effort=PATCH_EFFORT, max_tokens=min(32000, int(budget * 1.5)))
        return _read_rows(reply.text), reply.text


def _apply(plan: Dict[str, Any], policy: Any, rows: Dict[int, Dict[str, Any]], want: Sequence[int]) -> Tuple[Dict[str, Any], int]:
    """A copy of the plan with the rewritten boards in it, laid out and tied as the director's last step does (compose, retie, keep_busy). -> (trial, boards taken)."""
    trial = copy.deepcopy(plan)
    done = 0
    for n, row in rows.items():
        i = n - 1
        if i not in want:
            continue
        try:
            with wp.scope(policy):
                props = hooks.whiteboard_sanitize(row["items"], row.get("board"))
        except (ValueError, TypeError):
            continue
        old = trial["beats"][i]["scene"]["props"]
        trial["beats"][i]["scene"]["props"] = {**props, **{f: old[f] for f in ("hand", "tool") if f in old and f not in props}}
        done += 1
    if done:
        wp.compose(trial["beats"], policy.aspect, bool(plan.get("captions", True)))
        for i in want:
            b = trial["beats"][i]
            wp.retie(b["scene"]["props"], str(b.get("narration") or ""))
            wp.keep_busy(b["scene"]["props"], str(b.get("narration") or ""))
    return trial, done


def _log(tag: Any, summary: Dict[str, Any], **more: Any) -> None:
    print("WHITEBOARD_SCORE " + json.dumps({"pass": tag, "planner": "v3", **summary, **more}, ensure_ascii=False))


def review(plan: Dict[str, Any], policy: Any, calls: stages.Calls, language: str = "en", sessions: Optional[Sequence[BoardSession]] = None) -> List[str]:
    """The self-check of the finished boards with v3's patch loop (module docstring). Never fails a plan; returns the notes (warnings). Records plan["whiteboard"]["score"]."""
    from ..whiteboard import score

    if policy is None or not policy.allowed:
        return []
    notes: List[str] = []
    try:
        beats = plan.get("beats") or []
        scores = score.score_plan(plan, policy.aspect)
        first = score.summary(scores)
        info: Dict[str, Any] = {"first": first, "replanned": False, "director_calls": 0, "patch_rounds": []}
        _log(1, first, complaints=[c for s in scores if not s["ok"] for c in s["complaints"]][:12])
        scores = wp._repair(plan, policy, scores, info, notes, mend_too=True)
        info["failed_before_director"] = sum(1 for s in scores if not s["ok"])
        session = next((s for s in (sessions or []) if s.usable(plan)), None)
        system = session.system if session else P.board_pass_system(policy.aspect, hooks.whiteboard_menu(), new_drawings=hooks.new_drawings_allowed())
        convo: List[Dict[str, Any]] = list(session.messages) if session else []
        why: Optional[str] = None
        for rnd in range(1, MAX_PATCH_ROUNDS + 1):
            asked = [s for s in scores if not s["ok"] and s.get("needs_director")]
            if not asked:
                break
            want = sorted({i - 1 for s in asked for i in s["beats"]})
            round_info: Dict[str, Any] = {"round": rnd, "boards": [s["board"] for s in asked], "beats": [i + 1 for i in want], "continued": bool(convo)}
            info["patch_rounds"].append(round_info)
            messages = convo + [{"role": "user", "content": _boards_message(plan, asked, rnd=rnd, why=why)}]
            try:
                info["director_calls"] += 1
                rows, text = _ask_boards(calls, system, messages, stage=f"s2r.board.fix{rnd}", budget=wp.director_budget(len(asked)))
                convo = messages + [{"role": "assistant", "content": text}]
                trial, done = _apply(plan, policy, rows, want)
                if not done:
                    round_info["kept"] = "first (no usable board in the answer)"
                    why = "unusable"
                    continue
                again = score.score_plan(trial, policy.aspect)
                again = wp._repair(trial, policy, again, {}, [], tag=f"-v3r{rnd}", mend_too=True)     # the new boards get the same repairs as the first ones before they are compared
                second = score.summary(again)
                took = score.better(scores, again)
                round_info.update(kept="new" if took else "first", after=second)
                info.update(replanned=True, beats=[i + 1 for i in want], second=second, kept="new" if took else "first")
                _log(f"fix{rnd}", second, kept=round_info["kept"], complaints=[c for s in again if not s["ok"] for c in s["complaints"]][:12])
                if took:
                    # compose regrouped the trial and may have moved things of beats that were not written again, and the whole trial board is what was scored, so the whole of it is taken
                    for i, b in enumerate(beats):
                        if (b.get("scene") or {}).get("type") == "whiteboard" and (trial["beats"][i].get("scene") or {}).get("type") == "whiteboard":
                            b["scene"] = trial["beats"][i]["scene"]
                    scores = again
                why = None if took else "worse"
                notes.append(f"whiteboard self-check (round {rnd}): {len(asked)} board(s) failed for a reason only the director can mend, written again; kept the {'new' if took else 'first'} boards "
                             f"({second['failed']} failing now)")
            except Exception as e:  # noqa: BLE001 - the repair is a bonus: the (already repaired) first boards stand
                logging.warning("whiteboard v3 review: patch round %d failed (%s: %s)", rnd, type(e).__name__, str(e)[:200])
                round_info["error"] = f"{type(e).__name__}: {str(e)[:120]}"
                info["error"] = round_info["error"]
                info.setdefault("kept", "first (the director's answer could not be used)")
                notes.append("whiteboard self-check: the director's rewrite could not be read; the boards stand as they were, with the model-free repairs")
                break
        # whatever happened above, v2's guarantees hold for what ships (the final model-free repair, `fill_words` for what is still thin): v2's behaviour for a board the rounds did not mend
        scores = wp._repair(plan, policy, score.score_plan(plan, policy.aspect), info, notes, tag="-final", words=True)
        final = score.summary(scores)
        plan.setdefault("whiteboard", policy.summary())["score"] = {**final, **{k: v for k, v in info.items() if k != "first"}, "first": first, "planner": "v3",
                                                                    "boards_detail": [{k: v for k, v in s.items() if k not in ("overlaps", "crossed", "off_board", "late", "collisions", "blocked")} for s in scores]}
        if final["failed"]:
            notes.append(f"whiteboard self-check: {final['failed']} of {final['boards']} board(s) still below the bar: " + "; ".join(c for s in scores for c in s["complaints"])[:300])
    except Exception as e:  # noqa: BLE001
        logging.warning("whiteboard v3 review failed (%s: %s)", type(e).__name__, str(e)[:200])
    return notes
