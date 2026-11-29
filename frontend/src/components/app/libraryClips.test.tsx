// The two questions for a My media video in Create (which seconds, which sound), and the notes under the strip, drawn for each state (static markup).
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { LibraryClipNotes, LibraryClipSheet } from "./LibraryClips";
import type { LibClip } from "../../lib/libraryClips";
import { translate } from "../../lib/i18n";

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const noop = () => {};
const sheet = (o: { duration?: number; hasAudio?: boolean; initial?: { start: number; sound: boolean }; position?: { i: number; n: number } } = {}, t = en) =>
  html(<LibraryClipSheet video={{ id: "v1", thumb_url: "https://t/v1.jpg", duration: o.duration ?? 154, hasAudio: o.hasAudio }} initial={o.initial} used={5} position={o.position} t={t} onConfirm={noop} onCancel={noop} />);

describe("which seconds, which sound", () => {
  it("a long video: a real range from 0 to the last start, its time said aloud, the sound question with No chosen, and one clear button", () => {
    const m = sheet();
    expect(m).toContain("Choose the 5 seconds to use"); expect(m).toContain('type="range"'); expect(m).toContain('max="153"'); expect(m).toContain('min="0"');
    expect(m).toContain('aria-valuetext="from 0:00 to 0:05"'); expect(m).toContain("Start at"); expect(m).toContain("2:34");
    expect(m).toContain("Only 5 seconds of a video are used. Choose which ones.");
    expect(m).toContain("Use this video’s own sound?"); expect(m).toMatch(/name="lib-sound"[^>]*checked=""[^>]*/); expect(m.match(/checked=""/g)).toHaveLength(1);
    expect(m).toContain("No, silent"); expect(m).toContain("Yes, use its sound"); expect(m).not.toContain("turn the words into text");
    expect(m).toContain(">Use these seconds<"); expect(m).toContain(">Cancel<");
  });
  it("coming back to change it shows the earlier choice (start and sound)", () => {
    const m = sheet({ initial: { start: 30.5, sound: true } });
    expect(m).toContain('value="30.5"'); expect(m).toContain('aria-valuetext="from 0:30.5 to 0:35.5"'); expect(m).toContain("turn the words into text");
  });
  it("a video as short as what is used has nothing to choose: no range, it says all of it is used", () => {
    const m = sheet({ duration: 4 });
    expect(m).not.toContain('type="range"'); expect(m).toContain("Your video is 4 seconds long, so all of it is used.");
  });
  it("a video with no sound is not asked about sound; it says so", () => {
    const m = sheet({ hasAudio: false });
    expect(m).not.toContain("lib-sound"); expect(m).toContain("This video has no sound.");
  });
  it("several waiting: 'Video 2 of 3'; Spanish", () => {
    expect(sheet({ position: { i: 2, n: 3 } })).toContain("Video 2 of 3: choose the seconds");
    const m = sheet({}, es);
    expect(m).toContain("Elige los 5 segundos que se usarán"); expect(m).toContain("Usar estos segundos"); expect(m).toContain("Empezar en"); expect(m).toContain("No, en silencio");
  });
});

const clip = (o: Partial<LibClip>): LibClip => ({ status: "preparing", choice: { start: 0, sound: false }, ...o });
const notes = (clips: Record<string, LibClip>, t = en) => html(<LibraryClipNotes videos={[{ id: "a", thumb_url: "" }, { id: "b", thumb_url: "" }]} clips={clips} t={t} onRetry={noop} onRemove={noop} />);

describe("notes under the strip", () => {
  it("nothing to say, nothing drawn; preparing is a calm polite line (one or many); slow says so", () => {
    expect(notes({ a: clip({ status: "ready" }) })).toBe("");
    expect(notes({ a: clip({}) })).toContain("Preparing your clip…");
    const two = notes({ a: clip({}), b: clip({}) }); expect(two).toContain("Preparing 2 clips…"); expect(two).toContain('aria-live="polite"');
    expect(notes({ a: clip({ slow: true }) })).toContain("Still preparing. This clip is taking a little longer.");
  });
  it("a failure says what failed, with Try again only when it can be tried again, and Remove", () => {
    const again = notes({ a: clip({ status: "failed", failure: { kind: "network", retry: true } }) });
    expect(again).toContain("The upload stopped."); expect(again).toContain(">Try again<"); expect(again).toContain(">Remove video<");
    const gone = notes({ b: clip({ status: "failed", failure: { kind: "gone", retry: false } }) });
    expect(gone).toContain("no longer in My media"); expect(gone).not.toContain("Try again");
  });
});
