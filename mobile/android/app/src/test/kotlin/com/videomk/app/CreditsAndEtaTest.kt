package com.videomk.app

import com.videomk.app.core.*
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/**
 * R263: the Credits sheet's rules (docs/USAGE_AND_CREDITS_SCREEN_DESIGN_2026-11-30.md Q0: one rule for unlimited, "Account: Test", "coming soon" only on Free, a price sentence that cannot go stale) and the time
 * left from the server (docs/ETA_CALCULATOR_2026-11-30.md section 7: its line as received, no countdown on the phone, calm when stalled, the phone's own estimate only as the fallback).
 * Invented data only.
 */
class CreditsAndEtaTest {
    @Before fun setUp() { Txt.provider = JvmStringProvider() }

    private fun wallet(balance: Int = 12, unlimited: Boolean = false, plan: String = "free", name: String = plan.replaceFirstChar { it.uppercase() }, test: Boolean = false, canUpgrade: Boolean = false, buckets: String = """[{"kind":"signup","remaining":12,"expires_at":1800000000}]""") =
        WalletInfo.fromJson(Json.parseToJsonElement("""{"balance":$balance,"unlimited":$unlimited,"buckets":$buckets,"can_upgrade":$canUpgrade,"plan":{"id":"$plan","name":"$name","test_account":$test,"limits":{"max_seconds":720,"resolutions":["1080p","2160p"]}}}""").jsonObject)

    // ---- the Credits sheet

    @Test fun `an unlimited account shows the word in every build - never the 999, never digits`() {
        val m = CreditsSheetModel.of(wallet(balance = 999, unlimited = true, plan = "max", test = true))
        assertTrue(m.unlimited); assertEquals("Unlimited", m.heroValue); assertNull(m.heroWord); assertEquals("Unlimited credits", m.heroSpoken)
        assertFalse(m.heroValue.any { it.isDigit() }); assertFalse(m.heroSpoken.any { it.isDigit() })
        assertEquals("Test account. Your videos don't use credits.", m.unlimitedLine)
        assertFalse("no bucket rows", m.showBuckets); assertFalse(m.showNextFree); assertFalse("no coming soon", m.showComingSoon)
    }

    @Test fun `a normal account shows its balance and its buckets`() {
        val m = CreditsSheetModel.of(wallet(balance = 12))
        assertEquals("12", m.heroValue); assertEquals("credits", m.heroWord); assertEquals("You have 12 credits", m.heroSpoken); assertNull(m.unlimitedLine)
        assertTrue(m.showBuckets); assertTrue(m.showNextFree)
        assertEquals("credit", CreditsSheetModel.of(wallet(balance = 1)).heroWord)
    }

    @Test fun `a test account says Account Test, never the plan it borrows the rights of`() {
        val m = CreditsSheetModel.of(wallet(unlimited = true, plan = "max", test = true))
        assertEquals("Account", m.planLabel); assertEquals("Test", m.planValue)
        assertFalse("Max" in (m.planValue + m.planLabel))
        assertEquals("the limits line stays", "Videos up to 12 min · 4K", m.planLimits)
        assertEquals("Account", CreditsSheetModel.of(wallet(unlimited = true, plan = "max", test = false)).planLabel)   // unlimited without the flag is still not a plan
    }

    @Test fun `Free Pro and Max show their plan name and coming soon only appears on Free when nothing can be bought`() {
        for ((plan, name) in listOf("free" to "Free", "pro" to "Pro", "max" to "Max")) {
            val m = CreditsSheetModel.of(wallet(plan = plan, name = name))
            assertEquals("Plan", m.planLabel); assertEquals(name, m.planValue)
            assertEquals("coming soon only on Free ($plan)", plan == "free", m.showComingSoon)
        }
        assertFalse("can_upgrade true: nothing is coming", CreditsSheetModel.of(wallet(plan = "free", canUpgrade = true)).showComingSoon)
        assertFalse(CreditsSheetModel.of(wallet(plan = "pro", canUpgrade = false)).showComingSoon)
        assertNull("no plan from the server, no plan row", CreditsSheetModel.of(WalletInfo(balance = 3)).planValue)
        assertFalse(CreditsSheetModel.of(WalletInfo(balance = 3)).showComingSoon)
    }

    @Test fun `the price sentence states no number and no 4K line, in English and Spanish`() {
        assertEquals("You see the price before you start. Free credits end on the date shown; bought credits never end.", CreditsSheetModel.of(wallet()).explainer)
        for (dir in listOf("values", "values-es")) {
            val c = JvmStringProvider.Catalog.load(dir).strings
            assertFalse("no stale rate in $dir", Regex("\\d").containsMatchIn(c["wallet_how_short"]!!)); assertFalse("wallet_how_4k" in c)
        }
        Txt.provider = JvmStringProvider("es")
        try {
            val m = CreditsSheetModel.of(wallet(unlimited = true, plan = "max", test = true))
            assertEquals("Ves el precio antes de empezar. Los créditos gratis vencen en la fecha indicada; los comprados no vencen.", m.explainer)
            assertEquals("Sin límite", m.heroValue); assertEquals("Créditos ilimitados", m.heroSpoken); assertEquals("Cuenta", m.planLabel); assertEquals("De prueba", m.planValue)
            assertEquals("Cuenta de prueba. Tus videos no usan créditos.", m.unlimitedLine)
            val n = CreditsSheetModel.of(wallet(balance = 5)); assertEquals("Tienes 5 créditos", n.heroSpoken)
        } finally { Txt.provider = JvmStringProvider() }
    }

    // ---- the time left

    private fun video(eta: String? = null) = VideoItem.fromJson(Json.parseToJsonElement("""{"video_id":"v1","status":"STARTED_PROCESSING"${if (eta != null) ""","eta":$eta""" else ""}}""").jsonObject)
    private val local = 600.0 to 1_000_000L

    @Test fun `the server line is read as received`() {
        val v = video("""{"left_s":{"low":420,"expected":720,"high":900},"phase":"scenes","updated_at":"2026-11-30T10:00:00Z","late":false,"stalled":false,"line":"About 12 min left"}""")
        assertEquals("About 12 min left", v.eta!!.line); assertEquals(720.0, v.eta!!.expectedSeconds!!, 0.0); assertFalse(v.eta!!.stalled)
        assertNull("older server: no eta", video().eta)
        assertNull("an eta with nothing to say is nothing", video("""{"phase":"plan"}""").eta)
    }

    @Test fun `the server line wins over the phone's estimate and nothing counts down between polls`() {
        val v = video("""{"line":"About 12 min left","stalled":false,"late":false}""")
        val at = listOf(0L, 5L, 60L, 600L, 5000L).map { EtaLine.timeLeft(v.eta, local, 1_000_000L + it * 1000) }
        assertEquals("the same answer is the same text at every moment", setOf("About 12 min left"), at.toSet())
        assertEquals("a new answer is new text", "About 14 min left", EtaLine.timeLeft(video("""{"line":"About 14 min left"}""").eta, local, 5))
        assertEquals("the number may rise: it is not held down", listOf("About 4 min left", "About 9 min left"), listOf("About 4 min left", "About 9 min left").map { EtaLine.timeLeft(video("""{"line":"$it"}""").eta, local, 0) })
    }

    @Test fun `almost done and late lines are shown as the server worded them`() {
        assertEquals("Almost done", EtaLine.timeLeft(video("""{"line":"Almost done","almost":true}""").eta, null, 0))
        val late = video("""{"line":"Taking longer than usual: about 6 min left","late":true}""").eta!!
        assertTrue(late.late); assertEquals("Taking longer than usual: about 6 min left", EtaLine.timeLeft(late, local, 0))
    }

    @Test fun `stalled is calm - the server line, or Taking longer than usual when it sent none`() {
        assertEquals("Taking longer than usual", EtaLine.timeLeft(video("""{"line":"Taking longer than usual","stalled":true}""").eta, local, 0))
        val bare = video("""{"stalled":true}""").eta!!
        assertTrue(bare.stalled); assertEquals("Taking longer than usual", EtaLine.timeLeft(bare, local, 0))
        assertNotEquals("not the phone's countdown", EtaLine.text(EtaLine.left(local, 1_000_000L)!!), EtaLine.timeLeft(bare, local, 1_000_000L))
        Txt.provider = JvmStringProvider("es")
        try { assertEquals("Está tardando más de lo normal", EtaLine.timeLeft(bare, null, 0)) } finally { Txt.provider = JvmStringProvider() }
    }

    @Test fun `without an eta from the server the phone's own estimate is the fallback, as before`() {
        assertEquals("About 10 min left", EtaLine.timeLeft(null, local, 1_000_000L))
        assertEquals("About 5 min left", EtaLine.timeLeft(null, local, 1_000_000L + 300_000))
        assertNull("no estimate at all, no line", EtaLine.timeLeft(null, null, 0))
    }

    @Test fun `the card and the detail show the server line, and it is a live region only where the text changes`() {
        val snap = MakingSnapshot.of("A walk by the lake", VideoStatus.Stage.Rendering, 30.0, 2.0)
        val v = video("""{"line":"About 12 min left"}""")
        val shown = snap.copy(eta = EtaLine.timeLeft(v.eta, local, 0))
        assertEquals("About 12 min left", shown.etaShort); assertTrue(shown.spoken().contains("About 12 min left."))
        // two polls with the same server answer give equal text: a polite live region announces nothing; a new answer is announced once
        val again = snap.copy(eta = EtaLine.timeLeft(video("""{"line":"About 12 min left"}""").eta, local, 60_000))
        assertEquals(shown.etaShort, again.etaShort)
        assertNotEquals(shown.etaShort, snap.copy(eta = EtaLine.timeLeft(video("""{"line":"About 11 min left"}""").eta, local, 0)).etaShort)
    }

    // ---- the quote at Create

    @Test fun `Create uses the quote's expected seconds, else high as before`() {
        fun price(eta: String) = QuoteRules.Price(10, true, false, false, QuoteResult.fromJson(Json.parseToJsonElement("""{"credits":10,"eta_seconds":$eta}""").jsonObject))
        assertEquals(720.0, QuoteRules.etaSeconds(price("""{"low":420,"expected":720,"high":900}""")))
        assertEquals("an older server has no expected", 900.0, QuoteRules.etaSeconds(price("""{"low":420,"high":900}""")))
        assertNull(QuoteRules.etaSeconds(QuoteRules.Price(null, false, false, false, null)))
    }
}
