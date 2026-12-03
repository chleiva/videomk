// What the server answers for the brand kit (GET .../watermark?kit=brand), for the UI tests and the design stills. In a .ts file on purpose: a brand colour is a literal
// colour by nature, and no .tsx file may hold one (styles/tokens.test.ts).
export const YELLOW = "#ffdd00", GREEN = "#00ff00", PAPER_TITLE = "#756600";
export const BRAND_CAPS = { fonts: [{ id: "inter", label: "Inter", kind: "sans" }, { id: "playfair", label: "Playfair Display", kind: "serif" }, { id: "mono", label: "DejaVu Sans Mono", kind: "mono" }], default_font: "inter", line_max: 60, logo: { max_bytes: 2097152, types: ["image/png", "image/jpeg", "image/svg+xml"] }, corner_logo: { available: false } };
export const BRAND_SAVED = { exists: true, colour: YELLOW, font: "playfair", closing_card: true, line: "Visit acme.example", corner_logo: false, has_logo: true, logo_url: "https://b.example/logo.png",
  preview: { midnight: { background: "#0a0e20", accent: YELLOW, title: YELLOW, adjusted: false }, paper: { background: "#fbf8f3", accent: "#968200", title: PAPER_TITLE, adjusted: true }, sunrise: { background: "#1c1042", accent: YELLOW, title: YELLOW, adjusted: false } } };
