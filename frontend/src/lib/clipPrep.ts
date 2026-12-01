// A video attached on this computer, from the file to the upload (R250): it is read (length, sound, a poster), cut on this device when the file is bigger or longer than the API takes (the first
// `used_seconds`, any length), and handed to the ClipUploader, which sends it at once. No question is asked at any step (spec 3.6: "Of course they want to upload it"). The browser's media work and
// the uploader are injected, so the whole thing is tested without a browser (clipPrep.test.ts).
import { contentTypeOf, prepPlan } from "./videoClips";
import type { ClipInput, VideoUploadCaps } from "./videoClips";
import type { Probe, TrimResult } from "./localVideo";

export type PrepReason = "type" | "empty" | "too_big" | "cut";
/** A video that is not with the uploader yet: being read or cut, or one that could not be made ready (with the reason). */
export interface PrepItem { key: string; name: string; state: "preparing" | "failed"; pct: number; poster?: string; duration?: number; reason?: PrepReason }

export interface PrepDeps {
  probe(file: File): Promise<Probe>;
  trim(file: File, o: { seconds: number; withAudio: boolean; maxBytes: number; onProgress: (pct: number) => void; signal: AbortSignal }): Promise<TrimResult>;
  canTrim(): boolean;
  /** The server's numbers right now (used seconds, allowance, formats). */
  caps(): VideoUploadCaps;
  /** The switch "Use the sound of my videos" now. */
  sound(): boolean;
  /** Hands a ready file to the uploader, which starts sending it; returns the uploader's key for it. */
  hand(input: ClipInput): string;
  /** R315: where the server takes whole files. `wants`: this video goes up WHOLE (longer than the light threshold, or the clip path has no room left); `hand` gives the untouched file to the
   *  whole-video queue and returns its key there. Absent: every video keeps the clip path. */
  whole?: { wants(file: File, probe: Probe): boolean; hand(file: File, probe: Probe): string };
}

interface Entry { item: PrepItem; file: File; ctl: AbortController; run: number; clipKey?: string; wholeKey?: string }

export class ClipPrep {
  private entries: Entry[] = [];
  private listeners = new Set<() => void>();
  private seq = 0;
  private cached: { items: PrepItem[] } | null = null;
  private trimChain: Promise<void> = Promise.resolve();   // a cut plays the video in real time: one at a time
  constructor(private deps: PrepDeps) {}

  subscribe(fn: () => void): () => void { this.listeners.add(fn); return () => this.listeners.delete(fn); }
  private emit() { this.cached = null; for (const l of this.listeners) l(); }
  snapshot(): { items: PrepItem[] } { return this.cached ?? (this.cached = { items: this.entries.filter((e) => !e.clipKey && !e.wholeKey).map((e) => ({ ...e.item })) }); }
  /** The uploader's key for a video that was handed over, or undefined while it is still here. */
  clipKeyOf(key: string): string | undefined { return this.entries.find((e) => e.item.key === key)?.clipKey; }
  /** R315: the whole-video queue's key for a video that went up whole, or undefined. */
  wholeKeyOf(key: string): string | undefined { return this.entries.find((e) => e.item.key === key)?.wholeKey; }
  /** Every key this preparer ever gave and still knows (handed over or not), in the order added. */
  keys(): string[] { return this.entries.map((e) => e.item.key); }

  /** The files, in the order given. Returns their keys at once, so the strip can show them in place before anything is read. */
  add(files: File[]): string[] {
    return files.map((file) => {
      const key = `v${++this.seq}`;
      const e: Entry = { item: { key, name: file.name, state: "preparing", pct: 0 }, file, ctl: new AbortController(), run: 0 };
      this.entries.push(e);
      void this.start(e);
      return key;
    }).map((k) => { this.emit(); return k; });
  }
  retry(key: string): void {
    const e = this.entries.find((x) => x.item.key === key);
    if (!e || e.clipKey || e.wholeKey || e.item.state !== "failed" || e.item.reason !== "cut") return;
    e.ctl = new AbortController();
    e.item = { key, name: e.item.name, state: "preparing", pct: 0, poster: e.item.poster, duration: e.item.duration };
    this.emit();
    void this.start(e);
  }
  /** Takes it out. What was handed to the uploader is removed there by the caller (`clipKeyOf`). */
  remove(key: string): void {
    const e = this.entries.find((x) => x.item.key === key);
    if (!e) return;
    e.ctl.abort(); e.run++;
    this.entries = this.entries.filter((x) => x !== e);
    this.emit();
  }

  private live(e: Entry, run: number) { return e.run === run && !e.ctl.signal.aborted; }
  private patch(e: Entry, run: number, p: Partial<PrepItem>): boolean { if (!this.live(e, run)) return false; Object.assign(e.item, p); this.emit(); return true; }

  private async start(e: Entry): Promise<void> {
    const run = ++e.run, d = this.deps, f = e.file;
    try {
      const probe = await d.probe(f);
      if (!this.live(e, run)) { if (probe.poster) URL.revokeObjectURL(probe.poster); return; }
      const caps = d.caps();
      this.patch(e, run, { poster: probe.poster ?? undefined, duration: probe.duration ?? undefined });
      // R315: a video longer than the light threshold is not cut and not shortened: the file goes up as it is, in parts, and the server understands it whole
      if (d.whole?.wants(f, probe)) { e.wholeKey = d.whole.hand(f, probe); this.emit(); return; }
      const plan = prepPlan({ size: f.size, type: f.type, name: f.name, duration: probe.duration }, caps, d.canTrim());
      if (plan.do === "block") { this.patch(e, run, { state: "failed", reason: plan.why }); return; }
      const useAudio = probe.hasAudio === false ? false : d.sound();
      const base = { name: f.name, useAudio, poster: probe.poster ?? undefined, aspect: probe.aspect ?? undefined, duration: probe.duration, hasAudio: probe.hasAudio };
      if (plan.do === "upload") { this.handOver(e, run, { ...base, blob: f, contentType: contentTypeOf(f, caps.formats) ?? "video/mp4", trimmedLocally: false }); return; }
      // a cut: one at a time, the first `used_seconds` (the server's number), sound as the switch says
      const turn = this.trimChain.then(async () => {
        if (!this.live(e, run)) return;
        const r = await d.trim(f, { seconds: caps.usedSeconds, withAudio: useAudio, maxBytes: caps.maxBytes, onProgress: (pct) => { this.patch(e, run, { pct }); }, signal: e.ctl.signal });
        if (!this.live(e, run)) return;
        if (r.ok) this.handOver(e, run, { ...base, blob: r.blob, contentType: r.contentType, trimmedLocally: true });
        else if (r.reason === "cancelled") this.patch(e, run, { state: "failed", reason: "cut" });
        else this.patch(e, run, { state: "failed", reason: r.reason === "still_big" ? "too_big" : "cut" });
      });
      this.trimChain = turn.catch(() => {});
      await turn;
    } catch {
      this.patch(e, run, { state: "failed", reason: "cut" });
    }
  }
  private handOver(e: Entry, run: number, input: ClipInput): void {
    if (!this.live(e, run)) return;
    e.clipKey = this.deps.hand(input);
    this.emit();
  }
}
