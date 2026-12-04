// AI flow slice 5 (docs/UNDERSTOOD_LINES.md): the quiet "We understood" lines, shown with the credit confirmation after the review. At most four short lines the server worded
// (lib/understood.ts). Nobody has to reply: they are text, except the one offer ("Make it for TikTok (9:16)?"), whose Use changes the form and reviews again.
// Not a dialog and not a live region of its own: the composer's one polite status region says the lines once (`spokenUnderstood`).
import "../../styles/understood.css";
import { PIcon } from "../PlayerIcons";
import { AIcon } from "./icons";
import type { AskAnswer, UnderstoodLine } from "../../lib/understood";

type T = (key: string, vars?: Record<string, string | number>) => string;

const MARK: Record<UnderstoodLine["kind"], { icon: string; app?: boolean }> = {
  applied: { icon: "check" }, noted: { icon: "check" }, setting: { icon: "sliders" }, not_available: { icon: "info" }, offer: { icon: "sparkle", app: true }, ask: { icon: "sparkle", app: true },
};

/** Slice 7 (docs/SCRIPT_MODE.md): the one question ("Use your text as written?") and its two answers as a pair of buttons under it. The first is the filled choice, the second quiet. */
function Ask({ line, onAnswer }: { line: UnderstoodLine; onAnswer?: (id: AskAnswer["id"]) => void }) {
  return (
    <span className="understood-question">
      <span className="understood-text" id={`uq-${line.code}`}>{line.line}</span>
      <span className="understood-answers" role="group" aria-labelledby={`uq-${line.code}`}>
        {(line.answers ?? []).map((a, i) => (
          <button key={a.id} type="button" className={`understood-answer${i === 0 ? " is-first" : ""}`} data-testid={`understood-answer-${a.id}`} onClick={() => onAnswer?.(a.id)}>{a.label}</button>
        ))}
      </span>
    </span>
  );
}

export function UnderstoodLines({ lines, t, onUse, onAnswer }: { lines: UnderstoodLine[]; t: T; onUse?: (line: UnderstoodLine) => void; onAnswer?: (id: AskAnswer["id"]) => void }) {
  if (!lines.length) return null;
  return (
    <div className="understood" role="group" aria-label={t("create.understood_title")} data-testid="understood">
      <p className="understood-title" aria-hidden="true">{t("create.understood_title")}</p>
      <ul className="understood-list" role="list">
        {lines.map((l) => (
          <li key={l.code} className={`understood-line is-${l.kind}`} data-code={l.code} data-source={l.source}>
            <span className="understood-mark" aria-hidden="true">{MARK[l.kind].app ? <AIcon name={MARK[l.kind].icon} size={16} /> : <PIcon name={MARK[l.kind].icon} size={16} />}</span>
            {l.kind === "ask" ? <Ask line={l} onAnswer={onAnswer} /> : l.kind === "offer" && onUse ? (
              <span className="understood-ask">
                <span className="understood-text">{l.line}</span>
                <button type="button" className="understood-use" data-testid="understood-use" onClick={() => onUse(l)}>{l.action}</button>
              </span>
            ) : <span className="understood-text">{l.line}</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** What the polite status region says when the lines appear: "We understood: No music. No captions." ('' for none). */
export function spokenUnderstood(lines: UnderstoodLine[], t: T): string {
  return lines.length ? t("create.understood_a11y", { lines: lines.map((l) => (/[.?!]$/.test(l.line) ? l.line : `${l.line}.`)).join(" ") }) : "";
}
