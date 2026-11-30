package com.videomk.app

import com.videomk.app.core.*

/** Shared fakes of the slice C tests: an API that answers from lambdas and logs every call, a memory store, a fake storage uploader, a scheduler that records. No network, no spend. */
open class FakeLvApi : LongVideoApi {
    val log = mutableListOf<String>()
    var partSize = 10L
    var slotN = 0
    val slots = mutableListOf<Triple<Long, String, Boolean>>()
    val partCalls = mutableListOf<List<Int>>()
    val completes = mutableListOf<List<LvDonePart>>()
    val quotes = mutableListOf<List<LvQuoteUpload>>()
    val starts = mutableListOf<LvStartRequest>()
    val cancels = mutableListOf<Pair<String, Boolean>>()
    var slotFn: (Int) -> LvSlot = { n -> LvSlot("up$n.mp4", null, emptyMap(), partSize, null, 50, 20_000_000_000L, 7) }
    var partsFn: (String, List<Int>) -> List<LvPartUrl> = { id, nums -> nums.map { LvPartUrl(it, "https://s3.test/$id/$it") } }
    var completeFn: (String, List<LvDonePart>) -> LvUploaded = { id, _ -> LvUploaded(id, null, 7) }
    var quoteFn: (List<LvQuoteUpload>) -> LvQuote = { quote(24) }
    var startFn: (LvStartRequest) -> LvJob = { LvJob.fromJson(LvFixtures.obj("job_queued.json")) }
    var jobFn: (String) -> LvJob = { LvJob.fromJson(LvFixtures.obj("job_queued.json")) }
    var listFn: (Int, String?) -> LvListPage = { _, _ -> LvListPage(emptyList(), null, 20) }
    var cancelFn: (String, Boolean) -> LvJob = { _, _ -> LvJob.fromJson(LvFixtures.obj("job_cancelled.json")) }
    var resumeFn: (String) -> LvJob = { LvJob.fromJson(LvFixtures.obj("job_queued.json")) }

    override suspend fun quote(videos: List<LvFacts>, targetSeconds: Int?): LvQuote = quote(24)
    override suspend fun quoteUploaded(videos: List<LvQuoteUpload>, targetSeconds: Int?): LvQuote { log += "quote"; quotes += videos; return quoteFn(videos) }
    override suspend fun uploadSlot(sizeBytes: Long, contentType: String, multipart: Boolean): LvSlot { log += "slot"; slots += Triple(sizeBytes, contentType, multipart); return slotFn(++slotN) }
    override suspend fun partUrls(uploadId: String, partNumbers: List<Int>): List<LvPartUrl> { log += "parts"; partCalls += partNumbers; return partsFn(uploadId, partNumbers) }
    override suspend fun completeUpload(uploadId: String, parts: List<LvDonePart>): LvUploaded { log += "complete"; completes += parts; return completeFn(uploadId, parts) }
    override suspend fun start(request: LvStartRequest): LvJob { log += "start"; starts += request; return startFn(request) }
    override suspend fun job(id: String): LvJob { log += "job"; return jobFn(id) }
    override suspend fun list(limit: Int, cursor: String?): LvListPage { log += "list"; return listFn(limit, cursor) }
    override suspend fun cancel(id: String, deleteOriginals: Boolean): LvJob { log += "cancel"; cancels += id to deleteOriginals; return cancelFn(id, deleteOriginals) }
    override suspend fun resume(id: String): LvJob { log += "resume"; return resumeFn(id) }

    companion object {
        fun quote(credits: Int, ok: Boolean = true, enough: Boolean? = null) = LvQuote(credits, emptyList(), ok, emptyList(), "pro", 30.0, 31.5, 100, false, enough, 260, 390, null, false)
    }
}

class MemoryLvStore : LvRequestStore {
    val map = LinkedHashMap<String, LvRequest>()
    @Synchronized override fun all(): List<LvRequest> = map.values.map { LvRequest.fromJson(it.toJson())!! }.sortedBy { it.createdAt }   // through the saved form, as a restart reads it
    @Synchronized override fun save(r: LvRequest) { map[r.id] = LvRequest.fromJson(r.toJson())!! }
    @Synchronized override fun delete(id: String) { map.remove(id) }
}

class FakeSource(override val length: Long) : RawSource { override fun open(offset: Long): java.io.InputStream = java.io.ByteArrayInputStream(ByteArray(0)) }

class FakeStorage : RawUploader {
    val puts = mutableListOf<Triple<String, Long, Long>>()
    val posts = mutableListOf<String>()
    var failWith: ((Int) -> Throwable?)? = null
    var onPut: (Int) -> Unit = {}
    override suspend fun post(url: String, fields: Map<String, String>, contentType: String, source: RawSource, progress: (Long) -> Unit) { posts += url }
    override suspend fun putPart(url: String, source: RawSource, offset: Long, length: Long, progress: (Long) -> Unit): String {
        val n = url.substringAfterLast('/').toInt()
        failWith?.invoke(puts.size + 1)?.let { throw it }
        puts += Triple(url, offset, length); onPut(n); progress(length)
        return "etag-$n"
    }
}

class RecordingScheduler : LvScheduler {
    data class Plan(val id: String, val delayMs: Long, val expedited: Boolean, val fromWorker: Boolean, val unmetered: Boolean)
    val plans = mutableListOf<Plan>(); val cancelled = mutableListOf<String>(); val notifies = mutableListOf<Pair<String, Long>>(); val notifyCancelled = mutableListOf<String>()
    override fun schedule(id: String, delayMillis: Long, expedited: Boolean, fromWorker: Boolean, unmetered: Boolean) { plans += Plan(id, delayMillis, expedited, fromWorker, unmetered) }
    override fun cancel(id: String) { cancelled += id }
    override fun scheduleNotify(jobId: String, delayMillis: Long) { notifies += jobId to delayMillis }
    override fun cancelNotify(jobId: String) { notifyCancelled += jobId }
}

fun lvVideo(id: String, upload: String? = null, trim: LvTrim? = null, size: Long = 25L, name: String = "$id.mp4") =
    LvQueuedVideo(id, "content://media/$id", name, size, LvFacts(7200.0, 1920, 1080, "h264", null, true, size), trim, upload, mime = "video/mp4")

fun lvRequest(videos: List<LvQueuedVideo> = listOf(lvVideo("a")), shown: Int? = 24, state: LvQueueState = LvQueueState.Uploading, wifiOnly: Boolean = false, id: String = "lv-11111111-2222-3333-4444-555555555555") =
    LvRequest(id, 1_000L, "me@example.com", videos, "The key decisions", null, null, false, shown, state, wifiOnly = wifiOnly)
