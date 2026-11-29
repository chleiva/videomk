package com.videomk.app.core

import com.videomk.app.R
import kotlinx.serialization.json.JsonObject

/**
 * R199, the client side of "non-retryable failures": a failed video carries `can_retry`, `retry_kind` (`try_again`, `continue`, `edit`, `none`) and a friendly `user_message`.
 * The card offers exactly what the server says and nothing else; a server that says nothing (older ones) keeps today's rules ([FailedCardPresentation.make]).
 */
object RetryRefusal {
    /** The sentence for a refused Try again or Continue: the friendly one (`user_message`), else the server's `message`, else the app's own general sentence. */
    fun sentence(o: JsonObject?): String = o?.str("user_message")?.trim()?.takeIf { it.isNotEmpty() } ?: o?.str("message")?.trim()?.takeIf { it.isNotEmpty() } ?: Txt.s(R.string.err_server)

    /** A refusal that carries its own friendly sentence ends the retry for that video (the action is hidden); one without it may be a hiccup the person can try again. */
    fun isFinal(o: JsonObject?): Boolean = o?.str("user_message")?.isNotBlank() == true
}

/** The answer of `generate {"from_video"}` (the one-tap second video) mapped to the app's errors, each with a plain sentence. */
object FollowUpRules {
    fun result(status: Int, body: String): StartedVideo {
        val o = runCatching { parseObject(body) }.getOrNull()
        val code = o?.str("code")
        return when (status) {
            200, 201, 202 -> StartedVideo.fromJson(o ?: throw ApiError.Server)
            401 -> throw ApiError.Unauthorized
            402 -> throw ApiError.InsufficientCredits(o?.int("balance") ?: 0, o?.int("needed") ?: 1)
            404 -> throw ApiError.NotFound
            409 -> throw ApiError.NotReady(VideoStatus.Running(VideoStatus.Stage.Starting))
            429 -> when {
                code == "first_video_budget_spent" -> throw ApiError.FirstVideoBudget(o?.str("message"))
                o?.str("status") == "paused" -> throw ApiError.Paused(RetryRefusal.sentence(o), o?.int("retry_after"))
                code != null -> throw ApiError.Plan(code, RetryRefusal.sentence(o), o?.str("requires_plan"), parseInstant(o?.str("resumes_at")))
                else -> throw ApiError.Quota(RetryRefusal.sentence(o))
            }
            400, 403, 422 -> when {
                o?.str("status") == "blocked" -> throw ApiError.Blocked(RetryRefusal.sentence(o))
                code != null -> throw ApiError.Plan(code, RetryRefusal.sentence(o), o?.str("requires_plan"), parseInstant(o?.str("resumes_at")), o?.obj("limit")?.int("max_seconds"))
                else -> throw ApiError.Invalid(RetryRefusal.sentence(o))
            }
            else -> throw ApiError.Server
        }
    }
}
