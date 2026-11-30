// R271: the sampled same-file key `vmkfp1` for a video too big to hash in the browser. It is exactly what the server computes for a file it fingerprints itself
// (backend common/library_video_raw.py `fingerprint`): sha256 of "vmkfp1|<size>|" and then the first, middle and last 4 MiB (the whole file when it is at most three blocks).
// Only 12 MiB are read, never the whole file, and it is sent in the `sha256` field, so a big video that is already in My media is recognised BEFORE it is uploaded.
// Shared test vector (also pinned in the Android, iOS and server tests): size 13,000,000, byte i = (i * 31 + 7) mod 251.
export const FP_BLOCK = 4 * 1024 * 1024;

export async function fingerprintBlob(blob: Blob): Promise<string> {
  const size = blob.size;
  const small = size <= 3 * FP_BLOCK;
  const offsets = small ? [0] : [0, Math.floor(size / 2) - FP_BLOCK / 2, size - FP_BLOCK];
  const parts: Uint8Array[] = [new TextEncoder().encode(`vmkfp1|${size}|`)];
  for (const off of offsets) {
    const end = Math.min(size, off + (small ? size : FP_BLOCK));
    parts.push(new Uint8Array(await blob.slice(off, end).arrayBuffer()));
  }
  const all = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of parts) { all.set(p, at); at += p.length; }
  const d = new Uint8Array(await crypto.subtle.digest("SHA-256", all));
  return Array.from(d, (b) => b.toString(16).padStart(2, "0")).join("");
}
