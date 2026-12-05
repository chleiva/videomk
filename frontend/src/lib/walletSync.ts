// R552: ONE live balance on every web surface. The sidebar card, the Create screen and the "You need N credits and have M" screen all read GET .../wallet, but the sidebar read it once when the page opened and
// never again, so a balance that changed afterwards (a plan renewed or lapsed, a video that took credits, a refusal) showed the old number next to the server's answer. Every surface now asks again when the
// tab comes back, on a slow timer while it is visible, and whenever something announces that the balance may have changed (a refusal, a plan change, a purchase).
export const WALLET_EVENT = "vmk-wallet-changed";
export const WALLET_POLL_MS = 60_000;

/** Tell every surface to read the wallet again (after a refusal for credits, a plan change, a purchase, a spend). */
export function walletChanged(): void {
  try { window.dispatchEvent(new Event(WALLET_EVENT)); } catch { /* no window (a test of pure code) */ }
}

/** Calls `refresh` when the balance may have changed: the announcement above, the tab or window coming back, and every `every` ms while the tab is visible. Returns the cleanup. */
export function watchWallet(refresh: () => void, every: number = WALLET_POLL_MS): () => void {
  const visible = () => typeof document === "undefined" || document.visibilityState !== "hidden";
  const now = () => { if (visible()) refresh(); };
  window.addEventListener(WALLET_EVENT, refresh);
  window.addEventListener("focus", now);
  document.addEventListener("visibilitychange", now);
  const id = window.setInterval(now, every);
  return () => {
    window.removeEventListener(WALLET_EVENT, refresh);
    window.removeEventListener("focus", now);
    document.removeEventListener("visibilitychange", now);
    window.clearInterval(id);
  };
}
