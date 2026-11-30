// The attached area and the grid dialog, drawn for the owner's case (75 photos + 22 videos) and its states (static markup; the browser run with screenshots is in docs/WEB_CREATE_ONE_FLOW_2026-11-30.md).
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { AttachDock, AttachTile, DropOverlay, UndoBar } from "./AttachDock";
import AttachGrid from "./AttachGrid";
import type { AttachItem } from "../../lib/attach";
import { translate } from "../../lib/i18n";

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const item = (id: string, o: Partial<AttachItem> = {}): AttachItem => ({ id, kind: "photo", status: "ready", pct: 100, source: "device", thumb: `blob:${id}`, ...o });
const owner = (o: Partial<AttachItem> = {}): AttachItem[] => [...Array.from({ length: 75 }, (_, i) => item(`p${i}`, o)), ...Array.from({ length: 22 }, (_, i) => item(`v${i}`, { kind: "video", duration: 6 + i, ...o }))];
const noop = () => {};
const dock = (items: AttachItem[], o: { cap?: number; t?: typeof en; keepOpen?: boolean; canAdd?: boolean } = {}) =>
  html(<AttachDock items={items} cap={o.cap ?? 500} t={o.t ?? en} onOpenGrid={noop} onRetry={noop} onAdd={noop} canAdd={o.canAdd ?? true} keepOpen={o.keepOpen ?? false} />);
const count = (m: string, re: RegExp) => (m.match(re) ?? []).length;

describe("the attached area", () => {
  it("nothing attached, nothing drawn", () => expect(dock([])).toBe(""));
  it("97 items: the strip is a list of 97 tiles + the add tile, ONE counter button '75 photos · 22 videos' that opens the grid, no warning card, no per-video line", () => {
    const m = dock(owner());
    expect(count(m, /role="listitem"/g)).toBe(98); expect(m).toContain('role="list"'); expect(m).toContain("75 photos · 22 videos, list");
    expect(m).toContain('aria-haspopup="dialog"'); expect(m).toContain("75 photos · 22 videos"); expect(m).toContain("attached. Show all and remove.");
    expect(m).not.toMatch(/notice|warning|set aside|not used|summar/i); expect(m).not.toContain(" · Uploading");
    expect(m).toContain("0:06"); expect(m).toContain("0:27");   // video tiles carry their length
  });
  it("a tile says what it is and its state to a screen reader: kind, length, uploading percent", () => {
    const m = dock([item("a"), item("b", { kind: "video", duration: 14, status: "uploading", pct: 72 })]);
    expect(m).toContain('aria-label="Photo 1 of 2"'); expect(m).toContain('aria-label="Video, 0:14, uploading 72 percent"'); expect(m).toContain("atile-bar");
  });
  it("uploading: ONE quiet status 'Uploading 61%' (not announced twice: the visible one is aria-hidden, the polite one is separate) and 'Keep this tab open' only while it goes", () => {
    const items = [...owner().slice(0, 60), ...owner({ status: "uploading", pct: 20 }).slice(60, 97)];
    const m = dock(items, { keepOpen: true });
    expect(m).toMatch(/· Uploading \d+%/); expect(m).toContain("Keep this tab open"); expect(m).toContain('role="status"'); expect(m).toContain('aria-live="polite"');
    expect(dock(owner(), { keepOpen: false })).not.toContain("Keep this tab open");
  });
  it("failed: a failed tile that can be retried IS a button with the words; the status says '2 didn't upload'; ONE trailing action 'Try again'", () => {
    const items = [...owner().slice(0, 95), item("x", { status: "failed", retry: true }), item("y", { kind: "video", status: "failed", retry: true })];
    const m = dock(items);
    expect(count(m, /class="atile-btn"/g)).toBe(2); expect(m).toContain("did not upload. Press to try again"); expect(m).toContain("· 2 didn&#x27;t upload"); expect(count(m, />Try again</g)).toBe(1);
    expect(m).toContain("!");   // the ring is never colour alone
  });
  it("a failure that cannot be retried is not a button and says why; no Try again action for it", () => {
    const m = dock([item("a", { kind: "video", status: "failed", retry: false, reason: "cx.item.unreadable" })]);
    expect(m).toContain("We couldn&#x27;t read this video."); expect(m).not.toContain("atile-btn"); expect(m).not.toContain(">Try again<");
  });
  it("the cap appears from 90%: '450 of 500', 'Full' at the cap; the add tile goes when full", () => {
    expect(dock(owner(), { cap: 500 })).not.toContain(" of 500");
    expect(dock(owner(), { cap: 100 })).toContain("97 of 100");
    expect(dock(owner(), { cap: 97, canAdd: false })).toContain("97 of 97 · Full"); expect(dock(owner(), { canAdd: false })).not.toContain("atile-add");
  });
  it("Spanish", () => { const m = dock(owner(), { t: es }); expect(m).toContain("75 fotos · 22 videos"); expect(m).toContain("agregados. Ver todo y quitar."); });
  it("a single tile, in the grid, is an option with its selection state (aria-selected only in selection mode)", () => {
    const m = html(<AttachTile grid role="option" item={item("a")} index={3} total={97} t={en} selected selectMode tabIndex={0} />);
    expect(m).toContain('role="option"'); expect(m).toContain('aria-selected="true"'); expect(m).toContain('tabindex="0"'); expect(m).toContain('aria-label="Photo 3 of 97"');
    expect(html(<AttachTile grid role="option" item={item("a")} index={3} total={97} t={en} tabIndex={-1} />)).not.toContain("aria-selected");
  });
});

describe("the grid dialog", () => {
  const grid = (items: AttachItem[], o: { undo?: { n: number } | null; t?: typeof en } = {}) =>
    html(<AttachGrid items={items} cap={500} t={o.t ?? en} onClose={noop} onRemove={noop} onRetry={noop} undo={o.undo ?? null} onUndo={noop} />);
  it("a labelled modal: 'Photos and videos', '97 of 500', Select, the All / Photos / Videos filter with counts, every item reachable as an option", () => {
    const m = grid(owner());
    expect(m).toContain('role="dialog"'); expect(m).toContain('aria-modal="true"'); expect(m).toContain("Photos and videos"); expect(m).toContain("97 of 500"); expect(m).toContain(">Select<");
    expect(m).toContain('role="radiogroup"'); expect(m).toContain("All, 97 items"); expect(m).toContain("Photos, 75 items"); expect(m).toContain("Videos, 22 items");
    expect(m).toContain('role="listbox"'); expect(m).toContain('aria-multiselectable="true"'); expect(count(m, /role="option"/g)).toBe(97);
    expect(count(m, /tabindex="0" data-id/g)).toBe(1);   // one tab stop in the grid (arrows move inside it)
    expect(m).not.toContain("Remove all");
  });
  it("failures: '2 didn't upload · Try again' under the filter", () => {
    const m = grid([...owner(), item("x", { status: "failed", retry: true }), item("y", { status: "failed", retry: true })]);
    expect(m).toContain("2 didn&#x27;t upload"); expect(m).toContain(">Try again<"); expect(grid(owner())).not.toContain("didn&#x27;t upload");
  });
  it("Removed 4 · Undo sits inside the dialog; nothing attached says so", () => {
    expect(grid(owner(), { undo: { n: 4 } })).toContain("Removed 4"); expect(grid(owner(), { undo: { n: 4 } })).toContain(">Undo<");
    expect(grid([])).toContain("Nothing attached.");
  });
  it("Spanish", () => { const m = grid(owner(), { t: es }); expect(m).toContain("Fotos y videos"); expect(m).toContain("97 de 500"); expect(m).toContain(">Seleccionar<"); });
  it("the undo line and the drop layer", () => {
    expect(html(<UndoBar n={4} t={en} onUndo={noop} />)).toContain("Removed 4");
    expect(html(<DropOverlay show={false} t={en} />)).toBe(""); expect(html(<DropOverlay show t={en} />)).toContain("Drop to add"); expect(html(<DropOverlay show t={es} />)).toContain("Suelta para agregar");
  });
});
