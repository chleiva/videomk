package com.videomk.app.data

import android.app.Activity
import com.google.android.play.core.review.ReviewManagerFactory
import com.google.android.play.core.ktx.launchReview
import com.google.android.play.core.ktx.requestReview
import kotlinx.coroutines.CancellationException

/**
 * The Google Play In-App Review API: the rating happens in a Google sheet on top of the app. It is quota limited by Google and deliberately gives
 * no result (the app cannot tell whether the sheet was shown, or whether the person rated), which is why the prompt never reacts to the outcome.
 * When the flow is unavailable (no Play Store, an error, the quota) nothing happens: we never open the store listing on our own.
 */
object StoreReview {
    suspend fun rate(activity: Activity) {
        try {
            val manager = ReviewManagerFactory.create(activity)
            val info = manager.requestReview()
            manager.launchReview(activity, info)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            // no review flow right now: stay silent
        }
    }
}
