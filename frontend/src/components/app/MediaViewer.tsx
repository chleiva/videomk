// The viewer: arrows or left/right keys move between items, the full picture (or the signed video) loads on top of the thumbnail, one row of actions (make a video, add to a collection, delete).
// A video the person added (an ORIGINAL, R186) plays through its signed link with the browser's own controls: nothing starts by itself, the sound is on. A browser that cannot play the file (HEVC
// .mov in many desktop browsers) shows the poster with a plain sentence and a Download link instead of a broken player. An older 5-second copy plays muted in a loop as before (poster with a
// play button under reduced motion or data-saver). Under a video: what it shows, second by second (once it was used), its facts (length, size, sound, date, collections) and the note that
// only 5 seconds of it are used in a video.
import { useEffect, useRef, useState } from "react";
import { Sheet, Spinner } from "../ui";
import { AIcon as Icon } from "./icons";
import { Menu } from "./Menu";
import { photoLabel } from "./MediaGrid";
import { formatBytes, getItem, isVideo } from "../../lib/library";
import type { Collection, MediaDetail, Photo } from "../../lib/library";
import { autoplayAllowed, dateWords, durationWords, formatDuration, soundShown } from "../../lib/mediaVideos";
import { useLocale } from "../../lib/useLocale";

export default function MediaViewer({ items, index, onIndex, onClose, onMakeVideo, onDelete, collections = [], onAddToCollection, onNewCollection }: {
  items: Photo[]; index: number; onIndex: (i: number) => void; onClose: () => void; onMakeVideo: (p: Photo) => void; onDelete: (p: Photo) => void;
  collections?: Collection[]; onAddToCollection?: (collectionId: string, p: Photo) => void; onNewCollection?: (p: Photo) => void;
}) {
  const { t, locale } = useLocale();
  const p = items[index];
  const [detail, setDetail] = useState<MediaDetail | null>(null);
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState(false);   // "What happens"
  const [tries, setTries] = useState(0);
  const [cannotPlay, setCannotPlay] = useState(false);   // the browser cannot play this file (the poster and a download take its place)
  const auto = useRef(autoplayAllowed());
  useEffect(() => {
    setDetail(null); setFailed(false); setOpen(false); setCannotPlay(false);
    if (!p) return;
    let alive = true;
    void getItem(p.id).then((r) => { if (!alive) return; if (r) setDetail(r); else setFailed(true); });
    return () => { alive = false; };
  }, [p?.id, tries]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "VIDEO" || tag === "INPUT" || tag === "TEXTAREA") return;   // the player's own arrows seek
      if (e.key === "ArrowLeft" && index > 0) { e.preventDefault(); onIndex(index - 1); }
      if (e.key === "ArrowRight" && index < items.length - 1) { e.preventDefault(); onIndex(index + 1); }
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [index, items.length, onIndex]);
  if (!p) return null;
  const vid = isVideo(p);
  const original = vid && p.original === true;
  const used = p.usedSeconds ?? 5;
  const url = detail?.url ?? null;
  const title = vid ? [t("media.v_video_word"), dateWords(p, locale)].filter(Boolean).join(", ") : photoLabel(p, locale);
  const lines = detail?.lines ?? [];
  const aspect = p.w > 0 && p.h > 0 ? Math.min(2, Math.max(0.5, p.w / p.h)) : 16 / 9;
  const named = p.collections.map((id) => collections.find((c) => c.id === id)?.name).filter(Boolean) as string[];
  return (
    <Sheet title={title} onClose={onClose}>
      <div className="viewer">
        <div className={`viewer-stage ${vid ? "is-video" : ""}`} style={vid ? ({ aspectRatio: String(aspect) } as React.CSSProperties) : undefined}>
          <img src={p.thumb_url} alt="" className="viewer-thumb" />
          {!url && !failed && <span className="viewer-busy" role="status" aria-label={t(vid ? "media.v_viewer_loading" : "gen.loading")}><Spinner /></span>}
          {failed && <span className="viewer-fail" role="alert"><span>{t("media.v_viewer_error")}</span><button type="button" className="btn btn-tonal btn-sm" onClick={() => setTries((n) => n + 1)}>{t("media.v_retry")}</button></span>}
          {url && !vid && <img src={url} alt={photoLabel(p, locale)} className="viewer-full" />}
          {url && vid && !cannotPlay && (original
            ? <video className="viewer-video" src={url} poster={detail?.posterUrl ?? p.thumb_url} controls playsInline preload="metadata" onError={() => setCannotPlay(true)} onLoadedMetadata={(e) => { if (e.currentTarget.videoWidth === 0) setCannotPlay(true); }} aria-label={[t("media.v_video_word"), durationWords(p.duration, t), p.description].filter(Boolean).join(". ")} />
            : <video className="viewer-video" src={url} poster={p.thumb_url} controls loop playsInline muted={!p.sound} autoPlay={auto.current} preload="auto" onError={() => setCannotPlay(true)} aria-label={[t("media.v_video_word"), durationWords(p.duration, t), p.description].filter(Boolean).join(". ")} />)}
          {url && vid && cannotPlay && (
            <span className="viewer-nopl" role="status">
              <img src={detail?.posterUrl ?? p.thumb_url} alt="" className="viewer-nopl-img" />
              <span className="viewer-nopl-box"><span>{t("media.v_cannot_play")}</span><a className="btn btn-primary btn-sm" href={url} target="_blank" rel="noopener" download>{t("media.v_download")}</a></span>
            </span>
          )}
          {index > 0 && <button type="button" className="viewer-nav is-prev icon-btn" aria-label={t("media.previous")} onClick={() => onIndex(index - 1)}><Icon name="left" size={22} /></button>}
          {index < items.length - 1 && <button type="button" className="viewer-nav is-next icon-btn" aria-label={t("media.next")} onClick={() => onIndex(index + 1)}><Icon name="right" size={22} /></button>}
        </div>

        {vid && (
          <div className="vinfo">
            {p.description && <p className="vdesc">{p.description}</p>}
            {lines.length > 0 && (
              <div className="vlines">
                <button type="button" className="vlines-btn" aria-expanded={open} aria-controls="vlines-list" onClick={() => setOpen((v) => !v)}>
                  <span>{t("media.v_viewer_what")}</span><Icon name="chevdown" size={18} className={open ? "is-open" : ""} />
                </button>
                {open && <ol id="vlines-list" className="vlines-list">{lines.map((l, i) => <li key={i}><span className="vlines-s">{formatDuration(i + 1)}</span><span>{l}</span></li>)}</ol>}
              </div>
            )}
            <dl className="vfacts">
              <div><dt>{t("media.v_info_length")}</dt><dd>{durationWords(p.duration, t)}</dd></div>
              <div><dt>{t("media.v_info_size")}</dt><dd>{formatBytes(p.bytes, locale)}</dd></div>
              <div><dt>{original ? t(p.hasAudio ? "media.v_has_sound" : "media.v_no_sound") : p.sound ? t("media.v_sound_kept") : t("media.v_silent")}</dt><dd aria-hidden="true"><Icon name={soundShown(p) ? "volume" : "volumeoff"} size={16} /></dd></div>
              {dateWords(p, locale) && <div><dt>{t("media.v_info_added")}</dt><dd>{dateWords(p, locale)}</dd></div>}
              {named.length > 0 && <div><dt>{t("media.filter_collections")}</dt><dd>{named.join(", ")}</dd></div>}
            </dl>
            {original && (p.duration ?? 0) > used + 0.5 && <p className="hint vused"><Icon name="info" size={16} />{t("media.v_used_note", { n: used })}</p>}
          </div>
        )}

        <div className="viewer-actions">
          <button type="button" className="btn btn-primary btn-sm" onClick={() => onMakeVideo(p)}>{t(vid ? "media.v_use_video" : "media.make_video")}</button>
          {onAddToCollection && (
            <Menu label={t("media.add_to_collection")} triggerClass="btn btn-line btn-sm" trigger={<><Icon name="folderplus" size={16} />{t("media.add_to_collection")}</>} align="start"
              items={[...collections.map((c) => ({ id: c.id, label: `${c.emoji ? c.emoji + " " : ""}${c.name}` })), { id: "__new", label: t("media.new_collection") }]}
              onPick={(id) => { if (id === "__new") onNewCollection?.(p); else onAddToCollection(id, p); }} />
          )}
          {original && url && <a className="btn btn-line btn-sm" href={url} target="_blank" rel="noopener" download><Icon name="download" size={16} />{t("media.v_download")}</a>}
          <button type="button" className="btn btn-line btn-sm" onClick={() => onDelete(p)}><Icon name="trash" size={16} />{t("media.delete")}</button>
        </div>
      </div>
    </Sheet>
  );
}
