// AI flow slice 5 (docs/UNDERSTOOD_LINES.md): the quiet "We understood" lines, shown with the credit confirmation after the review. At most four short lines the server worded
// (lib/understood.ts). Nobody has to reply: they are text, except the one offer ("Make it for TikTok (9:16)?"), whose Use changes the form and reviews again, and slice 7's one
// question ("Use your text as written?"), whose two answers are the card's own buttons while it waits (CreditConfirm `answers`).
// Not a dialog and not a live region of its own: the composer's one polite status region says the lines once (`spokenUnderstood`).
import "../../styles/understood.css";
import { PIcon } from "../PlayerIcons";
import { AIcon } from "./icons";
import type { UnderstoodLine } from "../../lib/understood";

type T = (key: string, vars?: Record<string, string | number>) => string;

const MARK: Record<UnderstoodLine["kind"], { icon: string; app?: boolean }> = {
  applied: { icon: "check" }, noted: { icon: "check" }, setting: { icon: "sliders" }, not_available: { icon: "info" }, offer: { icon: "sparkle", app: true }, ask: { icon: "sparkle", app: true },
};

export function UnderstoodLines({ lines, t, onUse }: { lines: UnderstoodLine[]; t: T; onUse?: (line: UnderstoodLine) => void }) {
  if (!lines.length) return null;
  const onlyAsk = lines.every((l) => l.kind === "ask");   // slice 7: a question alone is not something "we understood": no caption over it (the group keeps its name)
  return (
    <div className="understood" role="group" aria-label={t("create.understood_title")} data-testid="understood">
      {!onlyAsk && <p className="understood-title" aria-hidden="true">{t("create.understood_title")}</p>}
      <ul className="understood-list" role="list">
        {lines.map((l) => (
          <li key={l.code} className={`understood-line is-${l.kind}`} data-code={l.code} data-source={l.source}>
            <span className="understood-mark" aria-hidden="true">{MARK[l.kind].app ? <AIcon name={MARK[l.kind].icon} size={16} /> : <PIcon name={MARK[l.kind].icon} size={16} />}</span>
            {l.answers?.length ? <span className="understood-text" id="cc-question">{l.line}</span> : l.kind === "offer" && onUse ? (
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
