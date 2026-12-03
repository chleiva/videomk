// R429 W0: the web-only quick fixes of the editor audit (docs/EDITOR_REDESIGN_R429.md section 2.1): D3 (which video the stage plays), D4 (the stage's shape and first frame), D6 (silent pauses).
// D1/D5 are in sceneKinds.test.ts, D2 in components/pictureTile.test.tsx.
import { describe, expect, it } from "vitest";
import { diffOps, frameRatio, isSilentPause, stagePoster, stageVideo, validateBeat } from "./editor";
import type { Beat, Meta, PlanView } from "./editor";

const beat = (id: string, text = "one two three four five six", scene: Beat["scene"] = { type: "title", props: { title: id } }): Beat => ({ id, narration: text, scene });
const meta: Meta = { title: "T", theme: "midnight", mood: "calm", voice: "" };

describe("D6: a silent pause does not block previewing", () => {
  const limits = { min_words: 6, max_words: 70 };
  const pause: Beat = { id: "pppppppp", narration: "", silent: true, hold: 4, scene: { type: "image", props: { image_query: "harbour at dawn" } } };

  it("has no word rule: empty narration on a silent beat is valid, on a spoken beat it is not", () => {
    expect(validateBeat(pause, limits)).toEqual([]);
    expect(validateBeat({ ...pause, silent: false }, limits)[0]).toMatch(/at least 6/);
    expect(validateBeat({ ...pause, silent: undefined }, limits)[0]).toMatch(/at least 6/);
  });
  it("still checks the scene itself (a silent picture scene needs its picture search)", () => {
    const empty = validateBeat({ ...pause, scene: { type: "image", props: { image_query: "" } } }, limits);
    expect(empty).toHaveLength(1);
    expect(empty[0]).not.toMatch(/narration/i);
  });
  it("words typed into a silent beat make it a spoken beat again, so the word rules apply", () => {
    expect(isSilentPause(pause)).toBe(true);
    expect(isSilentPause({ ...pause, narration: "two words" })).toBe(false);
    expect(validateBeat({ ...pause, narration: "two words" }, limits)[0]).toMatch(/at least 6/);
  });
  it("an untouched silent beat and an untouched beat of a type the web cannot edit produce no ops (nothing is sent for them)", () => {
    const clip: Beat = { id: "cccccccc", narration: "a spoken line over a video clip here", scene: { type: "clip", props: { clip_query: "waves", alt: "waves" } } };
    const srv = [beat("aaaaaaaa"), pause, clip];
    expect(diffOps(srv, structuredClone(srv), meta, { ...meta })).toEqual([]);
    const local = structuredClone(srv);
    local[2].narration = "a different spoken line over the same clip";
    expect(diffOps(srv, local, meta, meta)).toEqual([{ op: "set_narration", id: "cccccccc", text: "a different spoken line over the same clip" }]);   // only the words go; the clip scene is never re-sent
  });
});

describe("D3: which video the stage plays", () => {
  const plan = (preview: string | null, final: string | null) => ({ preview: { url: preview, rev: preview ? 2 : null }, final: { url: final, rev: final ? 1 : null } });

  it("with no draft the Published tab is the selected one and the published video plays, even if Draft was the tab asked for", () => {
    expect(stageVideo("preview", plan(null, "https://x/final.mp4"))).toEqual({ tab: "final", url: "https://x/final.mp4", hasDraft: false });
    expect(stageVideo("final", plan(null, "https://x/final.mp4")).tab).toBe("final");
  });
  it("with a draft, Draft plays the draft and Published the published video", () => {
    expect(stageVideo("preview", plan("https://x/p.mp4", "https://x/f.mp4"))).toEqual({ tab: "preview", url: "https://x/p.mp4", hasDraft: true });
    expect(stageVideo("final", plan("https://x/p.mp4", "https://x/f.mp4"))).toEqual({ tab: "final", url: "https://x/f.mp4", hasDraft: true });
  });
  it("a selected tab is never a disabled one, and no video at all is null (the page says so)", () => {
    for (const tab of ["preview", "final"] as const) for (const p of [plan(null, null), plan(null, "f"), plan("p", null), plan("p", "f")]) {
      const s = stageVideo(tab, p);
      if (s.tab === "preview") expect(s.hasDraft).toBe(true);
    }
    expect(stageVideo("preview", plan(null, null)).url).toBeNull();
  });
});

describe("D4: the stage has the video's own shape and a first frame", () => {
  it("reads width over height from frame.aspect", () => {
    expect(frameRatio({ aspect: "16:9" })).toBeCloseTo(16 / 9);
    expect(frameRatio({ aspect: "9:16" })).toBeCloseTo(9 / 16);
    expect(frameRatio({ aspect: "1:1" })).toBe(1);
    expect(frameRatio({ aspect: "4:5" })).toBeCloseTo(0.8);
  });
  it("falls back to the pixel size, then to 16:9, and never returns 0 or NaN", () => {
    expect(frameRatio({ aspect: null, width: 1080, height: 1920 })).toBeCloseTo(9 / 16);
    for (const f of [undefined, null, {}, { aspect: "" }, { aspect: "wide" }, { aspect: "0:0" }, { aspect: "9:0" }, { width: 0, height: 0 }]) expect(frameRatio(f as PlanView["frame"])).toBeCloseTo(16 / 9);
  });

  const pic = (id: string, large: string | null, small: string | null = null, extra: Partial<Beat> = {}): Beat => ({ ...beat(id), poster: large || small ? { large, small } : null, ...extra });
  it("published video: the selected scene's picture, else the first scene that has one, else none", () => {
    const bs = [pic("a", null), pic("b", "https://x/b-large.jpg"), pic("c", null, "https://x/c-small.jpg")];
    const none = () => false;
    expect(stagePoster(bs, "b", "final", none)).toBe("https://x/b-large.jpg");
    expect(stagePoster(bs, "c", "final", none)).toBe("https://x/c-small.jpg");
    expect(stagePoster(bs, "a", "final", none)).toBe("https://x/b-large.jpg");
    expect(stagePoster(bs, null, "final", none)).toBe("https://x/b-large.jpg");
    expect(stagePoster([pic("a", null)], "a", "final", none)).toBeNull();
  });
  it("draft video: only the picture of a scene that was not edited", () => {
    const bs = [pic("a", "https://x/a.jpg"), pic("b", "https://x/b.jpg", null, { stale: true }), pic("c", "https://x/c.jpg")];
    expect(stagePoster(bs, "a", "preview", () => false)).toBe("https://x/a.jpg");
    expect(stagePoster(bs, "a", "preview", (b) => b.id === "a")).toBeNull();
    expect(stagePoster(bs, "b", "preview", () => false)).toBeNull();
    expect(stagePoster(bs, "zzz", "preview", () => false)).toBeNull();
  });
});
