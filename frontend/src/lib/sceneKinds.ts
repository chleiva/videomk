// R429 W0 (D1, D5): the plain name of every scene type the server can send, and whether the web editor has a form for it.
// The server has about 40 types (engine/scenes: 10 built in plus the element registry); the web edits 8 of them as forms. Every type gets a label in the
// locale files (`editor.scene_type.<type>`), a type this list does not know yet falls back to a generic "Scene": a raw key is never shown to a person.
// `sceneKinds.test.ts` checks this list against the backend source, so a new server type without a label fails a test.

/** The scene types the web has a form for (the layout menu offers these; switching to one starts an empty scene of that type). */
export const EDITABLE_SCENE_TYPES = ["title", "bullets", "diagram", "chart", "timeline", "stat", "quote", "image"] as const;

/** Every scene type the server can put in a plan (`engine/scenes.SCENE_TYPES`, hidden ones included: a slide deck or a recording can carry them). */
export const SERVER_SCENE_TYPES = [
  "title", "bullets", "diagram", "chart", "timeline", "stat", "quote", "image", "clip", "gallery",
  "code", "equation", "versus", "table", "ranking", "matrix", "flowchart", "sequence", "scale_compare", "pictogram",
  "bar_race", "pie", "area", "stacked", "scatter", "map", "headline", "dialogue", "icons", "annotated_image",
  "photo_collage", "photo_frame", "chapter_card", "presenter", "slide", "kinetic_text", "definition", "counter", "checklist", "steps",
  "funnel", "vector_scene", "whiteboard",
] as const;

export type Tr = (key: string, params?: Record<string, string | number>) => string;

export interface SceneKind {
  type: string;
  /** The locale key of the plain label: `editor.scene_type.<type>` for a known type, `editor.scene_type.other` for any other. */
  labelKey: string;
  /** True when the web has a form for this type (layout menu, text fields). False: the scene is shown read-only and only its words can be edited. */
  editable: boolean;
  known: boolean;
}

const KNOWN = new Set<string>(SERVER_SCENE_TYPES);
const EDITABLE = new Set<string>(EDITABLE_SCENE_TYPES);

export function sceneKind(type: unknown): SceneKind {
  const t = typeof type === "string" ? type : "";
  const known = KNOWN.has(t);
  return { type: t, labelKey: known ? `editor.scene_type.${t}` : "editor.scene_type.other", editable: EDITABLE.has(t), known };
}

export const isEditableScene = (type: unknown): boolean => sceneKind(type).editable;

/** The label to show. Never returns a key: if a locale file lacks the label the generic "Scene" is shown instead. */
export function sceneLabel(type: unknown, tr: Tr): string {
  const k = sceneKind(type);
  const text = tr(k.labelKey);
  if (text && text !== k.labelKey) return text;
  const generic = tr("editor.scene_type.other");
  return generic && generic !== "editor.scene_type.other" ? generic : "Scene";
}
