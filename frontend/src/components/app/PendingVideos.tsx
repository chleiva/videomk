// Videos on their way into My media (R186): a tile for each file, at once, with the device's own poster when it has one. A ring with the percent while bytes move, a quiet "waiting its turn"
// for the files in the queue, a soft sweep while the server finishes, then the tile settles into the grid with no banner. A file that did not work shows a retry mark on its tile and its OWN
// line below (its name and what failed, in plain words) with Try again and Remove: one failure never stops the others. One summary line for the whole group ("Adding 25 videos, 7 done").
// Nothing here says the video is being checked: the wording gate test covers every string used.
import "../../styles/clips.css";
import { useEffect, useRef, useState } from "react";
import { AIcon as Icon } from "./icons";
import { rawFailureWords } from "../../lib/rawVideos";
import type { RawAdder, RawSnapshot, RawTile } from "../../lib/rawVideos";
import { useLocale } from "../../lib/useLocale";

type T = (k: string, v?: Record<string, string | number>) => string;
const R = 15, C = 2 * Math.PI * R;

function stateWords(tile: RawTile, t: T): string {
  if (tile.stage === "uploading") return t("media.v_pct", { pct: tile.pct });
  if (tile.stage === "waiting") return t("media.v_waiting");
  if (tile.stage === "failed") return t("media.v_failed_tile");
  return t("media.v_adding");
}

export function PendingGrid({ snap, adder, t }: { snap: RawSnapshot; adder: RawAdder | null; t: T }) {
  if (!snap.tiles.length) return null;
  return (
    <div className="mgrid mpending" role="list" aria-label={t("media.v_pending_list")}>
      {snap.tiles.map((tile) => {
        const bad = tile.stage === "failed";
        const moving = tile.stage === "uploading";
        const retry = bad && tile.failure?.retry;
        return (
          <div key={tile.key} role="listitem" className={`mtile mpend is-${tile.stage}`} style={{ ["--p" as any]: tile.pct / 100 }}>
            {tile.poster ? <img src={tile.poster} alt="" draggable={false} /> : <span className="mtile-ph" />}
            {!bad && <span className="mpend-veil" aria-hidden="true" />}
            {(tile.stage === "processing" || tile.stage === "saving") && <span className="mtile-shimmer" aria-hidden="true" />}
            {!bad && (
              <span className="mpend-ring" aria-hidden="true">
                <svg viewBox="0 0 36 36" width="44" height="44"><circle className="mpend-track" cx="18" cy="18" r={R} /><circle className={`mpend-arc ${moving ? "" : tile.stage === "saving" ? "is-full" : "is-spin"}`} cx="18" cy="18" r={R} strokeDasharray={`${C * (moving ? tile.pct / 100 : tile.stage === "saving" ? 1 : 0.28)} ${C}`} /></svg>
                {moving && <b className="mpend-pct">{tile.pct}%</b>}
                {tile.stage === "waiting" && <Icon name="clock" size={18} />}
              </span>
            )}
            {bad && <span className="mpend-bad" aria-hidden="true"><Icon name={retry ? "retry" : "warning"} size={22} /></span>}
            <span className="sr-only-vmk">{`${t("media.v_video_word")}, ${tile.name}, ${stateWords(tile, t)}`}</span>
            {retry && <button type="button" className="mpend-act mpend-retry" aria-label={`${t("media.v_retry")}: ${tile.name}`} onClick={() => adder?.retry(tile.key)} />}
            {(bad || tile.stage === "uploading" || tile.stage === "waiting") && <button type="button" className="mpend-x" aria-label={`${t(bad ? "media.v_remove_tile" : "media.v_stop_adding")}: ${tile.name}`} onClick={() => adder?.remove(tile.key)}><Icon name="close" size={14} /></button>}
          </div>
        );
      })}
    </div>
  );
}

/** What a finished group says: "25 videos added", "23 videos added, 2 already in My media", "Already in My media". */
export function finishedLine(snap: Pick<RawSnapshot, "added" | "already">, t: T): string {
  const fresh = snap.added - snap.already;
  if (snap.added <= 0) return "";
  if (fresh <= 0) return t("media.v_already_n", { n: snap.already });
  return snap.already > 0 ? t("media.v_added_some", { n: fresh, already: snap.already }) : t("media.v_added_n", { n: fresh });
}
/** The summary of the group, in words: "Adding 25 videos, 7 done" while it runs, then what was added. */
export function summaryLine(snap: Pick<RawSnapshot, "active" | "added" | "already">, t: T): string {
  if (snap.active > 0) {
    const total = snap.active + snap.added;
    return snap.added > 0 ? t("media.v_adding_progress", { n: total, done: snap.added }) : t("media.v_adding_n", { n: total });
  }
  return finishedLine(snap, t);
}

/** The calm lines: how many are on their way (the visible line is quiet; a separate polite region speaks at the start, at every 5th video and at the end), then ONE line per file that did not work. */
export function PendingNotes({ snap, adder, limits }: { snap: RawSnapshot; adder: RawAdder | null; limits: { maxBytes: number; maxMinutes: number; plan?: string } }) {
  const { t } = useLocale();
  const [doneNote, setDoneNote] = useState("");
  const batch = useRef<{ added: number; already: number } | null>(null);   // the counts when the group began
  // a finished group says what was added for a few seconds, then leaves
  useEffect(() => {
    if (snap.active > 0 && batch.current === null) batch.current = { added: snap.added, already: snap.already };
    if (snap.active === 0 && batch.current !== null) {
      const from = batch.current; batch.current = null;
      const line = finishedLine({ added: snap.added - from.added, already: snap.already - from.already }, t as T);
      if (line) setDoneNote(line);
    }
  }, [snap.active, snap.added, snap.already]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!doneNote) return; const id = window.setTimeout(() => setDoneNote(""), 5000); return () => window.clearTimeout(id); }, [doneNote]);
  const bad = snap.tiles.filter((x) => x.stage === "failed");
  const line = snap.active > 0 ? summaryLine(snap, t as T) : doneNote;
  const retryable = bad.filter((x) => x.failure?.retry).length;
  // the spoken line: the start, every 5th video, the end; never a tick per video
  const spoken = snap.active > 0 ? (Math.floor(snap.added / 5) === 0 ? t("media.v_adding_n", { n: snap.active + snap.added }) : summaryLine(snap, t as T)) : doneNote;
  const words = (x: RawTile) => rawFailureWords(x.failure ?? { kind: "error", retry: true }, t as T, { maxBytes: limits.maxBytes, maxMinutes: limits.maxMinutes, plan: limits.plan, n: 0 });
  return (
    <div className="mpend-notes">
      <p className="hint mpend-line">{line && <>{snap.active > 0 && <span className="spinner" aria-hidden="true" />}{snap.active === 0 && <Icon name="check" size={16} />}<span>{line}</span></>}</p>
      <p className="sr-only-vmk" role="status" aria-live="polite">{spoken}</p>
      {bad.length > 1 && <p className="hint mpend-count">{t("media.v_failed_n", { n: bad.length })}{retryable > 1 && <> <button type="button" className="btn btn-tonal btn-sm" onClick={() => adder?.retryAll()}>{t("media.v_retry_all")}</button></>}</p>}
      {bad.map((x) => (
        <div key={x.key} className="clip-bad hint-bad mpend-bad-row" role="group" aria-label={x.name || t("media.v_video_word")}>
          <Icon name="warning" size={18} className="clip-bad-ic" />
          <p className="clip-bad-t"><span className="mpend-name">{x.name || t("media.v_video_word")}</span>{" "}<span className="mpend-why">{words(x)}</span></p>
          <span className="clip-bad-actions">
            {x.failure?.retry && <button type="button" className="btn btn-tonal btn-sm" onClick={() => adder?.retry(x.key)}>{t("media.v_retry")}</button>}
            <button type="button" className="btn btn-line btn-sm" onClick={() => adder?.remove(x.key)}>{t("media.v_remove_tile")}</button>
          </span>
        </div>
      ))}
    </div>
  );
}
