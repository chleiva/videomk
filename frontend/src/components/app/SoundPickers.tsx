// R476 / R477 (docs/VOICE_MUSIC_PICKER.md): the Voice row and the Mood row of the Video settings sheet's Sound section. Each is ONE row that opens in place (a disclosure:
// no sheet on the sheet, no menu): closed it says the choice ("Chosen for you", "Any"); open it is a short list with a sample to listen to. Choosing does not close the row,
// so voices can be compared. The rules are lib/soundPicker.ts; the one audio element is lib/previewPlayer.ts; every sample is a static file shipped with the app.
// Keyboard: Tab reaches the row, the chosen item and each sample button; the arrow keys move between the items of a list; Space or Enter chooses or plays.
import { useEffect, useId, useState, useSyncExternalStore } from "react";
import type { ReactNode } from "react";
import { AIcon as Icon } from "./icons";
import { Spinner } from "../ui";
import { AUTO, NO_NARRATION, moodValue, previewUrl, tracksFor } from "../../lib/soundPicker";
import type { SoundCaps, SoundChoice, VoiceOption } from "../../lib/soundPicker";
import { snapshot, statusOf, stop, subscribe, toggle, warm } from "../../lib/previewPlayer";
import type { PreviewState } from "../../lib/previewPlayer";

type T = (key: string, params?: Record<string, string | number>) => string;
const IDLE: PreviewState = { src: null, status: "idle" };
const usePreview = (): PreviewState => useSyncExternalStore(subscribe, snapshot, () => IDLE);
const online = (): boolean => typeof navigator === "undefined" || navigator.onLine !== false;

function rove(e: React.KeyboardEvent<HTMLElement>) {
  const step = e.key === "ArrowDown" || e.key === "ArrowRight" ? 1 : e.key === "ArrowUp" || e.key === "ArrowLeft" ? -1 : 0;
  if (!step && e.key !== "Home" && e.key !== "End") return;
  const els = Array.from(e.currentTarget.querySelectorAll<HTMLElement>("[data-rove]"));
  if (!els.length) return;
  e.preventDefault();
  const i = els.indexOf(document.activeElement as HTMLElement);
  (e.key === "Home" ? els[0] : e.key === "End" ? els[els.length - 1] : els[(i + step + els.length) % els.length])?.focus();
}

/** The row itself: label on the left, the choice and a chevron on the right; the whole row is the button. */
function Head({ id, label, value, open, onToggle, testid }: { id: string; label: string; value: string; open: boolean; onToggle: () => void; testid: string }) {
  return (
    <button type="button" className="opt-row sp-head" aria-expanded={open} aria-controls={open ? id : undefined} onClick={onToggle} data-testid={testid}>
      <span>{label}</span>
      <span className="sp-head-end"><span className="vs-value sp-head-value">{value}</span><Icon name="chevdown" size={18} className="sp-chev" /></span>
    </button>
  );
}

export interface PickItem { id: string; name: string; sub?: string; preview?: string }
/** A short single-choice list (an inset grouped list): a radio mark, the name, one quiet line, and a sample button where there is a sample. */
function PickList({ t, label, labelledBy, items, value, onChange, state, kind }: { t: T; label?: string; labelledBy?: string; items: PickItem[]; value: string; onChange: (id: string) => void; state: PreviewState; kind: string }) {
  return (
    <div className="sp-list" role="radiogroup" aria-label={label} aria-labelledby={labelledBy} onKeyDown={rove}>
      {items.map((it) => {
        const on = it.id === value, src = previewUrl(it.preview), st = statusOf(state, src), busy = st === "playing" || st === "loading";
        return (
          <div key={it.id} role="presentation" className={`sp-item ${on ? "is-on" : ""}`}>
            <button type="button" role="radio" data-rove aria-checked={on} tabIndex={on ? 0 : -1} className="sp-pick" data-pick={it.id} data-kind={kind} onClick={() => onChange(it.id)}>
              <span className="sp-mark" aria-hidden="true" />
              <span className="sp-text"><span className="sp-name">{it.name}</span>{it.sub && <span className="sp-sub">{it.sub}</span>}</span>
            </button>
            {src && (
              <button type="button" className={`icon-btn sp-play ${busy ? "is-on" : ""}`} data-play={it.id} data-status={st} aria-pressed={busy}
                aria-label={t(busy ? "cx2.sound.sample_stop" : "cx2.sound.sample_play", { name: it.name })} title={t(busy ? "cx2.sound.sample_stop" : "cx2.sound.sample_play", { name: it.name })} onClick={() => toggle(src)}>
                <span className="sp-play-dot">{st === "loading" ? <Spinner /> : <Icon name={st === "playing" ? "stop" : "play"} size={18} />}</span>
              </button>
            )}
          </div>
        );
      })}
    </div>
  );
}

/** One quiet line under a list: what the list is, or (politely announced) that a sample could not be played. */
function Line({ t, items, state, children, testid }: { t: T; items: PickItem[]; state: PreviewState; children: ReactNode; testid: string }) {
  const failed = state.status === "error" && items.some((it) => previewUrl(it.preview) === state.src);
  return <p className="hint sp-line" role="status" aria-live="polite" data-testid={testid} data-failed={failed || undefined}>{failed ? t(online() ? "cx2.sound.sample_error" : "cx2.sound.sample_offline") : children}</p>;
}

function useDisclosure(srcs: (string | undefined)[]) {
  const [open, setOpen] = useState(false);
  const key = srcs.filter(Boolean).join("|");
  useEffect(() => { if (open) warm(srcs.map(previewUrl)); }, [open, key]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => stop(), []);   // the sheet closes: nothing keeps playing
  return { open, toggle: () => setOpen((v) => { if (v) stop(); return !v; }) };
}

export interface VoiceRowProps {
  t: T; voices: VoiceOption[];
  /** the chosen voice id, or "auto" */
  value: string; onChange: (id: string) => void;
  /** the name of the language the list is for, and whether the person chose that language (else it is only our guess: the app's language) */
  languageName: string; exact: boolean;
  /** tests: start open */
  startOpen?: boolean;
  /** AI flow slice 8 (docs/NARRATION_PACE.md): "No narration" as the LAST item of the list (only while the server offers it) */
  noNarration?: { label: string; note: string };
}
/** "Voice: Chosen for you", opening in place to the two or three voices of the video's language (and, last, "No narration" where the server offers it). */
export function VoiceRow({ t, voices, value, onChange, languageName, exact, startOpen, noNarration }: VoiceRowProps) {
  const id = useId();
  const state = usePreview();
  const d = useDisclosure(voices.map((v) => v.preview));
  const open = d.open || startOpen === true;
  const none = !!noNarration && value === NO_NARRATION;
  const chosen = voices.find((v) => v.id === value);
  const items: PickItem[] = [{ id: AUTO, name: t("cx2.sound.voice_auto") }, ...voices.map((v) => ({ id: v.id, name: v.name, sub: v.label, preview: v.preview })),
    ...(noNarration ? [{ id: NO_NARRATION, name: noNarration.label, sub: noNarration.note }] : [])];
  return (
    <div className="sp" data-testid="voice-row" data-open={open || undefined}>
      <Head id={id} label={t("cx2.sound.voice")} value={none ? noNarration!.label : chosen ? chosen.name : t("cx2.sound.voice_auto")} open={open} onToggle={d.toggle} testid="voice-head" />
      {open && (
        <div id={id} className="sp-body" data-testid="voice-list">
          <PickList t={t} label={t("cx2.sound.voice")} items={items} value={none ? NO_NARRATION : chosen ? chosen.id : AUTO} onChange={onChange} state={state} kind="voice" />
          <Line t={t} items={items} state={state} testid="voice-line">{none ? t("cx2.sound.none_hint") : t(exact ? "cx2.sound.voice_hint_exact" : "cx2.sound.voice_hint_auto", { language: languageName })}</Line>
        </div>
      )}
    </div>
  );
}

export interface MoodRowProps {
  t: T; caps: SoundCaps;
  /** the live choice (lib/soundPicker.ts `liveSound`) */
  choice: Required<SoundChoice>; onMood: (id: string) => void; onTrack: (id: string) => void; startOpen?: boolean;
}
/** "Mood: Any" under Music Auto / Off, opening in place to the moods and, once a mood is chosen, the tracks of that mood with a sample each. */
export function MoodRow({ t, caps, choice, onMood, onTrack, startOpen }: MoodRowProps) {
  const id = useId();
  const state = usePreview();
  const tracks = tracksFor(caps, choice.mood);
  const d = useDisclosure(tracks.map((x) => x.preview));
  const open = d.open || startOpen === true;
  const any = caps.moodAuto ?? t("cx2.sound.mood_any");
  const moods = [{ id: AUTO, label: any }, ...caps.moods];
  const items: PickItem[] = [{ id: AUTO, name: t("cx2.sound.track_auto") }, ...tracks.map((x) => ({ id: x.id, name: x.title, preview: x.preview }))];
  return (
    <div className="sp" data-testid="mood-row" data-open={open || undefined}>
      <Head id={id} label={caps.moodTitle ?? t("cx2.sound.mood")} value={moodValue(choice, caps, any)} open={open} onToggle={d.toggle} testid="mood-head" />
      {open && (
        <div id={id} className="sp-body" data-testid="mood-list">
          <div className="vs-lens" role="radiogroup" aria-label={caps.moodTitle ?? t("cx2.sound.mood")} onKeyDown={rove}>
            {moods.map((m) => (
              <button key={m.id} type="button" role="radio" data-rove aria-checked={choice.mood === m.id} tabIndex={choice.mood === m.id ? 0 : -1} className={`vs-len ${choice.mood === m.id ? "is-on" : ""}`} data-mood={m.id} onClick={() => { stop(); onMood(m.id); }}>{m.label}</button>
            ))}
          </div>
          {choice.mood !== AUTO && tracks.length > 0 && (
            <>
              <p className="label sp-label" id={`${id}-tl`}>{caps.trackTitle ?? t("cx2.sound.track")}</p>
              <PickList t={t} labelledBy={`${id}-tl`} items={items} value={choice.track} onChange={onTrack} state={state} kind="track" />
            </>
          )}
          <Line t={t} items={items} state={state} testid="mood-line">{t(choice.mood === AUTO ? "cx2.sound.mood_hint_any" : "cx2.sound.mood_hint_mood")}</Line>
        </div>
      )}
    </div>
  );
}
