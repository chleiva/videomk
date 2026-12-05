package com.videomk.app

import com.android.billingclient.api.BillingClient.BillingResponseCode as Code
import com.android.billingclient.api.BillingFlowParams.ProductDetailsParams.SubscriptionProductReplacementParams.ReplacementMode as NewMode
import com.android.billingclient.api.BillingFlowParams.SubscriptionUpdateParams.ReplacementMode as LegacyMode
import com.android.billingclient.api.ProductDetails.RecurrenceMode
import com.android.billingclient.api.Purchase.PurchaseState
import com.videomk.app.core.BillingGateway
import com.videomk.app.core.LaunchOutcome
import com.videomk.app.core.OwnedPurchase
import com.videomk.app.core.PayApi
import com.videomk.app.core.PayInterval
import com.videomk.app.core.PayPlan
import com.videomk.app.core.PendingTokens
import com.videomk.app.core.PlayBillingGateway
import com.videomk.app.core.PlayClientFactory
import com.videomk.app.core.PlayClientPort
import com.videomk.app.core.PlayLaunch
import com.videomk.app.core.PlayMapping
import com.videomk.app.core.PlayOffer
import com.videomk.app.core.PlayOutcome
import com.videomk.app.core.PlayPhase
import com.videomk.app.core.PlayProductInfo
import com.videomk.app.core.PlayPurchaseInfo
import com.videomk.app.core.PlayQuery
import com.videomk.app.core.PlayUpdate
import com.videomk.app.core.PlansController
import com.videomk.app.core.PrepareOutcome
import com.videomk.app.core.PurchaseEvent
import com.videomk.app.core.PurchaseFlow
import com.videomk.app.core.PurchaseRequest
import com.videomk.app.core.ReplaceMode
import com.videomk.app.core.StoreProduct
import com.videomk.app.core.VerifyOutcome
import com.videomk.app.core.retryOnce
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** The real Play gateway (R280, slice 2 section 7) on the JVM: the pure mapping of Play's data, then the gateway against a fake Play client, then the quiet check at start and resume. */
@OptIn(ExperimentalCoroutinesApi::class)
class PlayBillingGatewayTest {
    // ---- Play data as the adapter copies it

    private fun phase(price: String = "$14.99", micros: Long = 14_990_000, cur: String = "USD", period: String = "P1M", mode: Int = RecurrenceMode.INFINITE_RECURRING) = PlayPhase(price, micros, cur, period, mode)
    private fun offer(plan: String, id: String? = null, token: String = "tok_$plan${id.orEmpty()}", vararg phases: PlayPhase) = PlayOffer(plan, id, token, phases.toList().ifEmpty { listOf(phase(period = if (plan == "yearly") "P1Y" else "P1M")) })
    private fun product(id: String, vararg offers: PlayOffer) = PlayProductInfo(id, offers.toList())
    private val catalogue = listOf(
        product("videomk_pro", offer("monthly", phases = arrayOf(phase("$14.99", 14_990_000))), offer("yearly", phases = arrayOf(phase("$149.99", 149_990_000, period = "P1Y")))),
        product("videomk_max", offer("monthly", phases = arrayOf(phase("$100.00", 100_000_000))), offer("yearly", phases = arrayOf(phase("$1000.00", 1000_000_000, period = "P1Y")))),
    )

    private fun bought(token: String = "tkn-1", product: String = "videomk_pro", state: Int = PurchaseState.PURCHASED, suspended: Boolean = false) = PlayPurchaseInfo(token, listOf(product), state, suspended)

    // ---- products

    @Test fun `four base plans become four store products with Plays own price, currency and offer token`() {
        val p = PlayMapping.products(catalogue)
        assertEquals(listOf(PayPlan.Pro to PayInterval.Monthly, PayPlan.Pro to PayInterval.Yearly, PayPlan.Max to PayInterval.Monthly, PayPlan.Max to PayInterval.Yearly), p.map { it.plan to it.interval })
        assertEquals(StoreProduct(PayPlan.Pro, PayInterval.Yearly, "$149.99", 149_990_000, "USD", "tok_yearly"), p[1])
        assertEquals("$1000.00", p[3].formattedPrice)
    }

    @Test fun `the currency and the formatted price are Plays, not ours`() {
        val eur = listOf(product("videomk_pro", offer("monthly", phases = arrayOf(phase("14,99 EUR", 14_990_000, "EUR")))))
        val p = PlayMapping.products(eur).single()
        assertEquals("14,99 EUR", p.formattedPrice); assertEquals("EUR", p.currency)
    }

    @Test fun `an offer with a free trial is never sold, the base offer of the same base plan is`() {
        val trial = offer("monthly", "freetrial", "tok_trial", phase("$0.00", 0, period = "P1W", mode = RecurrenceMode.FINITE_RECURRING), phase())
        val base = offer("monthly", null, "tok_base")
        val p = PlayMapping.products(listOf(product("videomk_pro", trial, base))).single()
        assertEquals("tok_base", p.offerToken)
        assertTrue("with only a trial offer nothing is sold", PlayMapping.products(listOf(product("videomk_pro", trial))).isEmpty())
    }

    @Test fun `a base offer that lists a trial phase first uses its recurring phase`() {
        val withTrialPhase = offer("monthly", null, "tok_base", phase("$0.00", 0, period = "P1W", mode = RecurrenceMode.FINITE_RECURRING), phase("$14.99", 14_990_000))
        val p = PlayMapping.products(listOf(product("videomk_pro", withTrialPhase))).single()
        assertEquals("$14.99", p.formattedPrice); assertEquals(14_990_000L, p.priceMicros)
    }

    @Test fun `an offer with an intro price phase then the full price shows the full price`() {
        val intro = offer("yearly", null, "tok_y", phase("$1.99", 1_990_000, period = "P1M", mode = RecurrenceMode.FINITE_RECURRING), phase("$149.99", 149_990_000, period = "P1Y"))
        assertEquals("$149.99", PlayMapping.products(listOf(product("videomk_max", intro))).single().formattedPrice)
    }

    @Test fun `several base plans, only monthly and yearly are taken and a missing one is simply absent`() {
        val weekly = offer("weekly", phases = arrayOf(phase(period = "P1W")))
        val infos = listOf(product("videomk_pro", weekly, offer("monthly", phases = arrayOf(phase()))))   // no yearly for Pro, and a weekly nobody asked for
        assertEquals(listOf(PayPlan.Pro to PayInterval.Monthly), PlayMapping.products(infos).map { it.plan to it.interval })
    }

    @Test fun `zero products, no offers and unknown products give nothing`() {
        assertTrue(PlayMapping.products(emptyList()).isEmpty())
        assertTrue(PlayMapping.products(listOf(product("videomk_pro"))).isEmpty())
        assertTrue(PlayMapping.products(listOf(product("some_other_sub", offer("monthly")))).isEmpty())
        assertTrue("a one-time product id is not a plan", PlayMapping.products(listOf(product("videomk_pro_pack", offer("monthly")))).isEmpty())
    }

    @Test fun `a price that cannot be read is not shown`() {
        fun one(vararg ph: PlayPhase) = PlayMapping.products(listOf(product("videomk_pro", offer("monthly", null, "t", *ph))))
        assertTrue("zero micros", one(phase(micros = 0)).isEmpty())
        assertTrue("blank price", one(phase(price = " ")).isEmpty())
        assertTrue("blank currency", one(phase(cur = "")).isEmpty())
        assertTrue("only a finite phase", one(phase(mode = RecurrenceMode.FINITE_RECURRING)).isEmpty())
        assertTrue("a non-recurring phase", one(phase(mode = RecurrenceMode.NON_RECURRING)).isEmpty())
        assertTrue("monthly plan priced for a year", one(phase(period = "P1Y")).isEmpty())
        assertTrue("blank offer token", PlayMapping.products(listOf(product("videomk_pro", offer("monthly", null, " ", phase())))).isEmpty())
    }

    @Test fun `the same product twice keeps the first`() {
        val a = product("videomk_pro", offer("monthly", null, "first", phase("$14.99", 14_990_000)))
        val b = product("videomk_pro", offer("monthly", null, "second", phase("$9.99", 9_990_000)))
        assertEquals("first", PlayMapping.products(listOf(a, b)).single().offerToken)
    }

    // ---- response codes

    @Test fun `every response code of 9_1_0 means something`() {
        val expected = mapOf(
            Code.OK to PlayOutcome.Ok, Code.USER_CANCELED to PlayOutcome.UserCancelled, Code.ITEM_ALREADY_OWNED to PlayOutcome.AlreadyOwned,
            Code.BILLING_UNAVAILABLE to PlayOutcome.BillingUnavailable, Code.FEATURE_NOT_SUPPORTED to PlayOutcome.FeatureNotSupported,
            Code.SERVICE_DISCONNECTED to PlayOutcome.ServiceDown, Code.SERVICE_UNAVAILABLE to PlayOutcome.ServiceDown, Code.SERVICE_TIMEOUT to PlayOutcome.ServiceDown,
            Code.NETWORK_ERROR to PlayOutcome.NetworkError, Code.ITEM_UNAVAILABLE to PlayOutcome.ItemUnavailable, Code.ITEM_NOT_OWNED to PlayOutcome.ItemNotOwned,
            Code.DEVELOPER_ERROR to PlayOutcome.DeveloperError, Code.ERROR to PlayOutcome.Error,
        )
        expected.forEach { (code, outcome) -> assertEquals("code $code", outcome, PlayMapping.classify(code)) }
        assertEquals(13, expected.size)
        assertEquals(PlayOutcome.Unknown, PlayMapping.classify(99)); assertEquals(PlayOutcome.Unknown, PlayMapping.classify(-99)); assertEquals(PlayOutcome.Unknown, PlayMapping.classify(9))
    }

    @Test fun `only passing failures are retried`() {
        assertEquals(setOf(PlayOutcome.ServiceDown, PlayOutcome.NetworkError), PlayOutcome.entries.filter { it.retryable }.toSet())
    }

    @Test fun `purchases updated with paid, pending, mixed, empty and unknown`() {
        assertEquals(listOf(PurchaseEvent.Purchased(listOf(OwnedPurchase("tkn-1", "videomk_pro")))), PlayMapping.purchaseEvents(Code.OK, listOf(bought())))
        assertEquals(listOf(PurchaseEvent.Pending(listOf(OwnedPurchase("tkn-2", "videomk_max", true)))), PlayMapping.purchaseEvents(Code.OK, listOf(bought("tkn-2", "videomk_max", PurchaseState.PENDING))))
        val mixed = PlayMapping.purchaseEvents(Code.OK, listOf(bought("a"), bought("b", state = PurchaseState.PENDING)))
        assertEquals(2, mixed.size); assertTrue(mixed[0] is PurchaseEvent.Purchased && mixed[1] is PurchaseEvent.Pending)
        assertTrue("OK with nothing says nothing", PlayMapping.purchaseEvents(Code.OK, null).isEmpty() && PlayMapping.purchaseEvents(Code.OK, emptyList()).isEmpty())
        assertTrue("an unspecified state says nothing", PlayMapping.purchaseEvents(Code.OK, listOf(bought(state = PurchaseState.UNSPECIFIED_STATE))).isEmpty())
        assertTrue("a suspended purchase grants nothing", PlayMapping.purchaseEvents(Code.OK, listOf(bought(suspended = true))).isEmpty())
        assertTrue("a blank token is dropped", PlayMapping.purchaseEvents(Code.OK, listOf(bought(token = ""))).isEmpty())
    }

    @Test fun `errors of the sheet map to the state machines outcomes`() {
        assertEquals(listOf(PurchaseEvent.Cancelled), PlayMapping.purchaseEvents(Code.USER_CANCELED, null))
        assertEquals(listOf(PurchaseEvent.AlreadyOwned), PlayMapping.purchaseEvents(Code.ITEM_ALREADY_OWNED, null))
        for (c in listOf(Code.SERVICE_UNAVAILABLE, Code.SERVICE_DISCONNECTED, Code.SERVICE_TIMEOUT, Code.BILLING_UNAVAILABLE, Code.NETWORK_ERROR, Code.DEVELOPER_ERROR, Code.ERROR, Code.ITEM_UNAVAILABLE, Code.ITEM_NOT_OWNED, Code.FEATURE_NOT_SUPPORTED, 77))
            assertTrue("code $c", PlayMapping.purchaseEvents(c, listOf(bought())).single() is PurchaseEvent.Failed)   // even with purchases attached: an error code grants nothing
        assertEquals(PurchaseEvent.Failed("unknown_code"), PlayMapping.purchaseEvents(77, null).single())
        assertEquals(PurchaseEvent.Failed("developer_error"), PlayMapping.purchaseEvents(Code.DEVELOPER_ERROR, null).single())
    }

    @Test fun `owned purchases keep the pending flag and pick our product`() {
        val o = PlayMapping.owned(listOf(PlayPurchaseInfo("t1", listOf("other", "videomk_max"), PurchaseState.PURCHASED), bought("t2", state = PurchaseState.PENDING), bought("t3", suspended = true)))
        assertEquals(listOf(OwnedPurchase("t1", "videomk_max", false), OwnedPurchase("t2", "videomk_pro", true)), o)
    }

    @Test fun `launch outcomes`() {
        assertEquals(LaunchOutcome.Started, PlayMapping.launchOutcome(Code.OK)); assertEquals(LaunchOutcome.AlreadyOwned, PlayMapping.launchOutcome(Code.ITEM_ALREADY_OWNED))
        assertEquals(LaunchOutcome.Retry, PlayMapping.launchOutcome(Code.SERVICE_DISCONNECTED)); assertEquals(LaunchOutcome.Retry, PlayMapping.launchOutcome(Code.NETWORK_ERROR))
        for (c in listOf(Code.DEVELOPER_ERROR, Code.BILLING_UNAVAILABLE, Code.ITEM_UNAVAILABLE, Code.USER_CANCELED, Code.ERROR, 55)) assertEquals("code $c", LaunchOutcome.Failed, PlayMapping.launchOutcome(c))
    }

    // ---- replacement modes

    @Test fun `plan changes use the new set of replacement modes, not the older one with other numbers`() {
        assertEquals(NewMode.CHARGE_PRORATED_PRICE, PlayMapping.replacementMode(ReplaceMode.UpgradeNow))
        assertEquals(NewMode.DEFERRED, PlayMapping.replacementMode(ReplaceMode.AtRenewal))
        assertEquals(2, PlayMapping.replacementMode(ReplaceMode.UpgradeNow)); assertEquals(5, PlayMapping.replacementMode(ReplaceMode.AtRenewal))
        // the trap in 9.1.0: the same name, another number (DEFERRED is 6 in SubscriptionUpdateParams, 5 in SubscriptionProductReplacementParams)
        assertNotEquals(LegacyMode.DEFERRED, NewMode.DEFERRED)
        assertNotEquals(LegacyMode.DEFERRED, PlayMapping.replacementMode(ReplaceMode.AtRenewal))
    }

    @Test fun `manage link names the product and the package`() {
        assertEquals("https://play.google.com/store/account/subscriptions?sku=videomk_pro&package=com.videomk.app", PlayMapping.manageUri("com.videomk.app", "videomk_pro"))
        assertEquals("https://play.google.com/store/account/subscriptions", PlayMapping.manageUri("com.videomk.app", null))
    }

    @Test fun `retryOnce runs a failing call twice at most and a good call once`() = runBlocking {
        var calls = 0
        assertEquals(2, retryOnce(0, { true }) { calls++; calls }); assertEquals(2, calls)
        calls = 0
        assertEquals(1, retryOnce(0, { false }) { calls++; calls }); assertEquals(1, calls)
    }

    // ---- the gateway against a fake Play client

    private class FakePort(val connectCodes: ArrayDeque<Int> = ArrayDeque(listOf(Code.OK))) : PlayClientPort {
        var ready = false
        var ended = 0
        var connects = 0
        val productAnswers = ArrayDeque<PlayQuery<List<PlayProductInfo>>>()
        val purchaseAnswers = ArrayDeque<PlayQuery<List<PlayPurchaseInfo>>>()
        val launchAnswers = ArrayDeque<PlayLaunch>()
        class Launched(val productId: String, val offerToken: String, val account: String, val replaceProduct: String?, val mode: Int?, val oldToken: String? = null)
        val launches = mutableListOf<Launched>()
        var productQueries = 0
        override suspend fun connect(): Int { connects++; val c = if (connectCodes.size > 1) connectCodes.removeFirst() else connectCodes.first(); ready = c == Code.OK; return c }   // the last answer repeats
        override fun isReady() = ready
        override suspend fun queryProducts(productIds: List<String>): PlayQuery<List<PlayProductInfo>> { productQueries++; assertEquals(listOf("videomk_pro", "videomk_max"), productIds); return productAnswers.removeFirstOrNull() ?: PlayQuery(Code.OK, emptyList()) }
        override suspend fun queryPurchases(): PlayQuery<List<PlayPurchaseInfo>> = purchaseAnswers.removeFirstOrNull() ?: PlayQuery(Code.OK, emptyList())
        override suspend fun launch(productId: String, offerToken: String, obfuscatedAccountId: String, replaceProductId: String?, replacementMode: Int?, oldPurchaseToken: String?): PlayLaunch {
            launches += Launched(productId, offerToken, obfuscatedAccountId, replaceProductId, replacementMode, oldPurchaseToken); return launchAnswers.removeFirstOrNull() ?: PlayLaunch(Code.OK)
        }
        override fun end() { ended++; ready = false }
    }

    private class Rig(val port: FakePort = FakePort()) {
        val ports = mutableListOf<FakePort>()
        var listener: ((PlayUpdate) -> Unit)? = null
        val log = mutableListOf<String>()
        var now = 1_000_000L
        val gateway = PlayBillingGateway(PlayClientFactory { l -> listener = l; port.also { ports += it } }, "com.videomk.app", { log += it }, retryDelayMs = 0, clock = { now })
    }

    private val proMonthly = StoreProduct(PayPlan.Pro, PayInterval.Monthly, "$14.99", 14_990_000, "USD", "tok_monthly")
    private val maxYearly = StoreProduct(PayPlan.Max, PayInterval.Yearly, "$1000.00", 1000_000_000, "USD", "tok_yearly")

    @Test fun `connect opens one client, reuses it while ready and reconnects when it is not`() = runBlocking {
        val r = Rig()
        assertTrue(r.gateway.connect()); assertTrue(r.gateway.connect())
        assertEquals(1, r.port.connects)
        r.port.ready = false   // the service went away
        assertTrue(r.gateway.connect()); assertEquals(2, r.port.connects)
    }

    @Test fun `billing unavailable is final, not retried, and the client is ended`() = runBlocking {
        val r = Rig(FakePort(ArrayDeque(listOf(Code.BILLING_UNAVAILABLE))))
        assertFalse(r.gateway.connect())
        assertEquals(1, r.port.connects); assertEquals(1, r.port.ended)
        assertNull(r.gateway.products()); assertNull(r.gateway.owned())   // each tries once to connect again and says nothing made up
    }

    @Test fun `a busy service is tried once more, then given up`() = runBlocking {
        val once = Rig(FakePort(ArrayDeque(listOf(Code.SERVICE_UNAVAILABLE, Code.OK))))
        assertTrue(once.gateway.connect()); assertEquals(2, once.port.connects)
        val never = Rig(FakePort(ArrayDeque(listOf(Code.SERVICE_UNAVAILABLE))))
        assertFalse(never.gateway.connect()); assertEquals("one retry, not a loop", 2, never.port.connects)
    }

    @Test fun `a developer error is logged by name and number only`() = runBlocking {
        val r = Rig(FakePort(ArrayDeque(listOf(Code.DEVELOPER_ERROR))))
        assertFalse(r.gateway.connect()); assertEquals(1, r.port.connects)
        assertEquals(listOf("billing connect: developer_error (5)"), r.log)
    }

    @Test fun `products come from Play, null on any error`() = runBlocking {
        val r = Rig(); r.port.productAnswers += PlayQuery(Code.OK, catalogue)
        assertEquals(4, r.gateway.products()!!.size)
        r.port.productAnswers += PlayQuery(Code.ERROR, null)
        assertNull(r.gateway.products()); assertEquals(1, r.log.size)
        r.port.productAnswers += PlayQuery(Code.OK, emptyList())
        assertEquals(emptyList<StoreProduct>(), r.gateway.products())   // zero products: the screen says prices failed, it never invents one
    }

    @Test fun `a product query that hit a disconnected service is tried once more`() = runBlocking {
        val r = Rig(); r.port.productAnswers += PlayQuery(Code.SERVICE_DISCONNECTED, null); r.port.productAnswers += PlayQuery(Code.OK, catalogue)
        assertEquals(4, r.gateway.products()!!.size); assertEquals(2, r.port.productQueries)
        val r2 = Rig(); r2.port.productAnswers += PlayQuery(Code.NETWORK_ERROR, null); r2.port.productAnswers += PlayQuery(Code.NETWORK_ERROR, null); r2.port.productAnswers += PlayQuery(Code.OK, catalogue)
        assertNull(r2.gateway.products()); assertEquals("bounded: two tries", 2, r2.port.productQueries)
    }

    @Test fun `owned maps Plays purchases and says null when it cannot ask`() = runBlocking {
        val r = Rig(); r.port.purchaseAnswers += PlayQuery(Code.OK, listOf(bought("t1"), bought("t2", "videomk_max", PurchaseState.PENDING)))
        assertEquals(listOf(OwnedPurchase("t1", "videomk_pro"), OwnedPurchase("t2", "videomk_max", true)), r.gateway.owned())
        r.port.purchaseAnswers += PlayQuery(Code.BILLING_UNAVAILABLE, null)
        assertNull(r.gateway.owned())
    }

    @Test fun `launch sends the product, offer token and account id, and a plan change adds the product replaced and the mode`() = runBlocking {
        val r = Rig()
        assertTrue(r.gateway.launch(PurchaseRequest(proMonthly, "acct-hash")))
        r.port.launches.single().let { assertEquals("videomk_pro", it.productId); assertEquals("tok_monthly", it.offerToken); assertEquals("acct-hash", it.account); assertNull(it.replaceProduct); assertNull(it.mode) }
        assertTrue(r.gateway.launch(PurchaseRequest(maxYearly, "acct-hash", "old-token", ReplaceMode.UpgradeNow, "videomk_pro")))
        r.port.launches.last().let { assertEquals("videomk_max", it.productId); assertEquals("videomk_pro", it.replaceProduct); assertEquals(NewMode.CHARGE_PRORATED_PRICE, it.mode) }
        assertTrue(r.gateway.launch(PurchaseRequest(proMonthly, "acct-hash", "old-token", ReplaceMode.AtRenewal, "videomk_max")))
        assertEquals(NewMode.DEFERRED, r.port.launches.last().mode)
    }

    @Test fun `a plan change sends the token of the plan being replaced, a first purchase sends none (R546)`() = runBlocking {
        val r = Rig()
        assertTrue(r.gateway.launch(PurchaseRequest(proMonthly, "acct")))
        assertNull(r.port.launches.last().oldToken)
        assertTrue(r.gateway.launch(PurchaseRequest(maxYearly, "acct", "old-token", ReplaceMode.UpgradeNow, "videomk_pro")))
        assertEquals("old-token", r.port.launches.last().oldToken)
        // a downgrade and a Pro to Max at the same period: same shape, the mode differs
        assertTrue(r.gateway.launch(PurchaseRequest(proMonthly, "acct", "old-max", ReplaceMode.AtRenewal, "videomk_max")))
        assertEquals("old-max", r.port.launches.last().oldToken)
    }

    @Test fun `a failed launch logs the code and Play's debug message without any token (R546)`() = runBlocking {
        val r = Rig(); r.port.launchAnswers += PlayLaunch(Code.ERROR, "Server error for purchase token abcdefghijklmnopqrstuvwxyz0123456789.AO-J1Ox")
        assertFalse(r.gateway.launch(PurchaseRequest(maxYearly, "acct", "old-token", ReplaceMode.UpgradeNow, "videomk_pro")))
        val line = r.log.single()
        assertTrue(line, line.startsWith("billing launch: error (6)") && line.contains("Server error for purchase token [x]") && !line.contains("abcdefghij"))
        r.listener!!(PlayUpdate(Code.DEVELOPER_ERROR, null, "bad  params\nsecond line"))
        assertTrue(r.log.last(), r.log.last().contains("developer_error (5)") && r.log.last().contains("bad params second line"))
        assertEquals("", PlayMapping.safeDebug("")); assertEquals(200, PlayMapping.safeDebug("x ".repeat(300)).length)
    }

    @Test fun `a plan change that does not say which plan it replaces is not sent to Play`() = runBlocking {
        val r = Rig()
        assertFalse(r.gateway.launch(PurchaseRequest(maxYearly, "acct", "old-token", ReplaceMode.UpgradeNow, null)))
        assertTrue(r.port.launches.isEmpty())
    }

    @Test fun `launch failures, retry and already owned`() = runBlocking {
        val r = Rig(); r.port.launchAnswers += PlayLaunch(Code.DEVELOPER_ERROR)
        assertFalse(r.gateway.launch(PurchaseRequest(proMonthly, "a"))); assertEquals(1, r.port.launches.size)
        r.port.launchAnswers += PlayLaunch(Code.SERVICE_DISCONNECTED); r.port.launchAnswers += PlayLaunch(Code.OK)
        assertTrue(r.gateway.launch(PurchaseRequest(proMonthly, "a"))); assertEquals("one retry", 3, r.port.launches.size)
        val owned = Rig(); owned.port.launchAnswers += PlayLaunch(Code.ITEM_ALREADY_OWNED)
        val seen = mutableListOf<PurchaseEvent>()
        val job = launchCollect(owned.gateway, seen)
        assertTrue("already owned is not a failure: the state machine restores", owned.gateway.launch(PurchaseRequest(proMonthly, "a")))
        job.cancel(); assertEquals(listOf<PurchaseEvent>(PurchaseEvent.AlreadyOwned), seen)
    }

    private fun launchCollect(g: BillingGateway, into: MutableList<PurchaseEvent>) = kotlinx.coroutines.CoroutineScope(UnconfinedTestDispatcher()).launch { g.events.toList(into) }

    @Test fun `the listener feeds the state machine for every kind of answer`() = runTest {
        val r = Rig(); r.gateway.connect()
        val seen = mutableListOf<PurchaseEvent>()
        val job = launch(UnconfinedTestDispatcher(testScheduler)) { r.gateway.events.toList(seen) }
        r.listener!!(PlayUpdate(Code.OK, listOf(bought("t1"))))
        r.listener!!(PlayUpdate(Code.OK, listOf(bought("t2", state = PurchaseState.PENDING))))
        r.listener!!(PlayUpdate(Code.USER_CANCELED, null))
        r.listener!!(PlayUpdate(Code.ITEM_ALREADY_OWNED, null))
        r.listener!!(PlayUpdate(Code.SERVICE_UNAVAILABLE, null))
        r.listener!!(PlayUpdate(Code.OK, null))
        job.cancel()
        assertEquals(listOf(PurchaseEvent.Purchased(listOf(OwnedPurchase("t1", "videomk_pro"))), PurchaseEvent.Pending(listOf(OwnedPurchase("t2", "videomk_pro", true))), PurchaseEvent.Cancelled, PurchaseEvent.AlreadyOwned, PurchaseEvent.Failed("service_unavailable")), seen)
    }

    @Test fun `tokens and account ids never reach the log`() = runBlocking {
        val r = Rig(); r.port.launchAnswers += PlayLaunch(Code.DEVELOPER_ERROR); r.port.purchaseAnswers += PlayQuery(Code.ERROR, null); r.port.productAnswers += PlayQuery(Code.ERROR, null)
        r.gateway.connect()
        r.gateway.products(); r.gateway.owned(); r.gateway.launch(PurchaseRequest(proMonthly, "ACCOUNT-SECRET", "TOKEN-SECRET", ReplaceMode.UpgradeNow, "videomk_max"))
        r.listener!!(PlayUpdate(Code.DEVELOPER_ERROR, listOf(bought("TOKEN-SECRET"))))
        assertTrue(r.log.isNotEmpty())
        assertTrue(r.log.joinToString("\n"), r.log.none { it.contains("SECRET") || it.contains("tok_") })
    }

    @Test fun `the connection ends when idle, not while a sheet may still answer, and opens again after`() = runBlocking {
        val r = Rig(); r.gateway.connect()
        assertTrue(r.gateway.releaseIfIdle()); assertEquals(1, r.port.ended)
        r.gateway.connect(); assertEquals("a new connection", 2, r.port.connects)
        r.gateway.launch(PurchaseRequest(proMonthly, "a"))
        assertFalse("the Play sheet is open", r.gateway.releaseIfIdle()); assertEquals(1, r.port.ended)
        r.listener!!(PlayUpdate(Code.USER_CANCELED, null))   // the sheet answered
        assertTrue(r.gateway.releaseIfIdle())
        r.gateway.connect(); r.gateway.launch(PurchaseRequest(proMonthly, "a")); r.now += 31 * 60_000L
        assertTrue("a sheet that never answered stops counting after 30 minutes", r.gateway.releaseIfIdle())
    }

    @Test fun `nothing connects until something asks`() {
        val r = Rig()
        assertEquals(0, r.port.connects); assertTrue(r.ports.isEmpty())   // building the gateway made no client
        assertTrue(r.gateway.releaseIfIdle()); assertEquals(0, r.port.ended)
    }

    @Test fun `the app never acknowledges or consumes a purchase`() {
        val banned = listOf("acknowledgePurchase", "AcknowledgePurchaseParams", "consumePurchase", "consumeAsync", "ConsumeParams")
        val hits = File("src/main/kotlin").walkTopDown().filter { it.isFile && it.extension == "kt" }.flatMap { f -> banned.filter { f.readText().contains(it) }.map { f.name + ":" + it } }.toList()
        assertEquals(emptyList<String>(), hits)
        for (c in listOf(PlayClientPort::class.java, BillingGateway::class.java)) assertTrue(c.methods.none { it.name.contains("ack", true) || it.name.contains("consume", true) })
    }

    @Test fun `the library is used by the gateway files only, and the manifest adds only its permission and queries`() {
        val users = File("src/main/kotlin").walkTopDown().filter { it.isFile && it.extension == "kt" && it.readText().contains("com.android.billingclient") }.map { it.name }.toSortedSet()
        assertEquals(sortedSetOf("PlayBillingAndroid.kt", "PlayBillingGateway.kt", "PlayBillingMapping.kt"), users)
        assertFalse("the app's own manifest does not declare billing; the library merges its permission", File("src/main/AndroidManifest.xml").readText().contains("BILLING"))
    }

    // ---- the quiet check at start and resume (state machine)

    private class Play(var connects: Boolean = true, var held: MutableList<OwnedPurchase>? = mutableListOf(), var prices: List<StoreProduct>? = null) : BillingGateway {
        override val events = MutableSharedFlow<PurchaseEvent>(extraBufferCapacity = 8)
        val launched = mutableListOf<PurchaseRequest>(); var connectCalls = 0; var ownedCalls = 0
        override suspend fun connect(): Boolean { connectCalls++; return connects }
        override suspend fun products(): List<StoreProduct>? = prices
        override suspend fun launch(request: PurchaseRequest): Boolean { launched += request; return true }
        override suspend fun owned(): List<OwnedPurchase>? { ownedCalls++; return held }
        override fun manageUri(productId: String?) = ""
    }
    private class Server(val answers: ArrayDeque<VerifyOutcome> = ArrayDeque(), val current: Pair<PayPlan, PayInterval>? = null) : PayApi {
        val verified = mutableListOf<String>()
        override suspend fun prepare(): PrepareOutcome = PrepareOutcome.Ready("obf", current)
        override suspend fun verify(token: String): VerifyOutcome { verified += token; return answers.removeFirstOrNull() ?: VerifyOutcome.Ok("verified", "pro") }
    }
    private class Kept(initial: Set<String> = emptySet()) : PendingTokens {
        private val set = initial.toMutableSet()
        override fun all() = set.toSet(); override fun add(token: String) { set += token }; override fun remove(token: String) { set -= token }
    }

    @Test fun `quiet check finds a purchase made elsewhere, verifies it once, refreshes the plan and shows no message`() = runBlocking {
        val play = Play(held = mutableListOf(OwnedPurchase("t1", "videomk_pro"))); val server = Server(); val kept = Kept(); var changed = 0
        val c = PlansController(play, server, kept) { changed++ }
        c.syncQuiet(now = 0)
        assertEquals(listOf("t1"), server.verified); assertEquals(1, changed); assertEquals(PurchaseFlow.Idle, c.state.value.flow); assertTrue(kept.all().isEmpty())
        c.syncQuiet(now = 10_000); assertEquals("too soon", 1, play.ownedCalls)
        c.syncQuiet(now = 60_000); assertEquals("asked again at the next resume", 2, play.ownedCalls); assertEquals("but a token the server accepted is not sent again", listOf("t1"), server.verified)
    }

    @Test fun `quiet check on a plan the server already knows changes nothing`() = runBlocking {
        val play = Play(held = mutableListOf(OwnedPurchase("t1", "videomk_pro"))); val server = Server(ArrayDeque(listOf(VerifyOutcome.Ok("already_granted", "pro")))); var changed = 0
        PlansController(play, server, Kept()) { changed++ }.syncQuiet(now = 0)
        assertEquals(0, changed)
    }

    @Test fun `quiet check says nothing about a refusal and does not ask again in the same process`() = runBlocking {
        val play = Play(held = mutableListOf(OwnedPurchase("t1", "videomk_pro"))); val server = Server(ArrayDeque(listOf(VerifyOutcome.Refused("belongs_to_another_account")))); val kept = Kept()
        val c = PlansController(play, server, kept) {}
        c.syncQuiet(now = 0); c.syncQuiet(now = 100_000)
        assertEquals(listOf("t1"), server.verified); assertEquals(PurchaseFlow.Idle, c.state.value.flow); assertTrue("it cannot become valid: dropped", kept.all().isEmpty())
    }

    @Test fun `quiet check sends a kept token even when Play cannot be reached`() = runBlocking {
        val play = Play(connects = false); val server = Server(); val kept = Kept(setOf("kept-1"))
        PlansController(play, server, kept) {}.syncQuiet(now = 0)
        assertEquals(listOf("kept-1"), server.verified); assertTrue(kept.all().isEmpty()); assertEquals(0, play.ownedCalls)
    }

    @Test fun `quiet check with no network keeps the token and shows nothing`() = runBlocking {
        val play = Play(held = mutableListOf(OwnedPurchase("t1", "videomk_pro"))); val server = Server(ArrayDeque(listOf(VerifyOutcome.Retry))); val kept = Kept()
        val c = PlansController(play, server, kept) {}
        c.syncQuiet(now = 0)
        assertEquals(setOf("t1"), kept.all()); assertEquals(PurchaseFlow.Idle, c.state.value.flow)
    }

    @Test fun `quiet check shows waiting for approval when a payment is pending, and calls nothing`() = runBlocking {
        val play = Play(held = mutableListOf(OwnedPurchase("t1", "videomk_pro", pending = true))); val server = Server()
        val c = PlansController(play, server, Kept()) {}
        c.syncQuiet(now = 0)
        assertEquals(PurchaseFlow.Pending, c.state.value.flow); assertTrue(server.verified.isEmpty())
    }

    @Test fun `quiet check with nothing held and Play unable to answer is silent`() = runBlocking {
        val none = Play(held = mutableListOf()); val s1 = Server(); PlansController(none, s1, Kept()) {}.syncQuiet(now = 0); assertTrue(s1.verified.isEmpty())
        val cannot = Play(held = null); val s2 = Server(); PlansController(cannot, s2, Kept()) {}.syncQuiet(now = 0); assertTrue(s2.verified.isEmpty())
    }

    @Test fun `a plan change tells the gateway which plan is being replaced and the mode`() = runBlocking {
        val prices = PlayMapping.products(catalogue)
        val play = Play(held = mutableListOf(OwnedPurchase("old-token", "videomk_pro")), prices = prices); val server = Server(current = PayPlan.Pro to PayInterval.Monthly)
        val c = PlansController(play, server, Kept()) {}
        c.load(); c.selectPlan(PayPlan.Max); c.selectInterval(PayInterval.Yearly); c.buy()
        play.launched.single().let { assertEquals("videomk_pro", it.replaceProductId); assertEquals("old-token", it.replaceToken); assertEquals(ReplaceMode.UpgradeNow, it.mode); assertEquals("obf", it.obfuscatedAccountId) }
        c.selectPlan(PayPlan.Pro); c.selectInterval(PayInterval.Monthly)
        val down = Play(held = mutableListOf(OwnedPurchase("max-token", "videomk_max")), prices = prices)
        val c2 = PlansController(down, Server(current = PayPlan.Max to PayInterval.Monthly), Kept()) {}
        c2.load(); c2.selectPlan(PayPlan.Pro); c2.buy()
        down.launched.single().let { assertEquals("videomk_max", it.replaceProductId); assertEquals(ReplaceMode.AtRenewal, it.mode) }
    }

    @Test fun `a first purchase carries no replacement`() = runBlocking {
        val play = Play(prices = PlayMapping.products(catalogue)); val c = PlansController(play, Server(), Kept()) {}
        c.load(); c.buy()
        play.launched.single().let { assertNull(it.replaceProductId); assertNull(it.mode); assertNull(it.replaceToken) }
    }
}
