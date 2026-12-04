package com.videomk.app

import com.videomk.app.core.Capabilities
import com.videomk.app.core.ConsentBlock
import com.videomk.app.core.ConsentKind
import com.videomk.app.core.ConsentsApi
import com.videomk.app.core.ConsentsController
import com.videomk.app.core.ConsentsLocal
import com.videomk.app.core.ConsentsResult
import com.videomk.app.core.ConsentsRules
import com.videomk.app.core.ConsentsStatus
import com.videomk.app.core.Txt
import com.videomk.app.core.parseObject
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.yield
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/** R351 consents (docs/R351_CODE_NOTES.md): photo time and place (OFF by default), the Terms/age line (proof only), marketing e-mail (opt-in), withdrawal, and the words in both languages. */
class ConsentsTest {
    @Before fun strings() { Txt.provider = JvmStringProvider() }
    @After fun back() { Txt.provider = JvmStringProvider() }

    private val body = """{"photo_meta": {"version": 1, "granted": true, "at": "2026-12-01T10:00:00Z", "platform": "android", "withdrawn_at": null},
        "terms": {"version": 1, "granted": false, "min_age": 18, "accepted": false},
        "marketing": {"version": 1, "granted": false, "at": "2026-01-01T00:00:00Z", "withdrawn_at": "2026-12-02T10:00:00Z"}, "privacy_url": "https://videomk.com/privacy"}"""

    @Test fun `reads the blocks and keeps a date only for a granted one`() {
        val s = ConsentsStatus.fromJson(parseObject(body))!!
        assertTrue(s.photoMeta.granted); assertEquals("2026-12-01T10:00:00Z", s.photoMeta.at); assertFalse(s.terms.granted); assertFalse(s.marketing.granted)
        assertNull(s.marketing.at); assertEquals("2026-12-02T10:00:00Z", s.marketing.withdrawnAt)
    }

    @Test fun `the AI status or junk is not known and everything is off`() {
        for (bad in listOf("{}", """{"version": 1, "consented": true, "providers": []}""", """{"photo_meta": "x"}""")) assertNull(bad, ConsentsStatus.fromJson(parseObject(bad)))
        assertNull(ConsentsStatus.fromJson(null))
        val none = ConsentsStatus()
        assertFalse(none.photoMeta.granted || none.marketing.granted || none.terms.granted)
        val caps = Capabilities.fromJson(parseObject("""{"aspects": [{"id": "16:9", "ready": true}], "resolutions": [{"id": "1080p"}], "consents": $body}"""))
        assertTrue(caps.consents!!.photoMeta.granted)
        assertNull(Capabilities.fromJson(parseObject("""{"aspects": [{"id": "16:9", "ready": true}], "resolutions": [{"id": "1080p"}], "consents": "nope"}""")).consents)
    }

    @Test fun `maps the server answers and builds the bodies`() {
        assertTrue(ConsentsRules.result(200, body) is ConsentsResult.Ok)
        assertEquals(ConsentsResult.Unauthorized, ConsentsRules.result(401, "{}"))
        assertEquals(ConsentsResult.VersionChanged, ConsentsRules.result(409, """{"code": "consent_version"}"""))
        assertEquals(ConsentsResult.Unsupported, ConsentsRules.result(403, """{"message": "Missing Authentication Token"}"""))
        assertEquals(ConsentsResult.Unsupported, ConsentsRules.result(200, """{"providers": []}"""))   // a server that has not shipped R351
        assertEquals(ConsentsResult.Failed, ConsentsRules.result(500, "{}"))
        val p = ConsentsRules.giveBody(ConsentKind.PhotoMeta, "1.0.3").toString()
        assertTrue(p.contains(""""kind":"photo_meta"""") && p.contains(""""platform":"android"""") && p.contains(""""version":2""") && !p.contains("confirmed"))
        assertTrue(ConsentsRules.giveBody(ConsentKind.Terms, "1").toString().contains(""""confirmed":true"""))
        assertEquals(32, parseObject(ConsentsRules.giveBody(ConsentKind.Marketing, "9".repeat(80)).toString())["app_version"].toString().trim('"').length)
    }

    private class Fake : ConsentsApi {
        var current = ConsentsStatus(); var failure: ConsentsResult? = null; val calls = mutableListOf<String>()
        override suspend fun consents(): ConsentsResult { calls += "get"; return failure ?: ConsentsResult.Ok(current) }
        override suspend fun giveConsent(kind: ConsentKind, appVersion: String): ConsentsResult {
            calls += "put ${kind.wire} $appVersion"; failure?.let { return it }
            val b = ConsentBlock(granted = true, at = "2026-12-01T10:00:00Z")
            current = when (kind) { ConsentKind.PhotoMeta -> current.copy(photoMeta = b); ConsentKind.Terms -> current.copy(terms = b); ConsentKind.Marketing -> current.copy(marketing = b) }
            return ConsentsResult.Ok(current)
        }
        override suspend fun withdrawConsent(kind: ConsentKind): ConsentsResult {
            calls += "delete ${kind.wire}"; failure?.let { return it }
            val b = ConsentBlock(granted = false, withdrawnAt = "2026-12-02T10:00:00Z")
            current = when (kind) { ConsentKind.PhotoMeta -> current.copy(photoMeta = b); ConsentKind.Terms -> current; ConsentKind.Marketing -> current.copy(marketing = b) }
            return ConsentsResult.Ok(current)
        }
    }
    private class Local : ConsentsLocal {
        val askedUsers = mutableSetOf<String>()
        override fun asked(user: String?) = user != null && user in askedUsers
        override fun markAsked(user: String?) { if (user != null) askedUsers += user }
        override var termsPending = false
        override var photoMetaMirror = false
    }
    private fun make(api: Fake, local: Local = Local()) = ConsentsController({ api }, "1.0.3", { "u1" }, local) to local

    @Test fun `a new account has nothing on and the mirror the upload code reads is off`() = runBlocking {
        val (c, l) = make(Fake())
        assertFalse(c.photoMeta || c.marketing); assertFalse(l.photoMetaMirror)
    }

    @Test fun `allow saves first then the mirror says yes and the question does not come again`() = runBlocking {
        val api = Fake(); val (c, l) = make(api)
        val release = c.attachHost()
        val asked = launch { assertTrue(c.askFirstTime()) }
        yield(); yield()
        assertTrue(c.asking.value)
        c.answer(true); asked.join()
        assertTrue(c.photoMeta && l.photoMetaMirror); assertEquals(listOf("get", "put photo_meta 1.0.3"), api.calls); assertFalse(c.asking.value)
        assertTrue(c.askFirstTime()); release()
    }

    @Test fun `not now stores nothing on the server is remembered and the question does not return`() = runBlocking {
        val api = Fake(); val (c, l) = make(api)
        c.attachHost()
        val asked = launch { assertFalse(c.askFirstTime()) }
        yield(); yield()
        c.answer(false); asked.join()
        assertEquals(listOf("get"), api.calls); assertFalse(l.photoMetaMirror); assertTrue(l.asked("u1"))
        assertFalse(c.askFirstTime()); assertFalse(c.asking.value)
    }

    @Test fun `swiping the sheet away is not now`() = runBlocking {
        val (c, l) = make(Fake()); c.attachHost()
        val asked = launch { assertFalse(c.askFirstTime()) }
        yield(); yield(); c.dismiss(); asked.join()
        assertTrue(l.asked("u1") && !c.asking.value)
    }

    @Test fun `without a sheet on screen the app does not wait and works without it`() = runBlocking {
        val (c, _) = make(Fake())
        assertFalse(c.askFirstTime()); assertFalse(c.asking.value)
    }

    @Test fun `a failed save keeps the sheet open with one line and leaves it off`() = runBlocking {
        val api = Fake().apply { failure = ConsentsResult.Network }; val (c, l) = make(api); c.attachHost()
        val asked = launch { c.askFirstTime() }
        yield(); yield()
        api.calls.clear(); api.failure = ConsentsResult.Network
        c.answer(true)
        assertTrue(c.asking.value && !c.photoMeta && !l.photoMetaMirror)
        assertTrue(c.phase.value is ConsentsController.Phase.Failed)
        c.answer(false); asked.join()
    }

    @Test fun `a person who withdrew is not asked again`() = runBlocking {
        val api = Fake(); val (c, l) = make(api); c.attachHost()
        c.setPhotoMeta(true); assertTrue(l.photoMetaMirror)
        assertTrue(c.setPhotoMeta(false)); assertFalse(c.photoMeta || l.photoMetaMirror)
        assertEquals("delete photo_meta", api.calls.last()); assertFalse(c.askFirstTime()); assertFalse(c.asking.value)
    }

    @Test fun `marketing is off until chosen and the withdrawal is recorded by the server`() = runBlocking {
        val api = Fake(); val (c, _) = make(api)
        assertFalse(c.marketing)
        assertTrue(c.setMarketing(true)); assertTrue(c.marketing)
        assertTrue(c.setMarketing(false)); assertFalse(c.marketing); assertNotNull(api.current.marketing.withdrawnAt)
    }

    @Test fun `the sign-in line is recorded once and only for a person who passed it`() = runBlocking {
        val api = Fake(); val (c, l) = make(api)
        c.flushTerms(); assertTrue(api.calls.isEmpty())   // an existing session: nothing recorded, no popup
        c.termsLineShown(); c.flushTerms()
        assertEquals(listOf("put terms 1.0.3"), api.calls); assertFalse(l.termsPending)
        c.flushTerms(); assertEquals(1, api.calls.size)
        val api2 = Fake().apply { failure = ConsentsResult.Network }; val (c2, l2) = make(api2)
        c2.termsLineShown(); c2.flushTerms(); assertTrue(l2.termsPending)   // a network failure stays pending for the next start
        api2.failure = null; c2.flushTerms(); assertFalse(l2.termsPending)
    }

    @Test fun `sign out forgets everything and switches the mirror off`() = runBlocking {
        val (c, l) = make(Fake()); c.setPhotoMeta(true); c.reset()
        assertFalse(c.photoMeta || l.photoMetaMirror); assertNull(c.status.value)
    }

    @Test fun `the question the reasons and the sign-in line are in both languages`() {
        val keys = listOf(com.videomk.app.R.string.consent_photo_title, com.videomk.app.R.string.consent_photo_ask, com.videomk.app.R.string.consent_photo_why, com.videomk.app.R.string.consent_photo_not,
            com.videomk.app.R.string.consent_photo_works, com.videomk.app.R.string.consent_photo_allow, com.videomk.app.R.string.settings_photo_meta, com.videomk.app.R.string.settings_photo_meta_off,
            com.videomk.app.R.string.settings_marketing, com.videomk.app.R.string.settings_marketing_off)
        for (tag in listOf("en", "es")) {
            Txt.provider = JvmStringProvider(tag)
            for (k in keys) assertTrue(Txt.s(k).isNotBlank())
            assertTrue(Txt.s(com.videomk.app.R.string.auth_legal_line, "T", "P").contains("18"))
        }
        Txt.provider = JvmStringProvider()
        assertTrue(Txt.s(com.videomk.app.R.string.consent_photo_ask).contains("your video can tell the story day by day and name the places you visited"))
        assertTrue(Txt.s(com.videomk.app.R.string.consent_photo_not).contains("never sell"))
    }
}
