# R313: the same hand-off said twice (1 Dec 2026)

## What the owner saw
QA video 433ca549 (8:03, Spanish, whiteboard, 9:16, 52 scenes). At 3:20 the narrator says the problem ("a machine does not understand words, only numbers"), the board shows a word, a row of numbers and a question mark, and then the next scene says it again and draws the same board.

## Root cause (checked in the saved plan and the planner's own answers)
- A long video is written as sections, side by side. Each section writer sees the outline and its own notes, not what the neighbouring sections wrote.
- Section 2 ("how a language model predicts") ended with a hand-off: "Pero hay un problema: si el modelo solo ve palabras, ¿cómo las entiende? Las máquinas solo manejan números. Toca ver cómo se convierten." (a board: a word, an arrow, a row of numbers, a question mark).
- Section 3 ("embeddings") opened with its own version: "Pero hay un problema: una máquina no entiende palabras. Solo sabe trabajar con números. Entonces, ¿cómo sabe que gato y felino significan casi lo mismo?" (a board: a computer, the word gato, a row of numbers, a question mark).
- Both are right for their section taken alone. Put together the viewer hears the same problem twice and sees the same picture twice.
- The guard that already existed (R220, `drop_repeats`) only removes a line that is almost word for word the same (0.9). These two lines share 45 percent of their words, so it did not fire.
- Not a hallucination by the model and not a repair round: the beat sheets are as written. It is a seam between two writers.

## The guard (code only, no model call, no prompt rule)
`engine/dup_beats.drop_restated_openers`, called in `v3/stages.assemble` right after `drop_repeats`:
- Two narrated beats that begin with the same clause (the same first words up to the first punctuation mark, three words or more), at most three narrated beats apart, and that share at least 20 percent of their longer words, are one hand-off said twice.
- At a section boundary the closing beat of the earlier section is dropped (it only points ahead; the opening beat carries what the next beats build on). Inside a section the second one is dropped. If dropping the closing beat would leave the earlier section empty, the second goes instead.
- Two speakers answering each other are never touched. Parallel lists ("Esta es la primera regla ... Esta es la segunda regla ...") differ inside the opening clause and stay.
- It is logged `V3_RESTATED_BEAT_DROPPED`, counted on the video row as `v3_restated_beat_dropped` and written in the plan warnings.

## Proof
- On the real plan: 52 beats, beat 21 (section 2's closing line) dropped, beat 22 kept with its chapter title; nothing else changes.
- On the 304 other saved plans in the repository (all fixtures and audit runs, 2,824 beats): no beat is dropped. A test keeps that true.
- Tests: `backend/tests/test_restated_beats_r313.py` (nine tests, invented neutral script about tides), with `test_dup_beats`, `test_v3_director`, `test_v3_small`, `test_v3_whiteboard`, `test_v3_prompts` green (230 passed).

## What it does not cover
A hand-off said twice in different words with a different opening (the same plan has one: the end of section 3, "ya sabes cómo una máquina mide el significado ... ahora toca usarlo bien", then section 4, "ya sabes cómo piensa un asistente de IA. Ahora, a usarlo."). Word overlap alone cannot tell that from a legitimate parallel list without dropping real content (the tests show the false hits: a list of rules, gasoline then diesel). The next layer, if the owner wants it, is a meaning check on section boundaries only (Cohere embeddings, about USD 0.0004 per video), still in code. The cheaper structural fix would be to have the outline carry one hand-off line per boundary and tell the writers which side writes it; that is a writer-prompt change, so it waits for the owner.
