// R250: the rules of the one Create flow: counter, status, cap, intake, grid selection and Undo, the time line, the fit line (docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md section 7).
import { describe, expect, it } from "vitest";
import {
  UNDO_MS, allSelected, announceKey, capText, counterText, dragHasFiles, etaParts, etaWords, failedCount, filterCounts, filterItems, fitLine, gridReduce, gridStart, hasWords, inFlight, intake, libraryRoom, orderItems, pastedFiles,
  removeBatch, roomLeft, showExamples, statusOf, statusText, tally, tileLabel, undoBatch, visibleItems,
} from "./attach";
import type { AttachItem } from "./attach";
import { translate } from "./i18n";

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const item = (id: string, o: Partial<AttachItem> = {}): AttachItem => ({ id, kind: "photo", status: "ready", pct: 100, source: "device", ...o });
const many = (photos: number, videos: number, o: Partial<AttachItem> = {}): AttachItem[] => [...Array.from({ length: photos }, (_, i) => item(`p${i}`, o)), ...Array.from({ length: videos }, (_, i) => item(`v${i}`, { kind: "video", ...o }))];
const file = (name: string, type = "") => ({ name, type, size: 10 } as File);

describe("the counter: ONE line for photos and videos together", () => {
  it("75 photos · 22 videos; a kind with none is left out; singular and plural; nothing when empty", () => {
    expect(counterText(many(75, 22), en)).toBe("75 photos · 22 videos");
    expect(counterText(many(1, 0), en)).toBe("1 photo");
    expect(counterText(many(0, 1), en)).toBe("1 video");
    expect(counterText(many(0, 0), en)).toBe("");
    expect(counterText(many(75, 22), es)).toBe("75 fotos · 22 videos");
    expect(tally(many(75, 22))).toEqual({ photos: 75, videos: 22, total: 97 });
  });
  it("the cap shows only from 90% of it ('450 of 500'), 'Full' at the cap; never a bare 100 badge", () => {
    expect(capText(97, 500, en)).toBeNull();
    expect(capText(449, 500, en)).toBeNull();
    expect(capText(450, 500, en)).toBe("450 of 500");
    expect(capText(500, 500, en)).toBe("500 of 500 · Full");
    expect(capText(27, 30, en)).toBe("27 of 30");   // the plan's own number (Free 30)
    expect(capText(5, 0, en)).toBeNull();
    expect(capText(500, 500, es)).toBe("500 de 500 · Lleno");
  });
  it("the room left is the server's total minus everything attached, never below zero", () => {
    expect(roomLeft(500, 97)).toBe(403); expect(roomLeft(30, 31)).toBe(0); expect(roomLeft(200, 0)).toBe(200);
  });
});

describe("the ONE status line", () => {
  it("nothing when everything is ready", () => expect(statusOf(many(3, 2))).toEqual({ kind: "none" }));
  it("uploading: the overall percentage over everything that did not fail; ready counts 100", () => {
    const items = [...many(2, 0), item("a", { status: "uploading", pct: 50 }), item("b", { status: "waiting", pct: 0 })];
    expect(statusOf(items)).toEqual({ kind: "uploading", pct: 62 });
    expect(statusText(statusOf(items), en)).toBe("Uploading 62%");
    expect(statusText(statusOf(items), es)).toBe("Subiendo 62%");
  });
  it("never shows 100% while something is still going (99 at most) and ignores failed items in the percentage", () => {
    expect(statusOf([item("a", { status: "uploading", pct: 99 }), ...many(5, 0)])).toEqual({ kind: "uploading", pct: 99 });
    expect(statusOf([item("a", { status: "uploading", pct: 40 }), item("b", { status: "failed" })])).toEqual({ kind: "uploading", pct: 40 });
  });
  it("preparing (a video being read or cut on this computer) says how many are ready", () => {
    const s = statusOf([...many(3, 0), item("v", { kind: "video", status: "preparing", pct: 10 })]);
    expect(s).toEqual({ kind: "preparing", done: 3, total: 4 }); expect(statusText(s, en)).toBe("Preparing 3 of 4");
  });
  it("failed only when nothing is going on: '2 didn't upload'", () => {
    const items = [...many(3, 0), item("x", { status: "failed", retry: true }), item("y", { status: "failed" })];
    expect(statusOf(items)).toEqual({ kind: "failed", n: 2 }); expect(statusText(statusOf(items), en)).toBe("2 didn't upload"); expect(statusText({ kind: "failed", n: 1 }, en)).toBe("1 didn't upload");
    expect(failedCount(items)).toBe(2);
  });
  it("in flight means uploading, waiting or preparing (the tab then asks before closing); ready and failed are settled", () => {
    expect(inFlight(many(3, 0))).toBe(false); expect(inFlight([item("a", { status: "failed" })])).toBe(false);
    for (const status of ["uploading", "waiting", "preparing"] as const) expect(inFlight([item("a", { status })])).toBe(true);
  });
  it("the screen reader hears 25, 50, 75, 100 and changes of kind, not every percent", () => {
    const k = (pct: number) => announceKey({ kind: "uploading", pct });
    expect(k(3)).toBe(k(24)); expect(k(24)).not.toBe(k(25)); expect(k(26)).toBe(k(49)); expect(k(50)).toBe(k(74)); expect(k(74)).not.toBe(k(75)); expect(announceKey({ kind: "none" })).toBe("");
    expect(announceKey({ kind: "failed", n: 2 })).not.toBe(announceKey({ kind: "failed", n: 3 }));
  });
});

describe("what a file chooser, a drop or a paste brings", () => {
  const files = [file("a.jpg", "image/jpeg"), file("clip.mov", ""), file("b.png", "image/png"), file(".DS_Store"), file("notes.pdf", "application/pdf"), file("c.HEIC", "")];
  it("pictures and videos, in the order given; anything else is dropped quietly", () => {
    const r = intake(files, { room: 100, cap: 500, videos: true });
    expect(r.picks.map((p) => `${p.kind}:${p.file.name}`)).toEqual(["photo:a.jpg", "video:clip.mov", "photo:b.png", "photo:c.HEIC"]);
    expect(r.skipped).toBe(2); expect(r.note).toBeNull();
  });
  it("without the video feature a video is not taken (it is not a picture)", () => {
    expect(intake(files, { room: 100, cap: 500, videos: false }).picks.map((p) => p.file.name)).toEqual(["a.jpg", "b.png", "c.HEIC"]);
  });
  it("150 files with room for 120 add 120 and say it ONCE: 'Added 120. 500 is the most in one video.'", () => {
    const list = Array.from({ length: 150 }, (_, i) => file(`p${i}.jpg`, "image/jpeg"));
    const r = intake(list, { room: 120, cap: 500, technicalMax: 500, videos: true });
    expect(r.picks).toHaveLength(120); expect(r.left).toBe(30); expect(r.note).toEqual({ kind: "added", added: 120, cap: 500 });
    expect(en("cx.cap.added", { added: 120, max: 500 })).toBe("Added 120. 500 is the most in one video.");
  });
  it("a lower plan number with no room at all names the plan's limit", () => {
    const r = intake([file("a.jpg", "image/jpeg")], { room: 0, cap: 30, technicalMax: 500, videos: true });
    expect(r.picks).toHaveLength(0); expect(r.note).toEqual({ kind: "plan", cap: 30 });
    expect(en("cx.cap.plan", { plan: "Free", max: 30 })).toBe("Your Free plan allows 30 in one video.");
    expect(es("cx.cap.plan", { plan: "Free", max: 30 })).toBe("Tu plan Free permite 30 en un video.");
  });
  it("photos and videos fill ONE room: 400 photos + 100 videos reach 500, there is no separate cap on videos", () => {
    const r = intake([...Array.from({ length: 400 }, (_, i) => file(`p${i}.jpg`, "image/jpeg")), ...Array.from({ length: 150 }, (_, i) => file(`v${i}.mp4`, "video/mp4"))], { room: 500, cap: 500, videos: true });
    expect(r.picks.filter((p) => p.kind === "video")).toHaveLength(100); expect(r.picks).toHaveLength(500); expect(r.left).toBe(50);
  });
  it("a paste: pictures from the clipboard files, then from file items; a text paste brings nothing (the text goes to the prompt)", () => {
    const img = file("image.png", "image/png");
    expect(pastedFiles({ files: [img] })).toEqual([img]);
    expect(pastedFiles({ files: [], items: [{ kind: "string", getAsFile: () => null }, { kind: "file", getAsFile: () => img }] })).toEqual([img]);
    expect(pastedFiles({ files: [], items: [{ kind: "string", getAsFile: () => null }] })).toEqual([]);
    expect(pastedFiles(null)).toEqual([]);
  });
  it("a drag shows 'Drop to add' only when it carries files (not text or a link)", () => {
    expect(dragHasFiles({ types: ["Files"] })).toBe(true); expect(dragHasFiles({ types: ["text/plain", "Files"] })).toBe(true); expect(dragHasFiles({ types: ["text/uri-list"] })).toBe(false); expect(dragHasFiles(null)).toBe(false);
    expect(en("cx.drop")).toBe("Drop to add");
  });
});

describe("the grid: filter, select, remove, Undo", () => {
  const items = many(75, 22);
  it("filter counts and views: All 97, Photos 75, Videos 22", () => {
    expect(filterCounts(items)).toEqual({ all: 97, photo: 75, video: 22 });
    expect(filterItems(items, "video")).toHaveLength(22); expect(filterItems(items, "photo")).toHaveLength(75); expect(filterItems(items, "all")).toHaveLength(97);
  });
  it("Select (or a long press) starts selection; a tap toggles; Select all takes the current filter; Done ends it", () => {
    let s = gridReduce(gridStart, { type: "select-mode" });
    expect(s.selecting).toBe(true);
    s = gridReduce(s, { type: "toggle", id: "p1" }); s = gridReduce(s, { type: "toggle", id: "p2" }); s = gridReduce(s, { type: "toggle", id: "p1" });
    expect(s.selected).toEqual(["p2"]);
    s = gridReduce(s, { type: "filter", filter: "video" });
    s = gridReduce(s, { type: "all", ids: filterItems(items, "video").map((i) => i.id) });
    expect(s.selected).toHaveLength(23); expect(allSelected(filterItems(items, "video"), s.selected)).toBe(true); expect(allSelected(items, s.selected)).toBe(false);
    s = gridReduce(s, { type: "done" });
    expect(s).toMatchObject({ selecting: false, selected: [] });
  });
  it("a tap on a tile with selection off enters selection with that tile; removed ids leave the selection", () => {
    let s = gridReduce(gridStart, { type: "toggle", id: "p3" });
    expect(s).toMatchObject({ selecting: true, selected: ["p3"] });
    s = gridReduce(s, { type: "drop", ids: ["p3"] }); expect(s.selected).toEqual([]);
  });
  it("97 attached: select 4, remove them in one step, Undo restores them at their old places (the order never changes)", () => {
    const all = many(75, 22), ids = ["p3", "p10", "v2", "v5"];
    let hidden = removeBatch(new Set<string>(), ids);
    const after = visibleItems(all, hidden);
    expect(after).toHaveLength(93); expect(tally(after)).toEqual({ photos: 73, videos: 20, total: 93 });
    expect(after.some((i) => ids.includes(i.id))).toBe(false);
    hidden = undoBatch(hidden, ids);
    expect(visibleItems(all, hidden).map((i) => i.id)).toEqual(all.map((i) => i.id));
    expect(UNDO_MS).toBe(6000);
    expect(en("cx.grid.removed", { n: 4 })).toBe("Removed 4"); expect(en("cx.undo")).toBe("Undo"); expect(en("cx.grid.remove", { n: 4 })).toBe("Remove 4"); expect(en("cx.grid.select_all", { n: 97 })).toBe("Select all 97");
  });
  it("the list is in the order of attaching whatever the source; an id its source forgot drops out", () => {
    const by = new Map([["a", item("a")], ["c", item("c", { kind: "video" })], ["b", item("b")]]);
    expect(orderItems(["a", "b", "x", "c"], by).map((i) => i.id)).toEqual(["a", "b", "c"]);
  });
  it("the library picker's room line", () => { expect(libraryRoom(120, 5)).toBe(115); expect(libraryRoom(3, 5)).toBe(0); expect(en("cx.lib.room", { n: 0 })).toBe("Room for 0 more"); expect(en("cx.lib.add", { n: 5 })).toBe("Add 5"); });
});

describe("what a tile says to a screen reader", () => {
  it("photo 3 of 97; video with its length and state; a failed one says what to do", () => {
    expect(tileLabel(item("p"), 3, 97, en)).toBe("Photo 3 of 97");
    expect(tileLabel(item("v", { kind: "video", duration: 14, status: "uploading", pct: 72 }), 2, 97, en)).toBe("Video, 0:14, uploading 72 percent");
    expect(tileLabel(item("v", { kind: "video", duration: 20, status: "failed", retry: true }), 2, 97, en)).toBe("Video, 0:20, did not upload. Press to try again");
    expect(tileLabel(item("v", { kind: "video", status: "failed", reason: "cx.item.unreadable" }), 2, 97, en)).toBe("Video, did not upload. We couldn't read this video.");
    expect(tileLabel(item("v", { kind: "video", duration: 154, status: "waiting" }), 1, 2, es)).toBe("Video, 2:34, en espera");
  });
});

describe("the time line (spec 3.9): the upper end, whole numbers, one value, nothing under 3 minutes", () => {
  const w = (s: number | null | undefined) => etaWords(s, en);
  it("under 3 minutes: nothing", () => { expect(w(0)).toBeNull(); expect(w(179)).toBeNull(); expect(w(null)).toBeNull(); expect(w(undefined)).toBeNull(); expect(etaParts(NaN)).toBeNull(); });
  it("3 to 10 minutes: whole minutes, rounded up", () => { expect(w(180)).toBe("Takes about 3 min. You can leave the app."); expect(w(181)).toBe("Takes about 4 min. You can leave the app."); expect(w(420)).toBe("Takes about 7 min. You can leave the app."); expect(w(600)).toBe("Takes about 10 min. You can leave the app."); });
  it("10 to 60 minutes: the next 5 minutes", () => { expect(w(601)).toBe("Takes about 15 min. You can leave the app."); expect(w(12 * 60)).toBe("Takes about 15 min. You can leave the app."); expect(w(1500)).toBe("Takes about 25 min. You can leave the app."); expect(w(3600)).toBe("Takes about 1 h. You can leave the app."); });
  it("an hour and more: the next 15 minutes, 'about 1 h 15 min', 'about 2 h'", () => {
    expect(w(3601)).toBe("Takes about 1 h 15 min. You can leave the app."); expect(w(75 * 60)).toBe("Takes about 1 h 15 min. You can leave the app."); expect(w(7200)).toBe("Takes about 2 h. You can leave the app."); expect(w(7201)).toBe("Takes about 2 h 15 min. You can leave the app.");
    expect(etaParts(3 * 3600)).toEqual({ kind: "h", h: 3 });
  });
  it("every shown line contains 'You can leave the app.' and Spanish says it too", () => { for (const s of [200, 900, 5000]) expect(w(s)).toContain("You can leave the app."); expect(etaWords(900, es)).toBe("Tarda unos 15 min. Puedes salir de la app."); });
});

describe("more attached than fits the chosen length (spec 3.10)", () => {
  const presets = [0.5, 1, 2, 3, 5, 6, 8, 12];
  it("nothing when everything fits, or when the server did not say", () => { expect(fitLine({ fits_all: true }, presets)).toBeNull(); expect(fitLine({}, presets)).toBeNull(); expect(fitLine(null, presets)).toBeNull(); });
  it("one line with the length that holds it all", () => { expect(fitLine({ fits_all: false, suggested_minutes: 6 }, presets)).toEqual({ suggested: 6 }); });
  it("a length the plan does not make, or that is not a preset, is not offered (the line stays, without the button)", () => {
    expect(fitLine({ fits_all: false, suggested_minutes: 8 }, presets, 5)).toEqual({ suggested: null });
    expect(fitLine({ fits_all: false, suggested_minutes: 7 }, presets)).toEqual({ suggested: null });
    expect(fitLine({ fits_all: false, suggested_minutes: null }, presets)).toEqual({ suggested: null });
  });
  it("the words, English and Spanish", () => { expect(en("cx.fit", { length: "2 min" })).toBe("That's a lot for 2 min. Some won't make it in."); expect(en("cx.fit.use", { length: "6 min" })).toBe("Use 6 min"); expect(es("cx.fit.use", { length: "6 min" })).toBe("Usar 6 min"); });
});

describe("Create with media and an empty prompt (spec 7, items 4 and 5)", () => {
  it("media is enough: active with an empty prompt; with nothing attached it needs words", () => {
    expect(hasWords("", [1])).toBe(true); expect(hasWords("   ", [])).toBe(false); expect(hasWords("a trip", [])).toBe(true); expect(hasWords("", [], true)).toBe(true);
  });
  it("the example prompts show only with media attached and an empty prompt", () => {
    expect(showExamples("", [1])).toBe(true); expect(showExamples("a trip", [1])).toBe(false); expect(showExamples("", [])).toBe(false);
    expect(en("cx.ex.1")).toBe("Tell the story of our trip"); expect(en("cx.ex.2")).toBe("Cartoon friends react to my videos"); expect(en("cx.ex.3")).toBe("The best moments, with music");
  });
});
