// React binding for lib/mediaVideos.ts: one uploader and one adder per page (made when the clip address from capabilities is known), a snapshot the tiles render, and a warning
// before the page closes while bytes are still going up.
import { useEffect, useMemo, useRef, useSyncExternalStore } from "react";
import { ClipUploader } from "../../lib/videoClips";
import type { ClipDeps } from "../../lib/videoClips";
import { VideoAdder } from "../../lib/mediaVideos";
import type { AdderDeps, AdderSnapshot } from "../../lib/mediaVideos";

const EMPTY: AdderSnapshot = { tiles: [], active: 0, added: 0, failed: 0 };

export function useVideoAdder(clipDeps: ClipDeps | null, deps: AdderDeps): { uploader: ClipUploader | null; adder: VideoAdder | null; snap: AdderSnapshot } {
  const ref = useRef<{ uploader: ClipUploader; adder: VideoAdder } | null>(null);
  const live = useRef(deps); live.current = deps;
  if (clipDeps && !ref.current) {
    const uploader = new ClipUploader(clipDeps);
    ref.current = { uploader, adder: new VideoAdder(uploader, { keep: (id) => live.current.keep(id), onKept: (r) => live.current.onKept(r) }) };
  }
  const a = ref.current?.adder ?? null;
  const snap = useSyncExternalStore((fn) => (a ? a.subscribe(fn) : () => {}), () => (a ? a.snapshot() : EMPTY), () => EMPTY);
  const sending = snap.tiles.some((i) => i.stage === "waiting" || i.stage === "uploading" || i.stage === "preparing");
  useEffect(() => {
    if (!sending) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [sending]);
  return useMemo(() => ({ uploader: ref.current?.uploader ?? null, adder: a, snap }), [a, snap]);
}
