// The capabilities answer of the Voice and Music pickers as the server gives it (backend/lambdas/common/sound_choice.py `capabilities`), rebuilt for tests from the bundled
// manifest (public/previews/manifest.json: the same voices, moods and tracks), with the English labels.
import fs from "node:fs";
import path from "node:path";

export const PREVIEWS_DIR = path.resolve(__dirname, "../../public/previews");
export const MANIFEST = JSON.parse(fs.readFileSync(path.join(PREVIEWS_DIR, "manifest.json"), "utf8")) as {
  voices: Record<string, { id: string; gender: string; locale: string; preview: string; text: string }[]>; moods: string[];
  tracks: { id: string; title: string; mood: string; preview: string }[]; files: { path: string; bytes: number }[]; total_bytes: number;
};
const REGION: Record<string, string> = { "en-US": "United States", "en-GB": "United Kingdom", "es-US": "Latin America", "es-ES": "Spain", "fr-FR": "France", "fr-CA": "Canada", "de-DE": "Germany", "de-AT": "Austria", "it-IT": "Italy", "pt-BR": "Brazil", "nl-BE": "Belgium", "nl-NL": "Netherlands", "pl-PL": "Poland" };
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export const VOICE_CAPS = {
  chosen_for_you: true, options: [], title: "Voice", note: "Chosen for you to fit the video", param: "voice", default: "auto", auto_label: "Chosen for you",
  by_language: Object.fromEntries(Object.entries(MANIFEST.voices).map(([lang, vs]) => [lang, vs.map((v) => ({ id: v.id, name: v.id, gender: v.gender, locale: v.locale, label: `${v.gender === "female" ? "Woman" : "Man"} · ${REGION[v.locale]}`, preview: v.preview }))])),
};
export const MUSIC_CAPS = {
  param: "music", default: "auto", title: "Music", options: [{ id: "auto", label: "Auto" }, { id: "off", label: "Off" }],
  moods: { param: "music_mood", default: "auto", title: "Mood", options: [{ id: "auto", label: "Any" }, ...MANIFEST.moods.map((m) => ({ id: m, label: cap(m) }))] },
  tracks: { param: "music_track", default: "auto", title: "Track", auto_label: "Chosen for you", options: MANIFEST.tracks },
};
