package com.videomk.app.core

/**
 * What a refused or failed long-video call means (R228 slice A), by the contract's own codes (docs/LONG_VIDEO_CLIENT_CONTRACT_2026-11-29.md section 5) plus the R217 classes.
 * [message] is the SERVER's sentence (already in the person's language, from `message` or `user_message`): it is shown as it comes, never rewritten and never joined to a client
 * sentence that could contradict it. The client owns only titles and buttons.
 */
sealed interface LvError {
    val message: String?

    /** No network, a timeout. */
    data object Network : LvError { override val message: String? = null }
    /** 5xx, 429 without a code, a body that is not what the contract says. Our side: the connection is fine. */
    data class Server(override val message: String? = null, val retryAfterSeconds: Int? = null) : LvError
    /** 401 after the one forced token refresh. */
    data object SignIn : LvError { override val message: String? = null }
    /** 403 `plan_no_long_video`: [requiresPlan] is the cheapest plan that has it; null means not available at all. */
    data class PlanNoLongVideo(val requiresPlan: String?, override val message: String?) : LvError
    /** 429 `daily_limit`: [resetsInSeconds] also comes as `Retry-After`. */
    data class DailyLimit(val limit: Int?, val plan: String?, val resetsAt: String?, val resetsInSeconds: Int?, override val message: String?) : LvError
    /** 402 `insufficient_credits`. */
    data class InsufficientCredits(val balance: Int?, val needed: Int?, override val message: String?) : LvError
    /** 402 `free_not_available` (also the web-only variant): a plain sentence about free credits and plans, never arithmetic. */
    data class FreeNotAvailable(val balance: Int?, val needed: Int?, override val message: String?) : LvError
    /** 403 `plan_limit`: longer than the plan allows (with the tolerance). */
    data class PlanLimit(val plan: String?, val maxMinutes: Double?, val maxMinutesAllowed: Double?, override val message: String?) : LvError
    /** 403 `account_paused`: terminal, no timer, no polling, nothing charged. */
    data class AccountPaused(override val message: String?) : LvError
    /** 503 `paused`: the owner's switch; try again in a little while. */
    data class Paused(override val message: String?, val retryAfterSeconds: Int?) : LvError
    /** 413 `too_big`: over 20 GB. */
    data class TooBig(override val message: String?) : LvError
    /** 409 `source_missing`: the original is gone (7 days): upload again. */
    data class SourceMissing(override val message: String?) : LvError
    /** 404 `library_item_not_found` (R237): the My media video is gone (or never was yours): choose another video. */
    data class LibraryGone(override val message: String?) : LvError
    /** 409 `library_item_not_ready` (R237): the My media video is still being added: a moment. */
    data class LibraryNotReady(override val message: String?, val retryAfterSeconds: Int?) : LvError
    /** 409 `still_settling`: a moment, try again. */
    data class StillSettling(override val message: String?) : LvError
    /** 409 `not_retryable` / `not_resumable` / `not_running`: nothing to do; the answer may carry `retry_kind`. */
    data class NotAllowedNow(val code: String, val retryKind: String?, override val message: String?) : LvError
    /** 400 `bad_trim` (R227): the range is outside the video or shorter than 5 s: the Trim screen must be reopened. */
    data class BadTrim(override val message: String?) : LvError
    /** 400 `bad_cursor`: load the list again from the top, silently. */
    data object BadCursor : LvError { override val message: String? = null }
    /** 400 `bad_request` / `unreadable` and any other 4xx with a code. */
    data class BadRequest(val code: String?, override val message: String?) : LvError
    /** 404 `not_found` on a job: stop polling, show the server sentence. */
    data class NotFound(override val message: String?) : LvError

    /** The R217 class for the connection / server / sign-in lines (`lv_err_conn`, `lv_err_server`, `lv_err_signin`), or null when the server said something specific. */
    val problem: CapsProblem? get() = when (this) {
        Network -> CapsProblem.Connection
        is Server -> CapsProblem.Server
        SignIn -> CapsProblem.SignIn
        else -> null
    }

    /** Worth trying again by itself (a lost connection, a server hiccup, a moment of settling, the owner's pause): never a rule refusal. */
    val transient: Boolean get() = this is Network || this is Server || this is StillSettling || this is Paused || this is LibraryNotReady

    companion object {
        /** HTTP answer to class. [retryAfter] is the `Retry-After` header in seconds. Never throws. */
        fun of(status: Int, body: String?, retryAfter: Int? = null): LvError {
            val o = runCatching { body?.takeIf { it.isNotBlank() }?.let { parseObject(it) } }.getOrNull()
            val code = o?.str("code"); val msg = (o?.str("message") ?: o?.str("user_message"))?.takeIf { it.isNotBlank() }
            return when {
                status == 401 -> SignIn
                code == "plan_no_long_video" -> PlanNoLongVideo(o?.str("requires_plan")?.takeIf { it.isNotBlank() }, msg)
                code == "daily_limit" -> DailyLimit(o?.int("limit"), o?.str("plan"), o?.str("resets_at"), o?.int("resets_in_seconds") ?: retryAfter, msg)
                code == "insufficient_credits" -> InsufficientCredits(o?.int("balance"), o?.int("needed"), msg)
                code == "free_not_available" -> FreeNotAvailable(o?.int("balance"), o?.int("needed"), msg)
                code == "plan_limit" -> PlanLimit(o?.str("plan"), o?.num("max_video_minutes"), o?.num("max_video_minutes_allowed"), msg)
                code == "account_paused" -> AccountPaused(msg)
                code == "paused" || (status == 503 && code == null && o?.str("status") == "paused") -> Paused(msg, retryAfter ?: o?.int("retry_after"))
                code == "too_big" || status == 413 -> TooBig(msg)
                code == "source_missing" -> SourceMissing(msg)
                code == "library_item_not_found" -> LibraryGone(msg)
                code == "library_item_not_ready" -> LibraryNotReady(msg, o?.int("retry_after_s") ?: retryAfter)
                code == "still_settling" -> StillSettling(msg)
                code == "not_retryable" || code == "not_resumable" || code == "not_running" -> NotAllowedNow(code, o?.str("retry_kind"), msg)
                code == "bad_trim" || code == "invalid_trim" -> BadTrim(msg)
                code == "bad_cursor" -> BadCursor
                status == 404 -> NotFound(msg)
                status >= 500 -> Server(msg, retryAfter)
                status == 429 && code == null -> Server(msg, retryAfter)    // API Gateway's own throttle: ours to retry (honouring Retry-After), never the person's connection
                code != null || status in 400..499 -> BadRequest(code, msg)
                else -> Server(msg)
            }
        }

        /** Anything thrown while talking: a network problem or a sign-in end becomes its class; anything else is [Server]. */
        fun of(e: Throwable): LvError = when (e) {
            is LvException -> e.error
            is ApiError.Unauthorized -> SignIn
            is AuthException -> if (e.kind == AuthException.Kind.Network) Network else SignIn
            is ApiError.Network, is java.io.IOException -> Network
            else -> Server(null)
        }
    }
}

/** The one exception of the long-video API client: the class of the failure travels with it. */
class LvException(val error: LvError) : Exception(error.message ?: error.javaClass.simpleName)

/** What a job that FAILED (or was stopped) asks the person to do. One primary action each (design section 3.8). */
enum class LvAction { None, Ok, ChooseAnother, BackToList, Continue, TryAgain, TrimVideo, UploadAgain, SeePlans, NotNow, DailyWait }

enum class LvFailureKind { Blocked, AccountPaused, Continue, TryAgain, PlanLimit, Unreadable, SourceMissing, CostCap, Terminal, Cancelled }

/**
 * A failed job read by the contract: [kind] and the one [action]; the sentence is the server's [message] (`user_message`). [retry] is true only for `continue` (the resume route) and
 * `try_again` (a NEW Start with a NEW `client_request_id`); a terminal failure (`can_retry: false`) never has one. "Not charged" is said only when [charged] is 0.
 */
data class LvFailure(val kind: LvFailureKind, val action: LvAction, val message: String?, val chargedZero: Boolean, val returned: Int) {
    val retry: Boolean get() = action == LvAction.Continue || action == LvAction.TryAgain

    companion object {
        fun of(job: LvJob, canTrim: Boolean = false): LvFailure? {
            val zero = (job.credits?.charged ?: 0) == 0
            val back = job.credits?.refunded ?: 0
            if (job.status == "cancelled") return LvFailure(LvFailureKind.Cancelled, LvAction.ChooseAnother, job.userMessage, zero, back)
            if (job.status != "failed") return null
            val msg = job.userMessage
            fun f(kind: LvFailureKind, action: LvAction) = LvFailure(kind, action, msg, zero, back)
            return when (job.errorCode) {
                "LvBlocked" -> f(LvFailureKind.Blocked, LvAction.ChooseAnother)
                "LvPlanLimit" -> f(LvFailureKind.PlanLimit, if (canTrim) LvAction.TrimVideo else LvAction.ChooseAnother)
                "LvUnreadable" -> f(LvFailureKind.Unreadable, LvAction.ChooseAnother)
                "LvSourceMissing" -> f(LvFailureKind.SourceMissing, LvAction.UploadAgain)
                "LvLibrarySourceMissing" -> f(LvFailureKind.SourceMissing, LvAction.ChooseAnother)   // R237: the My media video was deleted while the job ran: nothing to upload again, choose another
                "CostHardCapExceeded" -> f(LvFailureKind.CostCap, LvAction.Ok)
                else -> when {
                    job.canRetry == false || job.retryKind == "none" -> f(LvFailureKind.Terminal, LvAction.Ok)
                    job.retryKind == "continue" -> f(LvFailureKind.Continue, LvAction.Continue)
                    job.retryKind == "try_again" -> f(LvFailureKind.TryAgain, LvAction.TryAgain)
                    job.retryKind == "edit" -> f(LvFailureKind.Terminal, LvAction.ChooseAnother)
                    else -> f(LvFailureKind.Terminal, LvAction.Ok)
                }
            }
        }
    }
}
