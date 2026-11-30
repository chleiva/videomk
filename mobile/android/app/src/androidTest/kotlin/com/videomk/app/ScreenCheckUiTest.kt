package com.videomk.app

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.Until
import org.junit.Assume
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * Visual review captures of the screens built on 30 Nov 2026 (R269 AI consent and Report, R272 Add sheet, R273 search states, R275 Experimental tag), on the debug build's fakes
 * (no account, no network, nothing is sent). Run one method per `am instrument` call (scripts/screen-check-shots.sh): `-e shots <folder>` writes to Android/data/com.videomk.app/files/looks/<folder>/.
 */
@RunWith(AndroidJUnit4::class)
class ScreenCheckUiTest {
    private val device get() = Ui.device
    private val files get() = Ui.context.filesDir
    private val args get() = InstrumentationRegistry.getArguments()
    private fun flag(name: String, content: String? = "") { File(files, name).let { if (content == null) it.delete() else it.writeText(content) } }
    private fun fakeToken(): String {
        val enc = java.util.Base64.getUrlEncoder().withoutPadding()
        return enc.encodeToString("{\"alg\":\"none\"}".toByteArray()) + "." + enc.encodeToString("{\"sub\":\"shots-tester\",\"email\":\"shots@example.com\",\"exp\":${System.currentTimeMillis() / 1000 + 86400}}".toByteArray()) + ".sig"
    }
    private fun shot(name: String) {
        val dir = args.getString("shots") ?: return
        val d = File(Ui.context.getExternalFilesDir(null), "looks/$dir").apply { mkdirs() }
        Thread.sleep(700)
        device.takeScreenshot(File(d, "$name.png"))
    }

    @Before fun setUp() {
        Assume.assumeTrue("captures are taken only when asked (-e shots <folder>)", args.getString("shots") != null)
        flag("fake_backend"); flag("fake_intake", "ok"); flag("fake_looks")
        for (other in listOf("fake_plan", "fake_deck", "fake_balance", "fake_finish", "fake_media", "fake_making", "fake_many", "fake_empty_home", "fake_social", "fake_consent", "fake_report", "fake_search", "fake_experimental", "fake_videos")) flag(other, null)
        Ui.context.getSharedPreferences("videomk_create", 0).edit().clear().commit()
        Ui.context.getSharedPreferences("videomk_settings", 0).edit().putBoolean("media_privacy_seen", true).putBoolean("media_select_hint_seen", true).commit()
    }

    private fun launch() { Ui.launch(signedIn = true, tokens = fakeToken() to "") }
    private fun openVideo(title: String) {
        Ui.require("videoList", 30_000)
        (device.wait(Until.findObject(By.res("videoRow").hasDescendant(By.textContains(title))), 20_000) ?: error("'$title' is not on the list")).click()
        Ui.require("moreButton", 20_000)
    }
    /** Info is there once the video's description has arrived: tapped until its sheet shows the look. */
    private fun openInfo() { Ui.require("infoButton", 20_000); repeat(8) { Ui.require("infoButton").click(); if (Ui.find("infoLook", 2_500) != null) return }; error("Info did not open") }
    private fun openSettings() { (device.wait(Until.findObject(By.desc("Settings")), 20_000) ?: device.wait(Until.findObject(By.desc("Ajustes")), 5_000) ?: error("no settings button")).click(); Ui.require("aiConsentRow", 15_000) }

    /** R269: first-use consent sheet (from Create), its expanded list, then Settings with the row, the sheet in its Settings form and the withdraw confirmation. */
    @Test fun consent() {
        flag("fake_consent", "ask"); launch()
        Ui.openCreate(); Ui.require("composerField").text = "How bees make honey, explained for kids"
        Ui.require("sendButton").click(); Ui.require("consentSheet", 15_000); shot("01a_consent_sheet")
        Ui.require("consentDetails").click(); Thread.sleep(500); shot("01b_consent_sheet_expanded")
        device.swipe(device.displayWidth / 2, (device.displayHeight * 0.8).toInt(), device.displayWidth / 2, (device.displayHeight * 0.3).toInt(), 20); Thread.sleep(400); shot("01c_consent_sheet_expanded_end")
        Ui.require("consentAgree").click(); Ui.waitGone("consentSheet", 8_000)
    }

    @Test fun consentSettings() {
        flag("fake_consent", "granted"); launch()
        openSettings(); shot("01d_settings_row_on")
        Ui.require("aiConsentRow").click(); Ui.require("consentSheet", 10_000); Thread.sleep(600); shot("01e_consent_settings_sheet")
        Ui.require("consentDetails").click(); Thread.sleep(400); shot("01f_consent_settings_expanded")
        Ui.require("consentWithdraw").click(); Thread.sleep(800); shot("01g_withdraw_confirm")
    }

    @Test fun consentSettingsOff() {
        flag("fake_consent", "ask"); launch()
        openSettings(); shot("01h_settings_row_off")
        Ui.require("aiConsentRow").click(); Ui.require("consentSheet", 10_000); Thread.sleep(600); shot("01i_consent_settings_sheet_off")
    }

    /** R269: first-use sheet only (used for the Spanish capture). */
    @Test fun consentFirstUse() {
        flag("fake_consent", "ask"); launch()
        Ui.openCreate(); Ui.require("composerField").text = "Cómo hacen miel las abejas, para niños"
        Ui.require("sendButton").click(); Ui.require("consentSheet", 15_000); shot("01a_consent_sheet")
        Ui.require("consentDetails").click(); Thread.sleep(500); shot("01b_consent_sheet_expanded")
        device.swipe(device.displayWidth / 2, (device.displayHeight * 0.8).toInt(), device.displayWidth / 2, (device.displayHeight * 0.3).toInt(), 20); Thread.sleep(400); shot("01c_consent_sheet_expanded_end")
    }

    /** R269: Report this video. */
    @Test fun report() {
        flag("fake_report", "ok"); launch()
        openVideo("How bees make honey")
        Ui.require("moreButton").click(); Ui.clickText(Ui.context.getString(R.string.report_title), exists = true); shot("02a_more_menu")
        Ui.clickText(Ui.context.getString(R.string.report_title)); Ui.require("reportSheet", 10_000); shot("02b_report_sheet")
        Ui.require("reportReason-misleading").click(); Thread.sleep(300)
        Ui.require("reportField").text = "The narrator says something that is not true."; Thread.sleep(300); shot("02c_report_sheet_filled")
        Ui.require("reportSend").click(); Ui.require("reportThanks", 10_000); shot("02d_report_thanks")
    }

    /** R275: the Experimental tag on Cartoon, the line, and the tag in a finished video's details. */
    @Test fun experimental() {
        flag("fake_experimental"); launch()
        Ui.openCreate(); Ui.require("composerField").text = "How bees make honey, explained for kids"
        Ui.require("pillLook").click(); Ui.require("lookSheet"); shot("03a_style_picker")
        Ui.require("lookTile-cartoon").click(); Ui.waitGone("lookSheet", 4_000); Thread.sleep(500)
        shot("03b_create_cartoon_line")
        Ui.require("pillLook").click(); Ui.require("lookSheet"); shot("03c_style_picker_cartoon_chosen")
        Ui.require("lookDone").click(); Ui.waitGone("lookSheet", 4_000)
        device.pressBack(); Thread.sleep(400)
        // a finished video's details
        launch(); openVideo("How bees make honey")
        openInfo(); shot("03d_video_details")
    }

    /** R272: the Add sheet in My media. */
    @Test fun addSheet() {
        flag("fake_media", ""); flag("fake_videos", "mixed"); launch()
        Ui.require("tabMedia", 30_000).click(); Ui.require("mediaSearch", 20_000); Thread.sleep(1000)
        Ui.require("addMedia").click(); Ui.clickText(Ui.context.getString(R.string.add_choice_phone), exists = true); Ui.clickText(Ui.context.getString(R.string.add_choice_many), exists = true); shot("04a_add_sheet")
    }

    /** R273: searching (skeleton), failed (Try again), a filter let go. */
    @Test fun search() {
        flag("fake_media", ""); flag("fake_videos", "mixed"); launch()
        Ui.require("tabMedia", 30_000).click(); Ui.require("mediaSearch", 20_000); Thread.sleep(1000)
        shot("05a_media_before_search")
        flag("fake_search", "slow")
        Ui.require("mediaSearch").click(); Ui.require("mediaSearch").text = "snow peaks in Switzerland"; Thread.sleep(2500); shot("05b_searching_skeleton")
        flag("fake_search", "fail")
        Ui.require("mediaSearch").text = "snow peaks in Switzerland please"; Thread.sleep(3500); shot("05c_search_failed")
        flag("fake_search", "relaxed")
        (device.wait(Until.findObject(By.text("Try again")), 8_000) ?: device.wait(Until.findObject(By.text("Intentar de nuevo")), 3_000) ?: error("no Try again")).click(); Thread.sleep(3000); shot("05d_search_relaxed_note")
    }
}
