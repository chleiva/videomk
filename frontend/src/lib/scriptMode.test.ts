// AI flow slice 7 (docs/SCRIPT_MODE.md): the one question "Use your text as written?" and the line "Your text, as written (33 s)", read from REAL server answers
// (understood.fixture.json, written by backend/scripts/understood_fixture.py from common/script_mode.decide and common/understood.with_script).
import { describe, expect, it } from "vitest";
import fx from "./understood.fixture.json";
import { cardAnswers, parseDelivery, parseUnderstood, waitsForAnswer } from "./understood";

const U = fx.understood as Record<string, Record<string, { understood: unknown; script_mode: Record<string, unknown> }>>;

describe("script mode before Create", () => {
  it("the question carries exactly its two answers, in both languages", () => {
    const [en] = parseUnderstood(U.script_ask.en.understood), [es] = parseUnderstood(U.script_ask.es.understood);
    expect(en).toEqual({ code: "script.ask", kind: "ask", line: "Use your text as written?", source: "inferred", answers: [{ id: "as_written", label: "As written" }, { id: "about", label: "Make a video about it" }] });
    expect(es.line).toBe("¿Usar tu texto tal como está?"); expect(es.answers!.map((a) => a.label)).toEqual(["Tal como está", "Hacer un video sobre él"]);
    expect(waitsForAnswer([en])).toBe(true);
  });
  it("after As written the line says the text's own length; declared in words it stands beside the other lines", () => {
    expect(parseUnderstood(U.script_as_written.en.understood).map((l) => [l.kind, l.line])).toEqual([["applied", "Your text, as written (33 s)"]]);
    expect(parseUnderstood(U.script_words.es.understood).map((l) => l.line)).toEqual(["Sin música", "Tu texto, tal como está (30 s)"]);
    expect(waitsForAnswer(parseUnderstood(U.script_words.en.understood))).toBe(false);
  });
  it("a text longer than the longest video is said before Create, plainly (never cut)", () => {
    const long = parseUnderstood(U.script_too_long.en.understood);
    expect(long).toEqual([{ code: "script.too_long", kind: "not_available", line: "Your text is about 17 min; the longest video is 12 min", source: "words", answers: [{ id: "about", label: "Make a video about it" }] }]);
    expect(waitsForAnswer(long)).toBe(true);   // the text as written cannot be made: the card waits for the one way on
    expect(cardAnswers(long)).toEqual([{ id: "about", label: "Make a video about it" }]);
    expect(cardAnswers(parseUnderstood(U.script_ask.es.understood)).map((a) => a.label)).toEqual(["Hacer un video sobre él", "Tal como está"]);   // the filled one last
  });
  it("a question without its two known answers, or a second question, is not shown", () => {
    const q = (answers: unknown) => ({ code: "script.ask", kind: "ask", line: "Use your text as written?", answers });
    expect(parseUnderstood([q([{ id: "as_written", label: "As written" }])])).toEqual([]);
    expect(parseUnderstood([q([{ id: "as_written", label: "A" }, { id: "rewrite", label: "B" }])])).toEqual([]);
    const two = [{ id: "as_written", label: "A" }, { id: "about", label: "B" }];
    expect(parseUnderstood([q(two), { ...q(two), code: "script.ask2" }])).toHaveLength(1);
    expect(parseUnderstood([q([{ apply: { script_mode: "as_written" }, label: "A" }, { apply: { script_mode: "about" }, label: "B" }])])[0].answers!.map((a) => a.id)).toEqual(["as_written", "about"]);
  });
  it("the finished video says the text was used as written", () => {
    const v = parseDelivery(fx.delivery.script_as_written.en)!;
    expect(v.state).toBe("as_asked"); expect(v.rows).toEqual([{ status: "applied", title: "Your text, as written", line: null }]);
  });
});
