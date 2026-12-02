# R370: speech vocabulary and glossary post-fix

Problem (owner, 2 Dec 2026): he said "Claude" in Spanish, Amazon Transcribe wrote "Cloud", and the board code requires each item's `say` word to be a word that was spoken, so "Cloud" was forced onto the board.
Constraints: no extra dollars per video, no new planner/writer/board prompt rule, deterministic where possible.

## Design

1. Static custom vocabulary per language (free)
   - Files: `backend/lambdas/lv/vocab/<code>.txt` (en-US, en-GB, es-ES, es-US, fr-FR, de-DE, it-IT, pt-BR, nl-NL). One phrase per line, `#` comments. Transcribe LIST format: multi-word phrases joined by hyphens
     (`Amazon-Bedrock`), spelled-out acronyms as hyphenated letters (`A-W-S`, `A-P-I`, `Video-M-K`, `Open-A-I`). Contents: Claude, Anthropic, ChatGPT, Gemini, Copilot, Midjourney, GitHub, TikTok, YouTube, Instagram, LinkedIn,
     WhatsApp, SaaS, startup and a few English tech words used inside other-language speech. The list format is used (not the table format with SoundsLike/DisplayAs) because it needs no S3 upload or role and works for every language.
   - A vocabulary belongs to ONE language code and must be READY before a job uses it (Transcribe rule). boto3 service model checked: `Settings.VocabularyName` exists on StartTranscriptionJob; CreateVocabulary takes `LanguageCode` + `Phrases`; states PENDING/READY/FAILED.
   - Name: `vmk-<code>-<sha256 of the phrases [:8]>`. A changed file is a new vocabulary; nothing is ever updated in place.
   - Runtime (`lv/stt_vocab.py`): for a job with a FIXED `LanguageCode` the name is computed from the file in the bundle; `GetVocabulary` must say READY (and the same language), else today's call is made. Cached per container (READY for good,
     a miss for 5 minutes). Any error (missing, PENDING, FAILED, no permission, throttle) means no vocabulary; a refused start retries once without it (`STT_VOCAB_REFUSED` log). Kill switch: env `STT_VOCAB=0`.
     Language identification modes (identify / multi) are not given a vocabulary on purpose (the language is only guessed).
   - Used by `lv_handlers.stt_start` (digest and long video) and the `lv.stt.TranscribeBatch` adapter.
2. Sync: `backend/scripts/stt_vocab_sync.py` (dry run by default, no AWS call; `--apply --stage <stage>` asks you to type the stage name; creates what is missing, deletes and recreates a FAILED one, waits for READY, lists older versions without deleting).
3. IAM: `transcribe:GetVocabulary` only on `stt_start_fn` of the lv stack and the digest stack, resource `arn:aws:transcribe:<region>:<account>:vocabulary/vmk-*`. No Create/Update/Delete rights at runtime. Tests: CDK synth tests in both stacks and an AST audit
   (`tests/test_stt_vocab_r370.py`): every Transcribe call in the lv code has an IAM row, every job start goes through the vocabulary helper.
4. Glossary post-fix (`lv/stt_glossary.py`, pure): a near-homophone (cloud/claud/clawed/clode -> Claude, antropic -> Anthropic, ...) is rewritten only when the target term is in the person's own prompt text, or the speaker spelled it elsewhere in the same recording.
   Without the prompt as evidence, a "cloud" near computing/storage/server/weather/sky/nube words or after an article or preposition ("in the cloud") is left alone. With the prompt containing the term, the person's word wins. Log line:
   `STT_GLOSSARY_FIX word=Cloud->Claude` (two words only, never transcript text).
   Wired in `understand_media._keep_recording`: the recording's words are fixed before `recording.json` is written, so the plan, subtitles and the board all start from the corrected word. Board `say` words follow it (the board code only demands
   that `say` was spoken; it now was "Claude"). Digest words stored by the digest service itself (words.json) are left as the recogniser wrote them. Prompt: from the state, else the video row (`prompt`).

## Cost

Custom vocabularies have no per-minute surcharge (Transcribe pricing); vocabulary creation is free. No extra model call, no prompt change. The glossary is code. Spend while building this: USD 0 (no AWS call, tests use fakes).

## Deploy and run

1. Deploy the backend (IAM `GetVocabulary` plus the code). Until the vocabularies exist jobs run exactly as before.
2. Per stage (qa and prod, same account, region eu-west-1): `AWS_PROFILE=qa python backend/scripts/stt_vocab_sync.py --stage qa` (dry run, see names), then `... --stage qa --apply`, type the stage name. Needs transcribe:CreateVocabulary/GetVocabulary/ListVocabularies/DeleteVocabulary on the admin profile.
3. After any change to a `vocab/*.txt` file: deploy, then run sync again (new hash, new vocabulary; old ones stay, harmless).
4. Check: a short Spanish clip saying "Claude"; the Transcribe job's `Settings.VocabularyName` is set. Open point for the first live check: how Transcribe displays hyphenated list phrases (`Open-A-I`, `Amazon-Bedrock`); if a display form is wrong, the fix is the table format with `DisplayAs`.
