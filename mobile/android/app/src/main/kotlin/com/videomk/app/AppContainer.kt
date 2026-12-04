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
    val config: AppConfig? = AppConfig.from(BuildConfig.API_BASE, BuildConfig.AUTH_DOMAIN, BuildConfig.CLIENT_ID, BuildConfig.AUTH_REDIRECT_URI, BuildConfig.SHARE_API_BASE),
    store: TokenStore? = null,
    private val billingOverride: com.videomk.app.core.BillingGateway? = null,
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

    /** The 4 Dec 2026 features (brand kit, web address, Make another, Make shorts): core/FeatureApi.kt. Null without a server address. */
    val features: com.videomk.app.core.FeatureApi? by lazy {
        val a = auth
        if (config != null && a != null) com.videomk.app.core.ApiFeatures(ApiClient(config, a, http, appVersion = BuildConfig.VERSION_NAME)) else null
    }

    /**
     * R205: the durable Create queue. Every Create is saved here first (words, options, photos as files), then sent by WorkManager (connection required, waits of 15 s up to 30 min,
     * survives a killed app and a reboot) and by the app itself while it is open: the same runner, one run per request at a time.
     */
    /**
     * R249 (spec 3.6): the ONE network rule for every upload of the draft and of saved requests: waits for Wi-Fi when a lot is left to send on mobile data, waits for a connection when there is none,
     * and wakes by itself when the connection changes. The Settings row "Uploads on mobile data" is read here.
     */
    val uploadGate: com.videomk.app.core.UploadGate by lazy {
        val settings = com.videomk.app.data.PhotoSettings(appContext)
        com.videomk.app.core.UploadGate(net = { DebugHooks.fakeNet(appContext) ?: com.videomk.app.core.UploadNet(isOnline(), isMetered()) }, policy = { if (settings.uploadsAlways) com.videomk.app.core.MobilePolicy.Always else com.videomk.app.core.MobilePolicy.WaitForWifi })
            .also { g -> com.videomk.app.data.NetworkMonitor.start(appContext) { g.bump() } }
    }

    /**
     * R253 (C3b): the clips cut on the phone (a short phone video) live here, not in the composer: a Create can be tapped while they are still being cut, uploaded or prepared and they carry on
     * (the request waits on the device for them). The folder of the cuts is cleaned once per process: what a killed process left.
     */
    val clipper: com.videomk.app.core.ClipController by lazy {
        val root = java.io.File(appContext.cacheDir, "clips")
        com.videomk.app.core.ClipController.cleanLeftovers(root)
        com.videomk.app.core.ClipController(kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.SupervisorJob() + kotlinx.coroutines.Dispatchers.Main.immediate), root, com.videomk.app.data.AndroidClipMedia(appContext)).also { it.network = uploadGate }
    }

    /** R253 (C3b): what the saved Create requests ask about their phone videos: the clip pipeline and the whole-video queue. */
    val mediaSource: com.videomk.app.core.MediaSource by lazy {
        val whole = wholeVideos?.queue?.items?.let { f -> kotlinx.coroutines.flow.flow<Unit> { f.collect { emit(Unit) } } } ?: kotlinx.coroutines.flow.emptyFlow()
        com.videomk.app.core.AppMediaSource(clipper, { wholeVideos?.queue }, { wholeVideos?.start() }, { wholeVideos?.useMobileData() }, kotlinx.coroutines.flow.merge(clipper.changes, whole))
    }

    val createQueue: com.videomk.app.core.CreateQueueRunner by lazy {
        com.videomk.app.core.CreateQueueRunner(
            gate = uploadGate, media = mediaSource,
            store = com.videomk.app.core.FileCreateQueueStore(java.io.File(appContext.filesDir, "create_queue")),
            backend = { backend }, owner = { auth?.userId },
            scheduler = com.videomk.app.data.WorkQueueScheduler(appContext),
            notifier = com.videomk.app.data.SendNotifier(appContext, readyNotifier),
        ).also { q -> q.repricer = { job -> com.videomk.app.core.Repricing.run(intake, job) } }   // R340: a 409 `price_changed` of a request nobody watches is reviewed again silently
    }
    /** R253 (C4): the server's time estimate of each video being made. */
    val etaStore: com.videomk.app.core.EtaStore by lazy { com.videomk.app.data.EtaPrefs(appContext) }

    /** "Use mobile data" (spec 3.6): what waits for Wi-Fi goes now, the draft's photos and clips, the saved requests and the whole phone videos alike. Nothing is remembered. */
    fun useMobileData() { uploadGate.useMobileData(); wholeVideos?.useMobileData() }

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
    val mediaUploads: com.videomk.app.data.MediaUploadController? by lazy { mediaApi?.let { com.videomk.app.data.MediaUploadController(appContext, it, http, appScope, DebugHooks.fakePoster(appContext)).also { c -> c.consent = aiConsent } } }

    /** Videos added to My media as they are (docs/MEDIA_VIDEOS_RAW_2026-11-29.md): the bulk queue, saved to disk, kept alive by a foreground service. */
    val rawVideos: com.videomk.app.data.RawVideoController? by lazy { mediaApi?.let { com.videomk.app.data.RawVideoController(appContext, it, http, appScope, uploader = DebugHooks.rawVideosUploader(appContext)).also { c -> c.consent = aiConsent } } }

    /**
     * R253: phone videos longer than the light threshold go up WHOLE as transient My media uploads (`transient: true`: not shown in My media), starting when they are attached, in the app scope,
     * so a Create can be tapped while they go up. Same machinery as [rawVideos] (resumable multipart, foreground service), its own saved queue.
     */
    val wholeVideos: com.videomk.app.data.RawVideoController? by lazy { mediaApi?.let { com.videomk.app.data.RawVideoController(appContext, it, http, appScope, uploader = DebugHooks.fakeRawUploader(appContext), name = "whole-videos", transient = true, gate = uploadGate) } }

    /**
     * R280: Google Play billing: the real gateway ([com.videomk.app.core.PlayBillingGateway], Play Billing Library 9.1.0). Built only when the plans controller is first asked for, which happens only when the
     * server says `purchases.google` is true: with it off (the bundled default) nothing here is created and the app makes no billing connection. [billingOverride] lets a test bind a fake.
     */
    val billingGateway: com.videomk.app.core.BillingGateway by lazy { billingOverride ?: com.videomk.app.core.createPlayBillingGateway(appContext, foregroundActivity) }
    /** The Activity in front, held weakly (the Play sheet needs one). Registered at start, because the gateway is built after the first Activity is already on screen; it holds no billing object. */
    val foregroundActivity = com.videomk.app.core.ForegroundActivity(appContext.applicationContext as android.app.Application)
    private var plansCtl: Triple<String, com.videomk.app.core.PlansController, kotlinx.coroutines.Job>? = null
    /** One controller per pay address (the address comes from the capabilities), living as long as the process so a purchase in flight survives closing the sheet. */
    fun plansController(apiBase: String, onPlanChanged: suspend () -> Unit): com.videomk.app.core.PlansController? {
        val a = auth ?: return null; val cfg = config ?: return null
        val key = apiBase + "|" + a.userId   // another account signing in on this phone gets its own controller (and its own obfuscated account id)
        plansCtl?.takeIf { it.first == key }?.let { return it.second }
        val base = apiBase.toHttpUrlOrNull() ?: return null
        val api = ApiClient(cfg, a, http, appVersion = BuildConfig.VERSION_NAME)
        plansCtl?.third?.cancel()   // the previous account's controller stops listening to Play
        val ctl = com.videomk.app.core.PlansController(billingGateway, com.videomk.app.core.ApiPayApi(api, base), com.videomk.app.data.PendingTokensPrefs(appContext), marker = com.videomk.app.data.PendingMarkerPrefs(appContext, a.userId.orEmpty()), onPlanChanged = onPlanChanged)
        plansCtl = Triple(key, ctl, ctl.listen(appScope))
        return ctl
    }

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
    /** The measured upload speed in bytes per second, when this phone has one (the Uploading line says a time only then). */
    private val speedStore: com.videomk.app.core.SpeedStore by lazy { com.videomk.app.data.PrefsSpeedStore(appContext) }
    fun uploadSpeed(): Double? = speedStore.load()
    /** There is a network that reaches the internet right now (the attach menu greys "From VideoMK library" without one). Unknown counts as online. */
    fun isOnline(): Boolean = runCatching {
        val cm = appContext.getSystemService(Context.CONNECTIVITY_SERVICE) as? android.net.ConnectivityManager ?: return@runCatching true
        cm.getNetworkCapabilities(cm.activeNetwork)?.hasCapability(android.net.NetworkCapabilities.NET_CAPABILITY_INTERNET) == true
    }.getOrDefault(true)
    /** Mobile data (or a metered hotspot) right now; unknown counts as not metered. */
    fun isMetered(): Boolean = runCatching { (appContext.getSystemService(Context.CONNECTIVITY_SERVICE) as? android.net.ConnectivityManager)?.isActiveNetworkMetered == true }.getOrDefault(false)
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
        stopWork = { mediaUploads?.cancel(); rawVideos?.clearAll(); wholeVideos?.clearAll(); organize?.cancelJob(); createQueue.cancelAll() },
        deckCache = java.io.File(appContext.cacheDir, "deck"),
        clearTokens = { auth?.signOut() },
    )

    /**
     * R269: the AI data consent (docs/AI_CONSENT_AND_REPORT_2026-11-30.md). Every entry point that would send the person's content to an AI provider asks it first (Create, Better dictation, adding
     * photos or videos). Without a server (previews, fake-data runs) nothing is sent, so nothing is asked.
     */
    val aiConsent: com.videomk.app.core.AiConsentController by lazy {
        com.videomk.app.core.AiConsentController(
            api = { DebugHooks.fakeConsent(appContext) ?: if (DebugHooks.fakeBackend(appContext) != null) null else accountApi as? com.videomk.app.core.AiConsentApi },
            appVersion = BuildConfig.VERSION_NAME, user = { auth?.userId }, local = com.videomk.app.data.AiConsentPrefs(appContext),
        )
    }
    /**
     * R351 (docs/R351_CODE_NOTES.md): photo and video time and place (OFF until the person says yes), news and offers by email (OFF until chosen) and the Terms/age line at sign-in (proof only).
     * Without a server (previews, fake-data runs) nothing is sent to anyone, so nothing is asked.
     */
    val consents: com.videomk.app.core.ConsentsController by lazy {
        com.videomk.app.core.ConsentsController(
            api = { if (DebugHooks.fakeBackend(appContext) != null) null else accountApi as? com.videomk.app.core.ConsentsApi },
            appVersion = BuildConfig.VERSION_NAME, user = { auth?.userId }, local = com.videomk.app.data.ConsentsPrefs(appContext),
        )
    }
    /** "Report this video": the feedback route with kind `content_report`. Null when the app has no server address. */
    val reportApi: com.videomk.app.core.ReportApi? by lazy { DebugHooks.fakeReport(appContext) ?: accountApi as? com.videomk.app.core.ReportApi }

    /** R406: "A word or name is wrong" (docs/FIX_A_WORD_R406.md): the editor call with the typed op `fix_word`, and the saved spellings. Null when the app has no server address. */
    val fixWordApi: com.videomk.app.core.FixWordApi? by lazy { accountApi as? com.videomk.app.core.FixWordApi }

    /** R349: "Share link" (docs/SHARE_LINK_R349.md). Null when the build has no share-link service address: the sheet then offers the file and Download only. */
    val shareLinkApi: com.videomk.app.core.ShareLinkApi? by lazy { if (config?.shareBase != null) accountApi as? com.videomk.app.core.ShareLinkApi else null }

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

    /** Requests the Play in-app review flow; runs in the app scope so it outlives the screen that asked. */
    fun launchReview(activity: android.app.Activity) {
        appScope.launch(kotlinx.coroutines.Dispatchers.Main) { com.videomk.app.data.StoreReview.rate(activity) }
    }

    fun warmUp() { Thread { runCatching { auth }; removeLegacyLongVideoData() }.start() }

    /**
     * Build 479403 (the long-video mode, removed in R245) kept a request queue, saved posters and two kinds of scheduled work on the phone. None of it has a screen any more: it is
     * stopped and deleted once, quietly, so nothing keeps uploading or notifying for a video nobody can see.
     */
    private fun removeLegacyLongVideoData() {
        runCatching { java.io.File(appContext.filesDir, "lv_queue").deleteRecursively() }
        runCatching { java.io.File(appContext.filesDir, "lv_posters").deleteRecursively() }
        runCatching { appContext.deleteSharedPreferences("long_video") }
        runCatching { androidx.work.WorkManager.getInstance(appContext).also { it.cancelAllWorkByTag("lv-queue"); it.cancelAllWorkByTag("lv-notify") } }
        runCatching { (appContext.getSystemService(Context.NOTIFICATION_SERVICE) as? android.app.NotificationManager)?.deleteNotificationChannel("lv_ready") }
    }
}
