package com.videomk.app.data

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.ContentResolver
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.Uri
import android.os.Build
import android.provider.OpenableColumns
import androidx.core.app.NotificationCompat
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.Data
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
import com.videomk.app.core.LvDocFetcher
import com.videomk.app.core.LvError
import com.videomk.app.core.LvMoments
import com.videomk.app.core.LvNotifyPlan
import com.videomk.app.core.LvNotifyText
import com.videomk.app.core.LvPosters
import com.videomk.app.core.LvQueueState
import com.videomk.app.core.LvRunResult
import com.videomk.app.core.LvScheduler
import com.videomk.app.core.LvSources
import com.videomk.app.core.LvQueuedVideo
import com.videomk.app.core.RawSource
import com.videomk.app.core.Txt
import com.videomk.app.core.parseObject
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.util.concurrent.TimeUnit

/**
 * R228 slice C, the system's half of the long-video queue (the R205 pattern): one unique, network-constrained work per request, expedited, run in the foreground as a data-sync service while the bytes
 * go up (the R216 rule; Android 15 limits it, and what is not finished carries on from the last part when the app opens). It runs the SAME [com.videomk.app.core.LvQueueRunner] the app uses,
 * so a kill, a reboot or a lost connection only means "continue from the last saved step".
 */
class LvQueueWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val id = inputData.getString(KEY_ID) ?: return Result.failure()
        val app = applicationContext as? VideoMkApp ?: return Result.failure()
        val runner = app.container.lvRunner ?: return Result.success()
        val r0 = runner.get(id) ?: return Result.success()
        val uploading = r0.state == LvQueueState.Uploading
        if (uploading) runCatching { setForeground(foreground(0, 0)) }
        return coroutineScope {
            val bar = if (uploading) launch {
                var last = 0L
                runner.uploads.collect { all ->
                    val u = all[id] ?: return@collect
                    if (System.currentTimeMillis() - last >= 2_000) { last = System.currentTimeMillis(); runCatching { setForeground(foreground(u.percent, 100)) } }
                }
            } else null
            val res = try { runner.run(id, viaWorker = true, force = true) } finally { bar?.cancel() }
            // another run holds the request (the app): look again soon, so a killed app never leaves it standing
            if (res == LvRunResult.Busy) Result.retry() else Result.success()
        }
    }

    override suspend fun getForegroundInfo(): ForegroundInfo = foreground(0, 0)

    private fun foreground(pct: Int, max: Int): ForegroundInfo {
        val nm = applicationContext.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (Build.VERSION.SDK_INT >= 26) nm.createNotificationChannel(NotificationChannel(UPLOAD_CHANNEL, Txt.s(R.string.mvid_channel_uploads), NotificationManager.IMPORTANCE_LOW))
        val open = PendingIntent.getActivity(applicationContext, 0, Intent(applicationContext, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val n: Notification = NotificationCompat.Builder(applicationContext, UPLOAD_CHANNEL).setSmallIcon(R.drawable.ic_play_sparkle)
            .setContentTitle(Txt.s(R.string.app_name)).setContentText(Txt.s(R.string.lv_notify_progress)).setContentIntent(open)
            .setOngoing(true).setOnlyAlertOnce(true).setSilent(true).setCategory(NotificationCompat.CATEGORY_PROGRESS).setProgress(max, pct, max == 0).build()
        return if (Build.VERSION.SDK_INT >= 29) ForegroundInfo(PROGRESS_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC) else ForegroundInfo(PROGRESS_ID, n)
    }

    companion object {
        const val KEY_ID = "id"
        const val TAG = "lv-queue"
        private const val UPLOAD_CHANNEL = "video_uploads"
        private const val PROGRESS_ID = 22_8_01
    }
}

/**
 * Near the p90 of a started job, while the app is closed (Firebase is not set up): one poll, and the local notification when the job ended ([LvNotifyPlan] decides). A running job is looked at again
 * every 5 minutes, up to 12 times. Cancelled by the app when it sees the end first.
 */
class LvNotifyWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val jobId = inputData.getString(KEY_JOB) ?: return Result.failure()
        val attempt = inputData.getInt(KEY_ATTEMPT, 1)
        val app = applicationContext as? VideoMkApp ?: return Result.success()
        val container = app.container
        val api = container.longVideoApi ?: return Result.success()
        var job: com.videomk.app.core.LvJob? = null; var error: LvError? = null
        try { job = api.job(jobId) } catch (e: CancellationException) { throw e } catch (e: Exception) { error = LvError.of(e) }
        val n = container.readyNotifier
        when (val d = LvNotifyPlan.decide(job, error, n.wanted.value, n.permitted(), n.appVisible, attempt)) {
            is LvNotifyPlan.Decision.Retry -> WorkLvScheduler(applicationContext).scheduleNotify(jobId, d.afterMs, attempt + 1, fromWorker = true)
            is LvNotifyPlan.Decision.Post -> {
                val req = container.lvRunner?.requests?.value?.firstOrNull { it.jobId == jobId }
                val title = req?.prompt?.takeIf { it.isNotBlank() } ?: req?.videos?.firstOrNull()?.name ?: Txt.s(R.string.lv_result_title)
                if (d.kind == LvNotifyPlan.Kind.Ready) {
                    val doc = job?.result?.videos?.firstOrNull()?.resultUrl?.let { u -> runCatching { LvDocHttp(container.http).fetch(u) }.getOrNull() }?.let { runCatching { LvMoments.parse(parseObject(it)) }.getOrNull() }
                    LvNotifier(applicationContext).post(jobId, LvNotifyText.readyTitle(), LvNotifyText.readyText(title, doc))
                } else LvNotifier(applicationContext).post(jobId, LvNotifyText.failedTitle(), LvNotifyText.failedText())
            }
            else -> Unit
        }
        return Result.success()
    }

    companion object { const val KEY_JOB = "job"; const val KEY_ATTEMPT = "attempt"; const val TAG = "lv-notify" }
}

/** The local notification of a summary that ended while the app was closed. A tap opens the result. */
class LvNotifier(private val context: Context) {
    fun post(jobId: String, title: String, text: String) {
        runCatching {
            val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            if (Build.VERSION.SDK_INT >= 26) nm.createNotificationChannel(NotificationChannel(CHANNEL, Txt.s(R.string.lv_notify_channel), NotificationManager.IMPORTANCE_DEFAULT))
            val open = PendingIntent.getActivity(
                context, jobId.hashCode(), Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP).putExtra(EXTRA_JOB, jobId),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
            )
            val n = NotificationCompat.Builder(context, CHANNEL).setSmallIcon(R.drawable.ic_play_sparkle).setContentTitle(title).setContentText(text).setContentIntent(open).setAutoCancel(true).build()
            nm.notify(("lv-$jobId").hashCode(), n)
        }
    }

    companion object { const val CHANNEL = "lv_ready"; const val EXTRA_JOB = "lv_job_id" }
}

/** Plans the work: only with a connection (Wi-Fi only for a request that never uses mobile data), one per request, replacing a plan the app made and following a plan the worker made. */
class WorkLvScheduler(private val context: Context) : LvScheduler {
    private fun name(id: String) = "lv-$id"

    override fun schedule(id: String, delayMillis: Long, expedited: Boolean, fromWorker: Boolean, unmetered: Boolean) {
        runCatching {
            val request = OneTimeWorkRequestBuilder<LvQueueWorker>()
                .setInputData(workDataOf(LvQueueWorker.KEY_ID to id))
                .setConstraints(Constraints.Builder().setRequiredNetworkType(if (unmetered) NetworkType.UNMETERED else NetworkType.CONNECTED).build())
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)   // the planned waits are the runner's; this is for a busy request or a crash of the work
                .addTag(LvQueueWorker.TAG)
                .apply { if (expedited) setExpedited(OutOfQuotaPolicy.RUN_AS_NON_EXPEDITED_WORK_REQUEST) else if (delayMillis > 0) setInitialDelay(delayMillis, TimeUnit.MILLISECONDS) }
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(name(id), if (fromWorker) ExistingWorkPolicy.APPEND_OR_REPLACE else ExistingWorkPolicy.REPLACE, request)
        }
    }

    override fun cancel(id: String) { runCatching { WorkManager.getInstance(context).cancelUniqueWork(name(id)) } }

    override fun scheduleNotify(jobId: String, delayMillis: Long) = scheduleNotify(jobId, delayMillis, 1, fromWorker = false)

    fun scheduleNotify(jobId: String, delayMillis: Long, attempt: Int, fromWorker: Boolean) {
        runCatching {
            val data: Data = workDataOf(LvNotifyWorker.KEY_JOB to jobId, LvNotifyWorker.KEY_ATTEMPT to attempt)
            val request = OneTimeWorkRequestBuilder<LvNotifyWorker>().setInputData(data).setInitialDelay(delayMillis, TimeUnit.MILLISECONDS)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()).setBackoffCriteria(BackoffPolicy.LINEAR, 5, TimeUnit.MINUTES).addTag(LvNotifyWorker.TAG).build()
            WorkManager.getInstance(context).enqueueUniqueWork("lv-notify-$jobId", if (fromWorker) ExistingWorkPolicy.APPEND_OR_REPLACE else ExistingWorkPolicy.REPLACE, request)
        }
    }

    override fun cancelNotify(jobId: String) { runCatching { WorkManager.getInstance(context).cancelUniqueWork("lv-notify-$jobId") } }
}

/** Reads a signed result document (small JSON) with OkHttp. No login token goes to storage. */
class LvDocHttp(private val http: OkHttpClient) : LvDocFetcher {
    override suspend fun fetch(url: String): String? = withContext(Dispatchers.IO) {
        try {
            http.newBuilder().callTimeout(30, TimeUnit.SECONDS).build().newCall(Request.Builder().url(url).build()).execute().use { r ->
                if (!r.isSuccessful) null else r.body.source().let { src -> src.request(MAX_DOC + 1); if (src.buffer.size > MAX_DOC) null else src.readUtf8() }
            }
        } catch (e: CancellationException) { throw e } catch (e: Exception) { null }
    }

    private companion object { const val MAX_DOC = 4L * 1024 * 1024 }
}

/** Posters taken on the phone, small JPEGs in the app's own folder: one per queued video, adopted by the job id when the Start was accepted (the list shows them while the file is still ours). */
class LvPosterStore(context: Context) : LvPosters {
    private val dir = File(context.filesDir, "lv_posters").also { it.mkdirs() }

    /** Saves a poster for a queued video; the path is what the request keeps. */
    fun save(videoId: String, bytes: ByteArray): String? = runCatching { File(dir, "q-" + videoId.filter { it.isLetterOrDigit() || it == '-' } + ".jpg").also { it.writeBytes(bytes) }.absolutePath }.getOrNull()

    override fun forJob(jobId: String): String? = File(dir, "j-" + safe(jobId) + ".jpg").takeIf { it.isFile }?.absolutePath

    override fun adopt(path: String?, jobId: String) {
        val src = path?.let { File(it) }?.takeIf { it.isFile } ?: return
        runCatching { src.copyTo(File(dir, "j-" + safe(jobId) + ".jpg"), overwrite = true) }
    }

    /** Posters of jobs older than the list's 90 days, and queue posters nobody holds any more. */
    fun prune(keepQueue: Set<String>) {
        val cutoff = System.currentTimeMillis() - 100L * 24 * 3600 * 1000
        dir.listFiles()?.forEach { f -> if ((f.name.startsWith("j-") && f.lastModified() < cutoff) || (f.name.startsWith("q-") && f.absolutePath !in keepQueue && f.lastModified() < System.currentTimeMillis() - 3600_000)) runCatching { f.delete() } }
    }

    fun clearAll() { dir.listFiles()?.forEach { runCatching { it.delete() } } }

    private fun safe(id: String) = id.filter { it.isLetterOrDigit() || it == '-' || it == '_' }
}

/** The phone's file of a queued video, read again for every part straight from where the person has it (the R216 source). */
class AndroidLvSources(private val resolver: ContentResolver) : LvSources {
    override fun open(video: LvQueuedVideo): RawSource? {
        val uri = runCatching { Uri.parse(video.uri) }.getOrNull() ?: return null
        val len = length(uri) ?: video.sizeBytes ?: return null
        // the file must be readable now: a grant lost with the app's death means the picture is gone
        val ok = try { resolver.openAssetFileDescriptor(uri, "r")?.use { true } ?: false } catch (e: Exception) { false }
        return if (ok) UriRawSource(resolver, uri, len) else null
    }

    private fun length(uri: Uri): Long? {
        try {
            resolver.query(uri, arrayOf(OpenableColumns.SIZE), null, null, null)?.use { c -> if (c.moveToFirst() && !c.isNull(0)) c.getLong(0).takeIf { it > 0 }?.let { return it } }
        } catch (e: Exception) { /* a provider that will not say: the file itself does */ }
        return try { resolver.openAssetFileDescriptor(uri, "r")?.use { it.length }?.takeIf { it > 0 } } catch (e: Exception) { null }
    }
}
