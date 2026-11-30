package com.videomk.app

import android.content.Context
import com.videomk.app.core.ApiBackend
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import com.videomk.app.core.ApiClient
import com.videomk.app.core.AppConfig
import com.videomk.app.core.AuthService
import com.videomk.app.core.Backend
import com.videomk.app.core.PhotoUploader
import com.videomk.app.core.TokenStore
import com.videomk.app.core.defaultHttpClient
import com.videomk.app.data.SecureTokenStore
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.launch

/** Manual dependency injection: one place that builds the app-wide objects. */
class AppContainer(
    val appContext: Context,
    val config: AppConfig? = AppConfig.from(BuildConfig.API_BASE, BuildConfig.AUTH_DOMAIN, BuildConfig.CLIENT_ID, BuildConfig.AUTH_REDIRECT_URI),
    store: TokenStore? = null,
) {
    val http = defaultHttpClient()
    /** "Tell me when it's ready": the switch on the Making screen and the local notification behind it. */
    val readyNotifier by lazy { com.videomk.app.data.ReadyNotifier(appContext) }
    private val signedOutEvents = MutableSharedFlow<Unit>(extraBufferCapacity = 1)
    /** Emits when the server or the token refresh says the session is over. */
    val signedOut: SharedFlow<Unit> get() = signedOutEvents

    // Lazy: opening the Keystore-backed session store takes a moment, so it is first touched from a background thread (see warmUp).
    val auth: AuthService? by lazy { config?.let { AuthService(it, store ?: SecureTokenStore.create(appContext), http) } }
    val backend: Backend? by lazy {
        val a = auth
        DebugHooks.fakeBackend(appContext) ?: if (config != null && a != null) {
            val api = ApiClient(config, a, http, appVersion = BuildConfig.VERSION_NAME)
            ApiBackend(api, PhotoUploader(api, http)) { signedOutEvents.tryEmit(Unit) }
        } else null
    }

    /**
     * R205: the durable Create queue. Every Create is saved here first (words, options, photos as files), then sent by WorkManager (connection required, waits of 15 s up to 30 min,
     * survives a killed app and a reboot) and by the app itself while it is open: the same runner, one run per request at a time.
     */
    val createQueue: com.videomk.app.core.CreateQueueRunner by lazy {
        com.videomk.app.core.CreateQueueRunner(
            store = com.videomk.app.core.FileCreateQueueStore(java.io.File(appContext.filesDir, "create_queue")),
            backend = { backend }, owner = { auth?.userId },
            scheduler = com.videomk.app.data.WorkQueueScheduler(appContext),
            notifier = com.videomk.app.data.SendNotifier(appContext, readyNotifier),
        )
    }
    /** A connection is back: a paused request goes on at once. */
    val networkBack: kotlinx.coroutines.flow.Flow<Unit> by lazy { com.videomk.app.data.networkBackFlow(appContext) }

    /** My media. Null when the app has no server address. The debug build can swap in fake data for screenshots (see DebugHooks). */
    val mediaApi: com.videomk.app.core.MediaApi? by lazy {
        val a = auth
        if (config != null && a != null) DebugHooks.fakeMedia(appContext) ?: com.videomk.app.core.ApiMediaApi(ApiClient(config, a, http, appVersion = BuildConfig.VERSION_NAME)) else null
    }
    private val appScope = kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.SupervisorJob() + kotlinx.coroutines.Dispatchers.Default)
    /** "Deleted · Undo": one bar for videos, photos and collections (docs/DESIGN_BAR_2026.md rule 8). In the app scope, so a removal is still sent when its screen is gone. */
    val undo = com.videomk.app.core.UndoCenter(appScope)
    val mediaUploads: com.videomk.app.data.MediaUploadController? by lazy { mediaApi?.let { com.videomk.app.data.MediaUploadController(appContext, it, http, appScope, DebugHooks.fakePoster(appContext)) } }

    /** Videos added to My media as they are (docs/MEDIA_VIDEOS_RAW_2026-11-29.md): the bulk queue, saved to disk, kept alive by a foreground service. */
    val rawVideos: com.videomk.app.data.RawVideoController? by lazy { mediaApi?.let { com.videomk.app.data.RawVideoController(appContext, it, http, appScope) } }

    /** The capabilities and the request check. The debug build can swap in fake ones (see DebugHooks). */
    val intake: com.videomk.app.core.IntakeApi? by lazy {
        val a = auth
        if (config != null && a != null) DebugHooks.fakeIntake(appContext) ?: com.videomk.app.core.ApiIntake(ApiClient(config, a, http, appVersion = BuildConfig.VERSION_NAME), com.videomk.app.data.CapsPrefsStore(appContext)) { a.email } else null
    }
    /** Presentations (PowerPoint and PDF): the three calls and the streaming upload. The debug build can swap in fakes (see DebugHooks). */
    val deckApi: com.videomk.app.core.DeckApi? by lazy {
        val a = auth
        if (config != null && a != null) DebugHooks.fakeDeck(appContext) ?: com.videomk.app.core.ApiDeckApi(ApiClient(config, a, http, appVersion = BuildConfig.VERSION_NAME)) else null
    }
    /** The person's own video clips live in their own API (`capabilities.video_upload.api_url`): same token, another base. Null without a server address or a usable URL. */
    fun clipApi(url: String?): com.videomk.app.core.ClipApi? {
        val a = auth
        val base = url?.let { it.toHttpUrlOrNull() } ?: return null
        return if (config != null && a != null) com.videomk.app.core.ApiClipApi(ApiClient(config, a, http, appVersion = BuildConfig.VERSION_NAME), base) else null
    }
    /**
     * R228: the long-video API (stack `videomk-<stage>-lv`; BuildConfig.LV_API_BASE, empty where that stack is not deployed). Same token as the main API. Null without a server address or a usable
     * URL: a video attached in Create then goes the way it always went. The debug build can swap in a fake (see DebugHooks).
     */
    val longVideoApi: com.videomk.app.core.LongVideoApi? by lazy {
        val a = auth
        val base = BuildConfig.LV_API_BASE.takeIf { it.isNotBlank() }?.toHttpUrlOrNull()
        if (config != null && a != null && base != null) com.videomk.app.core.HttpLongVideoApi(base, a, http, appVersion = BuildConfig.VERSION_NAME) else null
    }
    /** R228: the long-video requests saved on the phone (the durable queue entry type `LongVideoRequest`; slice C adds the runner). */
    val longVideoStore: com.videomk.app.core.LvRequestStore by lazy { com.videomk.app.core.FileLvRequestStore(java.io.File(appContext.filesDir, "lv_queue")) }
    val longVideoPrefs: com.videomk.app.data.LongVideoPrefs by lazy { com.videomk.app.data.LongVideoPrefs(appContext) }
    /** R228 slice C: the posters taken on the phone, the system's work for the long-video queue, and the measured upload speed (the same average the library keeps). */
    val lvPosters: com.videomk.app.data.LvPosterStore by lazy { com.videomk.app.data.LvPosterStore(appContext) }
    val lvScheduler: com.videomk.app.data.WorkLvScheduler by lazy { com.videomk.app.data.WorkLvScheduler(appContext) }
    private val lvSpeed: com.videomk.app.core.SpeedStore by lazy { com.videomk.app.data.PrefsSpeedStore(appContext) }
    /** The measured upload speed in bytes per second, when this phone has one (the size sheet and the Uploading line say a time only then). */
    fun uploadSpeed(): Double? = lvSpeed.load()
    /** Mobile data (or a metered hotspot) right now; unknown counts as not metered. */
    fun isMetered(): Boolean = runCatching { (appContext.getSystemService(Context.CONNECTIVITY_SERVICE) as? android.net.ConnectivityManager)?.isActiveNetworkMetered == true }.getOrDefault(false)
    /**
     * R228 slice C: the runner of the durable long-video requests (upload -> exact price -> Start), the same one the system's work runs. Null where the long-video API is not configured: the whole flow
     * stays behind `capabilities.long_video.available` AND this address, and the old clip path stays the fallback.
     */
    val lvRunner: com.videomk.app.core.LvQueueRunner? by lazy {
        if (longVideoApi == null) null else com.videomk.app.core.LvQueueRunner(
            store = longVideoStore, api = { longVideoApi },
            uploader = com.videomk.app.core.LvUploader({ longVideoApi }, com.videomk.app.data.OkRawUploader(http), com.videomk.app.data.AndroidLvSources(appContext.contentResolver), lvSpeed, metered = { isMetered() }),
            scheduler = lvScheduler, metered = { isMetered() }, owner = { auth?.email },
            onStarted = { r, job -> lvPosters.adopt(r.videos.firstOrNull()?.poster, job.id); lvScheduler.scheduleNotify(job.id, com.videomk.app.core.LvNotifyPlan.firstDelayMs(job)) },
        ).also { it.load() }
    }
    /** The one object behind the long-video screens: banner, progress, result, list, failures. */
    val lvHub: com.videomk.app.core.LvHub? by lazy {
        lvRunner?.let { r ->
            com.videomk.app.core.LvHub(
                appScope, { longVideoApi }, r, docs = com.videomk.app.data.LvDocHttp(http), posters = lvPosters, scheduler = lvScheduler, speed = { lvSpeed.load() },
                kick = { id -> lvScheduler.schedule(id, 0, expedited = true, fromWorker = true, unmetered = r.get(id)?.wifiOnly == true) },
            )
        }
    }
    /** A tap on the "Your summary is ready" notification: the job id the app should open (cleared once it navigated). */
    val lvOpenRequest = kotlinx.coroutines.flow.MutableStateFlow<String?>(null)
    val clipUploader: com.videomk.app.core.ClipUploader by lazy { com.videomk.app.core.HttpClipUploader(http) }
    val deckUploader: com.videomk.app.core.DeckUploader? by lazy { DebugHooks.fakeDeckUploader(appContext) ?: com.videomk.app.core.HttpDeckUploader(http) }
    /** The paid "Better dictation" call (the API client itself). Null when the app has no server address or runs on fake data: the mic is then the phone's own. */
    val dictationApi: com.videomk.app.core.DictationService? by lazy {
        val a = auth
        if (config != null && a != null && DebugHooks.fakeBackend(appContext) == null) ApiClient(config, a, http, appVersion = BuildConfig.VERSION_NAME) else null
    }
    val createPrefs: com.videomk.app.data.CreatePrefsStore by lazy { com.videomk.app.data.CreatePrefsStore(appContext) }
    /** R196: which video is the first, its reveal and its second video. */
    val firstRun: com.videomk.app.core.FirstRunStore by lazy { com.videomk.app.data.FirstRunPrefs(appContext) }

    val organize: com.videomk.app.data.OrganizeController? by lazy { mediaApi?.let { com.videomk.app.data.OrganizeController(appContext, it, appScope) } }

    /** The account deletion calls (the API client itself). Null when the app has no server address. */
    val accountApi: com.videomk.app.core.AccountApi? by lazy {
        val a = auth
        if (config != null && a != null) ApiClient(config, a, http, appVersion = BuildConfig.VERSION_NAME) else null
    }

    /** Everything this device keeps for the person: used once the server accepted an account deletion. Never throws; a failing step does not stop the others. */
    suspend fun wipeLocalData() = com.videomk.app.data.LocalDataWiper.wipe(
        appContext,
        stopWork = { mediaUploads?.cancel(); rawVideos?.clearAll(); organize?.cancelJob(); createQueue.cancelAll(); lvRunner?.clearAll(); lvPosters.clearAll() },
        deckCache = java.io.File(appContext.cacheDir, "deck"),
        clearTokens = { auth?.signOut() },
    )

    /** Feedback (docs/FEEDBACK.md). Null when the app has no server address. */
    val feedbackApi: com.videomk.app.core.FeedbackApi? by lazy { accountApi as? com.videomk.app.core.FeedbackApi }
    /** What the person typed in the feedback sheet, kept until it was sent. */
    val feedbackDraft = com.videomk.app.core.FeedbackDraft()

    /** The rating prompt (docs/FEEDBACK.md, "Rating prompt (Android)"): counters on this device. */
    val launchedAt: Long = System.currentTimeMillis()
    val ratingPrompt: com.videomk.app.core.RatingPrompt by lazy { com.videomk.app.core.RatingPrompt(com.videomk.app.data.RatingStore(appContext), { System.currentTimeMillis() }, launchedAt) }
    /** Never in instrumented or fake-data (screenshot) runs. The debug build can force it (see DebugHooks.forceRating). */
    val ratingSuppressed: Boolean by lazy { isInstrumented() || DebugHooks.fakeBackend(appContext) != null }
    private fun isInstrumented(): Boolean = runCatching { Class.forName("androidx.test.platform.app.InstrumentationRegistry"); true }.getOrDefault(false)

    /** Opens the Play review flow (or the store listing); runs in the app scope because the sheet that asked closes at once. */
    fun launchReview(activity: android.app.Activity) {
        appScope.launch(kotlinx.coroutines.Dispatchers.Main) { com.videomk.app.data.StoreReview.rate(activity, BuildConfig.APPLICATION_ID) }
    }

    fun warmUp() { Thread { runCatching { auth } }.start() }
}
