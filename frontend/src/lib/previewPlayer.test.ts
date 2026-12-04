// R476 / R477: the one audio element of the previews: one sample at a time, loading, playing, the end, a file that cannot be played, and the files kept in memory.
import { afterEach, describe, expect, it, vi } from "vitest";
import { isWarm, resetPreviews, snapshot, statusOf, stop, subscribe, toggle, warm } from "./previewPlayer";

class FakeAudio {
  src = ""; preload = ""; paused = true; onplaying: (() => void) | null = null; onended: (() => void) | null = null; onerror: (() => void) | null = null; onpause: (() => void) | null = null;
  fail = false;
  play() { this.paused = false; return this.fail ? Promise.reject(new Error("no")) : Promise.resolve(); }
  pause() { this.paused = true; }
}
const made: FakeAudio[] = [];
const make = (fail = false) => () => { const a = new FakeAudio(); a.fail = fail; made.push(a); return a as unknown as HTMLAudioElement; };
afterEach(() => { resetPreviews(); made.length = 0; });

describe("preview player", () => {
  it("loads, plays and ends; the row of that file is the only one that is busy", () => {
    const seen: string[] = []; const off = subscribe(() => seen.push(snapshot().status));
    toggle("/previews/voice/en/Ruth.mp3", { make: make() });
    expect(snapshot()).toEqual({ src: "/previews/voice/en/Ruth.mp3", status: "loading" });
    made[0].onplaying!();
    expect(statusOf(snapshot(), "/previews/voice/en/Ruth.mp3")).toBe("playing"); expect(statusOf(snapshot(), "/previews/voice/en/Amy.mp3")).toBe("idle"); expect(statusOf(snapshot(), undefined)).toBe("idle");
    made[0].onended!();
    expect(snapshot().status).toBe("idle"); expect(seen).toEqual(["loading", "playing", "idle"]); off();
  });
  it("the same button again stops it", () => {
    toggle("a.mp3", { make: make() }); made[0].onplaying!();
    toggle("a.mp3", { make: make() });
    expect(snapshot().status).toBe("idle"); expect(made[0].paused).toBe(true); expect(made).toHaveLength(1);
  });
  it("another sample stops the first: never two at once, and a late event of the first changes nothing", () => {
    toggle("a.mp3", { make: make() }); const first = made[0]; const late = first.onended;
    toggle("b.mp3", { make: make() });
    expect(first.paused).toBe(true); expect(first.onplaying).toBeNull(); expect(snapshot()).toEqual({ src: "b.mp3", status: "loading" });
    late?.(); expect(snapshot().src).toBe("b.mp3");
  });
  it("a file that cannot be played ends in an error for that row, and the next try starts clean", async () => {
    toggle("gone.mp3", { make: make(true) });
    await Promise.resolve(); await Promise.resolve();
    expect(snapshot()).toEqual({ src: "gone.mp3", status: "error" });
    toggle("gone.mp3", { make: make() }); expect(snapshot().status).toBe("loading");
    made[1].onerror!(); expect(snapshot().status).toBe("error");
    stop(); expect(snapshot().status).toBe("idle");
  });
  it("a browser without audio is an error on the row, never an exception", () => {
    expect(() => toggle("a.mp3", { make: () => { throw new Error("no audio"); } })).not.toThrow();
    expect(snapshot()).toEqual({ src: "a.mp3", status: "error" });
  });
});

describe("previews kept in memory once a list was opened", () => {
  it("fetches each file once and then plays it from memory (no network needed)", async () => {
    const create = vi.spyOn(URL, "createObjectURL").mockImplementation(() => "blob:mem-1");
    const get = vi.fn(async () => ({ ok: true, blob: async () => ({ size: 30000 }) })) as unknown as typeof fetch;
    warm(["a.mp3", undefined, "a.mp3"], { fetch: get, saveData: false });
    await new Promise((r) => setTimeout(r, 0));
    expect(get).toHaveBeenCalledTimes(1); expect(isWarm("a.mp3")).toBe(true);
    warm(["a.mp3"], { fetch: get, saveData: false }); expect(get).toHaveBeenCalledTimes(1);
    toggle("a.mp3", { make: make() }); expect(made[0].src).toBe("blob:mem-1");
    create.mockRestore();
  });
  it("offline, a missing file, or 'save data': nothing is kept and nothing is shown", async () => {
    const down = vi.fn(async () => { throw new Error("offline"); }) as unknown as typeof fetch;
    warm(["a.mp3"], { fetch: down, saveData: false });
    const missing = vi.fn(async () => ({ ok: false, blob: async () => ({ size: 0 }) })) as unknown as typeof fetch;
    warm(["b.mp3"], { fetch: missing, saveData: false });
    const saver = vi.fn() as unknown as typeof fetch;
    warm(["c.mp3"], { fetch: saver, saveData: true });
    await new Promise((r) => setTimeout(r, 0));
    expect(isWarm("a.mp3")).toBe(false); expect(isWarm("b.mp3")).toBe(false); expect(saver).not.toHaveBeenCalled(); expect(snapshot().status).toBe("idle");
    toggle("a.mp3", { make: make() }); expect(made[0].src).toBe("a.mp3");   // asked from the network when the person taps play
  });
});
