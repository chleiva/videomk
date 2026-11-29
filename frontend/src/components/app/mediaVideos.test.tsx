// My media with videos, drawn for each state (static markup; the browser run is in docs/MEDIA_VIDEOS_WEB_2026-11-28.md).
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import KindFilter from "./KindFilter";
import BigAddDialog from "./BigAddDialog";
import MediaGrid from "./MediaGrid";
import MediaViewer from "./MediaViewer";
import { finishedLine, PendingGrid, PendingNotes, summaryLine } from "./PendingVideos";
import { ClipNotes } from "./ClipTile";
import type { KeepControl } from "./ClipTile";
import type { RawSnapshot, RawTile } from "../../lib/rawVideos";
import type { Photo } from "../../lib/library";
import type { ClipItem } from "../../lib/videoClips";
import { translate } from "../../lib/i18n";

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const noop = () => {};
const sel = (ids: string[]) => ({ ids, anchor: ids[0] ?? null });
const photo = (id: string, taken = "2026-07-02T09:00:00"): Photo => ({ id, kind: "photo", taken, added: taken, w: 1, h: 1, bytes: 1, thumb_url: `https://t/${id}.jpg`, collections: [] });
const video = (id: string, o: Partial<Photo> = {}): Photo => ({ id, kind: "video", taken: "2026-07-14T10:00:00", added: "2026-07-14T10:00:00", w: 1280, h: 720, bytes: 3e6, thumb_url: `https://t/${id}.jpg`, collections: [], duration: 4, hasAudio: true, sound: false, description: "Waves roll onto a beach.", ...o });

describe("the All | Photos | Videos filter", () => {
  const counts = { photo: 120, video: 8, all: 128 };
  it("a radiogroup of three: one selected, one tab stop, names that carry the count, counts shown", () => {
    const m = html(<KindFilter value="video" counts={counts} onChange={noop} />);
    expect(m).toContain('role="radiogroup"'); expect(m).toContain('aria-label="Show"');
    expect((m.match(/role="radio"/g) ?? []).length).toBe(3);
    expect(m).toContain('aria-checked="true"'); expect((m.match(/aria-checked="true"/g) ?? []).length).toBe(1);
    expect(m).toContain('aria-label="Videos, 8 items"'); expect(m).toContain('aria-label="Photos, 120 items"'); expect(m).toContain('aria-label="All, 128 items"');
    expect(m).toContain(">128<"); expect(m).toContain(">120<"); expect(m).toContain(">8<");
    expect((m.match(/tabindex="0"/g) ?? []).length).toBe(1); expect((m.match(/tabindex="-1"/g) ?? []).length).toBe(2);
  });
  it("1.2k style above 999; no count yet means the names only; one item is singular", () => {
    expect(html(<KindFilter value="all" counts={{ photo: 1234, video: 1, all: 1235 }} onChange={noop} />)).toContain(">1.2k<");
    const m = html(<KindFilter value="all" counts={undefined} onChange={noop} />);
    expect(m).not.toContain('class="mkind-n"'); expect(m).toContain('aria-label="Videos"');
    expect(html(<KindFilter value="all" counts={{ photo: 0, video: 1, all: 1 }} onChange={noop} />)).toContain('aria-label="Videos, 1 item"');
  });
});

describe("a video tile", () => {
  const items = [video("v1", { sound: true }), photo("p1"), video("v2", { duration: 2, description: undefined })];
  const m = html(<MediaGrid items={items} grouped={false} selection={sel([])} onSelection={noop} max={100} />);
  it("poster, play badge, 0:04 chip; the speaker only when the sound was kept; photos stay clean", () => {
    expect((m.match(/mtile-play/g) ?? []).length).toBe(2); expect(m).toContain(">0:04<"); expect(m).toContain(">0:02<");
    expect((m.match(/mtile-snd/g) ?? []).length).toBe(1);
    const photoTile = m.split('role="listitem"').find((x) => x.includes("p1.jpg"))!;
    expect(photoTile).not.toContain("mtile-play"); expect(photoTile).not.toContain("mtile-dur"); expect(photoTile).not.toContain("mtile-prev");
  });
  it("its name says what it is: Video, seconds, sound, date, the one line; the poster alt is the same", () => {
    expect(m).toContain('aria-label="Video, 4 seconds, with sound, July 14, 2026. Waves roll onto a beach."'); expect(m).toContain('alt="Video, 4 seconds, with sound, July 14, 2026. Waves roll onto a beach."');
    expect(m).toContain('aria-label="Video, 2 seconds, July 14, 2026"'); expect(m).toContain('aria-label="Photo, July 2, 2026"');
  });
  it("a visible Preview button for the keyboard (not for photos); the grid is a list; Enter opens, Space selects (see the key handler)", () => {
    expect((m.match(/mtile-prev/g) ?? []).length).toBe(2); expect(m).toContain('aria-label="Preview: Video, 4 seconds, with sound, July 14, 2026. Waves roll onto a beach."'); expect(m).toContain('aria-pressed="false"');
    expect(m).toContain('role="list"');
  });
  it("a month says its photos and videos; every tile still has its own labelled checkbox", () => {
    const g = html(<MediaGrid items={items} grouped selection={sel(["v1"])} onSelection={noop} max={100} />);
    expect(g).toContain("1 photo, 2 videos"); expect(g).toContain("July 2026"); expect((g.match(/mtile-check/g) ?? []).length).toBeGreaterThanOrEqual(3);
    expect(g).toContain("selected");
  });
  it("in the picker (select only) a video has no checkbox, only the tick", () => {
    const p = html(<MediaGrid items={items} grouped={false} selection={sel(["v1"])} onSelection={noop} selectOnly max={100} />);
    expect(p).not.toContain("mtile-check"); expect(p).toContain("mtile-tick");
  });
});

const tile = (o: Partial<RawTile> = {}): RawTile => ({ key: "r1", name: "a.mp4", bytes: 1, poster: "blob:p", stage: "uploading", pct: 42, ...o });
const snap = (tiles: RawTile[], extra: Partial<RawSnapshot> = {}): RawSnapshot => ({ tiles, active: tiles.filter((x) => x.stage !== "failed").length, added: 0, already: 0, failed: tiles.filter((x) => x.stage === "failed").length, ...extra });
const grid = (s: RawSnapshot, t = en) => html(<PendingGrid snap={s} adder={null} t={t} />);
const notes = (s: RawSnapshot) => html(<PendingNotes snap={s} adder={null} limits={{ maxBytes: 20_000_000_000, maxMinutes: 240 }} />);

describe("videos on their way in", () => {
  it("nothing on its way, nothing drawn", () => { expect(grid(snap([]))).toBe(""); });
  it("a tile at once with the device poster; a ring with the percent only while bytes move; Adding while the server finishes", () => {
    const up = grid(snap([tile()]));
    expect(up).toContain('src="blob:p"'); expect(up).toContain("mpend-ring"); expect(up).toContain(">42%<"); expect(up).toContain("Video, a.mp4, Adding 42%"); expect(up).toContain('aria-label="Stop adding this video: a.mp4"');
    const prep = grid(snap([tile({ stage: "processing", pct: 100 })]));
    expect(prep).toContain("mtile-shimmer"); expect(prep).not.toContain("%<"); expect(prep).toContain("Video, a.mp4, Adding");
    expect(grid(snap([tile({ stage: "saving", pct: 100 })]))).toContain("is-full");
    expect(grid(snap([tile({ stage: "waiting", pct: 0 })]))).toContain("Waiting its turn");
  });
  it("a tile that did not work: a retry mark when it can be tried again, a warning when not; Remove; no ring", () => {
    const again = grid(snap([tile({ stage: "failed", pct: 0, failure: { kind: "upload", retry: true } })]));
    expect(again).toContain("mpend-bad"); expect(again).toContain('aria-label="Try again: a.mp4"'); expect(again).toContain('aria-label="Remove: a.mp4"'); expect(again).not.toContain("mpend-ring"); expect(again).toContain("Not added");
    const stop = grid(snap([tile({ stage: "failed", pct: 0, failure: { kind: "full", retry: false } })]));
    expect(stop).not.toContain("Try again"); expect(stop).toContain('aria-label="Remove: a.mp4"');
  });
  it("the summary line says how many and how many are done; the spoken line is separate", () => {
    const a = notes(snap([tile(), tile({ key: "r2", stage: "processing" })]));
    expect(a).toContain('role="status"'); expect(a).toContain('aria-live="polite"'); expect(a).toContain("Adding 2 videos…");
    expect(notes(snap([tile()]))).toContain("Adding 1 video…");
    expect(notes(snap([tile({ key: "r2" })], { added: 7 }))).toContain("Adding 8 videos, 7 done");
  });
  it("each file that failed has its OWN line (its name and what failed) with Try again only when it can; a group says how many and offers Try all again", () => {
    const bad = notes(snap([tile({ stage: "failed", failure: { kind: "full", message: "Your videos are full (10 videos). Pro holds more. You can also delete some.", retry: false } })]));
    expect(bad).toContain("a.mp4"); expect(bad).toContain("Your videos are full (10 videos). Pro holds more. You can also delete some."); expect(bad).not.toContain("Try again"); expect(bad).toContain(">Remove<");
    const retry = notes(snap([tile({ stage: "failed", failure: { kind: "upload", retry: true } })]));
    expect(retry).toContain("The upload stopped before it finished."); expect(retry).toContain(">Try again<");
    const many = notes(snap([tile({ key: "a", name: "a.mp4", stage: "failed", failure: { kind: "upload", retry: true } }), tile({ key: "b", name: "b.mov", stage: "failed", failure: { kind: "type", retry: false } }), tile({ key: "c", name: "c.mp4", stage: "failed", failure: { kind: "processing", retry: true } })]));
    expect(many).toContain("3 videos were not added."); expect(many).toContain("Try all again"); expect(many).toContain("b.mov"); expect(many).toContain("This file is not a video we can use.");
    expect(notes(snap([]))).not.toContain("mpend-bad-row");
  });
  it("a finished group says what was added and what was already there", () => {
    expect(finishedLine({ added: 25, already: 0 }, en)).toBe("25 videos added");
    expect(finishedLine({ added: 25, already: 2 }, en)).toBe("23 videos added, 2 already in My media");
    expect(finishedLine({ added: 1, already: 1 }, en)).toBe("1 video is already in My media");
    expect(finishedLine({ added: 0, already: 0 }, en)).toBe("");
    expect(summaryLine({ active: 3, added: 0, already: 0 }, es)).toBe("Agregando 3 videos…");
  });
  it("Spanish", () => {
    expect(grid(snap([tile()]), es)).toContain("Video, a.mp4, Agregando 42%");
  });
});

describe("the viewer", () => {
  it("an older 5-second copy: the player's own controls, no sound unless kept, the description and the facts; the actions say Use in a video", () => {
    const m = html(<MediaViewer items={[video("v1", { sound: true }), photo("p1")]} index={0} onIndex={noop} onClose={noop} onMakeVideo={noop} onDelete={noop} collections={[{ id: "c1", name: "Holiday", count: 1 }]} onAddToCollection={noop} onNewCollection={noop} />);
    expect(m).toContain("Video, July 14, 2026"); expect(m).toContain("Waves roll onto a beach."); expect(m).toContain("Use in a video"); expect(m).toContain("Add to collection"); expect(m).toContain(">Delete<");
    expect(m).toContain("4 seconds"); expect(m).toContain("Sound kept"); expect(m).toContain("3 MB");
    expect(m).toContain('aria-label="Loading the video"');   // the link comes a moment later
    expect(m).not.toContain("Download"); expect(m).not.toContain("Only 5 seconds");
  });
  it("an original: its real length, 'Has sound', the note that only 5 seconds are used, and a Download link once the link is there", () => {
    const m = html(<MediaViewer items={[video("v1", { original: true, hasAudio: true, duration: 155, usedSeconds: 5, description: undefined })]} index={0} onIndex={noop} onClose={noop} onMakeVideo={noop} onDelete={noop} />);
    expect(m).toContain("2 min 35 s"); expect(m).toContain("Has sound"); expect(m).toContain("Only 5 seconds of a video are used. You choose which ones when you make a video."); expect(m).not.toContain("Sound kept");
    const short = html(<MediaViewer items={[video("v1", { original: true, hasAudio: false, duration: 4 })]} index={0} onIndex={noop} onClose={noop} onMakeVideo={noop} onDelete={noop} />);
    expect(short).toContain("No sound"); expect(short).not.toContain("Only 5 seconds");
  });
  it("a photo keeps Make a video; a silent older copy says so", () => {
    const m = html(<MediaViewer items={[photo("p1")]} index={0} onIndex={noop} onClose={noop} onMakeVideo={noop} onDelete={noop} />);
    expect(m).toContain("Make a video"); expect(m).not.toContain("Use in a video"); expect(m).not.toContain("What happens");
    expect(html(<MediaViewer items={[video("v1")]} index={0} onIndex={noop} onClose={noop} onMakeVideo={noop} onDelete={noop} />)).toContain(">Silent<");
  });
});

describe("Keep in my media in Create", () => {
  const ready = (o: Partial<ClipItem> = {}): ClipItem => ({ key: "c1", name: "a.mp4", state: "ready", pct: 100, id: "clip1", useAudio: false, bytes: 1, slow: false, poster: "blob:x", clip: { id: "clip1", status: "ready", ready: true, useAudio: false, duration: 4 }, ...o });
  const keep = (state: ReturnType<KeepControl["state"]>, error?: string): KeepControl => ({ state: () => state, error: () => error, onKeep: noop });
  const view = (items: ClipItem[], k: KeepControl, t = en) => html(<ClipNotes items={items} t={t} onRetry={noop} onRemove={noop} keep={k} />);
  it("a ready clip offers 'Keep in my media'; once kept (or already kept at upload) it says 'In My media' with a check", () => {
    expect(view([ready()], keep("idle"))).toContain("Keep in my media"); expect(view([ready()], keep("idle"))).toContain("<button");
    const done = view([ready()], keep("kept")); expect(done).toContain("In My media"); expect(done).not.toContain("<button"); expect(done).toContain('role="status"');
    expect(view([ready()], keep("busy"))).toContain("Saving…");
  });
  it("a clip still on its way has no Keep yet; two clips are told apart by number", () => {
    expect(view([ready({ state: "analysing", id: undefined })], keep("idle"))).not.toContain("Keep in my media");
    const two = view([ready(), ready({ key: "c2", id: "clip2" })], keep("idle"));
    expect(two).toContain('aria-label="Keep in my media: video 1"'); expect(two).toContain('aria-label="Keep in my media: video 2"');
  });
  it("a refusal says why in the server's words, or ours; no keep control means no row", () => {
    expect(view([ready()], keep("error", "Your videos are full (10 videos)."))).toContain("Your videos are full (10 videos).");
    expect(view([ready()], keep("error"))).toContain("We could not keep this video. Try again.");
    expect(html(<ClipNotes items={[ready()]} t={en} onRetry={noop} onRemove={noop} />)).not.toContain("Keep in my media");
  });
  it("Spanish", () => { expect(view([ready()], keep("idle"), es)).toContain("Guardar en mis medios"); expect(view([ready()], keep("kept"), es)).toContain("En mis medios"); });
});

// ---------------------------------------------------------------- R216: the one question before a big add
describe("the big-add dialog", () => {
  const f = (size: number) => ({ size } as File);
  const dlg = (t: typeof en, o: { files?: File[]; bps?: number | null; mobile?: boolean } = {}) =>
    html(<BigAddDialog files={o.files ?? [f(6_400_000_000)]} bytesPerSecond={o.bps ?? null} mobile={o.mobile ?? false} t={t} onAdd={noop} onCancel={noop} />);
  it("a labelled modal: title with the count, size, a calm line to keep the tab open, Add and Cancel", () => {
    const m = dlg(en);
    expect(m).toContain('role="dialog"'); expect(m).toContain('aria-modal="true"');
    expect(m).toContain("Add 1 video?"); expect(m).toContain("6.4 GB"); expect(m).toContain("Keep this tab open until it finishes."); expect(m).toContain(">Add<"); expect(m).toContain(">Cancel<");
    expect(m).not.toContain("on this connection");   // no measured speed: no time line, no invented number
    expect(m).not.toContain("mobile data");
    expect(m.indexOf("data-autofocus")).toBeLessThan(m.indexOf(">Add<"));   // the first action holds the focus
  });
  it("several files: the plural title; with a measured speed the time is in the sentence", () => {
    const m = dlg(en, { files: [f(900_000_000), f(1_100_000_000)], bps: 35 * 125_000 });
    expect(m).toContain("Add 2 videos?"); expect(m).toContain("2 GB · About 1 h 5 min on this connection".replace("About 1 h 5 min", "About 8 min"));
  });
  it("mobile data adds one line with the size; in Spanish everything is Spanish", () => {
    const m = dlg(en, { mobile: true });
    expect(m).toContain("You are on mobile data. This will use 6.4 GB.");
    const e = dlg(es, { mobile: true, bps: 35 * 125_000 });
    expect(e).toContain("¿Agregar 1 video?"); expect(e).toContain("Estás con datos móviles. Esto usará 6.4 GB."); expect(e).toContain("Unos 25 min con esta conexión");
    expect(e).toContain("Mantén esta pestaña abierta hasta que termine."); expect(e).toContain(">Agregar<"); expect(e).toContain(">Cancelar<");
  });
  it("never says check, scan, verify, safe or review", () => {
    for (const m of [dlg(en, { mobile: true, bps: 1e6 }), dlg(es, { mobile: true, bps: 1e6 })]) expect(m.toLowerCase()).not.toMatch(/check|scan|verif|safe|safety|review|revis|segur/);
  });
});
