package com.videomk.app.core

import com.videomk.app.R

/*
 * R283: Auto length (docs/AUTO_LENGTH_2026-11-30.md). A length choice next to the presets: the SERVER picks the number (the quote answers `auto` for `target_minutes: "auto"`), the phone only decides
 * whether to offer it, whether it is the choice now, and what it says. Plain Kotlin so every rule runs in JVM tests.
 */

/** `auto` of a quote that asked for `target_minutes: "auto"`: the length the server picked and why. [cappedBy]: null, "plan", "max", "setting", "balance" or "price_limit". */
data class AutoQuote(val minutes: Double, val seconds: Int, val reason: String, val cappedBy: String?, val askedSeconds: Int?) {
    companion object {
        fun fromJson(o: kotlinx.serialization.json.JsonObject?): AutoQuote? {
            o ?: return null
            val m = o.num("minutes")?.takeIf { it > 0 } ?: return null
            return AutoQuote(m, o.int("seconds") ?: Math.round(m * 60).toInt(), o.str("reason") ?: "media", o.str("capped_by")?.takeIf { it.isNotBlank() }, o.int("asked_seconds"))
        }
    }
}

object AutoLength {
    /** Offered only where the server says so (`lengths.auto`, the knob `auto_length_on`) AND the quote exists (Auto has no number without it). An older server has no field: hidden. */
    fun offered(caps: Capabilities): Boolean = caps.autoLength && caps.quote

    /** Auto is the default once something is attached (a photo or a video); with nothing attached the preset stays. A choice made by hand ([pick]: true Auto, false a preset) always wins. */
    fun selected(offered: Boolean, pick: Boolean?, attachedTotal: Int): Boolean = offered && (pick ?: (attachedTotal > 0))

    /** The minutes the rest of the screen works with: Auto's number once the server said it (the last good answer stays while a new one is on its way), else the form's own length. */
    fun minutes(on: Boolean, result: QuoteResult?, fallback: Double): Double = if (on) result?.auto?.minutes ?: fallback else fallback

    /** The options as Create sends them: with Auto the request says `auto` (the server resolves it with the function the quote used); [minutes] stays the number shown. */
    fun forRequest(o: CreateOptions, on: Boolean, minutes: Double): CreateOptions = if (on) o.copy(minutes = minutes, autoLength = true) else o

    /** A length as Auto names it: "45 s", "2 min", and "2:15 min" between whole minutes (the server's steps are 5 s and 15 s: 2.25 is not "2.25 min"). */
    fun length(m: Double): String {
        val s = Math.round(m * 60).toInt()
        return if (s < 60 || s % 60 == 0) Lengths.short(s / 60.0) else Txt.s(R.string.len_short_minutes, Lengths.clock(s / 60.0))
    }

    /** What the Length pill says: "Auto · about 2 min" once the number is in, plain "Auto" before it. */
    fun pill(result: QuoteResult?): String = result?.auto?.let { Txt.s(R.string.len_auto_about, length(it.minutes)) } ?: Txt.s(R.string.len_auto)

    /** The row in the Length menu: "about 2 min" and the quote's credits (null until the first answer). */
    fun menuDetail(result: QuoteResult?): String? = result?.auto?.let { Txt.s(R.string.len_auto_menu, length(it.minutes)) }

    /** The line under the pills while Auto is chosen: what it does, or the one thing that held it back. */
    fun note(result: QuoteResult?, planMaxMinutes: Double?): String {
        val a = result?.auto
        return when {
            a?.reason == "asked" && a.askedSeconds != null -> Txt.s(R.string.len_auto_asked, length(a.askedSeconds / 60.0))
            a?.cappedBy == "balance" -> Txt.s(R.string.len_auto_balance)
            a?.cappedBy == "plan" -> Txt.s(R.string.len_auto_plan, length(planMaxMinutes ?: a.minutes))
            else -> Txt.s(R.string.len_auto_note)
        }
    }

    /** TalkBack for the pill: "Length, Auto, about 2 min". */
    fun description(result: QuoteResult?): String = Txt.s(R.string.len_auto_desc, pill(result))
}
