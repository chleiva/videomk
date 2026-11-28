// My media with videos, drawn for each state (static markup; the browser run is in docs/MEDIA_VIDEOS_WEB_2026-11-28.md).
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import KindFilter from "./KindFilter";
import MediaGrid from "./MediaGrid";
import MediaViewer from "./MediaViewer";
import { PendingGrid, PendingNotes } from "./PendingVideos";
import { ClipNotes } from "./ClipTile";
import type { KeepControl } from "./ClipTile";
import type { AdderSnapshot, AddTile } from "../../lib/mediaVideos";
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

const tile = (o: Partial<AddTile> = {}): AddTile => ({ key: "c1", name: "a.mp4", poster: "blob:p", stage: "uploading", pct: 42, sound: false, ...o });
const snap = (tiles: AddTile[], extra: Partial<AdderSnapshot> = {}): AdderSnapshot => ({ tiles, active: tiles.filter((x) => x.stage !== "failed").length, added: 0, failed: tiles.filter((x) => x.stage === "failed").length, ...extra });
const grid = (s: AdderSnapshot, t = en) => html(<PendingGrid snap={s} adder={null} t={t} />);
const notes = (s: AdderSnapshot) => html(<PendingNotes snap={s} adder={null} limits={{ limit: 150 }} />);

describe("videos on their way in", () => {
  it("nothing on its way, nothing drawn", () => { expect(grid(snap([]))).toBe(""); });
  it("a tile at once with the device poster; a ring with the percent only while bytes move; Adding everywhere else", () => {
    const up = grid(snap([tile()]));
    expect(up).toContain('src="blob:p"'); expect(up).toContain("mpend-ring"); expect(up).toContain(">42%<"); expect(up).toContain("Video, Adding 42%"); expect(up).toContain('aria-label="Stop adding this video"');
    const prep = grid(snap([tile({ stage: "preparing", pct: 100 })]));
    expect(prep).toContain("mtile-shimmer"); expect(prep).not.toContain("%<"); expect(prep).toContain("Video, Adding");
    expect(grid(snap([tile({ stage: "saving", pct: 100 })]))).toContain("is-full");
    expect(grid(snap([tile({ stage: "waiting", pct: 0 })]))).toContain("Waiting its turn");
  });
  it("a tile that did not work: a retry mark when it can be tried again, a warning when not; Remove; no ring", () => {
    const again = grid(snap([tile({ stage: "failed", pct: 0, failure: { kind: "network", retry: true } })]));
    expect(again).toContain("mpend-bad"); expect(again).toContain('aria-label="Try again"'); expect(again).toContain('aria-label="Remove"'); expect(again).not.toContain("mpend-ring"); expect(again).toContain("Not added");
    const stop = grid(snap([tile({ stage: "failed", pct: 0, failure: { kind: "videos_full", retry: false } })]));
    expect(stop).not.toContain('aria-label="Try again"'); expect(stop).toContain('aria-label="Remove"');
  });
  it("the line under: how many are on their way, in a polite live region; a failure says why, with Try again only when it can", () => {
    const a = notes(snap([tile(), tile({ key: "c2", stage: "preparing" })]));
    expect(a).toContain('role="status"'); expect(a).toContain('aria-live="polite"'); expect(a).toContain("Adding 2 videos…");
    expect(notes(snap([tile()]))).toContain("Adding 1 video…");
    const bad = notes(snap([tile({ stage: "failed", failure: { kind: "videos_full", message: "Your videos are full (10 videos). Pro holds more. You can also delete some.", retry: false } })]));
    expect(bad).toContain("Your videos are full (10 videos). Pro holds more. You can also delete some."); expect(bad).not.toContain("Try again"); expect(bad).toContain(">Remove<");
    const retry = notes(snap([tile({ stage: "failed", failure: { kind: "network", retry: true } })]));
    expect(retry).toContain("We could not add this video. Try again, or choose another."); expect(retry).toContain(">Try again<");
    expect(notes(snap([]))).not.toContain("mpend-bad-row");
  });
  it("Spanish", () => {
    expect(grid(snap([tile()]), es)).toContain("Video, Agregando 42%");
  });
});

describe("the viewer", () => {
  it("a video gets the player's own controls, a loop, no sound unless kept, the description and the facts; the actions say Use in a video", () => {
    const m = html(<MediaViewer items={[video("v1", { sound: true }), photo("p1")]} index={0} onIndex={noop} onClose={noop} onMakeVideo={noop} onDelete={noop} collections={[{ id: "c1", name: "Holiday", count: 1 }]} onAddToCollection={noop} onNewCollection={noop} />);
    expect(m).toContain("Video, July 14, 2026"); expect(m).toContain("Waves roll onto a beach."); expect(m).toContain("Use in a video"); expect(m).toContain("Add to collection"); expect(m).toContain(">Delete<");
    expect(m).toContain("4 seconds"); expect(m).toContain("Sound kept"); expect(m).toContain("3 MB");
    expect(m).toContain('aria-label="Loading the video"');   // the link comes a moment later
  });
  it("a photo keeps Make a video; a silent video says so", () => {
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
