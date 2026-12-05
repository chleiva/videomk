package com.videomk.app

import com.videomk.app.core.ApiClient
import com.videomk.app.core.ApiPayApi
import com.videomk.app.core.BillingGateway
import com.videomk.app.core.Capabilities
import com.videomk.app.core.OwnedPurchase
import com.videomk.app.core.PayApi
import com.videomk.app.core.PayInterval
import com.videomk.app.core.PayPlan
import com.videomk.app.core.PendingTokens
import com.videomk.app.core.PlansController
import com.videomk.app.core.PlansEntry
import com.videomk.app.core.PlansPhase
import com.videomk.app.core.PrepareOutcome
import com.videomk.app.core.PurchaseEvent
import com.videomk.app.core.PurchaseFlow
import com.videomk.app.core.PurchaseRequest
import com.videomk.app.core.PurchasesInfo
import com.videomk.app.core.ReplaceMode
import com.videomk.app.core.StoreProduct
import com.videomk.app.core.Txt
import com.videomk.app.core.UnavailableBillingGateway
import com.videomk.app.core.VerifyOutcome
import com.videomk.app.core.WalletInfo
import com.videomk.app.core.parseObject
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.runBlocking
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import okhttp3.HttpUrl.Companion.toHttpUrl
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.File
import java.util.Locale

/** Google Play billing in the app (R280): the purchase story on the JVM with a fake Play and a fake server. */
class PlayBillingTest {
    private val products = listOf(
        StoreProduct(PayPlan.Pro, PayInterval.Monthly, "$14.99", 14_990_000, "USD", "off_pm"), StoreProduct(PayPlan.Pro, PayInterval.Yearly, "$149.99", 149_990_000, "USD", "off_py"),
        StoreProduct(PayPlan.Max, PayInterval.Monthly, "$100.00", 100_000_000, "USD", "off_mm"), StoreProduct(PayPlan.Max, PayInterval.Yearly, "$1000.00", 1000_000_000, "USD", "off_my"),
    )

    private class FakePlay(var connects: Boolean = true, var prices: List<StoreProduct>? = null, var held: MutableList<OwnedPurchase>? = mutableListOf(), var opens: Boolean = true) : BillingGateway {
        override val events = MutableSharedFlow<PurchaseEvent>(extraBufferCapacity = 8)
        val launched = mutableListOf<PurchaseRequest>()
        override suspend fun connect() = connects
        override suspend fun products() = prices
        override suspend fun launch(request: PurchaseRequest): Boolean { launched += request; return opens }
        override suspend fun owned() = held
        override fun manageUri(productId: String?) = "https://play.google.com/store/account/subscriptions?sku=$productId&package=com.videomk.app"
    }

    private class FakeServer(var prepare: PrepareOutcome = PrepareOutcome.Ready("obf-1", null)) : PayApi {
        val verified = mutableListOf<String>()
        var answers = ArrayDeque<VerifyOutcome>()
        var preparations = 0
        override suspend fun prepare(): PrepareOutcome { preparations++; return prepare }
        override suspend fun verify(token: String): VerifyOutcome { verified += token; return answers.removeFirstOrNull() ?: VerifyOutcome.Ok("verified", "pro") }
    }

    private class MemoryTokens(initial: Set<String> = emptySet()) : PendingTokens {
        private val set = initial.toMutableSet()
        override fun all() = set.toSet(); override fun add(token: String) { set += token }; override fun remove(token: String) { set -= token }
    }

    private lateinit var play: FakePlay
    private lateinit var server: FakeServer
    private lateinit var tokens: MemoryTokens
    private var planChanged = 0
    private fun controller() = PlansController(play, server, tokens) { planChanged++ }

    @Before fun setUp() { Txt.provider = JvmStringProvider(); play = FakePlay(prices = products); server = FakeServer(); tokens = MemoryTokens(); planChanged = 0 }

    private fun loaded(): PlansController = controller().also { runBlocking { it.load() } }
    private fun sub(token: String = "tok-1", product: String = "videomk_pro", pending: Boolean = false) = OwnedPurchase(token, product, pending)

    // ---- the switch: nothing is drawn unless the server says Play billing is on
    @Test fun `the plans entry is off by default and follows the server's purchases google switch and the pay address`() {
        assertFalse(PlansEntry.visible(PurchasesInfo.OFF)); assertFalse(PlansEntry.visible(PurchasesInfo.fromJson(null)))
        assertFalse(PlansEntry.visible(PurchasesInfo.fromJson(parseObject("""{"apple":false,"google":false,"web":true,"api_base":"https://pay.example"}"""))))
        assertFalse("on but no pay address: nothing to call", PlansEntry.visible(PurchasesInfo.fromJson(parseObject("""{"google":true}"""))))
        assertTrue(PlansEntry.visible(PurchasesInfo.fromJson(parseObject("""{"apple":false,"google":true,"web":false,"api_base":"https://pay.example"}"""))))
    }

    @Test fun `capabilities and the wallet carry purchases, and a server that says nothing means off`() {
        assertEquals(PurchasesInfo(true, "https://pay.example"), com.videomk.app.core.PlanState.fromJson(parseObject("""{"purchases":{"google":true,"api_base":"https://pay.example"}}""")).purchases)
        val caps = Capabilities.fromJson(parseObject("""{"aspects":[{"id":"16:9","label":"Landscape","ready":true}],"resolutions":[{"id":"1080p","label":"1080p","credits_multiplier":1,"available":true}],"purchases":{"apple":false,"google":true,"web":false,"api_base":"https://pay.example"},"can_upgrade":false}"""))
        assertEquals(PurchasesInfo(true, "https://pay.example"), caps.plans.purchases); assertTrue(caps.plans.purchases.googleOn); assertFalse(caps.plans.canUpgrade)
        assertFalse(Capabilities.fromJson(parseObject("""{"aspects":[{"id":"16:9","label":"Landscape","ready":true}],"resolutions":[{"id":"1080p","label":"1080p","credits_multiplier":1,"available":true}]}""")).plans.purchases.googleOn)
        assertFalse(WalletInfo.fromJson(parseObject("""{"balance":3}""")).plans.purchases.googleOn)
    }

    @Test fun `the server turning the switch off while the screen is open hides the plans`() = runBlocking {
        server.prepare = PrepareOutcome.Off
        val c = loaded()
        assertEquals(PlansPhase.Off, c.state.value.phase)
        val c2 = controller(); server.prepare = PrepareOutcome.Ready("obf-1", null); c2.load()
        server.answers.add(VerifyOutcome.Off); c2.handle(PurchaseEvent.Purchased(listOf(sub())))
        assertEquals(PlansPhase.Off, c2.state.value.phase); assertEquals("the token is kept: nothing is lost", setOf("tok-1"), tokens.all())
    }

    // ---- loading and the states of the screen
    @Test fun `prices come from Play and the screen is ready with them`() = runBlocking {
        val c = loaded()
        assertEquals(PlansPhase.Ready, c.state.value.phase); assertEquals("$14.99", c.state.value.product(PayPlan.Pro)!!.formattedPrice)
        c.selectInterval(PayInterval.Yearly); assertEquals("$149.99", c.state.value.selectedProduct!!.formattedPrice)
        assertEquals("a yearly plan's month is computed from Play's own price", "$12.50", c.state.value.selectedProduct!!.perMonth(Locale.US))
        assertNull(products[0].perMonth(Locale.US))
    }

    @Test fun `no Play on the device says purchases are not available and never calls the server`() = runBlocking {
        play.connects = false
        val c = loaded()
        assertEquals(PlansPhase.Unavailable, c.state.value.phase); assertEquals(0, server.preparations); assertTrue(server.verified.isEmpty())
        assertEquals(PlansPhase.Unavailable, PlansController(UnavailableBillingGateway, server, tokens).also { it.load() }.state.value.phase)
    }

    @Test fun `prices that fail to load show no price at all and Try again works`() = runBlocking {
        play.prices = null
        val c = loaded()
        assertEquals(PlansPhase.PricesFailed, c.state.value.phase); assertTrue(c.state.value.products.isEmpty()); assertFalse(c.state.value.canBuy)
        play.prices = products; c.load()
        assertEquals(PlansPhase.Ready, c.state.value.phase)
    }

    @Test fun `a plan bought outside the app shows no buy button`() = runBlocking {
        server.prepare = PrepareOutcome.Elsewhere
        val c = loaded()
        assertEquals(PlansPhase.Elsewhere, c.state.value.phase); assertFalse(c.state.value.canBuy)
    }

    // ---- purchase flows
    @Test fun `a purchase opens the Play sheet with the obfuscated account id and, once paid, the server confirms it`() = runBlocking {
        val c = loaded()
        c.selectPlan(PayPlan.Max); c.selectInterval(PayInterval.Yearly); c.buy()
        val req = play.launched.single()
        assertEquals("obf-1", req.obfuscatedAccountId); assertEquals("off_my", req.product.offerToken); assertNull(req.replaceToken); assertNull(req.mode)
        c.handle(PurchaseEvent.Purchased(listOf(sub("tok-9", "videomk_max"))))
        assertEquals(listOf("tok-9"), server.verified); assertTrue(tokens.all().isEmpty()); assertEquals(1, planChanged)
        assertEquals(PurchaseFlow.Done("pro"), c.state.value.flow)
    }

    @Test fun `the user cancelling the sheet says nothing`() = runBlocking {
        val c = loaded(); c.buy(); c.handle(PurchaseEvent.Cancelled)
        assertEquals(PurchaseFlow.Idle, c.state.value.flow); assertTrue(server.verified.isEmpty())
    }

    @Test fun `a pending payment grants nothing and is confirmed when Play says it is paid`() = runBlocking {
        val c = loaded(); c.buy()
        c.handle(PurchaseEvent.Pending(listOf(sub(pending = true))))
        assertEquals(PurchaseFlow.Pending, c.state.value.flow); assertTrue("nothing is sent while pending", server.verified.isEmpty()); assertFalse(c.state.value.canBuy)
        c.handle(PurchaseEvent.Purchased(listOf(sub())))
        assertEquals(listOf("tok-1"), server.verified); assertEquals(PurchaseFlow.Done("pro"), c.state.value.flow)
    }

    @Test fun `the server saying pending keeps the token and shows the waiting line`() = runBlocking {
        server.answers.add(VerifyOutcome.Ok("pending", null))
        val c = loaded(); c.handle(PurchaseEvent.Purchased(listOf(sub())))
        assertEquals(PurchaseFlow.Pending, c.state.value.flow); assertEquals(setOf("tok-1"), tokens.all())
    }

    @Test fun `already owned becomes a restore`() = runBlocking {
        play.held = mutableListOf(sub("tok-owned"))
        val c = loaded(); c.handle(PurchaseEvent.AlreadyOwned)
        assertEquals(listOf("tok-owned"), server.verified); assertEquals(PurchaseFlow.Done("pro"), c.state.value.flow); assertTrue(tokens.all().isEmpty())
    }

    @Test fun `restore with nothing in Play says so, and a pending purchase says waiting`() = runBlocking {
        val c = loaded(); c.restore()
        assertEquals(PurchaseFlow.NothingFound, c.state.value.flow)
        play.held = mutableListOf(sub(pending = true)); c.restore()
        assertEquals(PurchaseFlow.Pending, c.state.value.flow); assertTrue(server.verified.isEmpty())
    }

    @Test fun `a purchase of another account is refused, the token is dropped and the words say so`() = runBlocking {
        server.answers.add(VerifyOutcome.Refused("belongs_to_another_account"))
        val c = loaded(); c.handle(PurchaseEvent.Purchased(listOf(sub())))
        assertEquals(PurchaseFlow.Failed("belongs_to_another_account"), c.state.value.flow); assertTrue("it can never become valid: not sent again", tokens.all().isEmpty())
    }

    @Test fun `verify fails then Try again succeeds, the token waiting in between`() = runBlocking {
        server.answers.add(VerifyOutcome.Retry)
        val c = loaded(); c.handle(PurchaseEvent.Purchased(listOf(sub())))
        assertEquals(PurchaseFlow.Finishing, c.state.value.flow); assertEquals(setOf("tok-1"), tokens.all()); assertEquals(0, planChanged)
        play.held = mutableListOf(sub()); c.restore()   // the person taps Check my purchases (or opens the screen again)
        assertEquals(PurchaseFlow.Done("pro"), c.state.value.flow); assertTrue(tokens.all().isEmpty()); assertEquals(1, planChanged)
    }

    @Test fun `network loss between the purchase and the check keeps the token and the next start sends it again`() = runBlocking {
        server.answers.add(VerifyOutcome.Retry)
        controller().also { it.load(); it.handle(PurchaseEvent.Purchased(listOf(sub("tok-lost")))) }   // the app is closed here: only the stored token survives
        assertEquals(setOf("tok-lost"), tokens.all())
        val next = PlansController(play, server, tokens) { planChanged++ }   // a new process, the same token store
        next.load()
        assertEquals(listOf("tok-lost", "tok-lost"), server.verified); assertTrue(tokens.all().isEmpty()); assertEquals(PurchaseFlow.Done("pro"), next.state.value.flow)
    }

    @Test fun `the token is stored before the call is made`() = runBlocking {
        var seenDuringCall: Set<String> = emptySet()
        val spying = object : PayApi { override suspend fun prepare() = PrepareOutcome.Ready("obf-1", null); override suspend fun verify(token: String): VerifyOutcome { seenDuringCall = tokens.all(); return VerifyOutcome.Ok("verified", "pro") } }
        PlansController(play, spying, tokens).also { it.load(); it.handle(PurchaseEvent.Purchased(listOf(sub()))) }
        assertEquals(setOf("tok-1"), seenDuringCall)
    }

    @Test fun `upgrade from Pro to Max replaces the held token at once, a downgrade waits for the renewal`() = runBlocking {
        server.prepare = PrepareOutcome.Ready("obf-1", PayPlan.Pro to PayInterval.Monthly)
        play.held = mutableListOf(sub("tok-pro"))
        val c = loaded()
        assertEquals(PayPlan.Pro, c.state.value.selected); assertTrue("the plan held is not for sale again", c.state.value.isCurrentSelection && !c.state.value.canBuy)
        c.selectPlan(PayPlan.Max); c.buy()
        assertEquals(PurchaseRequestView("tok-pro", ReplaceMode.UpgradeNow, "off_mm"), play.launched.last().view())
        c.selectInterval(PayInterval.Yearly); c.selectPlan(PayPlan.Pro); c.buy()   // Pro yearly: monthly to yearly is an upgrade too
        assertEquals(PurchaseRequestView("tok-pro", ReplaceMode.UpgradeNow, "off_py"), play.launched.last().view())
        server.prepare = PrepareOutcome.Ready("obf-1", PayPlan.Max to PayInterval.Monthly); play.held = mutableListOf(sub("tok-max", "videomk_max"))
        val d = loaded(); d.selectPlan(PayPlan.Pro); d.buy()
        assertEquals(PurchaseRequestView("tok-max", ReplaceMode.AtRenewal, "off_pm"), play.launched.last().view())
    }

    @Test fun `a change of plan without the held token in Play fails with words and opens no sheet`() = runBlocking {
        server.prepare = PrepareOutcome.Ready("obf-1", PayPlan.Pro to PayInterval.Monthly); play.held = mutableListOf()
        val c = loaded(); c.selectPlan(PayPlan.Max); c.buy()
        assertTrue(play.launched.isEmpty()); assertEquals(PurchaseFlow.Failed("change_failed"), c.state.value.flow); assertTrue(c.state.value.canBuy)
    }

    @Test fun `a plan change that Play refuses says nothing was charged and leaves the sheet usable (R546)`() = runBlocking {
        server.prepare = PrepareOutcome.Ready("obf-1", PayPlan.Pro to PayInterval.Monthly); play.held = mutableListOf(OwnedPurchase("tok-pro", "videomk_pro"))
        play.opens = false
        val c = loaded(); c.selectPlan(PayPlan.Max); c.buy()
        assertEquals(PurchaseFlow.Failed("change_failed"), c.state.value.flow); assertTrue(c.state.value.canBuy)
        c.handle(PurchaseEvent.Failed("error"))   // or Play's own sheet answers an error afterwards
        assertEquals(PurchaseFlow.Failed("change_failed"), c.state.value.flow); assertTrue(c.state.value.canBuy)
        val res = java.io.File("src/main/res")
        for (l in listOf("values", "values-es", "values-ko", "values-ja")) assertTrue(l, java.io.File(res, "$l/strings_pay.xml").readText().contains("name=\"pay_change_failed\""))
    }

    @Test fun `when the Play sheet cannot open there is a failure line with Try again, never a dead end`() = runBlocking {
        play.opens = false
        val c = loaded(); c.buy()
        assertEquals(PurchaseFlow.Failed("failed"), c.state.value.flow); assertTrue(c.state.value.canBuy)
    }

    @Test fun `several tokens give one honest message, a success first`() = runBlocking {
        server.answers.addAll(listOf(VerifyOutcome.Refused("verification_failed"), VerifyOutcome.Ok("verified", "max")))
        val c = loaded(); c.handle(PurchaseEvent.Purchased(listOf(sub("a"), sub("b", "videomk_max"))))
        assertEquals(PurchaseFlow.Done("max"), c.state.value.flow)
    }

    @Test fun `manage subscription is Play's own page for the plan held`() = runBlocking {
        server.prepare = PrepareOutcome.Ready("obf-1", PayPlan.Max to PayInterval.Yearly)
        assertTrue(loaded().manageUri().startsWith("https://play.google.com/store/account/subscriptions?sku=videomk_max"))
    }

    private data class PurchaseRequestView(val replace: String?, val mode: ReplaceMode?, val offer: String)
    private fun PurchaseRequest.view() = PurchaseRequestView(replaceToken, mode, product.offerToken)

    // ---- the server calls (the real client against a fake server)
    private lateinit var web: MockWebServer
    @After fun tearDown() { if (::web.isInitialized) web.close() }
    private fun payApi(): ApiPayApi { web = MockWebServer().apply { start() }; return ApiPayApi(ApiClient(configFor(web), FixedAuth(), appVersion = "9.9"), web.url("/").toString().toHttpUrl()) }

    @Test fun `prepare and verify call the pay routes and read the stable codes`() = runBlocking {
        val api = payApi()
        web.enqueue(MockResponse.Builder().code(200).body("""{"obfuscated_account_id":"abc","can_buy":{"plan":true},"managed_by":"google","current":{"plan":"max","interval":"year"}}""").build())
        assertEquals(PrepareOutcome.Ready("abc", PayPlan.Max to PayInterval.Yearly), api.prepare())
        val req = web.takeRequest(); assertEquals("/users/user-1/purchases/google/prepare", req.url.encodedPath); assertEquals("POST", req.method); assertEquals("Bearer tok-abc", req.headers["Authorization"])
        web.enqueue(MockResponse.Builder().code(409).body("""{"code":"plan_managed_elsewhere","managed_by":"web"}""").build()); assertEquals(PrepareOutcome.Elsewhere, api.prepare()); web.takeRequest()
        web.enqueue(MockResponse.Builder().code(501).body("""{"code":"purchases_unavailable"}""").build()); assertEquals(PrepareOutcome.Off, api.prepare()); web.takeRequest()
        web.enqueue(MockResponse.Builder().code(200).body("""{"result":"already_granted","plan":"pro"}""").build()); assertEquals(VerifyOutcome.Ok("already_granted", "pro"), api.verify("secret-token"))
        val v = web.takeRequest(); assertEquals("/users/user-1/purchases/google/verify", v.url.encodedPath); assertTrue(v.body!!.utf8().contains("\"purchase_token\":\"secret-token\""))
        web.enqueue(MockResponse.Builder().code(409).body("""{"code":"belongs_to_another_account"}""").build()); assertEquals(VerifyOutcome.Refused("belongs_to_another_account"), api.verify("t")); web.takeRequest()
        web.enqueue(MockResponse.Builder().code(400).body("""{"code":"verification_failed"}""").build()); assertEquals(VerifyOutcome.Refused("verification_failed"), api.verify("t")); web.takeRequest()
        for (code in listOf(502, 429, 500)) { web.enqueue(MockResponse.Builder().code(code).body("""{"code":"store_unavailable"}""").build()); assertEquals(VerifyOutcome.Retry, api.verify("t")); web.takeRequest() }
        web.enqueue(MockResponse.Builder().code(501).body("""{"code":"purchases_unavailable"}""").build()); assertEquals(VerifyOutcome.Off, api.verify("t"))
    }

    @Test fun `a server that is down or silent is a retry, never a crash`() = runBlocking {
        val api = payApi(); web.close()
        assertEquals(VerifyOutcome.Retry, api.verify("t")); assertEquals(PrepareOutcome.Retry, api.prepare())
    }

    // ---- the words: both languages, plain, nothing about another way to pay
    private fun strings(dir: String) = JvmStringProvider.Catalog.load(dir).strings.filterKeys { it.startsWith("pay_") }

    @Test fun `every pay string has a Spanish twin with the same placeholders`() {
        val en = strings("values"); val es = strings("values-es")
        assertEquals(en.keys, es.keys); assertTrue(en.size >= 35)
        fun ph(t: String) = Regex("%(\\d+\\$)?[sd]").findAll(t).map { it.value }.sorted().toList()
        for ((k, v) in en) assertEquals("placeholders of $k", ph(v), ph(es[k]!!))
    }

    @Test fun `the words use no dashes as punctuation, name no other way to pay and promise nothing coming`() {
        for ((lang, map) in listOf("en" to strings("values"), "es" to strings("values-es"))) for ((k, v) in map) {
            assertFalse("$lang $k has a dash", v.contains("—") || v.contains("–") || v.contains(" - "))
            assertFalse("$lang $k names another way to pay", Regex("(?i)(\\bweb\\b|website|sitio|videomk\\.com|\\.com|app store|apple|stripe|browser|navegador|qr)").containsMatchIn(v))
            assertFalse("$lang $k promises a future", Regex("(?i)(\\bbeta\\b|coming soon|pr[oó]ximamente|muy pronto)").containsMatchIn(v))
        }
        val cheap = Regex("(?i)(cheaper|save \\d|only \\d|ahorra|solo \\d)")
        assertTrue(strings("values").values.none { cheap.containsMatchIn(it) })
    }

    @Test fun `no price is typed in any string or hard-coded in the billing code`() {
        val digits = Regex("\\d+[.,]\\d{2}")
        assertTrue((strings("values") + strings("values-es")).values.none { digits.containsMatchIn(it) })
        for (f in listOf("core/PlayBilling.kt", "core/PayApi.kt", "ui/PlansSheet.kt")) {
            val code = File("src/main/kotlin/com/videomk/app/$f").readLines().filterNot { it.trim().startsWith("//") || it.trim().startsWith("*") || it.trim().startsWith("/*") }.joinToString("\n")
            assertFalse("$f has a price typed in code", Regex("\"[^\"]*\\$?\\d+\\.\\d{2}[^\"]*\"").containsMatchIn(code))
        }
    }

    @Test fun `the Spanish screen reads in Spanish`() {
        Txt.provider = JvmStringProvider("es")
        try {
            assertEquals("Las compras no están disponibles en este dispositivo.", Txt.s(R.string.pay_unavailable)); assertEquals("Ya tienes Pro.", Txt.s(R.string.pay_done, "Pro"))
            assertEquals("Esperando aprobación. Tu plan empezará en cuanto se apruebe.", Txt.s(R.string.pay_pending))
        } finally { Txt.provider = JvmStringProvider() }
    }

    @Test fun `the plans screen is wired only behind the server switch`() {
        val wallet = File("src/main/kotlin/com/videomk/app/ui/WalletScreen.kt").readText(); val root = File("src/main/kotlin/com/videomk/app/ui/Root.kt").readText()
        assertTrue(wallet.contains("PlansEntry.visible(state.purchases)")); assertTrue(root.contains("it.googleOn"))
        assertFalse("no web link out of the app's storage screens", File("src/main/kotlin/com/videomk/app/ui/MediaScreen.kt").readText().contains("videomk.com"))
    }
}
