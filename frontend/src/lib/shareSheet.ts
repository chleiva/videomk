// The share sheet's logic (R349, docs/SHARE_LINK_R349.md): three choices (Share link, Share video file, Download), and for the link the stages "checking", "off", "creating", "on", "turn off?",
// "turning off" and a failure that keeps where the person was. Pure, tested in shareSheet.test.ts; the network is lib/share.ts. The twin of iOS ShareLinkModel and Android ShareLinkFlow.
import type { ShareResult, ShareState } from "./share";

export type ShareChoice = "link" | "file" | "download";

export type LinkStage =
  | { k: "loading" }
  | { k: "off"; wasOn: boolean }                    // wasOn: the person turned a link off in this sheet ("Create new link" instead of "Create link")
  | { k: "creating" }
  | { k: "on"; url: string }
  | { k: "confirmOff"; url: string }
  | { k: "turningOff"; url: string }
  | { k: "failed"; why: "load" | "create" | "turnoff" | "not_ready"; back: LinkStage };

/** The choices on offer, in order. The link is first (the default, recommended) and only offered where the share service exists; Download is the owner's own. */
export function choicesFor(o: { linkAvailable: boolean; owner: boolean }): ShareChoice[] {
  return [...(o.linkAvailable ? ["link" as const] : []), "file" as const, ...(o.owner ? ["download" as const] : [])];
}
export const defaultChoice = (c: ShareChoice[]): ShareChoice => c[0];

/** What the link looks like when the sheet opens, from the server's answer. */
export function stageFromLoad(r: ShareResult): LinkStage {
  if (!r.ok) return { k: "failed", why: "load", back: { k: "off", wasOn: false } };
  return stageFromState(r.state);
}
export const stageFromState = (s: ShareState): LinkStage => (s.shared ? { k: "on", url: s.url } : { k: "off", wasOn: false });

/** Tap on Create link: only from "off". The warning is on screen in that stage (the view shows it in every stage), and the call carries `notice`. */
export const startCreate = (s: LinkStage): LinkStage => (s.k === "off" ? { k: "creating" } : s);
export function finishCreate(s: LinkStage, r: ShareResult): LinkStage {
  if (s.k !== "creating") return s;
  if (r.ok && r.state.shared) return { k: "on", url: r.state.url };
  return { k: "failed", why: !r.ok && r.kind === "not_ready" ? "not_ready" : "create", back: { k: "off", wasOn: false } };
}

/** "Turn off link" asks once (with a way back that is just as easy); nothing is revoked until the second tap. */
export const askTurnOff = (s: LinkStage): LinkStage => (s.k === "on" ? { k: "confirmOff", url: s.url } : s);
export const keepOn = (s: LinkStage): LinkStage => (s.k === "confirmOff" ? { k: "on", url: s.url } : s);
export const startTurnOff = (s: LinkStage): LinkStage => (s.k === "confirmOff" ? { k: "turningOff", url: s.url } : s);
export function finishTurnOff(s: LinkStage, r: ShareResult): LinkStage {
  if (s.k !== "turningOff") return s;
  return r.ok ? { k: "off", wasOn: true } : { k: "failed", why: "turnoff", back: { k: "on", url: s.url } };   // a failed turn-off says so and leaves the link shown as ON: never pretend it is off
}
/** "Try again" / dismissing a failure: back to where the person was. */
export const dismissFailure = (s: LinkStage): LinkStage => (s.k === "failed" ? s.back : s);

/** The words under the choice's name. */
export const hintKey = (c: ShareChoice) => `share.opt_${c}_hint`;
export const stageStatusKey = (s: LinkStage): string | null =>
  s.k === "on" || s.k === "confirmOff" || s.k === "turningOff" ? "share.status_on" : s.k === "off" ? "share.status_off" : null;
