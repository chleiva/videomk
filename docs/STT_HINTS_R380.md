# R380: per-video speech hints (free, deterministic)

Problem: the recogniser writes a near-homophone of a brand/term the person typed ("Cloud" for "Claude"). Constraints: no extra model call, no prompt rule, USD 0, no charge change.

## Which engine makes which words
- Recording-led edit (R314, long own recording): words come from the video DIGEST, i.e. Amazon Transcribe batch (`lv_handlers.stt_start`, `backend/lambdas/lv_handlers.py` ~l.306, digest stack `lv_digest_stack.py:127`), read in `understand_media._keep_recording` (words.json).
- Clip transcript of an attached short clip (vidup): OpenAI via `common/stt.transcribe` from `vidup_analyse.transcribe` (text only, made when the file is added, BEFORE any request exists, cached by file hash).
- Dictation of the typed request: OpenAI `common/stt.py` through `dictation_api.py:65` (the client already sends a `prompt` of up to 400 chars; audit only, unchanged).

## Layer
`lambdas/lv/stt_hints.py` (pure). Sources: typed prompt (strong), title (strong), document text and saved terms (weak; neither is available at these steps today, the API takes them as `("doc"|"saved", text)`).
Hint = capitalised mid-sentence word, inner-capital or ALL-CAPS token, quoted word; sentence-initial capitals only count as "soft" (the transcript word must then be capitalised too). Common words are never hints. Max 60 hints, 4000 chars per text.
Match: same whole token, accent/case-insensitive; edit distance <= 30% of the hint (2 for Claude, 3 for Midjourney); same language-aware consonant skeleton (es/en/fr/de/it/pt letter rules); the word never longer than the hint (+1 only for hints of 7+ letters, so Claudia stays Claudia); a tie between two hints changes nothing.
Common-word guard ("cloud", "club", "cold"): needs a STRONG hint and, if computing/storage/weather words are within 3 words, also an AI word (AI, assistant, prompt, model, Anthropic...). Weak hint: only with an AI neighbour and no real-meaning neighbour. The older R370 glossary still runs first and keeps its behaviour.
Log: every change is `{i, t, original, replacement, reason}`; stored in `recording.json` as `stt_fixes` (original word kept, so it can be shown/undone) and a `STT_HINT_FIX word=A->B` log line (two words, never the transcript).

## Hooks
- Transcribe words: `understand_media._keep_recording` -> `glossary_words(words, prompt, hint_sources)` (glossary, then hints).
- OpenAI clip text: `vidup.assets_for_plan(recs, prompt)` -> `stt_hints.fix_text`, called from `sf_launcher.bring_video_clips(..., prompt)` (launcher and `prepare_media`): the first step where clip and request both exist.
- `stt_hints.prompt_terms(hints, 200)` builds "Terms: Claude, Anthropic" for the OpenAI `prompt` field for any caller that has a request text at transcription time (dictation could use it; not wired, the clip transcript is made before the request exists).

## Transcribe per-video vocabulary: skipped
Creating a custom vocabulary is asynchronous (PENDING until READY, typically a minute or more) and a job may only use a READY one, so per-video terms would add waiting time to every video; the digest is also made per file hash before the request exists. The static `vmk-<lang>-<hash>` vocabularies (R370) stay. Revisit only if the first live check shows the post-fix is not enough.

## False-positive risk
Low: needs a typed term, a near sound AND spelling match, same first sound, and extra evidence for real words. Residual risk: a rare real word that is a near match of a typed brand (and not in COMMON); mitigated by the log (undo) and that a word spelled exactly as a hint is never touched.
