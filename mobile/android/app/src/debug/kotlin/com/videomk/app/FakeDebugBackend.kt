package com.videomk.app

import com.videomk.app.core.*
import java.time.Instant

/**
 * Debug only: a backend with canned data, so every signed-in screen can be photographed (and the app localized) without a server or a real account.
 * Switched on by the file `files/fake_backend` (and a locally made, unsigned token through `vmk_debug_id_token`, see scripts/l10n-shots.sh).
 * The text below is English on purpose: it stands for what the model or the user wrote, which is never translated.
 */
class FakeDebugBackend(private val deckDemo: Boolean = false) : Backend {
    private val now = Instant.now()
    /** Screenshots: pictures pushed to `files/fake_pics/` (any JPEG, by name) stand in for posters and scene pictures; without them the gradients show. */
    private fun pic(name: String): String? = java.io.File("/data/data/com.videomk.app/files/fake_pics/$name").takeIf { it.exists() }?.let { "file://${it.path}" }
    /** `files/fake_making`: "none" (a server that does not send `making`), "plain" (scenes without pictures), "render" (every scene done); anything else: scenes with pictures. */
    private val makingMode = runCatching { java.io.File("/data/data/com.videomk.app/files/fake_making").readText().trim() }.getOrDefault("")
    private val making: MakingInfo? = when (makingMode) {
        "none" -> null
        "render" -> MakingInfo(9, 9, "Putting the scenes together", "Deep in the forest, every tree is part of one slow breath.", (1..9).map { MakingInfo.Scene(it, true, pic("p%02d.jpg".format(it))) })
        else -> MakingInfo(9, 4, "Adding footage of sunlit canopies", "Sunlight pours through the canopy, and the forest breathes.", (1..9).map { MakingInfo.Scene(it, it <= 4, if (makingMode == "plain" || it > 4) null else pic("p%02d.jpg".format(it))) })
    }
    /** `files/fake_eta` (R263): "server" (the server sends `eta` with its own line) or "stalled" (the calm line); absent: a server without `eta`, so the phone's own estimate shows. */
    private val etaMode = runCatching { java.io.File("/data/data/com.videomk.app/files/fake_eta").readText().trim() }.getOrDefault("")
    private val eta: ServerEta? = when (etaMode) {
        "server" -> ServerEta(if (Txt.localeTag == "es") "Faltan unos 12 min" else "About 12 min left", stalled = false, late = false, expectedSeconds = 720.0, updatedAt = null)
        "stalled" -> ServerEta(if (Txt.localeTag == "es") "Está tardando más de lo normal" else "Taking longer than usual", stalled = true, late = true, expectedSeconds = null, updatedAt = null)
        else -> null
    }
    private val videos = mutableListOf(
        VideoItem("v2", VideoStatus.Running(VideoStatus.Stage.VoiceAndVisuals), "How a forest breathes", null, now.minusSeconds(240), null, null, null, false, "16:9", "1080p", making = making, eta = eta),
        VideoItem("v1", VideoStatus.Complete, "How bees make honey", 182.0, now.minusSeconds(3600), "https://example.com/v1.mp4", pic("s_bees.jpg"), null, true, "16:9", "1080p"),
        VideoItem("v6", VideoStatus.Complete, "3 focus tips", 30.0, now.minusSeconds(7200), "https://example.com/v6.mp4", pic("s_focus.jpg"), null, true, "9:16", "1080p"),
        VideoItem("v7", VideoStatus.Complete, "Why forests matter", 91.0, now.minusSeconds(9000), "https://example.com/v7.mp4", pic("s_forest.jpg"), null, true, "16:9", "1080p"),
        VideoItem("v3", VideoStatus.Failed, "A calm walk through Kyoto", null, now.minusSeconds(86400), null, null, null, false, "16:9", "1080p"),
        VideoItem("v4", VideoStatus.Rejected, null, null, now.minusSeconds(172800), null, null, "This request is outside what VideoMK can make.", false, "16:9", "1080p"),
        VideoItem("v5", VideoStatus.Complete, "Why is the sky blue?", 61.0, now.minusSeconds(604800), "https://example.com/v5.mp4", pic("mountain_lake.jpg"), null, true, "1:1", "720p"),
    )

    /**
     * `files/fake_failed` (any content; a comma list of ids shows only those): the failed and in-progress cards of docs/VIDEO_RECOVERY_2026-11-29.md, each with what the video is,
     * what stopped and what the main button does. `files/fake_resume` holds how the server answers Continue: `refused` (409 not_resumable), `unsupported` (an older server); empty: it goes on.
     */
    private fun failedFile() = java.io.File("/data/data/com.videomk.app/files/fake_failed")
    private fun failedOn() = failedFile().exists()
    private val failedVideos: MutableList<VideoItem> by lazy {
        val only = runCatching { failedFile().readText().trim() }.getOrDefault("").split(",").map { it.trim() }.filter { it.isNotEmpty() }
        mutableListOf(
            VideoItem("f1", VideoStatus.Running(VideoStatus.Stage.VoiceAndVisuals), null, null, now.minusSeconds(300), titleOrPreview = "A calm tour of the old town in Lisbon, with fado at sunset and the tram", requestedMinutes = 2.0, requestedAspect = "16:9"),
            VideoItem("f2", VideoStatus.Failed, null, null, now.minusSeconds(3 * 3600), canRetry = true, titleOrPreview = "Why octopuses are so clever", charged = false, requestedMinutes = 3.0, requestedAspect = "16:9", resumable = true, failedStage = FailedStage.Finishing, resumesLeft = 3),
            VideoItem("f3", VideoStatus.Failed, null, null, now.minusSeconds(26 * 3600), canRetry = true, titleOrPreview = "Three focus tips for students before exams", charged = false, requestedMinutes = 1.0, requestedAspect = "9:16", resumable = false, failedStage = FailedStage.Planning, resumesLeft = 3),
            VideoItem("f4", VideoStatus.Failed, "How honey is made", null, now.minusSeconds(50 * 3600), canRetry = true, titleOrPreview = "How honey is made", charged = true, requestedMinutes = 2.0, requestedAspect = "1:1", resumable = true, failedStage = FailedStage.Producing, resumesLeft = 1),
            VideoItem("f5", VideoStatus.Failed, null, null, now.minusSeconds(80 * 3600), canRetry = true, titleOrPreview = "Make a video about my grandmother's recipes", resumable = false),
        ).also { l -> if (only.isNotEmpty()) l.retainAll { it.id in only } }
    }
    /** The list the calls work on: the canned one, or the failed-card fixtures. */
    private fun store(): MutableList<VideoItem> = if (failedOn()) failedVideos else videos

    /** With the fake presentation switch on, two videos made from a deck are being prepared: one reading the slides, one writing the narration. */
    private val deckVideos = listOf(
        VideoItem("d1", VideoStatus.Running(VideoStatus.Stage.Writing, VideoStatus.DeckStage.Reading), "Annual plan", null, now.minusSeconds(20), null, null, null, false, "16:9", "1080p"),
        VideoItem("d2", VideoStatus.Running(VideoStatus.Stage.Writing, VideoStatus.DeckStage.Writing), "Sales kickoff", null, now.minusSeconds(60), null, null, null, false, "16:9", "1080p"),
    )

    /**
     * `files/fake_finish` (created from outside while the app is in the background: `adb shell run-as com.videomk.app touch files/fake_finish`): the video being made
     * is finished from then on. That is how "it finished while the phone was locked" is checked by hand and in the instrumented test (tracker R124).
     */
    private fun finished(): Boolean = java.io.File("/data/data/com.videomk.app/files/fake_finish").exists()
    /** With the fake look picker on (`files/fake_looks`), the first finished video says which look the director chose and why, as the video record does. */
    private fun withLooks(list: List<VideoItem>): List<VideoItem> {
        // `files/fake_experimental` (R275 screenshots): the first finished video was made in the cartoon look, which the server calls experimental
        if (java.io.File("/data/data/com.videomk.app/files/fake_experimental").exists()) return list.map { if (it.id == "v1") it.copy(look = AppliedLook("cartoon", "cartoon", why = null, byAuto = false), experimental = true) else it }
        if (!java.io.File("/data/data/com.videomk.app/files/fake_looks").exists()) return list
        val why = if (Txt.localeTag == "es") "Un proceso paso a paso se entiende mejor dibujado." else "A step-by-step process is clearest drawn."
        return list.map { if (it.id == "v1") it.copy(look = AppliedLook("auto", "whiteboard", why = why, byAuto = true)) else it }
    }
    /** `files/fake_no_finished`: an account with no finished video yet (Create shows the example chips and the first-video caption). */
    private fun noFinished(): Boolean = java.io.File("/data/data/com.videomk.app/files/fake_no_finished").exists()
    override suspend fun listVideos(): List<VideoItem> = if (failedOn()) failedVideos.toList() else withLooks(allVideos()).let { l -> if (noFinished()) l.filter { it.status !is VideoStatus.Complete } else l }
    /**
     * `files/fake_phase` (R253): the canned video being made reports the phase the server would: "understanding" (Watching your videos 1 of 3), "cutting" (Cutting the best moments 0 of 8, next to making),
     * "writing" or "making"; "unknown" is a phase this app does not know. Absent: as before.
     */
    private fun withPhase(list: List<VideoItem>): List<VideoItem> {
        val m = runCatching { java.io.File("/data/data/com.videomk.app/files/fake_phase").readText().trim() }.getOrDefault("")
        if (m.isEmpty()) return list
        val es = Txt.localeTag == "es"
        val phase = when (m) {
            "understanding" -> ServerPhase(ServerPhase.Kind.Understanding, 1, 3, if (es) "Viendo tus videos (1 de 3)" else "Watching your videos (1 of 3)")
            "cutting" -> ServerPhase(ServerPhase.Kind.Cutting, 0, 8, if (es) "Cortando los mejores momentos (0 de 8)" else "Cutting the best moments (0 of 8)")
            "unknown" -> ServerPhase(ServerPhase.Kind.Other, 2, 4, "Polishing (2 of 4)")
            else -> null
        }
        val status = when (m) { "understanding" -> VideoStatus.Running(VideoStatus.Stage.Starting); "writing" -> VideoStatus.Running(VideoStatus.Stage.Writing); else -> VideoStatus.Running(VideoStatus.Stage.VoiceAndVisuals) }
        return list.map { if (it.id == "v2") it.copy(status = status, serverPhase = phase, making = if (m == "understanding" || m == "writing") null else it.making) else it }
    }
    private fun allVideos(): List<VideoItem> = withPhase(allVideos0())
    private fun allVideos0(): List<VideoItem> {
        // `files/fake_leftout` (R249): the finished "How bees make honey" says what it used, in the server's words (`left_out_line`)
        val leftOut = java.io.File("/data/data/com.videomk.app/files/fake_leftout").exists()
        val list = (if (finished()) videos.map { if (it.id == "v2") it.copy(status = VideoStatus.Complete, durationSeconds = 62.0, making = null, editable = true, videoUrl = "https://example.com/v2.mp4", previewGifUrl = pic("s_forest.jpg")) else it } else videos.toList()).map { if (leftOut && it.id == "v1") it.copy(leftOutLine = if (Txt.localeTag == "es") "Tu video usa 26 de tus 102 fotos y videos, los que mejor encajan con su duración." else "Your video uses 26 of your 102 photos and videos, the ones that fit its length best.", leftOutCount = 76) else it }
        return if (deckDemo) deckVideos + list else list
    }
    /** "Try again" on the canned failed video: the SAME row turns into a making one (as the server does), so the in-place change can be looked at. */
    override suspend fun retryVideo(videoId: String): RetryResult {
        kotlinx.coroutines.delay(1200)
        val l = store()
        val i = l.indexOfFirst { it.id == videoId }
        if (i < 0) return RetryResult.Refused("not_found", "This video is gone.")
        if (l[i].status is VideoStatus.Running) return RetryResult.AlreadyRunning
        l[i] = l[i].copy(status = VideoStatus.Running(VideoStatus.Stage.Writing), canRetry = null, resumable = null, failedStage = null, resumesLeft = null)
        return RetryResult.Started(45, 0)
    }
    /** "Continue from where it stopped": the same row goes on making (as the server does); `files/fake_resume` can make the server refuse or not know the route. */
    override suspend fun resumeVideo(videoId: String): ResumeResult {
        kotlinx.coroutines.delay(1200)
        val l = store()
        val i = l.indexOfFirst { it.id == videoId }
        if (i < 0) return ResumeResult.Refused("not_found", "This video is gone.")
        if (l[i].status is VideoStatus.Running) return ResumeResult.AlreadyRunning
        when (runCatching { java.io.File("/data/data/com.videomk.app/files/fake_resume").readText().trim() }.getOrDefault("")) {
            "refused" -> return ResumeResult.CannotContinue("This video can't continue any more. You can start it again.")
            "unsupported" -> return ResumeResult.Unsupported
        }
        l[i] = l[i].copy(status = VideoStatus.Running(VideoStatus.Stage.VoiceAndVisuals), canRetry = null, resumable = null, failedStage = null, resumesLeft = null)
        return ResumeResult.Resumed(2)
    }
    override suspend fun deleteVideo(videoId: String): Boolean { store().removeAll { it.id == videoId }; return true }
    /** "Cancel video" on the canned making video: it becomes the cancelled card and two credits come back. */
    override suspend fun cancelVideo(videoId: String): CancelResult {
        kotlinx.coroutines.delay(600)
        val i = videos.indexOfFirst { it.id == videoId }
        if (i < 0 || videos[i].status !is VideoStatus.Running) return CancelResult.NotCancellable("This video is already finished.")
        videos[i] = videos[i].copy(status = VideoStatus.Cancelled, making = null, canRetry = true)
        return CancelResult.Cancelled(2)
    }
    /** `files/fake_plan`: "free" (a Free account: 30 s, 1080p, the watermark, two welcome credits), "locked" (Free with nothing to spend and free videos off: Create shows the showcase), "pro". Absent: no plans, as an older server. */
    private val planMode = runCatching { java.io.File("/data/data/com.videomk.app/files/fake_plan").readText().trim() }.getOrDefault("")
    private val tomorrow = java.time.LocalDate.now().plusDays(1).atStartOfDay(java.time.ZoneId.systemDefault()).toInstant()
    override suspend fun wallet() = when (planMode) {
        "free" -> WalletInfo(balance = 2, buckets = listOf(WalletBucket("signup", 2, now.plusSeconds(86400L * 30))), nextFreeAt = null, nextFreeCredits = 0,
            plans = PlanState(PlanInfo("free", "Free", 30, listOf("720p", "1080p"), true, 10), FreeInfo(true, creditsLeft = 2, maxSeconds = 30), "welcome"))
        "locked" -> WalletInfo(balance = 0, nextFreeAt = null, nextFreeCredits = 0,
            plans = PlanState(PlanInfo("free", "Free", 30, listOf("720p", "1080p"), true, 10), FreeInfo(false, "paused", "Free videos are done for today.", 0, 30, true, tomorrow), "welcome"))
        // R263: a test account on Max's rights: the server keeps 999 for older apps and sends `unlimited` and `plan.test_account`
        "unlimited" -> WalletInfo(balance = 999, buckets = listOf(WalletBucket("signup", 999, null)), nextFreeAt = null, nextFreeCredits = 0, unlimited = true,
            plans = PlanState(PlanInfo("max", "Max", 720, listOf("720p", "1080p", "2160p"), false, 60, testAccount = true), null, "welcome"))
        "pro" -> WalletInfo(balance = 27, buckets = listOf(WalletBucket("plan", 27, now.plusSeconds(86400L * 18))), nextFreeAt = null, nextFreeCredits = 0, plans = PlanState(PlanInfo("pro", "Pro", 300, listOf("720p", "1080p"), false, 30), null, "welcome"))
        else -> WalletInfo(balance = 9, buckets = listOf(WalletBucket("daily", 1, now.plusSeconds(7200)), WalletBucket("signup", 3, now.plusSeconds(86400L * 20)), WalletBucket("paid", 5, null)), nextFreeAt = tomorrow)
    }
    override suspend fun gallery() = listOf(
        GalleryVideo("forest", "How a forest breathes", "file:///data/data/com.videomk.app/files/fake_video.mp4", pic("s_forest.jpg"), "16:9", 28.0),
        GalleryVideo("bees", "How bees make honey", "file:///data/data/com.videomk.app/files/fake_video.mp4", pic("s_bees.jpg"), "16:9", 182.0),
        GalleryVideo("focus", "3 focus tips", "file:///data/data/com.videomk.app/files/fake_video.mp4", pic("s_focus.jpg"), "9:16", 30.0),
    )
    override suspend fun startGeneration(prompt: String, clientRequestId: String, options: CreateOptions, media: List<String>, mediaMeta: kotlinx.serialization.json.JsonObject?, libraryMedia: List<String>, brief: kotlinx.serialization.json.JsonObject?, deck: String?): String {
        // a Free account asking for more than its plan makes is refused, as the real server does (it never shortens)
        if (planMode == "free" && options.minutes * 60 > 30.5) throw ApiError.Plan("plan_length", "Videos on your plan can be up to 0:30 long. Pro makes longer ones.", "pro", null, 30)
        return "v-new"
    }
    /**
     * The start as the real server answers it (docs/CREATE_API.md "Video look"): the new video is being made from now on, the answer says which look it gets, and a
     * conversation asked for in under 20 s comes back as one character with the server's sentence. [lastStart] is what was asked (instrumented tests read it).
     */
    override suspend fun startVideo(prompt: String, clientRequestId: String, options: CreateOptions, media: List<String>, mediaMeta: kotlinx.serialization.json.JsonObject?, libraryMedia: List<String>, brief: kotlinx.serialization.json.JsonObject?, deck: String?, dictationIds: List<String>, clipIds: List<String>, libraryChoices: Map<String, LibraryChoice>, priceToken: String?): StartedVideo {
        // `files/fake_price_changed` (R249): the first start after it exists answers 409 price_changed (the price is now N): the file is removed, so the next tap goes through
        java.io.File("/data/data/com.videomk.app/files/fake_price_changed").takeIf { it.exists() }?.let { f -> val n = runCatching { f.readText().trim().toInt() }.getOrDefault(12); f.delete(); throw ApiError.PriceChanged(n, n - 2, "changed") }
        lastPriceToken = priceToken
        val id = startGeneration(prompt, clientRequestId, options, media, mediaMeta, libraryMedia, brief, deck)
        lastStart = options
        videos.removeAll { it.id == id }
        videos.add(0, VideoItem(id, VideoStatus.Running(VideoStatus.Stage.Writing), prompt.take(60), null, Instant.now(), null, null, null, false, options.aspect, options.resolution))
        val c = options.lookChoice
        if (c.isAuto) return StartedVideo(id)
        if (c.cast.size >= 2 && options.minutes * 60 < 20) return StartedVideo(id, AppliedLook(c.look, c.look, c.cast.take(1), c.extras, "too_short"),
            if (Txt.localeTag == "es") "Presenta un solo personaje. Una conversación necesita 20 s o más." else "One character presents. A conversation needs 20 s or more.")
        return StartedVideo(id, AppliedLook(c.look, c.look, c.cast, c.extras))
    }
    companion object { @Volatile var lastStart: CreateOptions? = null; @Volatile var lastPriceToken: String? = null }
    /**
     * `files/fake_upload` (R249): "slow" (each photo takes a second), "fail" (the storage refuses every photo), "offline" (no connection). Absent: instant. The ids are unique, as the server's are.
     */
    override suspend fun uploadPhotos(photos: List<ByteArray>, progress: (Int, Int) -> Unit): List<String> {
        when (runCatching { java.io.File("/data/data/com.videomk.app/files/fake_upload").readText().trim() }.getOrDefault("")) {
            "slow" -> kotlinx.coroutines.delay(1000)
            "fail" -> throw ApiError.Invalid("The photo did not upload.")
            "offline" -> throw ApiError.Network
        }
        return photos.map { "m${nextPhotoId.incrementAndGet()}" }
    }
    private val nextPhotoId = java.util.concurrent.atomic.AtomicInteger(0)
    override suspend fun playback(videoId: String): PlaybackInfo {
        // screenshots: a real local file when `files/fake_video.mp4` exists (push one with `adb push` + `run-as`), else an address that never resolves
        val local = java.io.File("/data/data/com.videomk.app/files/fake_video.mp4")
        return PlaybackInfo(if (local.exists()) "file://${local.path}" else "https://example.invalid/$videoId.mp4", "A short story about how bees turn nectar into honey.\n\nVideo by Jane Doe on Pexels (https://www.pexels.com)")
    }
    override suspend fun editorSnapshot(videoId: String): EditorSnapshot {
        val dir = java.io.File("/data/data/com.videomk.app/files/fake_posters")
        if (dir.isDirectory) return postersSnapshot(videoId, dir)
        return EditorSnapshot(
            videoId, 3, EditState.fromServer("IDLE"), null, "How bees make honey", true,
            listOf(
                EditorBeat("b1", "Bees visit thousands of flowers every day to collect nectar.", SceneKind.Title, "title", "How bees make honey", "Nectar"),
                EditorBeat("b2", "Back at the hive, the nectar is passed from bee to bee.", SceneKind.Bullets, "bullets", "Passing the nectar"),
                EditorBeat("b3", "", SceneKind.Image, "image", "A honeycomb", null, 3.0, false, true, 3.0),
                EditorBeat("b4", "Fanning wings dries it into honey.", null, "mystery", "", null),
            ),
            EditorLimits(6, 70, 90),
        )
    }

    /** R260 screenshots: `files/fake_posters/` holds scene pictures (`<n>_s.jpg` small, `<n>_l.jpg` large, made from the real renderer by scripts in docs/EDIT_SCENE_PREVIEWS_2026-11-30.md); the list cycles through them like a real video's scenes. `files/fake_video.mp4` makes the play button work. */
    private fun postersSnapshot(videoId: String, dir: java.io.File): EditorSnapshot {
        val n = (dir.listFiles { f -> f.name.endsWith("_s.jpg") }?.size ?: 0).coerceAtLeast(1)
        val kinds = listOf(SceneKind.Title, SceneKind.Gallery, SceneKind.Bullets, SceneKind.Chart, SceneKind.Stat, SceneKind.Quote, SceneKind.Image, SceneKind.Diagram)   // the kind of the picture with the same number (the Mac script draws them in this order)
        val narr = listOf(
            "Welcome to a weekend in the mountains. Today we follow the ridge path and see what is waiting at the top.",
            "In the morning the group sets out from the lodge, with backpacks packed and plenty of water for the day.",
            "The trail starts between pine trees and small viewpoints. Everyone walks at an easy pace and enjoys the air.",
            "Further up, the valley opens out below, a long way down. From the platform you can see all the way to the lake.",
            "Meanwhile, a hiker quietly walks down the forest path.",
        )
        val finalFile = java.io.File("/data/data/com.videomk.app/files/fake_video.mp4")
        val beats = (0 until 22).map { i ->
            val k = i % n
            val kind = kinds[k % kinds.size]
            val dur = listOf(7.0, 9.0, 7.0, 8.0, 3.0)[i % 5]
            EditorBeat(
                "b$i", narr[i % narr.size], kind, kind.wire, "", null, dur, false,
                poster = ScenePoster("file://${dir.path}/${k}_s.jpg", "file://${dir.path}/${k}_l.jpg", i * 4.0, i * 4.0 + 3.0, 1080, 607),
            )
        }
        return EditorSnapshot(
            videoId, 3, EditState.fromServer("IDLE"), null, "A weekend in the mountains", false, beats, EditorLimits(6, 70, 90),
            finalUrl = if (finalFile.exists()) "file://${finalFile.path}" else null, finalRev = 3, postersRev = 3,
        )
    }
    override suspend fun applyEdits(videoId: String, baseRev: Int, ops: List<EditOp>, mode: RenderMode) = baseRev + 1
}
