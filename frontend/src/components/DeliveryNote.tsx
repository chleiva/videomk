// AI flow slice 5 (docs/UNDERSTOOD_LINES.md): "What we did with your request" on a finished video, from the delivery record (`GET video` `delivery`, lib/understood.ts).
// Made exactly as asked: ONE calm line ("Made as you asked"); the details open on a tap. Something adapted or not available: the lines are open, what changed first.
// A video without a record (made before this, the knob off) draws nothing: the caller passes null and this is not rendered.
import { useId, useState } from "react";
import "../styles/understood.css";
import { PIcon } from "./PlayerIcons";
import type { DeliveryRow, DeliveryView } from "../lib/understood";

type T = (key: string, vars?: Record<string, string | number>) => string;

const S = { fill: "none", stroke: "currentColor", strokeWidth: 1.8, strokeLinecap: "round", strokeLinejoin: "round" } as const;
/** Adapted: two arrows that pass each other (one thing became another). Not available: a circle with a bar. Drawn like PlayerIcons (24x24, stroke 1.8, round). */
function Mark({ status }: { status: DeliveryRow["status"] }) {
  if (status === "applied") return <PIcon name="check" size={18} />;
  if (status === "not_checked" || status === "ignored") return <PIcon name="info" size={18} />;
  return (
    <svg aria-hidden="true" focusable="false" viewBox="0 0 24 24" width={18} height={18}>
      {status === "adapted" ? <path {...S} d="M4 8.5h14m0 0-3.5-3.5M18 8.5 14.5 12M20 15.5H6m0 0 3.5-3.5M6 15.5 9.5 19" /> : <path {...S} d="M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM8 12h8" />}
    </svg>
  );
}

export default function DeliveryNote({ view, t }: { view: DeliveryView; t: T }) {
  const [open, setOpen] = useState(view.state === "adapted");
  const id = useId();
  const adapted = view.state === "adapted";
  return (
    <section className="did" data-state={view.state} data-testid="delivery-note" aria-labelledby={`${id}-h`}>
      <h2 className="eyebrow did-title" id={`${id}-h`}>{t("watch.did_title")}</h2>
      <button type="button" className="did-summary" aria-expanded={open} aria-controls={`${id}-l`} data-testid="delivery-toggle" onClick={() => setOpen((o) => !o)}>
        <span className="did-mark" aria-hidden="true"><Mark status={adapted ? "adapted" : "applied"} /></span>
        <span className="did-summary-text">{t(adapted ? "watch.did_adapted" : "watch.did_as_asked")}</span>
        <span className="did-chevron" aria-hidden="true"><PIcon name="chevron" size={18} /></span>
      </button>
      <ul id={`${id}-l`} className="did-list" role="list" hidden={!open}>
        {view.rows.map((r, i) => (
          <li key={i} className={`did-row is-${r.status}`} data-status={r.status}>
            <span className="did-mark" aria-hidden="true"><Mark status={r.status} /></span>
            <span className="did-body">
              <span className="did-row-title"><span className="sr-only-vmk">{t(`watch.did_st.${r.status}`)}: </span>{r.title}</span>
              {r.line && <span className="did-row-line">{r.line}</span>}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
