# Watermark: "Made with" over "VideoMK" (R556, owner 5 Dec 2026)

**Ask.** The default VideoMK watermark (Free, forced; any plan on mode `videomk` with the lockup) says a small **"Made with"** above the bold **VideoMK**. No ".com". Same corner and size as today's lockup; "Made with" about 55 % of the word's capital height, a little lighter, right-aligned with the word, same shadow / ink treatment.

## What was built
* **One shared drawing function.** `engine/watermark.py` `_lockup_with_line(text)` draws the line onto the lockup artwork; every path goes through `watermark.build()` -> `Watermark`: the whole-master final stage (`final_stage.export`, 720p / 1080p / 4K), the per-segment pass of long videos (`segment_mark.py`), a re-export after a plan change (`final_stage.spec_of` with an override), previews (draft), and the `moments` presence (same artwork, same timing). Nothing else draws the lockup for a video; `cover.py` draws its own lockup on a cover (no "Made with"); the share page / OG image and the web and app players carry no lockup (checked: none in `frontend/src`, `mobile`, share).
* **The lockup box does not change.** The word sits in the lower 62 % of the artwork and the stars end before the word starts, so the free band above the word holds the line. Every layout, pinned rectangle (`tests/test_watermark_r408.py` GOLDEN_RECTS), zone, margin and shrink rule is as before; the scenes (sketchboard, locator, captions) do not move.
* **Knob `watermark_made_with_on`** (plans config; stage default `PLANS_WATERMARK_MADE_WITH_ON_DEFAULT`: **ON on QA, OFF in production**; a stored value wins; `plans_admin.py config set watermark_made_with_on true`). Read by the timeline step (`timeline.with_made_with`, called by `plan_watermark`, which the recording-led timeline also uses); it writes `made_with: "<line>"` into the timeline's watermark spec, so the final stage and the per-segment pass only read the spec. **Knob off: the spec has no `made_with`, the artwork is the old file, the output is byte-identical** (tests pin the spec and the layer pixels).
* **Modes.** `none`: no mark. `custom`: the person's logo, untouched (the line is only for mode `videomk` with style `lockup`; the mark-only style has no word to sit over). `moments`: the same lockup with the line, timing untouched. Closing card: unchanged. It comes after the content, when the always / moments mark has left, so "Made with VideoMK" is never on screen twice at once.
* **Languages** (`language.made_with_line`): en Made with, es Hecho con, fr Fait avec, de Erstellt mit, it Creato con, pt Feito com, nl Gemaakt met, pl Stworzono w, **ko 제작, ja 制作** (machine chosen; flagged in `docs/I18N_KO_JA_REVIEW.md`), any other language (fi, ar ...) the English "Made with". "VideoMK" stays in Latin. Fonts: Inter Regular, Noto Sans KR / JP Regular (bundled in the engine assets, so the render image has them).

## Platform UI zones (finding, nothing changed)
* **9:16:** the lockup is **top left under the header** (x 38..319, y 200..266 of 1080 x 1920), inside the area free of TikTok / Reels / Shorts UI (header to y 162, button column from x 950, caption band from y 1600). It is **not** in the bottom-right UI zone, so no safer corner is needed. The line sits inside the same box: no new overlap.
* **16:9:** bottom right, where a player's own controls sit (YouTube's control bar shows on hover / pause only). Unchanged.
* **1:1 and 4:5:** top left (x 38, y 38). No overlay zone.

## Samples (real renderer: `pipeline.render_chunk` + `final_stage.export`, 1080p, forced spec, opacity 0.65)
`/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/wm_made_with/` (script `make_samples.py`): `contact_sheet_crops_100pct.png` (before / after / es / ko / ja; bright, dark, busy; 16:9 / 9:16 / 4:5), `sheet_<look>_<aspect>.png` (full frame, before | after), individual frames `<look>_<aspect>_<before|after|es|ko|ja>.png`.

## Tests
`backend/tests/test_watermark_made_with_r556.py`: shared function, knob off identical, languages, sizes, aspects, modes, spec parsing, knob wiring.
