// R476 / R477 (docs/VOICE_MUSIC_PICKER.md): the Voice row and the Mood row of the Video settings sheet: closed by default, opening in place (no dialog), a radio list with a
// labelled sample button per voice and track, English and Spanish, and the sheet exactly as before where the server offers no picker.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup as html } from "react-dom/server";
import { MoodRow, VoiceRow } from "./SoundPickers";
import { SettingsSheet } from "./SettingsSheet";
import type { SettingsSheetProps } from "./SettingsSheet";
import { AUTO as LOOK_AUTO, parseLooks } from "../../lib/looks";
import { LOOKS_FIXTURE } from "../../lib/looks.fixture";
import { DEFAULT_EXTRA } from "../../lib/createV2";
import { liveSound, parseSoundCaps, voicesFor } from "../../lib/soundPicker";
import { MUSIC_CAPS, VOICE_CAPS } from "../../lib/soundPicker.fixture";
import { translate } from "../../lib/i18n";

const caps = parseSoundCaps(VOICE_CAPS, MUSIC_CAPS)!;
const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);
const count = (m: string, re: RegExp) => (m.match(re) ?? []).length;
const noop = () => {};

const voice = (over: Partial<Parameters<typeof VoiceRow>[0]> = {}) => html(<VoiceRow t={en} voices={voicesFor(caps, "en")} value="auto" onChange={noop} languageName="English" exact={false} {...over} />);
const mood = (choice: Parameters<typeof liveSound>[0] = {}, over: Partial<Parameters<typeof MoodRow>[0]> = {}) => html(<MoodRow t={en} caps={caps} choice={liveSound(choice, caps, "en")} onMood={noop} onTrack={noop} {...over} />);

describe("voice row", () => {
  it("closed: one row, a button that says the label and 'Chosen for you', collapsed, no list and no audio", () => {
    const m = voice();
    expect(m).toMatch(/<button type="button" class="opt-row sp-head" aria-expanded="false"[^>]*data-testid="voice-head"><span>Voice<\/span>/);
    expect(m).toContain(">Chosen for you<"); expect(m).not.toContain('role="radiogroup"'); expect(m).not.toContain("<audio"); expect(m).not.toContain("aria-controls");
  });
  it("closed with a voice chosen: the row says its name", () => {
    expect(voice({ value: "Matthew" })).toMatch(/class="vs-value sp-head-value">Matthew</);
  });
  it("open: a radio group with 'Chosen for you' first and the three voices, each with what tells it apart", () => {
    const m = voice({ startOpen: true });
    expect(m).toMatch(/aria-expanded="true" aria-controls="[^"]+"/);
    expect(count(m, /role="radiogroup"/g)).toBe(1); expect(m).toContain('aria-label="Voice"');
    expect(count(m, /role="radio"/g)).toBe(4);
    const order = ["Chosen for you", "Ruth", "Matthew", "Amy"].map((n) => m.indexOf(`class="sp-name">${n}<`));
    expect(order.every((n) => n > 0)).toBe(true); expect([...order].sort((a, b) => a - b)).toEqual(order);
    expect(m).toContain(">Woman · United States<"); expect(m).toContain(">Man · United States<"); expect(m).toContain(">Woman · United Kingdom<");
    expect(count(m, /aria-checked="true"/g)).toBe(1); expect(m).toMatch(/aria-checked="true" tabindex="0"[^>]*data-pick="auto"/);   // the default is selected and is the one Tab stop of the group
    expect(count(m, /tabindex="-1"/g)).toBe(3);
  });
  it("open: a sample button per voice (none for 'Chosen for you'), each named for a screen reader, idle", () => {
    const m = voice({ startOpen: true });
    expect(count(m, /data-play=/g)).toBe(3);
    for (const n of ["Ruth", "Matthew", "Amy"]) expect(m).toContain(`aria-label="Play a sample of ${n}"`);
    expect(count(m, /aria-pressed="false"/g)).toBe(3); expect(count(m, /data-status="idle"/g)).toBe(3);
    expect(m).not.toContain("<audio"); expect(m).not.toContain("autoplay");
  });
  it("the chosen voice is marked by the radio state and a mark, not by colour alone", () => {
    const m = voice({ startOpen: true, value: "Amy" });
    expect(m).toMatch(/class="sp-item is-on"><button type="button" role="radio" data-rove="true" aria-checked="true" tabindex="0" class="sp-pick" data-pick="Amy"/);
    expect(count(m, /class="sp-mark"/g)).toBe(4);
  });
  it("the line under the list says which language the voices are for, and warns only when that language is our guess", () => {
    expect(voice({ startOpen: true })).toContain("Voices for videos in English. If your video is in another language, the closest voice speaks.");
    const exact = voice({ startOpen: true, exact: true });
    expect(exact).toContain("Voices for videos in English."); expect(exact).not.toContain("another language");
    expect(exact).toMatch(/<p class="hint sp-line" role="status" aria-live="polite"/);
  });
  it("Spanish: every string is translated", () => {
    const m = html(<VoiceRow t={es} voices={voicesFor(caps, "es")} value="auto" onChange={noop} languageName="Español" exact={false} startOpen />);
    expect(m).toContain(">Voz<"); expect(m).toContain(">Elegida por nosotros<"); expect(m).toContain('aria-label="Escuchar una muestra de Lupe"'); expect(m).toContain("Voces para videos en Español.");
    expect(m).not.toMatch(/cx2\./); expect(m).not.toContain("Chosen"); expect(m).not.toContain("sample");
  });
});

describe("mood row", () => {
  it("closed: 'Mood' and 'Any'; with a choice, the mood and the track", () => {
    expect(mood()).toMatch(/data-testid="mood-head"><span>Mood<\/span>.*>Any</s); expect(mood()).not.toContain('role="radiogroup"');
    expect(mood({ mood: "warm", track: "jazz-cafe" })).toContain(">Warm · Jazz cafe<");
  });
  it("open on Any: the moods as one radio group, no track list yet", () => {
    const m = mood({}, { startOpen: true });
    expect(count(m, /role="radiogroup"/g)).toBe(1); expect(count(m, /data-mood=/g)).toBe(7);
    expect(m).toMatch(/aria-checked="true" tabindex="0" class="vs-len is-on" data-mood="auto">Any</);
    expect(m).not.toContain("data-play="); expect(m).toContain("We pick the music that fits your video.");
  });
  it("open on a mood: its tracks under 'Track', 'Chosen for you' first, a sample button per track", () => {
    const m = mood({ mood: "calm" }, { startOpen: true });
    expect(count(m, /role="radiogroup"/g)).toBe(2); expect(m).toMatch(/<p class="label sp-label" id="[^"]+">Track<\/p>/); expect(m).toMatch(/role="radiogroup" aria-labelledby="[^"]+"/);
    expect(count(m, /data-kind="track"/g)).toBe(8); expect(count(m, /data-play=/g)).toBe(7);
    expect(m).toMatch(/aria-checked="true" tabindex="0" class="sp-pick" data-pick="auto" data-kind="track"/);
    expect(m).toContain('aria-label="Play a sample of Calm pad, dawn"'); expect(m).toContain("We pick a track of this mood, or you can choose one.");
  });
  it("Spanish", () => {
    const m = html(<MoodRow t={es} caps={{ ...caps, moodAuto: undefined, moodTitle: undefined, trackTitle: undefined }} choice={liveSound({ mood: "calm" }, caps, "es")} onMood={noop} onTrack={noop} startOpen />);
    expect(m).toContain(">Ambiente<"); expect(m).toContain(">Cualquiera<"); expect(m).toContain(">Pista<"); expect(m).toContain(">Elegida por nosotros<"); expect(m).not.toMatch(/cx2\./);
  });
});

// ---- inside the sheet
const looks = parseLooks(LOOKS_FIXTURE)!;
const sheetProps = (over: Partial<SettingsSheetProps> = {}): SettingsSheetProps => ({
  t: en, onClose: noop, summary: "Now: Shorts", ctx: { photos: false, deck: false }, looks, choice: LOOK_AUTO, onChoice: noop, isExperimental: () => false, cutoutExperimental: () => false, lookWhy: () => "why", colors: null,
  hasVideo: false, soundOn: true, onSound: noop, extra: DEFAULT_EXTRA, onExtra: noop, formats: [], onFormat: noop, lengths: [{ id: "auto", label: "Auto", checked: true }], onLength: noop, sizeNote: null,
  languages: [{ id: "en", label: "English" }, { id: "es", label: "Español" }], language: "auto", onLanguage: noop, captions: true, onCaptions: noop, coldOpen: false, onColdOpen: noop, coldHint: "hint",
  quality: [], resolution: "1080p", onResolution: noop, moreCredits: false, onReset: noop, ...over,
});
const sound = (language: string, choice = {}, open?: "voice" | "mood") => ({ caps, voices: voicesFor(caps, language), languageName: language, exact: false, choice: liveSound(choice, caps, language), onVoice: noop, onMood: noop, onTrack: noop, ...(open ? { open } : {}) });
const soundSection = (m: string) => m.slice(m.indexOf('id="vs-sec-sound"'), m.indexOf('id="vs-sec-extras"'));

describe("the Sound section of the sheet", () => {
  it("without the capability the section is exactly what it was: the plain voice line, Music Auto / Off, no mood row", () => {
    const before = soundSection(html(<SettingsSheet {...sheetProps()} />));
    expect(before).toContain('<div class="opt-row" data-testid="voice-row"><span>Voice</span><span class="vs-value">Chosen for you</span></div>');
    expect(before).not.toContain("sp-head"); expect(before).not.toContain("mood-row");
    expect(soundSection(html(<SettingsSheet {...sheetProps({ sound: null })} />))).toBe(before);
  });
  it("with it: Voice is a row that opens, Music Auto / Off stays, Mood sits under it; all closed, still ONE dialog", () => {
    const m = html(<SettingsSheet {...sheetProps({ sound: sound("en") })} />), s = soundSection(m);
    expect(count(m, /role="dialog"/g)).toBe(1);
    const at = ['id="vs-lang"', 'data-testid="voice-head"', 'data-testid="music-row"', 'data-testid="mood-head"'].map((x) => s.indexOf(x));
    expect(at.every((n) => n > 0)).toBe(true); expect([...at].sort((a, b) => a - b)).toEqual(at);
    expect(count(s, /aria-expanded="false"/g)).toBe(2); expect(s).not.toContain("sp-list"); expect(s).toContain(">Auto<"); expect(s).toContain(">Off<");
  });
  it("a language with fewer than two voices keeps the plain line (Finnish), and the mood row is still offered", () => {
    const s = soundSection(html(<SettingsSheet {...sheetProps({ sound: sound("fi") })} />));
    expect(s).toContain('<div class="opt-row" data-testid="voice-row"><span>Voice</span><span class="vs-value">Chosen for you</span></div>'); expect(s).toContain('data-testid="mood-head"');
  });
  it("Music Off hides the mood row (only what applies is shown)", () => {
    const s = soundSection(html(<SettingsSheet {...sheetProps({ sound: sound("en", { mood: "calm" }), extra: { ...DEFAULT_EXTRA, music: "off" } })} />));
    expect(s).not.toContain("mood-row"); expect(s).toContain('data-testid="voice-head"');
  });
});

// AI flow slice 8 (docs/NARRATION_PACE.md): "No narration" as the last item of the voice list and the Pace row under Voice; both only where the server offers them
describe("slice 8: No narration and Pace", () => {
  const caps8 = parseSoundCaps({ ...VOICE_CAPS, no_narration: { id: "none", label: "No narration", note: "Music, pictures and captions" },
    pace: { param: "pace", default: "normal", title: "Pace", options: [{ id: "slower", label: "Slower" }, { id: "normal", label: "Normal" }, { id: "faster", label: "Faster" }] } }, MUSIC_CAPS)!;
  const s8 = (choice = {}) => ({ caps: caps8, voices: voicesFor(caps8, "en"), languageName: "English", exact: false, choice: liveSound(choice, caps8, "en"), onVoice: noop, onMood: noop, onTrack: noop, onPace: noop });
  it("without the knobs nothing changes: no 'No narration' item, no Pace row", () => {
    const s = soundSection(html(<SettingsSheet {...sheetProps({ sound: sound("en") })} />));
    expect(s).not.toContain("pace-row"); expect(voice({ startOpen: true })).not.toContain('data-pick="none"');
  });
  it("'No narration' is the LAST item of the voice list, with its one quiet line and no sample button", () => {
    const m = html(<VoiceRow t={en} voices={voicesFor(caps8, "en")} value="auto" onChange={noop} languageName="English" exact={false} startOpen noNarration={caps8.noNarration} />);
    expect(count(m, /role="radio"/g)).toBe(5); expect(count(m, /data-play=/g)).toBe(3);
    expect(m.lastIndexOf('data-pick="none"')).toBeGreaterThan(m.indexOf('data-pick="Amy"'));
    expect(m).toContain(">Music, pictures and captions<");
    const chosen = html(<VoiceRow t={en} voices={voicesFor(caps8, "en")} value="none" onChange={noop} languageName="English" exact={false} noNarration={caps8.noNarration} />);
    expect(chosen).toMatch(/class="vs-value sp-head-value">No narration</);
    const open = html(<VoiceRow t={en} voices={voicesFor(caps8, "en")} value="none" onChange={noop} languageName="English" exact={false} startOpen noNarration={caps8.noNarration} />);
    expect(open).toContain("Nothing is spoken. Captions stay on: they carry your words."); expect(open).not.toContain("closest voice speaks");
  });
  it("Pace is a three-step segmented control under Voice, in the style of Music; hidden while there is no narration", () => {
    const s = soundSection(html(<SettingsSheet {...sheetProps({ sound: s8() })} />));
    const at = ['data-testid="voice-head"', 'data-testid="pace-row"', 'data-testid="music-row"'].map((x) => s.indexOf(x));
    expect(at.every((n) => n > 0)).toBe(true); expect([...at].sort((a, b) => a - b)).toEqual(at);
    const pace = s.slice(s.indexOf('data-testid="pace-row"'), s.indexOf('data-testid="music-row"'));
    expect(pace).toContain('<p class="label" id="vs-pace-l">Pace</p>'); expect(pace).toContain('class="vm-seg" role="radiogroup" aria-label="Pace"');
    expect(count(pace, /role="radio"/g)).toBe(3); expect(pace).toMatch(/aria-checked="true"[^>]*>Normal</);
    expect(soundSection(html(<SettingsSheet {...sheetProps({ sound: s8({ voice: "none" }) })} />))).not.toContain("pace-row");
    expect(soundSection(html(<SettingsSheet {...sheetProps({ sound: s8({ pace: "slower" }) })} />))).toMatch(/aria-checked="true"[^>]*>Slower</);
  });
});
