// "Add a video" / "Add videos" (docs/VIDEO_UPLOAD_CLIENTS_2026-11-28.md section 3): ONE dialog before anything is uploaded, for one clip or a whole batch, with the notice (only the first 5 seconds are used)
// and ONE sound question for all of them (no default: the person must choose), which a row can override. A file over the size limit is cut to its first 5 seconds on this device first
// (MediaRecorder) where the browser can; else it is left out with one clear line. Each clip is handed over as soon as it is ready, so its upload starts while the next is still being cut.
import "../../styles/clips.css";
import { useEffect, useMemo, useRef, useState } from "react";
import { Sheet, Spinner } from "../ui";
import { AIcon as Icon } from "./icons";
import { canTrimInBrowser, probeVideo, trimClip } from "../../lib/localVideo";
import type { Probe } from "../../lib/localVideo";
import { contentTypeOf, formatMB, longerThanUsed, needsTrim, precheck } from "../../lib/videoClips";
import type { PreKind, VideoUploadCaps } from "../../lib/videoClips";

export interface ClipPick { blob: Blob; name: string; contentType: string; useAudio: boolean; poster?: string; aspect?: number; trimmedLocally: boolean }
type T = (k: string, v?: Record<string, string | number>) => string;

const PRE_KEY: Record<PreKind, string> = { type: "create.clip_pre_type", too_big: "create.clip_err_too_big", too_long: "create.clip_pre_too_long", empty: "create.clip_pre_empty" };

export default function ClipSheet({ files, caps, t, onCancel, onChooseAnother, onAdd, onDone, context = "create" }: { files: File[]; caps: VideoUploadCaps; t: T; onCancel: () => void; onChooseAnother: () => void; onAdd: (p: ClipPick) => void; onDone: () => void; /** "media": a clip kept in My media, not placed in a story (no "appears where your story talks about it" line). */ context?: "create" | "media" }) {
  const [probes, setProbes] = useState<(Probe | null)[]>(() => files.map(() => null));
  const [sound, setSound] = useState<boolean | null>(null);
  const [override, setOverride] = useState<Record<number, boolean>>({});
  const [askSound, setAskSound] = useState(false);   // pressed Add without choosing: the line under the question says so
  const [trim, setTrim] = useState<{ pct: number; done: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const ctl = useRef<AbortController | null>(null);
  const alive = useRef(true);
  const trimOk = useMemo(() => canTrimInBrowser(), []);
  useEffect(() => {
    alive.current = true;
    files.forEach((f, i) => void probeVideo(f).then((p) => { if (alive.current) setProbes((all) => all.map((x, j) => (j === i ? p : x))); else if (p.poster) URL.revokeObjectURL(p.poster); }));
    return () => { alive.current = false; ctl.current?.abort(); };
  }, [files]);

  const many = files.length > 1;
  const limit = formatMB(caps.maxBytes);
  const used = caps.usedSeconds;
  // what is wrong with each file (a batch leaves out the files that cannot be used and takes the rest)
  const blocks = files.map((f, i) => {
    const b = precheck({ size: f.size, type: f.type, name: f.name, duration: probes[i]?.duration ?? null }, caps, trimOk);
    return b ?? (needsTrim(f.size, caps) && !trimOk ? ("too_big" as PreKind) : null);
  });
  const usable = files.map((_, i) => i).filter((i) => blocks[i] === null);
  const skipped = files.length - usable.length;
  const known = usable.every((i) => probes[i] !== null);
  const noAudio = known && usable.length > 0 && usable.every((i) => probes[i]?.hasAudio === false);   // the browser can see there is no sound anywhere: the question is not asked (silent)
  const hard = usable.length === 0 ? t(PRE_KEY[blocks[0] ?? "type"], { limit }) : null;
  const first = probes[usable[0] ?? 0];
  const duration = first?.duration ?? null;
  const anyTrim = usable.some((i) => needsTrim(files[i].size, caps));
  const soundFor = (i: number): boolean => probes[i]?.hasAudio === false ? false : override[i] ?? sound === true;

  async function add() {
    if (hard || trim) return;
    if (!noAudio && sound === null) { setAskSound(true); return; }
    setError(null);
    ctl.current = new AbortController();
    let done = 0, failed = 0;
    for (const i of usable) {
      const f = files[i], p = probes[i];
      const base = { name: f.name, useAudio: noAudio ? false : soundFor(i), poster: p?.poster ?? undefined, aspect: p?.aspect ?? undefined };
      if (!needsTrim(f.size, caps)) { onAdd({ ...base, blob: f, contentType: contentTypeOf(f, caps.formats) ?? "video/mp4", trimmedLocally: false }); done++; continue; }
      setTrim({ pct: 0, done });
      const r = await trimClip(f, { seconds: used, withAudio: base.useAudio, maxBytes: caps.maxBytes, onProgress: (pct) => alive.current && setTrim({ pct, done }), signal: ctl.current.signal });
      if (!alive.current) return;
      if (r.ok) { onAdd({ ...base, blob: r.blob, contentType: r.contentType, trimmedLocally: true }); done++; continue; }
      if (r.reason === "cancelled") { setTrim(null); if (done) onDone(); return; }
      failed++; setError(t(r.reason === "still_big" ? "create.clip_err_too_big" : "create.clip_prep_failed", { limit }));
    }
    setTrim(null);
    if (!failed) onDone();   // a clip that could not be cut keeps the dialog open with its line; the clips already handed over are on their way
  }

  return (
    <Sheet title={usable.length > 1 ? t("create.clip_sheet_title_many", { n: usable.length }) : t("create.clip_sheet_title")} onClose={onCancel}>
      <div className="clip-sheet">
        {!many ? (
          <div className="clip-pre">
            <span className="clip-pre-img" style={probes[0]?.aspect ? ({ aspectRatio: String(Math.min(2, Math.max(0.5, probes[0]!.aspect!))) } as React.CSSProperties) : undefined}>
              {probes[0]?.poster ? <img src={probes[0]!.poster} alt="" /> : probes[0] === null ? <Spinner /> : <Icon name="film" size={26} />}
            </span>
            <span className="clip-pre-meta"><span className="clip-pre-name">{files[0].name}</span><span className="clip-pre-sub">{duration ? `${Math.max(1, Math.round(duration))} s · ` : ""}{formatMB(files[0].size)}</span></span>
          </div>
        ) : (
          <ul className="clip-batch" aria-label={t("create.clip_n", { n: usable.length })}>
            {usable.map((i) => (
              <li key={i} className="clip-batch-row">
                {probes[i]?.poster ? <img src={probes[i]!.poster} alt="" /> : <span className="clip-ph" aria-hidden="true">{probes[i] === null ? <Spinner /> : <Icon name="film" size={20} />}</span>}
                <span className="clip-batch-name">{files[i].name}<span className="clip-batch-sub">{probes[i]?.duration ? `${Math.max(1, Math.round(probes[i]!.duration!))} s · ` : ""}{formatMB(files[i].size)}</span></span>
                {sound !== null && probes[i]?.hasAudio !== false && (
                  <button type="button" className="btn btn-quiet btn-sm clip-batch-snd" aria-pressed={soundFor(i)} disabled={!!trim}
                    aria-label={`${files[i].name}: ${t(soundFor(i) ? "create.clip_batch_sound_on" : "create.clip_batch_sound_off")}`}
                    onClick={() => setOverride((o) => ({ ...o, [i]: !soundFor(i) }))}>
                    <Icon name={soundFor(i) ? "volume" : "volumeoff"} size={18} />
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
        {skipped > 0 && usable.length > 0 && <p className="hint">{t(skipped > 1 ? "create.clip_batch_skipped_many" : "create.clip_batch_skipped", { n: skipped })}</p>}

        {hard ? (
          <>
            <p className="notice notice-bad" role="alert"><Icon name="warning" size={20} /><span>{hard}</span></p>
            <div className="clip-actions"><button type="button" className="btn btn-primary" data-autofocus onClick={onChooseAnother}>{t("create.clip_another")}</button><button type="button" className="btn btn-quiet" onClick={onCancel}>{t("create.cancel")}</button></div>
          </>
        ) : (
          <>
            <p className="notice notice-info clip-first5"><Icon name="info" size={20} /><span>{!many && longerThanUsed(duration, used) ? t("create.clip_first5_long", { n: Math.round(duration!) }) : t("create.clip_first5")}{context === "create" && <span className="clip-use-line">{t("create.clip_use_line")}</span>}</span></p>
            {anyTrim && !many && <p className="hint">{t("create.clip_trim_note", { size: formatMB(files[usable[0]].size), limit })}</p>}

            {!noAudio && (
              <fieldset className="clip-q" aria-describedby={askSound ? "clip-q-ask" : undefined} disabled={!!trim}>
                <legend className="clip-q-t">{t(usable.length > 1 ? "create.clip_sound_q_many" : "create.clip_sound_q")}</legend>
                <div className="clip-choices" role="radiogroup" aria-label={t(usable.length > 1 ? "create.clip_sound_q_many" : "create.clip_sound_q")}>
                  {([[true, "create.clip_sound_yes", "volume"], [false, "create.clip_sound_no", "volumeoff"]] as const).map(([v, k, ic]) => (
                    <label key={String(v)} className={`clip-choice ${sound === v ? "is-on" : ""}`}>
                      <input type="radio" name="clip-sound" className="clip-radio" checked={sound === v} onChange={() => { setSound(v); setOverride({}); setAskSound(false); }} data-autofocus={v ? true : undefined} />
                      <span className="clip-choice-ic" aria-hidden="true"><Icon name={ic} size={20} /></span><span className="clip-choice-t">{t(k)}</span>
                    </label>
                  ))}
                </div>
                {sound === true && <p className="hint clip-help" id="clip-help">{t(usable.length > 1 ? "create.clip_sound_help_many" : "create.clip_sound_help")}</p>}
                {askSound && <p className="hint hint-bad" id="clip-q-ask" role="alert">{t("create.clip_choose_first")}</p>}
              </fieldset>
            )}

            <p className="clip-privacy">{t(context === "media" ? "media.v_clip_privacy" : "create.clip_privacy")}{sound === true && <> {t("create.clip_privacy_sound")} <a href="/privacy" target="_blank" rel="noopener">{t("create.clip_privacy_link")}</a></>}</p>
            {error && <p className="notice notice-bad" role="alert"><Icon name="warning" size={20} /><span>{error}</span></p>}

            {trim ? (
              <div className="clip-trim" role="status">
                <div className="clip-trim-bar" aria-hidden="true"><i style={{ width: `${trim.pct}%` }} /></div>
                <span>{many ? t("create.clip_batch_progress", { done: trim.done + 1, total: usable.length }) : t("create.clip_preparing", { pct: trim.pct })}</span>
                <button type="button" className="btn btn-line btn-sm" onClick={() => ctl.current?.abort()}>{t("create.cancel")}</button>
              </div>
            ) : (
              <div className="clip-actions">
                <button type="button" className="btn btn-primary" aria-disabled={(!noAudio && sound === null) || undefined} onClick={() => void add()}>{usable.length > 1 ? t("create.clip_add_many", { n: usable.length }) : t("create.clip_add")}</button>
                <button type="button" className="btn btn-quiet" onClick={onCancel}>{t("create.cancel")}</button>
              </div>
            )}
          </>
        )}
      </div>
    </Sheet>
  );
}
