// The ONE Video settings sheet (R362 Alt A, built in R363; docs/CREATE_UX_R362.md section 5): bottom sheet under 640 px, side panel from 840 px. Header (title, Done), live summary line, jump chips, then
// Look, Your recording (only with a video), Size and length, Sound, Extras. No nested sheets, no menus except the narration language and the watermark. Everything the server offers comes from
// capabilities; the sheet only draws and reports choices (the Composer owns the state). Behind the `createV2` flag.
import "../../styles/create-v2.css";
import { useEffect, useRef } from "react";
import type { ReactNode } from "react";
import { AIcon as Icon, shapeGlyph } from "./icons";
import { Segmented } from "./Menu";
import { LOOK_TAGS_SHOWN, chooseSketchStyle, castFull, castGroups, toggleCast, toggleExtra, tiles, optionOf } from "../../lib/looks";
import type { LookChoice, LookContext, LooksCaps } from "../../lib/looks";
import { chooseTile, showsCutout, showsIngredients, showsSketchStyleV2, tickIngredient, tileOf, v2Tiles } from "../../lib/createV2";
import type { Cutout, MotionStyle, Music, SettingsExtra, TileId, VisualStyle } from "../../lib/createV2";
import { ingredientsOf } from "../../lib/looks";
import { MoodRow, VoiceRow } from "./SoundPickers";
import type { SoundCaps, SoundChoice, VoiceOption } from "../../lib/soundPicker";
import { NO_NARRATION } from "../../lib/soundPicker";

type T = (key: string, params?: Record<string, string | number>) => string;
export interface ChoiceItem { id: string; label: string; checked: boolean; disabled?: boolean; detail?: ReactNode; aspect?: string }
export type SectionId = "look" | "size" | "sound" | "extras";
const SWATCH_IDS = ["paper", "night", "neon"];

export interface SettingsSheetProps {
  t: T; onClose: () => void; summary: string; ctx: LookContext;
  // Look
  looks?: LooksCaps; choice: LookChoice; onChoice: (c: LookChoice) => void; isExperimental: (look: string) => boolean; cutoutExperimental: (id: string) => boolean; lookWhy: (state: "locked" | "photos" | "deck") => string;
  colors?: { value: string; options: { id: string; label: string }[]; onChange: (v: string) => void; title: string } | null;
  background?: React.ReactNode;   // R485: the Background choice (components/app/BackdropPicker.tsx), drawn after Colors; absent: nothing
  // Your recording
  hasVideo: boolean; soundOn: boolean; onSound: (on: boolean) => void; polishOffered?: boolean; motionOffered?: boolean; motionReduced?: boolean; styleOffered?: boolean; tightenOffered?: boolean; softenOffered?: boolean; extra: SettingsExtra; onExtra: (patch: Partial<SettingsExtra>) => void;
  // Size and length
  formats: ChoiceItem[]; onFormat: (id: string) => void; lengths: ChoiceItem[]; onLength: (id: string) => void; sizeNote?: string | null;
  // Sound
  languages: { id: string; label: string }[]; language: string; onLanguage: (v: string) => void;
  /** R476 / R477 (docs/VOICE_MUSIC_PICKER.md): the Voice and Mood rows. Absent (an older server, a language with fewer than two voices): the Voice row is the plain "Chosen for you" line and there is no Mood row, exactly as before. */
  sound?: { caps: SoundCaps; voices: VoiceOption[]; languageName: string; exact: boolean; choice: Required<SoundChoice>; onVoice: (id: string) => void; onMood: (id: string) => void; onTrack: (id: string) => void; onPace?: (id: string) => void; open?: "voice" | "mood" } | null;
  // Extras
  captions: boolean; onCaptions: (v: boolean) => void; coldOpen: boolean; onColdOpen: (v: boolean) => void; coldHint: string;
  quality: { id: string; label: string; disabled?: boolean; hint?: string }[]; resolution: string; onResolution: (id: string) => void; moreCredits: boolean;
  watermark?: ReactNode; brand?: { on: boolean; onChange: (v: boolean) => void } | null; onReset: () => void; statusLine?: string | null;
  /** R398: while a template is chosen, "Started from X / Reset to the template" at the top of the body, and the section its "Change this" row opens. Both absent: the sheet is exactly as before. */
  top?: ReactNode; jumpTo?: string;
}

function Switch({ id, label, on, onChange, hint, disabled, badge, tag }: { id: string; label: string; on: boolean; onChange: (v: boolean) => void; hint?: string; disabled?: boolean; badge?: string; tag?: string }) {
  return (
    <div className="opt">
      <label className="opt-row" htmlFor={id}><span>{label}{badge && <small className="vs-exp">{badge}</small>}{tag && <> <em className="vs-tag">{tag}</em></>}</span><input id={id} type="checkbox" role="switch" className="vm-switch" checked={on} disabled={disabled} onChange={(e) => onChange(e.target.checked)} aria-describedby={hint ? `${id}-h` : undefined} /></label>
      {hint && <p className="hint" id={`${id}-h`}>{hint}</p>}
    </div>
  );
}

/** The paper, night and neon samples: invented swatches, drawn in CSS so nothing is downloaded. */
function StylePreview({ id }: { id: string }) {
  return (
    <svg className={`vs-prev vs-prev-${SWATCH_IDS.includes(id) ? id : "paper"}`} viewBox="0 0 160 72" role="img" aria-hidden="true" focusable="false">
      <rect width="160" height="72" rx="8" className="vs-prev-bg" />
      <path className="vs-prev-ink" d="M14 52 C 30 14, 52 14, 66 40 S 100 62, 118 26" fill="none" strokeWidth="3" strokeLinecap="round" />
      <circle className="vs-prev-ink" cx="132" cy="48" r="9" fill="none" strokeWidth="3" />
      <path className="vs-prev-ink" d="M20 62 h40" fill="none" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

export function SettingsSheet(p: SettingsSheetProps) {
  const { t, looks, choice, ctx } = p;
  const root = useRef<HTMLDivElement>(null);
  const body = useRef<HTMLDivElement>(null);

  // focus to the title on open; Tab stays inside; Escape closes; the page behind is inert while the sheet is open (the Composer returns focus to the chip)
  useEffect(() => {
    const el = root.current; if (!el) return;
    const mine = el.parentElement, host = mine?.parentElement, kids = host ? Array.from(host.children).filter((c) => c !== mine) : [];
    const was = kids.map((k) => k.hasAttribute("inert"));
    kids.forEach((k) => k.setAttribute("inert", ""));
    const overflow = document.body.style.overflow; document.body.style.overflow = "hidden";
    (el.querySelector<HTMLElement>("[data-autofocus]"))?.focus();
    const focusables = () => Array.from(el.querySelectorAll<HTMLElement>('button:not([disabled]),input:not([disabled]),select:not([disabled]),[tabindex]:not([tabindex="-1"])')).filter((x) => !x.hasAttribute("hidden"));
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.stopPropagation(); p.onClose(); return; }
      if (e.key !== "Tab") return;
      const f = focusables(); if (!f.length) return;
      const first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); } else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    };
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("keydown", key); document.body.style.overflow = overflow; kids.forEach((k, i) => { if (!was[i]) k.removeAttribute("inert"); }); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {   // R398: a "Change this" row opens the sheet at its own section (the section named in `jumpTo`, or the Look one when the recording section is not there)
    if (!p.jumpTo) return;
    const target = body.current?.querySelector<HTMLElement>(`#vs-sec-${p.jumpTo}`) ?? body.current?.querySelector<HTMLElement>("#vs-sec-look");
    if (!target) return;
    const calm = typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;
    target.scrollIntoView?.({ block: "start", behavior: calm ? "auto" : "smooth" });
    target.querySelector<HTMLElement>("h3")?.focus();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const jump = (id: SectionId) => {
    const target = body.current?.querySelector<HTMLElement>(`#vs-sec-${id}`); if (!target) return;
    const calm = typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;
    target.scrollIntoView({ block: "start", behavior: calm ? "auto" : "smooth" });
    target.querySelector<HTMLElement>("h3")?.focus();
  };

  const labels: Record<TileId, string> = { auto: t("cx2.look.auto"), real: t("cx2.look.real"), sketch: t("cx2.look.sketch"), mix: t("cx2.look.mix"), cartoon: t("cx2.look.cartoon") };
  const tileList = looks ? v2Tiles(looks, ctx, labels, (id) => { const x = tiles(looks, ctx).find((q) => q.option.id === id); return x ? x.state : "ok"; }, p.isExperimental) : [];
  const now: TileId = looks ? tileOf(choice, looks) : "auto";
  const ing = looks ? ingredientsOf(choice, looks) : null;
  const o = looks ? optionOf(looks, choice.look) : undefined;
  const sections: { id: SectionId; label: string }[] = [{ id: "look", label: t("cx2.sec.look") }, { id: "size", label: t("cx2.sec.size") }, { id: "sound", label: t("cx2.sec.sound") }, { id: "extras", label: t("cx2.sec.extras") }];
  const showRec = p.hasVideo;
  const cutShown = looks ? showsCutout(p.hasVideo, choice, looks) : false;
  const style = looks?.sketchStyles ? (choice.sketch_style ?? looks.sketchStyles.default) : "paper";
  const needMedia = (opt: { lockedWithMedia: boolean }) => opt.lockedWithMedia && !ctx.photos;
  const noteKey = `cx2.look.note.${now}`;

  return (
    <div className="sheet-root vs-root">
      <div className="sheet-scrim vs-scrim" onClick={p.onClose} />
      <div ref={root} role="dialog" aria-modal="true" aria-labelledby="vs-title" className="sheet vs-sheet" data-testid="settings-sheet">
        <span className="vs-grabber" aria-hidden="true" />
        <div className="vs-head">
          <h2 id="vs-title" className="h2 vs-title" tabIndex={-1} data-autofocus>{t("cx2.title")}</h2>
          <button type="button" className="vs-done" onClick={p.onClose}>{t("cx2.done")}</button>
        </div>
        <p className="vs-live" role="status" aria-live="polite" data-testid="settings-live">{p.summary}</p>
        <nav className="vs-jump" aria-label={t("cx2.jump")}>
          {sections.map((s) => <button key={s.id} type="button" className="vs-jump-chip" onClick={() => jump(s.id)}>{s.label}</button>)}
        </nav>

        <div className="vs-body" ref={body}>
          {p.top}
          {/* ---------------------------------------------------------------- Look */}
          <section id="vs-sec-look" className="vs-sec" aria-labelledby="vs-h-look">
            <h3 id="vs-h-look" className="vs-h" tabIndex={-1}>{t("cx2.sec.look")}</h3>
            {looks ? (
              <>
                <div className="vs-tiles" role="radiogroup" aria-label={t("cx2.sec.look")}>
                  {tileList.map((x) => {
                    const dim = x.state !== "ok", on = x.id === now;
                    const why = x.state === "ok" ? "" : p.lookWhy(x.state);
                    return (
                      <button key={x.id} type="button" role="radio" data-tile={x.id} data-look={x.look} aria-checked={on} aria-disabled={dim || undefined} aria-describedby={dim ? `vs-why-${x.id}` : undefined}
                        className={`vs-tile ${on ? "is-on" : ""} ${dim ? "is-off" : ""}`} tabIndex={on ? 0 : -1}
                        onClick={() => { if (!dim) p.onChoice(chooseTile(choice, x.id, looks, ctx)); }}>
                        <span className={`vs-tile-pic vs-pic-${x.id}`} aria-hidden="true" />
                        <span className="vs-tile-name">{x.label}{LOOK_TAGS_SHOWN && x.experimental && <small className="vs-exp">{t("cx2.look.experimental")}</small>}</span>
                        {dim && <span className="vs-tile-why" id={`vs-why-${x.id}`}>{why}</span>}
                      </button>
                    );
                  })}
                </div>
                <p className="hint vs-note" data-testid="look-note">{t(noteKey)}</p>
                {LOOK_TAGS_SHOWN && now === "mix" && looks.ingredients?.mixNote && <p className="hint vs-note" role="status" data-testid="mix-note">{looks.ingredients.mixNote}</p>}

                {showsIngredients(choice, looks) && looks.ingredients && ing && (
                  <fieldset className="vs-fs" data-testid="ingredients">
                    <legend className="label">{looks.ingredients.title ?? t("cx2.ing.title")}</legend>
                    <div className="vs-chips">
                      {looks.ingredients.options.map((opt) => {
                        const locked = opt.lockedWithMedia && ctx.photos, needs = needMedia(opt);
                        const on = (ing.includes(opt.id) || locked) && !needs;
                        const off = !opt.available || needs || locked;
                        const why = needs ? t("cx2.ing.need_media") : locked ? t("cx2.ing.media_on") : "";
                        return (
                          <label key={opt.id} className={`vs-chip ${on ? "is-on" : ""} ${off ? "is-off" : ""}`} data-ingredient={opt.id}>
                            <input type="checkbox" checked={on} disabled={off} aria-describedby={why ? `vs-ing-${opt.id}` : undefined} onChange={() => p.onChoice(tickIngredient(choice, opt.id, looks, ctx))} />
                            <span className="vs-chip-box" aria-hidden="true">{on && <Icon name="check" size={14} />}</span>
                            <span>{opt.label}</span>
                            {why && <small id={`vs-ing-${opt.id}`} className="vs-chip-why">{why}</small>}
                          </label>
                        );
                      })}
                    </div>
                    {ing.length === 1 && <p className="hint vs-note" id="vs-ing-last" role="status">{t("cx2.ing.last")}</p>}
                  </fieldset>
                )}

                {showsSketchStyleV2(choice, looks) && looks.sketchStyles && (
                  <div className="vs-fs" data-testid="sketch-style">
                    <p className="label" id="vs-style-l">{looks.sketchStyles.title ?? t("cx2.style.title")}</p>
                    <div className="vs-swatches" role="radiogroup" aria-labelledby="vs-style-l">
                      {looks.sketchStyles.options.map((s) => (
                        <button key={s.id} type="button" role="radio" aria-checked={style === s.id} className={`vs-sw vs-sw-${SWATCH_IDS.includes(s.id) ? s.id : "paper"} ${style === s.id ? "is-on" : ""}`} data-style={s.id} onClick={() => p.onChoice(chooseSketchStyle(choice, s.id, looks))}>
                          <span className="vs-sw-chip" aria-hidden="true" /><span>{s.label}</span>
                        </button>
                      ))}
                    </div>
                    <StylePreview id={style} />
                    {looks.sketchStyles.options.find((s) => s.id === style)?.note && <p className="hint vs-note">{looks.sketchStyles.options.find((s) => s.id === style)!.note}</p>}
                  </div>
                )}

                {o?.cast && looks.cast && (
                  <div className="vs-fs" data-testid="cast">
                    <p className="label">{t("create.pill_cast")}</p>
                    <div className="vs-chips" role="group" aria-label={t("create.pill_cast")}>
                      <button type="button" className={`vs-chip ${choice.cast === "auto" ? "is-on" : ""}`} aria-pressed={choice.cast === "auto"} onClick={() => p.onChoice(toggleCast(choice, "auto", looks))}>{looks.cast.auto.label ?? t("cx2.look.auto")}</button>
                      {castGroups(looks.cast).flat().map((m) => {
                        const on = Array.isArray(choice.cast) && choice.cast.includes(m.id), full = castFull(choice, looks) && !on;
                        return <button key={m.id} type="button" className={`vs-chip ${on ? "is-on" : ""} ${full ? "is-off" : ""}`} aria-pressed={on} disabled={full} onClick={() => p.onChoice(toggleCast(choice, m.id, looks))}>{m.name}</button>;
                      })}
                    </div>
                  </div>
                )}
                {o && o.extras.filter((e) => e.available).map((e) => (
                  <Switch key={e.id} id={`vs-extra-${e.id}`} label={e.label} on={choice.extras.includes(e.id)} onChange={() => p.onChoice(toggleExtra(choice, e.id, looks))} hint={e.note} />
                ))}
              </>
            ) : null}
            {p.colors && (
              <div className="vs-fs" data-testid="colors"><p className="label">{p.colors.title}</p><Segmented label={p.colors.title} value={p.colors.value} options={p.colors.options} onChange={p.colors.onChange} /></div>
            )}
            {p.background && <div className="vs-fs" data-testid="background">{p.background}</div>}
          </section>

          {/* ---------------------------------------------------------------- Your recording (only with a video) */}
          {showRec && (
            <section id="vs-sec-recording" className="vs-sec" aria-labelledby="vs-h-rec" data-testid="recording">
              <h3 id="vs-h-rec" className="vs-h" tabIndex={-1}>{t("cx2.sec.recording")}</h3>
              <Switch id="vs-sound" label={t("cx2.rec.sound")} on={p.soundOn} onChange={p.onSound} />
              {p.softenOffered && <div data-testid="soften-row"><Switch id="vs-soften" label={t("cx2.rec.soften")} tag={t("cx2.look.experimental")} on={p.extra.soften === true} onChange={(v) => p.onExtra({ soften: v })} hint={t("cx2.rec.soften_hint")} /></div>}
              {cutShown && (
                <div className="vs-fs" data-testid="cutout">
                  <p className="label" id="vs-cut-l">{t("cx2.cut.title")}</p>
                  <Segmented<Cutout> label={t("cx2.cut.title")} value={p.extra.cutout} onChange={(v) => p.onExtra({ cutout: v })}
                    options={[{ id: "off", label: t("cx2.cut.off") }, { id: "key", label: t("cx2.cut.key"), ...(p.cutoutExperimental("key") ? { hint: t("cx2.look.experimental") } : {}) }, { id: "person", label: t("cx2.cut.person"), ...(p.cutoutExperimental("person") ? { hint: t("cx2.look.experimental") } : {}) }]} />
                  <p className="hint">{t("cx2.cut.note")}</p>
                  <Switch id="vs-split" label={t("cx2.cut.split")} on={p.extra.split} onChange={(v) => p.onExtra({ split: v })} />
                </div>
              )}
            </section>
          )}

          {/* ---------------------------------------------------------------- Size and length */}
          <section id="vs-sec-size" className="vs-sec" aria-labelledby="vs-h-size">
            <h3 id="vs-h-size" className="vs-h" tabIndex={-1}>{t("cx2.sec.size")}</h3>
            {p.formats.length > 0 && (
              <div className="vs-fs">
                <p className="label" id="vs-fmt-l">{t("cx2.size.format")}</p>
                <div className="vs-formats" role="radiogroup" aria-labelledby="vs-fmt-l">
                  {p.formats.map((f) => (
                    <button key={f.id} type="button" role="radio" aria-checked={f.checked} aria-disabled={f.disabled || undefined} className={`vs-fmt ${f.checked ? "is-on" : ""}`} data-format={f.id} onClick={() => !f.disabled && p.onFormat(f.id)}>
                      <Icon name={shapeGlyph(f.aspect ?? "16:9")} size={20} /><span>{f.label}</span>{f.detail}
                    </button>
                  ))}
                </div>
              </div>
            )}
            <div className="vs-fs">
              <p className="label" id="vs-len-l">{t("cx2.size.length")}</p>
              <div className="vs-lens" role="radiogroup" aria-labelledby="vs-len-l">
                {p.lengths.map((l) => (
                  <button key={l.id} type="button" role="radio" aria-checked={l.checked} aria-disabled={l.disabled || undefined} className={`vs-len ${l.checked ? "is-on" : ""} ${l.disabled ? "is-off" : ""}`} data-length={l.id} onClick={() => !l.disabled && p.onLength(l.id)}>
                    <span>{l.label}</span>{l.detail}
                  </button>
                ))}
              </div>
              {p.sizeNote && <p className="hint vs-note" role="status">{p.sizeNote}</p>}
            </div>
          </section>

          {/* ---------------------------------------------------------------- Sound */}
          <section id="vs-sec-sound" className="vs-sec" aria-labelledby="vs-h-sound">
            <h3 id="vs-h-sound" className="vs-h" tabIndex={-1}>{t("cx2.sec.sound")}</h3>
            {p.languages.length > 0 && (
              <label className="opt-row" htmlFor="vs-lang"><span>{t("cx2.sound.language")}</span>
                <select id="vs-lang" className="field field-inline" value={p.language} onChange={(e) => p.onLanguage(e.target.value)}><option value="auto">{t("create.lang_auto")}</option>{p.languages.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}</select>
              </label>
            )}
            {p.sound && p.sound.voices.length > 0
              ? <VoiceRow t={t} voices={p.sound.voices} value={p.sound.choice.voice} onChange={p.sound.onVoice} languageName={p.sound.languageName} exact={p.sound.exact} startOpen={p.sound.open === "voice"} noNarration={p.sound.caps.noNarration} />
              : <div className="opt-row" data-testid="voice-row"><span>{t("cx2.sound.voice")}</span><span className="vs-value">{t("cx2.sound.voice_auto")}</span></div>}
            {p.sound?.caps.pace && p.sound.voices.length > 0 && p.sound.choice.voice !== NO_NARRATION && p.sound.onPace && (   /* slice 8: Pace, only where there is a voice to pace */
              <div className="vs-fs" data-testid="pace-row">
                <p className="label" id="vs-pace-l">{p.sound.caps.pace.title}</p>
                <Segmented<string> label={p.sound.caps.pace.title} value={p.sound.choice.pace} onChange={p.sound.onPace} options={p.sound.caps.pace.options} />
              </div>
            )}
            <div className="vs-fs" data-testid="music-row">
              <p className="label" id="vs-music-l">{t("cx2.sound.music")}</p>
              <Segmented<Music> label={t("cx2.sound.music")} value={p.extra.music} onChange={(v) => p.onExtra({ music: v })}
                options={[{ id: "auto", label: t("cx2.sound.music_auto") }, { id: "off", label: t("cx2.sound.music_off") }]} />
            </div>
            {p.sound && p.sound.caps.moods.length > 0 && p.extra.music !== "off" && <MoodRow t={t} caps={p.sound.caps} choice={p.sound.choice} onMood={p.sound.onMood} onTrack={p.sound.onTrack} startOpen={p.sound.open === "mood"} />}
            {p.styleOffered && (
              <div className="vs-fs" data-testid="style-row">
                <p className="label" id="vs-style-l">{t("cx2.sound.style")}</p>
                <Segmented<VisualStyle> label={t("cx2.sound.style")} value={p.extra.style ?? "auto"} onChange={(v) => p.onExtra({ style: v })}
                  options={[{ id: "auto", label: t("cx2.sound.style_auto") }, { id: "editorial", label: t("cx2.sound.style_editorial") }, { id: "documentary", label: t("cx2.sound.style_documentary") }, { id: "social", label: t("cx2.sound.style_social") }]} />
                <p className="hint" data-testid="style-note">{t(`cx2.sound.style_${p.extra.style ?? "auto"}_note`)}</p>
              </div>
            )}
            {p.motionOffered && (
              <div className="vs-fs" data-testid="motion-row">
                <p className="label" id="vs-motion-l">{t("cx2.sound.motion")}</p>
                <Segmented<MotionStyle> label={t("cx2.sound.motion")} value={p.extra.motion ?? "calm"} onChange={(v) => p.onExtra({ motion: v })}
                  options={[{ id: "calm", label: t("cx2.sound.motion_calm") }, { id: "dynamic", label: t("cx2.sound.motion_dynamic"), disabled: p.motionReduced === true }]} />
                <p className="hint" data-testid="motion-note">{p.motionReduced ? t("cx2.sound.motion_reduced_note") : t(`cx2.sound.motion_${p.extra.motion === "dynamic" ? "dynamic" : "calm"}_note`)}</p>{/* R530: what each style does, in plain words; greyed out only when the device asks for reduced motion (the server makes it calm) */}
              </div>
            )}
            {p.polishOffered && <div data-testid="polish-row"><Switch id="vs-polish" label={t("cx2.sound.polish")} on={p.extra.polish === true} onChange={(v) => p.onExtra({ polish: v })} hint={t("cx2.sound.polish_hint")} badge={t("cx2.look.experimental")} />{p.tightenOffered && <div data-testid="tighten-row"><Switch id="vs-tighten" label={t("cx2.sound.tighten")} on={p.extra.tighten === true} onChange={(v) => p.onExtra({ tighten: v })} hint={t("cx2.sound.tighten_hint")} /></div>}</div>}
          </section>

          {/* ---------------------------------------------------------------- Extras */}
          <section id="vs-sec-extras" className="vs-sec" aria-labelledby="vs-h-extras">
            <h3 id="vs-h-extras" className="vs-h" tabIndex={-1}>{t("cx2.sec.extras")}</h3>
            <Switch id="vs-captions" label={t("create.subtitles")} on={p.captions} onChange={p.onCaptions} />
            <Switch id="vs-coldopen" label={t("create.cold_open")} on={p.coldOpen} onChange={p.onColdOpen} hint={p.coldHint} />
            {p.quality.length > 1 && (
              <div className="opt"><p className="label" id="vs-q-l">{t("create.resolution")}</p>
                <Segmented label={t("create.resolution")} value={p.resolution} options={p.quality} onChange={p.onResolution} />
                {p.moreCredits && <p className="hint" data-testid="more-credits">{t("cx2.extras.4k")}</p>}
              </div>
            )}
            {p.brand && <div data-testid="brand-row"><Switch id="vs-brand" label={t("create.brand_title")} on={p.brand.on} onChange={p.brand.onChange} hint={t("create.brand_hint")} /></div>}{/* docs/BRAND_KIT.md: only for an account that saved a brand; on unless turned off for this video */}
            {p.watermark}
            {p.statusLine && <p className="hint vs-note" role="status">{p.statusLine}</p>}
            <button type="button" className="btn btn-quiet btn-sm vs-reset" onClick={p.onReset}>{t("cx2.reset")}</button>
          </section>
        </div>
      </div>
    </div>
  );
}

