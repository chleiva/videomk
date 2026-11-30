package com.videomk.app

import com.videomk.app.core.AiConsentApi
import com.videomk.app.core.AiConsentResult
import com.videomk.app.core.AiConsentStatus
import com.videomk.app.core.FeedbackResult
import com.videomk.app.core.ReportApi
import com.videomk.app.core.ReportReason

/**
 * Debug only (screenshots): the AI data consent and "Report this video" calls with no server. `files/fake_consent` holds "ask" (the account has not agreed yet), "granted" or "fail" (every call fails);
 * `files/fake_report` holds "ok" or "fail". Nothing is sent anywhere.
 */
class FakeConsentApi(private val mode: () -> String) : AiConsentApi {
    private var agreed: Boolean? = null
    private fun status() = AiConsentStatus(required = true, version = 1, consented = agreed ?: (mode() == "granted"), consentedAt = if (agreed ?: (mode() == "granted")) "2026-11-30T09:30:00Z" else null)
    override suspend fun consentStatus(): AiConsentResult = if (mode() == "fail") AiConsentResult.Network else AiConsentResult.Ok(status())
    override suspend fun giveConsent(version: Int, appVersion: String): AiConsentResult {
        kotlinx.coroutines.delay(400)
        if (mode() == "fail") return AiConsentResult.Network
        agreed = true; return AiConsentResult.Ok(status())
    }
    override suspend fun withdrawConsent(): AiConsentResult { kotlinx.coroutines.delay(400); agreed = false; return AiConsentResult.Ok(status()) }
}

class FakeReportApi(private val mode: () -> String) : ReportApi {
    override suspend fun sendReport(videoId: String, reason: ReportReason, text: String): FeedbackResult {
        kotlinx.coroutines.delay(500)
        return if (mode() == "fail") FeedbackResult.Failed else FeedbackResult.Sent
    }
}
