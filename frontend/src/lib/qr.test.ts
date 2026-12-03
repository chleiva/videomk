import { describe, expect, it } from "vitest";
import { qrMatrix, qrPath } from "./qr";

// The QR encoder (lib/qr.ts) is checked against a real decoder by scripts/check-qr.py (OpenCV; recorded in test-evidence). These tests pin the structure, the sizes and one known matrix,
// so a change that would break scanning fails here without the decoder.
const rows = (m: boolean[][]) => m.map((r) => r.map((b) => (b ? "#" : ".")).join(""));

describe("qr matrix", () => {
  it("version grows with the text: 21 modules for a few bytes, 25 for a short address, then 33, 49 and 57", () => {
    expect(qrMatrix("hi").length).toBe(21);
    expect(qrMatrix("https://videomk.com/").length).toBe(25);          // version 2
    expect(qrMatrix("https://apps.apple.com/app/videomk/id1234567890").length).toBe(33);   // version 4
    expect(qrMatrix("x".repeat(150)).length).toBe(49);                 // version 8
    expect(qrMatrix("x".repeat(200)).length).toBe(57);                 // version 10 (the character count is 16 bits from version 10)
  });
  it("the three finder patterns, the timing lines and the dark module are where the standard puts them", () => {
    const m = qrMatrix("https://videomk.com/"), n = m.length;
    const finder = (x0: number, y0: number) => { for (let y = 0; y < 7; y++) for (let x = 0; x < 7; x++) { const edge = x === 0 || y === 0 || x === 6 || y === 6, core = x >= 2 && x <= 4 && y >= 2 && y <= 4; expect(m[y0 + y][x0 + x], `${x0},${y0},${x},${y}`).toBe(edge || core); } };
    finder(0, 0); finder(n - 7, 0); finder(0, n - 7);
    for (let i = 8; i < n - 8; i++) { expect(m[6][i]).toBe(i % 2 === 0); expect(m[i][6]).toBe(i % 2 === 0); }
    expect(m[n - 8][8]).toBe(true);
  });
  it("is deterministic and square", () => {
    const a = qrMatrix("https://videomk.com/es/"), b = qrMatrix("https://videomk.com/es/");
    expect(rows(a)).toEqual(rows(b)); expect(a.every((r) => r.length === a.length)).toBe(true);
  });
  it("a known address makes a known picture (decoded correctly by check-qr.py when this was written)", () => {
    expect(rows(qrMatrix("https://videomk.com/")).join("\n")).toBe(KNOWN.trim());
  });
  it("UTF-8 text is encoded as bytes; text that is too long is refused", () => {
    expect(qrMatrix("Ünï © ✓").length).toBe(21);
    expect(() => qrMatrix("k".repeat(400))).toThrow(RangeError);
  });
  it("the path has one square per dark module and the quiet zone around", () => {
    const m = qrMatrix("hi"), dark = m.flat().filter(Boolean).length, { d, size } = qrPath(m);
    expect(size).toBe(21 + 8); expect((d.match(/M/g) ?? []).length).toBe(dark);
  });
});

const KNOWN = `
#######..###.#..#.#######
#.....#...#.#####.#.....#
#.###.#.#.#.#.#...#.###.#
#.###.#.#.#.####..#.###.#
#.###.#.###.##..#.#.###.#
#.....#.#.#.#.##..#.....#
#######.#.#.#.#.#.#######
........#.###.#.#........
#.#####......#....#####..
###......##..#.....#...#.
...#..#####..####...##.##
##.#.#.#..#...#..###....#
...#.#####.......####.###
###....#.##.##..#..#.#.#.
#.##..#...#..#########.##
#.#.##.#....##.##.###...#
#...#.##..#.#.#.#####.#..
........#.#....##...##...
#######..####...#.#.#.###
#.....#.#..#..#.#...##..#
#.###.#.#..#...######.###
#.###.#.##..###.###.#####
#.###.#.###..##.#....##.#
#.....#...#.##.#######..#
#######.###.#.#..########
`;
