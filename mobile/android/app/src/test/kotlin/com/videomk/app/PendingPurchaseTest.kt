package com.videomk.app

import com.videomk.app.core.BillingGateway
import com.videomk.app.core.MemoryPendingMarkerStore
import com.videomk.app.core.OwnedPurchase
import com.videomk.app.core.PayApi
import com.videomk.app.core.PayInterval
import com.videomk.app.core.PayPlan
import com.videomk.app.core.PendingMarker
import com.videomk.app.core.PendingPurchase
import com.videomk.app.core.PendingStage
import com.videomk.app.core.PendingTokens
import com.videomk.app.core.PlansController
import com.videomk.app.core.PlansPhase
import com.videomk.app.core.PrepareOutcome
import com.videomk.app.core.PurchaseEvent
import com.videomk.app.core.PurchaseFlow
import com.videomk.app.core.PurchaseRequest
import com.videomk.app.core.StoreProduct
import com.videomk.app.core.Txt
import com.videomk.app.core.VerifyOutcome
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.currentTime
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.File

/** R545: a purchase paid at Play but not yet confirmed by the server: the marker, what the person may do, the retries. All on the JVM with a fake Play and a fake server, virtual time. */
@OptIn(ExperimentalCoroutinesApi::class)
class PendingPurchaseTest {
    private val products = listOf(StoreProduct(PayPlan.Pro, PayInterval.Monthly, "$14.99", 14_990_000, "USD", "off_pm"), StoreProduct(PayPlan.Max, PayInterval.Monthly, "$100.00", 100_000_000, "USD", "off_mm"))

    private class FakePlay(var held: MutableList<OwnedPurchase>? = mutableListOf(), var prices: List<StoreProduct>?) : BillingGateway {
        override val events = MutableSharedFlow<PurchaseEvent>(extraBufferCapacity = 8)
        override suspend fun connect() = true
        override suspend fun products() = prices
        override suspend fun launch(request: PurchaseRequest) = true
        override suspend fun owned() = held
        override fun manageUri(productId: String?) = "https://play.google.com/store/account/subscriptions"
    }

    private class FakeServer : PayApi {
        val verified = mutableListOf<String>()
        var answer: VerifyOutcome = VerifyOutcome.Retry
        var seenMarkerOnVerify: PendingMarker? = null
        var markerProbe: (() -> PendingMarker?)? = null
        override suspend fun prepare(): PrepareOutcome = PrepareOutcome.Ready("obf-1", null)
        override suspend fun verify(token: String): VerifyOutcome { verified += token; seenMarkerOnVerify = markerProbe?.invoke(); return answer }
    }

    private class MemoryTokens : PendingTokens {
        private val set = mutableSetOf<String>()
        override fun all() = set.toSet(); override fun add(token: String) { set += token }; override fun remove(token: String) { set -= token }
    }

    private lateinit var play: FakePlay
    private lateinit var server: FakeServer
    private lateinit var tokens: MemoryTokens
    private lateinit var marker: MemoryPendingMarkerStore
    private var changed = 0
    private lateinit var scope: TestScope
    private fun controller(now: () -> Long = { scope.currentTime }) = PlansController(play, server, tokens, marker, now) { changed++ }
    private fun sub(token: String = "tok-1", product: String = "videomk_pro", pending: Boolean = false) = OwnedPurchase(token, product, pending)

    @Before fun setUp() { Txt.provider = JvmStringProvider(); play = FakePlay(prices = products); server = FakeServer(); tokens = MemoryTokens(); marker = MemoryPendingMarkerStore(); changed = 0; scope = TestScope() }

    // ---- pure rules
    @Test fun `the backoff is 5 s, 15 s, 45 s, 2 min, then every 5 min`() {
        assertEquals(listOf(5_000L, 15_000L, 45_000L, 120_000L, 300_000L, 300_000L), (0..5).map { PendingPurchase.backoffMs(it) })
    }

    @Test fun `the stage moves from verifying to delayed after a minute and to needs help after an hour, Play waiting wins`() {
        val m = PendingMarker("pro", 1_000)
        assertEquals(PendingStage.Verifying, PendingPurchase.stage(m, 1_000 + 59_999))
        assertEquals(PendingStage.Delayed, PendingPurchase.stage(m, 1_000 + 60_000))
        assertEquals(PendingStage.NeedsHelp, PendingPurchase.stage(m, 1_000 + PendingPurchase.HELP_MS))
        assertEquals(PendingStage.StoreWaiting, PendingPurchase.stage(m.copy(storeWaiting = true), 1_000 + PendingPurchase.HELP_MS))
        assertEquals("a clock that moved back is not a crash", PendingStage.Verifying, PendingPurchase.stage(m, 0))
    }

    // ---- the marker, the buttons
    @Test fun `a paid purchase the server cannot confirm leaves a marker, hides every buy path and keeps the token`() = scope.runTest {
        val c = controller(); c.load()
        server.markerProbe = { marker.load() }
        c.handle(PurchaseEvent.Purchased(listOf(sub())))
        assertNotNull("the marker is on disk before the server was asked", server.seenMarkerOnVerify)
        val s = c.state.value
        assertEquals("pro", s.pending?.planId); assertFalse("no second purchase while it waits", s.canBuy); assertEquals(setOf("tok-1"), tokens.all()); assertEquals(PlansPhase.Ready, s.phase)
        assertEquals(PendingStage.Verifying, PendingPurchase.stage(s.pending!!, scope.currentTime)); assertEquals(0, changed)
    }

    @Test fun `the marker survives a restart and the new process keeps trying`() = scope.runTest {
        controller().also { it.load(); it.handle(PurchaseEvent.Purchased(listOf(sub()))) }   // the app is closed here
        val next = controller()
        assertNotNull("the pending card is there from the first frame", next.state.value.pending); assertFalse(next.state.value.canBuy)
        server.answer = VerifyOutcome.Ok("verified", "pro")
        next.listen(backgroundScope); runCurrent()
        advanceTimeBy(5_001); runCurrent()
        assertNull(marker.load()); assertNull(next.state.value.pending); assertEquals(PurchaseFlow.Done("pro"), next.state.value.flow); assertEquals(1, changed); assertTrue(tokens.all().isEmpty())
    }

    @Test fun `retries run at 5 s, 15 s, 45 s, 2 min and then every 5 min, and stop when the server confirms`() = scope.runTest {
        val c = controller(); c.listen(backgroundScope); c.load()
        c.handle(PurchaseEvent.Purchased(listOf(sub())))
        val base = server.verified.size
        fun tries() = server.verified.size - base
        advanceTimeBy(4_999); runCurrent(); assertEquals(0, tries())
        advanceTimeBy(2); runCurrent(); assertEquals(1, tries())                      // t = 5 s
        advanceTimeBy(15_000); runCurrent(); assertEquals(2, tries())                 // t = 20 s
        advanceTimeBy(45_000); runCurrent(); assertEquals(3, tries())                 // t = 65 s
        advanceTimeBy(120_000); runCurrent(); assertEquals(4, tries())                // t = 185 s
        advanceTimeBy(300_000); runCurrent(); assertEquals(5, tries())                // then every 5 min
        advanceTimeBy(300_000); runCurrent(); assertEquals(6, tries())
        assertNotNull(marker.load()); assertFalse(c.state.value.canBuy)
        server.answer = VerifyOutcome.Ok("already_granted", "pro")   // the server settles: idempotent route, same token
        advanceTimeBy(300_000); runCurrent()
        assertNull(marker.load()); assertEquals(1, changed); val after = server.verified.size
        advanceTimeBy(900_000); runCurrent(); assertEquals("no more tries once confirmed", after, server.verified.size)
    }

    @Test fun `Check now sends the held purchase again and, when the server confirms, clears the marker and refreshes the plan`() = scope.runTest {
        val c = controller(); c.load(); c.handle(PurchaseEvent.Purchased(listOf(sub())))
        play.held = mutableListOf(sub())
        server.answer = VerifyOutcome.Ok("verified", "pro")
        c.checkNow(manual = true)
        assertNull(c.state.value.pending); assertEquals(1, changed); assertEquals(PurchaseFlow.Done("pro"), c.state.value.flow); assertFalse(c.state.value.busy)
        assertEquals("the buy button is back only now (Pro is held, so it says this is your plan)", PlansPhase.Ready, c.state.value.phase)
    }

    @Test fun `Check now while the server is still not answering keeps the card and does not loop`() = scope.runTest {
        val c = controller(); c.load(); c.handle(PurchaseEvent.Purchased(listOf(sub()))); play.held = mutableListOf(sub())
        val before = server.verified.size
        c.checkNow(manual = true)
        assertEquals(before + 1, server.verified.size); assertNotNull(c.state.value.pending); assertFalse(c.state.value.busy)
    }

    // ---- Play's own pending state
    @Test fun `Play's own pending payment is waiting for the payment, sends nothing and blocks buying`() = scope.runTest {
        val c = controller(); c.load()
        c.handle(PurchaseEvent.Pending(listOf(sub(pending = true))))
        val m = c.state.value.pending!!
        assertTrue(m.storeWaiting); assertEquals(PendingStage.StoreWaiting, PendingPurchase.stage(m, scope.currentTime)); assertTrue(server.verified.isEmpty()); assertFalse(c.state.value.canBuy)
    }

    @Test fun `Play's pending payment that is cancelled or ends without a purchase drops the marker`() = scope.runTest {
        val c = controller(); c.load(); c.handle(PurchaseEvent.Pending(listOf(sub(pending = true))))
        play.held = mutableListOf()   // the person cancelled it in Play
        c.checkNow(manual = true)
        assertNull(c.state.value.pending); assertTrue(c.state.value.canBuy)
    }

    @Test fun `Play pending then paid, the marker turns into verifying and the server confirms`() = scope.runTest {
        val c = controller(); c.load(); c.handle(PurchaseEvent.Pending(listOf(sub(pending = true))))
        server.answer = VerifyOutcome.Ok("verified", "pro")
        c.handle(PurchaseEvent.Purchased(listOf(sub())))
        assertNull(c.state.value.pending); assertEquals(PurchaseFlow.Done("pro"), c.state.value.flow)
    }

    // ---- already owned while the server says Free
    @Test fun `ITEM_ALREADY_OWNED while the server says Free is a pending verification, never a second purchase`() = scope.runTest {
        play.held = mutableListOf(sub("tok-owned"))
        val c = controller(); c.load()
        c.handle(PurchaseEvent.AlreadyOwned)   // the server cannot confirm (Retry)
        assertEquals(listOf("tok-owned"), server.verified); assertNotNull(c.state.value.pending); assertFalse(c.state.value.canBuy)
        server.answer = VerifyOutcome.Ok("verified", "pro"); c.checkNow(manual = true)
        assertNull(c.state.value.pending); assertEquals(1, changed)
    }

    @Test fun `already owned with nothing visible at Play yet still blocks buying and is retried`() = scope.runTest {
        play.held = mutableListOf()
        val c = controller(); c.load(); c.handle(PurchaseEvent.AlreadyOwned)
        assertNotNull(c.state.value.pending); assertFalse(c.state.value.canBuy)
    }

    // ---- when the marker goes away for good
    @Test fun `a refusal that can never become valid clears the marker with words, a passing failure does not`() = scope.runTest {
        val c = controller(); c.load()
        server.answer = VerifyOutcome.Refused("belongs_to_another_account")
        c.handle(PurchaseEvent.Purchased(listOf(sub())))
        assertNull(c.state.value.pending); assertNull(marker.load()); assertEquals(PurchaseFlow.Failed("belongs_to_another_account"), c.state.value.flow); assertTrue(tokens.all().isEmpty())
    }

    @Test fun `an old marker with nothing to send and nothing at Play is dropped, a young one is kept`() = scope.runTest {
        marker.save(PendingMarker("pro", 0)); val c = controller { PendingPurchase.GIVE_UP_MS - 1 }; c.checkNow(manual = true); assertNotNull(c.state.value.pending)
        val old = controller { PendingPurchase.GIVE_UP_MS + 1 }; old.checkNow(manual = true); assertNull(old.state.value.pending); assertNull(marker.load())
    }

    @Test fun `the quiet check at start and resume goes ahead of the 30 second gap while a purchase waits`() = scope.runTest {
        val c = controller(); c.load(); c.handle(PurchaseEvent.Purchased(listOf(sub()))); c.syncQuiet(now = 1_000_000)
        val n = server.verified.size; c.syncQuiet(now = 1_000_001)
        assertTrue("a waiting purchase is asked again at every resume", server.verified.size > n)
    }

    @Test fun `without a marker the quiet check keeps its gap and shows nothing`() = scope.runTest {
        val c = controller(); c.load(); c.syncQuiet(now = 1_000_000); c.syncQuiet(now = 1_000_001)
        assertNull(c.state.value.pending); assertTrue(server.verified.isEmpty())
    }

    // ---- the words
    private fun pend(dir: String) = JvmStringProvider.Catalog.load(dir).strings.filterKeys { it.startsWith("pend_") }

    @Test fun `the pending words exist in all four languages with the same placeholders`() {
        val en = pend("values"); assertEquals(12, en.size)
        fun ph(t: String) = Regex("%(\\d+\\$)?[sd]").findAll(t).map { it.value }.sorted().toList()
        for (dir in listOf("values-es", "values-ko", "values-ja")) { val m = pend(dir); assertEquals(dir, en.keys, m.keys); for ((k, v) in en) assertEquals("$dir $k", ph(v), ph(m[k]!!)) }
    }

    @Test fun `the English words are the owner's, never mention minutes of video, another way to pay or a dash`() {
        val en = pend("values")
        assertEquals("This can take a few minutes. You don't need to pay again.", en["pend_body"])
        assertEquals("Need help? hello@videomk.com", en["pend_help"]); assertEquals("Check now", en["pend_check"])
        assertEquals("This is taking longer than usual. Your payment is safe. We'll keep trying, and you can close the app.", en["pend_delayed"])
        assertEquals("Waiting for your payment to complete in Google Play. You don't need to pay again.", en["pend_store"])
        for (dir in listOf("values", "values-es", "values-ko", "values-ja")) for ((k, v) in pend(dir)) {
            assertFalse("$dir $k has a dash", v.contains("—") || v.contains("–") || v.contains(" - "))
            assertFalse("$dir $k relates credits to time", Regex("(?i)(credit|crédito|크레딧|クレジット).*(minute|minuto|분|分)").containsMatchIn(v))
            assertFalse("$dir $k names another way to pay", Regex("(?i)(stripe|app store|apple|browser|navegador|https?://)").containsMatchIn(v))
        }
    }

    @Test fun `the screens are wired to the marker, and the plans sheet drops the list and the buy button while it waits`() {
        val dir = "src/main/kotlin/com/videomk/app/ui/"
        val plans = File(dir + "PlansSheet.kt").readText(); val wallet = File(dir + "WalletScreen.kt").readText(); val root = File(dir + "Root.kt").readText(); val lib = File(dir + "LibraryScreen.kt").readText()
        assertTrue(plans.contains("PendingCard(")); assertTrue(plans.contains("if (waiting == null) when (s.phase)"))
        assertTrue(wallet.contains("PendingBanner(")); assertTrue(lib.contains("PendingChip(")); assertTrue(root.contains("pendingPurchase"))
        assertTrue(File(dir + "PendingPurchaseUi.kt").readText().contains("pendingCheck"))
    }
}
