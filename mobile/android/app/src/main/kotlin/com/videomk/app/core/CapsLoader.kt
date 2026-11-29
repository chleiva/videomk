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

/**
 * WHY the options could not be loaded (R217), so the line says the true thing: [Connection] (no network, a timeout: "check your connection"), [Server] (the server answered
 * with an error or something unusable: 5xx, 429, a body that is not the options: "our side, we keep trying"; the person's connection is fine), [SignIn] (the session is no longer accepted
 * even after the token was refreshed once, or the sign-in cannot be renewed: "sign in again"). Before R217 every failure said "Check your connection": on QA a server that answered 502 for
 * hours (a Lambda that could not start) was reported to the owner as a Wi-Fi problem.
 */
enum class CapsProblem { Connection, Server, SignIn }

/** The one line under the pills while the options are not (all) there, or null. [kept]: an earlier good answer is on screen. [problem]: what to say when the phase is Failed. */
data class CapsNotice(val phase: CapsPhase, val kept: Boolean, val problem: CapsProblem = CapsProblem.Connection)

/**
 * Loads the capabilities the way a phone on a bad network needs it (the R207 iOS rules): the last good answer is shown AT ONCE, the server is asked, a failure is tried again after 2, 5 and 12 seconds,
 * and when it still fails the state says so ([CapsPhase.Failed], with the true [CapsProblem]) while whatever was on screen STAYS; then it keeps asking by itself (R217) until one answer works. A failure never replaces anything with [Capabilities.FALLBACK]. Only when every try
 * says "not found" and nothing is known does the plain table stand, as the server's own answer ([Capabilities.NO_ENDPOINT]).
 */
class CapsLoader(
    private val retryDelaysMs: List<Long> = RETRY_MS,
    private val wait: suspend (Long) -> Unit = { delay(it) },
    /** After the quick tries failed (and the problem is not the sign-in) the screen goes on asking by itself, quietly, at these gaps (about 10 minutes in all), ending the line the moment one works. */
    private val slowRetryDelaysMs: List<Long> = SLOW_RETRY_MS,
) {
    /**
     * [showCached] puts the copy kept on the phone on screen (not a fresh answer); [apply] a fresh one. [freshAnswers] counts the fresh server answers any caller got meanwhile (Library, Media,
     * Create): when one arrived while this load was failing, the failure is not shown (the screen is fine). [problem] says why a Failed state failed (null whenever the state is not Failed).
     */
    suspend fun load(
        api: IntakeApi, hasAnswer: () -> Boolean, apply: (Capabilities) -> Unit, state: (CapsPhase) -> Unit,
        problem: (CapsProblem?) -> Unit = {}, showCached: (Capabilities) -> Unit = apply, freshAnswers: () -> Int = { 0 },
    ) {
        val cached = api.cachedCapabilities()
        if (cached != null && !hasAnswer()) showCached(cached)
        state(if (hasAnswer() || cached != null) CapsPhase.Ready else CapsPhase.Loading)
        val fresh0 = freshAnswers()
        var tries = 0
        var onlyNotFound = true
        var last: CapsProblem = CapsProblem.Connection
        fun succeeded(c: Capabilities) { apply(c); problem(null); state(CapsPhase.Ready) }
        while (true) {
            try {
                succeeded(api.capabilities())
                return
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (e !is ApiError.NotFound) onlyNotFound = false
                last = classify(e)
                // the session is not accepted (after ApiClient's one forced token refresh) or cannot be renewed: asking again in seconds cannot help, say so now
                if (last == CapsProblem.SignIn) { fail(state, problem, last, freshAnswers() != fresh0); return }
                if (tries >= retryDelaysMs.size) {
                    if (onlyNotFound && cached == null && !hasAnswer()) { apply(Capabilities.NO_ENDPOINT); problem(null); state(CapsPhase.Ready); return }
                    break
                }
                wait(retryDelaysMs[tries++])
            }
        }
        // still failing: say so (with Try again), and keep asking by itself, so a server that recovers fixes the screen without a tap
        fail(state, problem, last, freshAnswers() != fresh0)
        for (gap in slowRetryDelaysMs) {
            wait(gap)
            if (freshAnswers() != fresh0) { problem(null); state(CapsPhase.Ready); return }
            if (!hasAnswer()) state(CapsPhase.Loading)   // visible: "Loading options…" while this try is out, then the line again if it fails
            try {
                succeeded(api.capabilities())
                return
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                last = classify(e)
                fail(state, problem, last, freshAnswers() != fresh0)
                if (last == CapsProblem.SignIn) return
            }
        }
    }

    private fun fail(state: (CapsPhase) -> Unit, problem: (CapsProblem?) -> Unit, why: CapsProblem, freshMeanwhile: Boolean) {
        if (freshMeanwhile) { problem(null); state(CapsPhase.Ready) } else { problem(why); state(CapsPhase.Failed) }   // never leave the error line up over a screen that has since been answered
    }

    companion object {
        val RETRY_MS = listOf(2_000L, 5_000L, 12_000L)
        val SLOW_RETRY_MS = listOf(30_000L, 30_000L, 30_000L, 60_000L, 60_000L, 60_000L, 120_000L, 120_000L, 120_000L)

        /**
         * What a failed try means (R217). A 401 never gets here as a plain "connection" problem: ApiClient refreshed the token once and retried; [ApiError.Unauthorized] (or an auth
         * answer that is not "the auth server was unreachable") is [CapsProblem.SignIn]. No network / timeout is [CapsProblem.Connection]. Everything else the server did is [CapsProblem.Server].
         */
        fun classify(e: Throwable): CapsProblem = when (e) {
            is ApiError.Unauthorized -> CapsProblem.SignIn
            is AuthException -> if (e.kind == AuthException.Kind.Network) CapsProblem.Connection else CapsProblem.SignIn
            is ApiError.Network, is java.io.IOException -> CapsProblem.Connection
            else -> CapsProblem.Server   // 5xx, 429, "not found", a 200 whose body is not the options
        }

        /** The line to show, or null when nothing needs saying. */
        fun notice(phase: CapsPhase, caps: Capabilities, problem: CapsProblem = CapsProblem.Connection): CapsNotice? = when (phase) {
            CapsPhase.Loading -> if (caps.fromServer) null else CapsNotice(CapsPhase.Loading, kept = false)
            CapsPhase.Failed -> CapsNotice(CapsPhase.Failed, kept = caps.fromServer, problem = problem)
            CapsPhase.Ready -> null
        }
    }
}
