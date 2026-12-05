import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { WALLET_EVENT, walletChanged, watchWallet } from "./walletSync";

// Node has no DOM here (the repo's tests do not use jsdom): a window and a document that are plain event targets.
const g = globalThis as any;

describe("R552: every web surface reads the live balance again", () => {
  beforeEach(() => {
    const win = new EventTarget() as any;
    win.setInterval = (f: () => void, ms: number) => setInterval(f, ms);
    win.clearInterval = (id: any) => clearInterval(id);
    const doc = new EventTarget() as any;
    doc.visibilityState = "visible";
    g.window = win;
    g.document = doc;
  });
  afterEach(() => { vi.useRealTimers(); delete g.window; delete g.document; });

  it("refreshes when something announces a change (a refusal for credits, a plan change)", () => {
    const refresh = vi.fn();
    const off = watchWallet(refresh, 60_000);
    walletChanged();
    expect(refresh).toHaveBeenCalledTimes(1);
    off();
    walletChanged();
    expect(refresh).toHaveBeenCalledTimes(1);
  });

  it("refreshes when the tab comes back and on the slow timer while visible, never while hidden", () => {
    vi.useFakeTimers();
    const refresh = vi.fn();
    const off = watchWallet(refresh, 60_000);
    g.window.dispatchEvent(new Event("focus"));
    expect(refresh).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(60_000);
    expect(refresh).toHaveBeenCalledTimes(2);
    g.document.visibilityState = "hidden";
    vi.advanceTimersByTime(60_000);
    expect(refresh).toHaveBeenCalledTimes(2);
    off();
    g.document.visibilityState = "visible";
    vi.advanceTimersByTime(120_000);
    expect(refresh).toHaveBeenCalledTimes(2);
  });

  it("the event name is the one the layout and Create share", () => {
    expect(WALLET_EVENT).toBe("vmk-wallet-changed");
  });
});
