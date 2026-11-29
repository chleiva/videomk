// R218: the one line about Create's options when they are loading again or could not be loaded: the true reason in plain words (en + es), and Try again as a real button (48 px target).
// It is drawn without a live region of its own: the page keeps ONE polite status region (`SpokenCaps`) that says a failure once, so the line flipping between the sentence and
// "Loading options…" during the quiet tries is not read out every half minute.
import { Spinner } from "../ui";
import type { CapsNotice } from "../../lib/capsLoad";

type T = (k: string, p?: Record<string, string | number>) => string;

export default function CapsLine({ notice, t, onTryAgain }: { notice: CapsNotice; t: T; onTryAgain: () => void }) {
  return (
    <div className={`caps-line caps-${notice.phase}`} data-caps={notice.phase} data-problem={notice.problem}>
      {notice.phase === "loading" && <Spinner />}
      <span className="caps-text">{t(notice.key)}</span>
      {notice.tryAgain && <button type="button" className="caps-retry" onClick={onTryAgain}>{t("create.caps_try_again")}</button>}
    </div>
  );
}

/** What the polite status region says: the sentence of a failure the first time it appears (or when the reason changes), never "Loading options…" and never the same sentence twice in a row; empty again once the line is gone. */
export function spokenCaps(prev: string, notice: CapsNotice | null, t: T): string {
  if (!notice) return "";
  if (notice.phase !== "failed") return prev;   // the quiet tries: keep what was said, do not repeat it
  return t(notice.key);
}

/** The polite status region: ALWAYS in the page (a live region must exist before its text changes to be announced). */
export function SpokenCaps({ text }: { text: string }) {
  return <div className="sr-only-vmk" role="status" aria-live="polite" data-caps-spoken="">{text}</div>;
}
