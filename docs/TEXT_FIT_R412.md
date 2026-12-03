# Text fit guarantee (R412, owner 3 Dec 2026)

Cause of the owner's cut-off headline ('Amad a vuestros enemigos', 9:16 stock video): `viz_scenes._draw_word` asked `Canvas.fit_text` for a size, threw the wrapped lines away and drew the
whole phrase on one line at that size. Nothing else was wrong with the sizes.

`engine/text_fit.py` is the one fit module (pure; the caller passes a real-font `measure(text, size)`):
1. the largest size that fits the safe box with balanced word-boundary lines; the box is first reduced by stroke / shadow padding, entrance overshoot and slide (`Excursion`; `headline_motion.max_excursion`);
2. at the minimum size very long words are broken (`break_word`: hyphen only inside a word of letters; numbers, emoji, CJK and no-space strings break bare; combining marks, joiners and flags are never split);
3. past `max_lines` or the box height: a clean `...` as the last step.
`verify(...)` is the hard post-check over every animation frame. Anything but a plain fit is counted (`text_fit.stats()`, log line `text_fit_degraded`).

Adopted by: the big word over a clip / photo (`_draw_word`), credit lines (`_credit_line`), karaoke captions and the translation row, scene headings, kinetic text, `Canvas.wrap` (a word wider than the box
is cut, `break_words=False` keeps the old shrink-first behaviour inside `fit_text`) and `Canvas.fit_text` (width is never let to overflow). Not changed: the watermark (its place and artwork are pinned),
card scenes and the whiteboard fitter (they can call `text_fit.fit_block` later).

Tests: `backend/tests/test_text_fit_r408.py` (golden matrix of scene types x aspect ratios x es/en/de/pt/fr x length extremes, the owner's case, caption/headline overlap, random-string property test,
excursion proof). Set `TEXTFIT_PNG_DIR` to save review images.
