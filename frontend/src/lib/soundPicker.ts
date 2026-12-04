// R476 / R477 (docs/VOICE_MUSIC_PICKER.md): the Voice picker and the Music picker of the Video settings sheet. Pure rules only (tested in soundPicker.test.ts); the rows are
// components/app/SoundPickers.tsx and the one audio element is lib/previewPlayer.ts.
//
// Everything offered comes from capabilities (`voice.by_language`, `music.moods`, `music.tracks`); an older server lists none of it and the rows stay exactly as they were
// ("Voice: Chosen for you", "Music: Auto / Off"). The request carries a choice only when it is not the default: `voice`, `music_mood`, `music_track`.
// Previews are static files shipped with the app (public/previews/, made by backend/scripts/sound_previews.py): no API call per view.

export const AUTO = "auto";
/** AI flow slice 8 (docs/NARRATION_PACE.md): "No narration", the last item of the voice list (sent as `voice: "none"`), and the Pace row. Each only when the server offers it. */
export const NO_NARRATION = "none";
export const NORMAL_PACE = "normal";
export const PREVIEW_BASE = "/previews/";
export const MIN_VOICES = 2;

export interface VoiceOption { id: string; name: string; label: string; preview?: string }
export interface MoodOption { id: string; label: string }
export interface TrackOption { id: string; title: string; mood: string; preview?: string }
export interface SoundCaps {
  /** narration language -> the two or three voices offered for it; a language with fewer than two is absent (its row stays "Chosen for you") */
  voices: Record<string, VoiceOption[]>;
  /** the moods, WITHOUT the default one; `moodAuto` is the label of the default ("Any") */
  moods: MoodOption[]; moodAuto?: string; moodTitle?: string;
  tracks: TrackOption[]; trackTitle?: string;
  /** slice 8: offered only while the server's knob `narration_off_on` is on */
  noNarration?: { label: string; note: string };
  /** slice 8: offered only while the server's knob `pace_on` is on: slower, normal, faster */
  pace?: { title: string; options: { id: string; label: string }[] };
}

const str = (x: unknown): x is string => typeof x === "string" && x.length > 0 && x.length <= 80;
const previewPath = (x: unknown): string | undefined => (typeof x === "string" && /^(voice|music)\/[A-Za-z0-9_\-/]{1,80}\.mp3$/.test(x) && !x.includes("..") ? x : undefined);

/** `capabilities.voice` and `capabilities.music` as the pickers read them; undefined when the server offers neither picker. Anything malformed is dropped, never shown. */
export function parseSoundCaps(voice: any, music: any): SoundCaps | undefined {
  const voices: Record<string, VoiceOption[]> = {};
  if (voice && voice.param === "voice" && voice.by_language && typeof voice.by_language === "object") {
    for (const [lang, list] of Object.entries(voice.by_language)) {
      if (!/^[a-z]{2}$/.test(lang) || !Array.isArray(list)) continue;
      const ok = list.filter((v: any) => v && str(v.id) && v.id !== AUTO).map((v: any): VoiceOption => ({ id: v.id, name: str(v.name) ? v.name : v.id, label: str(v.label) ? v.label : "", ...(previewPath(v.preview) ? { preview: previewPath(v.preview) } : {}) }));
      if (ok.length >= MIN_VOICES) voices[lang] = ok.slice(0, 4);
    }
  }
  const rawMoods: any[] = music?.moods?.param === "music_mood" && Array.isArray(music.moods.options) ? music.moods.options.filter((m: any) => m && str(m.id) && str(m.label)) : [];
  const rawTracks: any[] = music?.tracks?.param === "music_track" && Array.isArray(music.tracks.options) ? music.tracks.options : [];
  const moods: MoodOption[] = rawMoods.filter((m) => m.id !== AUTO).map((m) => ({ id: m.id, label: m.label }));
  const known = new Set(moods.map((m) => m.id));
  const tracks: TrackOption[] = rawTracks.filter((t: any) => t && str(t.id) && str(t.title) && known.has(t.mood)).map((t: any) => ({ id: t.id, title: t.title, mood: t.mood, ...(previewPath(t.preview) ? { preview: previewPath(t.preview) } : {}) }));
  const usable = moods.filter((m) => tracks.some((t) => t.mood === m.id));   // a mood with no track is not a choice
  if (!Object.keys(voices).length && !usable.length) return undefined;
  const auto = rawMoods.find((m) => m.id === AUTO);
  const nn = voice?.no_narration;
  const noNarration = nn && nn.id === NO_NARRATION && str(nn.label) ? { label: nn.label, note: typeof nn.note === "string" ? nn.note.slice(0, 120) : "" } : undefined;
  const rawPace: any[] = voice?.pace?.param === "pace" && Array.isArray(voice.pace.options) ? voice.pace.options.filter((o: any) => o && ["slower", NORMAL_PACE, "faster"].includes(o.id) && str(o.label)) : [];
  const pace = rawPace.length === 3 && str(voice.pace.title) ? { title: voice.pace.title, options: rawPace.map((o) => ({ id: o.id, label: o.label })) } : undefined;
  return { voices, moods: usable, tracks, ...(auto ? { moodAuto: auto.label } : {}), ...(str(music?.moods?.title) ? { moodTitle: music.moods.title } : {}), ...(str(music?.tracks?.title) ? { trackTitle: music.tracks.title } : {}),
    ...(noNarration ? { noNarration } : {}), ...(pace ? { pace } : {}) };
}

/** The language the voice list is for: the narration language chosen in the form, else (the form says "same as my description") the language the app is shown in. */
export function voiceLanguage(formLanguage: string | undefined, uiLocale: string): string {
  return formLanguage && formLanguage !== AUTO ? formLanguage.slice(0, 2).toLowerCase() : uiLocale.slice(0, 2).toLowerCase();
}
/** The voices to offer for that language: [] hides the picker (the language has fewer than two voices, or the server lists none). */
export function voicesFor(caps: SoundCaps | undefined, language: string): VoiceOption[] {
  const list = caps?.voices[language] ?? [];
  return list.length >= MIN_VOICES ? list : [];
}
export function tracksFor(caps: SoundCaps | undefined, mood: string | undefined): TrackOption[] {
  return caps && mood && mood !== AUTO ? caps.tracks.filter((t) => t.mood === mood) : [];
}

/** What the person chose in the two pickers (absent = the default: chosen for you / any). Kept with the other sheet extras (lib/createV2.ts `SettingsExtra`). */
export interface SoundChoice { voice?: string; mood?: string; track?: string; pace?: string }
/** The choice as it can be shown and sent NOW: a voice that is not offered for the current language, a mood the server does not list, a track of another mood: back to the default. */
export function liveSound(x: SoundChoice, caps: SoundCaps | undefined, language: string): Required<SoundChoice> {
  const list = voicesFor(caps, language);
  const voice = x.voice && (list.some((v) => v.id === x.voice) || (x.voice === NO_NARRATION && !!caps?.noNarration && list.length > 0)) ? x.voice : AUTO;
  const mood = x.mood && caps?.moods.some((m) => m.id === x.mood) ? x.mood : AUTO;
  const track = x.track && mood !== AUTO && tracksFor(caps, mood).some((t) => t.id === x.track) ? x.track : AUTO;
  const pace = x.pace && caps?.pace?.options.some((o) => o.id === x.pace) && voice !== NO_NARRATION ? x.pace : NORMAL_PACE;   // no narration: there is no speech to pace
  return { voice, mood, track, pace };
}
/** Choosing a mood forgets a track of another mood; choosing "any" forgets the track. */
export function chooseMood(x: SoundChoice, mood: string, caps: SoundCaps | undefined): SoundChoice {
  const keep = x.track && mood !== AUTO && caps?.tracks.some((t) => t.id === x.track && t.mood === mood);
  return { ...x, mood: mood === AUTO ? undefined : mood, track: keep ? x.track : undefined };
}

/** The request keys. Only a choice that is not the default is sent; a track is sent with its mood (the server lets the track win); nothing while Music is Off. */
export interface SoundRequest { voice?: string; music_mood?: string; music_track?: string; pace?: string }
export function soundRequest(x: SoundChoice, o: { caps: SoundCaps | undefined; language: string; musicOff: boolean }): SoundRequest {
  if (!o.caps) return {};
  const live = liveSound(x, o.caps, o.language), out: SoundRequest = {};
  if (live.voice !== AUTO) out.voice = live.voice;
  if (live.pace !== NORMAL_PACE) out.pace = live.pace;
  if (!o.musicOff && live.mood !== AUTO) { out.music_mood = live.mood; if (live.track !== AUTO) out.music_track = live.track; }
  return out;
}
/** How many of the two pickers are off their default (for "N changed" on the summary chip). */
export function soundChanged(x: SoundChoice, o: { caps: SoundCaps | undefined; language: string; musicOff: boolean }): number {
  const r = soundRequest(x, o);
  return (r.voice ? 1 : 0) + (r.music_mood ? 1 : 0) + (r.pace ? 1 : 0);
}
/** The value shown on the closed Mood row: "Any", "Calm", or "Calm · Jazz cafe". */
export function moodValue(live: Required<SoundChoice>, caps: SoundCaps, anyLabel: string): string {
  if (live.mood === AUTO) return caps.moodAuto ?? anyLabel;
  const mood = caps.moods.find((m) => m.id === live.mood)?.label ?? live.mood;
  const track = live.track !== AUTO ? caps.tracks.find((t) => t.id === live.track)?.title : undefined;
  return track ? `${mood} · ${track}` : mood;
}
export const previewUrl = (path: string | undefined): string | undefined => (path ? PREVIEW_BASE + path : undefined);
