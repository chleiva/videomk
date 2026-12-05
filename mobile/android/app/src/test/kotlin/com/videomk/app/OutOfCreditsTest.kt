package com.videomk.app

import com.videomk.app.core.CreateGate
import com.videomk.app.core.OutOfCredits
import com.videomk.app.core.PlanState
import com.videomk.app.core.PlansMode
import com.videomk.app.core.WalletInfo
import com.videomk.app.core.parseObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** R549: no dead end when the free credits are used up; the plan is read from the server, never drawn from an old copy. */
class OutOfCreditsTest {
    private fun wallet(free: String, next: String? = null, plan: String = "free"): WalletInfo {
        val n = if (next != null) ",\"next_free_credit_at\":\"$next\"" else ""
        return WalletInfo.fromJson(parseObject("{\"balance\":0,\"plan\":{\"id\":\"$plan\",\"name\":\"$plan\"},\"free\":$free$n}"))
    }

    @Test fun `the action is the pending card, Upgrade or See plans, never nothing`() {
        assertEquals(OutOfCredits.Action.Pending, OutOfCredits.action(true, PlansMode.Buy))
        assertEquals(OutOfCredits.Action.Pending, OutOfCredits.action(true, PlansMode.ReadOnly))
        assertEquals(OutOfCredits.Action.Upgrade, OutOfCredits.action(false, PlansMode.Buy))
        assertEquals(OutOfCredits.Action.SeePlans, OutOfCredits.action(false, PlansMode.ReadOnly))
    }

    @Test fun `the used-up free account is locked and carries the next free credit date`() {
        val used = "{\"available\":false,\"reason\":\"used\",\"message\":\"You have used your free credits. Choose a plan to keep creating.\"}"
        val g = CreateGate.locked(wallet(used, "2026-12-06T00:00:00Z"), PlanState.NONE)!!
        assertEquals("used", g.reason)
        assertEquals(java.time.Instant.parse("2026-12-06T00:00:00Z"), g.resumesAt)
        assertNull(CreateGate.locked(wallet(used, "2026-12-06T00:00:00Z").copy(balance = 2), PlanState.NONE))
    }

    @Test fun `no date is invented when the server gives none or free creation is off`() {
        assertNull(CreateGate.locked(wallet("{\"available\":false,\"reason\":\"used\"}"), PlanState.NONE)!!.resumesAt)
        assertNull(CreateGate.locked(wallet("{\"available\":false,\"reason\":\"off\"}", "2026-12-06T00:00:00Z"), PlanState.NONE)!!.resumesAt)
        val own = CreateGate.locked(wallet("{\"available\":false,\"reason\":\"paused\",\"resumes_at\":\"2026-12-05T20:00:00Z\"}", "2026-12-06T00:00:00Z"), PlanState.NONE)!!
        assertEquals(java.time.Instant.parse("2026-12-05T20:00:00Z"), own.resumesAt)   // the free state's own time wins
    }

    private fun src(p: String) = File("src/main/kotlin/com/videomk/app/$p").readText()

    @Test fun `the locked Create screen has the action button and a close`() {
        val s = src("ui/CreateScreen.kt")
        assertTrue(s.contains("testTag(\"lockedUpgrade\")"))
        assertTrue(s.contains("OutOfCredits.action(purchasePending"))
        assertTrue(s.contains("testTag(\"createCancel\")"))   // the X above it
        assertTrue(src("ui/Root.kt").contains("purchasePending = pendingPurchase != null, onOpenPlans = { plansOpen = true }"))
    }

    @Test fun `the Credits sheet always has a way to the plans and does not draw an old plan`() {
        val w = src("ui/WalletScreen.kt")
        assertTrue(w.contains("app.invalidateWallet(); app.refreshWallet()"))
        assertTrue(w.contains("state.walletFresh && m.planLabel != null"))
        assertTrue(w.contains("nudge_see_plans"))   // the read-only entry where purchases are off
        assertFalse(w.contains("onOpenPlans != null && com.videomk.app.core.PlansEntry.visible(state.purchases) && !m.unlimited"))
    }

    @Test fun `the plan is read again on resume, on opening, after a purchase result and after a plan refusal`() {
        val r = src("ui/Root.kt")
        assertTrue(r.contains("Lifecycle.Event.ON_RESUME) { refreshPlan() }"))
        assertTrue(r.contains("LaunchedEffect(plansOpen) { if (plansOpen) refreshPlan() }"))
        assertTrue(r.contains("PurchaseFlow.Done || plansState.flow is com.videomk.app.core.PurchaseFlow.Failed"))
        assertTrue(r.contains("composer.onPlanRefused"))
        assertTrue(src("ui/ComposerViewModel.kt").contains("if (s is CreateStop.Plan) onPlanRefused?.invoke()"))
        val a = src("ui/AppViewModel.kt")
        assertTrue(a.contains("walletFresh = true"))
        assertTrue(a.contains("fun invalidateWallet()"))
    }

    @Test fun `the new string exists in en es ko ja and never talks about minutes`() {
        for (dir in listOf("values", "values-es", "values-ko", "values-ja")) {
            val t = File("src/main/res/$dir/strings_nudge.xml").readText()
            val m = Regex("name=\"oc_see_purchase\">([^<]+)<").find(t)
            assertNotNull(dir, m)
            assertFalse(m!!.groupValues[1].lowercase().contains("minut"))
        }
    }
}
