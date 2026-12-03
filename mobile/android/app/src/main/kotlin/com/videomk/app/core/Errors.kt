package com.videomk.app.core

import com.videomk.app.R

/** [message] is resolved when it is read (never at construction), so it follows the app language. Text that came from the server is shown as received. */
sealed class ApiError : Exception() {
    abstract override val message: String

    data object Unauthorized : ApiError() { override val message: String get() = Txt.s(R.string.err_session_expired) }
    data class Invalid(val text: String) : ApiError() { override val message: String get() = text }
    data class Quota(val text: String) : ApiError() { override val message: String get() = text }
    data class NotReady(val status: VideoStatus) : ApiError() { override val message: String get() = Txt.s(R.string.err_video_not_ready) }
    /** The video changed since it was loaded, or a render is already running (editor only). */
    data class Conflict(val text: String) : ApiError() { override val message: String get() = text }
    /** My media: nothing at all fits in the remaining storage (HTTP 402 `storage_full`). */
    data class StorageFull(val usedBytes: Long, val limitBytes: Long) : ApiError() { override val message: String get() = Txt.s(R.string.err_storage_full) }
    /**
     * A refusal of adding a video to My media, as its stable `code` says: `library_videos_full` (402, the plan's video count: [text] is the server's sentence with the number),
     * `video_upload_paused` (503), `clip_not_ready` (400: the clip expired or is gone), `keep_failed` (502, try again). [text] is the server's message, in the person's language.
     */
    data class LibraryVideo(val code: String, val text: String, val limitItems: Int? = null, val usedItems: Int? = null, val requiresPlan: String? = null) : ApiError() { override val message: String get() = text }
    /** Create said a library video is not ready as a clip: `video_preparing` (it is being prepared) or `video_not_prepared` (nobody asked). The app prepares it again and sends again. */
    data class LibraryClip(val code: String, val text: String) : ApiError() { override val message: String get() = text }
    /** Create said `too_many_video_clips` (HTTP 400): the hard backstop of [VideoCap.MAX] videos in one video. Edited, never sent again as it was; the sentence is the app's own, in the app's language. */
    data class TooManyVideos(val max: Int) : ApiError() { override val message: String get() = Txt.s(R.string.reject_too_many_videos, max) }
    /** R196: today's first-video budget is spent (HTTP 429 `first_video_budget_spent`). Nothing was charged; the sentence is the app's own. */
    data class FirstVideoBudget(val text: String? = null) : ApiError() { override val message: String get() = Txt.s(R.string.first_err_budget) }
    /** R249: Create answered 409 `price_changed`: the price now ([credits]) is above the quoted one ([quoted], null for an invalid token). Nothing was charged and nothing started; the screen shows the new price and the person taps Create again. */
    data class PriceChanged(val credits: Int, val quoted: Int?, val reason: String) : ApiError() { override val message: String get() = Txt.n(R.plurals.cx_price_changed, credits, credits) }
    /** R269: the server wants the AI data consent first (403 `ai_consent_required`, only where the server switch is on): nothing was sent or charged; the app shows the consent sheet at the next tap. */
    data object ConsentRequired : ApiError() { override val message: String get() = Txt.s(R.string.consent_err_required) }
    data object NotFound : ApiError() { override val message: String get() = Txt.s(R.string.err_not_found) }
    /** The safety check stopped the request (HTTP 400 `{status: "blocked"}` or a blocked brief). Nothing was charged. */
    data class Blocked(val text: String) : ApiError() { override val message: String get() = text }
    /** The account is paused after repeated safety stops (HTTP 429 `{status: "paused"}`); [retryAfterSeconds] says when it can try again. */
    data class Paused(val text: String, val retryAfterSeconds: Int?) : ApiError() { override val message: String get() = text }
    /** A presentation call the server refused with one of its stable `code`s (`deck_encrypted`, `too_many_decks`, `missing`...). [text] is the server's localized message. */
    data class Deck(val code: String, val text: String) : ApiError() { override val message: String get() = text }
    /**
     * A refusal that comes from the account's plan (docs/PLANS.md section 4): too long, 4K, no watermark, more photos than the plan uses, or free videos that are
     * not available or used up for today ([resumesAt]). Nothing was charged. [text] is the server's localized sentence, shown as received.
     */
    data class Plan(val code: String, val text: String, val requiresPlan: String? = null, val resumesAt: java.time.Instant? = null, val maxSeconds: Int? = null) : ApiError() { override val message: String get() = text }
    /** A template the server refused (HTTP 400 `template_*`: unknown, old, untouched value, a slot not met...). [text] is the server's sentence in the person's language; nothing was charged. See [TemplateRules.clearsTemplate]. */
    /** R341: 400 `cap.motion.unavailable`: the server's Dynamic motion switch went off. The row goes and the request is sent again without it. */
    data class MotionUnavailable(val text: String) : ApiError() { override val message: String get() = text }
    data class Template(val code: String, val text: String) : ApiError() { override val message: String get() = text }
    data object Network : ApiError() { override val message: String get() = Txt.s(R.string.err_network) }
    data object Server : ApiError() { override val message: String get() = Txt.s(R.string.err_server) }
    data class InsufficientCredits(val balance: Int, val needed: Int) : ApiError() {
        override val message: String get() = Txt.n(R.plurals.err_insufficient_credits, needed, balance)
    }
}

class AuthException(val kind: Kind) : Exception(kind.name) {
    /** [Network]: the auth server could not be reached (as opposed to [Failed], an answer that could not be used). */
    enum class Kind { SignedOut, Cancelled, Failed, AccountLink, Network }
}
