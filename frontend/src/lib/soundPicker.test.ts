// R476 / R477 (docs/VOICE_MUSIC_PICKER.md): the rules of the Voice and Music pickers: what is offered per language, when the picker hides itself, what is sent, and that
// every offered voice and track has its bundled preview.
import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { AUTO, chooseMood, liveSound, moodValue, parseSoundCaps, previewUrl, soundChanged, soundRequest, tracksFor, voiceLanguage, voicesFor } from "./soundPicker";
import { MANIFEST, MUSIC_CAPS, PREVIEWS_DIR, VOICE_CAPS } from "./soundPicker.fixture";
import { changedCount } from "./createV2";
import { translate } from "./i18n";

const caps = parseSoundCaps(VOICE_CAPS, MUSIC_CAPS)!;
const NINE = ["en", "es", "fr", "de", "it", "pt", "nl", "pl", "fi"];

describe("sound pickers: what the server offers", () => {
  it("reads the voices by language, the moods without the default, and the tracks", () => {
    expect(Object.keys(caps.voices)).toEqual(["en", "es", "fr", "de", "it", "pt", "nl", "pl"]);
    expect(caps.voices.en.map((v) => v.id)).toEqual(["Ruth", "Matthew", "Amy"]);
    expect(caps.voices.en[0]).toEqual({ id: "Ruth", name: "Ruth", label: "Woman · United States", preview: "voice/en/Ruth.mp3" });
    expect(caps.moods.map((m) => m.id)).toEqual(["calm", "warm", "upbeat", "inspiring", "dramatic", "modern"]);
    expect(caps.moodAuto).toBe("Any"); expect(caps.tracks).toHaveLength(40);
  });
  it("an older server (no picker keys) offers nothing, so the rows stay as they were", () => {
    expect(parseSoundCaps({ chosen_for_you: true, options: [], title: "Voice" }, { param: "music", options: [{ id: "auto" }, { id: "off" }] })).toBeUndefined();
    expect(parseSoundCaps(undefined, undefined)).toBeUndefined(); expect(parseSoundCaps("x", 3)).toBeUndefined();
  });
  it("drops what is malformed: one voice is no choice, a strange preview path is not a preview, a mood without tracks is not a mood", () => {
    const one = parseSoundCaps({ param: "voice", by_language: { en: [{ id: "Ruth", name: "Ruth", label: "x" }], es: VOICE_CAPS.by_language.es, EN: VOICE_CAPS.by_language.en } }, undefined)!;
    expect(Object.keys(one.voices)).toEqual(["es"]);
    const odd = parseSoundCaps({ param: "voice", by_language: { en: [{ id: "A", preview: "../../etc/passwd" }, { id: "B", preview: "https://x.example/b.mp3" }, { id: "auto" }, null] } }, undefined)!;
    expect(odd.voices.en).toEqual([{ id: "A", name: "A", label: "" }, { id: "B", name: "B", label: "" }]);
    const moods = parseSoundCaps(undefined, { moods: { param: "music_mood", options: [{ id: "auto", label: "Any" }, { id: "calm", label: "Calm" }, { id: "empty", label: "Empty" }] }, tracks: { param: "music_track", options: [{ id: "a", title: "A", mood: "calm" }, { id: "b", title: "B", mood: "nope" }] } })!;
    expect(moods.moods.map((m) => m.id)).toEqual(["calm"]); expect(moods.tracks.map((t) => t.id)).toEqual(["a"]);
  });
});

describe("voice picker: per language", () => {
  it("every narration language has two or three voices, or no picker at all (Finnish has one voice)", () => {
    for (const lang of NINE) {
      const n = voicesFor(caps, lang).length;
      if (lang === "fi") expect(n).toBe(0); else { expect(n).toBeGreaterThanOrEqual(2); expect(n).toBeLessThanOrEqual(3); }
    }
    expect(voicesFor(caps, "ko")).toEqual([]); expect(voicesFor(undefined, "en")).toEqual([]);
  });
  it("the list is for the narration language of the form, else for the language of the app", () => {
    expect(voiceLanguage("auto", "es")).toBe("es"); expect(voiceLanguage(undefined, "en-GB")).toBe("en"); expect(voiceLanguage("fr", "es")).toBe("fr");
  });
  it("a voice of another language than the list is forgotten (the row goes back to chosen for you)", () => {
    expect(liveSound({ voice: "Matthew" }, caps, "en").voice).toBe("Matthew");
    expect(liveSound({ voice: "Matthew" }, caps, "es").voice).toBe(AUTO);
    expect(liveSound({ voice: "Suvi" }, caps, "fi").voice).toBe(AUTO);
    expect(liveSound({}, caps, "en")).toEqual({ voice: AUTO, mood: AUTO, track: AUTO, pace: "normal" });
  });
});

describe("music picker: mood, then a track of that mood", () => {
  it("lists the tracks of a mood and none for any", () => {
    expect(tracksFor(caps, "calm")).toHaveLength(7); expect(tracksFor(caps, AUTO)).toEqual([]); expect(tracksFor(caps, undefined)).toEqual([]);
    expect(caps.moods.map((m) => tracksFor(caps, m.id).length)).toEqual([7, 7, 9, 5, 7, 5]);
  });
  it("choosing another mood forgets the track, the same mood keeps it, any forgets both", () => {
    const x = { voice: "Amy", mood: "warm", track: "jazz-cafe" };
    expect(chooseMood(x, "warm", caps)).toEqual(x);
    expect(chooseMood(x, "calm", caps)).toEqual({ voice: "Amy", mood: "calm", track: undefined });
    expect(chooseMood(x, AUTO, caps)).toEqual({ voice: "Amy", mood: undefined, track: undefined });
    expect(liveSound({ mood: "calm", track: "jazz-cafe" }, caps, "en")).toEqual({ voice: AUTO, mood: "calm", track: AUTO, pace: "normal" });   // a track of another mood is not shown or sent
  });
  it("the closed row says the mood, and the track when one is chosen", () => {
    expect(moodValue(liveSound({}, caps, "en"), caps, "x")).toBe("Any");
    expect(moodValue(liveSound({ mood: "warm" }, caps, "en"), caps, "x")).toBe("Warm");
    expect(moodValue(liveSound({ mood: "warm", track: "jazz-cafe" }, caps, "en"), caps, "x")).toBe("Warm · Jazz cafe");
  });
});

describe("what is sent", () => {
  const o = { caps, language: "en", musicOff: false };
  it("nothing for the defaults; only a choice that is not the default", () => {
    expect(soundRequest({}, o)).toEqual({});
    expect(soundRequest({ voice: "Matthew" }, o)).toEqual({ voice: "Matthew" });
    expect(soundRequest({ mood: "calm" }, o)).toEqual({ music_mood: "calm" });
    expect(soundRequest({ voice: "Amy", mood: "warm", track: "jazz-cafe" }, o)).toEqual({ voice: "Amy", music_mood: "warm", music_track: "jazz-cafe" });
  });
  it("Music Off sends no mood and no track; an older server gets nothing at all", () => {
    expect(soundRequest({ voice: "Amy", mood: "warm", track: "jazz-cafe" }, { ...o, musicOff: true })).toEqual({ voice: "Amy" });
    expect(soundRequest({ voice: "Amy", mood: "warm" }, { ...o, caps: undefined })).toEqual({});
  });
  it("a voice chosen for English is not sent once the narration language is Spanish", () => {
    expect(soundRequest({ voice: "Matthew" }, { ...o, language: "es" })).toEqual({});
  });
  it("each picker off its default counts once in 'N changed'", () => {
    expect(soundChanged({}, o)).toBe(0); expect(soundChanged({ voice: "Amy" }, o)).toBe(1); expect(soundChanged({ voice: "Amy", mood: "warm", track: "jazz-cafe" }, o)).toBe(2);
    const base = { captions: true, coldOpen: false, language: "auto", watermarkChanged: false, fourK: false, soundOff: false, music: "auto" as const, cutout: "off" as const, split: false };
    expect(changedCount(base)).toBe(0); expect(changedCount({ ...base, sound: 2 })).toBe(2); expect(changedCount({ ...base, sound: 0 })).toBe(0);
  });
});

describe("previews are bundled with the app", () => {
  it("every offered voice and every track has its file under public/previews", () => {
    const paths = [...Object.values(caps.voices).flat().map((v) => v.preview), ...caps.tracks.map((t) => t.preview)];
    expect(paths).toHaveLength(21 + 40);
    for (const p of paths) {
      expect(p, "a preview path").toBeTruthy();
      const size = fs.statSync(path.join(PREVIEWS_DIR, p!)).size;
      expect(size).toBeGreaterThan(8000); expect(size).toBeLessThan(120000);
    }
    expect(MANIFEST.files.map((f) => f.path).sort()).toEqual([...paths].sort());   // nothing left over in the folder
    expect(MANIFEST.total_bytes).toBeLessThan(5_000_000);
    expect(previewUrl("voice/en/Ruth.mp3")).toBe("/previews/voice/en/Ruth.mp3"); expect(previewUrl(undefined)).toBeUndefined();
  });
  it("each voice sample says the voice's own name", () => {
    for (const vs of Object.values(MANIFEST.voices)) for (const v of vs) expect(v.text).toContain(v.id);
  });
});

describe("strings", () => {
  it("every new string exists in English and in Spanish", () => {
    for (const k of ["voice_hint_auto", "voice_hint_exact", "sample_play", "sample_stop", "sample_error", "sample_offline", "mood", "mood_any", "mood_hint_any", "mood_hint_mood", "track", "track_auto"]) {
      const en = translate(`cx2.sound.${k}`, "en", { language: "English", name: "Ruth" }), es = translate(`cx2.sound.${k}`, "es", { language: "Español", name: "Ruth" });
      expect(en).not.toContain("cx2."); expect(es).not.toContain("cx2."); expect(en).not.toBe(es); expect(en).not.toMatch(/[{}]/); expect(es).not.toMatch(/[{}]/);
    }
  });
});

// AI flow slice 8 (docs/NARRATION_PACE.md)
describe("slice 8: No narration and Pace", () => {
  const caps8 = parseSoundCaps({ ...VOICE_CAPS, no_narration: { id: "none", label: "Sin narración", note: "Música e imágenes" },
    pace: { param: "pace", default: "normal", title: "Ritmo", options: [{ id: "slower", label: "Más lento" }, { id: "normal", label: "Normal" }, { id: "faster", label: "Más rápido" }] } }, MUSIC_CAPS)!;
  const ctx = { caps: caps8, language: "en", musicOff: false };
  it("reads both only when the server offers them, and drops what is malformed", () => {
    expect(caps.noNarration).toBeUndefined(); expect(caps.pace).toBeUndefined();
    expect(caps8.noNarration).toEqual({ label: "Sin narración", note: "Música e imágenes" }); expect(caps8.pace?.options.map((o) => o.id)).toEqual(["slower", "normal", "faster"]);
    expect(parseSoundCaps({ ...VOICE_CAPS, no_narration: { id: "off", label: "x" }, pace: { param: "pace", title: "P", options: [{ id: "slower", label: "S" }] } }, MUSIC_CAPS)!.pace).toBeUndefined();
  });
  it("sends `voice: none` and `pace` only when chosen and offered; normal and auto send nothing; no narration sends no pace", () => {
    expect(soundRequest({ voice: "none" }, ctx)).toEqual({ voice: "none" });
    expect(soundRequest({ pace: "slower" }, ctx)).toEqual({ pace: "slower" });
    expect(soundRequest({ pace: "normal", voice: "auto" }, ctx)).toEqual({});
    expect(soundRequest({ voice: "none", pace: "faster" }, ctx)).toEqual({ voice: "none" });
    expect(soundRequest({ voice: "none", pace: "faster" }, { ...ctx, caps })).toEqual({});           // an older server: neither is sent
    expect(soundRequest({ voice: "none" }, { ...ctx, language: "fi" })).toEqual({});                  // no voice list for the language: no 'No narration' either
    expect(soundChanged({ voice: "Amy", pace: "slower" }, ctx)).toBe(2);
  });
});
