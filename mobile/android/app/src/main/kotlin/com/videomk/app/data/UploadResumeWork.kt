package com.videomk.app.data

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.ForegroundInfo
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.videomk.app.MainActivity
import com.videomk.app.R
import com.videomk.app.VideoMkApp
import com.videomk.app.core.Txt
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import java.util.concurrent.TimeUnit

/**
 * R284: the system's half of "add many videos and photos". The screen's foreground service starts the work at once and keeps it going while the app is in the background; this worker is the safety net
 * for everything the service cannot do: the process was killed (swiped away, low memory, an update), the phone restarted, or Android's time limit for a data sync (6 hours in 24 on Android 15) ended the
 * service. It is one unique, network-constrained work (waits for a connection, Doze and battery saver decide when it may run), planned with a growing wait with a spread, and it runs the SAME queues the
 * screen runs, which are saved as a journal, so it carries on from the last part that arrived; nothing is read or hashed again. It does nothing while the screen's service is driving the queue.
 */
class UploadResumeWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val app = applicationContext as? VideoMkApp ?: return Result.failure()
        val c = app.container
        val raw = c.rawVideos; val photos = c.mediaUploads
        fun busy() = raw?.queue?.hasWork() == true || photos?.queue?.hasWork() == true || photos?.hasIntake() == true
        if (!busy()) return Result.success()
        if (raw?.isRunning == true || photos?.isRunning == true) return Result.retry()   // the screen's service has it: look again later (a no-op while it runs)
        // as a foreground data sync it may run for hours; started from the background Android may refuse, then it is an ordinary background job (about 10 minutes) and the rest waits for the next window
        val foreground = runCatching { setForeground(getForegroundInfo()) }.isSuccess
        val budget = if (foreground) 5 * 3_600_000L else 9 * 60_000L
        coroutineScope {
            launch { raw?.runWorker(budget) }
            launch { photos?.runWorker(budget) }
        }
        return if (busy()) Result.retry() else Result.success()
    }

    /** The same quiet notification as the service (same channel, same id): there is never a second one. */
    override suspend fun getForegroundInfo(): ForegroundInfo {
        val n = notification(applicationContext)
        return if (Build.VERSION.SDK_INT >= 29) ForegroundInfo(NOTIFICATION_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC) else ForegroundInfo(NOTIFICATION_ID, n)
    }

    companion object {
        const val NAME = "upload-resume"
        const val NOTIFICATION_ID = RawUploadService.NOTIFICATION_ID
        private const val CHANNEL = RawUploadService.CHANNEL

        fun notification(context: Context): Notification {
            val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            runCatching { nm.createNotificationChannel(NotificationChannel(CHANNEL, Txt.s(R.string.mvid_channel_uploads), NotificationManager.IMPORTANCE_LOW)) }
            val open = PendingIntent.getActivity(context, 0, Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
            return NotificationCompat.Builder(context, CHANNEL).setSmallIcon(R.drawable.ic_play_sparkle).setContentTitle(Txt.s(R.string.app_name)).setContentText(Txt.s(R.string.mvid_notify_adding_one))
                .setContentIntent(open).setOngoing(true).setOnlyAlertOnce(true).setSilent(true).setCategory(NotificationCompat.CATEGORY_PROGRESS).build()
        }

        /** Plans the work (once; asking again while it is planned changes nothing). Needs a connection; the first try is 30 to 60 s away, so a normal add never meets it. */
        fun ensure(context: Context) {
            runCatching {
                val spread = 30L + (Math.random() * 30).toLong()
                val req = OneTimeWorkRequestBuilder<UploadResumeWorker>()
                    .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                    .setInitialDelay(spread, TimeUnit.SECONDS)
                    .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
                    .addTag(NAME).build()
                WorkManager.getInstance(context.applicationContext).enqueueUniqueWork(NAME, ExistingWorkPolicy.KEEP, req)
            }
        }
    }
}
