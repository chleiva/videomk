package com.videomk.app

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.Until
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * Videos in My media (R185), every state on the debug build's fakes (no account, no network): `files/fake_media`, `fake_videos` (mixed | none | paused | full | off),
 * `fake_add_videos` (N, N:fail, N:sound) and `fake_keep_full`. The fakes are chosen when the app process starts, so each mode runs in its own `am instrument` call
 * (see scripts/media-videos-shots.sh): `-e vmode mixed -e shots <folder>` writes the captures to Android/data/com.videomk.app/files/looks/<folder>/.
 */
@RunWith(AndroidJUnit4::class)
class MediaVideosUiTest {
    private val device get() = Ui.device
    private val files get() = Ui.context.filesDir
    private val args get() = InstrumentationRegistry.getArguments()
    private val mode get() = args.getString("vmode") ?: "mixed"
    private val shots: String? get() = args.getString("shots")
    private fun flag(name: String, content: String? = "") { File(files, name).let { if (content == null) it.delete() else it.writeText(content) } }
    private fun fakeToken(): String {
        val enc = java.util.Base64.getUrlEncoder().withoutPadding()
        return enc.encodeToString("{\"alg\":\"none\"}".toByteArray()) + "." + enc.encodeToString("{\"sub\":\"media-tester\",\"email\":\"media@example.com\",\"exp\":${System.currentTimeMillis() / 1000 + 86400}}".toByteArray()) + ".sig"
    }
    private fun shot(name: String) {
        val dir = args.getString("shots") ?: return
        val d = File(Ui.context.getExternalFilesDir(null), "looks/$dir").apply { mkdirs() }
        Thread.sleep(500)
        device.takeScreenshot(File(d, "$name.png"))
    }

    @Before fun setUp() {
        flag("fake_backend"); flag("fake_intake", "ok"); flag("fake_media")
        for (other in listOf("fake_plan", "fake_deck", "fake_balance", "fake_finish", "fake_making", "fake_many", "fake_empty_home", "fake_social", "fake_looks", "fake_add_videos", "fake_keep_full", "fake_videos")) flag(other, null)
        flag("fake_no_finished", "")
        when (mode) {
            "mixed", "none", "paused", "full", "off" -> flag("fake_videos", mode)
            "adding" -> { flag("fake_videos", "mixed"); flag("fake_add_videos", "3") }
            "adding-fail" -> { flag("fake_videos", "mixed"); flag("fake_add_videos", "3:fail") }
            "adding-sound" -> { flag("fake_videos", "mixed"); flag("fake_add_videos", "2:sound") }
            "adding-full" -> { flag("fake_videos", "mixed"); flag("fake_add_videos", "2"); flag("fake_keep_full") }
        }
        Ui.context.getSharedPreferences("videomk_create", 0).edit().clear().commit()
        Ui.context.getSharedPreferences("videomk_settings", 0).edit().putBoolean("media_privacy_seen", true).putBoolean("media_select_hint_seen", true).commit()
        Ui.launch(signedIn = true, tokens = fakeToken() to "")
        Ui.require("tabMedia", 30_000).click()
        Ui.require("mediaSearch", 20_000)
        Thread.sleep(1200)
    }

    /** The Add menu is a popup window without test tags: its rows are found by their words. */
    private fun menuText(t: String) = device.wait(Until.findObject(By.textContains(t.substringBefore("|"))), 4_000)
        ?: t.substringAfter("|", "").takeIf { it.isNotEmpty() }?.let { device.wait(Until.findObject(By.textContains(it)), 8_000) } ?: error("menu text '$t' not found")
    private fun kind(wire: String) { Ui.require("kind-$wire").click(); Thread.sleep(900) }
    private fun firstVideoTile() = device.wait(Until.findObject(By.descStartsWith("Video, ")), 10_000) ?: error("no video tile")

    @Test fun mixed() {
        Ui.require("kindFilter"); Ui.require("addMedia")
        shot("01-all-mixed")
        kind("video"); assertTrue(Ui.has("kind-video")); firstVideoTile(); shot("02-videos-filter")
        kind("photo"); shot("03-photos-filter")
        kind("all")
        // the Add menu
        Ui.require("addMedia").click(); menuText("first 5 seconds|primeros 5 segundos"); shot("04-add-menu"); device.pressBack(); Thread.sleep(700); shot("04b-after-menu")
        // long press on a video: the muted looping preview
        firstVideoTile().longClick(); Thread.sleep(1500); shot("05a-after-longpress"); Ui.require("videoPreview", 8_000); Thread.sleep(2500); shot("05-preview-peek"); device.pressBack(); Thread.sleep(500)
        // tap: the viewer with the stored mp4 and the lines
        firstVideoTile().click(); Ui.require("videoPage", 8_000); Thread.sleep(2500); shot("06-viewer")
        device.wait(Until.findObject(By.text("What happens")), 5_000)?.click(); Thread.sleep(500); shot("07-viewer-lines")
        Ui.require("viewerClose").click(); Thread.sleep(500)
        // selection across both kinds
        device.swipe((device.displayWidth * 0.16).toInt(), (device.displayHeight * 0.60).toInt(), (device.displayWidth * 0.16).toInt(), (device.displayHeight * 0.60).toInt(), 160); Thread.sleep(700)   // long press on the first (photo) tile
        firstVideoTile().click(); Thread.sleep(500); shot("08-selection-mixed")
        Ui.require("deleteSelected").click(); menuText("Delete 1 photo and 1 video|Eliminar 1 foto y 1 video"); shot("09-delete-confirm")
        device.pressBack(); Thread.sleep(400); Ui.require("closeSelection").click()
        // search shows both kinds
        Ui.require("mediaSearch").click(); Ui.require("mediaSearch").text = "beach"; device.wait(Until.findObject(By.res("searchChip")), 8_000); Thread.sleep(800); shot("10-search-all")
    }

    @Test fun none() { kind("video"); Ui.require("mediaState"); shot("11-empty-videos"); Ui.require("addMedia").click(); menuText("first 5 seconds|primeros 5 segundos"); shot("12-empty-add-menu") }
    @Test fun paused() { Ui.require("videosPausedNote"); shot("13-paused"); Ui.require("addMedia").click(); menuText("paused for a while"); shot("14-paused-menu") }
    @Test fun full() { Ui.require("addMedia").click(); menuText("are full"); shot("15-full-menu"); menuText("are full").click(); Thread.sleep(600); shot("16-full-note") }
    @Test fun off() { Ui.require("addMedia"); assertTrue("Videos stays in the filter (existing videos stay usable)", Ui.has("kind-video")); shot("17-videos-off") }

    @Test fun adding() {
        Ui.require("addingTiles", 15_000); Thread.sleep(1500); shot("18-adding-waiting")
        Thread.sleep(2200); shot("19-adding-uploading")
        device.wait(Until.gone(By.res("addingTiles")), 40_000); shot("20-added")
    }
    @Test fun addingFail() { Ui.require("addFailure", 60_000); shot("21-adding-failed") }
    @Test fun addingSound() { Ui.require("clipSoundSheet", 20_000); Thread.sleep(500); shot("22-sound-question") }
    @Test fun addingFull() { Ui.require("addFailure", 60_000); shot("23-adding-limit") }
}
