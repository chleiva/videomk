// R429 W0 (D1, D5): every scene type the server can send has a plain label in English and Spanish, and a raw key is never what a person sees.
import { describe, expect, it } from "vitest";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { translate } from "./i18n";
import { SCENE_TYPES } from "./editor";
import { EDITABLE_SCENE_TYPES, SERVER_SCENE_TYPES, isEditableScene, sceneKind, sceneLabel } from "./sceneKinds";

const en = (k: string, p?: Record<string, string | number>) => translate(k, "en", p);
const es = (k: string, p?: Record<string, string | number>) => translate(k, "es", p);

const scenesDir = fileURLToPath(new URL("../../../backend/lambdas/engine/scenes/", import.meta.url));

/** The backend's own list, read from source: the 10 built-in types in `scenes/__init__.py` plus every `Element("name", ...)` or `name="..."` registered in `scenes/elements/*.py`. */
function backendTypes(): string[] {
  const out = new Set<string>();
  const init = readFileSync(`${scenesDir}__init__.py`, "utf8");
  const block = init.slice(init.indexOf("SCENES:"), init.indexOf("from .registry"));
  for (const m of block.matchAll(/^\s+"([a-z_]+)":\s*\(/gm)) out.add(m[1]);
  for (const f of readdirSync(`${scenesDir}elements`).filter((n) => n.endsWith(".py") && !n.startsWith("_"))) {
    const src = readFileSync(`${scenesDir}elements/${f}`, "utf8");
    for (const m of src.matchAll(/\bElement\(\s*(?:name=)?"([a-z_]+)"/g)) out.add(m[1]);
    for (const m of src.matchAll(/\bElement\(\s*\n\s+name="([a-z_]+)"/g)) out.add(m[1]);
  }
  return [...out];
}

describe("scene kinds", () => {
  it("has a label for every type the backend registers (a new server type without a label fails here)", () => {
    expect(existsSync(`${scenesDir}registry.py`)).toBe(true);
    const server = backendTypes();
    expect(server.length).toBeGreaterThanOrEqual(40);
    const missing = server.filter((t) => !(SERVER_SCENE_TYPES as readonly string[]).includes(t));
    expect(missing, `server scene types with no label in sceneKinds.ts: ${missing.join(", ")}`).toEqual([]);
    const extra = (SERVER_SCENE_TYPES as readonly string[]).filter((t) => !server.includes(t));
    expect(extra, `labels for types the backend no longer has: ${extra.join(", ")}`).toEqual([]);
  });

  it.each(SERVER_SCENE_TYPES.map((t) => [t]))("%s has a plain label in English and Spanish, never its key", (t) => {
    const k = sceneKind(t);
    expect(k.known).toBe(true);
    for (const [tr, name] of [[en, "en"], [es, "es"]] as const) {
      const label = sceneLabel(t, tr);
      expect(label, `${t} ${name}`).not.toContain("editor.");
      expect(label, `${t} ${name}`).not.toContain("scene_type");
      expect(label.trim().length, `${t} ${name}`).toBeGreaterThan(1);
      expect(tr(k.labelKey), `${k.labelKey} missing in ${name}`).not.toBe(k.labelKey);
    }
  });

  it("no two types share a label in a language (two chips that read the same would hide a difference)", () => {
    for (const tr of [en, es]) {
      const seen = new Map<string, string>();
      for (const t of SERVER_SCENE_TYPES) {
        const l = sceneLabel(t, tr).toLowerCase();
        expect(seen.has(l), `"${l}" is the label of both ${seen.get(l)} and ${t}`).toBe(false);
        seen.set(l, t);
      }
    }
  });

  it("the two types the owner saw as raw keys now read as Video clip and Map", () => {
    expect(sceneLabel("clip", en)).toBe("Video clip");
    expect(sceneLabel("map", en)).toBe("Map");
    expect(sceneLabel("clip", es)).toBe("Clip de video");
    expect(sceneLabel("map", es)).toBe("Mapa");
    expect(sceneLabel("stat", en)).toBe("Key number");
    expect(sceneLabel("image", en)).toBe("Picture");
  });

  it("a type the web has never heard of shows the generic Scene (never a key), also for junk input", () => {
    for (const t of ["hologram", "", "editor.scene_type.clip", undefined, null, 7]) {
      expect(sceneLabel(t, en)).toBe("Scene");
      expect(sceneLabel(t, es)).toBe("Escena");
      expect(sceneKind(t).known).toBe(false);
      expect(sceneKind(t).editable).toBe(false);
    }
  });

  it("falls back to Scene even when a locale function returns the key (a label missing from the catalogue)", () => {
    const echo = (k: string) => k;
    expect(sceneLabel("clip", echo)).toBe("Scene");
    expect(sceneLabel("clip", () => "")).toBe("Scene");
  });

  it("exactly the 8 types the web has forms for are editable, and they are the types emptyScene can make", () => {
    expect([...EDITABLE_SCENE_TYPES]).toEqual([...SCENE_TYPES]);
    for (const t of SERVER_SCENE_TYPES) expect(isEditableScene(t), t).toBe((EDITABLE_SCENE_TYPES as readonly string[]).includes(t));
    for (const t of ["clip", "gallery", "map", "whiteboard", "slide", "presenter"]) expect(isEditableScene(t), t).toBe(false);
  });
});
