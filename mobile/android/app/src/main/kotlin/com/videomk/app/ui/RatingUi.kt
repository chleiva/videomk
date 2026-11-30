package com.videomk.app.ui

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.platform.LocalContext
import com.videomk.app.AppContainer
import com.videomk.app.BuildConfig
import com.videomk.app.DebugHooks
import com.videomk.app.core.RatingContext
import kotlinx.coroutines.delay

/**
 * Asks Google Play for its own in-app review flow while the library is on screen (so never while a video plays, and calmly: a short pause after
 * arriving). The rules are in RatingPrompt (docs/FEEDBACK.md). There is no sheet of ours and no question first: Google decides whether anything
 * is shown (it has its own quota) and never reports what happened.
 */
@Composable
internal fun RatingHost(container: AppContainer, onLibrary: Boolean, creating: Boolean) {
    val prompt = container.ratingPrompt
    val context = LocalContext.current
    val force = BuildConfig.DEBUG && DebugHooks.forceRating(context)
    LaunchedEffect(onLibrary, creating) {
        if (!onLibrary || creating) return@LaunchedEffect
        delay(1500)   // let the person arrive at the library first
        while (force || prompt.eligible) {
            if (prompt.shouldShow(RatingContext(videoPlaying = false, creating = creating, suppressed = container.ratingSuppressed), debugForce = force)) {
                val activity = context.findActivity() ?: break
                prompt.onRequested(); container.launchReview(activity); break
            }
            delay(15_000)   // still inside the first two minutes after launch: look again later
        }
    }
}

internal fun Context.findActivity(): Activity? { var c = this; while (c is ContextWrapper) { if (c is Activity) return c; c = c.baseContext }; return null }
