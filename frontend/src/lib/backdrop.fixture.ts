// `capabilities.looks.backdrop` exactly as the server sends it (backend/lambdas/common/stage_background.capabilities, docs/BACKGROUND_PICKER_R485.md): the tests of the
// Background choice are written against this. The pictures are one-pixel stand-ins.
const JPEG = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA=";
export const BACKDROP_SHAPES = ["16:9", "9:16", "1:1", "4:5"];
const thumbnails = () => Object.fromEntries(BACKDROP_SHAPES.map((a) => [a, JPEG]));
export const BACKDROP_JPEG = JPEG;
export const BACKDROP_FIXTURE = {
  param: "backdrop", default: "auto", available: true, title: "Background", note: "Shown behind your characters. Without characters it sits softly behind the text scenes.",
  auto: { label: "Automatic", note: "We choose a place that fits the topic." },
  options: [["office_bright", "Office"], ["meeting_glass", "Glass meeting room"], ["home_office_cosy", "Home office"], ["coworking_loft", "Loft"], ["studio_neutral", "Studio"]].map(([id, label]) => ({ id, label, thumbnails: thumbnails() })),
  custom: { available: true, label: "My own picture", note: "Your picture is shown whole, never cut or stretched. It counts as one of your attached pictures.", min_short_side: 360, soft_short_side: 720, max_bytes: 10000000, counts_as_attachment: true, safe: 0.88 },
  stage: {
    "16:9": { ground: 0.7639, figure: [0.2005, 0.5832], board: [0.368058, 0.092593, 0.888058, 0.740741] }, "9:16": { ground: 0.7111, figure: [0.2995, 0.3023], board: [0.053333, 0.166667, 0.946667, 0.37232] },
    "1:1": { ground: 0.7682, figure: [0.2995, 0.3461], board: [0.059259, 0.148148, 0.940741, 0.373722] }, "4:5": { ground: 0.8063, figure: [0.2995, 0.3824], board: [0.059259, 0.118519, 0.940741, 0.37617] },
  } as Record<string, { ground: number; figure: number[]; board: number[] }>,
  extra_credits: 0,
};
