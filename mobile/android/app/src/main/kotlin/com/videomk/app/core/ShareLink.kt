package com.videomk.app.core

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull

/*
 * "Share link" (R349, docs/SHARE_LINK_R349.md): the person makes a link that lets ANYONE with it watch the video in a browser (no download), sees it, copies or shares it, and can turn it off at
 * any time. The share service is its own small API (AppConfig.shareBase; none = no link is offered): POST/GET/DELETE users/{id}/videos/{id}/share. The server refuses to create a link unless the
 * body says the warning was shown (`notice`), so a client that skips the warning cannot make a public link. The twin of the web sheet (lib/shareSheet.ts) and iOS ShareLinkModel.
 */

object ShareLinkNotice {
    /** The version of the warning this build shows ("Anyone with this link can watch this video. They can't download it. You can turn the link off at any time."). Sent with every create. */
    const val VERSION = "v1"
}

enum class ShareLinkFailure { Network, Unauthorized, NotReady, Notice, Server }

sealed interface ShareLinkResult {
    /** A live link. */
    data class On(val url: String, val createdAt: Long? = null) : ShareLinkResult
    /** No live link (also the answer to a successful turn-off). */
    data object Off : ShareLinkResult
    data class Failed(val why: ShareLinkFailure) : ShareLinkResult
}

/** The real one is [ApiClient]; tests use a fake. Never throws (but for a cancelled coroutine): every outcome is a [ShareLinkResult]. */
interface ShareLinkApi {
    suspend fun shareState(videoId: String): ShareLinkResult
    /** Makes the link (only after the warning was shown). `replace`: turn the old link off first. */
    suspend fun shareCreate(videoId: String, replace: Boolean = false): ShareLinkResult
    /** Turns the link off; [ShareLinkResult.Off] when it is off. Safe to repeat. */
    suspend fun shareRevoke(videoId: String): ShareLinkResult
}

object ShareLinkRules {
    private val TOKEN = Regex("^[A-Za-z0-9_-]{22}$")

    /** A share address is only ever https with ONE path segment, a 22 character token, and nothing else (never anything else a server might say). */
    fun isShareUrl(s: String): Boolean {
        val u = s.toHttpUrlOrNullSafe() ?: return false
        return u.isHttps && u.host.isNotEmpty() && u.encodedUsername.isEmpty() && u.encodedPassword.isEmpty() && u.encodedQuery == null && u.encodedFragment == null &&
            u.pathSegments.size == 1 && TOKEN.matches(u.pathSegments[0])
    }

    private fun String.toHttpUrlOrNullSafe(): HttpUrl? = try { toHttpUrlOrNull() } catch (e: Exception) { null }

    /** The answer to GET and POST. */
    fun parse(status: Int, text: String): ShareLinkResult {
        val o = runCatching { parseObject(text) }.getOrNull()
        return when (status) {
            200 -> when {
                o?.bool("shared") == false -> ShareLinkResult.Off
                o?.bool("shared") == true && o.str("url")?.let(::isShareUrl) == true -> ShareLinkResult.On(o.str("url")!!, o.num("created_at")?.toLong())
                else -> ShareLinkResult.Failed(ShareLinkFailure.Server)
            }
            400 -> ShareLinkResult.Failed(if (o?.str("code") == "notice_required") ShareLinkFailure.Notice else ShareLinkFailure.Server)
            401, 403 -> ShareLinkResult.Failed(ShareLinkFailure.Unauthorized)
            409 -> ShareLinkResult.Failed(ShareLinkFailure.NotReady)
            else -> ShareLinkResult.Failed(ShareLinkFailure.Server)
        }
    }

    /** The answer to DELETE: only `{shared:false}` counts as off. */
    fun parseRevoke(status: Int, text: String): ShareLinkResult {
        val o = runCatching { parseObject(text) }.getOrNull()
        return when {
            status == 200 && o?.bool("shared") == false -> ShareLinkResult.Off
            status == 401 || status == 403 -> ShareLinkResult.Failed(ShareLinkFailure.Unauthorized)
            else -> ShareLinkResult.Failed(ShareLinkFailure.Server)
        }
    }

    /** The body of a create: the warning's version, and `replace` only when asked. */
    fun createBody(replace: Boolean): JsonObject = buildJsonObject { put("notice", ShareLinkNotice.VERSION); if (replace) put("replace", true) }
}

enum class ShareChoice { Link, File, Download }

object ShareLinkChoices {
    /** The choices in order: the link first (the default, recommended) where the service exists; the file; Download for the owner only. */
    fun available(linkAvailable: Boolean, owner: Boolean): List<ShareChoice> = listOfNotNull(ShareChoice.Link.takeIf { linkAvailable }, ShareChoice.File, ShareChoice.Download.takeIf { owner })
}

enum class ShareProblem { Load, Create, TurnOff, NotReady }

sealed interface ShareStage {
    data object Loading : ShareStage
    /** wasOn: the person turned a link off in this sheet ("Create new link" instead of "Create link"). */
    data class Off(val wasOn: Boolean = false) : ShareStage
    data object Creating : ShareStage
    data class On(val url: String) : ShareStage
    data class ConfirmOff(val url: String) : ShareStage
    data class TurningOff(val url: String) : ShareStage
    data class Failed(val problem: ShareProblem, val back: ShareStage) : ShareStage
}

/**
 * The sheet's link logic (UI-free, tested with a fake API). The warning is shown in EVERY stage (the view puts it above everything), so it is always on screen before a link is made.
 * Turning off asks once; a failed turn-off keeps the link shown as ON (never pretends it worked).
 */
class ShareLinkFlow(private val api: ShareLinkApi?, val videoId: String) {
    private val _stage = MutableStateFlow<ShareStage>(ShareStage.Loading)
    val stage: StateFlow<ShareStage> = _stage

    /** The link shown (also while asking or turning off), null otherwise. */
    val url: String? get() = when (val s = _stage.value) {
        is ShareStage.On -> s.url; is ShareStage.ConfirmOff -> s.url; is ShareStage.TurningOff -> s.url
        is ShareStage.Failed -> (s.back as? ShareStage.On)?.url
        else -> null
    }

    /** Read on EVERY open of the sheet: the link's state is never assumed. */
    suspend fun load() {
        val a = api ?: run { _stage.value = ShareStage.Failed(ShareProblem.Load, ShareStage.Off()); return }
        _stage.value = ShareStage.Loading
        _stage.value = when (val r = a.shareState(videoId)) { is ShareLinkResult.On -> ShareStage.On(r.url); ShareLinkResult.Off -> ShareStage.Off(); is ShareLinkResult.Failed -> ShareStage.Failed(ShareProblem.Load, ShareStage.Off()) }
    }

    /** Tap on Create link (only from off). The call carries the warning's version. */
    suspend fun create() {
        val a = api ?: return
        if (_stage.value !is ShareStage.Off) return
        _stage.value = ShareStage.Creating
        _stage.value = when (val r = a.shareCreate(videoId, replace = false)) {
            is ShareLinkResult.On -> ShareStage.On(r.url)
            is ShareLinkResult.Failed -> ShareStage.Failed(if (r.why == ShareLinkFailure.NotReady) ShareProblem.NotReady else ShareProblem.Create, ShareStage.Off())
            ShareLinkResult.Off -> ShareStage.Failed(ShareProblem.Create, ShareStage.Off())
        }
    }

    /** "Turn off link" asks once; nothing is revoked until [confirmTurnOff]. */
    fun askTurnOff() { (_stage.value as? ShareStage.On)?.let { _stage.value = ShareStage.ConfirmOff(it.url) } }
    fun keepOn() { (_stage.value as? ShareStage.ConfirmOff)?.let { _stage.value = ShareStage.On(it.url) } }
    suspend fun confirmTurnOff() {
        val a = api ?: return
        val s = _stage.value as? ShareStage.ConfirmOff ?: return
        _stage.value = ShareStage.TurningOff(s.url)
        _stage.value = if (a.shareRevoke(videoId) == ShareLinkResult.Off) ShareStage.Off(wasOn = true) else ShareStage.Failed(ShareProblem.TurnOff, ShareStage.On(s.url))
    }

    /** Try again / dismiss: back to where the person was (a failed load reloads). */
    suspend fun retry() {
        val f = _stage.value as? ShareStage.Failed ?: return
        if (f.problem == ShareProblem.Load) load() else _stage.value = f.back
    }
}
