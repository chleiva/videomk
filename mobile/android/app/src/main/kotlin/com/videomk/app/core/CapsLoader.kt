package com.videomk.app.core

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay

/** Where the last good capabilities answer is kept on the phone (the raw JSON the server wrote). A fake in tests, shared preferences in the app. */
interface CapsStore {
    fun read(key: String): String?
    fun write(key: String, json: String)
}

object CapsCache {
    /** One copy per account and language: the labels and notes come back in the app language, and another account may have another plan. */
    fun key(account: String?, language: String): String = "caps|${account?.trim()?.lowercase().orEmpty().ifEmpty { "me" }}|${language.take(2).lowercase()}"
}

/** What Create knows about its options (R209). [Loading]: nothing yet (say "Loading options…", never "coming soon"). [Ready]: shown. [Failed]: said in one line with Try again. */
enum class CapsPhase { Loading, Ready, Failed }

/** The one line under the pills while the options are not (all) there, or null. [kept]: an earlier good answer is on screen. */
data class CapsNotice(val phase: CapsPhase, val kept: Boolean)

/**
 * Loads the capabilities the way a phone on a bad network needs it (the R207 iOS rules): the last good answer is shown AT ONCE, the server is asked, a failure is tried again after 2, 5 and 12 seconds,
 * and when it still fails the state says so ([CapsPhase.Failed]) while whatever was on screen STAYS. A failure never replaces anything with [Capabilities.FALLBACK]. Only when every try
 * says "not found" and nothing is known does the plain table stand, as the server's own answer ([Capabilities.NO_ENDPOINT]).
 */
class CapsLoader(
    private val retryDelaysMs: List<Long> = RETRY_MS,
    private val wait: suspend (Long) -> Unit = { delay(it) },
) {
    suspend fun load(api: IntakeApi, hasAnswer: () -> Boolean, apply: (Capabilities) -> Unit, state: (CapsPhase) -> Unit) {
        val cached = api.cachedCapabilities()
        if (cached != null && !hasAnswer()) apply(cached)
        state(if (hasAnswer() || cached != null) CapsPhase.Ready else CapsPhase.Loading)
        var tries = 0
        var onlyNotFound = true
        while (true) {
            try {
                val c = api.capabilities()
                apply(c); state(CapsPhase.Ready)
                return
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (e !is ApiError.NotFound) onlyNotFound = false
                if (tries >= retryDelaysMs.size) {
                    if (onlyNotFound && cached == null && !hasAnswer()) { apply(Capabilities.NO_ENDPOINT); state(CapsPhase.Ready) } else state(CapsPhase.Failed)
                    return
                }
                wait(retryDelaysMs[tries++])
            }
        }
    }

    companion object {
        val RETRY_MS = listOf(2_000L, 5_000L, 12_000L)

        /** The line to show, or null when nothing needs saying. */
        fun notice(phase: CapsPhase, caps: Capabilities): CapsNotice? = when (phase) {
            CapsPhase.Loading -> if (caps.fromServer) null else CapsNotice(CapsPhase.Loading, kept = false)
            CapsPhase.Failed -> CapsNotice(CapsPhase.Failed, kept = caps.fromServer)
            CapsPhase.Ready -> null
        }
    }
}
