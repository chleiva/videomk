import { describe, expect, it } from "vitest";
import { dayGroupOf, formatDuration, groupByDay, makingInfo, minutesLeft, normalizeItem, parseMaking, placeholderTone, sceneCounter, sceneKey, stableSceneThumbs, stripTiles, withoutSceneLinks } from "./videos";

const now = new Date(2026, 10, 26, 15, 0, 0);
const at = (d: number, h = 9) => new Date(2026, 10, d, h).toISOString();

describe("day groups", () => {
  it("sorts into today, yesterday, earlier; no date is earlier", () => {
    expect(dayGroupOf(at(26), now)).toBe("today");
    expect(dayGroupOf(at(25, 23), now)).toBe("yesterday");
    expect(dayGroupOf(at(24), now)).toBe("earlier");
    expect(dayGroupOf(null, now)).toBe("earlier");
    expect(dayGroupOf("not a date", now)).toBe("earlier");
  });
  it("keeps order inside a group and drops empty groups", () => {
    const g = groupByDay([{ id: "a", created_at: at(26, 12) }, { id: "b", created_at: at(20) }, { id: "c", created_at: at(26, 8) }], now);
    expect(g.map((x) => x.group)).toEqual(["today", "earlier"]);
    expect(g[0].items.map((x) => x.id)).toEqual(["a", "c"]);
  });
  it("yesterday works across a month boundary", () => {
    expect(dayGroupOf(new Date(2026, 9, 31, 10).toISOString(), new Date(2026, 10, 1, 8))).toBe("yesterday");
  });
});

describe("normalizeItem", () => {
  it("maps the stages and the terminal states", () => {
    expect(normalizeItem({ video_id: "1", status: "PLOT_CREATION" })).toMatchObject({ status: "running", stage: "writing" });
    expect(normalizeItem({ video_id: "1", status: "RENDERING" })).toMatchObject({ status: "running", stage: "rendering" });
    expect(normalizeItem({ video_id: "1", status: "COMPLETE" })).toMatchObject({ status: "complete", stage: undefined });
    expect(normalizeItem({ video_id: "1", status: "FAILED" })?.status).toBe("error");
    expect(normalizeItem({ video_id: "1", status: "weird" })).toMatchObject({ status: "queued", stage: "starting" });
    expect(normalizeItem({ status: "COMPLETE" })).toBeNull();
  });
  it("turns s3 uris into https and keeps the thumbnail", () => {
    const t = normalizeItem({ id: "x", status: "COMPLETE", video_uri: "s3://videomk.com/v/a.mp4", preview_gif_url: "https://x/p.gif", duration_s: 75 })!;
    expect(t.download_url).toBe("https://videomk.com/v/a.mp4");
    expect(t.preview_gif_url).toBe("https://x/p.gif");
    expect(formatDuration(t.duration_s)).toBe("1:15");
    expect(formatDuration(0)).toBeNull();
  });
});

describe("making progress", () => {
  it("fills the four steps in order", () => {
    expect(makingInfo("writing").current).toBe(0);
    const mid = makingInfo("storyboard");
    expect(mid.segments.slice(0, 2)).toEqual([1, 1]);
    expect(mid.segments[3]).toBe(0);
    const late = makingInfo("rendering");
    expect(late.current).toBe(3);
    expect(late.segments.slice(0, 3)).toEqual([1, 1, 1]);
    expect(makingInfo(undefined).line).toBe("starting");
  });
  it("minutes left rounds up; no estimate is null", () => {
    expect(minutesLeft(null)).toBeNull();
    expect(minutesLeft(0)).toBe(0);
    expect(minutesLeft(61)).toBe(2);
    expect(minutesLeft(120)).toBe(2);
  });
  it("placeholder tone is stable and in range", () => {
    expect(placeholderTone("abc")).toBe(placeholderTone("abc"));
    for (const id of ["a", "b", "zzz", "123"]) expect([0, 1, 2, 3]).toContain(placeholderTone(id));
  });
});

import { filterVideos, nextPollMs, reuseUnchanged, stableThumbs } from "./videos";
import type { TaskItem } from "./videos";
describe("redesigned list helpers", () => {
  it("search needs every word, ignores case and accents", () => {
    const items = [{ title: "How a forest breathes" }, { title: "Cómo respira un bosque" }, { title: "Mortgage rates" }];
    expect(filterVideos(items, "FOREST breathes")).toHaveLength(1);
    expect(filterVideos(items, "como bosque")).toHaveLength(1);
    expect(filterVideos(items, "  ")).toHaveLength(3);
    expect(filterVideos(items, "zzz")).toHaveLength(0);
  });
  it("the first thumbnail link of an id is kept even when the next poll brings a new signature", () => {
    const a = stableThumbs({}, [{ id: "1", preview_gif_url: "https://x/1.gif?sig=a" }, { id: "2", preview_gif_url: null }]);
    const b = stableThumbs(a, [{ id: "1", preview_gif_url: "https://x/1.gif?sig=b" }, { id: "2", preview_gif_url: "https://x/2.gif?sig=a" }]);
    expect(b).toEqual({ "1": "https://x/1.gif?sig=a", "2": "https://x/2.gif?sig=a" });
  });
  it("an unchanged item keeps its object so it is not redrawn", () => {
    const a: TaskItem = { id: "1", status: "complete", title: "A", preview_gif_url: "https://x/1?s=a" };
    const same = reuseUnchanged([a], [{ ...a, preview_gif_url: "https://x/1?s=b" }]);
    expect(same[0]).toBe(a);
    const changed = reuseUnchanged([a], [{ ...a, title: "B" }]);
    expect(changed[0]).not.toBe(a);
  });
  it("polling backs off to 30 s, stops when nothing is being made or the tab is hidden", () => {
    expect([0, 1, 2, 20].map((n) => nextPollMs(n, true, false))).toEqual([5000, 8000, 11000, 30000]);
    expect(nextPollMs(0, false, false)).toBeNull();
    expect(nextPollMs(0, true, true)).toBeNull();
  });
});

import { markRetrying, retryOutcome } from "./videos";
describe("try again reuses the same video", () => {
  it("a cancelled or failed video is a failed card that can offer Try again", () => {
    expect(normalizeItem({ video_id: "a", status: "CANCELLED", can_retry: true })).toMatchObject({ status: "error", can_retry: true });
    expect(normalizeItem({ video_id: "b", status: "FAILED" })).toMatchObject({ status: "error", can_retry: false });
  });
  it("maps the retry route's answers; an older server never leads to a resend", () => {
    expect(retryOutcome(202, { status: "STARTED_PROCESSING" })).toEqual({ ok: true });
    expect(retryOutcome(200, { message: "already running" })).toEqual({ ok: true });
    expect(retryOutcome(409, { code: "attachments_unavailable", message: "m" })).toEqual({ ok: false, kind: "attachments", message: "m" });
    expect(retryOutcome(409, { code: "retry_limit" })).toMatchObject({ ok: false, kind: "limit" });
    expect(retryOutcome(409, { code: "rejected" })).toMatchObject({ ok: false, kind: "rejected" });
    expect(retryOutcome(402, { code: "insufficient_credits" })).toMatchObject({ ok: false, kind: "credits" });
    expect(retryOutcome(404, { code: "not_found" })).toMatchObject({ ok: false, kind: "gone" });
    expect(retryOutcome(404, { message: "Missing Authentication Token" })).toEqual({ ok: false, kind: "unsupported" });
    expect(retryOutcome(403, null)).toEqual({ ok: false, kind: "unsupported" });
    expect(retryOutcome(500, null)).toMatchObject({ ok: false, kind: "error" });
  });
  it("the retried item stays the same item: same id, same place, now being made", () => {
    const list = [{ id: "x", status: "complete" as const }, { id: "f", status: "error" as const, can_retry: true, title: "T" }];
    const next = markRetrying(list, "f");
    expect(next).toHaveLength(2);
    expect(next[1]).toMatchObject({ id: "f", title: "T", status: "running", stage: "starting", can_retry: false });
    expect(next[0]).toBe(list[0]);
  });
});

describe("the optional making object (docs/CREATE_API.md Making status)", () => {
  const full = { scene_total: 9, scene_done: 4, live_line: "Adding footage of sunlit canopies", narration_line: "Sunlight pours through the canopy.",
    scenes: [{ index: 1, done: true, thumb_url: "https://x/1.jpg?sig=a" }, { index: 2, done: true }, { index: 3, done: false }, { index: 4, done: true, thumb_url: "https://x/4.jpg?sig=a" }, { index: 5, done: true }, { index: 6, done: false }, { index: 7, done: false }, { index: 8, done: false }, { index: 9, done: false }] };
  it("reads the documented shape", () => {
    const m = parseMaking(full)!;
    expect(m.scene_total).toBe(9);
    expect(m.scene_done).toBe(4);
    expect(m.live_line).toBe("Adding footage of sunlit canopies");
    expect(m.scenes).toHaveLength(9);
    expect(sceneCounter(m)).toEqual({ index: 5, total: 9 });
  });
  it("is absent, empty or malformed without breaking anything", () => {
    for (const bad of [undefined, null, "x", 3, [], {}, { scene_total: "nine" }, { scenes: "no" }, { scenes: [null, 4, {}] }, { live_line: "   " }]) expect(parseMaking(bad)).toBeNull();
    expect(normalizeItem({ video_id: "1", status: "RENDERING" })?.making).toBeNull();
    expect(sceneCounter(null)).toBeNull();
    expect(stripTiles(null)).toEqual([]);
  });
  it("draws what is there: every field is optional", () => {
    expect(parseMaking({ live_line: "Recording the narration" })).toEqual({ live_line: "Recording the narration" });
    expect(parseMaking({ scene_total: 3 })).toEqual({ scene_total: 3 });
    expect(stripTiles(parseMaking({ scene_total: 3, scene_done: 1 })).map((t) => t.state)).toEqual(["done", "now", "todo"]);
    const fromScenes = parseMaking({ scenes: [{ index: 2, done: false }, { index: 1, done: true }] })!;   // counts derived, story order restored
    expect(fromScenes).toMatchObject({ scene_total: 2, scene_done: 1 });
    expect(fromScenes.scenes!.map((x) => x.index)).toEqual([1, 2]);
  });
  it("never trusts odd values", () => {
    const m = parseMaking({ scene_total: 4, scene_done: 99, scenes: [{ index: 1, done: true, thumb_url: "javascript:alert(1)" }, { index: 1, done: false }, { index: 2, done: false, thumb_url: "https://x/2.jpg" }, { index: -3, done: true }] })!;
    expect(m.scene_done).toBe(4);                                    // never past the total
    expect(m.scenes).toEqual([{ index: 1, done: true }, { index: 2, done: false }]);   // only https pictures, only for done scenes, no duplicate or negative index
    expect(sceneCounter(m)).toBeNull();                              // every scene done: the render has no scene in work
    expect(sceneCounter(parseMaking({ scene_total: 4, scene_done: 3 }))).toEqual({ index: 4, total: 4 });
  });
  it("only a video being made carries it", () => {
    expect(normalizeItem({ video_id: "1", status: "ASSETS_CREATION", making: full })?.making?.scene_total).toBe(9);
    expect(normalizeItem({ video_id: "1", status: "COMPLETE", making: full })?.making).toBeNull();
    expect(normalizeItem({ video_id: "1", status: "FAILED", making: full })?.making).toBeNull();
  });
  it("the strip follows scenes[].done (they finish out of order); the first one not done is in work", () => {
    const tiles = stripTiles(parseMaking(full), {}, "v");
    expect(tiles.map((t) => t.state)).toEqual(["done", "done", "now", "done", "done", "todo", "todo", "todo", "todo"]);
    expect(tiles[0].thumb).toBe("https://x/1.jpg?sig=a");
    expect(tiles[1].thumb).toBeUndefined();
  });
  it("keeps the first picture link per video and scene, so a poll with new signatures reloads nothing", () => {
    const a = normalizeItem({ video_id: "v", status: "ASSETS_CREATION", making: full })!;
    const first = stableSceneThumbs({}, [a]);
    expect(first[sceneKey("v", 1)]).toBe("https://x/1.jpg?sig=a");
    const b = normalizeItem({ video_id: "v", status: "ASSETS_CREATION", making: { ...full, scenes: full.scenes.map((x) => (x.thumb_url ? { ...x, thumb_url: x.thumb_url.replace("sig=a", "sig=b") } : x)) } })!;
    expect(stableSceneThumbs(first, [b])).toBe(first);               // same object: nothing to redraw
    expect(stripTiles(b.making, first, "v")[0].thumb).toBe("https://x/1.jpg?sig=a");
    expect(reuseUnchanged([a], [b])[0]).toBe(a);                     // new signatures alone do not redraw the banner
    const c = normalizeItem({ video_id: "v", status: "ASSETS_CREATION", making: { ...full, scene_done: 5 } })!;
    expect(reuseUnchanged([a], [c])[0]).toBe(c);                     // progress does
  });
  it("never stores the private picture links in the session cache", () => {
    const a = normalizeItem({ video_id: "v", status: "ASSETS_CREATION", making: full })!;
    const cached = JSON.stringify(withoutSceneLinks([a]));
    expect(cached).not.toContain("https://x/");
    expect(cached).toContain("Adding footage");
  });
});

// ---------------------------------------------------------------- cancel while making, delete a finished video, the look a video got
import { cancelOutcome, deleteOutcome, markCancelled, normalizeItem as norm, reuseUnchanged as reuse } from "./videos";

describe("cancel a video that is being made (docs/CREATE_API.md)", () => {
  it("200 cancelled, with the credits that came back; a second tap is the same", () => {
    expect(cancelOutcome(200, { message: "cancelled", status: "CANCELLED", refunded: 2 })).toEqual({ ok: true, refunded: 2 });
    expect(cancelOutcome(200, { message: "already cancelled", refunded: 0 })).toEqual({ ok: true, refunded: 0 });
    expect(cancelOutcome(200, null)).toEqual({ ok: true, refunded: 0 });
  });
  it("409 try_again is sent once more; 409 not_cancellable means it finished meanwhile", () => {
    expect(cancelOutcome(409, { code: "try_again" })).toMatchObject({ ok: false, kind: "try_again" });
    expect(cancelOutcome(409, { code: "not_cancellable", message: "This video is ready." })).toEqual({ ok: false, kind: "done", message: "This video is ready." });
  });
  it("404 not_found is gone; a 404 without the code, 403 or 405 is an older server without the route", () => {
    expect(cancelOutcome(404, { code: "not_found" })).toMatchObject({ kind: "gone" });
    for (const s of [404, 403, 405]) expect(cancelOutcome(s, {})).toEqual({ ok: false, kind: "unsupported" });
    expect(cancelOutcome(500, null)).toMatchObject({ kind: "error" });
  });
  it("the list right after: the same item, stopped", () => {
    const a = norm({ video_id: "a", status: "ASSETS_CREATION", making: { scene_total: 3, scene_done: 1 } })!;
    const [after] = markCancelled([a], "a");
    expect(after).toMatchObject({ id: "a", status: "error", cancelled: true, making: null });
    expect(norm({ video_id: "a", status: "CANCELLED", can_retry: true })).toMatchObject({ status: "error", cancelled: true, can_retry: true });
    expect(norm({ video_id: "a", status: "FAILED" })!.cancelled).toBeUndefined();
  });
});

describe("delete a video", () => {
  it("200 is deleted, and so is a repeated delete (404)", () => {
    expect(deleteOutcome(200, { message: "deleted" })).toEqual({ ok: true });
    expect(deleteOutcome(404, { code: "not_found" })).toEqual({ ok: true });
  });
  it("409 not_deletable (being made) and busy (an edit is rendering) keep the video, with the server's sentence", () => {
    expect(deleteOutcome(409, { code: "not_deletable", message: "Cancel it first." })).toEqual({ ok: false, kind: "making", message: "Cancel it first." });
    expect(deleteOutcome(409, { code: "busy", message: "Try again when the edit is done." })).toEqual({ ok: false, kind: "busy", message: "Try again when the edit is done." });
    expect(deleteOutcome(500, null)).toMatchObject({ ok: false, kind: "error" });
  });
});

describe("the look a video got (optional on the record)", () => {
  it("is read when the server sends it and absent otherwise", () => {
    expect(norm({ video_id: "a", status: "COMPLETE", look: { chosen: "auto", applied: "whiteboard", why: "Clearest drawn.", by: "auto", cast: [], extras: [] } })!.look).toMatchObject({ applied: "whiteboard", by: "auto", why: "Clearest drawn." });
    expect(norm({ video_id: "a", status: "COMPLETE" })!.look).toBeUndefined();
    expect(norm({ video_id: "a", status: "COMPLETE", look: "x" })!.look).toBeUndefined();
  });
  it("a poll that brings the look redraws that card", () => {
    const a = norm({ video_id: "a", status: "COMPLETE" })!, b = norm({ video_id: "a", status: "COMPLETE", look: { applied: "real" } })!;
    expect(reuse([a], [norm({ video_id: "a", status: "COMPLETE" })!])[0]).toBe(a);
    expect(reuse([a], [b])[0]).toBe(b);
  });
});

// ---------------------------------------------------------------- continue from where it stopped (docs/VIDEO_RECOVERY_2026-11-29.md)
import { agoParts, cardChips, cardTitle, editAndSendUrl, failedCardModel, markNotResumable, markResuming, resumeOutcome } from "./videos";
import type { FailedStage } from "./videos";
import { parseCapabilities } from "./create";

const NOW = new Date("2026-11-29T12:00:00Z");
const minAgo = (m: number) => new Date(NOW.getTime() - m * 60000).toISOString();
const failedWire = (extra: Record<string, unknown> = {}) => ({ video_id: "f1", status: "FAILED", title: "Untitled video", created_at: minAgo(90), can_retry: true,
  title_or_preview: "A calm morning in a fishing village", charged: false, requested_minutes: 3, requested_aspect: "9:16", resumable: true, failed_stage: "finishing", resumes_left: 3, ...extra });

describe("decoding the recovery fields", () => {
  it("reads the new fields of a failed item", () => {
    expect(normalizeItem(failedWire())).toMatchObject({ id: "f1", status: "error", can_retry: true, title_or_preview: "A calm morning in a fishing village", charged: false,
      requested_minutes: 3, requested_aspect: "9:16", resumable: true, failed_stage: "finishing", resumes_left: 3 });
  });
  it("an older server sends none of them and nothing breaks", () => {
    const it = normalizeItem({ video_id: "o1", status: "FAILED", can_retry: true })!;
    for (const k of ["title_or_preview", "charged", "requested_minutes", "requested_aspect", "resumable", "failed_stage", "resumes_left"]) expect(it).not.toHaveProperty(k);
    expect(it).toMatchObject({ status: "error", can_retry: true });
  });
  it("drops malformed values instead of throwing", () => {
    const it = normalizeItem(failedWire({ title_or_preview: "   ", charged: "no", requested_minutes: -2, requested_aspect: "wide", resumable: "yes", failed_stage: "baking", resumes_left: -1 }))!;
    for (const k of ["title_or_preview", "charged", "requested_minutes", "requested_aspect", "resumable", "failed_stage", "resumes_left"]) expect(it).not.toHaveProperty(k);
  });
  it("an in-progress item carries what was asked for", () => {
    expect(normalizeItem({ video_id: "m1", status: "RENDERING", title_or_preview: "Trip to Lisbon", requested_minutes: 2, requested_aspect: "1:1" })).toMatchObject({ status: "running", title_or_preview: "Trip to Lisbon", requested_minutes: 2, requested_aspect: "1:1" });
  });
  it("a change in a recovery field is a visible change (the card is redrawn)", () => {
    const a = [normalizeItem(failedWire())!], b = [normalizeItem(failedWire({ resumes_left: 2, resumable: false }))!];
    expect(reuseUnchanged(a, [normalizeItem(failedWire())!])[0]).toBe(a[0]);
    expect(reuseUnchanged(a, b)[0]).toBe(b[0]);
  });
  it("capabilities.video_recovery: only an explicit available:true counts", () => {
    const base = { aspects: [], resolutions: [], lengths: { presets: [1], min_minutes: 1, max_minutes: 5 } };
    expect(parseCapabilities({ ...base, video_recovery: { available: true, max_resumes: 3 } })?.video_recovery).toEqual({ available: true, max_resumes: 3 });
    expect(parseCapabilities({ ...base, video_recovery: { available: true } })?.video_recovery).toEqual({ available: true, max_resumes: 3 });
    for (const v of [undefined, null, {}, { available: false, max_resumes: 3 }, "yes"]) expect(parseCapabilities({ ...base, video_recovery: v })?.video_recovery).toBeUndefined();
  });
});

describe("the title and chips of a card", () => {
  it("prefers title_or_preview and never shows the placeholder title", () => {
    expect(cardTitle({ title: "Untitled video", title_or_preview: "A calm morning" })).toBe("A calm morning");
    expect(cardTitle({ title: "Untitled video" })).toBeNull();
    expect(cardTitle({ title: "Sin título" })).toBeNull();
    expect(cardTitle({ title: "Fishing village" })).toBe("Fishing village");
    expect(cardTitle({ title: "Old title", title_or_preview: "Server title" })).toBe("Server title");
    expect(cardTitle({})).toBeNull();
  });
  it("length (made, else asked), shape and when", () => {
    const base = { id: "x", status: "error" as const, created_at: minAgo(90) };
    expect(cardChips({ ...base, duration_s: 185, requested_minutes: 5, requested_aspect: "9:16" }, NOW)).toEqual([
      { kind: "length", key: "gen.chip_min", params: { n: 3 } }, { kind: "shape", key: "gen.shape_tall", params: { ratio: "9:16" } }, { kind: "when", key: "time.hours", params: { n: 1 } }]);
    expect(cardChips({ ...base, requested_minutes: 3 }, NOW)[0]).toEqual({ kind: "length", key: "gen.chip_min", params: { n: 3 } });
    expect(cardChips({ ...base, requested_minutes: 0.5 }, NOW)[0]).toEqual({ kind: "length", key: "gen.chip_sec", params: { n: 30 } });
    expect(cardChips({ ...base, aspect: "1:1" }, NOW).map((c) => c.key)).toEqual(["gen.shape_square", "time.hours"]);
    expect(cardChips({ id: "x", status: "error" }, NOW)).toEqual([]);
  });
  it("relative time in the units of the list", () => {
    expect(agoParts(minAgo(0), NOW)).toEqual({ key: "time.just_now" });
    expect(agoParts(minAgo(5), NOW)).toEqual({ key: "time.minutes", params: { n: 5 } });
    expect(agoParts(minAgo(60 * 30), NOW)).toEqual({ key: "time.days", params: { n: 1 } });
    expect(agoParts("nope", NOW)).toBeNull();
    expect(agoParts(null, NOW)).toBeNull();
  });
});

describe("failedCardModel: every stage x resumable x charged", () => {
  const stages: [FailedStage, string][] = [["planning", "gen.failed_planning"], ["producing", "gen.failed_producing"], ["finishing", "gen.failed_finishing"]];
  for (const [stage, key] of stages) for (const resumable of [true, false]) for (const charged of [true, false]) {
    it(`${stage}, resumable ${resumable}, charged ${charged}`, () => {
      const m = failedCardModel(normalizeItem(failedWire({ failed_stage: stage, resumable, charged }))!, NOW);
      expect(m.title).toBe("A calm morning in a fishing village");
      expect(m.whatStopped).toBe(key);
      expect(m.chargedLine).toBe(charged ? null : "gen.not_charged");
      expect(m.primary).toEqual(resumable ? { kind: "resume", labelKey: "gen.resume", hintKey: "gen.resume_hint" } : { kind: "start_again", labelKey: "gen.start_again", hintKey: "gen.start_again_hint" });
      expect(m.chips.map((c) => c.kind)).toEqual(["length", "shape", "when"]);
    });
  }
  it("no failed_stage: the plain line; charged unknown says nothing about money", () => {
    const m = failedCardModel(normalizeItem(failedWire({ failed_stage: undefined, charged: undefined }))!, NOW);
    expect(m.whatStopped).toBe("gen.failed_unknown");
    expect(m.chargedLine).toBeNull();
  });
  it("can_retry false and not resumable: never a dead end (R257): Edit and send again, next to Remove", () => {
    expect(failedCardModel(normalizeItem(failedWire({ resumable: false, can_retry: false }))!, NOW).primary).toEqual({ kind: "edit", labelKey: "gen.edit_send", hintKey: "gen.edit_send_hint" });
  });
  // R309 (audit J01, J02): the server's verdict decides, the way the Android card reads it (core/Recovery.kt)
  it("retry_kind try_again: Try again re-sends the same request as the same item", () => {
    const m = failedCardModel(normalizeItem(failedWire({ resumable: false, can_retry: true, retry_kind: "try_again", user_message: "Something went wrong on our side. Try again." }))!, NOW);
    expect(m.primary).toEqual({ kind: "start_again", labelKey: "gen.retry", hintKey: null });
    expect(m.message).toBe("Something went wrong on our side. Try again.");
    expect(m.whatStopped).toBeNull();
  });
  it("retry_kind continue: Continue from where it stopped", () => {
    expect(failedCardModel(normalizeItem(failedWire({ resumable: true, can_retry: true, retry_kind: "continue" }))!, NOW).primary.kind).toBe("resume");
  });
  it("retry_kind edit (the first-video gate): Edit and send again, with the request's own words, shape and length", () => {
    const v = normalizeItem(failedWire({ failed_stage: "planning", resumable: false, can_retry: false, retry_kind: "edit", gate_failed: true, charged: false, title_or_preview: "Why the sky is blue", requested_aspect: "16:9", requested_minutes: 0.75 }))!;
    const m = failedCardModel(v, NOW);
    expect(m.primary).toEqual({ kind: "edit", labelKey: "gen.edit_send", hintKey: "gen.edit_send_hint" });
    expect(m.whatStopped).toBe("gen.first_gate_failed");
    expect(m.chargedLine).toBe("gen.not_charged");
    expect(editAndSendUrl(v)).toBe("/new?prompt=Why+the+sky+is+blue&aspect=16%3A9&minutes=0.75");
  });
  it("retry_kind none, or a named kind the server then refuses: still Edit and send again", () => {
    expect(failedCardModel(normalizeItem(failedWire({ retry_kind: "none", can_retry: false }))!, NOW).primary.kind).toBe("edit");
    expect(failedCardModel(normalizeItem(failedWire({ retry_kind: "try_again", can_retry: false }))!, NOW).primary.kind).toBe("edit");
  });
  it("an older server's card keeps the old words and the old button", () => {
    const m = failedCardModel(normalizeItem({ video_id: "o1", status: "FAILED", can_retry: true, title: "Fish" })!, NOW);
    expect(m).toMatchObject({ title: "Fish", whatStopped: "gen.error_detail", chargedLine: null, primary: { kind: "start_again", labelKey: "gen.retry", hintKey: null } });
  });
  it("a cancelled video keeps its own line and can start again", () => {
    const m = failedCardModel(normalizeItem(failedWire({ status: "CANCELLED", resumable: undefined, failed_stage: undefined, charged: false }))!, NOW);
    expect(m.whatStopped).toBe("gen.cancelled_detail");
    expect(m.chargedLine).toBeNull();
    expect(m.primary.kind).toBe("start_again");
  });
  it("a rejected video shows its own reason and is never re-sent as it is: Edit and send again", () => {
    const m = failedCardModel(normalizeItem({ video_id: "r1", status: "REJECTED", reject_reason: "no" })!, NOW);
    expect(m.whatStopped).toBeNull();
    expect(m.primary.kind).toBe("edit");
  });
});

describe("resumeOutcome", () => {
  it("202 resumed and 200 already running are both success", () => {
    expect(resumeOutcome(202, { message: "resumed", video_id: "f1", status: "ASSETS_CREATION", resumes: 1, resumes_left: 2, failed_stage: "finishing" })).toEqual({ ok: true, resumes_left: 2 });
    expect(resumeOutcome(200, { message: "already running" })).toEqual({ ok: true });
  });
  it("409 codes keep the server's message", () => {
    expect(resumeOutcome(409, { code: "not_failed", message: "m" })).toEqual({ ok: false, kind: "not_failed", message: "m" });
    expect(resumeOutcome(409, { code: "not_resumable", message: "m" })).toEqual({ ok: false, kind: "not_resumable", message: "m" });
    expect(resumeOutcome(409, { code: "resume_limit", message: "m" })).toEqual({ ok: false, kind: "resume_limit", message: "m" });
    expect(resumeOutcome(409, { code: "other" })).toMatchObject({ ok: false, kind: "error" });
  });
  it("404 not_found is gone; a route that does not exist is unsupported; 503 is maintenance", () => {
    expect(resumeOutcome(404, { code: "not_found" })).toMatchObject({ ok: false, kind: "gone" });
    expect(resumeOutcome(404, { message: "Missing Authentication Token" })).toEqual({ ok: false, kind: "unsupported" });
    expect(resumeOutcome(403, null)).toEqual({ ok: false, kind: "unsupported" });
    expect(resumeOutcome(503, { message: "back soon" })).toEqual({ ok: false, kind: "maintenance", message: "back soon" });
    expect(resumeOutcome(500, null)).toMatchObject({ ok: false, kind: "error" });
    expect(resumeOutcome(402, null)).toMatchObject({ ok: false, kind: "error" });   // never charged, so never expected
  });
});

describe("the list around a resume", () => {
  const list = (): TaskItem[] => [{ id: "x", status: "complete" }, normalizeItem(failedWire())!];
  it("the same item is being made again, in place", () => {
    const l = list(), n = markResuming(l, "f1", 2);
    expect(n).toHaveLength(2);
    expect(n[1]).toMatchObject({ id: "f1", status: "running", stage: "assets", resumable: false, can_retry: false, resumes_left: 2, title_or_preview: "A calm morning in a fishing village" });
    expect(n[0]).toBe(l[0]);
  });
  it("when it cannot continue the card falls back to Start again", () => {
    const n = markNotResumable(list(), "f1");
    expect(failedCardModel(n[1], NOW).primary).toMatchObject({ kind: "start_again", labelKey: "gen.start_again" });
    expect(markNotResumable([normalizeItem(failedWire({ can_retry: false }))!], "f1")[0].can_retry).toBe(true);
  });
});
