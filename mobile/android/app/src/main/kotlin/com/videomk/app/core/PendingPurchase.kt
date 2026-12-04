package com.videomk.app.core

/*
 * R545: a purchase that Play has taken payment for but our server has not yet confirmed.
 *
 * Owner screenshots (build 484803): the server could not ask Google, the app said "finishing your setup" in a small line and still showed Choose Pro, so the person could pay twice and the Credits
 * sheet still said Free. The marker below is the fix: it is written BEFORE the first call to the server (like the purchase token), survives a restart, and is cleared only when the server confirms the
 * plan, or when the answer is final (the purchase cannot become valid, or Play holds nothing for a long time). While it exists nothing can be bought.
 */

/**
 * [planId] is `pro` or `max` when known. [startedAt] is the clock time of the first sign of the purchase. [storeWaiting]: Play itself says the payment is not complete (a slow payment method), so the
 * wait is on the person's payment, not on us.
 */
data class PendingMarker(val planId: String?, val startedAt: Long, val storeWaiting: Boolean = false) {
    val plan: PayPlan? get() = PayPlan.of(planId)
}

/** Durable marker (shared preferences in the app, one per signed-in account). Written with commit: it must be on disk before the server is asked. */
interface PendingMarkerStore {
    fun load(): PendingMarker?
    fun save(marker: PendingMarker)
    fun clear()
}

class MemoryPendingMarkerStore(private var marker: PendingMarker? = null) : PendingMarkerStore {
    override fun load() = marker
    override fun save(marker: PendingMarker) { this.marker = marker }
    override fun clear() { marker = null }
}

/** What the person is told. [Verifying] and [StoreWaiting] are calm; [Delayed] adds "your payment is safe"; [NeedsHelp] adds how to reach us. */
enum class PendingStage { Verifying, StoreWaiting, Delayed, NeedsHelp }

object PendingPurchase {
    /** After this long the card says it is taking longer than usual. */
    const val DELAY_MS = 60_000L
    /** After this long the card also asks the person to write to us (we keep trying all the same). */
    const val HELP_MS = 60 * 60_000L
    /** A marker with no token and nothing at Play older than this is dropped: Play's own pending payments end after three days. */
    const val GIVE_UP_MS = 7 * 24 * 60 * 60_000L
    const val HELP_ADDRESS = "hello@videomk.com"

    private val BACKOFF = longArrayOf(5_000, 15_000, 45_000, 120_000)
    private const val REPEAT_MS = 300_000L

    /** Wait before try number [attempt] (0 based): 5 s, 15 s, 45 s, 2 min, then every 5 min. */
    fun backoffMs(attempt: Int): Long = if (attempt < 0) BACKOFF[0] else if (attempt < BACKOFF.size) BACKOFF[attempt] else REPEAT_MS

    fun stage(m: PendingMarker, now: Long): PendingStage {
        val age = (now - m.startedAt).coerceAtLeast(0)
        return when {
            m.storeWaiting -> PendingStage.StoreWaiting
            age >= HELP_MS -> PendingStage.NeedsHelp
            age >= DELAY_MS -> PendingStage.Delayed
            else -> PendingStage.Verifying
        }
    }

    /** The purchase is old enough that, with nothing to send and nothing at Play, it is dropped. */
    fun expired(m: PendingMarker, now: Long): Boolean = now - m.startedAt >= GIVE_UP_MS
}
