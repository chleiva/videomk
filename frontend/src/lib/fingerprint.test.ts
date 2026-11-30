import { describe, expect, it } from "vitest";
import { fingerprintBlob } from "./fingerprint";

const bytes = (n: number) => { const a = new Uint8Array(n); for (let i = 0; i < n; i++) a[i] = (i * 31 + 7) % 251; return a; };

describe("the sampled fingerprint of a big video (R271)", () => {
  it("is the server's: the shared test vector", async () => {
    expect(await fingerprintBlob(new Blob([bytes(13_000_000)]))).toBe("b656aa407ceb505ab1e72945a9eb49f1cfed183d0100cb10997c3bc29277cbee");
    expect(await fingerprintBlob(new Blob([bytes(1_000_000)]))).toBe("607bd71e7d4f5231b70d41a8f9d5f7bf343626ea63500ac2deefed9dd0e658b6");
  });
  it("reads only three blocks of a big file", async () => {
    const reads: number[] = [];
    const blob = new Blob([bytes(13_000_000)]);
    const spy = { size: blob.size, slice: (a: number, b: number) => { reads.push(b - a); return blob.slice(a, b); } } as unknown as Blob;
    await fingerprintBlob(spy);
    expect(reads).toEqual([4 * 1024 * 1024, 4 * 1024 * 1024, 4 * 1024 * 1024]);
  });
});
