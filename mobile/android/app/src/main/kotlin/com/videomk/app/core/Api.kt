package com.videomk.app.core

import com.videomk.app.R
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.Call
import okhttp3.Callback
import okhttp3.HttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import java.io.IOException
import java.util.concurrent.TimeUnit
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/** The answer to "Try again" on a video that did not finish (docs/CREATE_API.md, "Retry a video"). */
/** The answer to "Cancel video" on a video that is being made. */
sealed interface CancelResult {
    /** Stopped; [refunded] credits are back in the wallet (0 on a repeated call). */
    data class Cancelled(val refunded: Int) : CancelResult
    /** It is not being made any more (it finished or failed meanwhile): the list says what it is now. */
    data class NotCancellable(val message: String) : CancelResult
    /** An older server without the route. */
    data object Unsupported : CancelResult
}

sealed interface RetryResult {
    /** The SAME video is making again with everything it was made with; [photos] is how many photos it carries, [unusable] how many of the original ones could not be used. */
    data class Started(val photos: Int?, val unusable: Int) : RetryResult
    data object AlreadyRunning : RetryResult
    /** An older server without the route: the caller must NOT rebuild the request from the phone (that would drop the attachments). */
    data object Unsupported : RetryResult
    data class Refused(val code: String, val message: String) : RetryResult
}

/** Runs the call without blocking a thread and cancels it with the coroutine. */
suspend fun Call.await(): Response = suspendCancellableCoroutine { cont ->
    cont.invokeOnCancellation { runCatching { cancel() } }
    enqueue(object : Callback {
        override fun onFailure(call: Call, e: IOException) { if (cont.isActive) cont.resumeWithException(e) }
        override fun onResponse(call: Call, response: Response) { if (cont.isActive) cont.resume(response) else response.close() }
    })
}

fun defaultHttpClient(): OkHttpClient = OkHttpClient.Builder()
    .connectTimeout(20, TimeUnit.SECONDS)
    .readTimeout(30, TimeUnit.SECONDS)
    .writeTimeout(120, TimeUnit.SECONDS)
    .build()

/**
 * Every endpoint of the VideoMK API. [region] is the device's region setting (ISO country code); the server uses it only to pick a default
 * voice accent. [timeZone] says where the user's day ends, for the daily free credits.
 */
class ApiClient(
    private val config: AppConfig,
    private val auth: AuthorizationProviding,
    private val http: OkHttpClient = defaultHttpClient(),
    private val appVersion: String = "0",
    private val region: () -> String? = { java.util.Locale.getDefault().country.takeIf { it.isNotEmpty() } },
    private val timeZone: () -> String = { java.util.TimeZone.getDefault().id },
    /** `en` or `es`, the effective app language (docs/I18N.md): the server answers its messages, capability labels and notes in it. */
    private val locale: () -> String = { Txt.localeTag },
) : AccountApi, FeedbackApi, DictationService {
    suspend fun requestUploads(count: Int): List<UploadSlot> {
        val body = buildJsonObject { put("count", count) }
        val o = send("POST", listOf("uploads"), body = body)
        return o.arr("uploads")?.map { UploadSlot.fromJson(it.asObject() ?: throw ApiError.Server) } ?: throw ApiError.Server
    }

    suspend fun wallet(): WalletInfo = WalletInfo.fromJson(send("GET", listOf("wallet")))

    suspend fun listVideos(): List<VideoItem> {
        val o = send("GET", listOf("videos"))
        return o.arr("items")?.mapNotNull { e -> e.asObject()?.let { runCatching { VideoItem.fromJson(it) }.getOrNull() } } ?: throw ApiError.Server
    }

    /** A presigned MP4 URL. Throws [ApiError.NotReady] (with the current status) while the video is still being made. */
    suspend fun playback(videoId: String): PlaybackInfo {
        val o = send("GET", listOf("videos", videoId))
        return PlaybackInfo(o.requireString("url"), o.str("description"))
    }

    /** [clientRequestId] makes a retry of the same attempt idempotent (no double charge, no second video). */
    suspend fun startGeneration(prompt: String, clientRequestId: String, options: CreateOptions = CreateOptions(), media: List<String> = emptyList(), mediaMeta: JsonObject? = null, libraryMedia: List<String> = emptyList(), brief: JsonObject? = null, deck: String? = null): String =
        startVideo(prompt, clientRequestId, options, media, mediaMeta, libraryMedia, brief, deck).videoId

    /** The same call with everything its answer says: the video, and (optional) the look it gets and one sentence when the look had to be adapted. */
    suspend fun startVideo(prompt: String, clientRequestId: String, options: CreateOptions = CreateOptions(), media: List<String> = emptyList(), mediaMeta: JsonObject? = null, libraryMedia: List<String> = emptyList(), brief: JsonObject? = null, deck: String? = null, dictationIds: List<String> = emptyList(), clipIds: List<String> = emptyList(), libraryChoices: Map<String, LibraryChoice> = emptyMap()): StartedVideo {
        val body = buildJsonObject {
            // a presentation needs no description: an empty one is simply not sent (the server then uses its short default)
            // a background wish is asked for in words: the server's own phrase goes at the end of the description (docs/CREATE_API.md "Looks")
            val text = Brief.normalized(listOfNotNull(prompt, options.backgroundWish?.takeIf { deck == null && media.isEmpty() && libraryMedia.isEmpty() }).joinToString(" ")).take(Brief.MAX_LENGTH)
            if (deck == null || text.isNotEmpty()) put("prompt", text)
            deck?.let { put("deck", it) }
            put("client_request_id", clientRequestId)
            // a presentation made at its suggested length sends no length: the server charges exactly the suggestion it showed
            if (deck == null || !options.useSuggestedLength) put("target_minutes", options.minutes)
            if (media.isNotEmpty()) put("media", JsonArray(media.map { JsonPrimitive(it) }))
            if (libraryMedia.isNotEmpty()) {
                put("library_media", LibraryMediaRequests.json(libraryMedia, libraryChoices))
                put("prepare_after_create", true)   // R192: the server prepares a My media video AFTER it has accepted this request (an older server ignores the field and answers 409 for one it has not prepared)
            }
            if (media.isNotEmpty() && mediaMeta != null) put("media_meta", mediaMeta)
            options.look?.let { put("theme", it.wire) }
            if (!options.captions) put("captions", false)   // on is the server default: only the choice to turn them off is sent
            // creation options: absent means today's behaviour, so only choices away from the defaults are sent
            if (options.platform != "other") put("platform", options.platform)
            if (options.aspect != "16:9") put("aspect", options.aspect)
            if (options.resolution != "1080p") put("resolution", options.resolution)
            if (options.language != "auto") put("language", options.language)
            if (options.style != "auto" && options.lookChoice.isAuto) put("style", options.style)   // a chosen look replaces the older style wish
            options.lookChoice.putInto(this)   // look, cast, extras (docs/CREATE_API.md "Video look"): nothing at all for Auto, so an older server sees no new key
            options.watermarkMode?.let { mode -> put("watermark", buildJsonObject { put("mode", mode); if (mode == "videomk") options.watermarkPresence?.let { put("presence", it) } }) }
            brief?.let { put("brief", it) }
            // every better dictation that produced text for this brief: the server adds its cost to the video (docs/SPEECH_TO_TEXT_2026-11-28.md section 10)
            // the person's own ready video clips (docs/VIDEO_UPLOAD_2026-11-28.md): ids only, ready ones only, never more than the plan's clips per video (the server checks)
            if (clipIds.isNotEmpty()) put("video_assets", ClipRequests.assetsJson(clipIds))
            if (dictationIds.isNotEmpty()) put("dictation_ids", JsonArray(dictationIds.take(DictationIds.MAXIMUM).map { JsonPrimitive(it) }))
        }
        return StartedVideo.fromJson(send("POST", listOf("videos", "generate"), body = body, deck = deck != null))
    }

    /** POST /users/{id}/dictation. Never throws (but for a cancelled coroutine): every failure is a typed result and the caller falls back to the native text. The audio is never logged. */
    override suspend fun dictate(clip: DictationClip): DictateResult {
        val (code, text) = try { authed("POST", listOf("dictation"), clip.body(), callTimeoutSeconds = 90) }
        catch (e: CancellationException) { throw e }
        catch (e: ApiError.Network) { return DictateResult.Failure(BetterFailure.Network) }
        catch (e: AuthException) { return DictateResult.Failure(if (e.kind == AuthException.Kind.Network) BetterFailure.Network else BetterFailure.Auth) }
        catch (e: Exception) { return DictateResult.Failure(BetterFailure.Failed) }
        if (code in 200..299) DictationAnswer.fromJson(runCatching { parseObject(text) }.getOrNull())?.let { return DictateResult.Success(it) }
        return DictateResult.Failure(BetterFailure.from(code, text))
    }

    /** "Try again": the same video starts again on the server with every photo, option, language and watermark it had. Nothing is resent from the phone. */
    suspend fun retryVideo(videoId: String): RetryResult {
        val (code, text) = authed("POST", listOf("videos", videoId, "retry"))
        val o = runCatching { parseObject(text) }.getOrNull()
        return when (code) {
            202 -> RetryResult.Started(o?.int("photos"), o?.int("photos_unusable") ?: 0)
            200 -> RetryResult.AlreadyRunning
            401 -> throw ApiError.Unauthorized
            402 -> throw ApiError.InsufficientCredits(o?.int("balance") ?: 0, o?.int("needed") ?: 1)
            429 -> throw ApiError.Quota(o?.str("message") ?: Txt.s(R.string.err_daily_limit))
            403, 404 -> if (o?.str("code") == null) RetryResult.Unsupported else RetryResult.Refused(o.str("code") ?: "not_found", o.str("message") ?: Txt.s(R.string.err_server))   // no code: API Gateway's own answer for a route the server does not have
            400, 409 -> RetryResult.Refused(o?.str("code") ?: "refused", o?.str("message") ?: Txt.s(R.string.err_server))
            else -> throw ApiError.Server
        }
    }

    /** "Continue from where it stopped": the SAME failed video goes on with what is already made (plan, speech, scenes). Never charged, nothing sent from the phone. */
    suspend fun resumeVideo(videoId: String): ResumeResult {
        val (code, text) = authed("POST", listOf("videos", videoId, "resume"))
        return ResumeRules.result(code, text)
    }

    /**
     * Stops a video that is being made; the credits of this attempt come back (docs/CREATE_API.md "Cancel a video"). A second call answers the same with 0 refunded.
     * `try_again` (the video moved between two steps while we asked) is sent once more by itself.
     */
    suspend fun cancelVideo(videoId: String): CancelResult {
        repeat(2) { attempt ->
            val (code, text) = authed("POST", listOf("videos", videoId, "cancel"))
            val o = runCatching { parseObject(text) }.getOrNull()
            when (code) {
                200 -> return CancelResult.Cancelled(o?.int("refunded") ?: 0)
                401 -> throw ApiError.Unauthorized
                409 -> if (o?.str("code") == "try_again" && attempt == 0) Unit else return CancelResult.NotCancellable(o?.str("message") ?: Txt.s(R.string.err_server))
                403, 404, 405 -> return if (o?.str("code") == "not_found") CancelResult.NotCancellable(o.str("message") ?: Txt.s(R.string.err_not_found)) else CancelResult.Unsupported
                else -> throw ApiError.Server
            }
        }
        throw ApiError.Server
    }

    /** The public showcase (`GET /gallery`, no token): videos made with the product, for an account that cannot create right now. An empty list is a valid answer. */
    suspend fun gallery(): List<GalleryVideo> {
        val rb = Request.Builder().url(config.apiBase.newBuilder().addPathSegment("gallery").build())
            .header("X-Platform", "android").header("X-App-Version", appVersion).header("X-Locale", locale()).header("X-Timezone", timeZone()).get()
        val response = try { http.newBuilder().callTimeout(30, TimeUnit.SECONDS).build().newCall(rb.build()).await() } catch (e: CancellationException) { throw e } catch (e: IOException) { throw ApiError.Network }
        return response.use { r -> if (r.code !in 200..299) emptyList() else runCatching { GalleryVideo.listFromJson(parseObject(r.body.string())) }.getOrDefault(emptyList()) }
    }

    /** Removes a video from the list and the server: one that did not finish, or (since 2026-11-27) a finished one. There is no bin on the server: the app's own "Undo" waits before it calls this. False: an older server without the route. */
    suspend fun deleteVideo(videoId: String): Boolean {
        val (code, text) = authed("DELETE", listOf("videos", videoId))
        val o = runCatching { parseObject(text) }.getOrNull()
        return when (code) {
            200, 204 -> true
            401 -> throw ApiError.Unauthorized
            404 -> o?.str("code") == "not_found"   // already gone is fine; no code: an older server
            403 -> false
            409 -> throw ApiError.Conflict(o?.str("message") ?: Txt.s(R.string.err_server))
            else -> throw ApiError.Server
        }
    }

    // presentations (docs/CREATE_API.md, "Making a video from a presentation deck")

    /** A call under `/users/{me}/decks`. Server refusals come as [ApiError.Deck] with their stable code. */
    suspend fun deck(method: String, path: List<String> = emptyList(), body: JsonObject? = null): JsonObject =
        send(method, listOf("decks") + path, body, deck = true)

    // create: capabilities and the request check

    /** What the app may offer. Throws [ApiError.NotFound] when the server does not have the endpoint yet (the caller falls back to 16:9 and 1080p). */
    suspend fun capabilities(): JsonObject = send("GET", listOf("capabilities"), soft = true)

    /** The request check (nothing is charged). Statuses come back in the body; a paused account is [ApiError.Paused]. */
    suspend fun brief(body: JsonObject): JsonObject = send("POST", listOf("videos", "brief"), body = body, soft = true)

    // editor

    suspend fun editorSnapshot(videoId: String): EditorSnapshot =
        EditorSnapshot.fromJson(send("GET", listOf("videos", videoId, "plan"), conflictIsEdit = true))

    /** Returns the new revision. Throws [ApiError.Conflict] when the base revision is stale or a render is running. */
    suspend fun applyEdits(videoId: String, baseRev: Int, ops: List<EditOp>, mode: RenderMode): Int {
        val body = buildJsonObject {
            put("base_rev", baseRev)
            put("ops", JsonArray(ops.map { it.json }))
            put("mode", mode.wire)
        }
        return send("POST", listOf("videos", videoId, "edits"), body = body, conflictIsEdit = true).requireInt("rev")
    }

    /** `POST /users/{me}/feedback` (docs/FEEDBACK.md): 202 `{"ok":true}`, 400 invalid, 429 rate limited. Never throws: every outcome is a [FeedbackResult]. */
    override suspend fun sendFeedback(text: String, kind: FeedbackKind?, context: FeedbackContext): FeedbackResult {
        val body = buildJsonObject {
            put("text", FeedbackRules.clean(text))
            if (kind != null) put("kind", kind.wire)
            put("app", "android"); put("version", appVersion); put("locale", locale()); put("context", context.wire)
        }
        return try { send("POST", listOf("feedback"), body = body); FeedbackResult.Sent }
        catch (e: CancellationException) { throw e }
        catch (e: ApiError) { when (e) { ApiError.Network -> FeedbackResult.Offline; is ApiError.Quota, is ApiError.Paused -> FeedbackResult.RateLimited; is ApiError.Invalid, is ApiError.Blocked -> FeedbackResult.Invalid; else -> FeedbackResult.Failed } }
        catch (e: AuthException) { FeedbackResult.Failed }
        catch (e: Exception) { FeedbackResult.Failed }
    }

    // account deletion (docs/ACCOUNT_DELETION.md): both calls take the token and its own `sub` from the caller, so a re-authenticated token is used as it is

    override suspend fun deleteAccount(idToken: String, sub: String): AccountDeleteResult {
        val (code, text) = try { raw("POST", listOf("account", "delete"), idToken, sub, buildJsonObject { put("confirm", "DELETE") }) } catch (e: IOException) { return AccountDeleteResult.Offline }
        val o = runCatching { parseObject(text) }.getOrNull()
        return when (code) {
            in 200..299 -> AccountDeleteResult.Accepted(AppleRevoke.fromWire(o?.str("apple")))
            401 -> if (o?.str("code") == "reauth_required") AccountDeleteResult.ReauthRequired else AccountDeleteResult.Unauthorized
            403 -> AccountDeleteResult.Forbidden
            400 -> AccountDeleteResult.Rejected
            else -> AccountDeleteResult.ServerError
        }
    }

    override suspend fun appleRevokeUrl(idToken: String, sub: String): String? {
        val (code, text) = try { raw("POST", listOf("account", "apple-revoke"), idToken, sub, buildJsonObject { put("return", "app") }) } catch (e: IOException) { return null }
        if (code !in 200..299) return null
        return runCatching { parseObject(text).str("authorize_url") }.getOrNull()?.takeIf { AppleRevokeLink.isAcceptable(it) }
    }

    /** A call whose status the caller reads itself, with the session's token. A 401 gets one forced token refresh and one more try (see [send]). */
    private suspend fun authed(method: String, path: List<String>, body: JsonObject = JsonObject(emptyMap()), callTimeoutSeconds: Long = 30): Pair<Int, String> {
        val a = auth.authorization()
        val first = try { raw(method, path, a.idToken, a.userId, body, callTimeoutSeconds) } catch (e: IOException) { throw ApiError.Network }
        if (first.first != 401) return first
        val fresh = auth.reauthorized(a) ?: return first
        return try { raw(method, path, fresh.idToken, fresh.userId, body, callTimeoutSeconds) } catch (e: IOException) { throw ApiError.Network }
    }

    /** One request with the caller's token. Never logs; throws [IOException] for any network problem (including a timeout). */
    private suspend fun raw(method: String, path: List<String>, idToken: String, sub: String, body: JsonObject, callTimeoutSeconds: Long = 30): Pair<Int, String> {
        val url = config.apiBase.newBuilder().addPathSegment("users").addPathSegment(sub).also { b -> path.forEach { b.addPathSegment(it) } }.build()
        val rb = Request.Builder().url(url)
            .header("Authorization", "Bearer $idToken")
            .header("X-Platform", "android")
            .header("X-App-Version", appVersion)
            .header("X-Locale", locale())
            .header("X-Timezone", timeZone())
            .method(method, body.toString().toRequestBody("application/json".toMediaType()))
        val response = try { http.newBuilder().callTimeout(callTimeoutSeconds, TimeUnit.SECONDS).build().newCall(rb.build()).await() } catch (e: CancellationException) { throw e }
        return response.use { r -> r.code to r.body.string() }
    }

    // plumbing

    /** A My media call: `/users/{me}/library/...`, with the library's own error mapping (402 storage_full, 404 not found, 413, 429). */
    suspend fun library(method: String, path: List<String>, body: JsonObject? = null, query: List<Pair<String, String>> = emptyList()): JsonObject =
        send(method, listOf("library") + path, body, query = query, library = true)

    /** The same client, pointed at another API base (the video clips live in their own API: `capabilities.video_upload.api_url`). Same token, same headers. */
    fun forBase(base: HttpUrl): ApiClient = ApiClient(config.copy(apiBase = base), auth, http, appVersion, region, timeZone, locale)

    /** A video clip call: `/users/{me}/...` on this base; every refusal is a [ClipRefusal] with the server's stable `code`. */
    suspend fun clips(method: String, path: List<String>, body: JsonObject? = null): JsonObject = send(method, path, body, clip = true)

    /** The server said 401 to the first try of a call: the token is refreshed once and the call sent again before the session is given up. */
    private class TokenRejected : Exception()

    /**
     * Every JSON call. A 401 does not end the session at once: a phone back from sleep can hold a token its own clock still believes in, so the token is
     * refreshed (forced) and the call tried once more; only a second 401 is [ApiError.Unauthorized].
     */
    private suspend fun send(method: String, path: List<String>, body: JsonObject? = null, conflictIsEdit: Boolean = false, query: List<Pair<String, String>> = emptyList(), library: Boolean = false, soft: Boolean = false, deck: Boolean = false, clip: Boolean = false): JsonObject {
        val a = auth.authorization()
        return try { sendOnce(a, true, method, path, body, conflictIsEdit, query, library, soft, deck, clip) } catch (e: TokenRejected) {
            val fresh = auth.reauthorized(a) ?: throw ApiError.Unauthorized
            sendOnce(fresh, false, method, path, body, conflictIsEdit, query, library, soft, deck, clip)
        }
    }

    private suspend fun sendOnce(a: Authorization, first: Boolean, method: String, path: List<String>, body: JsonObject?, conflictIsEdit: Boolean, query: List<Pair<String, String>>, library: Boolean, soft: Boolean, deck: Boolean, clip: Boolean = false): JsonObject {
        val url: HttpUrl = config.apiBase.newBuilder().addPathSegment("users").addPathSegment(a.userId).also { b -> path.forEach { b.addPathSegment(it) }; query.forEach { (k, v) -> b.addQueryParameter(k, v) } }.build()
        val rb = Request.Builder().url(url)
            .header("Authorization", "Bearer ${a.idToken}")
            .header("X-Platform", "android")
            .header("X-App-Version", appVersion)
            .header("X-Locale", locale())
            .header("X-Timezone", timeZone())   // where the user's day ends, for the daily free credits
        region()?.takeIf { it.length == 2 }?.let { rb.header("X-Region", it.uppercase()) }
        val requestBody: RequestBody? = (body ?: if (method == "POST") JsonObject(emptyMap()) else null)?.let { it.toString().toRequestBody("application/json".toMediaType()) }
        rb.method(method, requestBody)

        val response = try {
            http.newBuilder().callTimeout(60, TimeUnit.SECONDS).build().newCall(rb.build()).await()
        } catch (e: CancellationException) { throw e } catch (e: IOException) { throw ApiError.Network }
        response.use { r ->
            val text = try { r.body.string() } catch (e: IOException) { throw ApiError.Network }
            if (clip && r.code !in 200..299 && r.code != 401) {
                val o = runCatching { parseObject(text) }.getOrNull()
                // the account's safety pause carries `status: paused` (same answer as video creation); every other refusal carries a `code`
                throw ClipRefusal(r.code, o?.str("code"), o?.str("message")?.takeIf { it.isNotBlank() }, o?.bool("can_upgrade") ?: false, o?.str("status") == "paused")
            }
            when (r.code) {
                in 200..299 -> return if (text.isBlank()) JsonObject(emptyMap()) else parseObject(text)
                401 -> if (first) throw TokenRejected() else throw ApiError.Unauthorized
                // a 403 with a code is a refusal the person can read (a plan limit, free videos not available): never the end of the session
                403 -> planRefusal(text)?.let { throw it } ?: if (soft) throw ApiError.NotFound else throw ApiError.Unauthorized
                404 -> if (deck) throw ApiError.Deck(codeOf(text) ?: "unavailable", message(text) ?: "") else if (library || soft) throw ApiError.NotFound else throw ApiError.Server
                413 -> if (library) throw ApiError.Invalid(Txt.s(R.string.err_photo_too_large)) else throw ApiError.Server
                402 -> if (library) {
                    val o = runCatching { parseObject(text) }.getOrNull()
                    if (o?.str("code") == "library_videos_full") throw ApiError.LibraryVideo("library_videos_full", o.str("message") ?: Txt.s(R.string.mvid_err_full_default), o.int("limit_items"), o.int("used_items"), o.str("requires_plan"))
                    throw ApiError.StorageFull((o?.num("used_bytes") ?: 0.0).toLong(), (o?.num("limit_bytes") ?: 0.0).toLong())
                } else {
                    val o = runCatching { parseObject(text) }.getOrNull()
                    throw ApiError.InsufficientCredits(o?.int("balance") ?: 0, o?.int("needed") ?: 1)
                }
                400 -> {
                    val o = runCatching { parseObject(text) }.getOrNull()
                    if (library && o?.str("code") == "clip_not_ready") throw ApiError.LibraryVideo("clip_not_ready", o.str("message") ?: Txt.s(R.string.mvid_err_gone))
                    // a raw video: the file did not fully arrive, or is not one the server takes (the library's own codes)
                    if (library && (o?.str("code") == "unfinished" || o?.str("code") == "unsupported")) throw ApiError.LibraryVideo(o.str("code")!!, o.str("message") ?: Txt.s(R.string.mvid_add_failed))
                    if (o?.str("status") == "blocked") throw ApiError.Blocked(o.str("message") ?: Txt.s(R.string.err_blocked_default))
                    if (o?.str("code") == "too_many_video_clips") throw ApiError.TooManyVideos(o.int("max") ?: VideoCap.MAX)
                    if (deck && o?.str("code") != null) throw ApiError.Deck(o.str("code")!!, o.str("message") ?: "")
                    throw ApiError.Invalid(message(text) ?: Txt.s(R.string.err_brief_unusable))
                }
                409 -> if (deck) throw ApiError.Deck(codeOf(text) ?: "deck_not_ready", message(text) ?: "")
                       else if (library) throw ApiError.Conflict(message(text) ?: Txt.s(R.string.err_changed_meanwhile))
                       else if (codeOf(text) == "video_preparing" || codeOf(text) == "video_not_prepared") throw ApiError.LibraryClip(codeOf(text)!!, message(text) ?: Txt.s(R.string.mvid_create_preparing_wait))
                       else if (conflictIsEdit) throw ApiError.Conflict(message(text) ?: Txt.s(R.string.err_video_changed))
                       else throw ApiError.NotReady(VideoStatus.fromServer(runCatching { parseObject(text).str("status") }.getOrNull() ?: ""))
                429 -> {
                    val o = runCatching { parseObject(text) }.getOrNull()
                    if (o?.str("status") == "paused") throw ApiError.Paused(o.str("message") ?: Txt.s(R.string.err_paused_default), o.int("retry_after") ?: r.header("Retry-After")?.toIntOrNull())
                    if (o?.str("code")?.startsWith("free_") == true) planRefusal(text)?.let { throw it }
                    if (deck && o?.str("code") != null) throw ApiError.Deck(o.str("code")!!, o.str("message") ?: "")
                    throw ApiError.Quota(
                        message(text) ?: if (library) (r.header("Retry-After")?.toIntOrNull()?.let { if (it >= 120) Txt.n(R.plurals.err_rate_limited_minutes, it / 60) else Txt.n(R.plurals.err_rate_limited_seconds, it) } ?: Txt.s(R.string.err_rate_limited))
                        else Txt.s(R.string.err_daily_limit),
                    )
                }
                502, 503 -> codeOf(text)?.takeIf { library && (it == "video_upload_paused" || it == "keep_failed" || it == "check_failed") }?.let { c -> throw ApiError.LibraryVideo(c, message(text) ?: Txt.s(if (c == "keep_failed") R.string.mvid_err_keep_failed else if (c == "check_failed") R.string.mvid_add_failed else R.string.mvid_err_paused)) } ?: throw ApiError.Server
                else -> throw ApiError.Server
            }
        }
    }

    /** `{"code": "plan_length", "message": "...", "requires_plan": "pro", "limit": {"max_seconds": 30}, "resumes_at": "..."}`: null when the body carries no code (API Gateway's own 403). */
    private fun planRefusal(text: String): ApiError.Plan? {
        val o = runCatching { parseObject(text) }.getOrNull() ?: return null
        val code = o.str("code") ?: return null
        return ApiError.Plan(code, o.str("message")?.takeIf { it.isNotBlank() } ?: Txt.s(R.string.err_plan_default), o.str("requires_plan"), parseInstant(o.str("resumes_at")), o.obj("limit")?.int("max_seconds"))
    }

    private fun codeOf(text: String): String? = runCatching { parseObject(text).str("code") }.getOrNull()

    private fun message(text: String): String? = runCatching { parseObject(text).str("message") }.getOrNull()
}
