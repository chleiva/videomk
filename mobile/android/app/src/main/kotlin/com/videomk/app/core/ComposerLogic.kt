package com.videomk.app.core

import com.videomk.app.R

/** What the composer's one status line says (docs/UI_DESIGN.md section e). */
enum class StatusKind { Listening, Sending, TooLong, NotAffordable, NoCredits, TooShort, PhotoHint, Ready, Idle, DeckWaiting }

/** The one-tap fix that comes with a problem: switch to a length ([minutes]), or open the credits screen. */
data class StatusFix(val minutes: Double?, val addCredits: Boolean = false) {
    fun label(): String = if (addCredits) Txt.s(R.string.composer_add_credits) else Txt.s(R.string.composer_fix_use, Lengths.short(minutes!!), Lengths.credits(minutes))
    fun description(): String = if (addCredits) Txt.s(R.string.composer_add_credits) else {
        val c = Lengths.credits(minutes!!)
        Txt.n(R.plurals.composer_fix_description, c, Lengths.long(minutes))
    }
}

data class ComposerStatus(val kind: StatusKind, val text: String, val fix: StatusFix? = null) {
    /** Send is drawn in every state; this says whether tapping it starts a video or explains why not. */
    val sendReady: Boolean get() = kind == StatusKind.Ready || kind == StatusKind.PhotoHint
    val isProblem: Boolean get() = kind == StatusKind.TooLong || kind == StatusKind.NotAffordable || kind == StatusKind.NoCredits || kind == StatusKind.TooShort
}

object ComposerLogic {
    /** "A 3 minute video" / "A 15 second video" (Spanish: "Un video de 3 minutos"). */
    internal fun videoOf(m: Double): String =
        if (m >= 1.0 - 1e-9 && m == Math.floor(m)) Txt.n(R.plurals.composer_video_minutes, m.toInt()) else Txt.n(R.plurals.composer_video_seconds, Math.round(m * 60).toInt())

    /** The longest length the balance allows (never 0 minutes); null when the balance is 0 (then the fix is "Add credits"). */
    fun affordableLength(balance: Int, lengths: List<Double>, multiplier: Int = 1, atMost: Double? = null): Double? =
        lengths.sorted().lastOrNull { Lengths.credits(it) * maxOf(1, multiplier) <= balance && (atMost == null || it <= atMost + 1e-9) }

    /**
     * The one-tap fix for "needs N credits, you have M". It prices a length the way the server does (4K costs the server's multiplier) and never offers a LONGER video than the one
     * asked for (a person who chose 30 s at 4K with 1 credit was once sent to "1 min", which still costs 2): no length that pays, or a balance of 0, is "See credits".
     */
    fun affordableFix(balance: Int, lengths: List<Double>, multiplier: Int, chosen: Double): StatusFix =
        if (balance <= 0) StatusFix(null, addCredits = true)
        else affordableLength(balance, lengths, multiplier, atMost = chosen)?.let { StatusFix(it) } ?: StatusFix(null, addCredits = true)

    /** Not enough credits: with a balance of 0 the plain "no credits"; otherwise the need and the fix (a shorter length that pays, else "See credits"). */
    internal fun afford(balance: Int, credits: Int, options: CreateOptions, lengths: List<Double>, serverPrice: Boolean = false): ComposerStatus {
        // R249: with the server's quote the price of another length is not the phone's number (attachments cost too): the only fix is "Get credits", in the spec's words ("You need 12 credits and have 5.")
        if (serverPrice) return if (balance <= 0) ComposerStatus(StatusKind.NoCredits, Txt.s(R.string.composer_no_credits), StatusFix(null, addCredits = true))
            else ComposerStatus(StatusKind.NotAffordable, Txt.s(R.string.cx_need_credits, credits, balance), StatusFix(null, addCredits = true))
        val fix = affordableFix(balance, lengths, options.creditsMultiplier, options.minutes)
        return if (balance <= 0) ComposerStatus(StatusKind.NoCredits, Txt.s(R.string.composer_no_credits), fix)
        else ComposerStatus(StatusKind.NotAffordable, Txt.n(R.plurals.composer_needs_credits, credits, balance), fix)
    }

    /**
     * One message at a time. Priority: listening, sending, too long, not affordable, too short, photo hint, price.
     * [balance] is null for accounts with unlimited credits. [photos] counts phone and My media photos together.
     */
    fun status(text: String, options: CreateOptions, balance: Int?, photos: Int, listening: Boolean, sending: Boolean, lengths: List<Double> = Lengths.OLD_PRESETS, createScreen: Boolean = false, checking: Boolean = false, deck: DeckState? = null, media: Boolean = false, price: Int? = null, serverPrice: Boolean = false, restoring: Boolean = false): ComposerStatus {
        if (restoring) return ComposerStatus(StatusKind.Sending, Txt.s(R.string.composer_restoring))   // R257: "Edit and send again" is still bringing the request back: Create waits
        if (checking) return ComposerStatus(StatusKind.Sending, Txt.s(R.string.composer_checking))
        if (listening) return ComposerStatus(StatusKind.Listening, Txt.s(R.string.composer_listening))
        if (sending) return ComposerStatus(StatusKind.Sending, Txt.s(R.string.composer_starting))
        val count = Brief.normalized(text).length
        val credits = price ?: options.credits   // R249: the server's number when it gave one
        if (count > Brief.MAX_LENGTH) return ComposerStatus(StatusKind.TooLong, Txt.s(R.string.composer_too_long, count, Brief.MAX_LENGTH))
        if (deck != null) return deckStatus(count, options, balance, lengths, deck)
        // with media attached the words are optional: empty or short is fine ("add N more words" is never said)
        val valid = Brief.sendable(text, media)
        val short = !media && text.isNotEmpty() && !Brief.isValid(text)
        if (valid && balance != null && credits > balance) {
            return afford(balance, credits, options, lengths, serverPrice)
        }
        if (createScreen && !valid) return ComposerStatus(StatusKind.TooShort, Txt.s(R.string.composer_describe))
        if (short) return ComposerStatus(StatusKind.TooShort, Txt.s(R.string.composer_add_words, Brief.MIN_LENGTH - count))
        if (!valid) return ComposerStatus(StatusKind.Idle, Txt.n(R.plurals.composer_idle_cost, credits, videoOf(options.minutes)))
        PhotoCapacity.hint(photos, options.minutes, lengths)?.let { hint ->
            val s = PhotoCapacity.suggestion(photos, options.minutes, lengths)
            return ComposerStatus(StatusKind.PhotoHint, hint, s?.let { StatusFix(it) })
        }
        return ComposerStatus(StatusKind.Ready, if (balance == null) Txt.n(R.plurals.composer_ready_credits, credits) else Txt.n(R.plurals.composer_ready_credits_left, credits, balance - credits))
    }
}

/**
 * With a presentation the description is optional (it only steers audience and tone): empty is fine, a few characters are not (the server wants 10 or none),
 * and Create waits until the presentation is ready.
 */
private fun deckStatus(count: Int, options: CreateOptions, balance: Int?, lengths: List<Double>, deck: DeckState): ComposerStatus {
    if (deck !is DeckState.Ready) return ComposerStatus(StatusKind.DeckWaiting, Txt.s(if (deck is DeckState.Failed) R.string.deck_status_failed else R.string.deck_status_waiting))
    if (count in 1 until Brief.MIN_LENGTH) return ComposerStatus(StatusKind.TooShort, Txt.s(R.string.deck_status_short))
    val credits = options.credits
    if (balance != null && credits > balance) {
        return ComposerLogic.afford(balance, credits, options, lengths)
    }
    return ComposerStatus(StatusKind.Ready, if (balance == null) Txt.n(R.plurals.composer_ready_credits, credits) else Txt.n(R.plurals.composer_ready_credits_left, credits, balance - credits))
}

/** Where a chosen photo comes from. */
enum class PhotoSource { Phone, Library }

/** Counts and wording for the Add photos sheet's selection bar. One selection across both tabs, at most [PhotoLimits.MAX_PHOTOS] in total with what is already attached. */
object AddPhotosLogic {
    fun total(phone: Int, library: Int) = phone + library
    fun room(phone: Int, library: Int) = maxOf(0, PhotoLimits.MAX_PHOTOS - total(phone, library))
    fun limitReached(phone: Int, library: Int) = total(phone, library) >= PhotoLimits.MAX_PHOTOS

    val LIMIT_MESSAGE: String get() = Txt.s(R.string.composer_limit_message, PhotoLimits.MAX_PHOTOS)

    fun title(selected: Int) = if (selected == 0) Txt.s(R.string.composer_choose_photos) else Txt.n(R.plurals.composer_selected, selected)

    fun subline(phone: Int, library: Int, minutes: Double): String {
        val n = total(phone, library)
        if (n == 0) return Txt.s(R.string.composer_choose_up_to, PhotoLimits.MAX_PHOTOS)
        val parts = buildList {
            if (phone > 0) add(Txt.s(R.string.composer_from_phone, phone))
            if (library > 0) add(Txt.s(R.string.composer_from_library, library))
        }.joinToString(", ")
        val fit = PhotoCapacity.capacity(minutes)
        val tail = if (n > PhotoLimits.MAX_PHOTOS * 8 / 10) " " + Txt.s(R.string.composer_n_of_max, n, PhotoLimits.MAX_PHOTOS) else ""
        val fitText = " " + Txt.s(R.string.composer_about_fit, fit, PhotoCapacity.minutesText(minutes))
        return "$parts.$tail$fitText"
    }

    fun addLabel(selected: Int) = if (selected == 0) Txt.s(R.string.composer_add) else Txt.s(R.string.composer_add_n, selected)
}

/** The look of one tile in the Media grid while uploading (docs/UI_DESIGN.md section m). */
enum class TileState { Queued, Uploading, Processing, Done, Failed, AlreadyThere, Waiting }

object UploadTiles {
    /**
     * [listed]: the server already lists this photo (so its thumbnail can take over). [stopped]: the queue is paused, offline or out of space.
     */
    fun state(state: UploadState, listed: Boolean, stopped: Boolean): TileState = when (state) {
        UploadState.Duplicate -> TileState.AlreadyThere
        UploadState.NoSpace -> TileState.Waiting
        UploadState.Failed -> TileState.Failed
        UploadState.Queued -> if (stopped) TileState.Waiting else TileState.Queued
        UploadState.Uploading -> TileState.Uploading
        UploadState.Done -> if (listed) TileState.Done else TileState.Processing
    }

    fun processingLabel(secondsSinceUploaded: Long): String = when {
        secondsSinceUploaded >= 120 -> Txt.s(R.string.composer_processing_long)
        secondsSinceUploaded >= 30 -> Txt.s(R.string.composer_processing_still)
        else -> Txt.s(R.string.composer_processing)
    }

    /** The four numbers in the expanded upload panel. */
    data class Stats(val added: Int, val gettingReady: Int, val waiting: Int, val needYou: Int)

    fun stats(items: List<QueueItem>, listedIds: Set<String>): Stats = Stats(
        added = items.count { it.state == UploadState.Done && it.mediaId in listedIds },
        gettingReady = items.count { it.state == UploadState.Done && it.mediaId !in listedIds },
        waiting = items.count { it.state == UploadState.Queued || it.state == UploadState.Uploading || it.state == UploadState.NoSpace },
        needYou = items.count { it.state == UploadState.Failed },
    )

    /** The one summary per batch: "120 photos added. 12 were already there." */
    fun summary(added: Int, duplicates: Int, failed: Int, noSpace: Int = 0): String {
        val parts = ArrayList<String>()
        parts.add(if (added == 0 && (duplicates > 0 || failed > 0 || noSpace > 0)) Txt.s(R.string.composer_summary_none_added) else Txt.n(R.plurals.composer_summary_added, added))
        if (duplicates > 0) parts.add(Txt.n(R.plurals.composer_summary_duplicates, duplicates))
        if (failed > 0) parts.add(Txt.n(R.plurals.composer_summary_failed, failed))
        if (noSpace > 0) parts.add(Txt.n(R.plurals.composer_summary_no_space, noSpace))
        return parts.joinToString(" ")
    }

    /** "about 4 min" from the average speed so far; null until there is something to measure. */
    fun etaText(bytesLeft: Long, bytesDone: Long, elapsedMillis: Long): String? {
        if (bytesDone <= 0 || elapsedMillis < 3000 || bytesLeft <= 0) return null
        val seconds = bytesLeft.toDouble() / (bytesDone.toDouble() / (elapsedMillis / 1000.0))
        return if (seconds < 60) Txt.s(R.string.composer_eta_under_minute) else Txt.s(R.string.composer_eta_minutes, Math.round(seconds / 60).toInt())
    }
}
