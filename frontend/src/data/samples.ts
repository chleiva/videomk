// The sample videos on the home page (public/samples/). Rules (docs/WEB_REDESIGN_2026.md section 7, docs/WEBSITE_SPRINT1_2026-12-01.md):
//  - every video is a REAL VideoMK output made through the real pipeline (nothing mocked); the files here are short cuts (<= 30 s) with their sound;
//  - `prompt` is shown with the video ONLY when it is the real prompt that produced it (an excerpt taken word for word is allowed); `null` means "title only".
//    R309: the prompts of volcano, bolsa, bees, focus and pulpo were read from the video records on QA (the words the request was sent with); the two long dictated
//    requests behind `jobs` and `agents` stay out (they are not sentences a visitor could read), so those two show their subject;
//  - no personal photos or identifiable people (the Majorca family videos were left out on purpose);
//  - features that are not live for everybody yet (animated backgrounds, cartoon scenes) are not shown.
// The hero of each language is narrated in that language and has TWO files: 1080p for wide screens (`file1080`), 720p for phones (`file`).
// To add a sample: encode a cut (H.264, faststart; hero <= 7 MB at 1080p and <= 3 MB at 720p, others <= 4.5 MB), a WebP poster taken past the first second
// (<= 90 KB hero, <= 35 KB others), add a row here.
export type Aspect = "wide" | "tall" | "square" | "portrait";
export interface Sample {
  id: string;
  file: string;        // /samples/<id>.mp4
  file1080?: string;   // the hero's sharp file for wide screens (shown up to full bleed)
  made?: string;       // the day the video was made (JSON-LD uploadDate), heroes only
  poster: string;      // /samples/<id>.webp
  width: number;
  height: number;
  seconds: number;
  aspect: Aspect;
  lang: "en" | "es";   // narration language
  title: Record<"en" | "es", string>;   // what the video is about (the plan title, in the narration language; the other language gets a translation of it)
  prompt: string | null;               // verbatim excerpt of the real prompt, or null
  promptShort?: string;                // a shorter word-for-word excerpt of `prompt` (shown over the hero video)
  description: Record<"en" | "es", string>;
}

export const SAMPLES: Sample[] = [
  {
    id: "volcano", file: "/samples/volcano.mp4", file1080: "/samples/volcano-1080.mp4", poster: "/samples/volcano.webp", width: 1920, height: 1080, seconds: 30, aspect: "wide", lang: "en", made: "2026-11-27",
    title: { en: "How a volcano erupts: magma, gas and pressure", es: "Cómo entra en erupción un volcán: magma, gas y presión" },
    promptShort: "How a volcano erupts",
    prompt: "How a volcano erupts: magma, pressure and lava, with one key number",
    description: { en: "Footage, a step-by-step diagram and a closing line, narrated and captioned.", es: "Imágenes de video, un diagrama paso a paso y una frase final, con narración y subtítulos." },
  },
  {
    id: "bolsa", file: "/samples/bolsa.mp4", file1080: "/samples/bolsa-1080.mp4", poster: "/samples/bolsa.webp", width: 1920, height: 1080, seconds: 30, aspect: "wide", lang: "es", made: "2026-11-27",
    title: { en: "How the stock market works, made simple", es: "Cómo funciona la bolsa de valores, fácil" },
    promptShort: "Cómo funciona la bolsa de valores",
    prompt: "Cómo funciona la bolsa de valores, explicado fácil",
    description: { en: "Drawn by hand on a board while the narration explains it, in Spanish.", es: "Dibujado a mano en una pizarra mientras la narración lo explica." },
  },
  {
    id: "bees", file: "/samples/bees.mp4", poster: "/samples/bees.webp", width: 1280, height: 720, seconds: 30, aspect: "wide", lang: "en",
    title: { en: "How bees turn nectar into honey", es: "Cómo convierten las abejas el néctar en miel" },
    prompt: "A one-minute video about how bees make honey",
    description: { en: "Stock footage and photos, a step-by-step diagram and a closing line.", es: "Imágenes y fotos con licencia, un diagrama paso a paso y una frase final." },
  },
  {
    id: "focus", file: "/samples/focus.mp4", poster: "/samples/focus.webp", width: 540, height: 960, seconds: 30, aspect: "tall", lang: "en",
    title: { en: "3 quick tips to focus while studying", es: "3 consejos rápidos para concentrarte al estudiar" },
    prompt: "Three quick tips to focus when studying",
    description: { en: "Made for TikTok, Reels and Shorts: 30 seconds, vertical, big type.", es: "Pensado para TikTok, Reels y Shorts: 30 segundos, vertical, letra grande." },
  },
  {
    id: "jobs", file: "/samples/jobs.mp4", poster: "/samples/jobs.webp", width: 720, height: 720, seconds: 28, aspect: "square", lang: "en",
    title: { en: "Your job in 10 years: what AI really changes", es: "Tu trabajo dentro de 10 años: qué cambia de verdad la IA" },
    prompt: null,
    description: { en: "Charts, a comparison and a quote, researched from current sources.", es: "Gráficos, una comparación y una cita, con investigación de fuentes actuales." },
  },
  {
    id: "agents", file: "/samples/agents.mp4", poster: "/samples/agents.webp", width: 640, height: 800, seconds: 30, aspect: "portrait", lang: "en",
    title: { en: "AI agents and jobs: where 2026 leads by 2031", es: "Agentes de IA y empleo: hacia dónde va 2026 hasta 2031" },
    prompt: null,
    description: { en: "Big numbers, a ring chart and a ranked list for the Instagram feed.", es: "Cifras grandes, un gráfico circular y un ranking para el feed de Instagram." },
  },
  {
    id: "forest", file: "/samples/forest.mp4", poster: "/samples/forest.webp", width: 1280, height: 720, seconds: 28, aspect: "wide", lang: "en",
    title: { en: "How a forest breathes and why forests matter", es: "Cómo respira un bosque y por qué importa" },
    promptShort: "A calm explainer about how a forest breathes and why forests matter",
    prompt: "A calm explainer about how a forest breathes and why forests matter: how trees take in carbon dioxide and release oxygen, how roots and soil store carbon, and how a forest keeps the air and water clean. Please use real video footage of forests wherever it fits. Warm, gentle, wonder-filled tone.",
    description: { en: "Footage, a counting statistic and an animated list, narrated and captioned.", es: "Imágenes de video, una estadística animada y una lista, con narración y subtítulos." },
  },
  {
    id: "pulpo", file: "/samples/pulpo.mp4", poster: "/samples/pulpo.webp", width: 1280, height: 720, seconds: 15, aspect: "wide", lang: "es",
    title: { en: "The octopus: eight arms and a lot of brain", es: "El dato curioso del pulpo: ocho brazos y mucho cerebro" },
    prompt: "Un dato curioso sobre los pulpos",
    description: { en: "A 15-second fact in Spanish, with kinetic type.", es: "Un dato de 15 segundos en español, con texto animado." },
  },
];

const byId = (id: string): Sample => SAMPLES.find((s) => s.id === id) as Sample;
/** The video shown big at the top of the page: narrated in the page's language, with the sentence that made it (audit S01). */
export const HEROES: Record<"en" | "es", Sample> = { en: byId("volcano"), es: byId("bolsa") };
export function heroFor(locale: "en" | "es"): Sample { return HEROES[locale]; }
/** English hero (kept for callers that have no language). */
export const HERO = HEROES.en;
/** "Any shape": one real video per shape (16:9, 9:16, 1:1, 4:5), then two more wide ones. The wide slot of the Spanish page is narrated in Spanish; a page never repeats its own hero. */
export function shapesFor(locale: "en" | "es"): { shapes: Sample[]; more: Sample[] } {
  const wide = locale === "es" ? byId("pulpo") : byId("bees");
  const more = locale === "es" ? [byId("volcano"), byId("bees")] : [byId("forest"), byId("pulpo")];
  return { shapes: [wide, byId("focus"), byId("jobs"), byId("agents")], more };
}
/** Every sample under the hero, in page order. */
export function galleryFor(locale: "en" | "es"): Sample[] {
  const g = shapesFor(locale);
  return [...g.shapes, ...g.more];
}
export const ASPECT_KEY: Record<Aspect, string> = { wide: "gallery.aspect_wide", tall: "gallery.aspect_tall", square: "gallery.aspect_square", portrait: "gallery.aspect_portrait" };
