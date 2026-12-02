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

    private fun open() { Ui.launch(signedIn = true, tokens = fakeToken() to "", createV2 = true); Ui.openCreate(); Ui.require("sendButton"); Thread.sleep(800) }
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
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            composer().library.add(MediaPhoto(id = "v1", taken = null, added = "2026-12-02", place = null, w = 1920, h = 1080, bytes = 1_000_000, thumbUrl = null, kind = MediaKind.Video, duration = 45.0, hasAudio = true, sound = true))
        }
        Thread.sleep(600)
    }
    private fun text(tag: String) = Ui.require(tag).let { listOf(it) + it.children }.firstNotNullOfOrNull { it.text?.takeIf { t -> t.isNotEmpty() } }.orEmpty()

    @Test fun theGalleryOpensFromTheQuietLinkChoosesATemplateAndRemovingItGivesBackAPlainCreate() {
        open()
        Ui.require("tplStart").click(); Ui.require("tplSheet"); Ui.require("tplCard-lightboard"); Ui.require("tplCard-family_trip"); Ui.require("tplCard-slides"); Ui.require("tplCard-explainer")
        assertFalse("gated templates stay hidden", Ui.has("tplCard-quick_tips") || Ui.has("tplCard-promo"))
        shot("01-gallery")
        Ui.require("tplCard-lightboard").click(); Ui.require("tplDetail"); Ui.require("tplNeeds"); Ui.require("tplSets"); shot("02-detail")
        Ui.require("tplUse").click(); Ui.waitGone("tplSheet", 5_000)
        Ui.require("tplStrip"); Ui.require("tplSlot-video"); Ui.require("tplChg-sketch_style"); Ui.require("tplChg-cutout")
        assertTrue(text("summaryText").startsWith("Talking head on black"))
        assertEquals("lightboard", composer().options.template?.id); assertEquals(emptyList<String>(), composer().options.template?.touched)
        shot("03-chosen")
        Ui.require("tplRemove").click(); Thread.sleep(500)
        assertFalse(Ui.has("tplStrip")); assertEquals(null, composer().options.template); assertTrue(Ui.has("tplStart"))
    }

    @Test fun changeThisOpensTheSheetAtItsRowAndWhatThePersonChangesIsTheOnlyThingSent() {
        open(); attachRecording()
        Ui.require("tplStart").click(); Ui.require("tplCard-lightboard").click(); Ui.require("tplUse").click(); Ui.waitGone("tplSheet", 5_000)
        Ui.require("tplChg-cutout").click(); Ui.require("videoSettingsSheet"); Ui.require("tplTop")
        Thread.sleep(900); Ui.require("v2Cutout-key").click(); Thread.sleep(400)
        assertEquals(listOf("cutout"), composer().options.template?.touched)
        shot("04-change-this")
        Ui.require("tplReset").click(); Thread.sleep(400)
        assertEquals(emptyList<String>(), composer().options.template?.touched); assertEquals("person", composer().options.v2.cutout)
    }

    @Test fun polishWithItsSubSwitchAndSoftenAreOffByDefaultExperimentalAndOnlyWithARecording() {
        open()
        Ui.require("summaryChip").click(); Ui.require("videoSettingsSheet")
        assertFalse("no polish and no soften without a recording", Ui.has("v2Polish") || Ui.has("v2Soften"))
        Ui.require("videoSettingsDone").click(); Ui.waitGone("videoSettingsSheet", 4_000)
        attachRecording()
        Ui.require("summaryChip").click(); Ui.require("videoSettingsSheet")
        Ui.require("jump-sound").click(); Thread.sleep(700)
        val polish = Ui.require("v2Polish"); assertTrue(polish.visibleBounds.height() >= 48 * Ui.context.resources.displayMetrics.density - 2)
        assertFalse("off by default", composer().options.v2.polish); assertFalse("the sub-switch only while polish is on", Ui.has("v2Tighten"))
        polish.click(); Thread.sleep(500)
        assertTrue(composer().options.v2.polish); assertFalse("trim is off per video", composer().options.v2.tighten)
        Ui.require("v2Tighten"); shot("05-polish-on")
        Ui.require("v2Tighten").click(); Thread.sleep(300); assertTrue(composer().options.v2.tighten)
        Ui.require("v2Polish").click(); Thread.sleep(400); assertFalse(Ui.has("v2Tighten")); assertFalse("turning polish off turns trim off", composer().options.v2.tighten)
        Ui.require("jump-recording").click(); Thread.sleep(700)
        assertFalse("soften is off by default", composer().options.v2.soften); Ui.require("v2Soften").click(); Thread.sleep(300)
        assertTrue(composer().options.v2.soften); shot("06-soften-on")
    }

    @Test fun nothingAboutTemplatesIsDrawnWhenTheServerDoesNotListThem() {
        flag("fake_templates", null)
        open()
        assertFalse(Ui.has("tplStart")); assertNotNull(Ui.require("summaryChip"))
    }
}
