// R340: "This video will use N credits", shown after the first review in the place of the composer bar, with a bar that drains and then goes on by itself (docs/CREDIT_CONFIRM_R340.md).
// Not a dialog: nothing is blocked, focus is not moved, one polite announcement. A keyboard or screen reader person who reaches a button pauses it (focus within = more time, WCAG 2.2.1).
import { useEffect, useReducer, useRef, useState } from "react";
import type { ReactNode } from "react";
import "../../styles/credit-confirm.css";
import { APP_PATHS } from "../../lib/links";
import { CONFIRM_SECONDS, TICK_MS, TICK_REDUCED_MS, confirmReduce, confirmStart, drained, secondsLeft } from "../../lib/creditConfirm";
import type { ExtraScenes } from "../../lib/creditConfirm";

type T = (key: string, vars?: Record<string, string | number>) => string;
export type StartWhy = "timer" | "now" | "left";

export function prefersReducedMotion(): boolean {
  try { return typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches; } catch { return false; }
}

export interface CardAnswer { id: string; label: string }

export function CreditConfirm({ credits, extra, seconds = CONFIRM_SECONDS, reducedMotion, waiting = false, answers, onAnswer, t, onStart, onCancel, children, title: titleText }: {
  credits: number; extra?: ExtraScenes | null; seconds?: number; reducedMotion?: boolean; t: T; onStart: (why: StartWhy) => void; onCancel: () => void;
  /** docs/CLIP_SHORTS.md: the card's own sentence ("Your shorts will use N credits"); absent = "This video will use N credits". */
  title?: string;
  /** AI flow slice 7 (docs/SCRIPT_MODE.md): a question is waiting for its answer ("Use your text as written?"): the countdown does not run and Start now waits too, so the
   *  creator's text is never rewritten because time ran out. Answered: the countdown starts from the full time. */
  waiting?: boolean;
  /** Slice 7: the answers of the waiting question, drawn as the card's own buttons in place of Pause and Start now (the last one is the filled one, as in an alert). */
  answers?: CardAnswer[]; onAnswer?: (id: string) => void;
  /** AI flow slice 5: the quiet "We understood" lines (UnderstoodLines), between the bar and the buttons. Inside the card, so reaching its Use button pauses the countdown like any other. */
  children?: ReactNode;
}) {
  const reduced = reducedMotion ?? prefersReducedMotion();
  const [s, dispatch] = useReducer(confirmReduce, seconds, confirmStart);
  const [held, setHeld] = useState(false);          // the person pressed Pause (it stays paused until Resume)
  const root = useRef<HTMLDivElement>(null);
  const settled = useRef(false);

  // slice 7: while a question waits the card is paused; the answer starts the countdown
  useEffect(() => { dispatch({ type: waiting ? "pause" : "resume" }); }, [waiting]);

  // the clock: real elapsed time per tick (a throttled background timer cannot make it late), once a second under reduced motion
  useEffect(() => {
    if (s.phase !== "counting") return;
    const step = reduced ? TICK_REDUCED_MS : TICK_MS;
    let last = Date.now();
    const id = setInterval(() => { const now = Date.now(); dispatch({ type: "tick", dtMs: now - last }); last = now; }, step);
    return () => clearInterval(id);
  }, [s.phase, reduced]);

  // leaving the page while it runs: start right away (the video is never lost, and nobody is watching a countdown)
  useEffect(() => {
    const gone = () => { if (document.visibilityState === "hidden") dispatch({ type: "left" }); };
    document.addEventListener("visibilitychange", gone);
    window.addEventListener("pagehide", gone);
    return () => { document.removeEventListener("visibilitychange", gone); window.removeEventListener("pagehide", gone); };
  }, []);

  useEffect(() => {
    if (settled.current) return;
    if (s.phase === "started") { settled.current = true; onStart(s.why ?? "timer"); }
    else if (s.phase === "cancelled") { settled.current = true; onCancel(); }
  }, [s.phase]); // eslint-disable-line react-hooks/exhaustive-deps

  const n = secondsLeft(s);
  const paused = s.phase === "paused";
  const title = titleText ?? t("create.confirm_title", { n: credits });
  return (
    <div ref={root} className="credit-confirm" role="group" aria-label={title} data-testid="credit-confirm" data-phase={s.phase} data-reduced={reduced ? "1" : undefined}
      onFocusCapture={() => { if (!held) dispatch({ type: "pause" }); }}
      onBlurCapture={(e) => { if (!held && !waiting && !root.current?.contains(e.relatedTarget as Node | null)) dispatch({ type: "resume" }); }}
      onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); dispatch({ type: "cancel" }); } }}>
      <div className="cc-main">
        <p className="cc-title" role="status"><span className="cc-count" key={credits}>{title}</span><span className="sr-only-vmk"> {t("create.confirm_sr_hint", { n: seconds })}</span></p>
        {extra && <p className="cc-extra" data-testid="cc-extra">{t("create.confirm_extra", { base: Math.max(0, credits - extra.credits), extra: extra.credits })}{extra.refundIfNone && <> {t("create.confirm_extra_refund")}</>}</p>}
        <p className="cc-sub" aria-hidden="true" data-testid="cc-sub">{waiting ? t(answers?.length === 1 ? "create.confirm_one_way" : "create.confirm_choose") : paused ? t("create.confirm_paused") : t("create.confirm_starts_in", { n })}</p>
      </div>
      {!reduced && !waiting && <div className="cc-bar" aria-hidden="true" data-testid="cc-bar"><span style={{ transform: `scaleX(${drained(s).toFixed(3)})` }} /></div>}
      {children}
      <div className={`cc-actions${waiting && answers?.length ? " is-asking" : ""}`} {...(waiting && answers?.length ? { role: "group", "aria-labelledby": "cc-question" } : {})}>
        <button type="button" className="btn btn-line btn-sm cc-cancel" onClick={() => dispatch({ type: "cancel" })}>{t("create.confirm_cancel")}</button>
        {waiting && (answers ?? []).map((a, i, all) => (
          <button key={a.id} type="button" className={`btn btn-sm cc-answer ${i === all.length - 1 ? "btn-primary" : "btn-line"}`} data-testid={`understood-answer-${a.id}`} onClick={() => onAnswer?.(a.id)}>{a.label}</button>
        ))}
        {!waiting && <button type="button" className="btn btn-sm cc-pause" aria-pressed={held} onClick={() => { const next = !held; setHeld(next); dispatch({ type: next ? "pause" : "resume" }); }}>{held ? t("create.confirm_resume") : t("create.confirm_pause")}</button>}
        {!waiting && <button type="button" className="btn btn-primary btn-sm" onClick={() => dispatch({ type: "now" })}>{t("create.confirm_start_now")}</button>}
      </div>
    </div>
  );
}

/** Not enough credits: decided by the review, before any work. The request stays as the person wrote it. */
export function CreditShort({ needed, balance, t, onEdit, editLabel, body }: { needed: number; balance: number; t: T; onEdit: () => void; /** docs/MAKE_ANOTHER.md: the watch page's own words */ editLabel?: string; body?: string }) {
  return (
    <div className="credit-confirm is-short" role="group" aria-label={t("create.confirm_short_title", { needed, balance })} data-testid="credit-short">
      <div className="cc-main">
        <p className="cc-title" role="status">{t("create.confirm_short_title", { needed, balance })}</p>
        <p className="cc-sub">{body ?? t("create.confirm_short_body")}</p>
      </div>
      <div className="cc-actions">
        <button type="button" className="btn btn-line btn-sm" onClick={onEdit}>{editLabel ?? t("create.confirm_short_edit")}</button>
        <a className="btn btn-primary btn-sm" href={APP_PATHS.credits}>{t("cx.get_credits")}</a>
      </div>
    </div>
  );
}
