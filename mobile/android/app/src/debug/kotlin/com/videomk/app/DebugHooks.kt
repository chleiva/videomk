package com.videomk.app

import android.content.Intent
import com.videomk.app.core.AuthService
import com.videomk.app.core.Jwt
import com.videomk.app.core.Tokens
import java.time.Instant

/**
 * QA and automation only: this file exists in the debug source set; the release source set has a no-op twin, so none of it is in a release build.
 * Intent extras start the app signed in or signed out, shorten the default video and attach photo files:
 *   vmk_debug_id_token, vmk_debug_refresh_token   start a signed-in session (tokens minted out of band)
 *   vmk_debug_reset=1                              sign out first
 *   vmk_debug_default_minutes=1                    the composer starts at 1 minute
 *   vmk_debug_photo_files=/a.jpg:/b.jpg            attach those files at launch (the system picker can't be driven by every test)
 */
object DebugHooks {
    val enabled = true

    /** R284: counts an event (a recomposition, a save) into the perf report; the release twin does nothing. */
    fun count(name: String) { PerfProbe.count(name) }

    /** R296: one line in the log (tag `R296`) saying WHICH source of a capture time answered: presence only, never a name or a date. The release twin does nothing. */
    fun note(what: String, text: String) { android.util.Log.d("R296", "$what $text") }

    /**
     * 4 Dec 2026 (docs/ANDROID_NEW_FEATURES.md): screenshots and test hooks must NEVER start a paid video. `--es vmk_debug_hold 1` (or the file `files/debug_hold`) freezes the credit card's countdown, and
     * Start now, leaving the app, Create's send, a reuse and shorts start nothing (the request stays on the phone). Debug builds only; the release twin is a constant false.
     */
    @Volatile var holdCountdown = false
    fun hold(context: android.content.Context, intent: Intent?) {
        holdCountdown = intent?.getStringExtra("vmk_debug_hold") == "1" || java.io.File(context.filesDir, "debug_hold").exists()
    }
    /** Screenshots: open a screen of the new features at start (`brand`, `settings`, `sound`, `video:<id>`, `reuse:<id>:shape|language`, `shorts:<id>`). */
    fun open(intent: Intent?): String? = intent?.getStringExtra("vmk_debug_open")?.takeIf { it.isNotBlank() }.also { lastOpen = it }
    /** The last `vmk_debug_open` (a video screen reads `delivery` from it to show the bundled "What we did" fixture: `video:<id>:delivery`). */
    @Volatile var lastOpen: String? = null
    /** Screenshots: a link as if pasted into the prompt (`vmk_debug_link`). */
    fun link(intent: Intent?): String? = intent?.getStringExtra("vmk_debug_link")?.takeIf { it.isNotBlank() }

    fun seed(intent: Intent?, auth: AuthService) {
        intent ?: return
        if (intent.getStringExtra("vmk_debug_reset") == "1") auth.signOut()
        val id = intent.getStringExtra("vmk_debug_id_token")?.takeIf { it.isNotEmpty() } ?: return
        val exp = Jwt.expiry(id) ?: Instant.now().plusSeconds(3000)
        auth.seed(Tokens(id, "", intent.getStringExtra("vmk_debug_refresh_token")?.takeIf { it.isNotEmpty() }, exp))
    }

    fun defaultMinutes(intent: Intent?): Double? = intent?.getStringExtra("vmk_debug_default_minutes")?.toDoubleOrNull()

    fun photoFiles(intent: Intent?): List<String> =
        intent?.getStringExtra("vmk_debug_photo_files")?.split(":")?.filter { it.isNotBlank() } ?: emptyList()

    /** `vmk_debug_fake_media`: fake My media data (no server) for screenshots. Read from a file flag so it works without an intent at container time. */
    fun fakeMedia(context: android.content.Context): com.videomk.app.core.MediaApi? {
        if (!java.io.File(context.filesDir, "fake_media").exists()) return null
        val base = FakeMediaApi(full = java.io.File(context.filesDir, "fake_full").exists(), dupes = java.io.File(context.filesDir, "fake_dupes").exists(), context = context, videoMode = runCatching { java.io.File(context.filesDir, "fake_videos").readText().trim().ifEmpty { "mixed" } }.getOrDefault("mixed"))
        // R284: `files/fake_load` turns on the upload load scenario's backend (see LoadFakes.kt)
        return loadConfig(context)?.let { LoadFakeMediaApi(base, it) } ?: base
    }

    private fun loadConfig(context: android.content.Context): LoadConfig? = java.io.File(context.filesDir, "fake_load").takeIf { it.exists() }?.let { LoadConfig.read(it) }

    /** R284: the uploader of My media's videos in the load scenario (reads the real file, accepts it at a throttled rate); null: the real one. */
    fun rawVideosUploader(context: android.content.Context): com.videomk.app.core.RawUploader? = loadConfig(context)?.let { LoadFakeUploader(it) }

    /** R284: the photo poster of the load scenario. Falls back to the old fake (7 s each) when only `fake_media` is on. */

    /** `files/fake_add_videos` holds N (or "N:fail" for a clip that cannot be prepared, "N:full" for a full library): the Media tab adds N fake clips on opening, with slow fake upload and preparing, so every tile state can be looked at. */

    /** `files/fake_net` (R249): "metered" (mobile data), "offline" or "wifi": the network the upload rule sees, so "Waiting for Wi-Fi" and "Waiting for connection" can be looked at. Absent: the real network. */
    fun fakeNet(context: android.content.Context): com.videomk.app.core.UploadNet? = when (runCatching { java.io.File(context.filesDir, "fake_net").readText().trim() }.getOrDefault("")) {
        "metered" -> com.videomk.app.core.UploadNet(online = true, metered = true)
        "offline" -> com.videomk.app.core.UploadNet(online = false, metered = false)
        "wifi" -> com.videomk.app.core.UploadNet(online = true, metered = false)
        else -> null
    }

    /** `files/fake_balance` holds a number: the credits the app pretends to have (to look at the "not enough credits" composer). */
    fun balanceOverride(context: android.content.Context): Int? =
        runCatching { java.io.File(context.filesDir, "fake_balance").readText().trim().toInt() }.getOrNull()

    /** `vmk_debug_media_files=/a.png:/b.png` adds those files to the My media upload queue at launch. */
    fun mediaFiles(intent: Intent?): List<String> =
        intent?.getStringExtra("vmk_debug_media_files")?.split(":")?.filter { it.isNotBlank() } ?: emptyList()

    /** With fake media on, uploads take a few seconds and one photo in six is refused, so every tile state can be looked at. */
    fun fakePoster(context: android.content.Context): com.videomk.app.core.SlotPoster? =
        loadConfig(context)?.let { LoadFakePoster(it) } ?: if (java.io.File(context.filesDir, "fake_media").exists()) com.videomk.app.core.SlotPoster { _, fields, _ ->
            kotlinx.coroutines.delay(7000)
            if (fields["key"] == "fail") throw com.videomk.app.core.ApiError.Invalid("Too large. Photos can be up to 25 MB.")
        } else null

    /**
     * `files/fake_whole` (R253): the server takes a phone video whole (`video_upload.whole_file`). Its content picks how the fake upload goes: "slow" (about 40 s for a video), "fast" (2 s), "fail" (the storage refuses),
     * "offline" (no connection), "full" (the server says `transient_full`). The upload itself is simulated (nothing is read from the phone, nothing is sent): parts, progress and the poll are real code.
     */
    fun fakeRawUploader(context: android.content.Context): com.videomk.app.core.RawUploader? =
        java.io.File(context.filesDir, "fake_whole").takeIf { it.exists() }?.let { f -> FakeRawUploader { runCatching { f.readText().trim() }.getOrDefault("slow") } }

    /** `vmk_debug_prompt` fills the composer at launch (and focuses it): typing through adb is slow. */
    fun prompt(intent: Intent?): String? = intent?.getStringExtra("vmk_debug_prompt")?.takeIf { it.isNotBlank() }

    /** `files/fake_intake` holds a mode ("questions", "unsupported", "blocked", "paused", "slow", "ok"): fake capabilities (all formats ready) and a fake request check. */
    fun fakeIntake(context: android.content.Context): com.videomk.app.core.IntakeApi? {
        val f = java.io.File(context.filesDir, "fake_intake")
        return if (f.exists()) FakeIntakeApi(deck = java.io.File(context.filesDir, "fake_deck").exists(), looksJson = { tag -> runCatching { context.assets.open("looks_$tag.json").use { it.readBytes().decodeToString() } }.getOrNull() }, templatesJson = { tag -> runCatching { context.assets.open("templates_$tag.json").use { it.readBytes().decodeToString() } }.getOrNull() }) { runCatching { f.readText().trim() }.getOrDefault("ok") } else null
    }

    /**
     * `files/fake_deck` holds a mode for the fake presentation calls (no server): ok, slow (long upload), processing (never finishes), slowready, stalled, or a failure code
     * (deck_too_many_slides, deck_encrypted, deck_macro, deck_corrupt, deck_unsupported, deck_empty, deck_unsafe, deck_convert_timeout, deck_convert_failed,
     * too_many_decks, offline, upload_failed). Capabilities then carry `deck` (see FakeIntakeApi).
     */
    fun fakeDeck(context: android.content.Context): com.videomk.app.core.DeckApi? =
        java.io.File(context.filesDir, "fake_deck").takeIf { it.exists() }?.let { f -> FakeDeckApi { runCatching { f.readText().trim() }.getOrDefault("ok") } }
    fun fakeDeckUploader(context: android.content.Context): com.videomk.app.core.DeckUploader? =
        java.io.File(context.filesDir, "fake_deck").takeIf { it.exists() }?.let { f -> FakeDeckApi.uploader { runCatching { f.readText().trim() }.getOrDefault("ok") } }

    /** Mode `copying`: reading the picked file takes a minute, so the "getting your file ready" card can be photographed. */
    fun deckOpenDelayMillis(context: android.content.Context): Long =
        if (runCatching { java.io.File(context.filesDir, "fake_deck").readText().trim() }.getOrNull() == "copying") 60_000L else 0L

    /** `vmk_debug_deck_file=/path/deck.pptx` picks that file as the presentation at launch (the system document picker is not driven in screenshots). */
    fun deckFile(intent: Intent?): String? = intent?.getStringExtra("vmk_debug_deck_file")?.takeIf { it.isNotBlank() }

    /** `files/fake_many` holds a number N: every video is repeated N times (distinct ids) so the home list is long enough to fling to its bottom. */
    /** Debug only: a file `rating_force` in the app's files folder shows the rating prompt on the next visit to the library, whatever the counters say. */
    fun forceRating(context: android.content.Context): Boolean = java.io.File(context.filesDir, "rating_force").exists()

    fun manyVideos(context: android.content.Context): Int = runCatching { java.io.File(context.filesDir, "fake_many").readText().trim().toInt() }.getOrDefault(0)

    /** `files/fake_backend`: canned videos, wallet and editor data (no server, no account), for screenshots. */
    fun fakeBackend(context: android.content.Context): com.videomk.app.core.Backend? =
        if (java.io.File(context.filesDir, "fake_backend").exists()) FakeDebugBackend(deckDemo = java.io.File(context.filesDir, "fake_deck").exists()) else null

    /** `files/fake_empty_home`: show the home as if there were no videos (the empty state cannot be reached with a QA account that has videos). */
    fun emptyHome(context: android.content.Context): Boolean = java.io.File(context.filesDir, "fake_empty_home").exists()

    /** `files/fake_social` holds "both", "google" or "apple": show those social buttons whatever the build switches say (screenshots; no login is possible without provider credentials). */
    fun social(context: android.content.Context): com.videomk.app.core.SocialSwitches? =
        runCatching { java.io.File(context.filesDir, "fake_social").readText().trim() }.getOrNull()?.let {
            com.videomk.app.core.SocialSwitches(google = it == "both" || it == "google", apple = it == "both" || it == "apple")
        }

    /** `files/fake_consent` ("ask", "granted", "fail") and `files/fake_report` ("ok", "fail"): the AI consent and report calls without a server (screenshots). */
    private var consentApi: FakeConsentApi? = null
    fun fakeConsent(context: android.content.Context): com.videomk.app.core.AiConsentApi? =
        java.io.File(context.filesDir, "fake_consent").takeIf { it.exists() }?.let { f -> consentApi ?: FakeConsentApi { runCatching { f.readText().trim() }.getOrDefault("ask") }.also { consentApi = it } }
    fun fakeReport(context: android.content.Context): com.videomk.app.core.ReportApi? =
        java.io.File(context.filesDir, "fake_report").takeIf { it.exists() }?.let { f -> FakeReportApi { runCatching { f.readText().trim() }.getOrDefault("ok") } }

    /** `vmk_debug_fixture=<name>`: draw a screen with fake data instead of the app (see DeletionFixture). */
    fun fixture(intent: Intent?): (@androidx.compose.runtime.Composable () -> Unit)? = DeletionFixture.content(intent?.getStringExtra("vmk_debug_fixture"))
}
