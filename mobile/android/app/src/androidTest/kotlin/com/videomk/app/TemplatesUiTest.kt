package com.videomk.app

import androidx.lifecycle.ViewModelProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.runner.lifecycle.ActivityLifecycleMonitorRegistry
import androidx.test.runner.lifecycle.Stage
import com.videomk.app.core.MediaKind
import com.videomk.app.core.MediaPhoto
import com.videomk.app.ui.ComposerViewModel
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * Templates, "Polish my voice" (with "Trim pauses and fillers") and "Soften skin" on Create (the Create v2 sheet). Debug fake server (`files/fake_templates`: the repository's own catalog as the server would list it), no account.
 * Run in its own `am instrument` call on a freshly started app. `-e shots <folder>` also takes the captures (Android/data/com.videomk.app/files/looks/<folder>/); `scripts/templates-shots.sh` does every mode.
 */
@RunWith(AndroidJUnit4::class)
class TemplatesUiTest {
    private val device get() = Ui.device
    private val files get() = Ui.context.filesDir
    private fun flag(name: String, content: String? = "") { File(files, name).let { if (content == null) it.delete() else it.writeText(content) } }
    private fun fakeToken(): String {
        val enc = java.util.Base64.getUrlEncoder().withoutPadding()
        return enc.encodeToString("{\"alg\":\"none\"}".toByteArray()) + "." + enc.encodeToString("{\"sub\":\"create-tester\",\"email\":\"create@example.com\",\"exp\":${System.currentTimeMillis() / 1000 + 86400}}".toByteArray()) + ".sig"
    }
    private val shots: String? get() = InstrumentationRegistry.getArguments().getString("shots")
    private fun shot(name: String) {
        Thread.sleep(700)
        val dir = File(Ui.context.getExternalFilesDir(null), "looks/${shots ?: "run"}").apply { mkdirs() }
        device.takeScreenshot(File(dir, "$name.png"))
    }

    @Before fun setUp() {
        flag("fake_backend"); flag("fake_intake", "ok"); flag("fake_looks"); flag("fake_templates", "")
        for (other in listOf("fake_plan", "fake_deck", "fake_balance", "fake_quote")) flag(other, null)
        Ui.context.getSharedPreferences("videomk_create", 0).edit().clear().commit()
    }
    @After fun tearDown() { flag("fake_templates", null); flag("fake_looks", null); Ui.context.getSharedPreferences("videomk_dev", 0).edit().putBoolean("create_settings_v2", false).commit() }

    private fun open() {
        File(files, "create_draft").deleteRecursively()   // a recording a test attached is a draft: never carried into the next test
        Ui.launch(signedIn = true, tokens = fakeToken() to "", createV2 = true); Ui.openCreate(); Ui.require("sendButton"); Thread.sleep(800)
        Ui.find("draftStartNew", 1_500)?.click()   // a draft left earlier is offered: start new
        Thread.sleep(500)
    }
    private fun composer(): ComposerViewModel {
        var vm: ComposerViewModel? = null
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            val activity = ActivityLifecycleMonitorRegistry.getInstance().getActivitiesInStage(Stage.RESUMED).first() as MainActivity
            vm = ViewModelProvider(activity)[ComposerViewModel::class.java]
        }
        return vm!!
    }
    /** The person attached a recording of themselves (a video from My media): the rows that need one appear. */
    private fun attachRecording() {
        val vm = composer()
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            vm.library.add(MediaPhoto(id = "v1", taken = null, added = "2026-12-02", place = null, w = 1920, h = 1080, bytes = 1_000_000, thumbUrl = null, kind = MediaKind.Video, duration = 45.0, hasAudio = true, sound = true))
        }
        Thread.sleep(600)
    }
    /** The dock reflows while the keyboard comes up, so a tap can land a moment early: tap again until [then] appears. */
    private fun tap(tag: String, then: String) {
        repeat(4) {
            Ui.find(tag, if (it == 0) 15_000 else 1_500)?.click()
            if (Ui.find(then, 8_000) != null) { Thread.sleep(1_000); return }   // a sheet is still sliding in: a tap now would land on its scrim
        }
        shot("FAIL-" + tag); Ui.require(then)
    }
    private fun text(tag: String) = Ui.require(tag).let { listOf(it) + it.children }.firstNotNullOfOrNull { it.text?.takeIf { t -> t.isNotEmpty() } }.orEmpty()

    @Test fun theGalleryOpensFromTheQuietLinkChoosesATemplateAndRemovingItGivesBackAPlainCreate() {
        open()
        tap("tplStart", "tplSheet"); Ui.require("tplCard-lightboard"); if (Ui.context.resources.configuration.fontScale < 1.5f) { Ui.require("tplCard-family_trip"); Ui.require("tplCard-slides"); Ui.require("tplCard-explainer") }   // at the largest text the cards are one column and scroll
        assertFalse("gated templates stay hidden", Ui.has("tplCard-quick_tips") || Ui.has("tplCard-promo"))
        shot("01-gallery")
        tap("tplCard-lightboard", "tplDetail"); Ui.require("tplNeeds"); Ui.require("tplSets"); shot("02-detail")
        tap("tplUse", "tplStrip")
        Ui.require("tplStrip"); shot("03-chosen"); Ui.require("tplSlot-video"); Ui.require("tplChg-sketch_style"); Ui.require("tplChg-cutout")
        assertEquals("lightboard", composer().templateItem?.id)
        assertEquals("lightboard", composer().options.template?.id); assertEquals(emptyList<String>(), composer().options.template?.touched)
        shot("03-chosen")
        Ui.require("tplRemove").click(); Thread.sleep(500); shot("03b-removed")
        assertTrue("the strip is gone", Ui.waitGone("tplStrip", 4_000)); assertEquals(null, composer().options.template); assertNotNull("the quiet link is back", Ui.find("tplStart", 4_000))
    }

    @Test fun changeThisOpensTheSheetAtItsRowAndWhatThePersonChangesIsTheOnlyThingSent() {
        open(); attachRecording()
        tap("tplStart", "tplSheet"); tap("tplCard-lightboard", "tplDetail"); tap("tplUse", "tplStrip")
        tap("tplChg-cutout", "videoSettingsSheet"); Ui.require("tplTop")
        Thread.sleep(900); Ui.require("v2Cutout-key").click(); Thread.sleep(400)
        assertEquals(listOf("cutout"), composer().options.template?.touched)
        shot("04-change-this")
        Ui.require("tplReset").click(); Thread.sleep(400)
        assertEquals(emptyList<String>(), composer().options.template?.touched); assertEquals("person", composer().options.v2.cutout)
    }

    @Test fun polishWithItsSubSwitchAndSoftenAreOffByDefaultExperimentalAndOnlyWithARecording() {
        open()
        tap("summaryChip", "videoSettingsSheet")
        assertFalse("no polish and no soften without a recording", Ui.has("v2Polish") || Ui.has("v2Soften"))
        Ui.require("videoSettingsDone").click(); Ui.waitGone("videoSettingsSheet", 4_000)
        attachRecording()
        tap("summaryChip", "videoSettingsSheet")
        Ui.require("jump-sound").click(); Thread.sleep(700)
        val polish = Ui.require("v2Polish"); assertTrue(polish.visibleBounds.height() >= 48 * Ui.context.resources.displayMetrics.density - 2)
        assertFalse("off by default", composer().options.v2.polish); assertFalse("the sub-switch only while polish is on", Ui.has("v2Tighten"))
        polish.click(); Thread.sleep(500)
        assertTrue(composer().options.v2.polish); assertFalse("trim is off per video", composer().options.v2.tighten)
        Ui.require("v2Tighten"); shot("05-polish-on")
        Ui.require("v2Tighten").click(); Thread.sleep(300); assertTrue(composer().options.v2.tighten)
        Ui.require("v2Polish").click(); Thread.sleep(400); assertFalse(Ui.has("v2Tighten")); assertFalse("turning polish off turns trim off", composer().options.v2.tighten)
        Ui.require("jump-recording").click(); Thread.sleep(900); shot("05b-recording-section")
        assertFalse("soften is off by default", composer().options.v2.soften); Ui.require("v2Soften").click(); Thread.sleep(300)
        assertTrue(composer().options.v2.soften); shot("06-soften-on")
    }

    @Test fun nothingAboutTemplatesIsDrawnWhenTheServerDoesNotListThem() {
        flag("fake_templates", null)
        open()
        assertFalse(Ui.has("tplStart")); assertNotNull(Ui.require("summaryChip"))
    }
}
