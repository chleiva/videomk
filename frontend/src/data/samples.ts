// The sample videos on the home page (public/samples/). Rules (docs/WEB_REDESIGN_2026.md section 7, docs/WEBSITE_SPRINT1_2026-12-01.md):
//  - every video is a REAL VideoMK output made through the real pipeline (nothing mocked); the files here are short cuts (up to 36 s) with their sound:
//    30 s is the guideline; `bakery` (35.5 s, owner's pick 4 Dec 2026) is kept whole because a cut would drop its closing line (the address) and the
//    'Made with VideoMK' end card;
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
  title: Record<"en" | "es" | "ko" | "ja", string>;   // ko, ja: machine translation (4 Dec 2026, docs/I18N_KO_JA_REVIEW.md)   // what the video is about (the plan title, in the narration language; the other language gets a translation of it)
  prompt: string | null;               // verbatim excerpt of the real prompt, or null
  promptShort?: string;                // a shorter word-for-word excerpt of `prompt` (shown over the hero video)
  description: Record<"en" | "es" | "ko" | "ja", string>;
}

export const SAMPLES: Sample[] = [
  {
    id: "volcano", file: "/samples/volcano.mp4", file1080: "/samples/volcano-1080.mp4", poster: "/samples/volcano.webp", width: 1920, height: 1080, seconds: 30, aspect: "wide", lang: "en", made: "2026-11-27",
    title: { en: "How a volcano erupts: magma, gas and pressure", es: "Cómo entra en erupción un volcán: magma, gas y presión", ko: "화산은 어떻게 분화할까: 마그마, 가스, 압력", ja: "火山はどう噴火するのか：マグマ、ガス、圧力" },
    promptShort: "How a volcano erupts",
    prompt: "How a volcano erupts: magma, pressure and lava, with one key number",
    description: { en: "Footage, a step-by-step diagram and a closing line, narrated and captioned.", es: "Imágenes de video, un diagrama paso a paso y una frase final, con narración y subtítulos.", ko: "영상, 단계별 다이어그램, 마무리 문장. 내레이션과 자막 포함.", ja: "映像、ステップごとの図解、締めの一言。ナレーションと字幕付き。" },
  },
  {
    id: "bolsa", file: "/samples/bolsa.mp4", file1080: "/samples/bolsa-1080.mp4", poster: "/samples/bolsa.webp", width: 1920, height: 1080, seconds: 30, aspect: "wide", lang: "es", made: "2026-11-27",
    title: { en: "How the stock market works, made simple", es: "Cómo funciona la bolsa de valores, fácil", ko: "주식 시장은 어떻게 움직일까, 쉽게 정리", ja: "株式市場のしくみをやさしく解説" },
    promptShort: "Cómo funciona la bolsa de valores",
    prompt: "Cómo funciona la bolsa de valores, explicado fácil",
    description: { en: "Drawn by hand on a board while the narration explains it, in Spanish.", es: "Dibujado a mano en una pizarra mientras la narración lo explica.", ko: "내레이션이 설명하는 동안 보드에 손으로 그려요. 스페인어로 만든 동영상이에요.", ja: "ナレーションの説明に合わせてボードに手描きします。スペイン語の動画です。" },
  },
  {
    id: "bees", file: "/samples/bees.mp4", poster: "/samples/bees.webp", width: 1280, height: 720, seconds: 30, aspect: "wide", lang: "en",
    title: { en: "How bees turn nectar into honey", es: "Cómo convierten las abejas el néctar en miel", ko: "꿀벌은 어떻게 꽃꿀을 꿀로 바꿀까", ja: "ミツバチはどうやって花の蜜をはちみつに変えるのか" },
    prompt: "A one-minute video about how bees make honey",
    description: { en: "Stock footage and photos, a step-by-step diagram and a closing line.", es: "Imágenes y fotos con licencia, un diagrama paso a paso y una frase final.", ko: "스톡 영상과 사진, 단계별 다이어그램, 마무리 문장.", ja: "ストック映像と写真、ステップごとの図解、締めの一言。" },
  },
  {
    id: "bakery", file: "/samples/bakery.mp4", poster: "/samples/bakery.webp", width: 1280, height: 720, seconds: 36, aspect: "wide", lang: "en",
    title: { en: "Rosa's Bakery: bread made by hand", es: "La panadería de Rosa: pan hecho a mano", ko: "로사의 빵집: 손으로 만드는 빵", ja: "ローザのベーカリー：手でこねるパン" },
    // R532: made on QA on 4 Dec 2026 from the "use my text as written" request below (the bakery and its street are invented; the narration is the request's own text)
    promptShort: "Use my text as written: Every morning at five, the ovens at Rosa's Bakery are warm.",
    prompt: "Use my text as written: Every morning at five, the ovens at Rosa's Bakery are warm. Our bakers knead the dough by hand and let it rise slowly, the way it has been done for three generations.",
    description: { en: "A shop's own words read as written, over bakery footage and photos, with captions and music.", es: "El texto de una tienda leído tal cual, sobre imágenes y fotos de panadería, con subtítulos y música.", ko: "가게가 쓴 글을 그대로 읽어요. 빵집 영상과 사진, 자막과 음악 포함.", ja: "お店の文章をそのまま読み上げ。ベーカリーの映像と写真、字幕と音楽付き。" },
  },
  {
    id: "focus", file: "/samples/focus.mp4", poster: "/samples/focus.webp", width: 540, height: 960, seconds: 30, aspect: "tall", lang: "en",
    title: { en: "3 quick tips to focus while studying", es: "3 consejos rápidos para concentrarte al estudiar", ko: "공부할 때 집중하는 3가지 빠른 팁", ja: "勉強に集中するための3つのコツ" },
    prompt: "Three quick tips to focus when studying",
    description: { en: "Made for TikTok, Reels and Shorts: 30 seconds, vertical, big type.", es: "Pensado para TikTok, Reels y Shorts: 30 segundos, vertical, letra grande.", ko: "TikTok, 릴스, 쇼츠용: 30초, 세로형, 큰 글씨.", ja: "TikTok、リール、ショート向け：30秒、縦型、大きな文字。" },
  },
  {
    id: "jobs", file: "/samples/jobs.mp4", poster: "/samples/jobs.webp", width: 720, height: 720, seconds: 28, aspect: "square", lang: "en",
    title: { en: "Your job in 10 years: what AI really changes", es: "Tu trabajo dentro de 10 años: qué cambia de verdad la IA", ko: "10년 후 내 일자리: AI가 실제로 바꾸는 것", ja: "10年後の仕事：AIが本当に変えること" },
    prompt: null,
    description: { en: "Charts, a comparison and a quote, researched from current sources.", es: "Gráficos, una comparación y una cita, con investigación de fuentes actuales.", ko: "최신 자료를 조사해 만든 차트, 비교, 인용문.", ja: "最新の情報源をもとにしたグラフ、比較、引用。" },
  },
  {
    id: "agents", file: "/samples/agents.mp4", poster: "/samples/agents.webp", width: 640, height: 800, seconds: 30, aspect: "portrait", lang: "en",
    title: { en: "AI agents and jobs: where 2026 leads by 2031", es: "Agentes de IA y empleo: hacia dónde va 2026 hasta 2031", ko: "AI 에이전트와 일자리: 2026년에서 2031년까지", ja: "AIエージェントと雇用：2026年から2031年へ" },
    prompt: null,
    description: { en: "Big numbers, a ring chart and a ranked list for the Instagram feed.", es: "Cifras grandes, un gráfico circular y un ranking para el feed de Instagram.", ko: "Instagram 피드용 큰 숫자, 도넛 차트, 순위 목록.", ja: "Instagramフィード向けの大きな数字、ドーナツグラフ、ランキング。" },
  },
  {
    id: "forest", file: "/samples/forest.mp4", poster: "/samples/forest.webp", width: 1280, height: 720, seconds: 28, aspect: "wide", lang: "en",
    title: { en: "How a forest breathes and why forests matter", es: "Cómo respira un bosque y por qué importa", ko: "숲은 어떻게 숨 쉴까, 그리고 숲이 중요한 이유", ja: "森はどう呼吸するのか、そして森が大切な理由" },
    promptShort: "A calm explainer about how a forest breathes and why forests matter",
    prompt: "A calm explainer about how a forest breathes and why forests matter: how trees take in carbon dioxide and release oxygen, how roots and soil store carbon, and how a forest keeps the air and water clean. Please use real video footage of forests wherever it fits. Warm, gentle, wonder-filled tone.",
    description: { en: "Footage, a counting statistic and an animated list, narrated and captioned.", es: "Imágenes de video, una estadística animada y una lista, con narración y subtítulos.", ko: "영상, 숫자가 올라가는 통계, 애니메이션 목록. 내레이션과 자막 포함.", ja: "映像、カウントアップする統計、アニメーション付きリスト。ナレーションと字幕付き。" },
  },
  {
    id: "pulpo", file: "/samples/pulpo.mp4", poster: "/samples/pulpo.webp", width: 1280, height: 720, seconds: 15, aspect: "wide", lang: "es",
    title: { en: "The octopus: eight arms and a lot of brain", es: "El dato curioso del pulpo: ocho brazos y mucho cerebro", ko: "문어: 여덟 개의 팔과 뛰어난 두뇌", ja: "タコ：8本の腕と優れた頭脳" },
    prompt: "Un dato curioso sobre los pulpos",
    description: { en: "A 15-second fact in Spanish, with kinetic type.", es: "Un dato de 15 segundos en español, con texto animado.", ko: "움직이는 글자로 전하는 15초 스페인어 상식.", ja: "動く文字で伝える15秒のスペイン語豆知識。" },
  },
];

const byId = (id: string): Sample => SAMPLES.find((s) => s.id === id) as Sample;
/** The video shown big at the top of the page: narrated in the page's language, with the sentence that made it (audit S01). */
export const HEROES: Record<"en" | "es", Sample> = { en: byId("volcano"), es: byId("bolsa") };
/** Korean and Japanese pages have no video narrated in their language yet: they show the English set (titles translated). */
export function heroFor(locale: string): Sample { return locale === "es" ? HEROES.es : HEROES.en; }
/** English hero (kept for callers that have no language). */
export const HERO = HEROES.en;
/** "Any shape": one real video per shape (16:9, 9:16, 1:1, 4:5), then four more wide ones. The wide slot of the Spanish page is narrated in Spanish; a page never repeats its own hero. */
export function shapesFor(locale: string): { shapes: Sample[]; more: Sample[] } {
  const wide = locale === "es" ? byId("pulpo") : byId("bees");
  // two rows of two on wide screens (.mk-more is a 2-column grid): the bakery joins both pages (R532), and each page adds the other language's hero so the grid stays even
  const more = locale === "es" ? [byId("volcano"), byId("bees"), byId("bakery"), byId("forest")] : [byId("forest"), byId("pulpo"), byId("bakery"), byId("bolsa")];
  return { shapes: [wide, byId("focus"), byId("jobs"), byId("agents")], more };
}
/** Every sample under the hero, in page order. */
export function galleryFor(locale: string): Sample[] {
  const g = shapesFor(locale);
  return [...g.shapes, ...g.more];
}
export const ASPECT_KEY: Record<Aspect, string> = { wide: "gallery.aspect_wide", tall: "gallery.aspect_tall", square: "gallery.aspect_square", portrait: "gallery.aspect_portrait" };
