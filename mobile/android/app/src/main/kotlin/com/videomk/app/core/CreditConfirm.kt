package com.videomk.app.core

import kotlinx.serialization.json.JsonObject
import kotlin.math.ceil
import kotlin.math.max
import kotlin.math.min

// R340: the credits confirmation shown AFTER the first review (docs/CREDIT_CONFIRM_R340.md). Pure parts only: what the review's `credits` block means and the countdown state machine.
// The card (ui/CreditConfirmCard.kt) only draws this state; the view model decides what happens at "start" and "cancel". The countdown ends in "start": the only reason to stop is not enough credits.

/** Seconds before the video starts by itself. */
const val CONFIRM_SECONDS = 5
/** With TalkBack or Switch Access on, the countdown is never shorter than this (and pauses while accessibility focus is in the card). */
const val CONFIRM_ASSISTIVE_SECONDS = 10
/** At most this many silent re-reviews after a 409 `price_changed` per tap. */
const val MAX_RE_REVIEWS = 2

data class ExtraScenes(val credits: Int, val baseCredits: Int, val refundIfNone: Boolean)

/** The `credits` block of the review. [token] is what Create takes: the number shown is the number charged. */
data class ReviewCredits(val credits: Int, val baseCredits: Int, val extra: ExtraScenes?, val balance: Int?, val enough: Boolean?, val unlimited: Boolean, val token: String?) {
    /** Not enough credits: decided by the review, before any work. Unlimited accounts are never stopped. */
    val short: Boolean get() = !unlimited && enough == false

    companion object {
        private fun whole(v: Double?): Int? = v?.takeIf { it.isFinite() && it >= 0 }?.let { ceil(it).toInt() }

        /** Lenient: without a usable `credits` there is no confirmation to show and Create simply goes on (an older server, or a price that could not be worked out). */
        fun parse(o: JsonObject?): ReviewCredits? {
            o ?: return null
            val credits = whole(o.num("credits")) ?: return null
            val x = o.obj("extra_scenes")
            val extraCredits = whole(x?.num("credits"))
            val extra = if (x != null && extraCredits != null && extraCredits > 0) ExtraScenes(extraCredits, whole(x.num("base_credits")) ?: max(0, credits - extraCredits), x.bool("refund_if_none") == true) else null
            return ReviewCredits(
                credits = credits, baseCredits = extra?.baseCredits ?: credits, extra = extra, balance = o.num("balance")?.toInt(), enough = o.bool("enough"),
                unlimited = o.bool("unlimited") == true, token = o.str("price_token")?.takeIf { it.isNotBlank() },
            )
        }

        /** The same facts from a quote (a request with no words has no review: its credits are the quote asked at the tap, spec 7.5). */
        fun fromQuote(q: QuoteResult): ReviewCredits = ReviewCredits(q.credits, q.credits, null, q.balance, q.enough, q.unlimited, q.priceToken)
    }
}

enum class ConfirmPhase { Counting, Paused, Started, Cancelled }
enum class ConfirmWhy { Timer, Now, Left }

/** The countdown as a value (no timers inside: the screen feeds it elapsed real time, tests feed it numbers). */
data class ConfirmState(val phase: ConfirmPhase, val totalMs: Long, val remainingMs: Long, val why: ConfirmWhy? = null) {
    /** Whole seconds left, rounded up: "Starts in 5 s" until the last tenth, never "0 s" while it is still running. */
    val secondsLeft: Int get() = ceil(remainingMs / 1000.0).toInt()
    /** 1 at the start, 0 at the end: the bar's width (it drains). */
    val drained: Float get() = if (totalMs > 0) min(1f, max(0f, remainingMs.toFloat() / totalMs)) else 0f
    val settled: Boolean get() = phase == ConfirmPhase.Started || phase == ConfirmPhase.Cancelled

    sealed interface Event {
        data class Tick(val dtMs: Long) : Event
        data object Pause : Event
        data object Resume : Event
        /** "Start now". */ data object Now : Event
        data object Cancel : Event
        /** The app was left while the countdown ran: the video starts right away (never lost, never waiting for a screen nobody sees). */
        data object Left : Event
    }

    fun reduce(e: Event): ConfirmState {
        if (settled) return this   // settled: nothing changes it (a late Cancel after Start is a no-op)
        return when (e) {
            is Event.Tick -> if (phase != ConfirmPhase.Counting) this else {
                val left = max(0L, remainingMs - max(0L, e.dtMs))
                if (left == 0L) copy(phase = ConfirmPhase.Started, remainingMs = 0, why = ConfirmWhy.Timer) else copy(remainingMs = left)
            }
            Event.Pause -> if (phase == ConfirmPhase.Counting) copy(phase = ConfirmPhase.Paused) else this
            Event.Resume -> if (phase == ConfirmPhase.Paused) copy(phase = ConfirmPhase.Counting) else this
            Event.Now -> copy(phase = ConfirmPhase.Started, why = ConfirmWhy.Now)
            Event.Left -> copy(phase = ConfirmPhase.Started, why = ConfirmWhy.Left)
            Event.Cancel -> copy(phase = ConfirmPhase.Cancelled)
        }
    }

    companion object {
        /** A screen reader gets at least 10 s: the countdown is never a timing trap (WCAG 2.2.1). */
        fun seconds(assistive: Boolean = false, seconds: Int = CONFIRM_SECONDS): Int {
            val base = if (seconds > 0) seconds else CONFIRM_SECONDS
            return if (assistive) max(CONFIRM_ASSISTIVE_SECONDS, base) else base
        }
        fun start(seconds: Int = CONFIRM_SECONDS) = ConfirmState(ConfirmPhase.Counting, seconds * 1000L, seconds * 1000L)
    }
}

/** Top-level alias of [ConfirmState.seconds] (the spec's `confirmSeconds(assistive)`). */
fun confirmSeconds(assistive: Boolean = false): Int = ConfirmState.seconds(assistive)

/** What a silent re-review of a queued request found (the price moved: 409). */
sealed interface Reprice {
    /** The review's new token: send once more with it. */
    data class Token(val token: String, val credits: Int) : Reprice
    data class NeedsCredits(val needed: Int, val balance: Int) : Reprice
    /** No review could be had (offline, old server): send without a token; the wallet still protects the balance. */
    data object Unavailable : Reprice
}

/** R340: reviewing a saved request again (after a 409), without a screen. Pure, so it is unit tested. */
object Repricing {
    /** The review of the saved request: its words, options and attachments; `credits_for` is the quote body of what it carries (photos are declared by count, My media and clips by id). */
    fun request(job: QueuedCreate): IntakeRequest = IntakeRequest(
        job.brief, job.options, job.files.size, clipIds = job.clips, libraryVideoIds = job.library, libraryChoices = job.choices,
        creditsFor = QuoteInputs(
            minutes = job.options.minutes, resolution = job.options.resolution, libraryIds = job.library, libraryChoices = job.choices, clipIds = job.clips, declaredPhotos = job.files.size,
            auto = job.options.autoLength, prompt = if (job.options.autoLength) Brief.normalized(job.brief) else null, coldOpen = job.options.coldOpen,
            cutout = job.options.v2.cutout, split = job.options.v2.split,   // R364: the re-review binds to the same choice
            scriptMode = job.options.scriptMode, webAddress = job.options.webAddress, documents = job.options.documents,
            polish = job.options.v2.polish, tighten = job.options.v2.tighten, soften = job.options.v2.soften, template = job.options.template,
            templateFields = if (job.options.template != null) TemplateRules.fieldsOf(job.options) else JsonObject(emptyMap()),
        ).toJson(),
    )

    /** A request with no words (media only) or a presentation has no review: nothing to ask. */
    fun canReview(job: QueuedCreate): Boolean = job.deck == null && Brief.isValid(job.brief)

    fun of(r: IntakeResult): Reprice = when (r) {
        is IntakeResult.Ok -> r.credits?.let { c -> if (c.short) Reprice.NeedsCredits(c.credits, c.balance ?: 0) else c.token?.let { Reprice.Token(it, c.credits) } } ?: Reprice.Unavailable
        is IntakeResult.NeedsCredits -> Reprice.NeedsCredits(r.needed, r.balance)
        else -> Reprice.Unavailable
    }

    suspend fun run(intake: IntakeApi?, job: QueuedCreate): Reprice {
        if (intake == null || !canReview(job)) return Reprice.Unavailable
        return of(IntakeCheck(intake).run(request(job)))
    }
}

/** R340: what Create does with a review's answer. Pure, so the view model's transitions are unit tested without a screen. */
object ConfirmRules {
    sealed interface Decision {
        /** No number to show (an older server, a price that could not be worked out, offline): Create goes on without a token. */
        data object GoOn : Decision
        /** The countdown card, with the credits and the token Create will send. */
        data class Confirm(val credits: ReviewCredits) : Decision
        /** Not enough credits: the short card; nothing starts. */
        data class Short(val needed: Int, val balance: Int) : Decision
    }

    fun decide(credits: ReviewCredits?): Decision = when {
        credits == null -> Decision.GoOn
        credits.short -> Decision.Short(credits.credits, credits.balance ?: 0)
        else -> Decision.Confirm(credits)
    }

    /** A 409 `price_changed` while starting: review again silently, at most [MAX_RE_REVIEWS] times per tap, then the generic "could not start" line. */
    fun canReReview(done: Int): Boolean = done < MAX_RE_REVIEWS
}
