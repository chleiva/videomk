// No jsdom in this project: a bare EventTarget stands in for `window`, which is all the guard uses.
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { addLeaveGuard, allowLeave, resetLeave } from "./leaveGuard";

beforeAll(() => { (globalThis as any).window = new EventTarget(); });

function fire(): BeforeUnloadEvent {
  const e = new Event("beforeunload", { cancelable: true }) as BeforeUnloadEvent;
  // A browser's BeforeUnloadEvent has a writable `returnValue` (the guard sets it for older browsers); Node 22's plain Event has only a getter, which threw an unhandled error.
  Object.defineProperty(e, "returnValue", { value: undefined, writable: true });
  window.dispatchEvent(e);
  return e;
}

describe("leave guard (R368)", () => {
  afterEach(() => resetLeave());

  it("asks while a Create is in flight", () => {
    const off = addLeaveGuard();
    expect(fire().defaultPrevented).toBe(true);
    off();
    expect(fire().defaultPrevented).toBe(false);
  });

  it("never asks again once the page decided to move on (video started), even while `sending` is still true", () => {
    const off = addLeaveGuard();
    allowLeave();
    const e = fire();
    expect(e.defaultPrevented).toBe(false);
    off();
  });

  it("an inactive guard (clean editor) does not ask", () => {
    const off = addLeaveGuard(() => false);
    expect(fire().defaultPrevented).toBe(false);
    off();
  });

  it("Composer allows leaving right before the post-start navigation, and no page adds its own raw guard", () => {
    const src = readFileSync(new URL("../components/app/Composer.tsx", import.meta.url), "utf8");
    expect(src).toMatch(/allowLeave\(\);[^\n]*\n\s*location\.assign\(`\$\{APP_PATHS\.videos\}\?started=1`\)/);
    for (const f of ["Composer.tsx", "useUploadQueue.ts", "useRawAdder.ts", "useClipUploads.ts"]) {
      expect(readFileSync(new URL(`../components/app/${f}`, import.meta.url), "utf8")).not.toContain('addEventListener("beforeunload"');
    }
  });
});
