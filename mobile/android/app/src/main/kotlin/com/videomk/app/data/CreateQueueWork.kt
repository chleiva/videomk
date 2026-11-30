package com.videomk.app.data

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.ConnectivityManager
import android.net.Network
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.ForegroundInfo
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.OutOfQuotaPolicy
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import com.videomk.app.MainActivity
import com.videomk.app.R
import com.videomk.app.VideoMkApp
import com.videomk.app.core.QueueNotifier
import com.videomk.app.core.QueueScheduler
import com.videomk.app.core.QueuedCreate
import com.videomk.app.core.RunResult
import com.videomk.app.core.Txt
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.launch
import java.util.concurrent.TimeUnit

/**
 * R205: the system's half of the durable Create queue. One unique, network-constrained work per request; it runs the same [com.videomk.app.core.CreateQueueRunner] the app runs,
 * so the app being killed, the phone restarting or the connection coming and going only means "continue from the last saved step". WorkManager keeps the plan in its own
 * database (it survives reboots); the waits between tries are the runner's ([com.videomk.app.core.QueueBackoff], 15 s up to 30 min), planned as the work's initial delay.
 */
class CreateQueueWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val id = inputData.getString(KEY_ID) ?: return Result.failure()
        val app = applicationContext as? VideoMkApp ?: return Result.failure()
        // R253 (C3b): a request that waits for a phone video that goes up whole: this work keeps that upload going (in the foreground, as a data sync) for a while, then the runner looks again
        if (app.container.createQueue.job(id)?.waits?.any { it.kind == com.videomk.app.core.MediaWait.Kind.Whole } == true) {
            runCatching { setForeground(getForegroundInfo()) }
            app.container.wholeVideos?.runWorker(8 * 60_000L)
        }
        // the runner has saved the outcome and planned the next try itself (Retry): this work is done either way
        return when (app.container.createQueue.run(id, viaWorker = true)) {
            is RunResult.Retry, is RunResult.Accepted, is RunResult.Terminal, RunResult.SignedOut, RunResult.Gone -> Result.success()
        }
    }

    /** Needed to run expedited before Android 12 (and shown by Android when it keeps the work in the foreground): one quiet line. */
    override suspend fun getForegroundInfo(): ForegroundInfo {
        val nm = applicationContext.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (Build.VERSION.SDK_INT >= 26) nm.createNotificationChannel(NotificationChannel(PROGRESS_CHANNEL, Txt.s(R.string.queue_progress_channel), NotificationManager.IMPORTANCE_LOW))
        val n: Notification = NotificationCompat.Builder(applicationContext, PROGRESS_CHANNEL).setSmallIcon(R.drawable.ic_play_sparkle)
            .setContentTitle(Txt.s(R.string.queue_progress_title)).setOngoing(true).setOnlyAlertOnce(true).setSilent(true).build()
        return if (Build.VERSION.SDK_INT >= 29) ForegroundInfo(PROGRESS_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC) else ForegroundInfo(PROGRESS_ID, n)
    }

    companion object {
        const val KEY_ID = "id"
        const val TAG = "create-queue"
        private const val PROGRESS_CHANNEL = "create_send_progress"
        private const val PROGRESS_ID = 20_5_01
    }
}

/** Plans the work: only with a connection, one per request, replacing a plan the app made and following a plan the worker made. */
class WorkQueueScheduler(private val context: Context) : QueueScheduler {
    private fun name(id: String) = "create-$id"

    override fun schedule(id: String, delayMillis: Long, expedited: Boolean, fromWorker: Boolean) {
        runCatching {
            val request = OneTimeWorkRequestBuilder<CreateQueueWorker>()
                .setInputData(workDataOf(CreateQueueWorker.KEY_ID to id))
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)   // only for an unexpected crash of the work itself; the planned waits are the runner's
                .addTag(CreateQueueWorker.TAG)
                .apply { if (expedited) setExpedited(OutOfQuotaPolicy.RUN_AS_NON_EXPEDITED_WORK_REQUEST) else if (delayMillis > 0) setInitialDelay(delayMillis, TimeUnit.MILLISECONDS) }
                .build()
            // from inside the running work, the next plan is APPENDED (REPLACE would cancel the work that is making it)
            WorkManager.getInstance(context).enqueueUniqueWork(name(id), if (fromWorker) ExistingWorkPolicy.APPEND_OR_REPLACE else ExistingWorkPolicy.REPLACE, request)
        }
    }

    override fun cancel(id: String) { runCatching { WorkManager.getInstance(context).cancelUniqueWork(name(id)) } }
}

/** A connection (any) became available: the queue should not wait for its planned time. */
fun networkBackFlow(context: Context): Flow<Unit> = callbackFlow {
    val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager
    val callback = object : ConnectivityManager.NetworkCallback() { override fun onAvailable(network: Network) { trySend(Unit) } }
    val ok = runCatching { cm?.registerDefaultNetworkCallback(callback) }.isSuccess
    awaitClose { if (ok) runCatching { cm?.unregisterNetworkCallback(callback) } }
}

/**
 * Until push exists: a local notification when a send that went on in the background ended, either way. Nothing while the app is on screen (the card says it), nothing when the
 * person turned notifications off for the app.
 */
class SendNotifier(private val context: Context, private val ready: ReadyNotifier) : QueueNotifier {
    override fun sent(job: QueuedCreate) = post(job, R.string.notify_send_done_title, R.string.notify_send_done_text)
    override fun couldNotSend(job: QueuedCreate) = post(job, R.string.notify_send_failed_title, R.string.notify_send_failed_text)

    /** R253 (spec 3.6): 30 minutes waiting for Wi-Fi: one notification, with the one action "Use mobile data". Nothing while the app is on screen (the card says it). */
    override fun waitingWifi(job: QueuedCreate, bytesLeft: Long) {
        if (ready.appVisible || !ready.permitted()) return
        runCatching {
            val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            if (Build.VERSION.SDK_INT >= 26) nm.createNotificationChannel(NotificationChannel(WIFI_CHANNEL, Txt.s(R.string.cx_notify_wifi_channel), NotificationManager.IMPORTANCE_DEFAULT))
            val open = PendingIntent.getActivity(context, 0, Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
            val mobile = PendingIntent.getBroadcast(context, 1, Intent(context, UseMobileDataReceiver::class.java).setPackage(context.packageName), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
            val text = if (bytesLeft > 0) Txt.s(R.string.cx_notify_wifi_text, com.videomk.app.core.RawUploadAdvice.sizeText(bytesLeft)) else Txt.s(R.string.cx_notify_wifi_text_plain)
            val n = NotificationCompat.Builder(context, WIFI_CHANNEL).setSmallIcon(R.drawable.ic_play_sparkle)
                .setContentTitle(Txt.s(R.string.cx_notify_wifi_title)).setContentText(text).setContentIntent(open).setAutoCancel(true)
                .addAction(0, Txt.s(R.string.cx_up_mobile), mobile).build()
            nm.notify(("wifi-" + job.id).hashCode(), n)
        }
    }

    private fun post(job: QueuedCreate, title: Int, text: Int) {
        if (ready.appVisible || !ready.permitted()) return
        runCatching {
            val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            if (Build.VERSION.SDK_INT >= 26) nm.createNotificationChannel(NotificationChannel(CHANNEL, Txt.s(R.string.queue_status_channel), NotificationManager.IMPORTANCE_DEFAULT))
            val open = PendingIntent.getActivity(context, 0, Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
            val n = NotificationCompat.Builder(context, CHANNEL).setSmallIcon(R.drawable.ic_play_sparkle)
                .setContentTitle(Txt.s(title)).setContentText(Txt.s(text)).setContentIntent(open).setAutoCancel(true).build()
            nm.notify(("send-" + job.id).hashCode(), n)
        }
    }

    private companion object { const val CHANNEL = "send_status"; const val WIFI_CHANNEL = "send_wifi" }
}

/** The action "Use mobile data" of the 30-minute notification: what waits for Wi-Fi goes now, and the saved requests carry on. */
class UseMobileDataReceiver : android.content.BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        val app = context.applicationContext as? VideoMkApp ?: return
        val pending = goAsync()
        kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.Dispatchers.IO).launch {
            try { app.container.useMobileData(); app.container.createQueue.resumeAll(ignoreWait = true) } finally { pending.finish() }
        }
    }
}
