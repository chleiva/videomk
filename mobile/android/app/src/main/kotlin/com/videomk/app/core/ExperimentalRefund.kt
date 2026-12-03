package com.videomk.app.core

import com.videomk.app.R
import kotlinx.serialization.json.JsonObject
import java.text.DateFormat
import java.time.Instant
import java.util.Date

/*
 * R277 (docs/EXPERIMENTAL_REFUND_ONCE_2026-11-30.md): the one-time goodwill refund of an experimental video. The server decides everything (the switch, the days, whether this
 * account used its one refund); this file reads what it says and draws one calm row in the video's Info sheet. There is no new route: the refund is `POST .../videos/{id}/cancel`
 * with {"action": "experimental_refund"}. Same rules as the iPhone app (`ExperimentalRefund.swift`) and the web (`lib/experimentalRefund.ts`); plain Kotlin, so it runs in JVM tests.
 */
data class RefundUsed(val at: String, val credits: Int)

/** `capabilities.experimental.refund`: absent while the server's switch is off; [used] is set once this account took its one refund. */
data class RefundCaps(val days: Int, val used: RefundUsed?) {
    companion object {
        fun fromJson(o: JsonObject?): RefundCaps? {
            o ?: return null
            val u = o.obj("used")?.let { x -> x.str("at")?.takeIf { ExperimentalRefundRules.isIso(it) }?.let { RefundUsed(it, x.int("credits")?.takeIf { n -> n > 0 } ?: 0) } }
            return RefundCaps(o.int("days")?.takeIf { it > 0 } ?: 14, u)
        }
    }
}

/** The video record's `experimental_refund`: an offer for this video, or the fact that it was refunded. */
sealed interface VideoRefund {
    /** R412: the server's own words travel with the offer: [features] (ids), [names] ("Person cut-out"), the row's [body] and the dialog's [confirmBody], in the request language. */
    data class Offer(val credits: Int, val until: String?, val features: List<String> = emptyList(), val names: String = "", val body: String = "", val confirmBody: String = "") : VideoRefund
    data class Refunded(val credits: Int, val at: String) : VideoRefund

    companion object {
        fun fromJson(o: JsonObject?): VideoRefund? {
            o ?: return null
            val credits = o.int("credits")?.takeIf { it > 0 }
            return when (o.str("state")) {
                "offer" -> credits?.let { c ->
                    // R412 rule 1: the row only when the offer carries features AND names, body and confirm_body, all non-empty; otherwise nothing (an older server sends none of it)
                    val features = o.arr("features")?.mapNotNull { (it as? kotlinx.serialization.json.JsonPrimitive)?.takeIf { p -> p.isString }?.content?.takeIf { f -> f.isNotBlank() } } ?: emptyList()
                    val names = o.str("names")?.trim().orEmpty(); val body = o.str("body")?.trim().orEmpty(); val confirm = o.str("confirm_body")?.trim().orEmpty()
                    if (features.isEmpty() || names.isEmpty() || body.isEmpty() || confirm.isEmpty()) null
                    else Offer(c, o.str("until")?.takeIf { s -> ExperimentalRefundRules.isIso(s) }, features, names, body, confirm)
                }
                "refunded" -> o.str("at")?.takeIf { ExperimentalRefundRules.isIso(it) }?.let { Refunded(credits ?: 0, it) }
                else -> null
            }
        }
    }
}

/** What the Info sheet shows: the offer row, the "used on {date}" line, or nothing (null). */
sealed interface RefundView {
    data class Offer(val credits: Int, val names: String = "", val body: String = "", val confirmBody: String = "") : RefundView
    data class Used(val at: String) : RefundView
}

sealed interface RefundResult {
    /** [message] is the server's sentence after the refund (R412 rule 2); the app's own line when the server sent none. */
    data class Done(val credits: Int, val at: String?, val message: String? = null) : RefundResult
    /** Another video used the one refund (or this one is not on offer any more): the server's own sentence. */
    data class Refused(val message: String, val used: Boolean) : RefundResult
    data object Unsupported : RefundResult
}

object ExperimentalRefundRules {
    /** How many times the "used" line shows under the picker after the refund was used (then it stays quiet: the person was told). */
    const val LINE_SHOWS = 3

    fun isIso(s: String): Boolean = runCatching { Instant.parse(s) }.isSuccess

    /**
     * One rule for the row. Nothing unless the video is experimental AND the server sent the refund block (the switch is on). The refunded video shows its own date; an account that already used
     * its refund shows "used on {date}" on every experimental video; an offer only while the server still offers THIS video. [local] is what this phone just did (the capabilities are cached for a minute).
     */
    fun view(experimental: Boolean, caps: RefundCaps?, video: VideoRefund?, local: RefundUsed? = null): RefundView? {
        if (!experimental || caps == null) return null
        if (video is VideoRefund.Refunded) return RefundView.Used(video.at)
        val used = caps.used ?: local
        if (used != null) return RefundView.Used(used.at)
        return (video as? VideoRefund.Offer)?.let { RefundView.Offer(it.credits, it.names, it.body, it.confirmBody) }
    }

    /** What the call answered. 200 (also a second tap of the same video) is success. */
    fun result(code: Int, o: JsonObject?): RefundResult = when {
        code == 200 && o?.bool("ok") == true -> RefundResult.Done(o.int("credits") ?: 0, o.str("at")?.takeIf { isIso(it) }, o.str("message")?.trim()?.takeIf { it.isNotEmpty() })
        code == 409 && o?.str("code") == "not_experimental" -> RefundResult.Refused(o.str("message") ?: Txt.s(R.string.err_server), used = false)   // R412 rule 5: like the other 409s: the row goes, the server's sentence shows
        code == 409 && o?.str("code") == "already_used" -> RefundResult.Refused(o.str("message") ?: Txt.s(R.string.err_server), used = true)
        code == 404 && o?.str("code") == "not_found" -> RefundResult.Refused(o.str("message") ?: Txt.s(R.string.xref_error), used = false)
        code == 409 -> RefundResult.Refused(o?.str("message") ?: Txt.s(R.string.err_server), used = false)
        code == 403 || code == 404 || code == 405 -> RefundResult.Unsupported
        else -> RefundResult.Refused(Txt.s(R.string.xref_error), used = false)
    }

    /** True while the line under the picker should show: an experimental look is chosen, the account used its refund, and it was shown fewer than [LINE_SHOWS] times. */
    fun showLine(experimental: Boolean, caps: RefundCaps?, local: RefundUsed?, seen: Int): Boolean = experimental && (caps?.used != null || (caps != null && local != null)) && seen < LINE_SHOWS

    /** "30 Nov 2026" / "30 nov 2026": the date in the app's language. */
    fun date(iso: String): String = runCatching { DateFormat.getDateInstance(DateFormat.MEDIUM, Txt.locale).format(Date.from(Instant.parse(iso))) }.getOrDefault(iso.take(10))
}
