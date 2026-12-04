package com.videomk.app

import android.content.Intent
import com.videomk.app.core.AuthService

/** Release twin of the debug hooks: does nothing, so no test entry point exists in a release build. */
object DebugHooks {
    @Suppress("UNUSED_PARAMETER") fun count(name: String) {}
    @Suppress("UNUSED_PARAMETER") fun note(what: String, text: String) {}
    val enabled = false
    /** Debug builds freeze the credit card for screenshots; never in a release build. */
    const val holdCountdown = false
    @Suppress("UNUSED_PARAMETER") fun hold(context: android.content.Context, intent: Intent?) {}
    @Suppress("UNUSED_PARAMETER") fun open(intent: Intent?): String? = null
    val lastOpen: String? = null
    @Suppress("UNUSED_PARAMETER") fun link(intent: Intent?): String? = null
    @Suppress("UNUSED_PARAMETER") fun seed(intent: Intent?, auth: AuthService) {}
    @Suppress("UNUSED_PARAMETER") fun defaultMinutes(intent: Intent?): Double? = null
    @Suppress("UNUSED_PARAMETER") fun photoFiles(intent: Intent?): List<String> = emptyList()

    @Suppress("UNUSED_PARAMETER") fun fakeNet(context: android.content.Context): com.videomk.app.core.UploadNet? = null
    @Suppress("UNUSED_PARAMETER") fun fakeMedia(context: android.content.Context): com.videomk.app.core.MediaApi? = null
    @Suppress("UNUSED_PARAMETER") fun balanceOverride(context: android.content.Context): Int? = null
    @Suppress("UNUSED_PARAMETER") fun mediaFiles(intent: Intent?): List<String> = emptyList()
    @Suppress("UNUSED_PARAMETER") fun fakePoster(context: android.content.Context): com.videomk.app.core.SlotPoster? = null
    @Suppress("UNUSED_PARAMETER") fun rawVideosUploader(context: android.content.Context): com.videomk.app.core.RawUploader? = null
    @Suppress("UNUSED_PARAMETER") fun fakeRawUploader(context: android.content.Context): com.videomk.app.core.RawUploader? = null
    @Suppress("UNUSED_PARAMETER") fun prompt(intent: Intent?): String? = null
    @Suppress("UNUSED_PARAMETER") fun fakeIntake(context: android.content.Context): com.videomk.app.core.IntakeApi? = null
    @Suppress("UNUSED_PARAMETER") fun forceRating(context: android.content.Context): Boolean = false
    @Suppress("UNUSED_PARAMETER") fun fakeBackend(context: android.content.Context): com.videomk.app.core.Backend? = null
    @Suppress("UNUSED_PARAMETER") fun fakeDeck(context: android.content.Context): com.videomk.app.core.DeckApi? = null
    @Suppress("UNUSED_PARAMETER") fun fakeDeckUploader(context: android.content.Context): com.videomk.app.core.DeckUploader? = null
    @Suppress("UNUSED_PARAMETER") fun deckOpenDelayMillis(context: android.content.Context): Long = 0L
    @Suppress("UNUSED_PARAMETER") fun deckFile(intent: Intent?): String? = null
    @Suppress("UNUSED_PARAMETER") fun manyVideos(context: android.content.Context): Int = 0
    @Suppress("UNUSED_PARAMETER") fun emptyHome(context: android.content.Context): Boolean = false
    @Suppress("UNUSED_PARAMETER") fun social(context: android.content.Context): com.videomk.app.core.SocialSwitches? = null
    @Suppress("UNUSED_PARAMETER") fun fakeConsent(context: android.content.Context): com.videomk.app.core.AiConsentApi? = null
    @Suppress("UNUSED_PARAMETER") fun fakeReport(context: android.content.Context): com.videomk.app.core.ReportApi? = null
    @Suppress("UNUSED_PARAMETER") fun fixture(intent: Intent?): (@androidx.compose.runtime.Composable () -> Unit)? = null
}
