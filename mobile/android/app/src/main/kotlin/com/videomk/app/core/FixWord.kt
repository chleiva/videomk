package com.videomk.app.core

import com.videomk.app.R
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.text.Normalizer

/**
 * R406, "A word or name is wrong" (docs/FIX_A_WORD_R406.md, section 9; the web twin is frontend/src/lib/fixWord.ts and its tests). The person gives wrong -> right on a finished video; the server
 * changes the text everywhere it is shown and re-renders only what changed. One call: `POST .../videos/{id}/edits` with the op `fix_word` (preview = `quote: true`, nothing is written or charged).
 * Pure Kotlin below so every rule runs in JVM tests. Nothing here logs a word the person typed.
 */
object FixWord {
    const val MAX_TERM = 40

    enum class TermError(val res: Int) { Empty(R.string.fix_err_empty), Chars(R.string.fix_err_chars), Long(R.string.fix_err_long) }

    private val allowed = Regex("^[\\p{L}\\p{N} .'’-]+$")

    /** The same checks as the server (the server decides; this saves a round trip): letters of any language, digits, space, hyphen, apostrophe, full stop; 1 to [MAX_TERM] characters; at least one letter. */
    fun validate(raw: String): TermError? {
        val s = Normalizer.normalize(raw, Normalizer.Form.NFC).trim().replace(Regex("\\s+"), " ")
        if (s.isEmpty()) return TermError.Empty
        if (s.codePointCount(0, s.length) > MAX_TERM) return TermError.Long
        if (!allowed.matches(s) || !s.any { Character.isLetter(it) } || s.contains("..") || Regex("http|www\\.", RegexOption.IGNORE_CASE).containsMatchIn(s)) return TermError.Chars
        return null
    }

    /** Accent- and case-insensitive equality (the server treats Matías, MATÍAS and matias as one word). */
    fun sameWord(a: String, b: String): Boolean {
        fun f(x: String) = Normalizer.normalize(x, Normalizer.Form.NFD).replace(Regex("\\p{M}"), "").lowercase().trim()
        return f(a) == f(b)
    }

    /** The sheet can preview when both words pass and the two are different. */
    fun canPreview(wrong: String, right: String): Boolean = validate(wrong) == null && validate(right) == null && wrong.trim() != right.trim()

    /** Where the word was found, by kind (the server counts places, not word rows). */
    data class Places(val captions: Int = 0, val board: Int = 0, val titles: Int = 0, val narration: Int = 0, val cards: Int = 0, val other: Int = 0)

    /** "12 places will change: 9 in captions, 2 in board text, 1 in titles", from the server's counts. */
    fun placesLine(total: Int, p: Places): String {
        val parts = listOfNotNull(
            p.captions.takeIf { it > 0 }?.let { Txt.s(R.string.fix_in_captions, it) }, p.board.takeIf { it > 0 }?.let { Txt.s(R.string.fix_in_board, it) },
            p.titles.takeIf { it > 0 }?.let { Txt.s(R.string.fix_in_titles, it) }, p.narration.takeIf { it > 0 }?.let { Txt.s(R.string.fix_in_narration, it) },
            p.cards.takeIf { it > 0 }?.let { Txt.s(R.string.fix_in_cards, it) }, p.other.takeIf { it > 0 }?.let { Txt.s(R.string.fix_in_other, it) },
        )
        return Txt.n(R.plurals.fix_places, total) + if (parts.isEmpty()) "" else ": " + parts.joinToString(", ")
    }

    data class Preview(
        /** The revision the preview was made on: sent back with the confirm. */
        val rev: Int, val wrong: String, val right: String, val total: Int, val places: Places,
        /** No credits for this fix. */
        val free: Boolean, val freeLeft: Int, val freePerVideo: Int,
        /** The price of a fix that is not free, and the quote token that binds it (as for any edit). */
        val credits: Int, val token: String?,
        /** Voiced videos: lines that are spoken again. */
        val revoiceLines: Int,
        /** True: the recording's own sound is unchanged (only text on screen changes). */
        val audioKept: Boolean,
        /** E.g. `dub_not_changed`: a translated voice keeps saying it as before. */
        val warnings: List<String>,
    ) {
        val dubNote: Boolean get() = "dub_not_changed" in warnings
    }

    fun parsePreview(b: JsonObject): Preview? {
        val f = b.obj("fix_word") ?: return null
        val total = f.int("total") ?: return null
        val q = b.obj("edit_quote")
        val pl = f.obj("places")
        fun pn(k: String) = (pl?.int(k) ?: 0).coerceAtLeast(0)
        return Preview(
            rev = b.int("rev") ?: 0, wrong = f.str("wrong").orEmpty(), right = f.str("right").orEmpty(), total = total,
            places = Places(pn("captions"), pn("board"), pn("titles"), pn("narration"), pn("cards"), pn("other")),
            free = f.bool("free") != false, freeLeft = f.int("free_left") ?: 0, freePerVideo = f.int("free_per_video") ?: 0,
            credits = q?.int("credits") ?: 0, token = q?.str("token"),
            revoiceLines = f.obj("revoice")?.int("lines") ?: 0, audioKept = f.str("kind") == "recording" || f.bool("spoken_same") == true,
            warnings = f.arr("warnings")?.mapNotNull { (it as? JsonPrimitive)?.content } ?: emptyList(),
        )
    }

    // ---- the bodies of the three calls (docs/FIX_A_WORD_R406.md section 2)

    /** Preview: `base_rev` is left out (the current revision), `quote: true` writes and charges nothing. */
    fun previewBody(wrong: String, right: String): JsonObject = buildJsonObject {
        put("ops", JsonArray(listOf(buildJsonObject { put("op", "fix_word"); put("wrong", wrong); put("right", right) })))
        put("mode", "final"); put("quote", true)
    }

    /** Confirm: the preview's `rev` and, when the fix is not free, its price token; `remember: true` only when the switch is on. */
    fun confirmBody(p: Preview, remember: Boolean): JsonObject = buildJsonObject {
        put("base_rev", p.rev)
        put("ops", JsonArray(listOf(buildJsonObject { put("op", "fix_word"); put("wrong", p.wrong); put("right", p.right); if (remember) put("remember", true) })))
        put("mode", "final")
        p.token?.takeIf { !p.free }?.let { put("price_token", it) }
    }

    fun undoBody(rev: Int): JsonObject = buildJsonObject {
        put("base_rev", rev); put("ops", JsonArray(listOf(buildJsonObject { put("op", "fix_word_undo") }))); put("mode", "final")
    }

    /** The sentence of a refusal, by the server's stable `code` (then by status), in the app's own words. */
    fun errorRes(e: Throwable): Int {
        if (e !is FixWordError) return R.string.fix_err_generic
        return when (e.code) {
            "fix_word_not_found" -> R.string.fix_err_not_found
            "fix_word_too_long" -> R.string.fix_err_too_long
            "fix_word_blocked" -> R.string.fix_err_blocked
            "fix_word_same" -> R.string.fix_err_same
            "fix_word_bad_text" -> R.string.fix_err_chars
            "fix_word_too_long_text" -> R.string.fix_err_long
            "insufficient_credits" -> R.string.fix_err_credits
            "edit_quote_required", "price_changed" -> R.string.fix_err_stale
            else -> if (e.status == 409) R.string.fix_err_busy else if (e.status == 402) R.string.fix_err_credits else R.string.fix_err_generic
        }
    }

    /** Only a finished video with a saved plan: the server says so (`can_fix_word: true`); anything else hides the menu entry. */
    fun offered(canFixWord: Boolean?, finished: Boolean): Boolean = canFixWord == true && finished
}

data class SavedSpelling(val wrong: String, val right: String) {
    companion object {
        fun list(o: JsonObject): List<SavedSpelling> = o.arr("spellings")?.mapNotNull { e -> (e as? JsonObject)?.let { s -> val w = s.str("wrong"); val r = s.str("right"); if (w != null && r != null) SavedSpelling(w, r) else null } } ?: emptyList()
    }
}

/** A refusal of the fix call: [code] is the server's stable code, [message] its localised sentence (the app words it itself, see [FixWord.errorRes]). */
class FixWordError(val status: Int, val code: String, message: String, val overflow: List<Overflow> = emptyList()) : Exception(message) {
    data class Overflow(val where: String, val limit: Int, val text: String)
}

/** What a confirmed fix answered: the new revision and whether the pair was saved for later videos. */
data class FixDone(val rev: Int, val remembered: Boolean)

interface FixWordApi {
    suspend fun fixPreview(videoId: String, wrong: String, right: String): FixWord.Preview
    suspend fun fixConfirm(videoId: String, p: FixWord.Preview, remember: Boolean): FixDone
    suspend fun fixUndo(videoId: String, rev: Int): Int
    suspend fun fixSpellings(): List<SavedSpelling>
    suspend fun fixRemoveSpelling(wrong: String): Boolean
    suspend fun fixClearSpellings(): Boolean
}

/** The steps of the sheet. */
sealed interface FixStep {
    data object Edit : FixStep
    data object Looking : FixStep
    data class Preview(val p: FixWord.Preview) : FixStep
    data object Confirming : FixStep
    data class Done(val rev: Int, val remembered: Boolean) : FixStep
    data object Undoing : FixStep
    data object Undone : FixStep
}

/**
 * The sheet's state machine, with the effects behind [FixWordApi] (so a test runs the whole journey). A refusal never changes the step but for putting its sentence in [error]; "Change the words" goes back to
 * Edit; Undo needs the revision the confirm answered. Nothing is written or charged before [confirm].
 */
class FixWordFlow(private val api: FixWordApi?, val videoId: String) {
    private val _step = kotlinx.coroutines.flow.MutableStateFlow<FixStep>(FixStep.Edit)
    private val _error = kotlinx.coroutines.flow.MutableStateFlow<Int?>(null)
    /** What the sheet shows, and the sentence of the last refusal (a string resource), both observable by the screen. */
    val stepFlow: kotlinx.coroutines.flow.StateFlow<FixStep> get() = _step
    val errorFlow: kotlinx.coroutines.flow.StateFlow<Int?> get() = _error
    var step: FixStep
        get() = _step.value
        private set(v) { _step.value = v }
    var error: Int?
        get() = _error.value
        private set(v) { _error.value = v }
    /** The last preview: the screen shows it again while the confirm is in flight. */
    var preview: FixWord.Preview? = null
        private set
    private var rev = 0

    val busy: Boolean get() = step is FixStep.Looking || step is FixStep.Confirming || step is FixStep.Undoing

    suspend fun look(wrong: String, right: String) {
        if (busy || !FixWord.canPreview(wrong, right)) return
        val a = api ?: run { error = R.string.fix_err_generic; return }
        error = null; step = FixStep.Looking
        try { val p = a.fixPreview(videoId, wrong.trim(), right.trim()); preview = p; rev = p.rev; step = FixStep.Preview(p) }
        catch (e: kotlin.coroutines.cancellation.CancellationException) { throw e }
        catch (e: Exception) { error = FixWord.errorRes(e); step = FixStep.Edit }
    }

    suspend fun confirm(remember: Boolean) {
        val p = (step as? FixStep.Preview)?.p ?: return
        val a = api ?: return
        error = null; step = FixStep.Confirming
        try { val d = a.fixConfirm(videoId, p, remember); rev = d.rev; step = FixStep.Done(d.rev, d.remembered) }
        catch (e: kotlin.coroutines.cancellation.CancellationException) { throw e }
        catch (e: Exception) { error = FixWord.errorRes(e); step = FixStep.Preview(p) }
    }

    fun back() { if (step is FixStep.Preview) { step = FixStep.Edit; error = null } }

    suspend fun undo() {
        val done = step as? FixStep.Done ?: return
        val a = api ?: return
        error = null; step = FixStep.Undoing
        try { a.fixUndo(videoId, done.rev); step = FixStep.Undone }
        catch (e: kotlin.coroutines.cancellation.CancellationException) { throw e }
        catch (e: Exception) { error = FixWord.errorRes(e); step = done }
    }
}
