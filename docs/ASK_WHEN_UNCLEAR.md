# Ask when the request is unclear (R338)

Owner rule, 1 Dec 2026: when a request is open-ended or unclear, ALWAYS go back to the person and ask, instead of guessing at an open wish. A clear request still goes straight through with no question.

## Cause of the regression
`common/intake.check()` threw the questions away whenever any photo or clip was attached (commit b2c0252f, 28 Nov 2026, "own clips are the subject"), and the `_QUESTIONS` prompt said "when in doubt do not ask" and "with media ask nothing". Before that (c388a632) questions were allowed with media (up to 3); b2c0252f also cut them to one per turn.

## The rule
Ask when two reasonable videos would differ materially. Code, not prompt, decides with media attached (`common/ask_effect.py`):
- never when the words name a concrete result (subtitles, cut, dub, crop, landscape, left/right, sketchboard, "as it is" ...) or are longer than 60 words;
- otherwise ask when the words are an open-ended wish ("professional", "world class", "better", "improve", "anything", "edit my video", "something nice", and Spanish) or the request check typed one (`edit.illustrate` alone);
- the model's own question is not enough with media (its reasons are met by the pictures); with nothing attached the model's single question stands, as before;
- video clips attached: the two FIXED questions `layout` ("how should the video look with your recording": side by side landscape, full screen landscape, full screen vertical) and `additions` ("what should I add": headline and captions, quiet music, pictures over my voice, tighten pauses only), in the app's language, both at once; photos only: the model's question;
- at most 2 questions per request; once `answers` exist no more are asked; the apps' own "You decide" button sends a skip, `allow_other` is true.

## Effect of an answer (typed `edit`)
`ask_effect.patch_edit` writes option answers into the typed edit object, kept in `edit_memo` (overwritten on purpose after the answers) so the quote and Create use it: `orientation` (landscape | portrait), `layout` (full | split), `captions`, `music`, `illustrate`, `trim`. Free text and the answers' words also go to `brief.notes`. `orientation` and `layout` are stored and cleaned by `edit_intent.clean`; making the frame follow them is R337 (`edit.layout`).

## Apps
Web, iOS and Android already send clip ids, `media_count` and `answers` with media and show up to 3 questions, so no change is needed to show these. See the report for the list of what remains (nothing blocking).
