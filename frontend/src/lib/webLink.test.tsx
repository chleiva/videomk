// R475 (docs/WEB_ADDRESS_INPUT.md): a pasted link becomes the page chip. Pure rules, the reducer's reading state, the server answer, and the chip's markup in every state
// (English and Spanish). The browser run with screenshots is frontend/scripts/check-web-link.mjs.
import { describe, expect, it, vi, afterEach } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import LinkChip from "../components/LinkChip";
import { deckReducer } from "./deck";
import type { DeckState } from "./deck";
import { parseCapabilities } from "./create";
import { EN, ES } from "../i18n/catalog";
import { hostOf, linkCanRetry, linkProblemKey, parseLinkAnswer, parseSource, parseWebCaps, readLink, soleUrl, webAddressField } from "./webLink";

vi.mock("./auth", () => ({ getAuthorizationHeader: async () => ({ Authorization: "Bearer x", userId: "u1" }) }));
afterEach(() => vi.unstubAllGlobals());

const ANSWER = { deck: { id: "0123456789abcdef", status: "ready", format: "web", slides: 0, kind: "document", doc: { role_suggested: "reference", pages: 1, words: 307, chars: 1900, has_text: true, can_deck: false, credits: 0 },
  source: { url: "https://www.harbourcourier.example/news/street-trees", title: "City approves plan to plant 40,000 street trees by 2030", site: "The Harbour Courier", published: "2026-10-14", lang: "en" } } };
const SERVER_CODES = ["web_bad_address", "web_not_public", "web_robots", "web_blocked", "web_sign_in", "web_not_found", "web_site_error", "web_timeout", "web_too_large", "web_unsupported", "web_is_file", "web_thin", "web_needs_js", "web_too_many", "web_unavailable"];

describe("which paste is a link", () => {
  it("exactly one http or https address and nothing else", () => {
    for (const ok of ["https://example.com/a", "  https://www.example.com/news/2026/x?y=1#z \n", "http://blog.example.org/", "HTTPS://Example.COM/A", "https://bücher.example.de/über"]) expect(soleUrl(ok), ok).toBe(ok.trim());
  });
  it("a sentence with a link, two links, other schemes, credentials, ports, IP addresses and local names stay what they were: text", () => {
    for (const no of ["", "look at https://example.com/a", "https://a.example.com https://b.example.com", "https://example.com/a\nhttps://example.com/b", "example.com/a", "www.example.com", "ftp://example.com/a",
      "javascript:alert(1)", "data:text/html,x", "file:///etc/passwd", "https://user:pw@example.com/", "https://example.com:8443/", "http://127.0.0.1/", "http://2130706433/", "http://0x7f.1/", "http://[::1]/",
      "http://169.254.169.254/latest/meta-data/", "https://localhost/", "https://intranet/", "https://printer.local/", "https://db.internal/x", "https://" + "a".repeat(2100) + ".com/"]) expect(soleUrl(no), no).toBeNull();
  });
  it("the site name for the chip", () => {
    expect(hostOf("https://www.example.com/a/b")).toBe("example.com"); expect(hostOf("https://blog.example.org")).toBe("blog.example.org"); expect(hostOf("nope")).toBe("");
  });
});

describe("capabilities and the request", () => {
  it("links are offered only when the server says so", () => {
    expect(parseWebCaps(undefined)).toBeUndefined(); expect(parseWebCaps("x")).toBeUndefined();
    expect(parseWebCaps({ max_mb: 2, min_words: 80, per_day: 40 })).toEqual({ min_words: 80, per_day: 40 });
    expect(parseWebCaps({})).toEqual({ min_words: 80, per_day: 40 });
    const base = { aspects: [{ id: "16:9", label: "Landscape", ready: true }], resolutions: [{ id: "1080p", label: "1080p", credits_multiplier: 1, aspects: ["16:9"] }], platforms: [{ id: "other", label: "Other", aspect: "16:9", resolution: "1080p", recommended_minutes: 4, max_minutes: null }],
      languages: [{ id: "en", label: "English" }], lengths: { min_minutes: 0.5, max_minutes: 12, presets: [1] }, max_photos: 500 };
    expect(parseCapabilities({ ...base, web_address: { min_words: 80, per_day: 40 } })?.web_address).toEqual({ min_words: 80, per_day: 40 });
    expect(parseCapabilities(base)?.web_address).toBeUndefined();
  });
  it("the typed field carries the address", () => {
    expect(webAddressField({ url: "https://example.com/a" })).toEqual({ web_address: "https://example.com/a" }); expect(webAddressField(null)).toEqual({});
  });
});

describe("the server's answer", () => {
  it("a ready page: id, the document facts, the cleaned source", () => {
    const r = parseLinkAnswer(ANSWER)!;
    expect(r.id).toBe("0123456789abcdef"); expect(r.info.kind).toBe("document"); expect(r.info.doc).toMatchObject({ pages: 1, words: 307, credits: 0, role_suggested: "reference", can_deck: false });
    expect(r.source).toEqual(ANSWER.deck.source);
  });
  it("anything unexpected is not a page", () => {
    for (const bad of [null, {}, { deck: {} }, { deck: { ...ANSWER.deck, id: "../../x" } }, { deck: { ...ANSWER.deck, status: "processing" } }, { deck: { ...ANSWER.deck, source: null } },
      { deck: { ...ANSWER.deck, source: { url: "javascript:alert(1)", title: "x" } } }, { deck: { ...ANSWER.deck, doc: null } }]) expect(parseLinkAnswer(bad)).toBeNull();
  });
  it("the title and the site are plain text of bounded length", () => {
    const s = parseSource({ url: "https://example.com/a", title: "A<script>x</script>\n\u0000B" + "y".repeat(400), site: "", published: "yesterday", lang: "english" })!;
    expect(s.title.startsWith("A script x /script B")).toBe(true); expect(s.title.length).toBe(200); expect(s.site).toBe("example.com"); expect(s.published).toBe(""); expect(s.lang).toBe("eng");
  });
  it("every server code has its own sentence in English and Spanish", () => {
    const keys = SERVER_CODES.map(linkProblemKey);
    expect(new Set(keys).size).toBe(SERVER_CODES.length);
    for (const k of [...keys, linkProblemKey("deck_missing"), linkProblemKey("whatever"), linkProblemKey("auth")]) { expect(EN[k], k).toBeTruthy(); expect(ES[k], k).toBeTruthy(); expect(ES[k], k).not.toBe(EN[k]); }
    expect(linkProblemKey("whatever")).toBe("deck.err.network");
  });
  it("retry is offered only where reading again can help", () => {
    for (const c of ["web_site_error", "web_timeout", "deck_missing", "network", "anything_else"]) expect(linkCanRetry(c), c).toBe(true);
    for (const c of ["web_bad_address", "web_not_public", "web_robots", "web_blocked", "web_sign_in", "web_not_found", "web_too_large", "web_unsupported", "web_is_file", "web_thin", "web_needs_js", "web_too_many", "web_unavailable", "auth"]) expect(linkCanRetry(c), c).toBe(false);
  });
});

describe("the call", () => {
  it("one POST to the person's own decks route with format web; the page is never fetched by the browser", async () => {
    const calls: any[] = [];
    vi.stubGlobal("fetch", async (url: string, init: any) => { calls.push({ url, init }); return { ok: true, status: 200, json: async () => ANSWER }; });
    const r = await readLink("https://www.harbourcourier.example/news/street-trees");
    expect(r.ok && r.value.source.site).toBe("The Harbour Courier");
    expect(calls.length).toBe(1); expect(calls[0].url).toMatch(/\/users\/u1\/decks$/); expect(calls[0].url).not.toContain("harbourcourier");
    expect(JSON.parse(calls[0].init.body)).toEqual({ format: "web", url: "https://www.harbourcourier.example/news/street-trees" }); expect(calls[0].init.method).toBe("POST");
  });
  it("a refusal carries the server's code; a broken answer and a network failure are 'network'", async () => {
    vi.stubGlobal("fetch", async () => ({ ok: false, status: 422, json: async () => ({ code: "web_blocked", message: "x" }) }));
    expect(await readLink("https://example.com/a")).toEqual({ ok: false, code: "web_blocked", message: "x" });
    vi.stubGlobal("fetch", async () => ({ ok: false, status: 429, json: async () => ({}) }));
    expect(await readLink("https://example.com/a")).toMatchObject({ ok: false, code: "web_too_many" });
    vi.stubGlobal("fetch", async () => ({ ok: false, status: 404, json: async () => { throw new Error("no json"); } }));
    expect(await readLink("https://example.com/a")).toMatchObject({ ok: false, code: "web_unavailable" });
    vi.stubGlobal("fetch", async () => ({ ok: true, status: 200, json: async () => ({ deck: { id: "x" } }) }));
    expect(await readLink("https://example.com/a")).toEqual({ ok: false, code: "network" });
    vi.stubGlobal("fetch", async () => { throw new Error("offline"); });
    expect(await readLink("https://example.com/a")).toEqual({ ok: false, code: "network" });
  });
});

describe("the slot's journey for a link", () => {
  it("reading, then ready (adopt) or the reason; remove at any time; the file journey is untouched", () => {
    const reading = deckReducer({ k: "idle" }, { t: "reading", name: "example.com", now: 5 });
    expect(reading).toEqual({ k: "processing", name: "example.com", id: "", since: 5 });
    const info = parseLinkAnswer(ANSWER)!.info;
    expect(deckReducer(reading, { t: "adopt", id: "0123456789abcdef", name: "City approves", info })).toMatchObject({ k: "ready", id: "0123456789abcdef", name: "City approves", kind: "document" });
    expect(deckReducer(reading, { t: "failed", code: "web_thin" })).toMatchObject({ k: "error", code: "web_thin" });
    expect(deckReducer(reading, { t: "cancel" })).toEqual({ k: "idle" });
    expect(deckReducer({ k: "idle" }, { t: "pick", name: "a.txt", format: "txt" })).toEqual({ k: "uploading", name: "a.txt", format: "txt", pct: 0 });
  });
});

describe("the chip", () => {
  const noop = () => {};
  const chip = (state: DeckState, source: any = null) => html(<LinkChip state={state} url="https://www.harbourcourier.example/news/street-trees" source={source} onRemove={noop} onRetry={noop} />);
  const ready: DeckState = { k: "ready", name: "City approves", id: "0123456789abcdef", ...parseLinkAnswer(ANSWER)!.info };
  it("nothing attached, nothing drawn", () => expect(chip({ k: "idle" })).toBe(""));
  it("reading: a status with the site and a labelled remove button", () => {
    const m = chip({ k: "processing", name: "harbourcourier.example", id: "", since: 0 });
    expect(m).toContain('role="status"'); expect(m).toContain("Reading the page…"); expect(m).toContain("harbourcourier.example"); expect(m).toContain('aria-label="Remove the page"'); expect(m).toContain('data-state="reading"');
  });
  it("ready: 'Use this page', the page title, the site and the words; no question, no switch, one remove button", () => {
    const m = chip(ready, ANSWER.deck.source);
    expect(m).toContain("Use this page"); expect(m).toContain("City approves plan to plant 40,000 street trees by 2030"); expect(m).toContain("The Harbour Courier · 307 words");
    expect(m).toContain('aria-label="Web page attached: City approves plan to plant 40,000 street trees by 2030"'); expect((m.match(/<button/g) ?? []).length).toBe(1);
    expect(m).not.toMatch(/Use as script|Use as notes|Preview|credits/);
  });
  it("a long page says what its pages cost", () => {
    const long: DeckState = { ...ready, doc: { ...(ready as any).doc, pages: 21, words: 9200, credits: 2 } } as DeckState;
    expect(chip(long, ANSWER.deck.source)).toContain("Long page: 21 pages, 2 credits for the pages after the first 10");
  });
  it("a title with markup is drawn as text", () => {
    const m = chip(ready, { ...ANSWER.deck.source, title: '<img src=x onerror=alert(1)>' });
    expect(m).not.toContain("<img"); expect(m).toContain("&lt;img");
  });
  it("a page we cannot use: the reason in plain words, 'Nothing was charged', retry only when it can help", () => {
    const blocked = chip({ k: "error", code: "web_blocked", name: "x" });
    expect(blocked).toContain('role="alert"'); expect(blocked).toContain("behind a subscription"); expect(blocked).toContain("Nothing was charged."); expect(blocked).not.toContain("Try again</button>");
    expect((blocked.match(/<button/g) ?? []).length).toBe(1);
    const slow = chip({ k: "error", code: "web_timeout", name: "x" });
    expect(slow).toContain("took too long"); expect((slow.match(/<button/g) ?? []).length).toBe(2);
  });
});
