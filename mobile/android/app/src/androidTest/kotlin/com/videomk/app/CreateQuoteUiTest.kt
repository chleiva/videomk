package com.videomk.app

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Shader
import androidx.lifecycle.ViewModelProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.runner.lifecycle.ActivityLifecycleMonitorRegistry
import androidx.test.runner.lifecycle.Stage
import androidx.test.uiautomator.By
import androidx.test.uiautomator.Until
import com.videomk.app.core.ClipEntry
import com.videomk.app.core.ClipPhase
import com.videomk.app.core.DraftPhoto
import com.videomk.app.ui.AttachedPhoto
import com.videomk.app.ui.ComposerViewModel
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.ByteArrayOutputStream
import java.io.File

/**
 * R249: the server quote and the eager uploads on the screen (docs/ANDROID_CREATE_C3_QUOTE_2026-11-30.md). Debug build's fake server (`fake_quote`, `fake_upload`, `fake_net`, `fake_price_changed`),
 * no account, no network, USD 0. What a person sees and a screen reader reads: the price on Create and the one time line, the one fit line with "Use N min", "Waiting for Wi-Fi" with its one tap,
 * "N didn't upload" with Try again, the 409 line in place, the pending card that waits for Wi-Fi, and what the video used. `-e shots <folder>` takes the captures.
 */
@RunWith(AndroidJUnit4::class)
class CreateQuoteUiTest {
    private val device get() = Ui.device
    private val files get() = Ui.context.filesDir
    private fun flag(name: String, content: String? = "") { File(files, name).let { if (content == null) it.delete() else it.writeText(content) } }
    private val shots: String? get() = InstrumentationRegistry.getArguments().getString("shots")
    private fun shot(name: String) {
        if (shots == null) return
        val dir = File(Ui.context.getExternalFilesDir(null), "looks/${shots}").apply { mkdirs() }
        Thread.sleep(500)
        device.takeScreenshot(File(dir, "$name.png"))
    }
    private fun fakeToken(): String {
        val enc = java.util.Base64.getUrlEncoder().withoutPadding()
        return enc.encodeToString("{\"alg\":\"none\"}".toByteArray()) + "." + enc.encodeToString("{\"sub\":\"quote-tester\",\"email\":\"quote@example.com\",\"exp\":${System.currentTimeMillis() / 1000 + 86400}}".toByteArray()) + ".sig"
    }

    /** A failure leaves a capture to look at (when shots are on). */
    @get:org.junit.Rule val onFailure = object : org.junit.rules.TestWatcher() { override fun failed(e: Throwable?, d: org.junit.runner.Description?) { if (shots != null) shot("FAILED_" + (d?.methodName ?: "").take(40)) } }

    @Before fun setUp() {
        flag("fake_backend"); flag("fake_intake", "ok"); flag("fake_balance", "40")
        for (other in listOf("fake_plan", "fake_deck", "fake_finish", "fake_making", "fake_many", "fake_empty_home", "fake_social", "fake_looks", "fake_looks_media", "fake_video", "fake_videos", "fake_media", "fake_leftout", "fake_price_changed", "fake_upload", "fake_net", "fake_quote", "fake_no_finished")) flag(other, null)
        Ui.context.getSharedPreferences("videomk_create", 0).edit().clear().commit()
        Ui.context.getSharedPreferences("videomk_settings", 0).edit().putBoolean("media_privacy_seen", true).putBoolean("media_select_hint_seen", true).putBoolean("uploads_mobile_always", false).commit()
        File(files, "create_draft").deleteRecursively()
    }
    @After fun tearDown() { for (f in listOf("fake_quote", "fake_upload", "fake_net", "fake_price_changed", "fake_leftout", "fake_balance")) flag(f, null); File(files, "create_draft").deleteRecursively() }

    private fun said(n: androidx.test.uiautomator.UiObject2): String = (listOfNotNull(n.contentDescription, n.text) + n.children.map { said(it) }).joinToString(" | ")
    private fun open() { Ui.launch(signedIn = true, tokens = fakeToken() to ""); Ui.openCreate(); Ui.require("sendButton"); Thread.sleep(800); settle() }
    private fun settle() {
        var last = Ui.require("photoButton").visibleBounds; var same = 0
        for (i in 1..60) { Thread.sleep(400); val now = Ui.require("photoButton").visibleBounds; if (now == last) { if (++same >= 6) return } else { same = 0; last = now } }
    }
    private fun hideKeyboard() {
        if (device.executeShellCommand("dumpsys input_method").contains("mInputShown=true")) device.pressBack()
        for (i in 1..12) { if (!device.executeShellCommand("dumpsys input_method").contains("mInputShown=true")) break; Thread.sleep(250) }
        Thread.sleep(600); settle()
    }
    private fun composer(): ComposerViewModel {
        var vm: ComposerViewModel? = null
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            val activity = ActivityLifecycleMonitorRegistry.getInstance().getActivitiesInStage(Stage.RESUMED).first() as MainActivity
            vm = ViewModelProvider(activity)[ComposerViewModel::class.java]
        }
        return vm!!
    }
    private fun scene(w: Int, h: Int, seed: Int): Bitmap {
        val palettes = listOf(0xFF2E6FA7 to 0xFF8EC6A0, 0xFFB5543C to 0xFF3A2A5C, 0xFFD9A066 to 0xFF6B4F8E, 0xFF5C8F6B to 0xFFA7C7E7, 0xFF7A8FA6 to 0xFF3E5C76)
        val (a, b) = palettes[seed % palettes.size]
        val bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        Canvas(bmp).apply {
            drawPaint(Paint().apply { shader = LinearGradient(0f, 0f, w.toFloat(), h.toFloat(), a.toInt(), b.toInt(), Shader.TileMode.CLAMP) })
            drawCircle(w * (0.25f + 0.1f * (seed % 6)), h * 0.3f, h * 0.14f, Paint().apply { color = 0xFFFFE9A8.toInt() })
            drawRect(0f, h * 0.72f, w.toFloat(), h.toFloat(), Paint().apply { color = 0x66000000 })
        }
        return bmp
    }
    private fun jpeg(b: Bitmap) = ByteArrayOutputStream().also { b.compress(Bitmap.CompressFormat.JPEG, 80, it) }.toByteArray()
    private fun clip(i: Int) = ClipEntry("c$i", "clip", ClipPhase.Ready, true, true, (6 + (i * 7) % 40) * 1000L, 1920, 1080, jpeg(scene(160, 90, i + 2)), "s$i")

    /** Photos that are already up (nothing to show on their tiles) and videos that are ready. */
    private fun fill(photos: Int, videos: Int = 0) {
        val vm = composer()
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            vm.photos.clear()
            repeat(photos) { i -> vm.photos.add(AttachedPhoto(thumbnail = scene(120, 120, i))) }
            vm.debugSetClips((0 until videos).map { clip(it) })
        }
        Thread.sleep(900)
    }

    /** Photos on the REAL upload queue (a small file each; [declared] bytes are what the Wi-Fi rule counts), as the picker would have put them. */
    private fun queued(n: Int, declared: Long = 800_000L) {
        val vm = composer()
        val dir = File(files, "create_draft").apply { mkdirs() }
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            repeat(n) { i ->
                val id = "q$i-${System.nanoTime()}"; val f = File(dir, "$id.jpg"); f.writeBytes(jpeg(scene(200, 200, i)))
                vm.photos.add(AttachedPhoto(id = id, thumbnail = scene(120, 120, i), file = f, bytes = f.length()))
                vm.photoQueue.add(DraftPhoto(id, f, declared))
            }
        }
        Thread.sleep(600)
    }

    private fun typePrompt(text: String) { val vm = composer(); InstrumentationRegistry.getInstrumentation().runOnMainSync { vm.text = text }; Thread.sleep(400) }

    // ---- the price and the time, from the server

    @Test fun thePriceOnCreateAndTheOneTimeLineComeFromTheQuote() {
        flag("fake_quote", "v1 price=3 eta=450")
        open(); typePrompt("A video about my trip to the mountains"); fill(40); hideKeyboard()
        val line = Ui.require("estimateLine"); assertEquals("Takes about 8 min. You can leave the app.", line.text)   // eta high 450 s: 7.5 min, rounded up
        assertTrue("the price on Create is the server's 3", said(Ui.require("sendButton")).contains("3"))
        assertFalse("no per-video line and no price line", device.hasObject(By.textContains("credits ·")))
        shot("01_price_and_time")
        // a short estimate shows nothing
        flag("fake_quote", "v1 price=3 eta=100"); composer().setLength(2.0); Thread.sleep(2500)
        assertFalse("under 3 minutes: no time line", Ui.has("estimateLine"))
    }

    @Test fun moreThanFitsIsOneCalmLineWithOneTapToTheLengthThatFits() {
        flag("fake_quote", "v1")
        open(); typePrompt("The best moments of the year"); fill(75, 22); composer().setLength(2.0); hideKeyboard(); Thread.sleep(2500)
        val fit = Ui.require("fitLine"); assertTrue(said(fit), said(fit).contains("That's a lot for 2 min. Some won't make it in."))
        assertTrue("one tap", Ui.has("fitUse")); assertTrue(said(Ui.require("fitUse")).contains("Use 5 min"))
        assertFalse("never the phone's own hint beside it", Ui.has("photoCapacityHint"))
        shot("02_fit_use")
        Ui.require("fitUse").click(); Thread.sleep(2500)
        assertFalse("the line goes away once everything fits", Ui.has("fitLine"))
        assertTrue(said(Ui.require("pillLength")).contains("5 min"))
    }

    @Test fun anOlderServerKeepsTheOneHintOfTheApp() {
        open(); typePrompt("The best moments of the year"); fill(75, 0); composer().setLength(1.0); hideKeyboard(); Thread.sleep(1500)
        assertFalse(Ui.has("fitLine")); assertFalse(Ui.has("estimateLine"))
    }

    @Test fun aPlanLimitIsOneLineInTheServersNumbers() {
        flag("fake_quote", "v1 plan")
        open(); typePrompt("The best moments of the year"); fill(45, 0); hideKeyboard(); Thread.sleep(2500)
        assertTrue(said(Ui.require("limitLine")).contains("Your Free plan allows 30 in one video."))
        shot("03_plan_limit")
    }

    // ---- uploads when attached

    @Test fun onMobileDataALotWaitsForWifiWithOneTapAndNoDialog() {
        flag("fake_net", "metered"); flag("fake_upload", "slow")
        open(); typePrompt("A video of the farm"); queued(4, declared = 60L * 1024 * 1024); hideKeyboard(); Thread.sleep(1500)
        assertEquals("Waiting for Wi-Fi", Ui.require("attachStatus").text.removePrefix("· "))
        assertTrue("one tap", Ui.has("attachMobileData")); assertFalse("never a dialog or a sheet", Ui.has("createSheet"))
        shot("04_waiting_for_wifi")
        Ui.require("attachMobileData").click()
        for (i in 1..30) { if (!Ui.has("attachStatus")) break; Thread.sleep(500) }
        assertFalse("everything went up", Ui.has("attachStatus") && Ui.require("attachStatus").text.contains("Wi-Fi"))
    }

    @Test fun smallUploadsGoWithoutAnyWordAndAnOfflinePhoneSaysWaitingForConnection() {
        flag("fake_net", "offline")
        open(); typePrompt("A video of the farm"); queued(3); hideKeyboard(); Thread.sleep(1500)
        assertEquals("Waiting for connection", Ui.require("attachStatus").text.removePrefix("· ")); assertFalse("nothing to tap: it goes on by itself", Ui.has("attachMobileData") || Ui.has("attachRetry"))
        shot("05_waiting_for_connection")
        flag("fake_net", "wifi"); composer().let { InstrumentationRegistry.getInstrumentation().runOnMainSync { (Ui.context.applicationContext as VideoMkApp).container.uploadGate.bump() } }
        for (i in 1..30) { if (!Ui.has("attachStatus")) break; Thread.sleep(500) }
        assertFalse(Ui.has("attachStatus"))
    }

    @Test fun photosThatDidNotUploadAreOneLineWithTryAgain() {
        flag("fake_upload", "fail")
        open(); typePrompt("A video of the farm"); queued(3); hideKeyboard()
        for (i in 1..60) { if (Ui.has("attachStatus") && Ui.require("attachStatus").text.contains("didn't upload")) break; Thread.sleep(500) }
        assertEquals("3 didn't upload", Ui.require("attachStatus").text.removePrefix("· ")); assertTrue(Ui.has("attachRetry"))
        shot("06_upload_failed")
        flag("fake_upload", null); Ui.require("attachRetry").click()
        for (i in 1..30) { if (!Ui.has("attachStatus")) break; Thread.sleep(500) }
        assertFalse("Try again sent them", Ui.has("attachStatus"))
    }

    @Test fun createStaysUsableWhileUploadsRunAndTheRequestWaitsForWifiOnTheVideosTab() {
        flag("fake_net", "metered"); flag("fake_upload", "slow")
        open(); typePrompt("A video about our farm and the animals"); queued(3, declared = 60L * 1024 * 1024); hideKeyboard(); Thread.sleep(1000)
        Ui.require("sendButton").click()
        val card = Ui.require("pendingRow", 30_000); Thread.sleep(1200)
        assertTrue(said(card), said(card).contains("Waiting for Wi-Fi")); assertTrue("one tap on the card", Ui.has("pendingMobileData"))
        shot("07_pending_waiting_for_wifi")
    }

    // ---- the price changed

    @org.junit.Ignore("R340: a price change now re-reviews silently and shows the new number in the confirmation card (no 'The price is now N credits' line); rewrite on a device with the fake review")
    @Test fun aPriceThatChangedIsOneCalmLineInPlaceAndTheNextTapGoesThrough() {
        flag("fake_quote", "v1 price=6"); open(); typePrompt("A video about our farm and the animals"); fill(5); hideKeyboard(); Thread.sleep(2000)
        flag("fake_quote", "v1 price=8"); flag("fake_price_changed", "8")
        Ui.require("sendButton").click()
        val line = Ui.require("priceChangedLine", 20_000); assertEquals("The price is now 8 credits. Tap Create to go on.", said(line))
        assertTrue("Create is still here, no dialog", Ui.has("sendButton") && !Ui.has("createSheet"))
        Thread.sleep(2500)
        assertTrue("the new price is on the button", said(Ui.require("sendButton")).contains("8"))
        shot("08_price_changed")
        Ui.require("sendButton").click()
        Ui.waitGone("composerField", 20_000); assertFalse(Ui.has("composerField"))
    }

    // ---- what the video used

    @Test fun aFinishedVideoSaysWhatItUsedOnceInTheServersWords() {
        flag("fake_leftout"); flag("fake_no_finished", null)
        Ui.launch(signedIn = true, tokens = fakeToken() to ""); Thread.sleep(2500)
        Ui.clickText("How bees make honey"); Thread.sleep(1500)
        assertEquals("Your video uses 26 of your 102 photos and videos, the ones that fit its length best.", Ui.require("leftOutLine").text)
        assertEquals("said once", 1, device.findObjects(Ui.res("leftOutLine")).size)
        shot("09_left_out_line")
    }

    // ---- captures in any theme, text size and language (no English assertions): `-e shots light|large|es`

    @Test fun captures() {
        if (shots == null) return
        flag("fake_quote", "v1 eta=450"); open(); typePrompt("The best moments of the year"); fill(75, 22); composer().setLength(2.0); hideKeyboard(); Thread.sleep(2500); shot("c1_fit_use")
        flag("fake_quote", null); composer().setLength(1.0); fill(0, 0)
        flag("fake_quote", "v1 price=3 eta=450"); flag("fake_net", "metered"); flag("fake_upload", "slow"); queued(4, declared = 60L * 1024 * 1024); Thread.sleep(2500); shot("c2_waiting_for_wifi")
        flag("fake_net", "wifi"); Ui.require("attachMobileData").click(); for (i in 1..40) { if (!Ui.has("attachStatus")) break; Thread.sleep(500) }; shot("c3_price_and_time")
        flag("fake_upload", "fail"); flag("fake_net", null); composer().let { vm -> InstrumentationRegistry.getInstrumentation().runOnMainSync { vm.photoQueue.clear(); vm.photos.clear() } }
        queued(3); for (i in 1..60) { if (Ui.has("attachRetry")) break; Thread.sleep(500) }; shot("c4_upload_failed")
    }
}
