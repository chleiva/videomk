// R283 Auto length on the web (docs/AUTO_LENGTH_2026-11-30.md): the length choice "Auto" next to the presets. The server picks the number (the quote answers `auto`); the page only decides
// whether to offer it, whether it is the choice now, and what it says. Pure, tested in autoLength.test.ts.
import type { Capabilities } from "./create";
import { getLocale, withUnit } from "./i18n";
import type { AutoQuote, Quote } from "./quote";

/** Offered only where the server says so (`lengths.auto`, the knob `auto_length_on`) AND the quote exists (Auto has no number without it). An older server has no field: hidden. */
export const autoOffered = (c: Pick<Capabilities, "lengths">, quoteOn: boolean): boolean => c.lengths.auto === true && quoteOn;

/** Auto is the default when something is attached (a photo or a video); with nothing attached the preset the person had stays. A choice made by hand (`pick`) always wins. */
export const autoSelected = (offered: boolean, pick: boolean | null, attached: number): boolean => offered && (pick ?? attached > 0);

/** The minutes the rest of the page works with: Auto's number once the server said it (the last good answer stays while a new one is on its way), else the form's own length. */
export const autoMinutes = (on: boolean, quote: Quote | null, fallback: number): number => (on && quote?.auto ? quote.auto.minutes : fallback);

/** The line under the pills while Auto is chosen: what it does, or the one thing that held it back. English and Spanish live in the catalogue (`create.length_auto_*`). */
export function autoNoteKey(a: AutoQuote | null): { key: string; withLength: boolean } {
  if (a?.reason === "asked") return { key: "create.length_auto_asked", withLength: true };
  if (a?.cappedBy === "balance") return { key: "create.length_auto_balance", withLength: false };
  if (a?.cappedBy === "plan") return { key: "create.length_auto_plan", withLength: true };
  return { key: "create.length_auto_note", withLength: false };
}

/** What the Length pill says while Auto is chosen: "Auto · about 2 min" once the server's number is in (the last good one stays while a new one is on its way), plain "Auto" before it. null: not Auto. */
export function autoPill(on: boolean, quote: Quote | null): { key: "create.length_auto" | "create.length_auto_about"; minutes?: number } | null {
  if (!on) return null;
  return quote?.auto ? { key: "create.length_auto_about", minutes: quote.auto.minutes } : { key: "create.length_auto" };
}

/** A length as Auto names it: "45 s", "2 min", and "2:15 min" between whole minutes (the server's steps are 5 s and 15 s, so one decimal would be wrong: 2.25 is not 2.3). */
export function autoLengthLabel(minutes: number): string {
  const s = Math.round(minutes * 60);
  if (s < 60) return withUnit(s, "s");
  const loc = getLocale();
  if (s % 60 !== 0 && (loc === "ko" || loc === "ja")) return withUnit(Math.floor(s / 60), "min", loc) + (loc === "ko" ? " " : "") + withUnit(s % 60, "s", loc);   // 2분 15초 / 2分15秒
  return s % 60 === 0 ? withUnit(s / 60, "min") : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")} min`;
}
