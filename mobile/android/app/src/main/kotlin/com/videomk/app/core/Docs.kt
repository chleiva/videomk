package com.videomk.app.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/**
 * R407 / R408: text documents as script or notes, and a long paste that becomes an attached text. Mirrors frontend/src/lib/docs.ts (and its tests) exactly:
 * pure functions here, the ViewModel and the screen do the effects. The server reads every file and decides what a PDF is; nothing here looks inside a file.
 * Nothing in this file logs a name or content.
 */

/** `capabilities.documents`: present only when the server reads documents. Read only when complete (formats we know, `max_mb`, `max_pages`). */
data class DocCaps(val formats: List<String>, val maxMb: Int, val maxPages: Int, val maxChars: Int) {
    /** The picker types of the document formats (a PDF is listed too: its role is decided after reading). */
    val mimeTypes: List<String> get() = formats.mapNotNull { f -> DeckFormat.entries.firstOrNull { it.wire == f }?.mime }

    companion object {
        private val KNOWN = listOf("docx", "txt", "md", "rtf", "pdf")
        fun fromJson(o: JsonObject?): DocCaps? {
            o ?: return null
            val formats = o.arr("formats")?.mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p.isString }?.content }?.filter { it in KNOWN }?.distinct() ?: emptyList()
            fun n(k: String) = o.num(k)?.takeIf { it.isFinite() && it > 0 }?.toInt() ?: 0
            if (formats.isEmpty() || n("max_mb") == 0 || n("max_pages") == 0) return null
            return DocCaps(formats, n("max_mb"), n("max_pages"), n("max_chars").takeIf { it > 0 } ?: 300_000)
        }
    }
}

/** What the person chose for the text: the server decides on [Auto] (the person's own words, else notes). */
enum class DocMode(val wire: String) { Auto("auto"), Verbatim("verbatim"), Brief("brief") }

/** The typed `documents` item of quote and generate. The role is always `reference` here: the server resolves a deck-looking PDF by what the person chose. */
data class DocRef(val id: String, val mode: DocMode) {
    fun toJson(): JsonObject = buildJsonObject { put("id", id); put("role", "reference"); put("mode", mode.wire) }

    companion object {
        fun list(refs: List<DocRef>): JsonArray = JsonArray(refs.map { it.toJson() })
        fun fromJson(e: kotlinx.serialization.json.JsonElement): DocRef? = (e as? JsonObject)?.let { o -> o.str("id")?.let { id -> DocRef(id, DocMode.entries.firstOrNull { it.wire == o.str("mode") } ?: DocMode.Auto) } }
    }
}

/** What the quote decided for the attached document (`documents[0]`): its mode (null: not decided), pages, words and the credits of its pages. */
data class QuoteDocument(val id: String, val role: String, val mode: DocMode?, val pages: Int, val words: Int, val credits: Int) {
    companion object {
        fun fromJson(o: JsonObject): List<QuoteDocument> = o.arr("documents")?.mapNotNull { e ->
            (e as? JsonObject)?.let { d ->
                d.str("id")?.let { id ->
                    fun n(k: String) = (d.num(k) ?: 0.0).let { if (it.isFinite() && it > 0) Math.round(it).toInt() else 0 }
                    QuoteDocument(id, d.str("role") ?: "reference", DocMode.entries.firstOrNull { it != DocMode.Auto && it.wire == d.str("mode") }, n("pages"), n("words"), n("credits"))
                }
            }
        }?.take(1) ?: emptyList()
    }
}

object Docs {
    /** The built-in values of an older server (the capabilities' `prompt_max_chars` and `paste_to_file_chars` replace them). */
    const val DEFAULT_PROMPT_MAX = 10_000
    const val DEFAULT_PASTE_TO_FILE = 5_000
    const val PASTED_NAME = "pasted-text.txt"

    /** Recognised but not readable: the calm "save it as Word or PDF" line. */
    private val UNSUPPORTED = setOf("doc", "odt", "pages", "wps")

    /** A server knob must be a whole number in a sane range, else the built-in value applies (web parsePromptCaps). */
    fun knob(raw: Int?, default: Int): Int = raw?.takeIf { it in 1000..100_000 } ?: default

    /** Is this file a document the server can read as script or notes (by extension; by MIME only when the name has no extension)? Only where the server lists documents. */
    fun isDoc(name: String?, mime: String?, caps: DocCaps?): Boolean {
        caps ?: return false
        val ext = DeckFormat.extension(name)
        if (ext != null) return ext in caps.formats || ext in UNSUPPORTED
        val m = mime?.lowercase() ?: return false
        return caps.mimeTypes.any { it == m }
    }

    /** The document checker of the document slot (its [DeckCaps] are the document limits dressed as deck limits: `maxSlides` = pages). Local checks only; the server checks again, by content. */
    fun check(name: String?, mime: String?, sizeBytes: Long?, caps: DeckCaps): DeckCheck {
        val ext = DeckFormat.extension(name)
        val byExt = ext?.takeIf { it in caps.formats }
        val byMime = if (ext == null) caps.formats.firstOrNull { f -> DeckFormat.entries.firstOrNull { it.wire == f }?.mime == mime?.lowercase() } else null
        val wire = byExt ?: byMime ?: return DeckCheck.Rejected(DeckProblem.Unsupported)
        val format = DeckFormat.entries.firstOrNull { it.wire == wire } ?: return DeckCheck.Rejected(DeckProblem.Unsupported)
        if (sizeBytes != null) {
            if (sizeBytes <= 0) return DeckCheck.Rejected(DeckProblem.Empty)
            if (sizeBytes > caps.maxBytes && format != DeckFormat.Pdf) return DeckCheck.Rejected(DeckProblem.TooLarge)   // a PDF may still be a presentation: the server limits it
        }
        return DeckCheck.Ok(format)
    }

    /** The document limits as the journey's caps: the larger of the document and the deck size, pages as slides. */
    fun journeyCaps(docs: DocCaps, deck: DeckCaps?): DeckCaps = DeckCaps(maxMb = maxOf(docs.maxMb, deck?.maxMb ?: 0), maxSlides = docs.maxPages, formats = docs.formats)

    /** The typed `documents` field value for quote and generate; empty when there is no document. */
    fun refs(readyId: String?, mode: DocMode): List<DocRef> = if (readyId == null) emptyList() else listOf(DocRef(readyId, mode))

    // ---------------------------------------------------------------- paste becomes an attached text

    /** Should this much text become an attached file? Only plain text longer than the threshold (blanks do not count), only where the server offers documents. */
    fun shouldConvertPaste(pasted: String, threshold: Int, docsOffered: Boolean): Boolean = docsOffered && pasted.replace(Regex("\\s+"), " ").trim().length > threshold

    /** The result of a change of the field that was a paste: what stays in the box (the person's own words) and what became the attached text. */
    data class Paste(val rest: String, val pasted: String)

    /**
     * The field changed from [old] to [new]. When what was inserted (found by the common start and end, so a paste over a selection works too) is longer than [threshold],
     * it is a paste: the box keeps the person's own words and the pasted text is attached. Typing, dictation and ordinary edits never reach the threshold.
     */
    fun pasteOf(old: String, new: String, threshold: Int, docsOffered: Boolean): Paste? {
        if (!docsOffered || new.length <= threshold) return null   // what was inserted cannot be longer than the whole field
        var p = 0
        while (p < old.length && p < new.length && old[p] == new[p]) p++
        var s = 0
        while (s < old.length - p && s < new.length - p && old[old.length - 1 - s] == new[new.length - 1 - s]) s++
        val inserted = new.substring(p, new.length - s)
        if (!shouldConvertPaste(inserted, threshold, true)) return null
        return Paste(new.removeRange(p, new.length - s), inserted)
    }

    /** The first part of a text for the chip's preview: whitespace collapsed, cut at a word, never more than [n] characters plus an ellipsis. */
    fun previewOf(text: String, n: Int = 360): String {
        val t = text.replace(Regex("\\s+"), " ").trim()
        if (t.length <= n) return t
        val cut = t.substring(0, n)
        val sp = cut.lastIndexOf(' ')
        return (if (sp > n * 0.6) cut.substring(0, sp) else cut) + "…"
    }

    /** Only plain text files have a preview we can read without the server. */
    fun hasLocalPreview(name: String?): Boolean = DeckFormat.extension(name).let { it == "txt" || it == "md" }
}
