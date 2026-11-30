/** How many photos one video may take FOR THIS ACCOUNT (R230, docs/MANY_PHOTOS_2026-11-29.md): the server decides, the app follows. It is `plan_max_photos` of GET .../capabilities
 *  (the plan's cap, or the technical maximum for an unlimited account), never above `max_photos` (the technical maximum). Until the capabilities are known, and for a server that says
 *  nothing, it is the technical maximum (500). One value for the whole page: the composer, My media and the request body all read it here. */
export const DEFAULT_MAX_PHOTOS = 500;   // R241: the technical maximum (it was 100): no build holds a fixed 100; the server refuses honestly what the plan does not allow
let limit = DEFAULT_MAX_PHOTOS;

/** The limit from the two numbers of the capabilities answer (pure). A missing or invalid number is "not said". */
export function photoLimitOf(maxPhotos?: unknown, planMaxPhotos?: unknown): number {
  const ok = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v) && v >= 1;
  const tech = ok(maxPhotos) ? Math.floor(maxPhotos) : DEFAULT_MAX_PHOTOS;
  const plan = ok(planMaxPhotos) ? Math.floor(planMaxPhotos) : tech;
  return Math.max(1, Math.min(tech, plan));
}
export const maxVideoPhotos = (): number => limit;
export function setPhotoLimit(maxPhotos?: unknown, planMaxPhotos?: unknown): number { limit = photoLimitOf(maxPhotos, planMaxPhotos); return limit; }
/** "84 of 200" once the person is within a fifth of the limit, else just the count: the counter stays quiet until it matters. */
export const nearLimit = (n: number, max: number = limit): boolean => n > 0 && n >= Math.floor(max * 0.8);
