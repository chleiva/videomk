// R216: what a big add says first. Pure functions: the threshold, the words in both languages, the moving average of the measured speed, the stores.
import { describe, expect, it } from "vitest";
import { browserSpeedStore, estimateWords, nextSpeed, onMobileData, recordSpeed, SPEED_ALPHA } from "./uploadAdvice";
import type { SpeedStore } from "./uploadAdvice";
import { translate } from "./i18n";

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const MBPS = 1_000_000 / 8;   // bytes per second of one megabit per second

describe("the time estimate", () => {
  it("none without a measured speed (nothing is invented)", () => {
    expect(estimateWords(6e9, null, en)).toBeNull();
  });
  it("English and Spanish wording of the shapes: under a minute, minutes, hours, hours and minutes", () => {
    expect(estimateWords(100_000_000, 100 * MBPS, en)).toBe("Under a minute");           // 8 s
    expect(estimateWords(6_400_000_000, 35 * MBPS, en)).toBe("About 25 min on this connection");   // 6.4 GB at 35 Mbps is 24.4 min -> 25 (to the minute under half an hour)
    expect(estimateWords(6_400_000_000, 35 * MBPS, es)).toBe("Unos 25 min con esta conexión");
    expect(estimateWords(6_400_000_000, 6.62 * MBPS, en)).toBe("About 2 h 10 min on this connection");
    expect(estimateWords(6_400_000_000, 6.62 * MBPS, es)).toBe("Unas 2 h 10 min con esta conexión");
    expect(estimateWords(10_000_000_000, 22.2 * MBPS, en)).toBe("About 1 h 5 min on this connection");   // 61 min -> rounded up to 5 above half an hour
    expect(estimateWords(3_600_000_000, 8 * MBPS, en)).toBe("About 1 h on this connection");
    expect(estimateWords(3_600_000_000, 8 * MBPS, es)).toBe("Unas 1 h con esta conexión");
    expect(estimateWords(30_000_000, 1 * MBPS, en)).toBe("About 4 min on this connection");   // under half an hour it is exact (to the minute)
    expect(estimateWords(1_000_000_000, 6.4 * MBPS, es)).toBe("Unos 21 min con esta conexión");
    expect(estimateWords(6e8, 100 * MBPS, es)).toBe("Menos de un minuto");
  });
});

describe("the measured speed", () => {
  it("is a moving average with weight 0.3 on the newest measurement; the first one is taken as it is", () => {
    expect(SPEED_ALPHA).toBe(0.3);
    expect(nextSpeed(null, 20_000_000, 2000)).toBe(10_000_000);
    expect(nextSpeed(10_000_000, 40_000_000, 2000)).toBeCloseTo(10_000_000 * 0.7 + 20_000_000 * 0.3, 3);
  });
  it("a measurement with no bytes or no time changes nothing", () => {
    expect(nextSpeed(5, 0, 1000)).toBe(5); expect(nextSpeed(5, 100, 0)).toBe(5); expect(nextSpeed(null, 100, -3)).toBeNull(); expect(nextSpeed(5, NaN, 10)).toBe(5);
  });
  it("is kept in a store; a store that throws is ignored", () => {
    let v: number | null = null; const ok: SpeedStore = { get: () => v, set: (x) => { v = x; } };
    expect(recordSpeed(ok, 16 * 1048576, 4000)).toBeCloseTo(4194.304 * 1000, 0); expect(v).not.toBeNull();
    const before = v as unknown as number; recordSpeed(ok, 16 * 1048576, 2000); expect(v).toBeGreaterThan(before);
    const bad: SpeedStore = { get: () => { throw new Error("blocked"); }, set: () => { throw new Error("blocked"); } };
    expect(() => recordSpeed(bad, 1e7, 1000)).not.toThrow(); expect(recordSpeed(bad, 1e7, 1000)).toBe(1e7);
    expect(browserSpeedStore.get()).toBeNull();   // no localStorage in this environment: it remembers nothing and says nothing
    expect(() => browserSpeedStore.set(5)).not.toThrow();
  });
});

describe("mobile data", () => {
  it("only where the browser says so (cellular, or data saver on); never required", () => {
    expect(onMobileData({ connection: { type: "cellular" } })).toBe(true);
    expect(onMobileData({ connection: { saveData: true } })).toBe(true);
    expect(onMobileData({ connection: { type: "wifi", saveData: false } })).toBe(false);
    expect(onMobileData({})).toBe(false); expect(onMobileData(undefined)).toBe(false);
  });
});
