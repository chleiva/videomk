package com.videomk.app.core

import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/**
 * R373: when a Create draft may come back, and when it must not. Pure, so it is unit-tested (docs/CREATE_DRAFT_R373.md).
 *
 * Rules (owner, 2 Dec 2026): opening Create from "New video" starts CLEAN, unless the person LEFT a draft younger than 30 minutes without sending: then ONE calm banner asks
 * "Continue your draft?" (Continue / Start new; neither is automatic). An older draft, or one nobody left (no leave time), is dropped silently. A draft is never mixed with a new pick.
 */
enum class OpenEntry {
    /** "New video" (the + button, the Videos tab). */
    NewVideo,
    /** Something comes WITH the open (My media "Make a video", a remix, "Edit and send again", Share to VideoMK): it always starts from a clean draft. */
    Prefilled,
}

enum class OpenDecision {
    /** Nothing to bring back and nothing to drop. */
    Clean,
    /** There is an old or unowned draft: remove it silently, then start clean. */
    DropSilently,
    /** A young left draft: show the banner and wait for the person's answer. */
    OfferContinue,
}

/** What Create holds that belongs to ONE draft. */
data class DraftContent(val text: String = "", val attachments: Int = 0, val optionsChosen: Boolean = false, val lookChosen: Boolean = false, val reviewOpen: Boolean = false) {
    val hasDraft: Boolean get() = text.isNotBlank() || attachments > 0
}

object DraftPolicy {
    const val MAX_AGE_MILLIS: Long = 30L * 60L * 1000L

    /** A draft left at [leftAt] (epoch ms) is young for 30 minutes; null (never left) or a clock that went backwards is not young. */
    fun isYoung(leftAt: Long?, now: Long): Boolean = leftAt != null && now >= leftAt && now - leftAt < MAX_AGE_MILLIS

    fun onOpen(entry: OpenEntry, hasDraft: Boolean, leftAt: Long?, now: Long): OpenDecision = when {
        !hasDraft -> OpenDecision.Clean
        entry == OpenEntry.Prefilled -> OpenDecision.DropSilently
        isYoung(leftAt, now) -> OpenDecision.OfferContinue
        else -> OpenDecision.DropSilently
    }

    /** The banner shows exactly when the decision is to offer. */
    fun showsBanner(d: OpenDecision): Boolean = d == OpenDecision.OfferContinue

    /** The video was STARTED (202 / queued for sending): everything goes at that moment. */
    fun afterStart(@Suppress("UNUSED_PARAMETER") before: DraftContent): DraftContent = DraftContent()

    /** What a pick adds to: a restored (older) draft is never merged with a new pick. [restored] = ids that came back from an older session; the pick starts from an empty tray unless the person chose Continue. */
    fun trayForPick(restored: List<String>, picked: List<String>, continued: Boolean): List<String> {
        val base = if (continued) restored else emptyList()
        return (base + picked).distinct()   // R357: the same item is never in twice
    }

    /** A restore brings back text AND attachments AND options together, or nothing. */
    fun restoreAll(meta: DraftMeta?, now: Long, attachmentsOnDisk: Int): Boolean =
        meta != null && isYoung(meta.leftAt, now) && (attachmentsOnDisk > 0 || meta.text.isNotBlank())
}

/** What is kept on the phone about a draft that was left: when, the words and the options (CreatePrefs json). The files live in the draft folder and the app's whole-video queue. */
data class DraftMeta(val leftAt: Long, val text: String, val optionsJson: String?) {
    fun toJson(): String = buildJsonObject { put("leftAt", leftAt); put("text", text); optionsJson?.let { put("options", it) } }.toString()

    companion object {
        fun fromJson(s: String?): DraftMeta? = runCatching {
            val o = parseObject(s ?: return null)
            DraftMeta(o.num("leftAt")?.toLong() ?: return null, o.str("text").orEmpty(), o.str("options"))
        }.getOrNull()
    }
}
