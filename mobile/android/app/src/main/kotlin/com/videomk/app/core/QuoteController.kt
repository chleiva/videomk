package com.videomk.app.core

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * The quote's state machine (R249). The composer says what it wants priced ([ask]); this waits [debounceMillis] after the LAST change, cancels a request that is no longer the question (a stale
 * answer is never shown), keeps the last good answer on screen while the next one is on its way, and says "failed" when the call fails so the screen can fall back to its own price (or, where the
 * server needs the quote, show the honest retry line). It never throws and never retries by itself: a new question, [retry] or [refresh] asks again.
 */
class QuoteController(
    private val scope: CoroutineScope,
    private val fetch: suspend (QuoteInputs) -> QuoteResult,
    private val onChange: (QuoteView) -> Unit,
    private val debounceMillis: Long = DEBOUNCE_MILLIS,
    private val wait: suspend (Long) -> Unit = { delay(it) },
) {
    var view: QuoteView = QuoteView()
        private set
    /** What the screen wants priced now (null: nothing, the quote is off). */
    private var target: QuoteInputs? = null
    private var job: Job? = null
    /** How many calls were started (a test and a cost check read it: equal questions must not call again). */
    var calls: Int = 0
        private set

    private fun set(v: QuoteView) { view = v; onChange(v) }

    /**
     * The inputs changed (or did not). The same question as the one already asked or answered does nothing. A new one cancels the one in flight and, after the quiet time, asks.
     * [null] switches the quote off (capabilities say there is none): the answer is forgotten.
     */
    fun ask(inputs: QuoteInputs?) {
        if (inputs == target) return
        target = inputs
        job?.cancel(); job = null
        if (inputs == null) { set(QuoteView()); return }
        set(view.copy(loading = true, failed = false))
        start(inputs, debounce = true)
    }

    /** Try again with the same question (the retry line, or after a 409 `price_changed`: the price is looked at again at once). */
    fun refresh() {
        val t = target ?: return
        job?.cancel()
        set(view.copy(loading = true, failed = false))
        start(t, debounce = false)
    }

    private fun start(inputs: QuoteInputs, debounce: Boolean) {
        job = scope.launch {
            try {
                if (debounce && debounceMillis > 0) wait(debounceMillis)
                calls++
                val r = fetch(inputs)
                if (target == inputs) set(QuoteView(result = r, loading = false, failed = false))   // only the answer to the CURRENT question is ever shown
            } catch (e: CancellationException) { throw e
            } catch (e: Exception) {
                if (target == inputs) set(view.copy(loading = false, failed = true))
            }
        }
    }

    /** The screen is going away. */
    fun cancel() { job?.cancel(); job = null }

    companion object { const val DEBOUNCE_MILLIS = 400L }
}
