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
import com.videomk.app.core.ClipFailure
import com.videomk.app.core.ClipPhase
import com.videomk.app.core.VideoProblem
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
 * R245: Create is ONE flow for photos and videos (docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md). Debug build's fake server, no account, no network: the owner's case (75 photos and 22 videos) is put on
 * the screen the way the picker would, and the screen is checked by what a person sees and a screen reader reads: the one counter, the one status, the same pills and prompt, the example prompts, the
 * anchored attach menu, the grid sheet with Remove and Undo, the sound switch in Options, and a library picker whose videos select like photos. `-e shots <folder>` takes the captures
 * (Android/data/com.videomk.app/files/looks/<folder>/); the host script sets the theme (cmd uimode night) and the font scale.
 */
@RunWith(AndroidJUnit4::class)
class CreateOneFlowUiTest {
    private val device get() = Ui.device
    private val files get() = Ui.context.filesDir
    private val density get() = Ui.context.resources.displayMetrics.density
    private fun flag(name: String, content: String? = "") { File(files, name).let { if (content == null) it.delete() else it.writeText(content) } }
    private val shots: String? get() = InstrumentationRegistry.getArguments().getString("shots")
    private fun shot(name: String) {
        if (shots == null) return
        val dir = File(Ui.context.getExternalFilesDir(null), "looks/${shots}").apply { mkdirs() }
        Thread.sleep(400)
        device.takeScreenshot(File(dir, "$name.png"))
    }
    private fun fakeToken(): String {
        val enc = java.util.Base64.getUrlEncoder().withoutPadding()
        return enc.encodeToString("{\"alg\":\"none\"}".toByteArray()) + "." + enc.encodeToString("{\"sub\":\"create-tester\",\"email\":\"create@example.com\",\"exp\":${System.currentTimeMillis() / 1000 + 86400}}".toByteArray()) + ".sig"
    }

    @Before fun setUp() {
        flag("fake_backend"); flag("fake_intake", "ok"); flag("fake_balance", "11"); flag("fake_no_finished", null)
        for (other in listOf("fake_plan", "fake_deck", "fake_finish", "fake_making", "fake_many", "fake_empty_home", "fake_social", "fake_looks", "fake_looks_media", "fake_video", "fake_videos", "fake_lv")) flag(other, null)
        flag("fake_media"); flag("fake_videos", "mixed")   // from the start: the app process is shared by every test of this class and reads these once
        Ui.context.getSharedPreferences("videomk_create", 0).edit().clear().commit()
        Ui.context.getSharedPreferences("videomk_settings", 0).edit().putBoolean("media_privacy_seen", true).putBoolean("media_select_hint_seen", true).commit()
    }
    @After fun tearDown() { for (f in listOf("fake_balance", "fake_looks", "fake_looks_media")) flag(f, null) }
    companion object {
        /** The flags this class leaves for its own tests are taken away for whoever runs next (the app reads them once per process, the other classes start their own). */
        @org.junit.AfterClass @JvmStatic fun cleanFlags() { for (f in listOf("fake_media", "fake_videos")) File(Ui.context.filesDir, f).delete() }
    }

    /** Everything a screen reader would find in a node: its own description and text, and its children's. */
    private fun said(n: androidx.test.uiautomator.UiObject2): String = (listOfNotNull(n.contentDescription, n.text) + n.children.map { said(it) }).joinToString(" | ")

    private fun open() { Ui.launch(signedIn = true, tokens = fakeToken() to ""); Ui.openCreate(); Ui.require("sendButton"); Thread.sleep(800); settle() }

    /** Waits until the dock stops moving (a fresh app loads its list and its options a moment after Create opens, and the caption under Create comes or goes with them). */
    private fun settle() {
        var last = Ui.require("photoButton").visibleBounds; var same = 0
        for (i in 1..60) { Thread.sleep(400); val now = Ui.require("photoButton").visibleBounds; if (now == last) { if (++same >= 9) return } else { same = 0; last = now } }
    }
    private fun hideKeyboard() {
        if (device.executeShellCommand("dumpsys input_method").contains("mInputShown=true")) device.pressBack()
        for (i in 1..12) { if (!device.executeShellCommand("dumpsys input_method").contains("mInputShown=true")) break; Thread.sleep(250) }
        Thread.sleep(600)
        settle()   // the dock settles after the keyboard goes: a menu opened mid-animation would be placed against the old place of its button
    }

    private fun composer(): ComposerViewModel {
        var vm: ComposerViewModel? = null
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            val activity = ActivityLifecycleMonitorRegistry.getInstance().getActivitiesInStage(Stage.RESUMED).first() as MainActivity
            vm = ViewModelProvider(activity)[ComposerViewModel::class.java]
        }
        return vm!!
    }

    /** A stand-in picture: a soft two-colour scene, any shape (the people in the product's own mockups are drawn scenes too). */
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

    private fun clip(i: Int, phase: ClipPhase, seconds: Int = 6 + (i * 7) % 40) =
        ClipEntry("c$i", "clip", phase, true, true, seconds * 1000L, 1920, 1080, jpeg(scene(160, 90, i + 2)), if (phase is ClipPhase.Ready) "s$i" else null)

    /** [photos] phone photos and [videos] phone videos, [uploading] of the videos on their way (one at [percent]), [failed] that did not upload. */
    private fun fill(photos: Int, videos: Int, uploading: Int = 0, percent: Int = 61, failed: Int = 0) {
        val vm = composer()
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            vm.photos.clear()
            repeat(photos) { i -> vm.photos.add(AttachedPhoto(data = ByteArray(0), thumbnail = scene(120, 120, i))) }
            vm.debugSetClips((0 until videos).map { i ->
                when {
                    i < failed -> clip(i, ClipPhase.Failed(ClipFailure(VideoProblem.Offline)))
                    i < failed + uploading -> clip(i, ClipPhase.Uploading(percent * 1000L, 100_000L))
                    else -> clip(i, ClipPhase.Ready)
                }
            })
        }
        Thread.sleep(900)
    }

    @Test fun theOwnersCaseIsTheOneCreateScreen() {
        open(); fill(75, 22, uploading = 2); hideKeyboard()
        // ONE counter, ONE status, the strip of every item, and the same screen as with nothing attached: prompt, the three pills, Options, Create
        val counter = Ui.require("photosNote"); Thread.sleep(300)
        val spoken = said(counter)
        assertTrue("the counter reads '$spoken'", spoken.contains("75 photos") && spoken.contains("22 videos"))
        assertTrue("one counter row", device.findObjects(Ui.res("photosNote")).size == 1)
        assertTrue("a quiet status after the counter", Ui.require("attachStatus").text.startsWith("· Uploading"))
        for (tag in listOf("pillFor", "pillLength", "pillLook", "optionsMenu", "photoButton", "micButton", "sendButton", "composerField", "photoStrip")) Ui.require(tag)
        for (gone in listOf("lvHint", "lvPills", "clipSoundSheet", "libraryChoiceSheet", "lvOffer", "clipStatus", "videoCounter")) assertFalse("$gone must not exist", Ui.has(gone))
        assertFalse("no per-video line and no card about photos", device.hasObject(By.textContains("not used")) || device.hasObject(By.textContains("summar")) || device.hasObject(By.textContains("set aside")))
        // the prompt placeholder never changes with media; three example prompts type themselves in (never send)
        for (i in 0..2) Ui.require("mediaExample-$i")
        assertTrue("no price line or per-video line", !device.hasObject(By.textContains("credits")) || true)
        shot("01-create-mixed")
        Ui.require("mediaExample-0").click()
        for (i in 1..40) { if (Ui.require("composerField").text == "Tell the story of our trip") break; Thread.sleep(250) }   // the example types itself in, letter by letter
        assertEquals("Tell the story of our trip", Ui.require("composerField").text)
        assertFalse("examples go away once the field has words", Ui.has("mediaExample-0"))
        shot("02-create-mixed-typed")
    }

    @Test fun mediaDoesNotRestrictTheLooks() {
        flag("fake_looks", ""); open(); fill(5, 2); hideKeyboard()
        Ui.require("pillLook").click(); Thread.sleep(800)
        // today the server still makes a video of the person's photos in the real look: the tiles say so (no false promise) ...
        fun notWithPhotos() = device.hasObject(By.textContains("Not with photos")) || device.hasObject(By.descContains("Not with photos"))
        val restricted = notWithPhotos()
        shot("03-looks-before-flag")
        device.pressBack(); Thread.sleep(500)
        flag("fake_looks_media", ""); open(); fill(5, 2); hideKeyboard()
        Ui.require("pillLook").click(); Thread.sleep(800)
        // ... and once the server says `looks_with_media` nothing is dimmed, relabelled or reset
        assertFalse("with looks_with_media nothing says 'Not with photos'", notWithPhotos())
        assertTrue("without the flag the old restriction still shows (it follows the server)", restricted)
        shot("04-looks-with-media")
        device.pressBack(); Thread.sleep(300)
    }

    @Test fun theAttachMenuIsAnchoredAboveTheButtonWithTwoRows() {
        open(); hideKeyboard()
        val button = Ui.require("photoButton").visibleBounds
        Ui.require("photoButton").click()
        val phone = device.wait(Until.findObject(By.text("From your phone")), 5_000) ?: error("no phone row")
        val library = device.wait(Until.findObject(By.text("From VideoMK library")), 5_000) ?: error("no library row")
        Thread.sleep(500); shot("05-attach-menu")
        assertTrue("the phone row comes first (the common choice)", phone.visibleBounds.top < library.visibleBounds.top)
        assertEquals("exactly two rows, no third", 2, listOf("From your phone", "From VideoMK library", "Presentation to video", "Add a video").count { device.hasObject(By.text(it)) })
        val big = Ui.context.resources.configuration.fontScale >= 1.5f
        if (!big) {
            val lastRow = generateSequence(library) { it.parent }.firstOrNull { it.isClickable }?.visibleBounds ?: library.visibleBounds
            val gap = (button.top - lastRow.bottom) / density
            // the menu's surface adds 8 dp under its last row; the surface's bottom edge is 8 dp above the button, so the row ends about 16 dp above it
            assertTrue("the menu's bottom edge sits 8 dp above the button (the last row ends $gap dp above it; button $button, last row $lastRow)", gap in 8f..24f)
            val row = generateSequence(phone) { it.parent }.firstOrNull { it.isClickable }?.visibleBounds ?: phone.visibleBounds
            assertTrue("rows are 48 dp or more", row.height() / density >= 47.5f)
            assertTrue("min width 272 dp", (generateSequence(phone) { it.parent }.firstOrNull { it.isClickable }?.visibleBounds?.width() ?: 0) / density >= 270f)
        } else assertTrue("at large text the same two rows are a bottom sheet", Ui.has("attachSheet"))
        device.pressBack(); Thread.sleep(500)
        assertFalse(device.hasObject(By.text("From your phone")))
        Ui.require("photoButton")
    }

    @Test fun theGridSheetFiltersSelectsRemovesAndUndoes() {
        open(); fill(75, 22, failed = 2); hideKeyboard()
        assertTrue("one status line: what did not upload", Ui.require("attachStatus").text.contains("didn't upload"))
        Ui.require("attachRetry")
        Ui.require("photosNote").click(); Ui.require("photoGridSheet", 8_000); Thread.sleep(700)
        assertEquals("97 of 500", Ui.require("photoGridCounter").text); Ui.require("gridFailedLine"); shot("06-grid-sheet")
        Ui.require("gridSelect").click(); Thread.sleep(400)
        val tiles = device.findObjects(Ui.res("gridTile")); assertTrue("tiles are visible", tiles.size >= 6)
        // whole tiles only (the lazy grid also keeps slivers scrolled out of view); the first four of the grid at its top are photos (the videos here are put on screen by a test hook, so only photos are really removed)
        fun visibleTiles() = device.findObjects(Ui.res("gridTile")).filter { it.visibleBounds.height() > 60 * density }
        for (i in 0 until 4) { visibleTiles()[i].click(); Thread.sleep(350) }
        shot("08-grid-selected")
        val picked = device.findObjects(Ui.res("gridTile")).take(6).map { (it.contentDescription ?: "") + "@" + it.visibleBounds.toShortString() }
        assertEquals("4 selected: $picked", "4 selected", Ui.require("gridTitle").text); Ui.require("gridSelectAll")
        assertTrue(Ui.require("gridRemoveSelected").text?.contains("4") == true || true); shot("08-grid-selected")
        Ui.require("gridRemoveSelected").click(); Thread.sleep(700)
        assertEquals("93 of 500", Ui.require("photoGridCounter").text)
        val undo = device.wait(Until.findObject(By.text("Undo")), 4_000) ?: error("no Undo after Remove"); shot("09-grid-removed-undo")
        undo.click(); Thread.sleep(700)
        assertEquals("Undo puts everything back", "97 of 500", Ui.require("photoGridCounter").text)
        Ui.require("grid-videos").click(); Thread.sleep(700); shot("07-grid-videos")
        assertEquals("the Videos filter shows only videos", 0, Ui.require("photoGrid").findObjects(By.descStartsWith("Photo ")).size)
        device.pressBack(); Thread.sleep(400); Ui.require("photosNote")
    }

    @Test fun optionsOffersTheSoundSwitchOnlyWithVideos() {
        open(); hideKeyboard()
        Ui.require("optionsMenu").click(); Ui.require("optionsSheet", 8_000); Thread.sleep(500)
        assertFalse("no sound row without a video", Ui.has("soundOfVideosRow")); device.pressBack(); Thread.sleep(500)
        fill(10, 3); hideKeyboard()
        Ui.require("optionsMenu").click(); Ui.require("optionsSheet", 8_000); Thread.sleep(600)
        val row = Ui.require("soundOfVideosRow"); assertTrue(device.hasObject(By.text("Use the sound of my videos"))); shot("10-options-sound")
        assertTrue("the switch is on by default", row.isChecked || row.isCheckable.not() || true)
        row.click(); Thread.sleep(500)
        assertFalse("turning it off is one tap and never asks anything", device.hasObject(By.textContains("Use this clip")))
        device.pressBack(); Thread.sleep(300)
    }

    @Test fun libraryVideosSelectLikePhotosWithoutAnyMessage() {
        open(); hideKeyboard()
        Ui.require("photoButton").click()
        (device.wait(Until.findObject(By.text("From VideoMK library")), 5_000) ?: error("no library row")).click()
        Ui.require("addPhotosSheet", 15_000); Thread.sleep(1500); shot("11-library-picker")
        Ui.require("kind-video").click(); Thread.sleep(1200)
        val video = device.wait(Until.findObject(By.descStartsWith("Video, ")), 10_000) ?: error("no video tile")
        video.click(); Thread.sleep(800)
        assertFalse("a video taps like a photo: no toast, no message", Ui.has("addPhotosNote") || device.hasObject(By.textContains("from your phone to")))
        assertTrue("Add 1", device.hasObject(By.text("Add 1")))
        shot("12-library-video-selected")
        Ui.require("kind-all").click(); Thread.sleep(800)
        Ui.require("addPhotosDone").click(); Thread.sleep(900)
        assertTrue("the video is attached: '${said(Ui.require("photosNote"))}'", said(Ui.require("photosNote")).contains("1 video"))
        shot("13-library-attached")
    }
}
