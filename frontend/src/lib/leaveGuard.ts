// One "Leave site?" guard for the whole app. A page that is about to navigate ON PURPOSE (a video was started) calls `allowLeave()` first:
// from then on no guard asks, so the browser can never block the move and leave the card on "Starting your video…" (R368).
let allowed = false;

export function allowLeave(): void { allowed = true; }
export function resetLeave(): void { allowed = false; }   // tests, and a page that stays after all
export function leaveAllowed(): boolean { return allowed; }

/** Adds a beforeunload guard that asks only while `active()` is true and leaving was not allowed. Returns the remover. */
export function addLeaveGuard(active: () => boolean = () => true): () => void {
  const warn = (e: BeforeUnloadEvent) => { if (allowed || !active()) return; e.preventDefault(); e.returnValue = ""; };
  window.addEventListener("beforeunload", warn);
  return () => window.removeEventListener("beforeunload", warn);
}
