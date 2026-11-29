// React binding for lib/rawVideos.ts: ONE adder per page, a snapshot the tiles render, and a warning before the page closes while files are still going up.
import { useEffect, useMemo, useRef, useSyncExternalStore } from "react";
import { RawAdder } from "../../lib/rawVideos";
import type { RawLimits, RawSnapshot } from "../../lib/rawVideos";
import { rawVideoDeps } from "../../lib/rawVideoDeps";
import type { Photo } from "../../lib/library";

const EMPTY: RawSnapshot = { tiles: [], active: 0, failed: 0, added: 0, already: 0 };

export function useRawAdder(onReady: (items: Photo[]) => Promise<void> | void, limits: RawLimits): { adder: RawAdder; snap: RawSnapshot } {
  const ref = useRef<RawAdder | null>(null);
  const live = useRef(onReady); live.current = onReady;
  if (!ref.current) ref.current = new RawAdder(rawVideoDeps((items) => live.current(items)), limits);
  const adder = ref.current;
  useEffect(() => { adder.setLimits(limits); }, [adder, limits.maxBytes, limits.maxSeconds]); // eslint-disable-line react-hooks/exhaustive-deps
  const snap = useSyncExternalStore((fn) => adder.subscribe(fn), () => adder.snapshot(), () => EMPTY);
  const sending = snap.active > 0;
  useEffect(() => {
    if (!sending) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [sending]);
  return useMemo(() => ({ adder, snap }), [adder, snap]);
}
