// R538 (docs/ANIMATION_SETS_BUILD_R538.md): the two animation sets on the web. Cartoon and Presenters are two tiles; Presenters is sent as the cartoon look with `cast_set`;
// each set shows its own characters and its own Background list (drawn places for Cartoon, rooms for Presenters); a server without `looks.sets` leaves everything as it was.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { LookPanel } from "../components/app/LookPicker";
import { BackdropPanel } from "../components/app/BackdropPicker";
import { AUTO, castGroups, chooseLook, lookRequest, normalizeChoice, parseLooks, serverLook, setCast, setOf, toggleCast } from "./looks";
import type { LookChoice } from "./looks";
import { AUTO_BACKDROP, backdropRequest, capsForSet, normalizeBackdrop, parseBackdrop, shownFor } from "./backdrop";
import { BACKDROP_FIXTURE, BACKDROP_JPEG } from "./backdrop.fixture";
import { LOOKS_FIXTURE } from "./looks.fixture";
import { tileOf, v2Tiles } from "./createV2";
import { draftPatch } from "./makeAnother";
import { translate } from "./i18n";
import { EN, ES } from "../i18n/catalog";

const PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=";
const humans = ["amara", "elena", "daniel", "kenji", "samuel"];
const CARTOON = ["fox", "owl", "bear", "cat", "ines", "david", "priya", "mateo"];
const SETS = {
  param: "cast_set", default: null, look: "cartoon", available: true, title: "Animation",
  options: [
    { id: "cartoon", label: "Cartoon", note: "Fun characters in drawn places: for children, stories and fun", look: "cartoon", cast_set: "cartoon", cast_title: "Characters", cast: CARTOON, available: true },
    { id: "presenters", label: "Presenters", note: "Animated people explain it: for work, training and serious topics", look: "cartoon", cast_set: "presenters", cast_title: "Who presents", cast: humans, available: true },
  ],
};
const WITH_SETS = {
  ...LOOKS_FIXTURE, sets: SETS,
  cast: { ...LOOKS_FIXTURE.cast, members: [...LOOKS_FIXTURE.cast.members, ...humans.map((id) => ({ id, name: id[0].toUpperCase() + id.slice(1), role: "Presenter", kind: "person", topic: "Work", thumbnail: PNG }))] },
};
const PLACES = [["forest", "Forest", ["16:9", "9:16", "1:1", "4:5"]], ["harbour", "Harbour", ["9:16", "4:5"]], ["meadow", "Meadow", ["16:9", "1:1"]]] as const;
const BY_SET = {
  cartoon: { auto: { label: "Automatic", note: "Automatic: we choose a drawn place that fits the topic." }, picked_note: "Your characters stand in this place in every scene.",
             options: PLACES.map(([id, label, aspects]) => ({ id, label, aspects, thumbnails: Object.fromEntries(aspects.map((a) => [a, BACKDROP_JPEG])) })), custom: null },
  presenters: { auto: { label: "Automatic", note: "Automatic: we choose the room that fits the topic." }, picked_note: "Your presenter stands in this room in every scene.",
                options: BACKDROP_FIXTURE.options.map((o) => ({ ...o, aspects: ["16:9", "9:16", "1:1", "4:5"] })), custom: BACKDROP_FIXTURE.custom },
};
const looks = parseLooks(WITH_SETS)!;
const plain = parseLooks(LOOKS_FIXTURE)!;
const bd = parseBackdrop({ backdrop: { ...BACKDROP_FIXTURE, by_set: BY_SET } })!;
const ctx = { photos: false, deck: false };
const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);

describe("the two tiles", () => {
  it("Presenters is a tile of its own right after Cartoon, with the server's names and lines", () => {
    expect(looks.options.map((o) => o.id)).toEqual(["auto", "real", "whiteboard", "cartoon", "presenters"]);
    const p = looks.options.find((o) => o.id === "presenters")!;
    expect(p.label).toBe("Presenters"); expect(p.note).toContain("work, training and serious topics"); expect(p.cast).toBe(true);
    expect(looks.options.find((o) => o.id === "cartoon")!.note).toContain("for children, stories and fun");
  });
  it("a server without sets: four tiles as before, nothing extra is sent", () => {
    expect(plain.options.map((o) => o.id)).toEqual(["auto", "real", "whiteboard", "cartoon"]); expect(plain.sets).toBeUndefined();
    expect(lookRequest({ look: "cartoon", cast: ["fox"], extras: [] }, plain, ctx)).toEqual({ look: "cartoon", cast: ["fox"] });
  });
  it("Presenters hidden by the server (the humans are not offered): no tile", () => {
    const l = parseLooks({ ...WITH_SETS, sets: { ...SETS, options: [SETS.options[0], { ...SETS.options[1], available: false }] } })!;
    expect(l.options.map((o) => o.id)).not.toContain("presenters");
  });
  it("the Look panel draws five tiles and the set's own characters under Presenters", () => {
    const m = html(<LookPanel caps={looks} choice={{ look: "presenters", cast: "auto", extras: [] }} ctx={ctx} planName={() => null} onChange={() => {}} onDone={() => {}} t={en} />);
    expect(m).toContain('data-look="presenters"'); expect(m).toMatch(/data-look="presenters"[^>]*aria-checked="true"/);
    for (const id of humans) expect(m).toContain(`data-face="${id}"`);
    for (const id of ["fox", "ines"]) expect(m).not.toContain(`data-face="${id}"`);
    expect(m).toContain(">Who presents<");
    const c = html(<LookPanel caps={looks} choice={{ look: "cartoon", cast: "auto", extras: [] }} ctx={ctx} planName={() => null} onChange={() => {}} onDone={() => {}} t={en} />);
    expect(c.indexOf('data-face="fox"')).toBeLessThan(c.indexOf('data-face="ines"'));   // animals first
    expect(c).not.toContain('data-face="amara"');
  });
  it("the v2 sheet lists the Presenters tile with the server's name", () => {
    const labels = { auto: "Auto", real: "Real", sketch: "Sketch", mix: "Mix", cartoon: "Dibujos", presenters: "x" };
    const list = v2Tiles(looks, ctx, labels, () => "ok", () => false);
    expect(list.map((t) => t.id)).toContain("presenters");
    expect(list.find((t) => t.id === "presenters")!.label).toBe("Presenters");
    expect(list.find((t) => t.id === "cartoon")!.label).toBe("Cartoon");
    expect(tileOf({ look: "presenters", cast: "auto", extras: [] }, looks)).toBe("presenters");
  });
});

describe("what is sent", () => {
  it("Presenters is the cartoon look with cast_set presenters; Cartoon says cast_set cartoon", () => {
    expect(lookRequest({ look: "presenters", cast: ["amara"], extras: [] }, looks, ctx)).toEqual({ look: "cartoon", cast_set: "presenters", cast: ["amara"] });
    expect(lookRequest({ look: "presenters", cast: "auto", extras: [] }, looks, ctx)).toEqual({ look: "cartoon", cast_set: "presenters" });
    expect(lookRequest({ look: "cartoon", cast: ["fox"], extras: [] }, looks, ctx)).toEqual({ look: "cartoon", cast_set: "cartoon", cast: ["fox"] });
    expect(lookRequest(AUTO, looks, ctx)).toEqual({});
    expect(serverLook("presenters")).toBe("cartoon"); expect(shownFor("presenters")).toBe("stage");
  });
  it("characters are picked from one set; switching the tile starts the cast again", () => {
    const p: LookChoice = { look: "presenters", cast: "auto", extras: [] };
    expect(toggleCast(p, "fox", looks)).toBe(p);
    expect(toggleCast(p, "kenji", looks).cast).toEqual(["kenji"]);
    expect(chooseLook({ look: "presenters", cast: ["kenji"], extras: [] }, "cartoon", looks, ctx)).toEqual({ look: "cartoon", cast: "auto", extras: [] });
    expect(setCast(p, looks)).toEqual(humans); expect(setOf({ look: "real" }, looks)).toBeNull();
    expect(castGroups(looks.cast, setCast({ look: "cartoon" }, looks)).flat().map((m) => m.id)).toEqual(["fox", "owl", "bear", "cat", "ines", "david", "priya", "mateo"]);
  });
  it("an older saved cartoon with a presenter stands on the Presenters tile; Presenters on a server without sets is the cartoon look", () => {
    expect(normalizeChoice({ look: "cartoon", cast: ["amara", "daniel"], extras: [] }, looks, ctx).choice).toEqual({ look: "presenters", cast: ["amara", "daniel"], extras: [] });
    expect(normalizeChoice({ look: "presenters", cast: ["fox"], extras: [] }, plain, ctx).choice).toEqual({ look: "cartoon", cast: ["fox"], extras: [] });
    expect(normalizeChoice({ look: "cartoon", cast: ["fox", "amara"], extras: [] }, looks, ctx).choice.cast).toEqual(["fox"]);   // a mixed old cast keeps the first one's set
  });
  it("Make another keeps the set of the first video", () => {
    const d = { options: { look: "cartoon", cast_set: "presenters", cast: ["kenji"] } } as any;
    expect(draftPatch(d, {}).form.pick).toEqual({ look: "presenters", cast: ["kenji"], extras: [] });
  });
});

describe("the Background list of each set", () => {
  it("Cartoon shows Automatic and the drawn places drawn for this shape; Presenters the rooms and My own picture", () => {
    const c16 = capsForSet(bd, "cartoon", "16:9")!, c916 = capsForSet(bd, "cartoon", "9:16")!, p = capsForSet(bd, "presenters", "9:16")!;
    expect(c16.options.map((o) => o.id)).toEqual(["forest", "meadow"]);
    expect(c916.options.map((o) => o.id)).toEqual(["forest", "harbour"]);
    expect(c16.custom).toBeNull(); expect(c16.auto.note).toBe("Automatic: we choose a drawn place that fits the topic.");
    expect(p.options.map((o) => o.id)).toEqual(["office_bright", "meeting_glass", "home_office_cosy", "coworking_loft", "studio_neutral"]); expect(p.custom).not.toBeNull();
    expect(capsForSet(bd, null, "16:9")).toBe(bd);                                   // Real, Sketch, Mix: the list of before
    expect(parseBackdrop({ backdrop: BACKDROP_FIXTURE })!.bySet).toBeUndefined();     // a server without per-set lists: unchanged
  });
  it("the two worlds never mix: a room picked under Presenters is Automatic under Cartoon, and a place not drawn for the shape too", () => {
    expect(normalizeBackdrop({ id: "meeting_glass" }, capsForSet(bd, "cartoon", "16:9"))).toEqual(AUTO_BACKDROP);
    expect(normalizeBackdrop({ id: "forest" }, capsForSet(bd, "presenters", "16:9"))).toEqual(AUTO_BACKDROP);
    expect(normalizeBackdrop({ id: "harbour" }, capsForSet(bd, "cartoon", "16:9"))).toEqual(AUTO_BACKDROP);
    expect(backdropRequest({ id: "harbour" }, capsForSet(bd, "cartoon", "9:16"))).toEqual({ backdrop: "harbour" });
  });
  it("the panel draws the drawn places with their pictures and the set's lines", () => {
    const panel = (set: string, choice = AUTO_BACKDROP, aspect = "9:16") => html(<BackdropPanel caps={capsForSet(bd, set, aspect)!} choice={choice} aspect={aspect} look="cartoon" presenters={[]} t={en}
      onChoose={() => {}} onDevice={() => {}} onLibrary={() => {}} onRemove={() => {}} onDone={() => {}} />);
    const a = panel("cartoon");
    expect(a).toContain('data-bg="forest"'); expect(a).toContain('data-bg="harbour"'); expect(a).not.toContain('data-bg="office_bright"'); expect(a).not.toContain('data-bg="custom"');
    expect(a).toContain("Automatic: we choose a drawn place that fits the topic.");
    expect(panel("cartoon", { id: "forest" })).toContain("Your characters stand in this place in every scene.");
    const p = panel("presenters", { id: "meeting_glass" });
    expect(p).toContain('data-bg="meeting_glass"'); expect(p).not.toContain('data-bg="forest"'); expect(p).toContain("Your presenter stands in this room in every scene.");
  });
});

describe("strings", () => {
  it("the Presenters tile's name and line exist in every language of the app", () => {
    for (const k of ["cx2.look.presenters", "cx2.look.note.presenters"]) { expect((EN as any)[k]).toBeTruthy(); expect((ES as any)[k]).toBeTruthy(); }
    expect((ES as any)["cx2.look.presenters"]).toBe("Presentadores");
  });
});
