package com.videomk.app

import com.videomk.app.core.ApiError
import com.videomk.app.core.Backend
import com.videomk.app.core.CreateOptions
import com.videomk.app.core.EditOp
import com.videomk.app.core.EditorSnapshot
import com.videomk.app.core.PlaybackInfo
import com.videomk.app.core.RenderMode
import com.videomk.app.core.ResumeResult
import com.videomk.app.core.RetryResult
import com.videomk.app.core.VideoItem
import com.videomk.app.core.WalletInfo

class FakeBackend : Backend {
    var videos: List<VideoItem> = emptyList()
    var wallet = WalletInfo(balance = 5)
    var listError: Exception? = null
    var startError: Exception? = null
    var startErrorOnce = false
    var uploadError: Exception? = null
    var uploadHang: kotlinx.coroutines.CompletableDeferred<Unit>? = null
    var startCalls = mutableListOf<Triple<String, String, List<String>>>()   // brief, request id, media
    var listCalls = 0
    var uploadCalls = 0
    /** Photos that really went up (each has its own id); [uploadFailAfter] lets that many go up, then every upload fails with [uploadFailWith] (a connection lost half way). */
    var uploadedPhotos = 0
    var uploadFailAfter: Int? = null
    var uploadFailWith: ApiError? = null
    var snapshots = ArrayDeque<EditorSnapshot>()
    var editCalls = mutableListOf<Triple<Int, List<EditOp>, RenderMode>>()
    var editError: Exception? = null
    var newVideoId = "new-video"
    var retryResult: RetryResult = RetryResult.Started(photos = null, unusable = 0)
    var retryError: Exception? = null
    val retryCalls = mutableListOf<String>()
    var deleteResult = true
    val deleteCalls = mutableListOf<String>()
    val startBriefs = mutableListOf<kotlinx.serialization.json.JsonObject?>()
    val startLibrary = mutableListOf<List<String>>()
    val startDecks = mutableListOf<String?>()
    val startOptions = mutableListOf<CreateOptions>()
    val startMeta = mutableListOf<kotlinx.serialization.json.JsonObject?>()

    /** When set, the next list call waits on it (a request left hanging by a sleeping phone); it is used once. */
    var listHang: kotlinx.coroutines.CompletableDeferred<Unit>? = null
    override suspend fun listVideos(): List<VideoItem> {
        listCalls++
        listHang?.let { h -> listHang = null; h.await() }
        listError?.let { throw it }; return videos
    }
    override suspend fun wallet(): WalletInfo = wallet
    override suspend fun startGeneration(prompt: String, clientRequestId: String, options: CreateOptions, media: List<String>, mediaMeta: kotlinx.serialization.json.JsonObject?, libraryMedia: List<String>, brief: kotlinx.serialization.json.JsonObject?, deck: String?): String {
        startBriefs += brief
        startDecks += deck; startOptions += options
        startLibrary += libraryMedia
        startCalls += Triple(prompt, clientRequestId, media)
        startMeta += mediaMeta
        startError?.let { e -> if (startErrorOnce) { startError = null; startErrorOnce = false }; throw e }
        return newVideoId
    }
    override suspend fun uploadPhotos(photos: List<ByteArray>, progress: (Int, Int) -> Unit): List<String> {
        uploadCalls++
        progress(0, photos.size)
        uploadHang?.let { h -> h.await() }   // a send held in the middle of the upload (the person left the Create screen meanwhile)
        uploadError?.let { throw it }
        uploadFailAfter?.let { n -> if (uploadedPhotos >= n) throw (uploadFailWith ?: ApiError.Network) }
        photos.indices.forEach { progress(it + 1, photos.size) }
        return photos.indices.map { "media${uploadedPhotos++}" }   // one id per photo that went up, in the order they went up
    }
    override suspend fun retryVideo(videoId: String): RetryResult {
        retryCalls += videoId; retryError?.let { throw it }
        if (retryResult is RetryResult.Started || retryResult == RetryResult.AlreadyRunning) videos = videos.map { if (it.id == videoId) it.copy(status = com.videomk.app.core.VideoStatus.Running(com.videomk.app.core.VideoStatus.Stage.Starting)) else it }   // the server list shows the same video making
        return retryResult
    }
    var resumeResult: ResumeResult = ResumeResult.Resumed(resumesLeft = 2)
    var resumeError: Exception? = null
    val resumeCalls = mutableListOf<String>()
    override suspend fun resumeVideo(videoId: String): ResumeResult {
        resumeCalls += videoId; resumeError?.let { throw it }
        if (resumeResult is ResumeResult.Resumed || resumeResult == ResumeResult.AlreadyRunning) videos = videos.map { if (it.id == videoId) it.copy(status = com.videomk.app.core.VideoStatus.Running(com.videomk.app.core.VideoStatus.Stage.VoiceAndVisuals), canRetry = null, resumable = null, failedStage = null) else it }   // the same video, making again
        return resumeResult
    }
    override suspend fun deleteVideo(videoId: String): Boolean { deleteCalls += videoId; if (deleteResult) videos = videos.filterNot { it.id == videoId }; return deleteResult }
    var cancelResult: com.videomk.app.core.CancelResult = com.videomk.app.core.CancelResult.Unsupported
    val cancelCalls = mutableListOf<String>()
    var refundResult: com.videomk.app.core.RefundResult = com.videomk.app.core.RefundResult.Unsupported   // R277
    val refundCalls = mutableListOf<String>()
    override suspend fun experimentalRefund(videoId: String): com.videomk.app.core.RefundResult { refundCalls += videoId; return refundResult }
    override suspend fun cancelVideo(videoId: String): com.videomk.app.core.CancelResult {
        cancelCalls += videoId
        if (cancelResult is com.videomk.app.core.CancelResult.Cancelled) videos = videos.map { if (it.id == videoId) it.copy(status = com.videomk.app.core.VideoStatus.Cancelled) else it }
        return cancelResult
    }
    /** R196: the server says the next Create is the person's first video; the one-tap second video answers [followUpResult] or throws [followUpError]. */
    var startedIsFirst = false
    var followUpError: Exception? = null
    var followUpId = "second-video"
    val followUpCalls = mutableListOf<String>()
    override suspend fun startVideo(prompt: String, clientRequestId: String, options: CreateOptions, media: List<String>, mediaMeta: kotlinx.serialization.json.JsonObject?, libraryMedia: List<String>, brief: kotlinx.serialization.json.JsonObject?, deck: String?, dictationIds: List<String>, clipIds: List<String>, libraryChoices: Map<String, com.videomk.app.core.LibraryChoice>, priceToken: String?): com.videomk.app.core.StartedVideo {
        priceTokens += priceToken
        return com.videomk.app.core.StartedVideo(startGeneration(prompt, clientRequestId, options, media, mediaMeta, libraryMedia, brief, deck), firstVideo = startedIsFirst)
    }
    /** R249: the `price_token` of every start, in order (null when none was sent). */
    val priceTokens = mutableListOf<String?>()
    override suspend fun startFollowUp(videoId: String): com.videomk.app.core.StartedVideo {
        followUpCalls += videoId; followUpError?.let { throw it }
        return com.videomk.app.core.StartedVideo(followUpId)
    }
    override suspend fun playback(videoId: String) = PlaybackInfo("https://example.com/$videoId.mp4", null)
    override suspend fun editorSnapshot(videoId: String): EditorSnapshot = if (snapshots.size > 1) snapshots.removeFirst() else snapshots.firstOrNull() ?: throw ApiError.Server
    override suspend fun applyEdits(videoId: String, baseRev: Int, ops: List<EditOp>, mode: RenderMode): Int {
        editCalls += Triple(baseRev, ops, mode)
        editError?.let { throw it }
        return baseRev + 1
    }
}
