package com.videomk.app.core

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.serialization.json.JsonObject
import java.text.NumberFormat
import java.util.Currency
import java.util.Locale

/*
 * Google Play Billing in the app (R280, docs/PAYMENTS_DESIGN_2026-11-30.md 3.5 and 4, docs/PAYMENTS_SLICE2_2026-11-30.md).
 *
 * Everything here is plain Kotlin behind two seams, so the whole purchase story runs on the JVM with fakes: [BillingGateway] (the Play Billing Library: prices, the Play sheet, the purchases Play
 * holds) and [PayApi] (our server: the obfuscated account id, the check of a purchase token). The server decides what a purchase is worth; the app never says "I bought Pro", it sends the token.
 * Shown only when the server says `purchases.google` is true (the bundled default is off). Prices and currency ALWAYS come from the store's product details, never from the app or our server.
 */

/** `purchases` of the capabilities and plan answers. Both default to OFF: a server that does not say, or a bundled default, shows nothing. */
data class PurchasesInfo(val google: Boolean = false, val apiBase: String? = null) {
    /** The plans screen exists only when Play billing is on AND the pay address is known. */
    val googleOn: Boolean get() = google && !apiBase.isNullOrBlank()

    companion object {
        val OFF = PurchasesInfo()
        fun fromJson(o: JsonObject?): PurchasesInfo = if (o == null) OFF else PurchasesInfo(o.bool("google") ?: false, o.str("api_base")?.takeIf { it.isNotBlank() })
    }
}

enum class PayPlan(val id: String, val rank: Int) { Pro("pro", 1), Max("max", 2);
    companion object { fun of(id: String?): PayPlan? = entries.firstOrNull { it.id == id } }
}

enum class PayInterval(val basePlan: String, val serverId: String) { Monthly("monthly", "month"), Yearly("yearly", "year");
    companion object { fun ofServer(id: String?): PayInterval? = entries.firstOrNull { it.serverId == id } }
}

/** The four Play products (subscription `videomk_pro` or `videomk_max`, base plan `monthly` or `yearly`: ids that Google never lets anyone reuse or rename). */
object PaySkus {
    fun productId(plan: PayPlan) = "videomk_${plan.id}"
    fun plan(productId: String?): PayPlan? = PayPlan.entries.firstOrNull { productId(it) == productId }
    /** Upgrade order (the server's `pay_catalog.rank`): every move to a higher plan, or from monthly to yearly, is an upgrade. */
    fun rank(plan: PayPlan, interval: PayInterval): Int = plan.rank * 2 - (if (interval == PayInterval.Yearly) 0 else 1)
}

/** One base plan as Play prices it (`ProductDetails`): [formattedPrice] is Play's own string, [priceMicros] and [currency] let the app show a per-month figure for a yearly plan. */
data class StoreProduct(val plan: PayPlan, val interval: PayInterval, val formattedPrice: String, val priceMicros: Long, val currency: String, val offerToken: String) {
    /** A yearly plan's month, from Play's own price (a smaller line under the full price, never the headline). */
    fun perMonth(locale: Locale): String? = if (interval != PayInterval.Yearly || priceMicros <= 0) null else runCatching {
        NumberFormat.getCurrencyInstance(locale).apply { currency = Currency.getInstance(this@StoreProduct.currency) }.format(priceMicros / 12_000_000.0)
    }.getOrNull()
}

/** How Play should replace the plan the person has: at once with proration (a higher plan, or monthly to yearly), or at the renewal (a lower one). */
enum class ReplaceMode { UpgradeNow, AtRenewal }

/** `PurchaseFlow.Failed` code of a plan change that did not start or that Play refused: "We couldn't start the change. Nothing was charged." (R546) */
const val CHANGE_FAILED = "change_failed"

/** [replaceToken] is the purchase being replaced, [replaceProductId] its subscription product (`videomk_pro`...): the gateway tells Play by product (9.1.0's current way), the token proves the person holds it. */
data class PurchaseRequest(val product: StoreProduct, val obfuscatedAccountId: String, val replaceToken: String? = null, val mode: ReplaceMode? = null, val replaceProductId: String? = null)
data class OwnedPurchase(val token: String, val productId: String, val pending: Boolean = false)

/** What Play tells the app about a purchase (`onPurchasesUpdated`, also for purchases made outside the app or approved later). */
sealed interface PurchaseEvent {
    data class Purchased(val items: List<OwnedPurchase>) : PurchaseEvent
    data class Pending(val items: List<OwnedPurchase>) : PurchaseEvent
    data object Cancelled : PurchaseEvent
    data object AlreadyOwned : PurchaseEvent
    data class Failed(val reason: String = "failed") : PurchaseEvent
}

/** The Play Billing Library behind an interface. The real one is [PlayBillingGateway] (billing-ktx 9.1.0); [UnavailableBillingGateway] stays for tests and for a build without Play. */
interface BillingGateway {
    /** Every purchase result, as Play reports it. */
    val events: SharedFlow<PurchaseEvent>
    /** False: Play billing cannot be used on this device (no Play Store, a restricted profile, billing unavailable). */
    suspend fun connect(): Boolean
    /** Prices of the base plans we sell; null when Play could not answer (the screen says so and offers Try again; it never shows a made-up price). */
    suspend fun products(): List<StoreProduct>?
    /** Opens the Play sheet. False: it could not be opened. The result arrives in [events]. */
    suspend fun launch(request: PurchaseRequest): Boolean
    /** `queryPurchasesAsync`: the subscriptions Play holds for this account on this device; null when it could not ask. */
    suspend fun owned(): List<OwnedPurchase>?
    /** Play's own subscriptions page for [productId] (https://play.google.com/store/account/subscriptions?sku=...&package=...). */
    fun manageUri(productId: String?): String
}

object UnavailableBillingGateway : BillingGateway {
    override val events: SharedFlow<PurchaseEvent> = kotlinx.coroutines.flow.MutableSharedFlow()
    override suspend fun connect() = false
    override suspend fun products(): List<StoreProduct>? = null
    override suspend fun launch(request: PurchaseRequest) = false
    override suspend fun owned(): List<OwnedPurchase>? = null
    override fun manageUri(productId: String?) = "https://play.google.com/store/account/subscriptions"
}

/** What the pay server answered to `prepare`. */
sealed interface PrepareOutcome {
    data class Ready(val obfuscatedAccountId: String, val current: Pair<PayPlan, PayInterval>?) : PrepareOutcome
    /** Another channel runs the plan: no buy button, neutral text. */
    data object Elsewhere : PrepareOutcome
    /** The server switched Play purchases off (501). */
    data object Off : PrepareOutcome
    /** Network loss or a server that is not ready: try again. */
    data object Retry : PrepareOutcome
}

sealed interface VerifyOutcome {
    /** [result]: `verified`, `already_granted`, `pending` or `ended`; [plan] is what the server now says the account has. */
    data class Ok(val result: String, val plan: String?) : VerifyOutcome
    /** A stable refusal code: `belongs_to_another_account`, `verification_failed`, `plan_managed_elsewhere`. */
    data class Refused(val code: String) : VerifyOutcome
    data object Off : VerifyOutcome
    /** Network loss, rate limit or a store that did not answer: the token is kept and sent again. */
    data object Retry : VerifyOutcome
}

interface PayApi {
    suspend fun prepare(): PrepareOutcome
    suspend fun verify(token: String): VerifyOutcome
}

/** Purchase tokens that were paid but not yet confirmed by the server. Durable (shared preferences in the app): a token is written BEFORE it is sent and removed only on an answer. */
interface PendingTokens {
    fun all(): Set<String>
    fun add(token: String)
    fun remove(token: String)
}

enum class PlansPhase { Loading, Unavailable, PricesFailed, Ready, Elsewhere, Off }

sealed interface PurchaseFlow {
    data object Idle : PurchaseFlow
    /** Our server is confirming the purchase ("Setting up your plan"). */
    data object Verifying : PurchaseFlow
    /** Play says the payment is waiting for approval; the plan starts when it is approved. */
    data object Pending : PurchaseFlow
    /** Paid, but the server could not be reached: the token is kept and sent again at the next start. */
    data object Finishing : PurchaseFlow
    data class Done(val planId: String?) : PurchaseFlow
    /** [code]: `belongs_to_another_account`, `verification_failed` or `failed`. */
    data class Failed(val code: String) : PurchaseFlow
    /** Restore found nothing for this account. */
    data object NothingFound : PurchaseFlow
}

data class PlansUiState(
    val phase: PlansPhase = PlansPhase.Loading,
    val products: List<StoreProduct> = emptyList(),
    val interval: PayInterval = PayInterval.Monthly,
    val selected: PayPlan = PayPlan.Pro,
    /** What Play runs for this account now (from the server), if anything. */
    val current: Pair<PayPlan, PayInterval>? = null,
    val flow: PurchaseFlow = PurchaseFlow.Idle,
    /** The Play sheet is opening or a check is running: the buttons wait. */
    val busy: Boolean = false,
    /** R545: a purchase is paid but not yet confirmed by our server. While it exists nothing can be bought (the plans sheet shows the waiting card instead). */
    val pending: PendingMarker? = null,
) {
    val selectedProduct: StoreProduct? get() = products.firstOrNull { it.plan == selected && it.interval == interval }
    fun product(plan: PayPlan): StoreProduct? = products.firstOrNull { it.plan == plan && it.interval == interval }
    val isCurrentSelection: Boolean get() = current == (selected to interval)
    /** The one primary button is live: prices are there, nothing is running, and the choice is not the plan already held. */
    val canBuy: Boolean get() = phase == PlansPhase.Ready && selectedProduct != null && !busy && flow !is PurchaseFlow.Verifying && flow !is PurchaseFlow.Pending && !isCurrentSelection && pending == null
}

/** Whether the plans entry is drawn at all (the Credits sheet row): only when the server says Play billing is on. Off (the bundled default): the app is exactly as before. */
object PlansEntry {
    fun visible(p: PurchasesInfo): Boolean = p.googleOn
}

/**
 * The purchase story as a state machine. Public functions are suspend (tests call them directly; the screen launches them); [listen] feeds Play's purchase results in.
 * The rules, from the design: the server prepares the obfuscated account id and decides what a token is worth; a token is stored before it is sent and removed only on an answer (a lost connection
 * keeps it, and [load] sends it again at the next start); a pending payment grants nothing until Play says it is paid; "already owned" becomes a restore; a refusal that cannot change
 * (another account's purchase, a token Google does not know) drops the token, a retryable one keeps it.
 */
class PlansController(
    private val billing: BillingGateway,
    private val pay: PayApi,
    private val kept: PendingTokens,
    /** R545: the durable "paid, not yet confirmed" marker. */
    private val marker: PendingMarkerStore = MemoryPendingMarkerStore(),
    private val clock: () -> Long = System::currentTimeMillis,
    /** Called after the server confirmed a plan, so the wallet and the plan row refresh. */
    private val onPlanChanged: suspend () -> Unit = {},
) {
    private val _state = MutableStateFlow(PlansUiState(pending = marker.load()))
    val state: StateFlow<PlansUiState> = _state.asStateFlow()
    private var obfuscatedId: String? = null
    private var loopScope: CoroutineScope? = null
    private var retryJob: Job? = null
    /** The plan each token is for, as Play told us in this process (a restart reads the plan from the marker). */
    private val tokenPlan = HashMap<String, String>()

    fun listen(scope: CoroutineScope): Job {
        loopScope = scope
        if (_state.value.pending != null) startRetries()   // the app was closed while a purchase waited: keep trying
        return scope.launch { billing.events.collect { handle(it) } }
    }

    // ---- R545: the pending purchase marker and its retries
    private fun ensurePending(planId: String?, storeWaiting: Boolean = false) {
        val old = marker.load()
        val m = PendingMarker(planId ?: old?.planId, old?.startedAt ?: clock(), storeWaiting)
        if (m != old) marker.save(m)
        _state.update { it.copy(pending = m) }
        startRetries()
    }

    private fun clearPending() {
        if (marker.load() != null) marker.clear()
        retryJob?.cancel(); retryJob = null
        _state.update { it.copy(pending = null, flow = if (it.flow is PurchaseFlow.Pending || it.flow is PurchaseFlow.Finishing) PurchaseFlow.Idle else it.flow) }   // the waiting line goes with the card
    }

    /** Backoff 5 s, 15 s, 45 s, 2 min, then every 5 min, while the app is open and the marker exists. Every start and resume also checks at once ([syncQuiet]). Sending a token again is safe: the server's verify is idempotent. */
    private fun startRetries() {
        val scope = loopScope ?: return
        if (retryJob?.isActive == true) return
        retryJob = scope.launch {
            var attempt = 0
            while (marker.load() != null) {
                delay(PendingPurchase.backoffMs(attempt++))
                if (marker.load() == null) break
                try { checkNow(manual = false) } catch (c: CancellationException) { throw c } catch (_: Exception) { }
            }
        }
    }

    /**
     * "Check now" (manual) and the automatic retry: send every kept token and every purchase Play holds that the server has not accepted. Nothing held anywhere: Play's own pending payment is shown as
     * waiting for the payment; an old marker with nothing behind it is dropped. A manual check shows the busy state; neither adds an error line (the card says what is happening).
     */
    suspend fun checkNow(manual: Boolean = true) {
        if (manual) _state.update { it.copy(busy = true) }
        try {
            val owned = if (billing.connect()) billing.owned() else null
            val paid = owned.orEmpty().filter { !it.pending && PaySkus.plan(it.productId) != null }
            paid.forEach { tokenPlan[it.token] = PaySkus.plan(it.productId)!!.id }
            val fresh = paid.filter { manual || it.token !in confirmed }.map { it.token }
            fresh.forEach { kept.add(it) }
            val tokens = (fresh + kept.all()).distinct()
            if (tokens.isNotEmpty()) { confirm(tokens, quiet = !manual); return }
            val m = marker.load() ?: return
            when {
                owned == null -> {}   // Play did not answer: try again later, change nothing
                owned.any { it.pending } -> ensurePending(m.planId, storeWaiting = true)
                m.storeWaiting -> clearPending()   // Play's own pending payment is gone and nothing was paid: the person cancelled it or it ran out
                PendingPurchase.expired(m, clock()) -> clearPending()
                else -> {}
            }
        } finally { if (manual) _state.update { it.copy(busy = false) } }
    }

    /** Play's own page for the subscription the account holds. */
    fun manageUri(): String = billing.manageUri(_state.value.current?.first?.let { PaySkus.productId(it) })

    fun selectInterval(i: PayInterval) = _state.update { it.copy(interval = i) }
    fun selectPlan(p: PayPlan) = _state.update { it.copy(selected = p) }
    fun dismissMessage() = _state.update { if (it.flow is PurchaseFlow.Done || it.flow is PurchaseFlow.Failed || it.flow is PurchaseFlow.NothingFound) it.copy(flow = PurchaseFlow.Idle) else it }

    /** Opens the screen: connect, send any kept token again (first: a payment must never wait for prices), load Play's prices, ask the server what the account has. */
    suspend fun load() {
        _state.update { it.copy(phase = PlansPhase.Loading, busy = false) }
        if (!billing.connect()) { _state.update { it.copy(phase = PlansPhase.Unavailable) }; return }
        resendKept()
        val products = billing.products()
        if (products == null || products.isEmpty()) { _state.update { it.copy(phase = PlansPhase.PricesFailed) }; return }
        when (val p = pay.prepare()) {
            is PrepareOutcome.Ready -> { obfuscatedId = p.obfuscatedAccountId; _state.update { it.copy(phase = PlansPhase.Ready, products = products, current = p.current, interval = p.current?.second ?: it.interval, selected = p.current?.first ?: it.selected) } }
            PrepareOutcome.Elsewhere -> _state.update { it.copy(phase = PlansPhase.Elsewhere, products = products) }
            PrepareOutcome.Off -> _state.update { it.copy(phase = PlansPhase.Off) }
            PrepareOutcome.Retry -> _state.update { it.copy(phase = PlansPhase.Ready, products = products) }   // prepare is asked again when a purchase starts
        }
    }

    /** The one primary button. */
    suspend fun buy() {
        val s = _state.value
        val product = s.selectedProduct ?: return
        if (!s.canBuy) return
        _state.update { it.copy(busy = true, flow = PurchaseFlow.Idle) }
        try {
            val id = obfuscatedId ?: when (val p = pay.prepare()) {
                is PrepareOutcome.Ready -> p.obfuscatedAccountId.also { obfuscatedId = it }
                PrepareOutcome.Elsewhere -> { _state.update { it.copy(phase = PlansPhase.Elsewhere) }; return }
                PrepareOutcome.Off -> { _state.update { it.copy(phase = PlansPhase.Off) }; return }
                PrepareOutcome.Retry -> { _state.update { it.copy(flow = PurchaseFlow.Failed("failed")) }; return }
            }
            val cur = s.current
            var replace: String? = null
            var mode: ReplaceMode? = null
            if (cur != null) {   // a change of plan: Play needs the token of the plan being replaced
                replace = billing.owned()?.firstOrNull { it.productId == PaySkus.productId(cur.first) && !it.pending }?.token
                mode = if (PaySkus.rank(product.plan, product.interval) > PaySkus.rank(cur.first, cur.second)) ReplaceMode.UpgradeNow else ReplaceMode.AtRenewal
                if (replace == null) { _state.update { it.copy(flow = PurchaseFlow.Failed(CHANGE_FAILED)) }; return }
            }
            if (!billing.launch(PurchaseRequest(product, id, replace, mode, cur?.let { PaySkus.productId(it.first) }))) _state.update { it.copy(flow = PurchaseFlow.Failed(if (cur != null) CHANGE_FAILED else "failed")) }
        } finally { _state.update { it.copy(busy = false) } }
    }

    /** Play's own result of the sheet (or of a purchase made elsewhere or approved later). */
    suspend fun handle(e: PurchaseEvent) {
        when (e) {
            is PurchaseEvent.Purchased -> {
                val paid = e.items.filter { !it.pending && PaySkus.plan(it.productId) != null }
                if (paid.isEmpty()) return
                paid.forEach { kept.add(it.token); tokenPlan[it.token] = PaySkus.plan(it.productId)!!.id }   // BEFORE any call: a lost connection must never lose a payment
                ensurePending(paid.first().let { PaySkus.plan(it.productId)?.id })   // and the marker too, so nothing can be bought a second time while the server decides
                confirm(paid.map { it.token })
            }
            is PurchaseEvent.Pending -> { ensurePending(e.items.firstOrNull()?.let { PaySkus.plan(it.productId)?.id } ?: _state.value.selected.id, storeWaiting = true); _state.update { it.copy(flow = PurchaseFlow.Pending) } }
            PurchaseEvent.Cancelled -> _state.update { if (it.flow is PurchaseFlow.Pending) it else it.copy(flow = PurchaseFlow.Idle) }   // the person said no: nothing to tell
            PurchaseEvent.AlreadyOwned -> { ensurePending(_state.value.selected.id); restore(alreadyOwned = true) }   // Play says it is held: never a second purchase, whatever our server says
            is PurchaseEvent.Failed -> _state.update { it.copy(flow = PurchaseFlow.Failed(if (it.current != null && it.pending == null) CHANGE_FAILED else "failed")) }   // a plan change that Play refused: nothing was charged
        }
    }

    /** "Check my purchases": what Play holds is sent to the server, which says which belong to this account. */
    suspend fun restore(alreadyOwned: Boolean = false) {
        _state.update { it.copy(busy = true, flow = PurchaseFlow.Verifying) }
        try {
            val owned = billing.owned()
            if (owned == null) { _state.update { it.copy(flow = PurchaseFlow.Failed("failed")) }; return }
            val tokens = owned.filter { !it.pending && PaySkus.plan(it.productId) != null }.map { it.token }
            owned.forEach { o -> PaySkus.plan(o.productId)?.let { tokenPlan[o.token] = it.id } }
            if (owned.any { it.pending } && tokens.isEmpty()) ensurePending(_state.value.pending?.planId ?: owned.firstOrNull { it.pending }?.let { PaySkus.plan(it.productId)?.id }, storeWaiting = true)
            if (tokens.isEmpty() && kept.all().isEmpty()) { if (!alreadyOwned && !owned.any { it.pending }) clearPending(); _state.update { it.copy(flow = if (owned.any { it.pending }) PurchaseFlow.Pending else PurchaseFlow.NothingFound) }; return }
            tokens.forEach { kept.add(it) }
            confirm(tokens + kept.all().filter { it !in tokens })
        } finally { _state.update { it.copy(busy = false) } }
    }

    /** At the start: tokens that were paid but never confirmed. Quiet when there are none. */
    suspend fun resendKept() {
        val tokens = kept.all().toList()
        if (tokens.isNotEmpty()) confirm(tokens)
    }

    private val confirmLock = Mutex()
    /** Tokens the server has accepted in this process: the quiet check at resume does not send them again. */
    private val confirmed = HashSet<String>()
    private var lastQuietSync = Long.MIN_VALUE / 2

    /**
     * The quiet check, at app start and on every resume while Play purchases are on (design 3.5, slice 2 section 7): ask Play what it holds and send tokens the server has not accepted in this process
     * (a purchase made on another device, in the Play Store, or approved while the app was closed), plus any kept token. Shows nothing: no screen, no message; only the plan and wallet refresh
     * when something changed, and "waiting for approval" when a payment is pending. At most once per [QUIET_GAP_MS].
     */
    suspend fun syncQuiet(now: Long = System.currentTimeMillis()) {
        if (marker.load() == null && now - lastQuietSync < QUIET_GAP_MS) return   // a waiting purchase is checked at every start and resume, whatever the gap
        lastQuietSync = now
        if (marker.load() != null) startRetries()
        val keptTokens = kept.all().toList()
        if (keptTokens.isNotEmpty()) confirm(keptTokens, quiet = true)
        if (!billing.connect()) return
        val owned = billing.owned() ?: return
        val fresh = owned.filter { !it.pending && PaySkus.plan(it.productId) != null && it.token !in confirmed }.map { it.token }
        owned.forEach { o -> PaySkus.plan(o.productId)?.let { tokenPlan[o.token] = it.id } }
        if (owned.any { it.pending } && fresh.isEmpty()) { ensurePending(marker.load()?.planId ?: owned.firstOrNull { it.pending }?.let { PaySkus.plan(it.productId)?.id }, storeWaiting = true); _state.update { if (it.flow == PurchaseFlow.Idle) it.copy(flow = PurchaseFlow.Pending) else it }; return }
        if (fresh.isEmpty()) return
        fresh.forEach { kept.add(it) }
        confirm(fresh, quiet = true)
    }

    private suspend fun confirm(tokens: List<String>, quiet: Boolean = false): Unit = confirmLock.withLock {
        if (!quiet) _state.update { it.copy(flow = PurchaseFlow.Verifying) }
        var best: PurchaseFlow? = null
        var changed = false
        val hadMarker = marker.load() != null
        for (token in tokens.distinct()) {
            val flow: PurchaseFlow = try {
                when (val r = pay.verify(token)) {
                    is VerifyOutcome.Ok -> when (r.result) {
                        "pending" -> PurchaseFlow.Pending   // the token stays: Play pays it later
                        "ended" -> { kept.remove(token); PurchaseFlow.Failed("verification_failed") }
                        else -> { kept.remove(token); confirmed += token; changed = r.result == "verified" || !quiet || hadMarker; PurchaseFlow.Done(r.plan) }
                    }
                    is VerifyOutcome.Refused -> {
                        if (r.code != "plan_managed_elsewhere") kept.remove(token)   // it cannot become valid: stop sending it
                        confirmed += token   // answered: the quiet check does not ask again in this process
                        PurchaseFlow.Failed(r.code)
                    }
                    VerifyOutcome.Off -> { _state.update { it.copy(phase = PlansPhase.Off) }; PurchaseFlow.Idle }
                    VerifyOutcome.Retry -> PurchaseFlow.Finishing
                }
            } catch (c: CancellationException) { throw c } catch (_: Exception) { PurchaseFlow.Finishing }
            best = pick(best, flow)
        }
        // R545: the marker follows the answer. Confirmed or refused for good: gone. Not confirmed yet (server unreachable, Google not answering, or Play says the payment is waiting): it stays and the retries go on.
        when (best) {
            is PurchaseFlow.Done, is PurchaseFlow.Failed -> clearPending()
            PurchaseFlow.Finishing -> ensurePending(tokens.firstNotNullOfOrNull { tokenPlan[it] })
            PurchaseFlow.Pending -> ensurePending(tokens.firstNotNullOfOrNull { tokenPlan[it] }, storeWaiting = true)
            else -> {}
        }
        // a quiet check never puts a message on the screen, except that a payment is waiting for approval, or that a purchase we were waiting for is settled
        if (!quiet || hadMarker || best is PurchaseFlow.Pending) _state.update { it.copy(flow = best ?: PurchaseFlow.Idle) }
        if (changed) { runCatching { onPlanChanged() }; load2() }
    }

    /** A confirmed plan: ask the server again what the account has, so Free, Pro and Max show the truth. */
    private suspend fun load2() {
        val p = pay.prepare()
        if (p is PrepareOutcome.Ready) _state.update { it.copy(current = p.current) }
    }

    private companion object { const val QUIET_GAP_MS = 30_000L }

    /** Several tokens, one thing to say: a success wins, then a payment still being finished, then waiting, then a refusal. */
    private fun pick(a: PurchaseFlow?, b: PurchaseFlow): PurchaseFlow {
        fun weight(f: PurchaseFlow?) = when (f) { is PurchaseFlow.Done -> 4; PurchaseFlow.Finishing -> 3; PurchaseFlow.Pending -> 2; is PurchaseFlow.Failed -> 1; else -> 0 }
        return if (weight(b) > weight(a)) b else a ?: b
    }
}
