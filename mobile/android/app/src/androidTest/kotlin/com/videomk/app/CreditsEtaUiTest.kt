package com.videomk.app

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.Until
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * R263: the Credits sheet for an unlimited (test) account and a Free account, and the Videos card with the server's time line and the stalled one, on the debug build's fakes (no account, no network).
 * Each case runs in its own `am instrument` call (the fakes are chosen at process start): `-e vmode unlimited|free|eta|stalled -e shots <folder>`.
 */
@RunWith(AndroidJUnit4::class)
class CreditsEtaUiTest {
    private val device get() = Ui.device
    private val files get() = Ui.context.filesDir
    private val args get() = InstrumentationRegistry.getArguments()
    private val es get() = args.getString("lang") == "es"   // the words asserted below are English; a Spanish run only takes the captures
    private val mode get() = args.getString("vmode") ?: "unlimited"
    private fun flag(name: String, content: String? = "") { File(files, name).let { if (content == null) it.delete() else it.writeText(content) } }
    private fun fakeToken(): String {
        val enc = java.util.Base64.getUrlEncoder().withoutPadding()
        return enc.encodeToString("{\"alg\":\"none\"}".toByteArray()) + "." + enc.encodeToString("{\"sub\":\"sheet-tester\",\"email\":\"tester@example.com\",\"exp\":${System.currentTimeMillis() / 1000 + 86400}}".toByteArray()) + ".sig"
    }
    private fun shot(name: String) {
        val dir = args.getString("shots") ?: return
        val d = File(Ui.context.getExternalFilesDir(null), "looks/$dir").apply { mkdirs() }
        Thread.sleep(500)
        device.takeScreenshot(File(d, "$name.png"))
    }

    @Before fun setUp() {
        flag("fake_backend"); flag("fake_intake", "ok")
        for (other in listOf("fake_plan", "fake_deck", "fake_balance", "fake_finish", "fake_making", "fake_many", "fake_empty_home", "fake_social", "fake_looks", "fake_media", "fake_videos", "fake_failed", "fake_eta")) flag(other, null)
        flag("fake_making", "plain")
        when (mode) { "unlimited" -> flag("fake_plan", "unlimited"); "free" -> flag("fake_plan", "free"); "eta" -> flag("fake_eta", "server"); "stalled" -> flag("fake_eta", "stalled") }
        Ui.context.getSharedPreferences("videomk_create", 0).edit().clear().commit()
        Ui.launch(signedIn = true, tokens = fakeToken() to "")
        Ui.require("balanceChip", 30_000)
        Thread.sleep(1200)
    }

    @Test fun unlimited() {
        Ui.require("balanceChip").click(); Ui.require("creditsSheet", 15_000); Thread.sleep(800)
        assertFalse("no 999", device.hasObject(By.textContains("999")))
        assertFalse("no Max", device.hasObject(By.text("Max"))); assertFalse(Ui.has("plansSoon"))
        Ui.require("planRow")
        if (!es) { assertEquals("Unlimited", Ui.require("balanceValue").text); assertTrue(device.hasObject(By.text("Test"))) }
        shot("01-credits-unlimited")
    }

    @Test fun free() {
        Ui.require("balanceChip").click(); Ui.require("creditsSheet", 15_000); Thread.sleep(800)
        assertEquals("2", Ui.require("balanceValue").text)
        Ui.require("plansSoon"); assertTrue(device.hasObject(By.textContains("You see the price before you start")))
        shot("02-credits-free")
    }

    /** The Making card is one merged node: its words are in the description TalkBack reads. */
    private fun cardSays(text: String, timeoutMs: Long = 20_000) = device.wait(Until.findObject(By.descContains(text)), timeoutMs)

    @Test fun eta() {
        val say = if (es) "Faltan unos 12 min" else "About 12 min left"
        assertTrue(cardSays(say) != null)
        Thread.sleep(6000); assertTrue("no countdown between polls", cardSays(say) != null)
        shot("03-videos-server-time")
    }

    @Test fun stalled() {
        assertTrue(cardSays("Taking longer than usual") != null)
        shot("04-videos-stalled")
    }
}
