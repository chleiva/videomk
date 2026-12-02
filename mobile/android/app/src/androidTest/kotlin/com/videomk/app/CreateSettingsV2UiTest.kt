package com.videomk.app

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * R362 / R363: Create with ONE chip and ONE Video settings sheet (flag `create_settings_v2`, switched on by `Ui.launch(createV2 = true)`). Debug fake server, no account.
 * Run in its own `am instrument` call. NOT RUN by the builder (no device): run it at font_scale 1.0, 1.3 and 2.0 (`adb shell settings put system font_scale 2.0`), in English and Spanish,
 * light and dark; the layout assertions hold at every scale, the reading order assertion is the TalkBack order of the spec (docs/CREATE_UX_R362.md 5.5).
 */
@RunWith(AndroidJUnit4::class)
class CreateSettingsV2UiTest {
    private val device get() = Ui.device
    private val files get() = Ui.context.filesDir
    private val density get() = Ui.context.resources.displayMetrics.density
    private fun flag(name: String, content: String? = "") { File(files, name).let { if (content == null) it.delete() else it.writeText(content) } }
    private fun fakeToken(): String {
        val enc = java.util.Base64.getUrlEncoder().withoutPadding()
        return enc.encodeToString("{\"alg\":\"none\"}".toByteArray()) + "." + enc.encodeToString("{\"sub\":\"create-tester\",\"email\":\"create@example.com\",\"exp\":${System.currentTimeMillis() / 1000 + 86400}}".toByteArray()) + ".sig"
    }

    @Before fun setUp() { flag("fake_backend"); flag("fake_intake", "ok"); flag("fake_looks"); Ui.context.getSharedPreferences("videomk_create", 0).edit().clear().commit() }
    @After fun tearDown() { flag("fake_looks", null); Ui.context.getSharedPreferences("videomk_dev", 0).edit().putBoolean("create_settings_v2", false).commit() }

    private fun open() { Ui.launch(signedIn = true, tokens = fakeToken() to "", createV2 = true); Ui.openCreate(); Thread.sleep(600) }
    private fun bounds(tag: String) = Ui.require(tag).visibleBounds

    @Test fun oneChipReplacesTheThreePillsAndTheOptionsButton() {
        open()
        assertTrue(Ui.has("summaryChip"))
        for (gone in listOf("pillFor", "pillLength", "pillLook", "pillCast", "optionsMenu")) assertFalse("$gone must be gone", Ui.has(gone))
        val chip = bounds("summaryChip"); val create = bounds("sendButton")
        assertTrue("the chip is at least 48 dp high", chip.height() >= 48 * density - 2)
        assertTrue("the chip sits above the tool row", chip.bottom <= bounds("photoButton").top + 4)
        assertTrue("Create is on the tool row, with no credit number on it", create.left > bounds("micButton").right)
        val screen = device.displayWidth
        assertTrue("nothing is cut at the sides", chip.left >= 0 && chip.right <= screen)
    }

    @Test fun theChipOpensTheSheetWithItsSectionsAndDoneClosesIt() {
        open()
        Ui.require("summaryChip").click()
        Ui.require("videoSettingsSheet")
        val order = listOf("jump-look", "jump-size", "jump-sound", "jump-extras").map { bounds(it) }
        assertEquals("jump chips keep their order", order, order.sortedWith(compareBy({ it.top }, { it.left })))
        for (tag in listOf("v2Tile-auto", "v2Tile-real", "v2Tile-sketch", "v2Tile-cartoon")) assertTrue("$tag is on the sheet", Ui.has(tag))
        assertFalse("ingredients are hidden under Auto", Ui.has("v2Ingredients"))
        assertFalse("no cut-out without a recording", Ui.has("v2Cutout"))
        Ui.require("videoSettingsDone").click()
        Thread.sleep(500)
        assertFalse(Ui.has("videoSettingsSheet"))
        assertTrue("the chip is back in place", Ui.has("summaryChip"))
    }

    @Test fun pickingSketchShowsIngredientsAndTheStyleSwatches() {
        open()
        Ui.require("summaryChip").click()
        Ui.require("v2Tile-sketch").click()
        Ui.require("v2Ingredients"); Ui.require("v2Style-neon").click()
        Thread.sleep(300)
        val chipText = Ui.require("summaryText").text.orEmpty()
        assertTrue("the live summary says the look and style: $chipText", chipText.contains("neon", ignoreCase = true) || Ui.require("settingsSummary").text.orEmpty().contains("neon", ignoreCase = true))
    }

    @Test fun sheetContentNeverScrollsSideways() {
        open()
        Ui.require("summaryChip").click()
        val sheet = bounds("videoSettingsSheet")
        for (tag in listOf("v2Tile-auto", "v2Tile-sketch", "jump-extras")) { val b = bounds(tag); assertTrue("$tag inside the sheet", b.left >= sheet.left && b.right <= sheet.right) }
    }
}
