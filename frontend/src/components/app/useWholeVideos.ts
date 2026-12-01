// React binding for the whole videos of Create (R315, lib/wholeRules.ts): ONE queue per composer (a RawAdder that asks for `transient` slots and keeps its ready videos), the list the strip
// renders, and the two things only a page can do: carry on by itself when the connection comes back, and delete the server's copy of a video the person took out again.
import { useEffect, useMemo, useRef, useSyncExternalStore } from "react";
import { RawAdder } from "../../lib/rawVideos";
import type { KeptTile, Probed, RawDeps } from "../../lib/rawVideos";
import type { WholeCaps } from "../../lib/wholeRules";

export interface WholeVideos {
  list: KeptTile[];
  /** Hands the untouched file to the queue (it starts at once); returns its key there. `probe`: what the page already read of it. */
  add(file: File, probe: Probed): string;
  retry(key: string): void;
  retryAll(): void;
  /** Takes it out: the upload stops, and a copy the server already holds for this draft is deleted (never a video that was in My media before). */
  remove(key: string): void;
}
const EMPTY: KeptTile[] = [];

/** `makeDeps`: the network (lib/rawVideoDeps.ts `wholeVideoDeps`), given the looks the page already took. `drop`: deletes library items (lib/library.ts `deletePhotos`). Both injected for the tests. */
export function useWholeVideos(caps: WholeCaps | undefined, makeDeps: (known: { get(file: File): Probed | undefined }) => RawDeps, drop: (ids: string[]) => Promise<unknown>): WholeVideos {
  const known = useRef(new WeakMap<File, Probed>());
  const ref = useRef<RawAdder | null>(null);
  if (!ref.current) ref.current = new RawAdder(makeDeps(known.current), undefined, { transient: true, keep: true });
  const q = ref.current;
  useEffect(() => { if (caps) q.setLimits({ maxBytes: caps.maxBytes, maxSeconds: caps.maxSeconds }); }, [q, caps?.maxBytes, caps?.maxSeconds]); // eslint-disable-line react-hooks/exhaustive-deps
  const list = useSyncExternalStore((fn) => q.subscribe(fn), () => q.list(), () => EMPTY);
  // a lost connection: the parts that arrived stay; when the browser is online again every video that can be tried again carries on from its next missing part
  useEffect(() => { const up = () => q.retryAll(); window.addEventListener("online", up); return () => window.removeEventListener("online", up); }, [q]);
  return useMemo(() => ({
    list,
    add(file, probe) { known.current.set(file, probe); return q.add([file])[0]; },
    retry: (key) => q.retry(key),
    retryAll: () => q.retryAll(),
    remove(key) { const mine = q.remove(key); if (mine) void drop([mine.libraryId]).catch(() => {}); },
  }), [q, list, drop]);
}
