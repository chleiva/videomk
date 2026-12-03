// R429 W0 (D2): one picture option in the editor's "Find another picture" grid.
// The old tile was a bare <img alt={a Commons file title}>: a thumbnail that failed to load printed that file name on screen. This tile reserves its 16:9 box (so the grid does not
// jump), shows a quiet skeleton while the picture loads, and, if it cannot be shown, a labelled "Couldn't show this picture" tile that stays selectable (the server fetches its own copy, so
// the choice still works). The picture itself is never given a descriptive alt: the button's name is the credit line, and the credit line is always visible under the picture.
import { useEffect, useRef, useState } from "react";
import { useLocale } from "../lib/useLocale";

export type TileState = "loading" | "loaded" | "error";

export interface TilePicture { provider: string; thumb_url: string; creator: string; license: string }

/** The credit line shown under every tile: who made it and under what terms (Unsplash has its own). */
export const creditLine = (c: Pick<TilePicture, "provider" | "creator" | "license">): string => `${c.creator} · ${c.provider === "unsplash" ? "Unsplash" : c.license}`;

interface ViewProps {
  pic: TilePicture;
  state: TileState;
  active: boolean;
  onPick: () => void;
  onLoad?: () => void;
  onError?: () => void;
  imgRef?: React.Ref<HTMLImageElement>;
  labels: { loading: string; error: string; alt: string };
}

/** Presentation only (state comes from outside), so every state can be drawn and tested without a browser. */
export function PictureTileView({ pic, state, active, onPick, onLoad, onError, imgRef, labels }: ViewProps) {
  const credit = creditLine(pic);
  return (
    <button type="button" onClick={onPick} aria-pressed={active} aria-label={credit} title={credit} data-state={state}
      className={`pic-tile${active ? " is-on" : ""}`}>
      <span className="pic-box" aria-busy={state === "loading"}>
        {state !== "error" && <img ref={imgRef} src={pic.thumb_url} alt={labels.alt} loading="lazy" className="pic-img" data-loaded={state === "loaded"} referrerPolicy="no-referrer" onLoad={onLoad} onError={onError} />}
        {state === "loading" && <span className="pic-skeleton" role="status"><span className="sr-only-vmk">{labels.loading}</span></span>}
        {state === "error" && <span className="pic-missing" role="img" aria-label={labels.error}><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="3" /><circle cx="9" cy="10" r="1.6" /><path d="M21 16l-5-5-8 8" /></svg><span>{labels.error}</span></span>}
      </span>
      <span className="pic-credit">{credit}</span>
    </button>
  );
}

export default function PictureTile({ pic, active, onPick }: { pic: TilePicture; active: boolean; onPick: () => void }) {
  const { t } = useLocale();
  const [state, setState] = useState<TileState>("loading");
  const img = useRef<HTMLImageElement>(null);
  useEffect(() => {   // a cached picture can finish before React hears about it; broken ones are caught by onError
    const el = img.current;
    if (el && el.complete) setState(el.naturalWidth > 0 ? "loaded" : "error");
  }, [pic.thumb_url]);
  return <PictureTileView pic={pic} state={state} active={active} onPick={onPick} imgRef={img} onLoad={() => setState("loaded")} onError={() => setState("error")}
    labels={{ loading: t("scene.pic_loading"), error: t("scene.err_img"), alt: t("scene.candidate_alt") }} />;
}
