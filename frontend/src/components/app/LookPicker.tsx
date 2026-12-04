// The Look picker (docs/CREATE_API.md "Video look (chosen and enforced)"): the Look pill opens ONE surface (a popover under the card on wide screens, a bottom sheet
// on a phone) with at most four picture tiles: Auto, Real, Whiteboard, Cartoon. Cartoon reveals its cast in the same surface: Auto, or up to three faces (two or
// three talk it through), and the hand-drawn board switch when the server lists it. Everything drawn comes from capabilities; the rules live in lib/looks.ts.
// Keyboard: arrow keys move between tiles (and between faces), Space or Enter chooses, Escape closes and gives the focus back to the pill.
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { AIcon as Icon } from "./icons";
import { LOOK_TAGS_SHOWN, castFull, castGroups, chooseLook, setCast, setOf, chooseSketchStyle, experimentalLabel, experimentalLine, ingredientsOf, isConversation, isExperimental, optionOf, pillOf, showsSketchStyle, tiles, toggleCast, toggleExtra, toggleIngredient } from "../../lib/looks";
import type { CastMember, ExperimentalCaps, LookChoice, LookContext, LooksCaps } from "../../lib/looks";
import { useLocale } from "../../lib/useLocale";

type T = (key: string, params?: Record<string, string | number>) => string;
export interface LookPickerProps { caps: LooksCaps; choice: LookChoice; ctx: LookContext; planName: (id: string | null) => string | null; onChange: (c: LookChoice) => void; experimental?: ExperimentalCaps }

/** Arrow keys walk the `[data-rove]` items of the group; Home and End jump. Choosing stays with Space / Enter (the items are buttons). */
function rove(e: React.KeyboardEvent<HTMLElement>) {
  const step = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 0;
  if (!step && e.key !== "Home" && e.key !== "End") return;
  const els = Array.from(e.currentTarget.querySelectorAll<HTMLElement>("[data-rove]"));
  if (!els.length) return;
  e.preventDefault();
  const i = els.indexOf(document.activeElement as HTMLElement);
  (e.key === "Home" ? els[0] : e.key === "End" ? els[els.length - 1] : els[(i + step + els.length) % els.length])?.focus();
}

function Face({ m, size }: { m: CastMember; size: number }) {
  const [broken, setBroken] = useState(false);
  return m.thumbnail && !broken
    ? <img className="face-img" src={m.thumbnail} alt="" width={size} height={size} decoding="async" onError={() => setBroken(true)} />
    : <span className="face-img face-ph" aria-hidden="true">{m.name.slice(0, 1)}</span>;
}

/** "Fox and Bruno": the names in the reader's language. */
function listOf(names: string[], locale: string): string {
  try { return new Intl.ListFormat(locale, { type: "conjunction" }).format(names); } catch { return names.join(", "); }
}
/** The server's note as one quiet line: no full stop at the end. */
const oneLine = (note: string) => note.replace(/\.\s*$/, "");

/** The surface itself (no trigger): used by the pill below and drawn on its own in the tests. Selection is shown ONE way: the ring. */
export function LookPanel({ caps, choice, ctx, planName, onChange, onDone, t, locale = "en", experimental }: LookPickerProps & { onDone: () => void; t: T; locale?: string }) {
  const list = tiles(caps, ctx);
  const chosen = optionOf(caps, choice.look) ?? list[0].option;
  const picked = Array.isArray(choice.cast) ? choice.cast : [];
  const cast = chosen.cast ? caps.cast : null;
  const members = cast ? castGroups(cast, setCast(choice, caps)).flat() : [];   // R538: a set shows its own characters only
  const setTitle = setOf(choice, caps) ? caps.sets?.find((s) => s.id === setOf(choice, caps))?.castTitle : undefined;
  const [tileFocus, setTileFocus] = useState(chosen.id);
  const [faceFocus, setFaceFocus] = useState<string>(picked[0] ?? members[0]?.id ?? "");
  const tabFace = members.some((m) => m.id === faceFocus) ? faceFocus : picked[0] ?? members[0]?.id;   // the cast's one tab stop
  const full = castFull(choice, caps);
  const names = picked.flatMap((id) => cast?.members.find((m) => m.id === id)?.name ?? []);
  // one text slot under the faces: none chosen means we cast it
  const castLine = !cast ? null : names.length === 0 ? t("create.pick_cast_none", { max: cast.max }) : names.length === 1 || !isConversation(choice, caps) ? t("create.pick_cast_one", { name: listOf(names, locale) }) : t("create.pick_cast_talk", { names: listOf(names, locale) });
  const extras = chosen.extras.filter((x) => x.available);
  const expLabel = experimentalLabel(experimental, t("create.experimental"));
  const expLine = chosen.id === "auto" || !LOOK_TAGS_SHOWN ? null : experimentalLine(chosen.id, chosen.label, experimental, (name) => t("create.experimental_note", { look: name }));   // R275: one calm line while an experimental look is chosen
  const pick = (id: string) => {
    const next = chooseLook(choice, id, caps, ctx);
    if (next !== choice) onChange(next);
    const o = optionOf(caps, next.look);
    if (next.look === id && o && !o.cast && !o.extras.some((x) => x.available) && !caps.ingredients?.looks.includes(o.id)) onDone();   // nothing more to decide for this look: pick and go
  };
  return (
    <div className="look-panel">
      <div className="opts-head"><h2 className="h2" id="look-title">{t("create.pill_look")}</h2><button type="button" className="icon-btn look-close" aria-label={t("gen.close")} onClick={onDone}><Icon name="close" size={20} /></button></div>
      <div className="look-tiles" role="radiogroup" aria-labelledby="look-title" data-count={list.length} onKeyDown={rove}>
        {list.map(({ option: o, state }) => {
          const on = o.id === chosen.id, off = state !== "ok", plan = state === "locked" ? planName(o.requires_plan) : null;
          // why it cannot be chosen takes the note's place: the plan it needs, or what is attached
          const reason = state === "photos" ? t("create.pick_not_photos") : state === "deck" ? t("create.pick_not_deck") : state === "locked" ? (plan ? t("create.pick_plan", { plan }) : t("create.plan_locked")) : null;
          const note = reason ?? (o.note ? oneLine(o.note) : null);
          return (
            <button key={o.id} type="button" role="radio" data-rove data-look={o.id} data-state={state} aria-checked={on} aria-disabled={off || undefined} tabIndex={o.id === tileFocus ? 0 : -1}
              className={`look-tile ${on ? "is-on" : ""} ${off ? "is-off" : ""}`} aria-describedby={note ? `look-note-${o.id}` : undefined}
              onFocus={() => setTileFocus(o.id)} onClick={() => { if (!off) pick(o.id); }}>
              <span className="look-pic">
                {o.id === "auto" || !o.preview ? <span className="look-ph" aria-hidden="true">{o.id === "auto" && <Icon name="sparkle" size={28} />}</span> : <img src={o.preview} alt="" decoding="async" />}
              </span>
              <span className="look-name">{o.id === "auto" ? t("create.look_auto") : o.label}{LOOK_TAGS_SHOWN && o.id !== "auto" && isExperimental(o.id, experimental) && <span className="plan-tag look-exp" data-testid={`exp-tag-${o.id}`}>{expLabel}</span>}</span>
              {note && <span className="look-note" id={`look-note-${o.id}`}>{state === "locked" && <Icon name="lock" size={12} />}{note}</span>}
            </button>
          );
        })}
      </div>

      {expLine && <p className="look-exp-line" data-testid="exp-line" role="status">{expLine}</p>}

      {cast && (
        <div className="look-cast" role="group" aria-label={t("create.pick_cast")} onKeyDown={rove}>
          <p className="label" aria-hidden="true">{setTitle ?? t("create.pick_cast")}</p>
          <div className="cast-row">
            {members.map((m) => {
              const on = picked.includes(m.id), dim = !on && full;
              return (
                <button key={m.id} type="button" data-rove data-face={m.id} aria-pressed={on} aria-disabled={dim || undefined} tabIndex={tabFace === m.id ? 0 : -1}
                  aria-label={[m.name, m.role].filter(Boolean).join(", ")} className={`face ${on ? "is-on" : ""} ${dim ? "is-dim" : ""}`}
                  onFocus={() => setFaceFocus(m.id)} onClick={() => { if (!dim) onChange(toggleCast(choice, m.id, caps)); }}>
                  <Face m={m} size={56} />
                  <span className="face-name">{m.name}</span>
                </button>
              );
            })}
          </div>
          <p className="look-line" role="status">{castLine}</p>
        </div>
      )}
      {caps.ingredients && ingredientsOf(choice, caps) && (   /* R359 TEMPORARY plain list (the one-sheet Create design replaces it): the ingredients, and the sketch style */
        <fieldset className="look-ingredients" data-testid="ingredients">
          <legend className="label">{caps.ingredients.title ?? "Ingredients"}</legend>
          {caps.ingredients.options.map((o) => {
            const now = ingredientsOf(choice, caps) ?? [], on = now.includes(o.id) || (o.lockedWithMedia && ctx.photos);
            return (
              <label key={o.id} className="opt-row" htmlFor={`look-ing-${o.id}`}>
                <span><span className="look-extra-name">{o.label}</span>{o.note && <span className="look-extra-note">{o.note}</span>}</span>
                <input id={`look-ing-${o.id}`} type="checkbox" checked={on} disabled={!o.available || (o.lockedWithMedia && ctx.photos)} onChange={() => onChange(toggleIngredient(choice, o.id, caps, ctx))} />
              </label>
            );
          })}
          {LOOK_TAGS_SHOWN && caps.ingredients.mixNote && (ingredientsOf(choice, caps) ?? []).includes("sketch") && (ingredientsOf(choice, caps) ?? []).length > 1 && <p className="look-exp-line" role="status">{caps.ingredients.mixNote}</p>}
        </fieldset>
      )}
      {caps.sketchStyles && showsSketchStyle(choice, caps) && (
        <div role="radiogroup" aria-label={caps.sketchStyles.title ?? "Sketch style"} className="look-sketch-style" data-testid="sketch-style">
          <p className="label" aria-hidden="true">{caps.sketchStyles.title}</p>
          {caps.sketchStyles.options.map((s) => (
            <button key={s.id} type="button" role="radio" aria-checked={(choice.sketch_style ?? caps.sketchStyles!.default) === s.id} className="look-tile" onClick={() => onChange(chooseSketchStyle(choice, s.id, caps))}>{s.label}</button>
          ))}
        </div>
      )}
      {extras.map((x) => (
        <label key={x.id} className="opt-row look-extra" htmlFor={`look-extra-${x.id}`}>
          <span><span className="look-extra-name">{x.label}</span>{x.note && <span className="look-extra-note" id={`look-extra-note-${x.id}`}>{x.note}</span>}</span>
          <input id={`look-extra-${x.id}`} type="checkbox" role="switch" className="vm-switch" aria-describedby={x.note ? `look-extra-note-${x.id}` : undefined} checked={choice.extras.includes(x.id)} onChange={() => onChange(toggleExtra(choice, x.id, caps))} />
        </label>
      ))}
    </div>
  );
}

/** The Look pill, the Characters pill (only for a look with a cast: never a fifth control) and the ONE surface both open. The Look pill says the look only, with a sparkle;
 *  the Characters pill says who explains it: the faces picked, or a sparkle when we choose. */
export default function LookPicker(props: LookPickerProps) {
  const { caps, choice } = props;
  const { t, locale } = useLocale();
  const [open, setOpen] = useState<null | "look" | "cast">(null);
  const root = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const castBtn = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const id = useId();
  const opener = useRef<"look" | "cast">("look");
  const close = useCallback(() => { setOpen(null); (opener.current === "cast" ? castBtn.current ?? btn.current : btn.current)?.focus(); }, []);
  useEffect(() => {
    if (!open) return;
    const down = (e: MouseEvent | TouchEvent) => { if (root.current && !root.current.contains(e.target as Node)) setOpen(null); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); close(); } };
    document.addEventListener("mousedown", down); document.addEventListener("touchstart", down); document.addEventListener("keydown", key, true);
    // from the Look pill the focus lands on the chosen tile; from the Characters pill on the cast (the face picked, or the first)
    (open === "cast" ? panel.current?.querySelector<HTMLElement>('[data-face][tabindex="0"]') : null)?.focus();
    if (open === "look") panel.current?.querySelector<HTMLElement>('[role="radio"][aria-checked="true"]')?.focus();
    return () => { document.removeEventListener("mousedown", down); document.removeEventListener("touchstart", down); document.removeEventListener("keydown", key, true); };
  }, [open, close]);
  // on a wide screen the surface opens under the card and may reach past the window, more so when Cartoon reveals its cast: bring it into view (a phone's sheet is fixed)
  useEffect(() => {
    if (!open) return;
    const still = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
    panel.current?.scrollIntoView?.({ block: "nearest", behavior: still ? "auto" : "smooth" });
  }, [open, choice.look]);
  const pill = pillOf(choice, caps);
  const chosen = optionOf(caps, choice.look);
  const hasCast = !!chosen?.cast && !!caps.cast;
  const label = choice.look === "auto" ? t("create.look_auto") : pill.label;
  const said = [label, ...choice.extras.flatMap((x) => chosen?.extras.find((e) => e.id === x)?.label ?? [])].filter(Boolean).join(", ");
  const castSaid = t("create.cast_a11y", { names: pill.names ? listOf(pill.faces.map((m) => m.name), locale) : t("create.look_auto") });
  const toggle = (which: "look" | "cast") => { opener.current = which; setOpen((v) => (v === which ? null : which)); };
  return (
    <div className="look-root" ref={root}>
      <button ref={btn} type="button" className="pill look-pill" aria-haspopup="dialog" aria-expanded={open === "look"} aria-controls={open ? id : undefined} aria-label={t("create.pick_a11y", { look: said })} onClick={() => toggle("look")}>
        <Icon name="sparkle" size={16} className="pill-glyph" />
        <span className="look-pill-v">{label}</span>
        <Icon name="chevdown" size={16} />
      </button>
      {hasCast && (
        <button ref={castBtn} type="button" className="pill cast-pill" aria-haspopup="dialog" aria-expanded={open === "cast"} aria-controls={open ? id : undefined} aria-label={castSaid} onClick={() => toggle("cast")}>
          {pill.faces.length > 0 ? <span className="look-pill-faces" aria-hidden="true">{pill.faces.map((m) => <Face key={m.id} m={m} size={22} />)}</span> : <Icon name="people" size={16} className="pill-glyph" />}
          <span className="cast-pill-v">{t("create.pill_cast")}</span>
          <Icon name="chevdown" size={16} />
        </button>
      )}
      {open && <div className="vm-pop-scrim" aria-hidden="true" onClick={close} />}
      {open && <div id={id} ref={panel} role="dialog" aria-label={t("create.pill_look")} className="vm-pop look-pop"><LookPanel {...props} onDone={close} t={t} locale={locale} /></div>}
    </div>
  );
}
