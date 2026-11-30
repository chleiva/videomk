package com.videomk.app.core

import kotlinx.coroutines.CancellationException
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.HttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

/**
 * The long-video API (stack `videomk-<stage>-lv`; contract docs/LONG_VIDEO_CLIENT_CONTRACT_2026-11-29.md). Every call throws [LvException] with an [LvError]: nothing else leaves this interface
 * (a cancelled coroutine excepted). The person is the token's `sub`: there is NO user id in the path.
 */
interface LongVideoApi {
    /** Free, as often as wanted. Before any upload each video is its [LvFacts]; after it, [quoteUploaded]. At most 4 videos. */
    suspend fun quote(videos: List<LvFacts>, targetSeconds: Int? = null): LvQuote
    suspend fun quoteUploaded(videos: List<LvQuoteUpload>, targetSeconds: Int? = null): LvQuote
    suspend fun uploadSlot(sizeBytes: Long, contentType: String, multipart: Boolean): LvSlot
    suspend fun partUrls(uploadId: String, partNumbers: List<Int>): List<LvPartUrl>
    suspend fun completeUpload(uploadId: String, parts: List<LvDonePart>): LvUploaded
    /** 202 with the job, or 200 with `duplicate: true` and the first job (the same `client_request_id`): both are a success. */
    suspend fun start(request: LvStartRequest): LvJob
    suspend fun job(id: String): LvJob
    suspend fun list(limit: Int = 20, cursor: String? = null): LvListPage
    suspend fun cancel(id: String, deleteOriginals: Boolean = false): LvJob
    suspend fun resume(id: String): LvJob
}

/** One uploaded video of a quote taken after the upload: the server reads the real length and size from the file. */
data class LvQuoteUpload(val uploadId: String, val trim: LvTrim? = null, val libraryItemId: String? = null)

class HttpLongVideoApi(
    private val base: HttpUrl,
    private val auth: AuthorizationProviding,
    private val http: OkHttpClient = defaultHttpClient(),
    private val appVersion: String = "0",
    private val locale: () -> String = { Txt.localeTag },
    private val timeZone: () -> String = { java.util.TimeZone.getDefault().id },
    private val region: () -> String? = { java.util.Locale.getDefault().country.takeIf { it.isNotEmpty() } },
    private val callTimeoutSeconds: Long = 60,
) : LongVideoApi {

    override suspend fun quote(videos: List<LvFacts>, targetSeconds: Int?): LvQuote = parsed(LvQuote::fromJson, call("POST", listOf("long-videos", "quote"), quoteBody(JsonArray(videos.map { it.toQuoteJson() }), targetSeconds)))

    override suspend fun quoteUploaded(videos: List<LvQuoteUpload>, targetSeconds: Int?): LvQuote =
        parsed(LvQuote::fromJson, call("POST", listOf("long-videos", "quote"), quoteBody(JsonArray(videos.map { v -> buildJsonObject { if (v.libraryItemId != null) put("library_item_id", v.libraryItemId) else put("upload_id", v.uploadId); v.trim?.let { put("trim", it.toJson()) } } }), targetSeconds)))

    private fun quoteBody(videos: JsonArray, targetSeconds: Int?): JsonObject = buildJsonObject {
        put("videos", videos)
        targetSeconds?.let { put("target_seconds", it.coerceIn(1, 3600)) }
    }

    override suspend fun uploadSlot(sizeBytes: Long, contentType: String, multipart: Boolean): LvSlot =
        parsed(LvSlot::fromJson, call("POST", listOf("long-videos", "upload-slot"), buildJsonObject { put("size_bytes", sizeBytes); put("content_type", contentType); if (multipart) put("multipart", true) }))

    override suspend fun partUrls(uploadId: String, partNumbers: List<Int>): List<LvPartUrl> {
        val o = call("POST", listOf("long-videos", "upload-slot", "parts"), buildJsonObject { put("upload_id", uploadId); put("part_numbers", JsonArray(partNumbers.map { JsonPrimitive(it) })) })
        return o.arr("urls")?.mapNotNull { e -> e.asObject()?.let { u -> val n = u.int("part_number"); val url = u.str("url"); if (n != null && url != null) LvPartUrl(n, url) else null } } ?: throw LvException(LvError.Server())
    }

    override suspend fun completeUpload(uploadId: String, parts: List<LvDonePart>): LvUploaded {
        val o = call("POST", listOf("long-videos", "upload-slot", "complete"), buildJsonObject {
            put("upload_id", uploadId)
            put("parts", JsonArray(parts.map { p -> buildJsonObject { put("part_number", p.partNumber); put("etag", p.etag) } }))
        })
        return LvUploaded(o.str("upload_id") ?: uploadId, o.num("size_bytes")?.toLong(), o.int("kept_days"))
    }

    override suspend fun start(request: LvStartRequest): LvJob = parsed(LvJob::fromJson, call("POST", listOf("long-videos"), request.toJson(), extraHeaders = mapOf("Idempotency-Key" to request.clientRequestId)))

    override suspend fun job(id: String): LvJob = parsed(LvJob::fromJson, call("GET", listOf("long-videos", id)))

    override suspend fun list(limit: Int, cursor: String?): LvListPage =
        parsed(LvListPage::fromJson, call("GET", listOf("long-videos"), query = listOfNotNull("limit" to limit.coerceIn(1, 50).toString(), cursor?.let { "cursor" to it })))

    override suspend fun cancel(id: String, deleteOriginals: Boolean): LvJob =
        parsed(LvJob::fromJson, call("POST", listOf("long-videos", id, "cancel"), buildJsonObject { if (deleteOriginals) put("delete_originals", true) }))

    override suspend fun resume(id: String): LvJob = parsed(LvJob::fromJson, call("POST", listOf("long-videos", id, "resume"), JsonObject(emptyMap())))

    /** An answer that is not what the contract says is ours (a server problem), never a raw exception. */
    private fun <T> parsed(read: (JsonObject) -> T, o: JsonObject): T = try { read(o) } catch (e: ApiError) { throw LvException(LvError.Server()) }

    // ---- plumbing: one call, one forced token refresh after a 401, every failure an LvException

    private class Answer(val code: Int, val text: String, val retryAfter: Int?)

    private suspend fun call(method: String, path: List<String>, body: JsonObject? = null, query: List<Pair<String, String>> = emptyList(), extraHeaders: Map<String, String> = emptyMap()): JsonObject {
        val a = try { auth.authorization() } catch (e: CancellationException) { throw e } catch (e: Exception) { throw LvException(LvError.of(e)) }
        var answer = once(a, method, path, body, query, extraHeaders)
        if (answer.code == 401) {
            val fresh = try { auth.reauthorized(a) } catch (e: CancellationException) { throw e } catch (e: Exception) { null }
            if (fresh != null) answer = once(fresh, method, path, body, query, extraHeaders)
        }
        if (answer.code in 200..299) return if (answer.text.isBlank()) JsonObject(emptyMap()) else try { parseObject(answer.text) } catch (e: ApiError) { throw LvException(LvError.Server()) }
        throw LvException(LvError.of(answer.code, answer.text, answer.retryAfter))
    }

    private suspend fun once(a: Authorization, method: String, path: List<String>, body: JsonObject?, query: List<Pair<String, String>>, extraHeaders: Map<String, String>): Answer {
        val url = base.newBuilder().also { b -> path.forEach { b.addPathSegment(it) }; query.forEach { (k, v) -> b.addQueryParameter(k, v) } }.build()
        val rb = Request.Builder().url(url)
            .header("Authorization", "Bearer ${a.idToken}").header("X-Platform", "android").header("X-App-Version", appVersion)
            .header("X-Locale", locale()).header("X-Timezone", timeZone())
        region()?.takeIf { it.length == 2 }?.let { rb.header("X-Region", it.uppercase()) }
        extraHeaders.forEach { (k, v) -> rb.header(k, v) }
        rb.method(method, if (method == "GET") null else (body ?: JsonObject(emptyMap())).toString().toRequestBody("application/json".toMediaType()))
        return try {
            http.newBuilder().callTimeout(callTimeoutSeconds, TimeUnit.SECONDS).build().newCall(rb.build()).await().use { r ->
                Answer(r.code, try { r.body.string() } catch (e: IOException) { throw LvException(LvError.Network) }, r.header("Retry-After")?.trim()?.toIntOrNull())
            }
        } catch (e: CancellationException) { throw e } catch (e: LvException) { throw e } catch (e: IOException) { throw LvException(LvError.Network) }
    }
}
