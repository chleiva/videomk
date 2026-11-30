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
 * AI data consent (R269, docs/AI_CONSENT_AND_REPORT_2026-11-30.md; Google Play AI-generated content, Apple 5.1.2(i)). Before anything of the person's goes to an outside AI provider the app says what
 * is sent, to whom and why, and asks. Contract (all under /users/{userId}, same token and headers as every call):
 *   GET    ai-consent                  -> 200 {required, version, consented, consent: {version, at, platform, app_version} | null, providers: [{id, name, what}], privacy_url}
 *   PUT    ai-consent {version, platform: "android", app_version} -> 200 the same status | 409 {code: "ai_consent_version", version}
 *   DELETE ai-consent                  -> 200 the same status (withdrawn)
 * The same block comes in `capabilities.ai_consent`. With `required` on, generate / retry / resume, Better dictation and the video analysis answer 403 {code: "ai_consent_required"} until the account agreed
 * to the current `version`. The provider list lives on the server; [AiConsentCopy.fallbackProviders] is the bundled copy.
 */

data class AiProvider(val id: String, val name: String, val what: String)

data class AiConsentStatus(
    val required: Boolean = false, val version: Int = 1, val consented: Boolean = false,
    /** When the person agreed (ISO 8601, from the server). */
    val consentedAt: String? = null, val providers: List<AiProvider> = emptyList(), val privacyUrl: String? = null,
) {
    /** What the sheet lists: the server's providers, or the bundled copy while the server has not said. */
    val shownProviders: List<AiProvider> get() = providers.ifEmpty { AiConsentCopy.fallbackProviders() }

    companion object {
        /** Lenient: anything without a version and a `consented` flag is "not known" (null): the app then asks the server, or uses the bundled copy. */
        fun fromJson(o: JsonObject?): AiConsentStatus? {
            if (o == null) return null
            val version = o.num("version")?.takeIf { it.isFinite() && it >= 1 && it < 100_000 }?.toInt() ?: return null
            val consented = o.bool("consented") ?: return null
            val at = if (consented) o.obj("consent")?.str("at")?.takeIf { it.isNotEmpty() }?.take(40) else null
            val providers = o.arr("providers").orEmpty().take(12).mapNotNull { e ->
                val p = e.asObject() ?: return@mapNotNull null
                val id = p.str("id") ?: return@mapNotNull null
                val name = p.str("name")?.takeIf { it.isNotEmpty() } ?: return@mapNotNull null
                val what = p.str("what")?.takeIf { it.isNotEmpty() } ?: return@mapNotNull null
                AiProvider(id, name, what)
            }
            return AiConsentStatus(o.bool("required") ?: false, version, consented, at, providers, o.str("privacy_url")?.takeIf { it.startsWith("https://") })
        }
    }
}

object AiConsentCopy {
    /** The bundled copy of the provider list (what the server's list says today); used only until the server's own list is known. */
    fun fallbackProviders(): List<AiProvider> = listOf(
        AiProvider("aws", "Amazon Web Services", Txt.s(R.string.consent_p_aws)),
        AiProvider("openai", "OpenAI", Txt.s(R.string.consent_p_openai)),
        AiProvider("tavily", "Tavily", Txt.s(R.string.consent_p_tavily)),
    )

    /** "Amazon Web Services, OpenAI and Tavily" in the app's language. */
    fun names(providers: List<AiProvider>): String {
        val n = providers.map { it.name }
        return when (n.size) { 0 -> ""; 1 -> n[0]; else -> Txt.s(R.string.consent_list_and, n.dropLast(1).joinToString(", "), n.last()) }
    }

    /** "You allowed this on 30 November 2026.", or null when the date is unknown. */
    fun agreedLine(iso: String?, locale: Locale = Txt.locale, zone: ZoneId = ZoneId.systemDefault()): String? {
        val at = iso?.let { runCatching { Instant.parse(it) }.getOrNull() } ?: return null
        return Txt.s(R.string.consent_settings_agreed_on, DateTimeFormatter.ofLocalizedDate(FormatStyle.LONG).withLocale(locale).withZone(zone).format(at))
    }
}

sealed interface AiConsentResult {
    data class Ok(val status: AiConsentStatus) : AiConsentResult
    data object Network : AiConsentResult
    data object Unauthorized : AiConsentResult
    data object Failed : AiConsentResult
    /** 409 `ai_consent_version`: the text agreed to is not the current one; the sheet shows again with the current text. */
    data object VersionChanged : AiConsentResult
    /** An older server without the route: the app asks anyway and keeps the answer on the phone. */
    data object Unsupported : AiConsentResult

    val message: String get() = when (this) {
        is Ok -> ""
        Network -> Txt.s(R.string.consent_err_network)
        Unauthorized -> Txt.s(R.string.err_session_expired)
        VersionChanged -> Txt.s(R.string.consent_err_changed)
        Failed, Unsupported -> Txt.s(R.string.consent_err_server)
    }
}

object AiConsentRules {
    /** What the server answered to GET / PUT / DELETE ai-consent (pure). */
    fun result(code: Int, body: String): AiConsentResult {
        val o = runCatching { parseObject(body) }.getOrNull()
        return when {
            code in 200..299 -> AiConsentStatus.fromJson(o)?.let { AiConsentResult.Ok(it) } ?: AiConsentResult.Failed
            code == 401 -> AiConsentResult.Unauthorized
            code == 409 && o?.str("code") == "ai_consent_version" -> AiConsentResult.VersionChanged
            // a bare 403 / 404 / 405 is API Gateway saying the server has no such route ("Missing Authentication Token")
            code == 403 && o?.str("message")?.contains("Missing Authentication Token") == true -> AiConsentResult.Unsupported
            code == 404 || code == 405 -> AiConsentResult.Unsupported
            code == 403 -> AiConsentResult.Unauthorized
            else -> AiConsentResult.Failed
        }
    }

    /** The body of PUT: the version the sheet showed, the platform and the app version. */
    fun giveBody(version: Int, appVersion: String): JsonObject = buildJsonObject { put("version", version); put("platform", "android"); put("app_version", appVersion.take(32)) }

    /** True when a refusal of a request is the consent one (403 with this code). */
    fun isRefusal(code: Int, body: String?): Boolean = code == 403 && body != null && runCatching { parseObject(body).str("code") }.getOrNull() == "ai_consent_required"
}

/** The calls. The real one is [ApiClient]; tests use a fake. */
interface AiConsentApi {
    suspend fun consentStatus(): AiConsentResult
    suspend fun giveConsent(version: Int, appVersion: String): AiConsentResult
    suspend fun withdrawConsent(): AiConsentResult
}

/** The agreement of a person on a server that has no consent route yet: kept on the phone, per account and version, so the sheet still shows only once. */
interface AiConsentLocal {
    fun agreed(user: String?, version: Int): Boolean
    fun record(user: String?, version: Int)
    fun forget(user: String?)
}

/** What every entry point asks before it sends anything of the person's to an AI provider. */
interface AiConsentGate {
    /** Agreed to the current text (or not asked for on this server). Unknown is NOT agreed: [request] asks the server first. */
    val isGranted: Boolean
    /** True when the person has agreed (now or before). When not, the sheet opens over whatever is on screen; "Not now" answers false and nothing is sent. */
    suspend fun request(): Boolean
}

/**
 * The state behind the consent sheet and the Settings row. No Android classes: tested on the JVM. [status] is what the server last said (from `capabilities.ai_consent` or a call).
 * One sheet at a time: a second asker waits for the same answer.
 */
class AiConsentController(private val api: () -> AiConsentApi?, private val appVersion: String, private val user: () -> String?, private val local: AiConsentLocal) : AiConsentGate {
    sealed interface Phase { data object Idle : Phase; data object Working : Phase; data class Failed(val message: String) : Phase }

    private val _status = MutableStateFlow<AiConsentStatus?>(null)
    val status: StateFlow<AiConsentStatus?> = _status.asStateFlow()
    private val _phase = MutableStateFlow<Phase>(Phase.Idle)
    val phase: StateFlow<Phase> = _phase.asStateFlow()
    /** The server has no consent route (an older one): the answer is kept on the phone. */
    @Volatile var unsupported = false
        private set
    private val _asking = MutableStateFlow(false)
    /** True while the first-use sheet should be on screen. */
    val asking: StateFlow<Boolean> = _asking.asStateFlow()
    private var waiting: CompletableDeferred<Boolean>? = null

    val version: Int get() = _status.value?.version ?: 1
    val providers: List<AiProvider> get() = (_status.value ?: AiConsentStatus()).shownProviders
    val privacyUrl: String? get() = _status.value?.privacyUrl
    val agreedLine: String? get() = _status.value?.takeIf { it.consented }?.let { AiConsentCopy.agreedLine(it.consentedAt) }

    /** A build without a server (previews, fake-data runs) sends nothing to anyone: nothing is asked there. */
    override val isGranted: Boolean get() = api() == null || (_status.value?.consented ?: (unsupported && local.agreed(user(), 1)))
    val isKnown: Boolean get() = _status.value != null || unsupported

    /** From `capabilities.ai_consent`. */
    fun adopt(s: AiConsentStatus?) { if (s != null) { _status.value = s; unsupported = false } }
    /** From a fresh capabilities answer: only when nothing is known yet (a later answer may be a minute old; what a call said last is newer). */
    fun adoptIfUnknown(s: AiConsentStatus?) { if (!isKnown) adopt(s) }

    /** Asks the server when nothing is known yet (a failed capabilities load, an older server). A network failure leaves it unknown: the sheet then asks and says if saving fails. */
    suspend fun ensureKnown() { if (!isKnown) refresh() }

    suspend fun refresh() {
        val a = api() ?: return
        when (val r = a.consentStatus()) {
            is AiConsentResult.Ok -> { _status.value = r.status; unsupported = false }
            AiConsentResult.Unsupported -> unsupported = true
            else -> Unit
        }
    }

    override suspend fun request(): Boolean {
        ensureKnown()
        if (isGranted) return true
        val pending = waiting ?: CompletableDeferred<Boolean>().also { waiting = it; _asking.value = true }
        return pending.await()
    }

    /** The sheet's answer: true after "Agree and continue" saved, false for "Not now" (or swiping it away). */
    fun decide(agreed: Boolean) {
        _asking.value = false
        waiting?.complete(agreed); waiting = null
        if (_phase.value is Phase.Failed) _phase.value = Phase.Idle
    }

    /** "Agree and continue". True when it is saved. The sheet stays open on any failure, with one plain line. */
    suspend fun agree(): Boolean {
        if (_phase.value == Phase.Working) return false
        val a = api() ?: run { _phase.value = Phase.Failed(AiConsentResult.Failed.message); return false }
        _phase.value = Phase.Working
        return when (val r = a.giveConsent(version, appVersion)) {
            is AiConsentResult.Ok -> { _status.value = r.status; unsupported = false; _phase.value = Phase.Idle; true }
            AiConsentResult.Unsupported -> { local.record(user(), 1); unsupported = true; _status.value = null; _phase.value = Phase.Idle; true }
            AiConsentResult.VersionChanged -> { refresh(); _phase.value = Phase.Failed(r.message); false }
            else -> { _phase.value = Phase.Failed(r.message); false }
        }
    }

    /** "Withdraw permission". True when the server (or the phone) no longer holds the agreement. */
    suspend fun withdraw(): Boolean {
        if (_phase.value == Phase.Working) return false
        _phase.value = Phase.Working
        if (unsupported) { local.forget(user()); _phase.value = Phase.Idle; return true }
        val a = api() ?: run { _phase.value = Phase.Failed(AiConsentResult.Failed.message); return false }
        return when (val r = a.withdrawConsent()) {
            is AiConsentResult.Ok -> { _status.value = r.status; _phase.value = Phase.Idle; true }
            AiConsentResult.Unsupported -> { local.forget(user()); unsupported = true; _status.value = null; _phase.value = Phase.Idle; true }
            else -> { _phase.value = Phase.Failed(r.message); false }
        }
    }

    /** The server refused a request for the consent (403 `ai_consent_required`): what the phone believed is wrong (withdrawn elsewhere, a new version); the next action asks again. */
    fun serverRefused() {
        _status.value = _status.value?.copy(consented = false, consentedAt = null)
        local.forget(user())
    }

    fun clearFailure() { if (_phase.value is Phase.Failed) _phase.value = Phase.Idle }

    /** Sign out or account deletion: nothing about the account stays in memory. */
    fun reset() { _status.value = null; unsupported = false; _phase.value = Phase.Idle; _asking.value = false; waiting?.complete(false); waiting = null }
}
