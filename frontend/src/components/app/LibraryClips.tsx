// A video from My media attached in Create (docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 6 and 11). The library holds the whole file; a video uses only a few seconds of it, so the two questions
// are asked HERE, once per video: which seconds (a scrubber over the video, default from the start) and whether to use its sound (default no). The sheet is a dialog: focus goes in, Escape
// and Cancel close it, the scrubber is a real range input (arrows, Page Up/Down, Home/End) with its time said aloud. A browser that cannot play the file still lets the person choose the moment.
// Under the strip, LibraryClipNotes says what is happening in plain words (Preparing, still preparing, what failed) with Try again and Remove. Nothing here says check, scan or review.
import "../../styles/clips.css";
import { useEffect, useMemo, useRef, useState } from "react";
import { Sheet, Spinner } from "../ui";
import { AIcon as Icon } from "./icons";
import { clampStart, clockWords, DEFAULT_CHOICE, libFailureWords, maxStart, spanWords } from "../../lib/libraryClips";
import type { LibChoice, LibClip } from "../../lib/libraryClips";
import { getItem } from "../../lib/library";
import type { MediaDetail } from "../../lib/library";

type T = (k: string, v?: Record<string, string | number>) => string;
export interface LibVideoRef { id: string; thumb_url: string; duration?: number; hasAudio?: boolean }

export function LibraryClipSheet({ video, initial, used, position, t, onConfirm, onCancel }: {
  video: LibVideoRef; initial?: LibChoice; used: number; /** "2 of 3" when several videos are waiting for their questions */ position?: { i: number; n: number };
  t: T; onConfirm: (c: LibChoice) => void; onCancel: () => void;
}) {
  const duration = video.duration && video.duration > 0 ? video.duration : undefined;
  const top = maxStart(duration);
  const whole = !duration || duration <= used + 0.5;   // the video is about as short as what is used: all of it is used, there is nothing to choose
  const [start, setStart] = useState(() => clampStart(initial?.start ?? DEFAULT_CHOICE.start, duration));
  const [sound, setSound] = useState(initial?.sound ?? DEFAULT_CHOICE.sound);
  const [detail, setDetail] = useState<MediaDetail | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "none">("loading");   // the preview: loading, playable, or not available here
  const [playing, setPlaying] = useState(false);
  const vid = useRef<HTMLVideoElement>(null);
  const noSound = video.hasAudio === false;
  const step = duration && duration > 90 ? 1 : 0.1;

  useEffect(() => {
    let alive = true;
    void getItem(video.id).then((d) => { if (!alive) return; setDetail(d); setState(d ? "ready" : "none"); });
    return () => { alive = false; };
  }, [video.id]);

  const seek = (s: number) => { const v = vid.current; if (v && v.readyState >= 1) { try { v.currentTime = s; } catch { /* not seekable yet */ } } };
  const move = (raw: number) => { const s = clampStart(raw, duration); setStart(s); vid.current?.pause(); setPlaying(false); seek(s); };
  const toggle = () => {
    const v = vid.current; if (!v) return;
    if (playing) { v.pause(); setPlaying(false); return; }
    try { v.currentTime = start; } catch { /* not seekable yet */ }
    void v.play().then(() => setPlaying(true)).catch(() => setState("none"));
  };
  const onTime = () => { const v = vid.current; if (v && playing && v.currentTime >= start + used) { v.pause(); try { v.currentTime = start; } catch { /* */ } setPlaying(false); } };

  const span = useMemo(() => spanWords({ start: whole ? 0 : start, sound }, used, duration), [start, sound, used, duration, whole]);
  const aspect = 16 / 9;
  const title = position && position.n > 1 ? t("create.lib_title_n", { i: position.i, n: position.n }) : t("create.lib_title", { n: used });
  return (
    <Sheet title={title} onClose={onCancel}>
      <div className="clip-sheet lib-sheet">
        <div className="lib-stage" style={{ aspectRatio: String(aspect) }}>
          <img src={detail?.posterUrl ?? video.thumb_url} alt="" className="lib-poster" />
          {state === "loading" && <span className="lib-busy" role="status" aria-label={t("create.lib_loading")}><Spinner /></span>}
          {detail && state !== "none" && (
            <video ref={vid} className="lib-video" src={detail.url} poster={detail.posterUrl ?? video.thumb_url} muted={!sound} playsInline preload="metadata" aria-label={t("create.lib_preview_a11y")}
              onLoadedMetadata={(e) => { if (e.currentTarget.videoWidth === 0) setState("none"); else seek(start); }} onError={() => setState("none")} onTimeUpdate={onTime} onEnded={() => setPlaying(false)} />
          )}
          {state === "ready" && <button type="button" className="lib-play" aria-pressed={playing} aria-label={t(playing ? "create.lib_pause" : "create.lib_play", { n: used })} onClick={toggle}><Icon name={playing ? "stop" : "play"} size={playing ? 16 : 20} /></button>}
        </div>
        {state === "none" && <p className="hint" role="status">{t("create.lib_no_preview")}</p>}

        <p className="notice notice-info clip-first5"><Icon name="info" size={20} /><span>{whole ? t("create.lib_whole", { n: Math.max(1, Math.round(duration ?? used)) }) : t("create.lib_first5", { n: used })}<span className="clip-use-line">{t("create.clip_use_line")}</span></span></p>

        {!whole && (
          <div className="lib-scrub">
            <label className="clip-q-t" htmlFor="lib-start">{t("create.lib_start_label")}</label>
            <output className="lib-time" htmlFor="lib-start" aria-live="off"><b>{span.from}</b><span aria-hidden="true"> – </span><span className="sr-only-vmk"> {t("create.lib_to")} </span><b>{span.to}</b><span className="lib-of"> / {clockWords(duration as number)}</span></output>
            <input id="lib-start" data-autofocus className="lib-range" type="range" min={0} max={top} step={step} value={start}
              aria-valuetext={t("create.lib_range_text", { from: span.from, to: span.to })} onChange={(e) => move(Number(e.target.value))} />
            <span className="lib-ends" aria-hidden="true"><span>0:00</span><span>{clockWords(duration as number)}</span></span>
          </div>
        )}

        {noSound ? <p className="hint lib-nosound"><Icon name="volumeoff" size={16} />{t("create.lib_no_sound")}</p> : (
          <fieldset className="clip-q">
            <legend className="clip-q-t">{t("create.clip_sound_q")}</legend>
            <div className="clip-choices" role="radiogroup" aria-label={t("create.clip_sound_q")}>
              {([[true, "create.clip_sound_yes", "volume"], [false, "create.clip_sound_no", "volumeoff"]] as const).map(([v, k, ic]) => (
                <label key={String(v)} className={`clip-choice ${sound === v ? "is-on" : ""}`}>
                  <input type="radio" name="lib-sound" className="clip-radio" checked={sound === v} onChange={() => setSound(v)} />
                  <span className="clip-choice-ic" aria-hidden="true"><Icon name={ic} size={20} /></span><span className="clip-choice-t">{t(k)}</span>
                </label>
              ))}
            </div>
            {sound && <p className="hint clip-help">{t("create.clip_sound_help")} {t("create.clip_privacy_sound")} <a href="/privacy" target="_blank" rel="noopener">{t("create.clip_privacy_link")}</a></p>}
          </fieldset>
        )}

        <div className="clip-actions">
          <button type="button" className="btn btn-primary" data-autofocus={whole ? true : undefined} onClick={() => onConfirm({ start: whole ? 0 : start, sound: noSound ? false : sound })}>{t("create.lib_use")}</button>
          <button type="button" className="btn btn-quiet" onClick={onCancel}>{t("create.cancel")}</button>
        </div>
      </div>
    </Sheet>
  );
}

/** What is happening with the attached My media videos, in plain words: Preparing (and still preparing), then one line per video that did not work with Try again and Remove. */
export function LibraryClipNotes({ videos, clips, t, onRetry, onRemove }: { videos: LibVideoRef[]; clips: Record<string, LibClip>; t: T; onRetry: (id: string) => void; onRemove: (id: string) => void }) {
  const mine = videos.map((v) => ({ v, c: clips[v.id] })).filter((x) => x.c);
  const preparing = mine.filter((x) => x.c.status === "preparing");
  const failed = mine.filter((x) => x.c.status === "failed");
  if (!preparing.length && !failed.length) return null;
  const slow = preparing.some((x) => x.c.slow);
  return (
    <div className="clip-notes lib-notes">
      {preparing.length > 0 && (
        <p className="clip-status hint" role="status" aria-live="polite"><span className="clip-status-sp" aria-hidden="true"><Spinner /></span>{slow ? t(preparing.length > 1 ? "create.clip_slow_many" : "create.clip_slow") : preparing.length > 1 ? t("create.clip_prepping_many", { n: preparing.length }) : t("create.clip_prepping")}</p>
      )}
      {failed.map(({ v, c }) => (
        <div key={v.id} className="clip-bad hint-bad" role="group" aria-label={t("media.v_video_word")}>
          <Icon name="warning" size={18} className="clip-bad-ic" />
          <p className="clip-bad-t">{libFailureWords(c.failure ?? { kind: "error", retry: true }, t)}</p>
          <span className="clip-bad-actions">
            {c.failure?.retry && <button type="button" className="btn btn-tonal btn-sm" onClick={() => onRetry(v.id)}>{t("create.clip_try_again")}</button>}
            <button type="button" className="btn btn-line btn-sm" onClick={() => onRemove(v.id)}>{t("create.clip_remove")}</button>
          </span>
        </div>
      ))}
    </div>
  );
}
