import { describe, expect, it } from "vitest";
import { translate } from "./i18n";
import { bulletsToText, chartToText, diagramToText, diffOps, emptyScene, progressView, stable, textToBullets, textToChart, textToDiagram, textToTimeline, timelineToText, validateBeat } from "./editor";
import type { Beat, EditProgress, Meta } from "./editor";

const beat = (id: string, text = "one two three four five six", scene: Beat["scene"] = { type: "title", props: { title: id } }): Beat => ({ id, narration: text, scene });
const meta: Meta = { title: "T", theme: "midnight", mood: "calm", voice: "" };
const server = [beat("aaaaaaaa"), beat("bbbbbbbb"), beat("cccccccc"), beat("dddddddd")];

describe("diffOps", () => {
  it("emits nothing when nothing changed", () => {
    expect(diffOps(server, structuredClone(server), meta, { ...meta })).toEqual([]);
  });

  it("emits only the changed field of the changed beat", () => {
    const local = structuredClone(server);
    local[1].narration = "a completely different narration for this beat";
    expect(diffOps(server, local, meta, meta)).toEqual([{ op: "set_narration", id: "bbbbbbbb", text: "a completely different narration for this beat" }]);
  });

  it("detects scene prop changes (deep) and meta changes", () => {
    const local = structuredClone(server);
    local[0].scene.props.title = "New";
    const ops = diffOps(server, local, meta, { ...meta, theme: "paper", voice: "Puck" });
    expect(ops).toEqual([
      { op: "set_meta", theme: "paper" }, { op: "set_voice", voice: "Puck" },
      { op: "set_scene", id: "aaaaaaaa", type: "title", props: { title: "New" } },
    ]);
  });

  it("deletes, inserts (after real ids and after other inserts) and reorders so that the simulated server list equals the local list", () => {
    const n1: Beat = { ...beat("tmp1"), ref: "n1" };
    const n2: Beat = { ...beat("tmp2"), ref: "n2" };
    const local = [server[3], server[0], n1, n2, server[2]]; // delete b; move d first; insert n1,n2 after a
    const ops = diffOps(server, local, meta, meta);
    // replay the ops with the server's semantics
    let cur = server.map((b) => b.id);
    const refs: Record<string, string> = {};
    const res = (x: string | null) => (x && x.startsWith("ref:") ? refs[x] : x);
    for (const o of ops) {
      if (o.op === "delete") cur = cur.filter((x) => x !== o.id);
      if (o.op === "insert") { const id = `new-${o.ref}`; refs[`ref:${o.ref}`] = id; const at = o.after === null ? 0 : cur.indexOf(res(o.after)!) + 1; cur.splice(at, 0, id); }
      if (o.op === "move") { const id = res(o.id)!; cur.splice(cur.indexOf(id), 1); cur.splice(o.to, 0, id); }
    }
    expect(cur).toEqual(["dddddddd", "aaaaaaaa", "new-n1", "new-n2", "cccccccc"]);
    expect(ops.filter((o) => o.op === "insert").map((o) => o.after)).toEqual(["aaaaaaaa", "ref:n1"].map((x) => x));
  });

  it("emits pick_image for a newly chosen candidate, but not when the query changed in the same edit", () => {
    const img = (pick: string | null, q = "rainbow"): Beat => ({ id: "iiiiiiii", narration: "one two three four five six", scene: { type: "image", props: { image_query: q } }, pick });
    expect(diffOps([img(null)], [img("openverse:o1")], meta, meta)).toEqual([{ op: "pick_image", id: "iiiiiiii", candidate: "openverse:o1" }]);
    const both = diffOps([img(null)], [img("openverse:o1", "waterfall")], meta, meta).map((o) => o.op);
    expect(both).toEqual(["set_scene"]);
  });
});

describe("text formats", () => {
  it("diagram text round-trips and builds nodes from names", () => {
    const d = textToDiagram("Sunlight -> Raindrop\nRaindrop -> Your eye : bent light\nLonely");
    expect(d.nodes.map((n) => n.label)).toEqual(["Sunlight", "Raindrop", "Your eye", "Lonely"]);
    expect(d.edges).toEqual([["n1", "n2"], ["n2", "n3", "bent light"]]);
    expect(textToDiagram(diagramToText(d))).toEqual(d);
    expect(textToDiagram("A -> B -> C : go").edges).toEqual([["n1", "n2"], ["n2", "n3", "go"]]);
    expect(textToDiagram("A -> A").edges).toEqual([]);
  });

  it("chart and timeline text round-trip and ignore junk lines", () => {
    const c = textToChart("Red: 42\nGreen: 41,5\nno value here\nBad: x");
    expect(c).toEqual({ labels: ["Red", "Green"], values: [42, 415] });
    expect(textToChart(chartToText({ labels: ["a", "b"], values: [1, 2.5] }))).toEqual({ labels: ["a", "b"], values: [1, 2.5] });
    const t = textToTimeline("1915 | Einstein publishes\nNo date line");
    expect(t).toEqual([{ date: "1915", label: "Einstein publishes" }, { date: "", label: "No date line" }]);
    expect(textToTimeline(timelineToText(t))).toEqual(t);
    expect(textToBullets("a\n\n b \nc\nd\ne\nf")).toHaveLength(5);
    expect(bulletsToText(["x", "y"])).toBe("x\ny");
  });
});

describe("validateBeat in Spanish", () => {
  it("returns Spanish messages for the same rules", () => {
    const limits = { min_words: 6, max_words: 70 };
    const b = { id: "a", narration: "corto", scene: emptyScene("title") } as any;
    expect(validateBeat(b, limits, "es")[0]).toBe("La narración necesita al menos 6 palabras.");
    expect(validateBeat({ ...b, narration: "palabra ".repeat(80), scene: emptyScene("bullets") }, limits, "es")).toContain("Agrega al menos dos puntos.");
  });
});

describe("validateBeat", () => {
  const limits = { min_words: 6, max_words: 70 };
  it("mirrors the server's rules", () => {
    expect(validateBeat(beat("a", "too short"), limits)[0]).toMatch(/at least 6/);
    expect(validateBeat(beat("a", "word ".repeat(80)), limits)[0]).toMatch(/limited to 70/);
    expect(validateBeat({ ...beat("a"), scene: emptyScene("bullets") }, limits)).toContain("Add at least two bullet points.");
    expect(validateBeat({ ...beat("a"), scene: emptyScene("diagram") }, limits)[0]).toMatch(/two steps/);
    expect(validateBeat(beat("a"), limits)).toEqual([]);
  });
  it("stable() ignores key order", () => {
    expect(stable({ a: 1, b: [1, { c: 2, d: 3 }] })).toBe(stable({ b: [1, { d: 3, c: 2 }], a: 1 }));
  });
});

describe("progressView (R276: a running edit says where it is, and that the page can be left)", () => {
  const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
  const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
  const prog = (o: Partial<EditProgress> = {}): EditProgress => ({ phase: "rendering", scope: null, changed_only: null, scenes: null, done: null, total: null, eta_s: null, late: false, ...o });

  it("shows the phase, the parts that really render, a determinate bar and the time left", () => {
    const v = progressView(prog({ done: 10, total: 25, eta_s: 535, changed_only: true, scenes: 8 }), "final", en);
    expect(v.phase).toBe("Making the video");
    expect(v.count).toBe("10 of 25 parts");
    expect(v.fraction).toBeCloseTo(0.4);
    expect(v.left).toBe("About 9 min left.");
    expect(v.body).toMatch(/^Only the parts you changed are re-made\./);
    expect(v.body).toMatch(/You can leave this page/);
  });

  it("promises 'only the parts you changed' only when the server says so", () => {
    expect(progressView(prog({ changed_only: false }), "final", en).body).toMatch(/^Most of the video is re-made at full quality/);
    const unknown = progressView(prog(), "final", en).body;
    expect(unknown).not.toMatch(/changed/);
    expect(progressView(undefined, "final", en).body).toBe(unknown);
    expect(progressView(prog({ changed_only: true }), "preview", en).body).toMatch(/quick, lower-quality draft/); // a preview is a draft, never the publish promise
  });

  it("has no bar value and no count until the server knows, and says 'less than a minute' and 'taking longer' calmly", () => {
    const early = progressView(prog({ phase: "preparing" }), "final", en);
    expect(early.phase).toBe("Getting ready");
    expect(early.fraction).toBeNull();
    expect(early.count).toBeNull();
    expect(early.left).toBeNull();
    expect(progressView(prog({ eta_s: 30 }), "final", en).left).toBe("Less than a minute left.");
    expect(progressView(prog({ late: true, eta_s: null }), "final", en).left).toBe("Taking longer than usual");
    expect(progressView(prog({ phase: "finishing", done: 25, total: 25 }), "final", en).count).toBeNull(); // the parts are done: the bar is full, no count
    expect(progressView(prog({ phase: "finishing", done: 25, total: 25 }), "final", en).fraction).toBe(1);
    expect(progressView(prog({ done: 40, total: 25 }), "final", en).fraction).toBe(1);
  });

  it("is plain in both languages: no dash, no question, the page can be left", () => {
    for (const tr of [en, es]) {
      for (const p of [undefined, prog({ changed_only: true, done: 3, total: 9, eta_s: 130 }), prog({ changed_only: false, late: true }), prog({ phase: "narration" }), prog({ phase: "finishing", eta_s: 20 })]) {
        for (const mode of ["final", "preview"]) {
          const v = progressView(p, mode, tr);
          for (const text of [v.phase, v.count, v.left, v.body]) if (text) expect(text).not.toMatch(/[—–?]/);
          expect(v.body).toMatch(/leave this page|salir de esta página/);
        }
      }
    }
    expect(progressView(prog({ done: 3, total: 25, eta_s: 130, changed_only: true }), "final", es).count).toBe("3 de 25 partes");
    expect(progressView(prog({ eta_s: 130 }), "final", es).left).toBe("Faltan unos 3 min.");
  });

  it("the old false sentence is gone from the preview tooltip in both languages", () => {
    for (const l of ["en", "es"] as const) expect(translate("editor.preview_note", l)).not.toMatch(/Only scenes you changed|Solo se rehacen/);
  });
});
