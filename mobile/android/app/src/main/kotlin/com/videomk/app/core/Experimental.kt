package com.videomk.app.core

import com.videomk.app.R
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/*
 * R275 (docs/EXPERIMENTAL_FEATURES_2026-11-30.md): a look the owner has not signed off yet carries a small "Experimental" tag. The list comes from the server
 * (`capabilities.experimental = {looks: [ids], label, notes: {id: line}, note}`), so the tag can be taken off with no app release. A server that does not send the field
 * gets the bundled list below (cartoon); a server that sends an empty list means no tag at all. The tag is only information: no dialog, no question, no price or flow change.
 * Same rules as the iPhone app (`ExperimentalLooks.swift`); no Android classes beyond R, so it runs in plain JVM tests.
 */
data class ExperimentalCaps(val looks: Set<String>, /** The server's word for the tag; null: our own. */ val label: String? = null, /** One calm line per look, the server's words. */ val notes: Map<String, String> = emptyMap(), /** R277: the one-time refund; null while the server's switch is off. */ val refund: RefundCaps? = null) {
    fun isExperimental(look: String?): Boolean = look != null && look in looks

    companion object {
        /** What an app uses until the server says otherwise (an older server, or the answer is not loaded yet). */
        val BUNDLED = ExperimentalCaps(setOf("cartoon"))

        /** Null when the field is absent or not an object: the caller then uses [BUNDLED]. A present field with an empty or unreadable list is "no look is experimental". */
        fun fromJson(o: JsonObject?): ExperimentalCaps? {
            o ?: return null
            val raw = o["looks"] as? JsonArray ?: return null
            val looks = raw.mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p.isString }?.content?.trim()?.takeIf { s -> s.isNotEmpty() && s.length <= 64 && !s.contains(' ') } }.toSet()
            val notes = (o["notes"] as? JsonObject)?.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.takeIf { it.isString }?.content?.trim()?.takeIf { it.isNotEmpty() }?.let { k to it } }?.toMap() ?: emptyMap()
            return ExperimentalCaps(looks, o.str("label")?.trim()?.takeIf { it.isNotEmpty() && it.length <= 32 }, notes, RefundCaps.fromJson(o.obj("refund")))
        }
    }
}

object ExperimentalRules {
    /**
     * Owner decision 4 Dec 2026 (R511): the look tiles carry NO "Experimental" chip (Cartoon, Mix) and no "Cartoon is experimental. Results can vary." line under them, on every
     * picker of Create. Only the visible words go: the server's list still drives the refund of R277/R412 ([ExperimentalRefundRules], "Get my credits back" in Info), the tag in a
     * finished video's Info sheet, templates and the cut-out / polish / soften tags. Set true to bring the look chips back.
     */
    const val LOOK_TAGS_SHOWN = false

    /** The tag's word: the server's, else ours ("Experimental" in both languages). */
    fun label(caps: ExperimentalCaps): String = caps.label ?: Txt.s(R.string.looks_experimental)

    /** The look is experimental now (the server's list, or the bundled one while the server says nothing). */
    fun isExperimental(caps: ExperimentalCaps, look: String?): Boolean = caps.isExperimental(look)

    /** The one calm line under the picker while an experimental look is chosen: "Cartoon is experimental. Results can vary." Null for any other look. */
    fun line(caps: ExperimentalCaps, look: String, lookLabel: String?): String? {
        if (!caps.isExperimental(look)) return null
        return caps.notes[look] ?: Txt.s(R.string.looks_experimental_note, lookLabel ?: look.replaceFirstChar { it.uppercase() })
    }

    /** What TalkBack says for a tile: its words, then "Experimental". */
    fun spoken(base: String, experimental: Boolean, caps: ExperimentalCaps): String = if (experimental) "$base, ${label(caps)}" else base
}
