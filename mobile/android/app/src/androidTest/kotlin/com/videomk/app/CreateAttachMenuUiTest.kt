package com.videomk.app

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.Until
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * R238 (owner bug, 30 Nov, build 479403): the attach menu opened over the one-time "Attach a long video" hint and cut its words ("hoose what to look").
 * Debug build's fake server (`files/fake_lv` gives the long-video block, so the hint shows), no account. The menu is a popup window: its rows are found by their text.
 * `-e shots <folder>` also takes the captures (Android/data/com.videomk.app/files/looks/<folder>/); the host script sets the theme (cmd uimode night) and the font scale.
 */
@RunWith(AndroidJUnit4::class)
class CreateAttachMenuUiTest {
    private val device get() = Ui.device
    private val files get() = Ui.context.filesDir
    private val density get() = Ui.context.resources.displayMetrics.density
    private fun flag(name: String, content: String? = "") { File(files, name).let { if (content == null) it.delete() else it.writeText(content) } }
    private val shots: String? get() = InstrumentationRegistry.getArguments().getString("shots")
    private fun shot(name: String) {
        if (shots == null) return
        val dir = File(Ui.context.getExternalFilesDir(null), "looks/${shots}").apply { mkdirs() }
        device.takeScreenshot(File(dir, "$name.png"))
    }
    private fun fakeToken(): String {
        val enc = java.util.Base64.getUrlEncoder().withoutPadding()
        return enc.encodeToString("{\"alg\":\"none\"}".toByteArray()) + "." + enc.encodeToString("{\"sub\":\"create-tester\",\"email\":\"create@example.com\",\"exp\":${System.currentTimeMillis() / 1000 + 86400}}".toByteArray()) + ".sig"
    }

    @Before fun setUp() {
        flag("fake_backend"); flag("fake_intake", "ok"); flag("fake_lv"); flag("fake_balance", "5")
        for (other in listOf("fake_plan", "fake_deck", "fake_finish", "fake_media", "fake_making", "fake_many", "fake_empty_home", "fake_social", "fake_looks", "fake_video", "fake_no_finished")) flag(other, null)
        Ui.context.getSharedPreferences("videomk_create", 0).edit().clear().commit()
        Ui.context.getSharedPreferences("long_video", 0).edit().clear().commit()   // the hint shows once: bring it back
    }
    @After fun tearDown() { flag("fake_lv", null); flag("fake_balance", null) }

    private fun open() { Ui.launch(signedIn = true, tokens = fakeToken() to ""); Ui.openCreate(); Ui.require("sendButton"); Thread.sleep(800) }
    private fun imeShown() = device.executeShellCommand("dumpsys input_method").contains("mInputShown=true")
    private fun row(text: String) = device.wait(Until.findObject(By.text(text)), 5_000) ?: error("no '$text' row")

    /** The pixels of [r] in [shot] that differ from [bg] by more than a few levels: 0 when the area is empty page. */
    private fun painted(shot: android.graphics.Bitmap, r: android.graphics.Rect, bg: Int, hole: android.graphics.Rect?): Int {
        var n = 0
        fun far(a: Int, b: Int) = Math.abs(android.graphics.Color.red(a) - android.graphics.Color.red(b)) + Math.abs(android.graphics.Color.green(a) - android.graphics.Color.green(b)) + Math.abs(android.graphics.Color.blue(a) - android.graphics.Color.blue(b)) > 12
        for (y in r.top until r.bottom step 3) for (x in r.left until r.right step 3) {
            if (hole != null && hole.contains(x, y)) continue
            if (x < 0 || y < 0 || x >= shot.width || y >= shot.height) continue
            if (far(shot.getPixel(x, y), bg)) n++
        }
        return n
    }
    private fun capture(name: String): android.graphics.Bitmap {
        val f = File(Ui.context.cacheDir, "$name.png"); device.takeScreenshot(f)
        return android.graphics.BitmapFactory.decodeFile(f.path)
    }

    @Test fun theMenuNeverCoversTheHintAndItsRowsAreOneSurface() {
        open()
        Ui.require("lvHint"); if (imeShown()) { shot("0-keyboard-open"); device.pressBack(); Thread.sleep(600) }
        Ui.require("lvHint"); shot("1-closed")
        // the main window is not read while the menu (a popup window) is open: what is needed from it is taken first
        val hint = Ui.require("lvHint").visibleBounds
        val button = Ui.require("photoButton").visibleBounds
        val page = capture("closed").getPixel(hint.right + (60 * density).toInt(), hint.centerY())   // empty page, right of the hint card (the bounds are the card's content: its padding and outline are outside)
        Ui.require("photoButton").click()
        val videomk = row("From VideoMK"); val phone = row("From your phone")
        Thread.sleep(400); shot("2-menu")
        val open = capture("open")
        // rows: at least 48 dp each, one above the other, both inside the screen
        for (r in listOf(videomk, phone)) {
            val rowBounds = generateSequence(r) { it.parent }.firstOrNull { it.isClickable }?.visibleBounds ?: r.visibleBounds
            assertTrue("menu row ${r.text} is ${rowBounds.height() / density} dp high", rowBounds.height() / density >= 47.5f)
            assertTrue(rowBounds.bottom <= device.displayHeight && rowBounds.top >= 0)
        }
        assertTrue(phone.visibleBounds.top > videomk.visibleBounds.top)
        // the menu does not cover the attach button it belongs to
        assertTrue("the menu must not cover the attach button", phone.visibleBounds.bottom <= button.top + 2 || videomk.visibleBounds.top >= button.bottom)
        // nothing of the hint is left around the menu: its words, its outline and its button are not drawn while the menu is open (no card half hidden under a menu)
        val rows = listOf(videomk, phone).map { r -> generateSequence(r) { it.parent }.firstOrNull { it.isClickable }?.visibleBounds ?: r.visibleBounds }
        val pad = (40 * density).toInt()   // the menu's own padding and its shadow
        val menu = android.graphics.Rect(rows.minOf { it.left } - pad, rows.minOf { it.top } - pad, rows.maxOf { it.right } + pad, rows.maxOf { it.bottom } + pad)
        val card = android.graphics.Rect(hint.left - (24 * density).toInt(), hint.top - (24 * density).toInt(), hint.right + (24 * density).toInt(), hint.bottom + (24 * density).toInt())
        val left = painted(open, card, page, menu)
        assertEquals("the hint is drawn around the menu ($left painted samples; hint $hint, menu $menu, rows $rows, page ${Integer.toHexString(page)})", 0, left)
        // back closes it and the hint is where it was, whole
        device.pressBack(); Thread.sleep(500)
        assertFalse(device.hasObject(By.text("From VideoMK")))
        Ui.require("lvHint"); assertEquals(hint, Ui.require("lvHint").visibleBounds); shot("3-closed-again")
    }

    /** What TalkBack is told about the row with [text]: its state description (an action row must not say "Not selected"), whether it is clickable, and its full spoken text. */
    private fun spoken(text: String): Triple<String?, Boolean, String> {
        val root = Ui.instrumentation.uiAutomation.rootInActiveWindow ?: error("no window")
        fun find(n: android.view.accessibility.AccessibilityNodeInfo): android.view.accessibility.AccessibilityNodeInfo? {
            if (n.text?.toString() == text || n.contentDescription?.toString()?.startsWith(text) == true) return n
            for (i in 0 until n.childCount) n.getChild(i)?.let { c -> find(c)?.let { return it } }
            return null
        }
        val hit = find(root) ?: error("no node '$text'")
        var row: android.view.accessibility.AccessibilityNodeInfo? = hit
        while (row != null && !row.isClickable) row = row.parent
        val r = row ?: hit
        return Triple(r.stateDescription?.toString(), r.isClickable, listOfNotNull(hit.contentDescription, hit.text).joinToString(". "))
    }

    @Test fun actionRowsDoNotSayNotSelectedAndAReasonIsOneQuietLineUnderTheLabel() {
        flag("fake_video", "paused")
        open(); if (imeShown()) { device.pressBack(); Thread.sleep(600) }
        Ui.require("photoButton").click()
        row("From VideoMK"); row("From your phone")
        Thread.sleep(400); shot("4-menu-reason")
        for (label in listOf("From VideoMK", "From your phone")) {
            val (state, clickable, said) = spoken(label)
            assertTrue("'$label' must be one clickable row", clickable)
            assertEquals("'$label' says '$state' to TalkBack: an action row has no selected state", null, state)
            assertTrue(said.isNotBlank())
        }
        // the reason is its own line under the label, in the same row (not a second row, not inside the label)
        val reason = row("Adding videos is paused for a while. Photos still work.")
        assertTrue(reason.visibleBounds.top >= row("From your phone").visibleBounds.bottom - 2)
        assertTrue("the reason must not be cut at the screen's edge", reason.visibleBounds.right <= device.displayWidth)
        device.pressBack(); Thread.sleep(300)
    }

    /** The pills' menus are the same menu (one surface, one hairline, 48 dp rows): the Format menu is the witness. */
    @Test fun thePillMenusAreTheSameSurface() {
        open(); if (imeShown()) { device.pressBack(); Thread.sleep(600) }
        Ui.require("pillFor").click()
        Thread.sleep(800); val tiktok = device.findObjects(By.clickable(true)).firstOrNull { o -> o.visibleBounds.top > 500 && (o.text ?: o.children.firstOrNull()?.text ?: "").contains("Reels") } ?: error("no row; windows: " + device.findObjects(By.pkg("com.videomk.app")).mapNotNull { it.text ?: it.contentDescription }.take(40)); Thread.sleep(400); shot("5-pill-menu")
        val rowBounds = generateSequence(tiktok) { it.parent }.firstOrNull { it.isClickable }?.visibleBounds ?: tiktok.visibleBounds
        assertTrue("a pill menu row is ${rowBounds.height() / density} dp high", rowBounds.height() / density >= 47.5f)
        device.pressBack(); Thread.sleep(300)
        Ui.require("pillFor")
    }
}
