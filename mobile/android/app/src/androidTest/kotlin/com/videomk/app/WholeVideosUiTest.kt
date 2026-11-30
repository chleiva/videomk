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
import com.videomk.app.core.RawItem
import com.videomk.app.ui.ComposerViewModel
import org.junit.After
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * R253: one Create for photos and videos of ANY length, and the progress that follows (docs/ANDROID_WHOLE_VIDEOS_PROGRESS_2026-11-30.md). Debug build's fake server (`fake_whole`, `fake_net`, `fake_phase`,
 * `fake_quote`), no account, no network, USD 0: a 20-minute phone video uploads whole (parts and progress are the real code, the bytes are simulated), Create is tapped while it goes up, the Videos row
 * and the progress detail follow each phase the server reports. `-e shots <folder>` takes the captures.
 */
@RunWith(AndroidJUnit4::class)
class WholeVideosUiTest {
    private val device get() = Ui.device
    private val files get() = Ui.context.filesDir
    private fun flag(name: String, content: String? = "") { File(files, name).let { if (content == null) it.delete() else it.writeText(content) } }
    private val shots: String? get() = InstrumentationRegistry.getArguments().getString("shots")
    private fun shot(name: String) {
        if (shots == null) return
        val dir = File(Ui.context.getExternalFilesDir(null), "looks/${shots}").apply { mkdirs() }
        Thread.sleep(700)
        device.takeScreenshot(File(dir, "$name.png"))
    }
    private fun fakeToken(): String {
        val enc = java.util.Base64.getUrlEncoder().withoutPadding()
        return enc.encodeToString("{\"alg\":\"none\"}".toByteArray()) + "." + enc.encodeToString("{\"sub\":\"whole-tester\",\"email\":\"whole@example.com\",\"exp\":${System.currentTimeMillis() / 1000 + 86400}}".toByteArray()) + ".sig"
    }

    @get:org.junit.Rule val onFailure = object : org.junit.rules.TestWatcher() { override fun failed(e: Throwable?, d: org.junit.runner.Description?) { if (shots != null) shot("FAILED_" + (d?.methodName ?: "").take(40)) } }

    @Before fun setUp() {
        flag("fake_backend"); flag("fake_intake", "ok"); flag("fake_balance", "40"); flag("fake_media"); flag("fake_whole", "slow")
        for (other in listOf("fake_plan", "fake_deck", "fake_finish", "fake_making", "fake_many", "fake_empty_home", "fake_social", "fake_looks", "fake_looks_media", "fake_video", "fake_videos", "fake_leftout", "fake_price_changed", "fake_upload", "fake_net", "fake_quote", "fake_no_finished", "fake_phase")) flag(other, null)
        Ui.context.getSharedPreferences("videomk_create", 0).edit().clear().commit()
        Ui.context.getSharedPreferences("videomk_settings", 0).edit().putBoolean("media_privacy_seen", true).putBoolean("media_select_hint_seen", true).putBoolean("uploads_mobile_always", false).commit()
        Ui.context.getSharedPreferences("video_eta", 0).edit().clear().commit()
        File(files, "create_draft").deleteRecursively(); File(files, "create_queue").deleteRecursively(); File(files, "whole-videos").deleteRecursively()   // what an earlier test left (saved requests, whole videos)
    }
    @After fun tearDown() {
        for (f in listOf("fake_whole", "fake_net", "fake_quote", "fake_phase", "fake_media", "fake_balance")) flag(f, null)
        InstrumentationRegistry.getInstrumentation().runOnMainSync { (Ui.context.applicationContext as VideoMkApp).container.wholeVideos?.clearAll() }
        File(files, "create_draft").deleteRecursively()
    }

    private fun said(n: androidx.test.uiautomator.UiObject2): String = (listOfNotNull(n.contentDescription, n.text) + n.children.map { said(it) }).joinToString(" | ")
    private fun open() {
        Ui.launch(signedIn = true, tokens = fakeToken() to ""); InstrumentationRegistry.getInstrumentation().runOnMainSync { (Ui.context.applicationContext as VideoMkApp).container.wholeVideos?.clearAll() }
        Ui.openCreate(); Ui.require("sendButton"); Thread.sleep(800); settle()
    }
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
    private fun typePrompt(text: String) { val vm = composer(); InstrumentationRegistry.getInstrumentation().runOnMainSync { vm.text = text }; Thread.sleep(400) }

    private fun poster(n: Int): String {
        val w = 384; val h = 216
        val bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        Canvas(bmp).apply {
            drawPaint(Paint().apply { shader = LinearGradient(0f, 0f, w.toFloat(), h.toFloat(), 0xFF2E6FA7.toInt(), 0xFF8EC6A0.toInt(), Shader.TileMode.CLAMP) })
            drawCircle(w * 0.7f, h * 0.3f, h * 0.14f, Paint().apply { color = 0xFFFFE9A8.toInt() })
            drawRect(0f, h * 0.72f, w.toFloat(), h.toFloat(), Paint().apply { color = 0x66000000 })
        }
        val f = File(Ui.context.cacheDir, "whole_poster_$n.jpg"); f.outputStream().use { bmp.compress(Bitmap.CompressFormat.JPEG, 80, it) }
        return f.absolutePath
    }

    /** A phone video of 20 minutes and 14 seconds, 4.2 GB, put on the real whole-video queue as the picker's route does. */
    private fun addWhole(n: Int = 1, sizeBytes: Long = 4_200_000_000L, seconds: Long = 1214) {
        val vm = composer()
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            vm.debugAddWhole((1..n).map { i -> RawItem("w${System.nanoTime()}-$i", "content://fake/$i", sizeBytes, "video/mp4", durationMs = seconds * 1000L, poster = poster(i), hasAudio = true) })
        }
        Thread.sleep(600)
    }

    private fun statusText(): String = Ui.find("attachStatus", 3_000)?.text?.removePrefix("· ").orEmpty()

    // ---- A: a 20-minute phone video uploads whole, with no warning, and Create does not wait for it

    @Test fun aTwentyMinuteVideoUploadsWholeWithNoWarning() {
        flag("fake_quote", "v2 eta=900")
        open(); typePrompt("The best moments of our day at the lake"); addWhole(); hideKeyboard()
        for (i in 1..40) { if (statusText().startsWith("Uploading")) break; Thread.sleep(500) }
        assertTrue(statusText(), statusText().startsWith("Uploading"))
        Thread.sleep(14_000)   // a good part of the real share is up
        val tile = said(Ui.require("clipTile"))
        assertTrue(tile, tile.contains("20:14") && tile.contains("uploading"))
        assertFalse("no warning about the length, no '15 s' anywhere", device.hasObject(By.textContains("too long")) || device.hasObject(By.textContains("15 s")) || device.hasObject(By.textContains("first 15")))
        assertFalse("never a question or a sheet", Ui.has("createSheet"))
        assertTrue("one time line from the server", said(Ui.require("estimateLine")).contains("Takes about 15 min. You can leave the app."))
        shot("r253_01_create_20min_uploading")
        Ui.require("sendButton").click()   // Create is tapped while the video goes up
        val card = Ui.require("pendingRow", 30_000); Thread.sleep(1500)
        assertTrue(said(card), said(card).contains("Uploading"))
        shot("r253_02_videos_row_uploading")
    }

    // ---- waiting for Wi-Fi on a pending Create, and the failed upload

    @Test fun onMobileDataAWholeVideoWaitsForWifiOnTheCardWithOneTap() {
        flag("fake_net", "metered"); flag("fake_quote", "v2 eta=900")
        open(); typePrompt("The best moments of our day at the lake"); addWhole(); hideKeyboard(); Thread.sleep(1500)
        assertTrue(statusText(), statusText().contains("Waiting for Wi-Fi")); assertTrue("one tap", Ui.has("attachMobileData")); assertFalse("never a dialog", Ui.has("createSheet"))
        shot("r253_03_create_waiting_for_wifi")
        Ui.require("sendButton").click()
        val card = Ui.require("pendingRow", 30_000); Thread.sleep(1500)
        assertTrue(said(card), said(card).contains("Waiting for Wi-Fi") && said(card).contains("4.2 GB to send")); assertTrue(Ui.has("pendingMobileData"))
        shot("r253_04_videos_row_waiting_for_wifi")
        Ui.require("pendingMobileData").click(); Thread.sleep(4000)
        assertFalse("it goes now", said(Ui.require("pendingRow")).contains("Waiting for Wi-Fi"))
    }

    @Test fun aWholeVideoThatDidNotUploadIsOneLineWithTryAgain() {
        flag("fake_whole", "fail")
        open(); typePrompt("The best moments of our day at the lake"); addWhole(); hideKeyboard()
        for (i in 1..60) { if (statusText().contains("didn't upload")) break; Thread.sleep(500) }
        assertTrue(statusText(), statusText().contains("1 didn't upload")); assertTrue(Ui.has("attachRetry"))
        shot("r253_05_create_upload_failed")
        // Create is allowed: the card says the video did not upload and offers Try again and Skip them
        Ui.require("sendButton").click()
        Ui.require("pendingRow", 30_000); Thread.sleep(2500)
        assertTrue("Try again and Skip them on the card", Ui.has("pendingRetryVideos") && Ui.has("pendingSkipVideos"))
        shot("r253_06_videos_row_upload_failed")
    }

    // ---- C: the phases the server reports

    private fun waitRow(text: String, seconds: Int = 25): String {
        var last = ""
        for (i in 1..seconds * 2) { last = try { Ui.find("runningRow", 2_000)?.let { said(it) }.orEmpty() } catch (e: androidx.test.uiautomator.StaleObjectException) { "" }; if (last.contains(text)) return last; Thread.sleep(500) }
        return last
    }

    @Test fun theVideosRowAndTheDetailFollowEachPhaseTheServerReports() {
        Ui.context.getSharedPreferences("video_eta", 0).edit().putString("v2", "780.0|${System.currentTimeMillis()}").commit()
        flag("fake_phase", "understanding")
        Ui.launch(signedIn = true, tokens = fakeToken() to ""); Thread.sleep(2500)
        val row = waitRow("Watching your videos (1 of 3)")
        assertTrue(row, row.contains("Watching your videos (1 of 3)") && row.contains("About 15 min left"))
        shot("r253_07_row_watching")
        Ui.require("runningRow").click()
        Ui.require("phaseSteps", 20_000); Thread.sleep(1200)
        assertTrue("the server's line, as it is, once", said(Ui.require("liveLine")).contains("Watching your videos (1 of 3)") && !Ui.has("phaseLine"))
        assertTrue("Uploaded is done, the others are listed", Ui.has("phase_Upload") && Ui.has("phase_Watch") && Ui.has("phase_Write") && Ui.has("phase_Make"))
        assertTrue(said(Ui.require("leavePromise")).contains("You can leave the app. We will tell you when it is ready."))
        assertTrue("Cancel video at the foot", Ui.has("cancelVideoFoot"))
        shot("r253_08_detail_watching")
        device.pressBack(); Thread.sleep(800)
        flag("fake_phase", "writing"); val writing = waitRow("Writing", 20); assertFalse(writing, writing.contains("Watching your videos (1 of 3)")); shot("r253_09_row_writing")
        flag("fake_phase", "cutting"); val cutting = waitRow("Cutting the best moments (0 of 8)", 20); assertTrue(cutting, cutting.contains("Cutting the best moments (0 of 8)")); shot("r253_10_row_making_cutting")
        flag("fake_phase", "unknown"); val unknown = waitRow("Making", 20); assertTrue("an unknown phase changes nothing and breaks nothing: $unknown", Ui.has("runningRow")); shot("r253_11_row_unknown_phase")
    }

    @Test fun cancelAsksOnceAndTheCreditsComeBack() {
        flag("fake_phase", "understanding")
        Ui.launch(signedIn = true, tokens = fakeToken() to ""); Thread.sleep(2500)
        waitRow("Watching your videos"); Ui.require("runningRow").click(); Ui.require("cancelVideoFoot", 20_000).click()
        Ui.clickText("Cancel this video?", exists = true); assertTrue(device.hasObject(By.text("Your credits come back.")) && device.hasObject(By.text("Keep going")))
        shot("r253_12_cancel_confirm")
        Ui.clickText("Keep going"); Thread.sleep(600); assertTrue("still being made", Ui.has("cancelVideoFoot"))
    }

    // ---- captures in any theme, text size and language (no English assertions): `-e shots light|large|es`

    @Test fun captures() {
        if (shots == null) return
        flag("fake_quote", "v2 eta=900")
        open(); typePrompt("The best moments of our day at the lake"); addWhole(); hideKeyboard(); Thread.sleep(12_000); shot("c1_create_uploading")
        Ui.require("sendButton").click(); Ui.require("pendingRow", 30_000); Thread.sleep(2500); shot("c2_row_uploading")
        flag("fake_phase", "understanding")
        Ui.context.getSharedPreferences("video_eta", 0).edit().putString("v2", "780.0|${System.currentTimeMillis()}").commit()
        Ui.launch(signedIn = true, tokens = fakeToken() to ""); Thread.sleep(3000); waitRow("(1", 25); shot("c5_row_watching")
        Ui.require("runningRow").click(); Ui.require("phaseSteps", 20_000); Thread.sleep(1200); shot("c6_detail_watching")
    }

    @Test fun capturesWifi() {
        if (shots == null) return
        flag("fake_net", "metered"); flag("fake_quote", "v2 eta=900")
        open(); typePrompt("The best moments of our day at the lake"); addWhole(); hideKeyboard(); Thread.sleep(2000); shot("c3_create_waiting_wifi")
        Ui.require("sendButton").click(); Ui.require("pendingMobileData", 30_000); Thread.sleep(1500); shot("c4_row_waiting_wifi")
    }
}
