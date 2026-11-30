package com.videomk.app.core

import androidx.annotation.StringRes
import com.videomk.app.R
import kotlinx.serialization.json.JsonObject

/*
 * Continue a failed video from where it stopped (docs/VIDEO_RECOVERY_2026-11-29.md): the capability, the answers of `POST .../videos/{id}/resume`, and what a failed or
 * in-progress card says. Pure and unit-tested (RecoveryTest): the screens only draw what [FailedCardPresentation] and [VideoCardInfo] hand them. Mirrors the iPhone app's
 * `Recovery.swift`.
 */

/** Which part of making a video stopped (`failed_stage`). An unknown word from a newer server reads as "not said" (null). */
enum class FailedStage(val wire: String) {
    Planning("planning"), Producing("producing"), Finishing("finishing");

    companion object { fun fromServer(raw: String?): FailedStage? = entries.firstOrNull { it.wire == raw } }
}

/** `capabilities.video_recovery`. Lenient; absent or `available: false` is an older server (or the switch is off): the app then shows the old "Try again" only. */
data class VideoRecoveryCaps(val available: Boolean, val maxResumes: Int = 3) {
    companion object {
        fun fromJson(o: JsonObject?): VideoRecoveryCaps? = o?.let { VideoRecoveryCaps(it.bool("available") ?: false, it.int("max_resumes") ?: 3) }
    }
}

/** The answer to `POST .../videos/{id}/resume`. */
sealed interface ResumeResult {
    /** 202: the same video is being made again ([resumesLeft] continues remain, when the server says). */
    data class Resumed(val resumesLeft: Int?) : ResumeResult
    /** 200: a second tap, it already runs. Handled like [Resumed]. */
    data object AlreadyRunning : ResumeResult
    /** 409 `not_resumable` or `resume_limit`: it cannot continue; show the server's words and offer "Start again" instead. */
    data class CannotContinue(val message: String, val friendly: Boolean = false) : ResumeResult
    /** 409 `not_failed`, 404 `not_found` and any other refusal that carries a code: show the words, then read the list again. */
    data class Refused(val code: String, val message: String, val friendly: Boolean = false) : ResumeResult
    /** A bare 403/404/405: API Gateway saying the server has no such route. */
    data object Unsupported : ResumeResult
}

object ResumeRules {
    /** Never a 402: a continue is not charged. 503 (maintenance) and anything unexpected throw [ApiError.Server], as for Try again. */
    fun result(status: Int, body: String): ResumeResult {
        val o = runCatching { parseObject(body) }.getOrNull()
        val fallback = { Txt.s(R.string.err_server) }
        return when (status) {
            202 -> ResumeResult.Resumed(o?.int("resumes_left"))
            200 -> ResumeResult.AlreadyRunning
            401 -> throw ApiError.Unauthorized
            409, 422 -> when (o?.str("code")) {
                "not_resumable", "resume_limit" -> ResumeResult.CannotContinue(RetryRefusal.sentence(o), RetryRefusal.isFinal(o))
                else -> ResumeResult.Refused(o?.str("code") ?: "refused", RetryRefusal.sentence(o), RetryRefusal.isFinal(o))
            }
            403, 404, 405 -> o?.str("code")?.let { ResumeResult.Refused(it, o.str("message") ?: fallback()) } ?: ResumeResult.Unsupported   // no code: API Gateway's own answer for a route the server does not have
            else -> throw ApiError.Server
        }
    }
}

/** What a video card says it is: its name and a few small facts. The same for a failed card and for a card being made. */
data class VideoCardInfo(val title: String, val chips: List<String>) {
    companion object {
        /** Longest start of the person's own request shown as a name when the server sent nothing better. */
        const val PREVIEW_LIMIT = 80

        /** The title (`title_or_preview`, else `title`, else the person's own words kept on the phone), never the words "Untitled video"; only when nothing at all is known "Your video". */
        fun title(item: VideoItem, localBrief: String? = null): String =
            item.titleOrPreview?.trim()?.takeIf { it.isNotEmpty() }
                ?: item.title?.trim()?.takeIf { it.isNotEmpty() }
                ?: localBrief?.trim()?.takeIf { it.isNotEmpty() }?.let { preview(it) }
                ?: Txt.s(R.string.video_card_fallback_title)

        /** The first words of a request on one line, cut at a word and ended with an ellipsis. */
        fun preview(text: String): String {
            val one = text.trim().split(Regex("\\s+")).joinToString(" ")
            if (one.length <= PREVIEW_LIMIT) return one
            val cut = one.take(PREVIEW_LIMIT)
            val head = cut.lastIndexOf(' ').let { if (it > 0) cut.substring(0, it) else cut }
            return "$head…"
        }

        /** "3 min": the real length of a finished video, else what was asked for ([localMinutes]: what the phone remembers asking for, only when the server did not say). */
        fun lengthChip(item: VideoItem, localMinutes: Double?): String? {
            item.durationSeconds?.takeIf { it > 0 }?.let { return Lengths.short(it / 60) }
            (item.requestedMinutes ?: localMinutes)?.takeIf { it > 0 }?.let { return Lengths.short(it) }
            return null
        }

        /** "Landscape 16:9", "Vertical 9:16": the shape asked for (`requested_aspect`), else the one the video has. */
        fun shapeChip(aspect: String?): String? {
            val a = aspect?.takeIf { it.isNotEmpty() } ?: return null
            return when (a) {
                "16:9" -> "${Txt.s(R.string.create_aspect_landscape)} $a"
                "9:16" -> "${Txt.s(R.string.create_aspect_vertical)} $a"
                "1:1" -> "${Txt.s(R.string.create_aspect_square)} $a"
                "4:5" -> "${Txt.s(R.string.create_aspect_portrait)} $a"
                else -> a
            }
        }

        /** Length, shape, and when it was asked for, in that order; a fact the server did not say is left out (never invented). */
        fun make(item: VideoItem, localBrief: String? = null, localMinutes: Double? = null, nowMillis: Long = System.currentTimeMillis()): VideoCardInfo =
            VideoCardInfo(
                title(item, localBrief),
                listOfNotNull(lengthChip(item, localMinutes), shapeChip(item.requestedAspect ?: item.aspect), item.createdAt?.let { RelativeTime.text(it.toEpochMilli(), nowMillis) }),
            )
    }
}

/**
 * The failed card, as words and one decision. Plain words, no jargon (docs/I18N.md): what the video is, what stopped, whether the person was charged, and what the main
 * button does ([Primary.Resume]: continue from where it stopped, free; [Primary.StartAgain]: make it all again, charged like a new video).
 */
data class FailedCardPresentation(
    val info: VideoCardInfo,
    /** "Making the scenes didn't work", or "This video didn't finish" when the server did not say which part. */
    val whatStopped: String,
    /** "You weren't charged." (null when the server says the video was charged, so nothing false is shown). */
    val chargedLine: String?,
    val primary: Primary,
    /** The button's label and the short line under it (string resources; null for [Primary.None], and no second line for the old "Try again"). */
    @StringRes val primaryLabel: Int?,
    @StringRes val primarySub: Int?,
) {
    /** [Edit]: R199 `retry_kind: edit`: Create opens with the person's words (the same request would fail the same way). */
    enum class Primary { Resume, StartAgain, Edit, None }

    val title: String get() = info.title
    val chips: List<String> get() = info.chips
    /** The lines under the title, in order. */
    val lines: List<String> get() = listOfNotNull(whatStopped, chargedLine)
    /** One line for TalkBack: what it is, what stopped, the charge. */
    val spoken: String get() = (listOf(title) + lines).joinToString(". ")

    companion object {
        /** R257: "Edit and send again": Create opens with the request's words, options, photos and videos. */
        private fun edit(info: VideoCardInfo, stopped: String, charged: String?) = FailedCardPresentation(info, stopped, charged, Primary.Edit, R.string.reject_edit_send, R.string.reject_edit_send_sub)

        /**
         * @param recoveryAvailable `capabilities.video_recovery.available`; false shows the old Try again (and never Continue).
         * @param resumeRefused the server answered `not_resumable` or `resume_limit` for this video in this session: Start again, whatever the list says.
         */
        fun make(item: VideoItem, recoveryAvailable: Boolean, resumeRefused: Boolean = false, localBrief: String? = null, localMinutes: Double? = null, nowMillis: Long = System.currentTimeMillis(), retryRefused: Boolean = false): FailedCardPresentation {
            val info = VideoCardInfo.make(item, localBrief, localMinutes, nowMillis)
            // R199: the server's friendly sentence replaces the generic "what stopped" line; the first-video gate has its own sentence (the free video is back)
            val stopped = item.userMessage ?: if (item.gateFailed) Txt.s(R.string.first_gate_failed) else Txt.s(when (item.failedStage) {
                FailedStage.Planning -> R.string.failed_stage_planning
                FailedStage.Producing -> R.string.failed_stage_producing
                FailedStage.Finishing -> R.string.failed_stage_finishing
                null -> R.string.failed_stage_unknown
            })
            // refunded failures say so; an older server that does not say keeps the line the app always showed for a failed video
            val charged = when (item.charged) { false -> Txt.s(R.string.failed_not_charged); null -> Txt.s(R.string.lib_no_credits_used); true -> null }
            // R199: a server that names the retry kind decides what the card offers, and nothing else is: no kind, a refused retry or `can_retry: false` leave only Remove
            item.retryKind?.let { kind ->
                // R257 (no hard stops): a failed card ALWAYS has a way forward. When the server (or a refused retry) says there is nothing to run again, the request itself can still be opened in Create and sent again
                if (retryRefused || item.canRetry == false || kind == RetryKind.None) return edit(info, stopped, charged)
                return when (kind) {
                    RetryKind.TryAgain -> FailedCardPresentation(info, stopped, charged, Primary.StartAgain, R.string.common_try_again, null)
                    RetryKind.Continue -> FailedCardPresentation(info, stopped, charged, Primary.Resume, R.string.failed_resume, R.string.failed_resume_sub)
                    RetryKind.Edit -> FailedCardPresentation(info, stopped, charged, Primary.Edit, R.string.reject_edit_send, R.string.reject_edit_send_sub)
                    RetryKind.None -> edit(info, stopped, charged)
                }
            }
            val canContinue = recoveryAvailable && item.resumable == true && !resumeRefused && (item.resumesLeft ?: 1) > 0
            if (canContinue) return FailedCardPresentation(info, stopped, charged, Primary.Resume, R.string.failed_resume, R.string.failed_resume_sub)
            if (item.canRetry == false || retryRefused) return edit(info, stopped, charged)
            // an older server (or recovery off): the old words; otherwise Start again, with what it does
            return if (recoveryAvailable) FailedCardPresentation(info, stopped, charged, Primary.StartAgain, R.string.failed_start_again, R.string.failed_start_again_sub)
            else FailedCardPresentation(info, stopped, charged, Primary.StartAgain, R.string.common_try_again, null)
        }
    }
}
