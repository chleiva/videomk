package com.videomk.app.core

import kotlinx.coroutines.CancellationException
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/**
 * The calls of the 4 Dec 2026 features (docs/ANDROID_NEW_FEATURES.md): brand kit (R474), web address (R475), Make another (W2.3 / W3.2) and Make shorts (W3.3). Behind an interface so tests can fake
 * them. Every call types its outcome (never throws, except a cancelled coroutine); the server's own sentences are passed through as received.
 */
interface FeatureApi {
    /** Null: the server has no brand kit (404 or anything unreadable). Throws [ApiError.Unauthorized] / [ApiError.Network] / [ApiError.Server]. */
    suspend fun loadBrand(): BrandView?
    suspend fun saveBrand(s: BrandSettings): BrandResult
    suspend fun removeBrand(): BrandResult
    suspend fun uploadBrandLogo(data: ByteArray): BrandResult
    suspend fun removeBrandLogo(): BrandResult
    /** Asks the server to read the page: one call (the server may take up to about 28 s). Nothing is charged for any outcome. */
    suspend fun readLink(url: String): LinkReadResult
    /** The whole request of a finished video, for the shortcut; null when the server cannot say. */
    suspend fun draftChoices(videoId: String): DraftChoices?
    suspend fun reuseOffer(videoId: String): ReuseOffer?
    suspend fun startReuse(body: JsonObject): StartAnswer
    /** Peek: no model call. Without it the first ask makes ONE selection call (kept on the row). Throws on a network failure (the sheet's error state). */
    suspend fun shortsOffer(videoId: String, peek: Boolean): ShortsOffer?
    suspend fun makeShorts(body: JsonObject): StartAnswer
}

class ApiFeatures(private val api: ApiClient) : FeatureApi {
    private val brandQuery = listOf("kit" to "brand")
    private fun obj(text: String): JsonObject? = runCatching { parseObject(text) }.getOrNull()

    private suspend fun brandCall(method: String, path: List<String>, body: JsonObject = JsonObject(emptyMap())): BrandResult = try {
        val (code, text) = api.call(method, path, body, query = brandQuery)
        if (code == 200) BrandResult.Ok(BrandRules.parse(obj(text))) else BrandResult.Failed(obj(text)?.str("message")?.takeIf { it.isNotBlank() })
    } catch (e: CancellationException) { throw e } catch (e: Exception) { BrandResult.Failed(null) }

    override suspend fun loadBrand(): BrandView? {
        val (code, text) = api.call("GET", listOf("watermark"), query = brandQuery)
        if (code == 401) throw ApiError.Unauthorized
        if (code >= 500) throw ApiError.Server
        return if (code == 200) BrandRules.parse(obj(text)) else null
    }
    override suspend fun saveBrand(s: BrandSettings) = brandCall("PUT", listOf("watermark"), s.toJson())
    override suspend fun removeBrand() = brandCall("DELETE", listOf("watermark"))
    override suspend fun uploadBrandLogo(data: ByteArray) = brandCall("PUT", listOf("watermark", "logo"), buildJsonObject { put("data", java.util.Base64.getEncoder().encodeToString(data)) })
    override suspend fun removeBrandLogo() = brandCall("DELETE", listOf("watermark", "logo"))

    override suspend fun readLink(url: String): LinkReadResult = try {
        val (code, text) = api.call("POST", listOf("decks"), WebLink.readBody(url), timeoutSeconds = 35)
        val o = obj(text)
        if (code !in 200..299) LinkReadResult.Failed(WebLink.code(code, o)) else WebLink.parseAnswer(o)?.let { LinkReadResult.Ready(it) } ?: LinkReadResult.Failed("network")
    } catch (e: CancellationException) { throw e } catch (e: Exception) { LinkReadResult.Failed("network") }

    override suspend fun draftChoices(videoId: String): DraftChoices? = try {
        val (code, text) = api.call("GET", listOf("videos", videoId, "draft"))
        if (code == 200) DraftChoices.fromJson(obj(text)) else null
    } catch (e: CancellationException) { throw e } catch (e: Exception) { null }

    override suspend fun reuseOffer(videoId: String): ReuseOffer? = try {
        val (code, text) = api.call("POST", listOf("videos", "quote"), buildJsonObject { put("reuse_of", videoId) })
        if (code == 200) ReuseOffer.parse(obj(text)) else null
    } catch (e: CancellationException) { throw e } catch (e: Exception) { null }

    override suspend fun startReuse(body: JsonObject): StartAnswer = try {
        val (code, text) = api.call("POST", listOf("videos", "generate"), body, timeoutSeconds = 60)
        StartAnswer.reuse(code, obj(text))
    } catch (e: CancellationException) { throw e } catch (e: Exception) { StartAnswer.Error }

    override suspend fun shortsOffer(videoId: String, peek: Boolean): ShortsOffer? {
        val (code, text) = api.call("POST", listOf("videos", "quote"), buildJsonObject { put("shorts_of", videoId); if (peek) put("peek", true) }, timeoutSeconds = 60)
        if (code >= 500) throw ApiError.Server
        return if (code == 200) ShortsOffer.parse(obj(text)) else null
    }

    override suspend fun makeShorts(body: JsonObject): StartAnswer = try {
        val (code, text) = api.call("POST", listOf("videos", "generate"), body, timeoutSeconds = 60)
        StartAnswer.shorts(code, obj(text))
    } catch (e: CancellationException) { throw e } catch (e: Exception) { StartAnswer.Error }
}
