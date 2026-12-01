package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.HttpUrl.Companion.toHttpUrl
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** R349 (docs/SHARE_LINK_R349.md): the share-link rules and the sheet's flow, on a fake service. USD 0, no network. */
class ShareLinkTest {
    private val tok = "AbCdEfGhIjKlMnOpQrSt_-"
    private val link = "https://share.example.com/$tok"

    private class Fake : ShareLinkApi {
        var live: String? = null
        var failState: ShareLinkFailure? = null; var failCreate: ShareLinkFailure? = null; var failRevoke: ShareLinkFailure? = null
        val created = mutableListOf<Boolean>(); var revoked = 0; var states = 0
        override suspend fun shareState(videoId: String): ShareLinkResult { states++; failState?.let { return ShareLinkResult.Failed(it) }; return live?.let { ShareLinkResult.On(it) } ?: ShareLinkResult.Off }
        override suspend fun shareCreate(videoId: String, replace: Boolean): ShareLinkResult { created += replace; failCreate?.let { return ShareLinkResult.Failed(it) }; live = "https://share.example.com/AbCdEfGhIjKlMnOpQrSt_-"; return ShareLinkResult.On(live!!) }
        override suspend fun shareRevoke(videoId: String): ShareLinkResult { failRevoke?.let { return ShareLinkResult.Failed(it) }; revoked++; live = null; return ShareLinkResult.Off }
    }

    // ---- rules
    @Test fun `only a real share address is accepted`() {
        assertTrue(ShareLinkRules.isShareUrl(link))
        for (bad in listOf("http://share.example.com/$tok", "https://share.example.com/short", "https://share.example.com/$tok/x", "https://share.example.com/$tok?a=1", "https://u:p@share.example.com/$tok",
            "javascript:alert(1)", "", "https://share.example.com/$tok#x", "https://share.example.com/", "not a url")) assertFalse(bad, ShareLinkRules.isShareUrl(bad))
    }

    @Test fun `parses the answers of the server`() {
        assertEquals(ShareLinkResult.On(link, 1764590000L), ShareLinkRules.parse(200, """{"shared":true,"token":"$tok","url":"$link","created_at":1764590000}"""))
        assertEquals(ShareLinkResult.Off, ShareLinkRules.parse(200, """{"shared":false}"""))
        assertEquals(ShareLinkResult.Failed(ShareLinkFailure.Server), ShareLinkRules.parse(200, """{"shared":true,"url":"https://evil.example/x"}"""))
        assertEquals(ShareLinkResult.Failed(ShareLinkFailure.Notice), ShareLinkRules.parse(400, """{"code":"notice_required"}"""))
        assertEquals(ShareLinkResult.Failed(ShareLinkFailure.NotReady), ShareLinkRules.parse(409, """{"code":"not_ready"}"""))
        assertEquals(ShareLinkResult.Failed(ShareLinkFailure.Unauthorized), ShareLinkRules.parse(403, "{}"))
        assertEquals(ShareLinkResult.Failed(ShareLinkFailure.Server), ShareLinkRules.parse(500, "not json"))
        assertEquals(ShareLinkResult.Off, ShareLinkRules.parseRevoke(200, """{"shared":false,"was_shared":true}"""))
        assertEquals(ShareLinkResult.Failed(ShareLinkFailure.Server), ShareLinkRules.parseRevoke(200, """{"shared":true}"""))   // never reads a failed turn-off as off
        assertEquals(ShareLinkResult.Failed(ShareLinkFailure.Server), ShareLinkRules.parseRevoke(500, ""))
    }

    @Test fun `every create carries the version of the warning and replace only when asked`() {
        assertEquals("v1", ShareLinkNotice.VERSION)
        val a = ShareLinkRules.createBody(false); assertEquals(setOf("notice"), a.keys); assertEquals("v1", a["notice"]!!.jsonPrimitive.content)
        val b = ShareLinkRules.createBody(true); assertEquals(setOf("notice", "replace"), b.keys); assertEquals("true", b["replace"]!!.jsonPrimitive.content)
    }

    @Test fun `the choices are link, file, download in that order`() {
        assertEquals(listOf(ShareChoice.Link, ShareChoice.File, ShareChoice.Download), ShareLinkChoices.available(true, true))
        assertEquals(listOf(ShareChoice.Link, ShareChoice.File), ShareLinkChoices.available(true, false))
        assertEquals(listOf(ShareChoice.File, ShareChoice.Download), ShareLinkChoices.available(false, true))
    }

    @Test fun `no share address in the config means no link, and only https counts`() {
        val a = "https://api.example.com/prod"; val d = "https://auth.example.com"
        assertNull(AppConfig.from(a, d, "c")!!.shareBase)
        assertNull(AppConfig.from(a, d, "c", shareBase = "http://x.example")!!.shareBase)
        assertEquals("s.example", AppConfig.from(a, d, "c", shareBase = "https://s.example")!!.shareBase!!.host)
        assertNull(AppConfig.from(a, d, "c", shareBase = "")!!.shareBase)
    }

    // ---- flow
    @Test fun `opens as on or off from the server every time`() = runTest {
        val api = Fake(); val f = ShareLinkFlow(api, "v1")
        assertEquals(ShareStage.Loading, f.stage.value)
        f.load(); assertEquals(ShareStage.Off(), f.stage.value)
        api.live = link; f.load(); assertEquals(ShareStage.On(link), f.stage.value); assertEquals(2, api.states)   // read again on every open, never assumed
    }

    @Test fun `a failed load offers try again and reloads`() = runTest {
        val api = Fake().apply { failState = ShareLinkFailure.Network }; val f = ShareLinkFlow(api, "v1")
        f.load(); assertEquals(ShareStage.Failed(ShareProblem.Load, ShareStage.Off()), f.stage.value)
        api.failState = null; api.live = link; f.retry(); assertEquals(ShareStage.On(link), f.stage.value)
    }

    @Test fun `creates only from off and only once`() = runTest {
        val api = Fake(); val f = ShareLinkFlow(api, "v1")
        f.create(); assertTrue("not before the sheet has read the state", api.created.isEmpty())
        f.load(); f.create(); assertEquals(ShareStage.On(link), f.stage.value); assertEquals(listOf(false), api.created)
        f.create(); assertEquals("a second tap on a live link makes nothing", listOf(false), api.created)
    }

    @Test fun `a failed create keeps the link off and a video not ready is said so`() = runTest {
        val api = Fake(); val f = ShareLinkFlow(api, "v1"); f.load()
        api.failCreate = ShareLinkFailure.Network; f.create(); assertEquals(ShareStage.Failed(ShareProblem.Create, ShareStage.Off()), f.stage.value)
        f.retry(); assertEquals(ShareStage.Off(), f.stage.value)
        api.failCreate = ShareLinkFailure.NotReady; f.create(); assertEquals(ShareStage.Failed(ShareProblem.NotReady, ShareStage.Off()), f.stage.value)
    }

    @Test fun `turning off asks first and revokes only on the second tap`() = runTest {
        val api = Fake().apply { live = link }; val f = ShareLinkFlow(api, "v1"); f.load()
        f.confirmTurnOff(); assertEquals("no confirmation, no revoke", 0, api.revoked); assertEquals(ShareStage.On(link), f.stage.value)
        f.askTurnOff(); assertEquals(ShareStage.ConfirmOff(link), f.stage.value)
        f.keepOn(); assertEquals(ShareStage.On(link), f.stage.value); assertEquals(0, api.revoked)
        f.askTurnOff(); f.confirmTurnOff()
        assertEquals(1, api.revoked); assertEquals(ShareStage.Off(wasOn = true), f.stage.value); assertNull(f.url)
    }

    @Test fun `a failed turn off never pretends it worked`() = runTest {
        val api = Fake().apply { live = link; failRevoke = ShareLinkFailure.Network }; val f = ShareLinkFlow(api, "v1")
        f.load(); f.askTurnOff(); f.confirmTurnOff()
        assertEquals(ShareStage.Failed(ShareProblem.TurnOff, ShareStage.On(link)), f.stage.value); assertEquals("the link is still shown as ON", link, f.url)
        api.failRevoke = null; f.retry(); assertEquals(ShareStage.On(link), f.stage.value)
    }

    @Test fun `a turned off link makes a new one`() = runTest {
        val api = Fake().apply { live = link }; val f = ShareLinkFlow(api, "v1")
        f.load(); f.askTurnOff(); f.confirmTurnOff(); assertEquals(ShareStage.Off(wasOn = true), f.stage.value)
        f.create(); assertEquals(ShareStage.On(link), f.stage.value); assertEquals(listOf(false), api.created)
    }

    @Test fun `no share service is a failed load, not a crash`() = runTest {
        val f = ShareLinkFlow(null, "v1")
        f.load(); assertEquals(ShareStage.Failed(ShareProblem.Load, ShareStage.Off()), f.stage.value)
        f.create(); assertEquals(ShareStage.Failed(ShareProblem.Load, ShareStage.Off()), f.stage.value)
    }

    @Test fun `the strings exist in both languages`() {
        val names = Regex("""name="(sharel_[a-z_]+)"""")
        val en = names.findAll(java.io.File("src/main/res/values/strings_sharelink.xml").readText()).map { it.groupValues[1] }.toSet()
        val es = names.findAll(java.io.File("src/main/res/values-es/strings_sharelink.xml").readText()).map { it.groupValues[1] }.toSet()
        assertEquals(en, es); assertTrue(en.size >= 30)
        assertTrue(java.io.File("src/main/res/values-es/strings_sharelink.xml").readText().contains("Cualquiera con este enlace puede ver este video. No puede descargarlo. Puedes desactivar el enlace cuando quieras."))
    }
}
