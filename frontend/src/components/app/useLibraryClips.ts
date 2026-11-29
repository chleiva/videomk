// React binding for lib/libraryClips.ts: one preparer per composer (made when the clip address from capabilities is known) and a snapshot of every attached My media video's state.
import { useMemo, useRef, useSyncExternalStore } from "react";
import { LibraryClips } from "../../lib/libraryClips";
import type { LibClip, LibraryClipDeps } from "../../lib/libraryClips";

const EMPTY: Record<string, LibClip> = {};

export function useLibraryClips(deps: LibraryClipDeps | null): { preparer: LibraryClips | null; clips: Record<string, LibClip> } {
  const ref = useRef<LibraryClips | null>(null);
  if (deps && !ref.current) ref.current = new LibraryClips(deps);
  const p = ref.current;
  const clips = useSyncExternalStore((fn) => (p ? p.subscribe(fn) : () => {}), () => (p ? p.snapshot() : EMPTY), () => EMPTY);
  return useMemo(() => ({ preparer: p, clips }), [p, clips]);
}
