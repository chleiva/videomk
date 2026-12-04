package com.videomk.app

import com.videomk.app.core.LimitKind
import com.videomk.app.core.LockedFeature
import com.videomk.app.core.PlanInfo
import com.videomk.app.core.PlansMode
import com.videomk.app.core.PurchasesInfo
import com.videomk.app.core.QuoteRules
import com.videomk.app.core.UpgradeNudge
import com.videomk.app.core.UpgradeNudges
import com.videomk.app.core.UpgradeReason
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory

/** R543: the upgrade nudge. Plain words per limit, the lowest plan from the server, Upgrade only where Google Play plans can be bought, four languages, no credits-to-minutes talk. */
class UpgradeNudgeTest {
    @Test fun `codes map to the kind of limit`() {
        assertEquals(LimitKind.Photos, LimitKind.of("plan_photos"))
        assertEquals(LimitKind.Photos, LimitKind.of("plan_photos_total"))
        assertEquals(LimitKind.Length, LimitKind.of("plan_length"))
        assertEquals(LimitKind.Resolution, LimitKind.of("plan_resolution"))
        assertEquals(LimitKind.VideoClips, LimitKind.of("plan_video_upload"))
        assertEquals(LimitKind.LibraryVideos, LimitKind.of("library_videos_full"))
        assertEquals(LimitKind.PremiumLooks, LimitKind.of("premium_looks"))
        assertEquals(LimitKind.PriorityQueue, LimitKind.of("priority_queue"))
        assertEquals(LimitKind.CreateMore, LimitKind.of("free_monthly_cap"))
        assertEquals(LimitKind.Other, LimitKind.of("something_else"))
        assertEquals(LimitKind.Other, LimitKind.of(null))
    }

    @Test fun `the photo limit says the Free plan, the number and what to do`() {
        val r = UpgradeReason(LimitKind.Photos, "pro", number = 30)
        assertEquals("You're on the Free plan. To use more than 30 photos and videos in one video you need to upgrade.", UpgradeNudge.message(r, "free"))
        assertEquals("The Pro plan is the lowest one that includes this.", UpgradeNudge.lowestLine(r))
    }

    @Test fun `every kind has its own plain sentence and a paid plan name is used as is`() {
        val sentences = LimitKind.entries.map { UpgradeNudge.message(UpgradeReason(it, null, 30, "4K"), "pro") }
        assertEquals("one sentence per kind", LimitKind.entries.size, sentences.toSet().size)
        for (s in sentences) { assertTrue(s, s.startsWith("You're on the Pro plan. To ")); assertTrue(s, s.endsWith("you need to upgrade.")) }
        assertEquals("You're on the Free plan. To make videos in 4K you need to upgrade.", UpgradeNudge.message(UpgradeReason(LimitKind.Resolution, "max", text = "4K"), "free"))
        assertEquals("You're on the Free plan. To make videos longer than 1 min you need to upgrade.", UpgradeNudge.message(UpgradeReason(LimitKind.Length, "pro", text = "1 min"), null))
    }

    @Test fun `no lowest plan line when the server named none`() {
        assertNull(UpgradeNudge.lowestLine(UpgradeReason(LimitKind.Photos)))
    }

    @Test fun `the button says Upgrade only where Google Play plans are on, See plans everywhere else`() {
        val on = PurchasesInfo(google = true, apiBase = "https://pay.example")
        assertEquals(PlansMode.Buy, UpgradeNudge.mode(on))
        assertEquals(PlansMode.ReadOnly, UpgradeNudge.mode(PurchasesInfo.OFF))
        assertEquals(PlansMode.ReadOnly, UpgradeNudge.mode(PurchasesInfo(google = true, apiBase = null)))   // no pay address: nothing can be bought
        assertEquals(PlansMode.ReadOnly, UpgradeNudge.mode(PurchasesInfo(google = false, apiBase = "https://pay.example")))
        assertEquals("Upgrade", UpgradeNudge.primaryLabel(PlansMode.Buy))
        assertEquals("See plans", UpgradeNudge.primaryLabel(PlansMode.ReadOnly))
    }

    @Test fun `the plans and what is locked come from the server answer`() {
        val o = Json.parseToJsonElement("""{"id":"free","name":"Free","limits":{"max_seconds":30,"resolutions":["720p"],"photos_per_video":30,"watermark_forced":true},
            "locked":[{"feature":"length","value":180,"requires_plan":"pro"},{"feature":"resolution","value":"2160p","requires_plan":"max"},{"feature":"premium_looks","value":true,"requires_plan":"pro"}],
            "plans":[{"id":"free","name":"Free","limits":{"max_seconds":30,"resolutions":["720p"],"photos_per_video":30}},{"id":"pro","name":"Pro","limits":{"max_seconds":180,"resolutions":["720p","1080p"],"photos_per_video":100,"priority_queue":true}}]}""").jsonObject
        val p = PlanInfo.fromJson(o)!!
        assertEquals(listOf("free", "pro"), p.catalog.map { it.id })
        assertEquals(100, p.catalog[1].photosPerVideo)
        assertTrue(p.catalog[1].priorityQueue)
        assertEquals("pro", UpgradeNudge.lockedPlan(p, LimitKind.Length))
        assertEquals("max", UpgradeNudge.lockedPlan(p, LimitKind.Resolution))
        assertEquals("pro", UpgradeNudge.lockedPlan(p, LimitKind.PremiumLooks))
        assertNull(UpgradeNudge.lockedPlan(p, LimitKind.Watermark))
        val r = UpgradeNudge.fromLocked(LockedFeature("resolution", "2160p", "max"), p)
        assertEquals("You're on the Free plan. To make videos in 4K you need to upgrade.", UpgradeNudge.message(r, p.id))
        assertEquals("max", r.requiresPlan)
        // reasonFor prefers the server's own plan on the refusal, else the plan's locked list
        assertEquals("max", UpgradeNudge.reasonFor(LimitKind.Length, p, requiresPlan = "max").requiresPlan)
        assertEquals("pro", UpgradeNudge.reasonFor(LimitKind.Length, p).requiresPlan)
    }

    @Test fun `a quote limit becomes a reason with the server's plan, whatever can_upgrade says`() {
        val items = QuoteRules.upgradeReason(QuoteRules.Limit.PlanItems("free", 30, canUpgrade = false, requiresPlan = "pro"), null)!!
        assertEquals(UpgradeReason(LimitKind.Photos, "pro", number = 30), items)
        val msg = QuoteRules.upgradeReason(QuoteRules.Limit.Message("x", false, code = "plan_resolution", requiresPlan = "max"), null)!!
        assertEquals(LimitKind.Resolution, msg.kind)
        assertEquals("max", msg.requiresPlan)
        assertNull("a short balance is about credits, not the plan", QuoteRules.upgradeReason(QuoteRules.Limit.Credits(5, 2), null))
        assertNull(QuoteRules.upgradeReason(QuoteRules.Limit.None, null))
    }

    @Test fun `the host holds one nudge until it is dismissed`() {
        UpgradeNudges.dismiss()
        assertNull(UpgradeNudges.current.value)
        UpgradeNudges.show(UpgradeReason(LimitKind.Photos, "pro", 30))
        assertNotNull(UpgradeNudges.current.value)
        UpgradeNudges.dismiss()
        assertNull(UpgradeNudges.current.value)
    }

    // ---- strings: four languages, same keys, same placeholders, never credits tied to minutes

    private fun load(dir: String): Map<String, String> {
        val f = File("src/main/res/$dir/strings_nudge.xml")
        assertTrue("$dir/strings_nudge.xml exists", f.exists())
        val nodes = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(f).documentElement.getElementsByTagName("string")
        return (0 until nodes.length).associate { (nodes.item(it) as org.w3c.dom.Element).let { e -> e.getAttribute("name") to e.textContent } }
    }

    @Test fun `all four languages carry every nudge string with the same placeholders`() {
        val en = load("values")
        assertTrue(en.size >= 25)
        for (dir in listOf("values-es", "values-ko", "values-ja")) {
            val other = load(dir)
            assertEquals("$dir keys", en.keys, other.keys)
            val ph = Regex("%\\d\\$[sd]")
            for ((k, v) in en) assertEquals("$dir $k placeholders", ph.findAll(v).map { it.value }.sorted().toList(), ph.findAll(other.getValue(k)).map { it.value }.sorted().toList())
        }
    }

    @Test fun `no nudge text relates credits to minutes of video or names another way to pay`() {
        for (dir in listOf("values", "values-es", "values-ko", "values-ja")) for ((k, v) in load(dir)) {
            assertFalse("$dir $k", Regex("(?i)credit|crédito|크레딧|クレジット|stripe|paypal|http|www\\.").containsMatchIn(v))
        }
    }

    @Test fun `the read-only view says subscriptions are not available yet and offers no buy wording`() {
        val en = load("values")
        assertEquals("Subscriptions are not available yet.", en.getValue("nudge_not_yet"))
        assertFalse(en.getValue("nudge_ro_intro").contains("buy", ignoreCase = true))
    }
}
