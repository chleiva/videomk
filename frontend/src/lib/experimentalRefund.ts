// R277 (docs/EXPERIMENTAL_REFUND_ONCE_2026-11-30.md): the one-time goodwill refund of an experimental video. The server decides everything (the knob, the 14 days, whether this account used
// its one refund); this file reads what it says and draws one calm row in the video's details. There is no new route: the refund is `POST .../videos/{id}/cancel` with {"action":"experimental_refund"}.
/** `capabilities.experimental.refund`: absent while the switch is off. `used` is set once this account took its one refund. */
export interface RefundCaps { days: number; used: { at: string; credits: number } | null }
/** The video record's `experimental_refund` (list and single video): an offer for this video, or the fact that it was refunded. */
/** R412: an offer always names the experimental feature(s) the video really used (`features` ids, `names` and the two texts, all from the server in the request language); no names, no offer. */
export type VideoRefund = { state: "offer"; credits: number; until?: string; features: string[]; names: string; body: string; confirmBody: string } | { state: "refunded"; credits: number; at: string; features?: string[] };
/** What the details show: the offer row, the "used on {date}" line, or nothing. */
export type RefundView = { kind: "offer"; credits: number; names: string; body: string; confirmBody: string } | { kind: "used"; at: string } | null;

const posInt = (v: unknown): number | undefined => (typeof v === "number" && Number.isFinite(v) && v > 0 ? Math.floor(v) : undefined);
const iso = (v: unknown): string | undefined => (typeof v === "string" && /^\d{4}-\d{2}-\d{2}T/.test(v) ? v.slice(0, 40) : undefined);

export function parseRefundCaps(raw: unknown): RefundCaps | undefined {
  const r = raw as any;
  if (!r || typeof r !== "object") return undefined;
  const days = posInt(r.days) ?? 14;
  const u = r.used;
  const used = u && typeof u === "object" && iso(u.at) ? { at: iso(u.at) as string, credits: posInt(u.credits) ?? 0 } : null;
  return { days, used };
}

export function parseVideoRefund(raw: unknown): VideoRefund | undefined {
  const r = raw as any;
  if (!r || typeof r !== "object") return undefined;
  const credits = posInt(r.credits);
  const features = Array.isArray(r.features) ? r.features.filter((x: unknown): x is string => typeof x === "string" && x.length > 0 && x.length < 40).slice(0, 8) : [];
  const text = (v: unknown): string | undefined => (typeof v === "string" && v.trim().length > 0 ? v.slice(0, 600) : undefined);
  if (r.state === "offer" && credits) {
    const names = text(r.names), body = text(r.body), confirmBody = text(r.confirm_body);
    if (!features.length || !names || !body || !confirmBody) return undefined;   // R412: an offer that does not name the feature is never shown (an older server, a broken answer)
    return { state: "offer", credits, ...(iso(r.until) ? { until: iso(r.until) } : {}), features, names: names.slice(0, 200), body, confirmBody };
  }
  if (r.state === "refunded" && iso(r.at)) return { state: "refunded", credits: credits ?? 0, at: iso(r.at) as string, ...(features.length ? { features } : {}) };
  return undefined;
}

/** One rule for the row. Nothing unless the video is experimental AND the server sent the refund block (the switch is on).
 *  The account already used its refund: the "used on {date}" line (this video's own date when it is the refunded one). Else, an offer only while the server still offers THIS video. */
export function refundView(experimental: boolean, caps: RefundCaps | undefined, video: VideoRefund | undefined): RefundView {
  if (!experimental || !caps) return null;
  if (video?.state === "refunded") return { kind: "used", at: video.at };
  if (caps.used) return { kind: "used", at: caps.used.at };
  if (video?.state === "offer") return { kind: "offer", credits: video.credits, names: video.names, body: video.body, confirmBody: video.confirmBody };
  return null;
}

export type RefundOutcome = { ok: true; credits: number; at: string | null; message?: string } | { ok: false; kind: "used" | "gone" | "unavailable" | "error"; message?: string; at?: string };
/** What POST answered. 200 (also "already: true" for a second tap of the same video) is success. 409 `already_used` means another video used it (the row turns into the "used" line). */
export function refundOutcome(status: number, body: any): RefundOutcome {
  const message = typeof body?.message === "string" ? body.message : undefined;
  if (status === 200 && body?.ok === true) return { ok: true, credits: posInt(body.credits) ?? 0, at: iso(body.at) ?? null, ...(message ? { message } : {}) };
  if (status === 409 && body?.code === "already_used") return { ok: false, kind: "used", message };
  if (status === 404 && body?.code === "not_found") return { ok: false, kind: "gone", message };
  if (status === 409 || status === 403 || status === 404 || status === 405) return { ok: false, kind: "unavailable", message };
  return { ok: false, kind: "error", message };
}

// ---------------------------------------------------------------- the line under the picker in Create (once the refund is used)
export const REFUND_LINE_KEY = "vmk_xref_line";
/** The line shows the first few times Cartoon is chosen after the refund was used, then stays quiet (the person was told). */
export const REFUND_LINE_SHOWS = 3;
export function refundLineSeen(): number { try { return Math.max(0, parseInt(localStorage.getItem(REFUND_LINE_KEY) || "0", 10) || 0); } catch { return 0; } }
export function noteRefundLineSeen(): void { try { localStorage.setItem(REFUND_LINE_KEY, String(refundLineSeen() + 1)); } catch { /* private mode: the line shows again next visit */ } }
/** True while the "used" line should show under the picker: an experimental look is chosen, the account used its refund, and it has been shown fewer than `REFUND_LINE_SHOWS` times. */
export const showRefundLine = (experimental: boolean, caps: RefundCaps | undefined, seen: number): boolean => experimental && !!caps?.used && seen < REFUND_LINE_SHOWS;
