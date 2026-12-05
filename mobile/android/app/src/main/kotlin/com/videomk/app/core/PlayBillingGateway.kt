package com.videomk.app.core

import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

/*
 * The real [BillingGateway] (R280, docs/PAYMENTS_SLICE2_2026-11-30.md section 7). The decisions are in [PlayMapping]; the calls into the Play Billing Library are behind [PlayClientPort]
 * (PlayBillingAndroid.kt), so this class, which owns the connection, the retries and the events, runs on the JVM against a fake port.
 *
 * Rules kept here: nothing connects until something asks (the plans sheet, or the quiet check at start and resume while Play purchases are on); one connection at a time; a passing failure
 * (service down, network) is tried ONCE more; a failed answer is logged as the operation, the outcome and Play's debug text with token-like runs removed (never a token or an account id); the app NEVER acknowledges or
 * consumes a purchase (the server does, after it has read the purchase from Google).
 */

/** The thin calls into the Play Billing Library. Every method answers with Play's response code. */
interface PlayClientPort {
    /** `startConnection`: the response code of the setup. */
    suspend fun connect(): Int
    fun isReady(): Boolean
    /** `queryProductDetails` for the given subscription ids. */
    suspend fun queryProducts(productIds: List<String>): PlayQuery<List<PlayProductInfo>>
    /** `queryPurchasesAsync` for subscriptions. */
    suspend fun queryPurchases(): PlayQuery<List<PlayPurchaseInfo>>
    /** `launchBillingFlow` (needs a resumed Activity, held weakly by the adapter): the code Play answered. [replaceProductId], [replacementMode] and [oldPurchaseToken] only for a plan change (Google: the purchase-level update params with the old token are still required next to the product replacement params). */
    suspend fun launch(productId: String, offerToken: String, obfuscatedAccountId: String, replaceProductId: String?, replacementMode: Int?, oldPurchaseToken: String? = null): PlayLaunch
    /** `endConnection`. */
    fun end()
}

fun interface PlayClientFactory {
    /** A new client whose `PurchasesUpdatedListener` calls [onUpdate]. */
    fun create(onUpdate: (PlayUpdate) -> Unit): PlayClientPort
}

class PlayBillingGateway(
    private val factory: PlayClientFactory,
    private val packageName: String,
    private val log: (String) -> Unit = {},
    private val retryDelayMs: Long = 1_500,
    private val clock: () -> Long = System::currentTimeMillis,
) : BillingGateway {
    private val shared = MutableSharedFlow<PurchaseEvent>(extraBufferCapacity = 64)
    override val events: SharedFlow<PurchaseEvent> = shared

    private val lock = Mutex()
    @Volatile private var port: PlayClientPort? = null
    /** Set when the Play sheet is opened, cleared by the next answer of Play's listener: the connection is never ended while a sheet may still answer. */
    @Volatile private var sheetOpenedAt: Long = NEVER

    override suspend fun connect(): Boolean = lock.withLock {
        port?.takeIf { it.isReady() }?.let { return true }
        port?.end(); port = null
        val p = factory.create(::onUpdate)
        val code = retryOnce(retryDelayMs, { PlayMapping.classify(it).retryable }) { p.connect() }
        if (code == OK) { port = p; true } else { log(PlayMapping.logLine("connect", code)); p.end(); false }
    }

    /** The connected client, reconnecting once if the service went away; null when Play cannot be reached. */
    private suspend fun ready(): PlayClientPort? = if (port?.isReady() == true) port else if (connect()) port else null

    override suspend fun products(): List<StoreProduct>? {
        val ids = PayPlan.entries.map { PaySkus.productId(it) }
        val r = retryOnce(retryDelayMs, { PlayMapping.classify(it.code).retryable }) { ready()?.queryProducts(ids) ?: PlayQuery(SERVICE_DISCONNECTED, null) }
        if (r.code != OK || r.value == null) { log(PlayMapping.logLine("products", r.code)); return null }
        return PlayMapping.products(r.value)
    }

    override suspend fun owned(): List<OwnedPurchase>? {
        val r = retryOnce(retryDelayMs, { PlayMapping.classify(it.code).retryable }) { ready()?.queryPurchases() ?: PlayQuery(SERVICE_DISCONNECTED, null) }
        if (r.code != OK || r.value == null) { log(PlayMapping.logLine("owned", r.code)); return null }
        return PlayMapping.owned(r.value)
    }

    override suspend fun launch(request: PurchaseRequest): Boolean {
        val replaceProduct = if (request.mode != null) request.replaceProductId else null
        val mode = request.mode?.let { PlayMapping.replacementMode(it) }
        if (request.mode != null && replaceProduct == null) { log("billing launch: a plan change without the plan being replaced"); return false }
        sheetOpenedAt = clock()
        val answer = retryOnce(retryDelayMs, { PlayMapping.launchOutcome(it.code) == LaunchOutcome.Retry }) {
            ready()?.launch(PaySkus.productId(request.product.plan), request.product.offerToken, request.obfuscatedAccountId, replaceProduct, mode, if (replaceProduct != null) request.replaceToken else null) ?: PlayLaunch(SERVICE_DISCONNECTED)
        }
        val code = answer.code
        return when (PlayMapping.launchOutcome(code)) {
            LaunchOutcome.Started -> true
            LaunchOutcome.AlreadyOwned -> { sheetOpenedAt = NEVER; shared.tryEmit(PurchaseEvent.AlreadyOwned); true }   // the state machine turns it into a restore
            else -> { sheetOpenedAt = NEVER; log(PlayMapping.logLine("launch", code, answer.debug)); false }
        }
    }

    override fun manageUri(productId: String?): String = PlayMapping.manageUri(packageName, productId)

    /** Play's listener: every result of the sheet, and purchases made elsewhere or approved later. */
    private fun onUpdate(u: PlayUpdate) {
        sheetOpenedAt = NEVER
        val outcome = PlayMapping.classify(u.code)
        if (outcome != PlayOutcome.Ok && outcome != PlayOutcome.UserCancelled && outcome != PlayOutcome.AlreadyOwned) log(PlayMapping.logLine("purchases-updated", u.code, u.debug))
        PlayMapping.purchaseEvents(u.code, u.purchases).forEach { shared.tryEmit(it) }
    }

    /**
     * Ends the connection when the app is out of sight and no Play sheet can still answer (called on memory trim). The next [connect] opens a new one. False if it kept the connection.
     * A sheet that never answered for [SHEET_GRACE_MS] no longer counts.
     */
    fun releaseIfIdle(): Boolean {
        val opened = sheetOpenedAt
        if (opened != NEVER && clock() - opened < SHEET_GRACE_MS) return false
        if (!lock.tryLock()) return false
        try { port?.end(); port = null } finally { lock.unlock() }
        return true
    }

    private companion object {
        const val OK = com.android.billingclient.api.BillingClient.BillingResponseCode.OK
        const val SERVICE_DISCONNECTED = com.android.billingclient.api.BillingClient.BillingResponseCode.SERVICE_DISCONNECTED
        const val NEVER = Long.MIN_VALUE
        const val SHEET_GRACE_MS = 30 * 60_000L
    }
}
