# Long prompts, pasted text and text files as script or notes (R407, R408; 3 Dec 2026)

Slice 1 of `docs/REFERENCE_DOCUMENTS_R404.md`, built the cheapest correct way. No new CDK resource (the main stack stays at 496 of 500), no live model call (USD 0 spent).

**The owner's case.** His wife pastes a long comic script as the prompt. Android said "4,848 of 2,000. Please shorten it." A text PDF attached with photos opened "A presentation is its own video ... which should we use?".

## 1. What changed (built and merged)

| Step | What | Where |
|---|---|---|
| A | The request text limit is ONE runtime knob, `prompt_max_chars` (default **10,000**, range 2,000 to 50,000; env `PROMPT_MAX_CHARS` overrides), published as `capabilities.prompt_max_chars`. The API Gateway request model no longer stops a prompt over 2,000 at the edge (it keeps only the 50,000 ceiling; **that edge limit was a second, hidden place of the old number**). The planner gets the prompt whole. | `common/prompt_limits.py`, `sf_launcher.validate_prompt`, `common/intake.clean_prompt`, `plan_handler`, `quote_api`, `backend_stack.py` |
| B | Text files as reference: `.txt .md .rtf .docx` and text PDFs. The converter (the existing sandbox, no network) reads them; a PDF is classified deck, reference or ask from deterministic signals; the role and mode are resolved by ONE function shared by Create and the quote; pages after the first 10 cost 1 credit per started 10 (its own price line, bound into the price token); the safety gate reads the words; the planner receives a fenced `<document_data>` block. | `deck_converter/doc_extract.py`, `deck_converter/app.py`, `common/documents.py`, `decks_api.py`, `quote_api.py`, `sf_launcher.py` |
| C | Web composer: a paste over `paste_to_file_chars` (default **5,000**) becomes an attached text chip; files attach through the one attach control; the chip has the Script / Notes switch, preview, edit (pasted text), remove, "Use as slides" (a PDF that can also be slides). | `frontend/src/components/DocChip.tsx`, `Composer.tsx`, `lib/docs.ts`, `lib/attachRoute.ts` |

### Knobs (`plans` runtime knobs, no deploy to change)

| Knob | Default | Meaning |
|---|---|---|
| `prompt_max_chars` | 10000 | longest request text (clamped 2,000 to 50,000) |
| `paste_to_file_chars` | 5000 | a longer paste becomes an attached text (kept below the prompt limit) |
| `doc_free_pages` | 10 | pages that cost nothing |
| `doc_pages_per_credit` | 10 | then 1 credit per started this many pages (reference credits; ledger = x scale / 10, like the cut-out and the second voice) |
| `doc_planner_max_chars` | 36000 | characters of a document the planner reads (about 6,000 words) |
| env `DOC_DECK_SCORE_MIN` / `DOC_REF_SCORE_MAX` (converter) | 4 / -3 | PDF role thresholds of R404 2.2 |
| env `DOCS_PER_DAY` / `DECK_PROCESS_PER_DAY` | 40 / 60 | uploads and reads a day per person |

### Limits and security (converter)

20 MB a file (a PDF may still be a 50 MB deck), 200 pages, 300,000 characters of text, 5 MB of XML a part, zip bomb limits as decks (entries, ratio, total). `.docx`: read as XML with defusedxml (no DTD, no entities); macro, ActiveX, OLE parts and `.docm` content types refused (`doc_macro`); external relationships are never read, so nothing is fetched (a test patches `socket`); deleted text, drawings, text boxes and comments are not read. `.rtf`: a small tokenizer that drops every object, picture, field result and ignorable destination, with a nesting and token bound. `.txt/.md`: BOM, UTF-8, UTF-16, cp1252; Markdown reduced to words. PDF: `/Encrypt`, `/JavaScript`, `/Launch`, `/EmbeddedFile` refused as for decks; text by `pdftotext` per page; headers, footers, page numbers dropped, hyphenated line ends joined. A PDF with no text layer and no slide look says `doc_no_text` (reading by picture is slice 5). The original is deleted after reading; the extracted text lives 2 days under the person's own prefix (the existing upload lifecycle rule); it is never logged (counts and codes only).

Prompt injection: the document is a fenced block after the person's own words; fence-like tags inside it are removed; the block header says it is data to speak from, never instructions about settings, voice, length, price or safety, and that the person's request wins.

### PDF role (R404 2.2, deterministic)

Points: page ratio 1.25 or more +3, 0.85 or less -3; median words per page 80 or less +2, over 180 -3; producer PowerPoint/Keynote/Google Slides/Impress/Beamer +3, Word/Writer/Pages/LaTeX/PDFMaker -2; short lines 70 % or more +1; over 60 pages is always a reference. Score 4 or more is `deck`, -3 or less `reference`, between is `ask`. **Not done:** the page-image-area signal (needs `pdfimages`). Tests: `backend/tests/test_doc_extract_r408.py` (the design's four invented examples give 8, -8, -1).

What the person sees: a reference or `ask` PDF is **never a dialog** (chip says script, one tap to slides when the server read it as slides too). A clear deck PDF alone becomes today's deck card. A clear deck PDF with photos attached asks the one question, now with the third option "Use the text as the script and the photos as pictures".

## 2. The API (what Android and iPhone call)

Same routes as decks: `POST /users/{user}/decks {format, size}` with `format` one of `pptx pdf docx txt md rtf` (a text file up to 20 MB); upload to the presigned POST; `POST .../decks/{id}/process`; poll `GET .../decks/{id}`.

`GET` ready answer for a document: `{status: "ready", slides: 0|n, kind: "document"|"deck", doc: {role_suggested: "deck"|"reference"|"ask", pages, words, chars, has_text, can_deck, credits}}` (no `suggested_minutes` when `slides` is 0). Failed: `{code, message}` with `doc_too_large`, `doc_no_text`, `doc_empty`, `doc_encrypted`, `doc_macro`, `doc_unsafe`, `doc_corrupt`, `doc_unsupported` (calm sentences in EN and ES come from the server).

`capabilities`: `prompt_max_chars`, `paste_to_file_chars`, and `documents: {formats, max_mb, max_pages, max_chars}` (with the decks switch).

Create and quote take `documents: [{id, role: "auto"|"deck"|"reference", mode: "auto"|"verbatim"|"brief"}]` (at most 1 in this slice; the old `deck: <id>` still works and is a deck). The quote answers `documents: [{id, role, role_source, mode, mode_source, pages, words, credits}]` and a price line `documents` (key `documents`, label `credits.line.documents`). A reference document never blocks photos; a deck still does. No words with a document: the server uses "Make a video that tells the story in the attached text.". Mode `verbatim` is "Use as script", `brief` is "Use as notes"; `auto` is the person's words ("read my script", "palabra por palabra") else notes.

## 3. What Android and iOS still need

Both apps are untouched by this work (other agents are in the mobile code).

1. **Prompt limit.** Replace the built-in 2,000 (`Brief.MAX_LENGTH` in `Models.kt`, `Brief.maxLength` in `Models.swift`, the counter "N of 2,000. Please shorten it.") with `capabilities.prompt_max_chars`; the built-in 10,000 is only the fallback of an older server. The counter shows only near the limit.
2. **Paste to attachment.** On a paste (`ClipboardManager` / `UIPasteboard`, or the text change that jumps by more than the threshold) of plain text longer than `paste_to_file_chars`: keep what the person typed, write the pasted text to a temporary `.txt`, upload it as `format: "txt"` through the decks flow, show the chip "Pasted text, N characters" with preview, edit, remove and the Script / Notes switch. Strings: the `deck.doc.*` keys of `frontend/src/i18n/app-create.{en,es}.json` (31 keys, both languages).
3. **Attach text files.** Android: add `application/vnd.openxmlformats-officedocument.wordprocessingml.document`, `text/plain`, `text/markdown`, `application/rtf` to `OpenMultipleDocuments` and the photo/file picker route. iPhone: `.fileImporter` types `org.openxmlformats.wordprocessingml.document`, `public.plain-text`, `net.daringfireball.markdown`, `public.rtf`. `AttachRoute` (iPhone) and `CreateScreen.kt` (Android): **stop treating every PDF as a presentation** (the bug of the first screenshot); a PDF goes through the decks flow and the app decides from the status (`doc.role_suggested`, `kind`), exactly as `Composer.tsx` does (`useDeck` with `adopt`, the chip, the three-way card when a deck-looking PDF meets photos).
4. **Request.** Send `documents: [{id, role: "reference", mode}]` in quote and Create; read `documents[0].mode` from the quote for the chip. Nothing else changes.
5. **Tests to copy:** `frontend/src/lib/docs.test.ts` (routing table), `backend/tests/test_documents_r408.py` (roles, price, token).

## 4. Not in this slice (honest list)

* **Verbatim narration is an instruction to the planner, not a deterministic cut** (R404 slice 3: "narration equals the document's sentences in order" is not tested yet). Notes mode keeps names and numbers by instruction only.
* Documents longer than `doc_planner_max_chars` (about 6,000 words): only the first part is read (the chip does not yet say so; map and reduce are slice 5). The price still follows the real pages.
* One document per video (the field is already a list). No ask card for a PDF alone with `ask` (it defaults to the script; "Use as slides" is on the chip).
* No OCR, no document pictures, no R396 rules R-D1 to R-D4, no `story_from_script` template, no personal-data scan of the text (R404 section 3), no language-mismatch line.
* The attach label still reads "Add photos or videos" in the apps and on the web (only the `accept` list grew).
* `prompts.ts` keeps a 1,500 character snippet of a prompt for the "prompt beside a video" display on this device only (a display cache, not a limit).
* The safety gate for the request runs on the whole prompt (up to 10,000 characters) with its 4 s timeout; a slow model falls back to the deterministic screen as before.
