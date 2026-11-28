// Videos on their way into My media: a tile for each, at once, with the device's own poster. ONE word for the whole path, "Adding" (cutting, sending and preparing are all Adding; a percent
// shows only while bytes move). The ring completes and the tile settles into the grid with no banner. A tile that did not work shows a small retry mark and its line below.
// Nothing here says the video is being checked: the wording gate test covers every string used.
import { useEffect, useRef, useState } from "react";
import { AIcon as Icon } from "./icons";
import { failureWords } from "../../lib/mediaVideos";
import type { AddFailure, AddTile, AdderSnapshot, VideoAdder } from "../../lib/mediaVideos";
import { useLocale } from "../../lib/useLocale";

type T = (k: string, v?: Record<string, string | number>) => string;
const R = 15, C = 2 * Math.PI * R;

function stateWords(tile: AddTile, t: T): string {
  if (tile.stage === "uploading") return t("media.v_pct", { pct: tile.pct });
  if (tile.stage === "waiting") return t("media.v_waiting");
  if (tile.stage === "failed") return t("media.v_failed_tile");
  return t("media.v_adding");
}

export function PendingGrid({ snap, adder, t }: { snap: AdderSnapshot; adder: VideoAdder | null; t: T }) {
  if (!snap.tiles.length) return null;
  return (
    <div className="mgrid mpending" role="list" aria-label={t("media.v_pending_list")}>
      {snap.tiles.map((tile) => {
        const bad = tile.stage === "failed";
        const moving = tile.stage === "uploading";
        return (
          <div key={tile.key} role="listitem" className={`mtile mpend is-${tile.stage}`} style={{ ["--p" as any]: tile.pct / 100 }}>
            {tile.poster ? <img src={tile.poster} alt="" draggable={false} /> : <span className="mtile-ph" />}
            {!bad && <span className="mpend-veil" aria-hidden="true" />}
            {(tile.stage === "preparing" || tile.stage === "saving") && <span className="mtile-shimmer" aria-hidden="true" />}
            {!bad && (
              <span className="mpend-ring" aria-hidden="true">
                <svg viewBox="0 0 36 36" width="44" height="44"><circle className="mpend-track" cx="18" cy="18" r={R} /><circle className={`mpend-arc ${moving ? "" : tile.stage === "saving" ? "is-full" : "is-spin"}`} cx="18" cy="18" r={R} strokeDasharray={`${C * (moving ? tile.pct / 100 : tile.stage === "saving" ? 1 : 0.28)} ${C}`} /></svg>
                {moving && <b className="mpend-pct">{tile.pct}%</b>}
                {tile.stage === "waiting" && <Icon name="clock" size={18} />}
              </span>
            )}
            {bad && <span className="mpend-bad" aria-hidden="true"><Icon name={tile.failure?.retry ? "retry" : "warning"} size={22} /></span>}
            <span className="sr-only-vmk">{`${t("media.v_video_word")}, ${stateWords(tile, t)}`}</span>
            {bad && tile.failure?.retry && <button type="button" className="mpend-act mpend-retry" aria-label={t("media.v_retry")} onClick={() => adder?.retry(tile.key)} />}
            {(bad || tile.stage === "uploading" || tile.stage === "waiting") && <button type="button" className="mpend-x" aria-label={t(bad ? "media.v_remove_tile" : "media.v_stop_adding")} onClick={() => adder?.remove(tile.key)}><Icon name="close" size={14} /></button>}
          </div>
        );
      })}
    </div>
  );
}

/** The calm lines: how many are on their way (a live region: polite, spoken on change only), then the reason for each that did not work, with Try again and Remove. */
export function PendingNotes({ snap, adder, limits }: { snap: AdderSnapshot; adder: VideoAdder | null; limits: { limit: number; plan?: string } }) {
  const { t } = useLocale();
  const [doneNote, setDoneNote] = useState(0);
  const batch = useRef<number | null>(null);   // `added` when the batch began
  // a finished batch says "Added" for a few seconds, then leaves
  useEffect(() => {
    if (snap.active > 0 && batch.current === null) batch.current = snap.added;
    if (snap.active === 0 && batch.current !== null) { const n = snap.added - batch.current; batch.current = null; if (n > 0) setDoneNote(n); }
  }, [snap.active, snap.added]);
  useEffect(() => { if (!doneNote) return; const id = window.setTimeout(() => setDoneNote(0), 4000); return () => window.clearTimeout(id); }, [doneNote]);
  const adding = snap.tiles.filter((x) => x.stage !== "failed");
  const bad = snap.tiles.filter((x) => x.stage === "failed");
  const line = adding.length ? t("media.v_adding_n", { n: adding.length }) : doneNote ? t("media.v_added_n", { n: doneNote }) : "";
  const words = (f: AddFailure | undefined) => failureWords(f ?? { kind: "error", retry: true }, t as T, { limit: `${limits.limit} MB`, plan: limits.plan, n: 0 });
  return (
    <div className="mpend-notes">
      <p className="hint mpend-line" role="status" aria-live="polite">{line && <>{adding.length > 0 && <span className="spinner" aria-hidden="true" />}{adding.length === 0 && <Icon name="check" size={16} />}<span>{line}</span></>}</p>
      {bad.map((x) => (
        <div key={x.key} className="clip-bad hint-bad mpend-bad-row" role="group" aria-label={x.name || t("media.v_video_word")}>
          <Icon name="warning" size={18} className="clip-bad-ic" />
          <p className="clip-bad-t">{words(x.failure)}</p>
          <span className="clip-bad-actions">
            {x.failure?.retry && <button type="button" className="btn btn-tonal btn-sm" onClick={() => adder?.retry(x.key)}>{t("media.v_retry")}</button>}
            <button type="button" className="btn btn-line btn-sm" onClick={() => adder?.remove(x.key)}>{t("media.v_remove_tile")}</button>
          </span>
        </div>
      ))}
    </div>
  );
}
