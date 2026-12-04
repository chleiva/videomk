package com.videomk.app.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject

/*
 * AI flow slice 5 (docs/UNDERSTOOD_LINES.md section 8) and slice 7 (docs/SCRIPT_MODE.md section 8): what the creator SEES of the request. The Android twin of the web's `lib/understood.ts`
 * and of the iPhone's `Understood.swift`.
 *   Before Create: the review answer's `understood` list, at most four quiet lines inside the credit card ("No music", "Cartoon is chosen from Style"), at most one offer
 *     ("Make it for TikTok (9:16)?" with Use) and at most one question ("Use your text as written?" with its two answers). Nobody has to reply to a line; the card waits for a question.
 *   On the finished video: the `delivery` list of `GET video`, as "What we did with your request".
 * Pure: no network, no screen. Anything missing or malformed means "nothing to show", never an error. The server words every line; the app never builds one.
 */

/** The creator's answer to "Use your text as written?": sent as `script_mode` with the review, the quote and Create. [Auto] (not answered) sends nothing. */
enum class ScriptAnswer(val wire: String) {
    Auto("auto"), AsWritten("as_written"), About("about");
    companion object { fun of(s: String?): ScriptAnswer? = entries.firstOrNull { it.wire == s } }
}

data class UnderstoodLine(
    val code: String, val kind: Kind, val line: String, val fromForm: Boolean = false,
    val action: String? = null, val apply: Change? = null, val answers: List<Answer> = emptyList(),
) {
    enum class Kind(val wire: String) {
        Applied("applied"), Noted("noted"), Setting("setting"), NotAvailable("not_available"), Offer("offer"), Ask("ask");
        companion object { fun of(s: String?): Kind? = entries.firstOrNull { it.wire == s } }
    }
    /** An offer's form change: the platform and/or the shape (never the length or the quality). */
    data class Change(val platform: String? = null, val aspect: String? = null)
    data class Answer(val id: ScriptAnswer, val label: String)
}

object UnderstoodLines {
    const val MAX_LINES = 4

    private fun short(v: Any?, max: Int): String = (v as? String)?.trim()?.split(Regex("\\s+"))?.filter { it.isNotEmpty() }?.joinToString(" ")?.take(max) ?: ""
    private fun JsonObject.s(k: String, max: Int) = short(str(k), max)

    /**
     * The review's `understood` as the card uses it, exactly the web's `parseUnderstood`: known kinds only, one line per code, at most four, at most ONE offer (with its change and its button word)
     * and at most ONE question (with exactly its two known answers).
     */
    fun parse(raw: Any?): List<UnderstoodLine> {
        val list = (raw as? JsonArray) ?: return emptyList()
        val out = ArrayList<UnderstoodLine>()
        for (r in list) {
            val x = r as? JsonObject ?: continue
            val code = x.s("code", 60); val line = x.s("line", 90)
            val kind = UnderstoodLine.Kind.of(x.str("kind"))
            if (code.isEmpty() || line.isEmpty() || kind == null || out.any { it.code == code }) continue
            var base = UnderstoodLine(code, kind, line, x.str("source") == "form")
            val answers = ArrayList<UnderstoodLine.Answer>()
            for (a in x.arr("answers").orEmpty()) {
                val y = a as? JsonObject ?: continue
                val id = ScriptAnswer.of(y.str("id") ?: y.obj("apply")?.str("script_mode"))
                val label = y.s("label", 32)
                if (id == null || id == ScriptAnswer.Auto || label.isEmpty() || answers.any { it.id == id }) continue
                answers += UnderstoodLine.Answer(id, label)
            }
            when {
                kind == UnderstoodLine.Kind.Ask -> {
                    if (answers.size != 2 || out.any { it.kind == UnderstoodLine.Kind.Ask || it.answers.isNotEmpty() }) continue
                    out += base.copy(answers = answers)
                }
                code == "script.too_long" -> {   // the one way on is "Make a video about it" (Create refuses the text as written)
                    if (answers.size == 1 && answers[0].id == ScriptAnswer.About && out.none { it.answers.isNotEmpty() }) base = base.copy(answers = answers)
                    out += base
                }
                kind == UnderstoodLine.Kind.Offer -> {
                    val a = x.obj("apply")
                    val p = a?.s("platform", 24).orEmpty(); val s = a?.s("aspect", 8).orEmpty(); val action = x.s("action", 20)
                    if (action.isEmpty() || (p.isEmpty() && s.isEmpty()) || out.any { it.kind == UnderstoodLine.Kind.Offer }) continue
                    out += base.copy(action = action, apply = UnderstoodLine.Change(p.ifEmpty { null }, s.ifEmpty { null }))
                }
                else -> out += base
            }
            if (out.size == MAX_LINES) break
        }
        return out
    }

    /**
     * The options after the offer's tap, or null when it would change nothing here (the platform or shape is not offered, or the form already says it).
     * Only the platform and the shape move: the length and the quality the person chose stay.
     */
    fun applyOffer(o: CreateOptions, caps: Capabilities, change: UnderstoodLine.Change?): CreateOptions? {
        change ?: return null
        val next = when {
            change.platform != null -> {
                val p = caps.platforms.firstOrNull { it.id == change.platform } ?: return null
                if (p.id == "other" || !caps.isReady(p.aspect)) return null
                o.copy(platform = p.id, aspect = p.aspect)
            }
            change.aspect != null -> if (caps.isReady(change.aspect)) o.copy(aspect = change.aspect) else return null
            else -> return null
        }
        return next.takeIf { it.platform != o.platform || it.aspect != o.aspect }
    }

    /** The lines worth showing for THIS form: an offer whose tap would change nothing is dropped. */
    fun usable(lines: List<UnderstoodLine>, o: CreateOptions, caps: Capabilities): List<UnderstoodLine> =
        lines.filter { it.kind != UnderstoodLine.Kind.Offer || applyOffer(o, caps, it.apply) != null }

    /** The card waits for the answer while a question is shown: the countdown never ends a question by itself (no silent rewrite of the creator's text). */
    fun waitsForAnswer(lines: List<UnderstoodLine>): Boolean = lines.any { it.answers.isNotEmpty() }
    /** The answers of the waiting card, the filled one FIRST (drawn full width on top). */
    fun cardAnswers(lines: List<UnderstoodLine>): List<UnderstoodLine.Answer> = lines.firstOrNull { it.answers.isNotEmpty() }?.answers.orEmpty().sortedBy { if (it.id == ScriptAnswer.AsWritten) 0 else 1 }
    /** The countdown gets one more second per line shown (5 s with none, 9 s with four). */
    fun confirmSeconds(lines: Int): Int = CONFIRM_SECONDS + lines.coerceIn(0, MAX_LINES)
    /** The caption "We understood" is not drawn when the question is the only line. */
    fun showsCaption(lines: List<UnderstoodLine>): Boolean = lines.any { it.kind != UnderstoodLine.Kind.Ask }
}

// ---- the finished video: "What we did with your request"

data class DeliveryRow(val status: Status, val title: String, val line: String?) {
    enum class Status(val wire: String) {
        Applied("applied"), Adapted("adapted"), NotAvailable("not_available"), NotChecked("not_checked"), Ignored("ignored");
        companion object { fun of(s: String?): Status? = entries.firstOrNull { it.wire == s } }
    }
    val changed: Boolean get() = status == Status.Adapted || status == Status.NotAvailable
}

data class DeliveryView(val adapted: Boolean, val rows: List<DeliveryRow>) {
    companion object {
        const val MAX_ROWS = 8
        private fun short(v: String?, max: Int): String = v?.trim()?.split(Regex("\\s+"))?.filter { it.isNotEmpty() }?.joinToString(" ")?.take(max) ?: ""

        /**
         * The video body's `delivery` as rows (the web's `parseDelivery`): applied rows show the title only; a row without a title uses its line; duplicates once; changed rows first, then applied,
         * then information; at most eight. Null when there is no record or nothing in it can be said plainly: the section is then not drawn at all.
         */
        fun parse(body: JsonObject?): DeliveryView? {
            val raw = body?.arr("delivery")?.takeIf { it.isNotEmpty() } ?: return null
            val rows = ArrayList<DeliveryRow>()
            for (r in raw) {
                val x = r as? JsonObject ?: continue
                val status = DeliveryRow.Status.of(x.str("status")) ?: continue
                val title = short(x.str("title"), 80); val line = short(x.str("line"), 240)
                val row = when {
                    status == DeliveryRow.Status.Applied -> if (title.isEmpty()) null else DeliveryRow(status, title, null)
                    title.isEmpty() && line.isEmpty() -> null
                    else -> DeliveryRow(status, title.ifEmpty { line }, if (title.isNotEmpty() && line.isNotEmpty()) line else null)
                }
                if (row != null && rows.none { it.title == row.title && it.line == row.line }) rows += row
            }
            if (rows.isEmpty()) return null
            fun rank(s: DeliveryRow.Status) = if (s == DeliveryRow.Status.Adapted || s == DeliveryRow.Status.NotAvailable) 0 else if (s == DeliveryRow.Status.Applied) 1 else 2
            val shown = rows.withIndex().sortedWith(compareBy({ rank(it.value.status) }, { it.index })).map { it.value }.take(MAX_ROWS)
            return DeliveryView(shown.any { it.changed }, shown)
        }
    }
}
