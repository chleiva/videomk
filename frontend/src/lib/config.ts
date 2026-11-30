// NOTE: reconstructed. These files were swallowed by an over-broad `lib/` .gitignore rule and
// never committed; they were rebuilt from how the components use them. Prefer your local
// originals if they differ, and diff before merging.
const env = (import.meta as any).env ?? {};

export const API_BASE: string = (env.PUBLIC_API_BASE as string) || "https://backend.videomk.com";
export const AUTH_DOMAIN: string = (env.PUBLIC_AUTH_DOMAIN as string) || "https://login.videomk.com";
// The two sites (docs/WEB_REDESIGN_2026.md): marketing at videomk.com (static, public pages) and the web app at app.videomk.com. Links between them go through
// lib/links.ts so a CTA on the marketing site never hard-codes a host.
export const SITE_URL: string = ((env.PUBLIC_SITE_URL as string) || "https://videomk.com").replace(/\/+$/, "");
export const APP_URL: string = ((env.PUBLIC_APP_URL as string) || "https://app.videomk.com").replace(/\/+$/, "");
export const COGNITO_CLIENT_ID: string = (env.PUBLIC_COGNITO_CLIENT_ID as string) || "";

const u = (id: string) => encodeURIComponent(id);

export const apiGateway = {
  generateVideo: (userId: string) => `${API_BASE}/users/${u(userId)}/videos/generate`,
  listVideos: (userId: string) => `${API_BASE}/users/${u(userId)}/videos`,
  getVideo: (userId: string, videoId: string) => `${API_BASE}/users/${u(userId)}/videos/${u(videoId)}`,
  plan: (userId: string, videoId: string) => `${API_BASE}/users/${u(userId)}/videos/${u(videoId)}/plan`,
  dictation: (userId: string) => `${API_BASE}/users/${u(userId)}/dictation`,
  capabilities: (userId: string) => `${API_BASE}/users/${u(userId)}/capabilities`,
  brief: (userId: string) => `${API_BASE}/users/${u(userId)}/videos/brief`,
  quote: (userId: string) => `${API_BASE}/users/${u(userId)}/videos/quote`,
  decks: (userId: string) => `${API_BASE}/users/${u(userId)}/decks`,
  deck: (userId: string, deckId: string) => `${API_BASE}/users/${u(userId)}/decks/${u(deckId)}`,
  deckProcess: (userId: string, deckId: string) => `${API_BASE}/users/${u(userId)}/decks/${u(deckId)}/process`,
  feedback: (userId: string) => `${API_BASE}/users/${u(userId)}/feedback`,
  aiConsent: (userId: string) => `${API_BASE}/users/${u(userId)}/ai-consent`,   // R269: GET / PUT / DELETE the AI data consent
  wallet: (userId: string) => `${API_BASE}/users/${u(userId)}/wallet`,
  accountPlan: (userId: string) => `${API_BASE}/users/${u(userId)}/plan`,   // the account's plan and what can be bought (R279); `plan` above is a video's plan
  retryVideo: (userId: string, videoId: string) => `${API_BASE}/users/${u(userId)}/videos/${u(videoId)}/retry`,
  resumeVideo: (userId: string, videoId: string) => `${API_BASE}/users/${u(userId)}/videos/${u(videoId)}/resume`,
  cancelVideo: (userId: string, videoId: string) => `${API_BASE}/users/${u(userId)}/videos/${u(videoId)}/cancel`,
  edits: (userId: string, videoId: string) => `${API_BASE}/users/${u(userId)}/videos/${u(videoId)}/edits`,
};

// Legacy "questions" flow (src/pages/questions.astro). Not served by this repo's backend.
export const endpoints = {
  questions: (taskId?: string) =>
    `${(env.PUBLIC_QUESTIONS_API as string) || API_BASE}/questions${taskId ? `/${u(taskId)}` : ""}`,
};

// Social sign-in switches (build-time, default OFF). Set PUBLIC_AUTH_GOOGLE=1 / PUBLIC_AUTH_APPLE=1
// when the Cognito identity provider is configured for this environment.
const flag = (v: unknown) => ["1", "true", "on", "yes"].includes(String(v ?? "").trim().toLowerCase());
export const AUTH_GOOGLE: boolean = flag(env.PUBLIC_AUTH_GOOGLE);
export const AUTH_APPLE: boolean = flag(env.PUBLIC_AUTH_APPLE);
