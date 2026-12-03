// The library picker must always show its footer (count + Add). The sheet is a fixed layer at the bottom of the LAYOUT viewport, and an on-screen keyboard shrinks only the VISUAL one (iOS Safari, Chrome on
// Android with the default "resizes-visual"): the footer would sit under the keyboard. This follows window.visualViewport: the layer is pinned to it, the sheet is capped to 92% of it, and `short` says
// the window is too low to keep the search and filters pinned (the picker then lets them scroll with the grid; header and footer stay).
import { useEffect, useRef, useState } from "react";

export const SHORT_PX = 576;   // below this height (36rem: a landscape phone, or a phone with its keyboard up) the controls scroll with the grid

type VV = { height: number; offsetTop: number } | null | undefined;

/** The numbers a viewport gives: height and top offset of what the person can actually see, whether it is lower than the layout viewport (a keyboard), and whether it counts as short. */
export function fitFor(vv: VV, innerHeight: number): { height: number; top: number; short: boolean; shrunk: boolean } {
  const height = vv?.height || innerHeight;
  const top = vv?.offsetTop || 0;
  return { height, top, short: height < SHORT_PX, shrunk: !!vv && Math.abs(innerHeight - vv.height - top) > 1 };
}

const PROPS = ["top", "height", "bottom"] as const;
const clear = (root: HTMLElement | null) => { if (!root) return; PROPS.forEach((p) => root.style.removeProperty(p)); root.style.removeProperty("--vvh"); };

export function usePickerFit() {
  const ref = useRef<HTMLDivElement>(null);
  const [short, setShort] = useState(() => (typeof window === "undefined" ? false : fitFor(window.visualViewport, window.innerHeight).short));
  useEffect(() => {
    const root = ref.current?.closest<HTMLElement>(".sheet-root") ?? null;
    const vv = window.visualViewport;
    const apply = () => {
      const f = fitFor(vv, window.innerHeight);
      setShort(f.short);
      if (!root) return;
      if (f.shrunk) { root.style.top = `${f.top}px`; root.style.height = `${f.height}px`; root.style.bottom = "auto"; root.style.setProperty("--vvh", `${f.height}px`); }
      else clear(root);
    };
    apply();
    vv?.addEventListener("resize", apply); vv?.addEventListener("scroll", apply); window.addEventListener("resize", apply);
    return () => { vv?.removeEventListener("resize", apply); vv?.removeEventListener("scroll", apply); window.removeEventListener("resize", apply); clear(root); };
  }, []);
  return { ref, short };
}
