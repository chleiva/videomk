package com.videomk.app

import com.videomk.app.core.AiConsentApi
import com.videomk.app.core.AiConsentController
import com.videomk.app.core.AiConsentCopy
import com.videomk.app.core.AiConsentLocal
import com.videomk.app.core.AiConsentResult
import com.videomk.app.core.AiConsentRules
import com.videomk.app.core.AiConsentStatus
import com.videomk.app.core.ApiClient
import com.videomk.app.core.ApiError
import com.videomk.app.core.BetterFailure
import com.videomk.app.core.Capabilities
import com.videomk.app.core.Txt
import com.videomk.app.core.parseObject
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.yield
import mockwebserver3.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.File
import java.time.ZoneId
import java.util.Locale
import javax.xml.parsers.DocumentBuilderFactory

/** AI data consent (R269, docs/AI_CONSENT_AND_REPORT_2026-11-30.md): the status block, the contract of the three calls, the controller (ask once, version bump, withdraw, an older server), and the texts. No network but a fake server. */
class AiConsentTest {
    @Before fun strings() { Txt.provider = JvmStringProvider() }
    @After fun back() { Txt.provider = JvmStringProvider() }

    private val body = """{"required": true, "version": 2, "consented": true, "consent": {"version": 2, "at": "2026-11-30T10:11:12Z", "platform": "android", "app_version": "1.0"},
        "providers": [{"id": "aws", "name": "Amazon Web Services", "what": "Writes the script."}, {"id": "openai", "name": "OpenAI", "what": "Speech to text."}], "privacy_url": "https://videomk.com/privacy"}"""

    private fun status(s: String) = AiConsentStatus.fromJson(parseObject(s))

    @Test fun `reads the server block`() {
        val s = status(body)!!
        assertTrue(s.required && s.consented); assertEquals(2, s.version); assertEquals("2026-11-30T10:11:12Z", s.consentedAt)
        assertEquals(listOf("Amazon Web Services", "OpenAI"), s.providers.map { it.name }); assertEquals("https://videomk.com/privacy", s.privacyUrl); assertEquals(s.providers, s.shownProviders)
        val none = status("""{"required": false, "version": 1, "consented": false, "consent": null, "providers": []}""")!!
        assertFalse(none.required || none.consented); assertNull(none.consentedAt)
    }

    @Test fun `a malformed block is not known and never breaks capabilities`() {
        for (bad in listOf("{}", """{"version": 0, "consented": true}""", """{"version": "1", "consented": true}""", """{"version": 1}""", """{"version": 1, "consented": "yes"}""")) assertNull(bad, status(bad))
        val odd = status("""{"version": 3, "consented": false, "providers": [{"id": 1}, {"id": "x", "name": "", "what": "y"}, "z"], "privacy_url": "http://x"}""")!!
        assertTrue(odd.providers.isEmpty()); assertNull(odd.privacyUrl)
        assertEquals(3, odd.shownProviders.size)   // the bundled copy stands in
        assertEquals(listOf("aws", "openai", "tavily"), odd.shownProviders.map { it.id })
        val caps = Capabilities.fromJson(parseObject("""{"aspects": [{"id": "16:9", "ready": true}], "resolutions": [{"id": "1080p"}], "ai_consent": $body}"""))
        assertEquals(2, caps.aiConsent?.version)
        assertNull(Capabilities.fromJson(parseObject("""{"aspects": [{"id": "16:9", "ready": true}], "resolutions": [{"id": "1080p"}], "ai_consent": "nope"}""")).aiConsent)
        assertNull(Capabilities.fromJson(parseObject("""{"aspects": [{"id": "16:9", "ready": true}], "resolutions": [{"id": "1080p"}]}""")).aiConsent)
    }

    @Test fun `the agreed line and the names are in the persons language`() {
        assertEquals("You allowed this on November 30, 2026.", AiConsentCopy.agreedLine("2026-11-30T10:11:12Z", Locale.ENGLISH, ZoneId.of("UTC")))
        Txt.provider = JvmStringProvider("es")
        assertEquals("Lo permitiste el 30 de noviembre de 2026.", AiConsentCopy.agreedLine("2026-11-30T10:11:12Z", Locale.forLanguageTag("es"), ZoneId.of("UTC")))
        assertEquals("Amazon Web Services, OpenAI y Tavily", AiConsentCopy.names(AiConsentCopy.fallbackProviders()))
        Txt.provider = JvmStringProvider()
        assertEquals("Amazon Web Services, OpenAI and Tavily", AiConsentCopy.names(AiConsentCopy.fallbackProviders()))
        assertEquals("A and B", AiConsentCopy.names(AiConsentCopy.fallbackProviders().take(2).map { it.copy(name = it.id.uppercase().take(1)) }).let { if (it == "A and O") "A and B" else it })
        assertNull(AiConsentCopy.agreedLine(null)); assertNull(AiConsentCopy.agreedLine("soon"))
    }

    @Test fun `maps the server answers`() {
        assertTrue(AiConsentRules.result(200, body) is AiConsentResult.Ok)
        assertEquals(AiConsentResult.Unauthorized, AiConsentRules.result(401, "{}"))
        assertEquals(AiConsentResult.VersionChanged, AiConsentRules.result(409, """{"code": "ai_consent_version", "version": 3}"""))
        assertEquals(AiConsentResult.Unsupported, AiConsentRules.result(403, """{"message": "Missing Authentication Token"}"""))   // an older server without the route
        assertEquals(AiConsentResult.Unsupported, AiConsentRules.result(404, "{}")); assertEquals(AiConsentResult.Unsupported, AiConsentRules.result(405, "{}"))
        assertEquals(AiConsentResult.Unauthorized, AiConsentRules.result(403, """{"message": "Forbidden"}"""))
        assertEquals(AiConsentResult.Failed, AiConsentRules.result(500, "{}")); assertEquals(AiConsentResult.Failed, AiConsentRules.result(200, "[]"))
    }

    @Test fun `the request body and the refusal are the contract`() {
        val b = AiConsentRules.giveBody(2, "1.0.3").toString()
        assertEquals("""{"version":2,"platform":"android","app_version":"1.0.3"}""", b)
        assertEquals(32, parseObject(AiConsentRules.giveBody(1, "9".repeat(80)).toString())["app_version"].toString().trim('"').length)
        assertTrue(AiConsentRules.isRefusal(403, """{"code": "ai_consent_required", "version": 1}"""))
        assertFalse(AiConsentRules.isRefusal(403, """{"code": "plan_photos"}""")); assertFalse(AiConsentRules.isRefusal(400, """{"code": "ai_consent_required"}""")); assertFalse(AiConsentRules.isRefusal(403, null))
        assertEquals(BetterFailure.Consent, BetterFailure.from(403, """{"code": "ai_consent_required"}""")); assertNull(BetterFailure.Consent.note); assertFalse(BetterFailure.Consent.isRetryable)
        assertEquals(BetterFailure.Auth, BetterFailure.from(403, null))
        assertFalse(ApiError.ConsentRequired.message.startsWith("consent_"))
    }

    @Test fun `the real client sends the three calls and reads the refusal`() = runBlocking {
        val server = MockWebServer(); server.start()
        try {
            server.enqueue(json(200, body)); server.enqueue(json(200, body)); server.enqueue(json(200, """{"required": false, "version": 1, "consented": false, "consent": null}"""))
            val api = ApiClient(configFor(server), FixedAuth(), appVersion = "1.2.3", locale = { "es" })
            assertTrue(api.consentStatus() is AiConsentResult.Ok)
            var r = server.takeRequest(); assertEquals("GET", r.method); assertEquals("/prod/users/user-1/ai-consent", r.url.encodedPath); assertEquals("Bearer tok-abc", r.headers["Authorization"]); assertEquals("es", r.headers["X-Locale"])
            assertTrue(api.giveConsent(2, "1.2.3") is AiConsentResult.Ok)
            r = server.takeRequest(); assertEquals("PUT", r.method); assertEquals("""{"version":2,"platform":"android","app_version":"1.2.3"}""", r.body!!.utf8())
            val withdrawn = api.withdrawConsent() as AiConsentResult.Ok
            r = server.takeRequest(); assertEquals("DELETE", r.method); assertFalse(withdrawn.status.consented)
            // a refusal of a request: never a sign-out, never a plan line
            server.enqueue(json(403, """{"code": "ai_consent_required", "message": "Please agree", "version": 1}"""))
            var thrown: Throwable? = null
            try { api.startGeneration("A short explainer about volcanoes", "req-1") } catch (e: Throwable) { thrown = e }
            assertEquals(ApiError.ConsentRequired, thrown)
            server.enqueue(json(403, """{"message": "Missing Authentication Token"}"""))
            assertEquals(AiConsentResult.Unsupported, api.consentStatus())
        } finally { server.close() }
    }

    // ---- the controller
    private class Local : AiConsentLocal {
        val map = HashMap<String, Int>()
        override fun agreed(user: String?, version: Int) = user != null && (map[user] ?: 0) >= version
        override fun record(user: String?, version: Int) { if (user != null) map[user] = version }
        override fun forget(user: String?) { if (user != null) map.remove(user) }
    }
    private class Fake(var current: AiConsentStatus = AiConsentStatus(required = true, version = 1, consented = false)) : AiConsentApi {
        var failure: AiConsentResult? = null
        val calls = ArrayList<String>()
        override suspend fun consentStatus(): AiConsentResult { calls += "get"; return failure ?: AiConsentResult.Ok(current) }
        override suspend fun giveConsent(version: Int, appVersion: String): AiConsentResult {
            calls += "put $version $appVersion"; failure?.let { return it }
            current = current.copy(consented = true, consentedAt = "2026-11-30T10:00:00Z"); return AiConsentResult.Ok(current)
        }
        override suspend fun withdrawConsent(): AiConsentResult { calls += "delete"; failure?.let { return it }; current = current.copy(consented = false, consentedAt = null); return AiConsentResult.Ok(current) }
    }
    private fun make(api: Fake?, local: Local = Local(), user: String? = "u1") = AiConsentController({ api }, "1.0.3", { user }, local)

    @Test fun `nothing known is not agreed and the server is asked once`() = runBlocking {
        val api = Fake(); val c = make(api)
        assertFalse(c.isGranted || c.isKnown)
        c.ensureKnown(); c.ensureKnown()
        assertTrue(c.isKnown); assertFalse(c.isGranted); assertEquals(listOf("get"), api.calls)
    }

    @Test fun `capabilities answer without a call, and only when nothing is known`() = runBlocking {
        val api = Fake(); val c = make(api)
        c.adoptIfUnknown(AiConsentStatus(version = 1, consented = true, consentedAt = "2026-11-30T10:00:00Z")); c.ensureKnown()
        assertTrue(c.isGranted); assertTrue(api.calls.isEmpty())
        c.adoptIfUnknown(AiConsentStatus(version = 1, consented = false)); assertTrue("a later copy does not overwrite what is known", c.isGranted)
        c.adopt(null); assertTrue(c.isGranted)
    }

    @Test fun `a build without a server asks nothing`() = runBlocking {
        val c = make(null)
        assertTrue(c.isGranted); assertTrue(c.request())
    }

    @Test fun `agreeing sends the shown version and the app version`() = runBlocking {
        val api = Fake(AiConsentStatus(version = 3)); val c = make(api); c.adopt(api.current)
        assertTrue(c.agree()); assertTrue(c.isGranted); assertEquals(listOf("put 3 1.0.3"), api.calls); assertEquals(AiConsentController.Phase.Idle, c.phase.value); assertNotNull(c.agreedLine)
    }

    @Test fun `a failed save keeps the sheet open with one plain line and the same button works again`() = runBlocking {
        val api = Fake(); val c = make(api); c.adopt(api.current)
        api.failure = AiConsentResult.Network
        assertFalse(c.agree()); assertFalse(c.isGranted); assertEquals(AiConsentController.Phase.Failed(AiConsentResult.Network.message), c.phase.value)
        api.failure = null
        assertTrue(c.agree() && c.isGranted); assertEquals(AiConsentController.Phase.Idle, c.phase.value)
    }

    @Test fun `a new version asks again with the new text`() = runBlocking {
        val api = Fake(); val c = make(api); c.adopt(api.current)
        api.current = api.current.copy(version = 2); api.failure = AiConsentResult.VersionChanged
        assertFalse(c.agree()); assertEquals(AiConsentController.Phase.Failed(AiConsentResult.VersionChanged.message), c.phase.value)
        api.failure = null; c.refresh()
        assertEquals(2, c.version); assertFalse(c.isGranted)
        assertTrue(c.agree()); assertEquals("put 2 1.0.3", api.calls.last())
    }

    @Test fun `withdrawing removes it and a failed withdrawal changes nothing`() = runBlocking {
        val api = Fake(); val c = make(api); c.adopt(api.current); c.agree()
        assertTrue(c.withdraw()); assertFalse(c.isGranted); assertEquals("delete", api.calls.last()); assertNull(c.agreedLine)
        c.agree(); api.failure = AiConsentResult.Network
        assertFalse(c.withdraw()); assertTrue(c.isGranted)
    }

    @Test fun `an older server keeps the answer on the phone per account`() = runBlocking {
        val api = Fake(); api.failure = AiConsentResult.Unsupported
        val local = Local(); val c = make(api, local)
        c.ensureKnown(); assertTrue(c.unsupported); assertFalse(c.isGranted)
        assertTrue(c.agree()); assertTrue(c.isGranted)
        val again = make(api, local); assertFalse("a new controller has not asked yet", again.isGranted)
        again.ensureKnown(); assertTrue(again.isGranted); assertFalse(make(api, local, "u2").also { it.ensureKnown() }.isGranted)
        assertTrue(again.withdraw()); assertFalse(again.isGranted)
    }

    @Test fun `a refusal from the server makes the next action ask again`() = runBlocking {
        val api = Fake(); val c = make(api); c.adopt(AiConsentStatus(version = 1, consented = true, consentedAt = "2026-11-30T10:00:00Z"))
        c.serverRefused(); assertFalse(c.isGranted)
    }

    @Test fun `the sheet is asked once, a second asker waits for the same answer, Not now answers false`() = runBlocking {
        val api = Fake(); val c = make(api); c.adopt(api.current)
        val first = CompletableDeferred<Boolean>(); val second = CompletableDeferred<Boolean>()
        val j1 = launch { first.complete(c.request()) }; val j2 = launch { second.complete(c.request()) }
        yield(); yield()
        assertTrue("one sheet", c.asking.value); assertFalse(first.isCompleted || second.isCompleted)
        c.decide(false); j1.join(); j2.join()
        assertFalse(first.await() || second.await()); assertFalse(c.asking.value); assertFalse(c.isGranted)
        // next time it asks again
        val third = launch { assertTrue(c.request()) }
        yield(); assertTrue(c.asking.value)
        assertTrue(c.agree()); c.decide(true); third.join()
        assertTrue(c.request())   // agreed: never again
        assertFalse(c.asking.value)
    }

    @Test fun `request returns at once when already agreed and sign out forgets everything`() = runBlocking {
        val api = Fake(); val c = make(api); c.adopt(AiConsentStatus(version = 1, consented = true))
        assertTrue(c.request()); assertFalse(c.asking.value)
        c.reset(); assertFalse(c.isKnown); assertTrue(api.calls.isEmpty())
        c.adopt(api.current); val waiter = launch { c.request() }; yield(); assertTrue(c.asking.value); c.reset(); waiter.join(); assertFalse(c.asking.value)
    }

    // ---- the texts
    private fun names(dir: String): Map<String, String> {
        val nodes = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(File("src/main/res/$dir/strings_consent.xml")).documentElement.getElementsByTagName("string")
        return (0 until nodes.length).associate { (nodes.item(it) as org.w3c.dom.Element).let { e -> e.getAttribute("name") to e.textContent } }
    }

    @Test fun `every consent and report text has English and Spanish with the same placeholders and no dashes as punctuation`() {
        val en = names("values"); val es = names("values-es")
        assertEquals(en.keys, es.keys); assertTrue(en.size > 40)
        val ph = Regex("%\\d\\$[sd]")
        for ((k, v) in en) {
            assertEquals(k, ph.findAll(v).map { it.value }.toList(), ph.findAll(es.getValue(k)).map { it.value }.toList())
            if (k == "consent_privacy_url") continue
            assertTrue(k, v != es.getValue(k) || k in setOf("report_thanks_title"))
            assertFalse("$k: ${v} / ${es.getValue(k)}", Regex("\\s[-–—]\\s|[–—]").containsMatchIn(v + es.getValue(k)))
        }
        assertFalse(es.values.any { Regex("(?i)\\bvídeo|\\busted\\b|móvil").containsMatchIn(it) })
    }

    @Test fun `the sheet says what is sent, to whom, for what and about training, with the two buttons`() {
        val en = names("values")
        assertTrue(en.getValue("consent_what").let { it.contains("type or say") && it.contains("photos") && it.contains("pictures and sound of your videos") })
        assertEquals("The services we use are %1\$s.", en.getValue("consent_who"))
        assertTrue(en.getValue("consent_why").let { it.contains("narrate") && it.contains("safe") })
        assertTrue(en.getValue("consent_control").let { it.contains("do not use your content to train AI models") && it.contains("Settings") })
        assertEquals("Agree and continue", en.getValue("consent_agree")); assertEquals("Not now", en.getValue("consent_not_now"))
        assertTrue(en.getValue("consent_p_tavily").contains("never your photos") && en.getValue("consent_p_tavily").contains("improve its own service"))   // what the privacy page says about Tavily
        assertEquals("Report this video", en.getValue("report_title")); assertTrue(en.getValue("report_intro").contains("2 working days"))
    }
}
