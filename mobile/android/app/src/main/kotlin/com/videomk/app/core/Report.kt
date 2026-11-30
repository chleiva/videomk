package com.videomk.app.core

import com.videomk.app.R
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/*
 * "Report this video" (R269, docs/AI_CONSENT_AND_REPORT_2026-11-30.md; Google Play AI-generated content, Apple 1.2). Posts through the existing feedback route:
 * POST /users/{userId}/feedback {"kind":"content_report","video_id","reason":"harmful|misleading|privacy|other","text"?:<=1000,"app":"android","version","locale","context":"video_menu"} -> 202.
 * A person reads every report within 2 working days.
 */

enum class ReportReason(val wire: String) { Harmful("harmful"), Misleading("misleading"), Privacy("privacy"), Other("other") }

object ReportRules {
    const val MAX = 1000
    fun clean(text: String): String = text.trim()
    /** What the field keeps: a long paste is cut, not refused. */
    fun clamp(text: String): String = if (text.length > MAX) text.take(MAX) else text
}

/** The real one is [ApiClient]; tests use a fake. Never throws: every outcome is a [FeedbackResult]. */
interface ReportApi {
    suspend fun sendReport(videoId: String, reason: ReportReason, text: String): FeedbackResult
}

sealed interface ReportStage {
    data object Editing : ReportStage
    data object Sending : ReportStage
    data object Sent : ReportStage
    data class Failed(val reason: FeedbackResult) : ReportStage
}

/** The sheet's logic: the reason (one, required, never preselected), the optional text, one send at a time, the typed text kept on every failure. */
class ReportFlow(private val api: ReportApi?, val videoId: String) {
    private val _stage = MutableStateFlow<ReportStage>(ReportStage.Editing)
    val stage: StateFlow<ReportStage> = _stage
    var reason: ReportReason? = null
        private set
    var text: String = ""
        private set

    val canSend: Boolean get() = reason != null && _stage.value !is ReportStage.Sending && _stage.value !is ReportStage.Sent

    /** Chips behave like radio buttons: choosing the chosen one again keeps it (a report always has a reason). */
    fun pick(r: ReportReason) { reason = r }
    fun edit(t: String) { text = ReportRules.clamp(t); if (_stage.value is ReportStage.Failed) _stage.value = ReportStage.Editing }

    suspend fun send() {
        val r = reason ?: return
        if (!canSend) return
        _stage.value = ReportStage.Sending
        val result = try { api?.sendReport(videoId, r, ReportRules.clean(text)) ?: FeedbackResult.Failed }
        catch (e: kotlinx.coroutines.CancellationException) { _stage.value = ReportStage.Editing; throw e }
        catch (e: Exception) { FeedbackResult.Failed }
        _stage.value = if (result == FeedbackResult.Sent) ReportStage.Sent else ReportStage.Failed(result)
    }

    companion object {
        /** The words for a failed report (nothing is saved on the phone for a report: the sheet keeps what was typed while it is open). */
        fun errorText(reason: FeedbackResult): String = Txt.s(when (reason) {
            FeedbackResult.Offline -> R.string.report_err_offline
            FeedbackResult.RateLimited -> R.string.report_err_rate_limited
            FeedbackResult.Invalid -> R.string.report_err_invalid
            else -> R.string.report_err_failed
        })
    }
}
