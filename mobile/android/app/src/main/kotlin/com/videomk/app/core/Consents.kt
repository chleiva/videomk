package com.videomk.app.core

import com.videomk.app.R
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.util.Locale

/*
 * R351 consents (docs/R351_CODE_NOTES.md): photo and video time and place (OFF until the person says yes), the Terms and age line at sign-in (proof only) and news and offers by email (OFF until
 * chosen). The same record mechanism as the AI data consent: the server keeps {version, at, platform, app_version} per account and kind, and the SERVER also drops time and place for an account
 * without the photo consent, so an app bug cannot leak a location. Contract, on the same resource as the AI consent, told apart by `kind` (under /users/{userId}/ai-consent):
 *   GET    ?kind=all                      -> {photo_meta, terms, marketing: {version, granted, at, platform, withdrawn_at}, terms.min_age, privacy_url}
 *   PUT    {kind, version, platform: "android", app_version, confirmed?} -> the same | 409 {code: "consent_version", version}
 *   DELETE ?kind=photo_meta|marketing     -> the same (withdrawn; the server keeps the proof of the grant)
 * The same block comes in `capabilities.consents`. Everything is off until the server says it was given: unknown is OFF.
 */

enum class ConsentKind(val wire: String) { PhotoMeta("photo_meta"), Terms("terms"), Marketing("marketing") }

data class ConsentBlock(val version: Int = 1, val granted: Boolean = false, val at: String? = null, val withdrawnAt: String? = null)

data class ConsentsStatus(val photoMeta: ConsentBlock = ConsentBlock(), val terms: ConsentBlock = ConsentBlock(), val marketing: ConsentBlock = ConsentBlock()) {
    companion object {
        private fun block(o: JsonObject?): ConsentBlock {
            if (o == null) return ConsentBlock()
            val granted = o.bool("granted") ?: false
            return ConsentBlock(
                version = o.num("version")?.takeIf { it.isFinite() && it >= 1 && it < 100_000 }?.toInt() ?: 1, granted = granted,
                at = if (granted) o.str("at")?.takeIf { it.isNotEmpty() }?.take(40) else null, withdrawnAt = o.str("withdrawn_at")?.takeIf { it.isNotEmpty() }?.take(40),
            )
        }

        /** Lenient: anything without a `photo_meta` object (an older server answers the AI status here) is "not known" (null). */
        fun fromJson(o: JsonObject?): ConsentsStatus? {
            if (o == null || o.obj("photo_meta") == null) return null
            return ConsentsStatus(block(o.obj("photo_meta")), block(o.obj("terms")), block(o.obj("marketing")))
        }
    }
}

sealed interface ConsentsResult {
    data class Ok(val status: ConsentsStatus) : ConsentsResult
    data object Network : ConsentsResult
    data object Unauthorized : ConsentsResult
    data object Failed : ConsentsResult
    data object VersionChanged : ConsentsResult
    data object Unsupported : ConsentsResult

    val message: String get() = when (this) {
        is Ok -> ""
        Network -> Txt.s(R.string.consent_err_network)
        Unauthorized -> Txt.s(R.string.err_session_expired)
        VersionChanged -> Txt.s(R.string.consent_err_changed)
        Failed, Unsupported -> Txt.s(R.string.consent_err_server)
    }
}

object ConsentsRules {
    /** The version of each wording this build shows. The server refuses (409) another one; raise it together with the server's `consents.WORDING`. */
    fun wording(kind: ConsentKind): Int = if (kind == ConsentKind.PhotoMeta) 2 else 1   // photo_meta 2: the R462 wording (4 Dec 2026)

    fun result(code: Int, body: String): ConsentsResult {
        val o = runCatching { parseObject(body) }.getOrNull()
        return when {
            code in 200..299 -> ConsentsStatus.fromJson(o)?.let { ConsentsResult.Ok(it) } ?: ConsentsResult.Unsupported   // 200 without the block: a server that has not shipped R351 yet
            code == 401 -> ConsentsResult.Unauthorized
            code == 409 && o?.str("code") == "consent_version" -> ConsentsResult.VersionChanged
            code == 403 && o?.str("message")?.contains("Missing Authentication Token") == true -> ConsentsResult.Unsupported
            code == 404 || code == 405 -> ConsentsResult.Unsupported
            code == 403 -> ConsentsResult.Unauthorized
            else -> ConsentsResult.Failed
        }
    }

    fun giveBody(kind: ConsentKind, appVersion: String): JsonObject = buildJsonObject {
        put("kind", kind.wire); put("version", wording(kind)); put("platform", "android"); put("app_version", appVersion.take(32))
        if (kind == ConsentKind.Terms) put("confirmed", true)
    }
}

interface ConsentsApi {
    suspend fun consents(): ConsentsResult
    suspend fun giveConsent(kind: ConsentKind, appVersion: String): ConsentsResult
    suspend fun withdrawConsent(kind: ConsentKind): ConsentsResult
}

/** What the phone remembers (nothing secret): the photo question was answered ("Not now" too) per account, the sign-in line that waits to be recorded, and the mirror of the server's photo consent
 *  that the upload code reads synchronously (written only after the server answered; the old default-on keys are never read). */
interface ConsentsLocal {
    fun asked(user: String?): Boolean
    fun markAsked(user: String?)
    var termsPending: Boolean
    var photoMetaMirror: Boolean
}

/** One state for the first-upload sheet and the two Settings switches. No Android classes: tested on the JVM. */
class ConsentsController(private val api: () -> ConsentsApi?, private val appVersion: String, private val user: () -> String?, private val local: ConsentsLocal) {
    sealed interface Phase { data object Idle : Phase; data object Working : Phase; data class Failed(val message: String) : Phase }

    private val _status = MutableStateFlow<ConsentsStatus?>(null)
    val status: StateFlow<ConsentsStatus?> = _status.asStateFlow()
    private val _phase = MutableStateFlow<Phase>(Phase.Idle)
    val phase: StateFlow<Phase> = _phase.asStateFlow()
    private val _asking = MutableStateFlow(false)
    /** True while the first-upload sheet should be on screen. */
    val asking: StateFlow<Boolean> = _asking.asStateFlow()
    private var waiting: CompletableDeferred<Boolean>? = null
    @Volatile private var hosts = 0

    /** Unknown is OFF. */
    val photoMeta: Boolean get() = _status.value?.photoMeta?.granted ?: false
    val marketing: Boolean get() = _status.value?.marketing?.granted ?: false
    val photoMetaLine: String get() = if (!photoMeta) Txt.s(R.string.settings_photo_meta_off) else agreed(_status.value?.photoMeta?.at)?.let { Txt.s(R.string.settings_photo_meta_on_since, it) } ?: Txt.s(R.string.settings_photo_meta_on)
    val marketingLine: String get() = Txt.s(if (marketing) R.string.settings_marketing_on else R.string.settings_marketing_off)

    private fun agreed(iso: String?, locale: Locale = Txt.locale, zone: ZoneId = ZoneId.systemDefault()): String? {
        val at = iso?.let { runCatching { Instant.parse(it) }.getOrNull() } ?: return null
        return Txt.s(R.string.consent_settings_agreed_on, DateTimeFormatter.ofLocalizedDate(FormatStyle.LONG).withLocale(locale).withZone(zone).format(at))
    }

    private fun adopt(s: ConsentsStatus) { _status.value = s; local.photoMetaMirror = s.photoMeta.granted }
    /** From `capabilities.consents` (only when nothing newer is known). */
    fun adoptIfUnknown(s: ConsentsStatus?) { if (_status.value == null && s != null) adopt(s) }
    suspend fun refresh() { val a = api() ?: return; (a.consents() as? ConsentsResult.Ok)?.let { adopt(it.status) } }
    suspend fun ensureKnown() { if (_status.value == null) refresh() }

    private suspend fun set(kind: ConsentKind, on: Boolean): Boolean {
        if (_phase.value == Phase.Working) return false
        val a = api() ?: run { _phase.value = Phase.Failed(ConsentsResult.Failed.message); return false }
        _phase.value = Phase.Working
        val r = if (on) a.giveConsent(kind, appVersion) else a.withdrawConsent(kind)
        return if (r is ConsentsResult.Ok) { adopt(r.status); if (kind == ConsentKind.PhotoMeta) local.markAsked(user()); _phase.value = Phase.Idle; true } else { _phase.value = Phase.Failed(r.message); false }
    }
    suspend fun setPhotoMeta(on: Boolean): Boolean = set(ConsentKind.PhotoMeta, on)
    suspend fun setMarketing(on: Boolean): Boolean = set(ConsentKind.Marketing, on)
    fun clearFailure() { if (_phase.value is Phase.Failed) _phase.value = Phase.Idle }

    // ---- the first-upload question
    /** A screen that shows the sheet registers itself; without one nothing could answer, so the question is skipped (the app works without it). */
    fun attachHost(): () -> Unit { hosts++; return { hosts = maxOf(0, hosts - 1); if (hosts == 0 && _asking.value) decide(false) } }

    /** Before the first upload that holds a photo or video (they carry when and where). Asks ONCE: after any answer ("Not now" too) it only reports the setting. Always returns; the upload goes on. */
    suspend fun askFirstTime(): Boolean {
        ensureKnown()
        if (photoMeta) return true
        if (local.asked(user()) || _status.value?.photoMeta?.withdrawnAt != null || hosts == 0) return false
        val pending = waiting ?: CompletableDeferred<Boolean>().also { waiting = it; _asking.value = true }
        return pending.await()
    }

    /** "Allow": saves first (the sheet stays open with one line when that fails). "Not now": remembered on the phone, nothing stored on the server. */
    suspend fun answer(allow: Boolean) {
        if (_phase.value == Phase.Working) return
        if (allow && !setPhotoMeta(true)) return
        if (!allow) local.markAsked(user())
        _asking.value = false
        waiting?.complete(allow); waiting = null
    }
    /** Swiping the sheet away. */
    fun dismiss() { if (_phase.value != Phase.Working) { local.markAsked(user()); _asking.value = false; waiting?.complete(false); waiting = null } }
    private fun decide(allow: Boolean) { _asking.value = false; waiting?.complete(allow); waiting = null }

    // ---- the sign-in line (light clickwrap: continuing IS the acceptance; no gate, no popup)
    fun termsLineShown() { local.termsPending = true }
    /** Called when signed in: records the acceptance (once) only for a person who passed the line. An existing session is never interrupted. */
    suspend fun flushTerms() {
        if (!local.termsPending) return
        val a = api() ?: return
        when (a.giveConsent(ConsentKind.Terms, appVersion)) { is ConsentsResult.Ok, ConsentsResult.VersionChanged, ConsentsResult.Unsupported -> local.termsPending = false; else -> Unit }   // a network failure stays pending
    }

    /** Sign out or account deletion: nothing about the account stays in memory (the mirror is switched off). */
    fun reset() { _status.value = null; _phase.value = Phase.Idle; _asking.value = false; waiting?.complete(false); waiting = null; local.photoMetaMirror = false }
}
