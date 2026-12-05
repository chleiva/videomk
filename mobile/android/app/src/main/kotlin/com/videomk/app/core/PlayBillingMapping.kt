package com.videomk.app.core

import com.android.billingclient.api.BillingClient.BillingResponseCode
import com.android.billingclient.api.BillingFlowParams.ProductDetailsParams.SubscriptionProductReplacementParams
import com.android.billingclient.api.ProductDetails.RecurrenceMode
import com.android.billingclient.api.Purchase.PurchaseState
import kotlinx.coroutines.delay

/*
 * The pure half of the real Play gateway (R280, docs/PAYMENTS_SLICE2_2026-11-30.md section 7).
 *
 * The Play Billing Library's `ProductDetails`, `Purchase` and `BillingResult` cannot be built on the JVM (their constructors are package private and read JSON through org.json), so the thin
 * adapter (PlayBillingAndroid.kt) copies what we need into the plain data classes below and everything that DECIDES something lives here: which offer is the price we show, what a response code
 * means, which replacement mode a plan change gets, when to retry. Only compile-time constants of the library (response codes, purchase states, replacement modes) are used, so these
 * functions run in plain unit tests without Play.
 */

/** One pricing phase of an offer, as Play reports it. */
data class PlayPhase(val formattedPrice: String, val priceMicros: Long, val currency: String, val billingPeriod: String, val recurrenceMode: Int)

/** One offer of a subscription (`SubscriptionOfferDetails`): [offerId] is null for the base offer of a base plan (no free trial, no intro price). */
data class PlayOffer(val basePlanId: String, val offerId: String?, val offerToken: String, val phases: List<PlayPhase>)

data class PlayProductInfo(val productId: String, val offers: List<PlayOffer>)

/** A `Purchase` reduced to what the app uses. The token is never logged and never leaves the app except to our own server. */
data class PlayPurchaseInfo(val token: String, val products: List<String>, val state: Int, val suspended: Boolean = false)

/** Result of a query call: Play's response code and the data when the code is OK. */
data class PlayQuery<T>(val code: Int, val value: T?)

/** What `PurchasesUpdatedListener` was told. [purchases] is null when Play sent none. */
data class PlayUpdate(val code: Int, val purchases: List<PlayPurchaseInfo>?, val debug: String = "")

/** What `launchBillingFlow` answered: the response code and Play's debug message (logged only after [PlayMapping.safeDebug]). */
data class PlayLaunch(val code: Int, val debug: String = "")

/** What an operation's response code means for the app. */
enum class PlayOutcome(val reason: String, val retryable: Boolean = false) {
    Ok("ok"),
    UserCancelled("user_cancelled"),
    AlreadyOwned("already_owned"),
    /** Play billing cannot be used here at all (no Play Store, a restricted profile, an old Play Store): never retried. */
    BillingUnavailable("billing_unavailable"),
    FeatureNotSupported("feature_not_supported"),
    /** The Play service is not there right now: disconnected, timed out or busy. One retry is worth it. */
    ServiceDown("service_unavailable", retryable = true),
    NetworkError("network_error", retryable = true),
    ItemUnavailable("item_unavailable"),
    ItemNotOwned("item_not_owned"),
    /** Our request was wrong (a product that does not exist, bad parameters): a bug to fix, never retried and never shown as anything but "try again". */
    DeveloperError("developer_error"),
    Error("error"),
    Unknown("unknown_code"),
}

/** How `launchBillingFlow` answered. */
enum class LaunchOutcome { Started, AlreadyOwned, Retry, Failed }

object PlayMapping {
    /** The base plans we sell, in the order we show them. */
    private val BASE_PLAN_PERIOD = mapOf(PayInterval.Monthly to "P1M", PayInterval.Yearly to "P1Y")

    fun classify(code: Int): PlayOutcome = when (code) {
        BillingResponseCode.OK -> PlayOutcome.Ok
        BillingResponseCode.USER_CANCELED -> PlayOutcome.UserCancelled
        BillingResponseCode.ITEM_ALREADY_OWNED -> PlayOutcome.AlreadyOwned
        BillingResponseCode.BILLING_UNAVAILABLE -> PlayOutcome.BillingUnavailable
        BillingResponseCode.FEATURE_NOT_SUPPORTED -> PlayOutcome.FeatureNotSupported
        BillingResponseCode.SERVICE_DISCONNECTED, BillingResponseCode.SERVICE_UNAVAILABLE, BillingResponseCode.SERVICE_TIMEOUT -> PlayOutcome.ServiceDown
        BillingResponseCode.NETWORK_ERROR -> PlayOutcome.NetworkError
        BillingResponseCode.ITEM_UNAVAILABLE -> PlayOutcome.ItemUnavailable
        BillingResponseCode.ITEM_NOT_OWNED -> PlayOutcome.ItemNotOwned
        BillingResponseCode.DEVELOPER_ERROR -> PlayOutcome.DeveloperError
        BillingResponseCode.ERROR -> PlayOutcome.Error
        else -> PlayOutcome.Unknown
    }

    /** The one line the log gets for a failed call: the operation, the outcome and Play's debug message with anything token-like removed. Never a token or an account id. */
    fun logLine(operation: String, code: Int, debug: String = ""): String =
        "billing $operation: ${classify(code).reason} ($code)" + safeDebug(debug).let { if (it.isEmpty()) "" else " debug=\"$it\"" }

    /** Play's debug message made safe to log (R546): any run of 24 or more token-like characters (a purchase token, an account id) becomes "[x]", white space is squeezed, 200 characters at most. */
    fun safeDebug(debug: String): String = debug.replace(Regex("[A-Za-z0-9._\\-]{24,}"), "[x]").replace(Regex("\\s+"), " ").trim().take(200)

    /**
     * The price we show for a base plan: from the offer's recurring phase (the one that repeats for ever), never from an intro or trial phase. Null when the offer has no such phase or Play's
     * numbers are unusable: a price that cannot be read is not shown, it is never guessed.
     */
    fun recurringPhase(offer: PlayOffer): PlayPhase? = offer.phases.lastOrNull { it.recurrenceMode == RecurrenceMode.INFINITE_RECURRING }
        ?.takeIf { it.formattedPrice.isNotBlank() && it.priceMicros > 0 && it.currency.isNotBlank() }

    /**
     * `StoreProduct`s from Play's product details: subscriptions `videomk_pro` and `videomk_max`, base plans `monthly` and `yearly`, the BASE offer only (no offer id: a trial or intro offer is
     * never sold in the app at launch). The base plan's period must be the one its name says (a monthly plan priced for a year would show a wrong price). Anything else Play returned is ignored;
     * the same product twice keeps the first. Order: Pro monthly, Pro yearly, Max monthly, Max yearly.
     */
    fun products(infos: List<PlayProductInfo>): List<StoreProduct> {
        val out = LinkedHashMap<Pair<PayPlan, PayInterval>, StoreProduct>()
        for (plan in PayPlan.entries) for (interval in PayInterval.entries) {
            val offer = infos.asSequence().filter { it.productId == PaySkus.productId(plan) }.flatMap { it.offers.asSequence() }
                .firstOrNull { it.basePlanId == interval.basePlan && it.offerId == null && it.offerToken.isNotBlank() && recurringPhase(it)?.billingPeriod == BASE_PLAN_PERIOD[interval] } ?: continue
            val phase = recurringPhase(offer) ?: continue
            out[plan to interval] = StoreProduct(plan, interval, phase.formattedPrice, phase.priceMicros, phase.currency, offer.offerToken)
        }
        return out.values.toList()
    }

    /** `OwnedPurchase`s from `queryPurchasesAsync`: only purchases that hold something (a suspended one grants nothing); the product is the first of ours. */
    fun owned(purchases: List<PlayPurchaseInfo>): List<OwnedPurchase> = purchases.mapNotNull { p ->
        val pending = p.state == PurchaseState.PENDING
        if (p.token.isBlank() || p.suspended || (p.state != PurchaseState.PURCHASED && !pending)) null
        else OwnedPurchase(p.token, p.products.firstOrNull { PaySkus.plan(it) != null } ?: p.products.firstOrNull().orEmpty(), pending)
    }

    /**
     * What `onPurchasesUpdated` means for the state machine. OK with purchases: paid ones are `Purchased` (the server decides what they are worth; the app never acknowledges), pending ones are
     * `Pending`. OK with nothing, or only states we do not know, says nothing at all. A cancel is `Cancelled`, "already owned" is `AlreadyOwned` (a restore), every other code is `Failed` with
     * the outcome's name as reason (never shown, only logged).
     */
    fun purchaseEvents(code: Int, purchases: List<PlayPurchaseInfo>?): List<PurchaseEvent> = when (val outcome = classify(code)) {
        PlayOutcome.Ok -> {
            val items = owned(purchases.orEmpty())
            listOfNotNull(items.filter { !it.pending }.takeIf { it.isNotEmpty() }?.let { PurchaseEvent.Purchased(it) }, items.filter { it.pending }.takeIf { it.isNotEmpty() }?.let { PurchaseEvent.Pending(it) })
        }
        PlayOutcome.UserCancelled -> listOf(PurchaseEvent.Cancelled)
        PlayOutcome.AlreadyOwned -> listOf(PurchaseEvent.AlreadyOwned)
        else -> listOf(PurchaseEvent.Failed(outcome.reason))
    }

    fun launchOutcome(code: Int): LaunchOutcome = when (val o = classify(code)) {
        PlayOutcome.Ok -> LaunchOutcome.Started
        PlayOutcome.AlreadyOwned -> LaunchOutcome.AlreadyOwned
        else -> if (o.retryable) LaunchOutcome.Retry else LaunchOutcome.Failed
    }

    /**
     * Replacement mode of a plan change, in the numbers of `SubscriptionProductReplacementParams.ReplacementMode` (the non-deprecated way). A higher plan, or monthly to yearly, is charged the
     * prorated difference at once; a lower plan waits for the renewal. CAUTION: the older `SubscriptionUpdateParams.ReplacementMode` has DIFFERENT numbers for the same names (CHARGE_FULL_PRICE
     * 5 and DEFERRED 6 there, 4 and 5 here): never mix the two sets.
     */
    fun replacementMode(mode: ReplaceMode): Int = when (mode) {
        ReplaceMode.UpgradeNow -> SubscriptionProductReplacementParams.ReplacementMode.CHARGE_PRORATED_PRICE
        ReplaceMode.AtRenewal -> SubscriptionProductReplacementParams.ReplacementMode.DEFERRED
    }

    fun manageUri(packageName: String, productId: String?): String =
        if (productId.isNullOrBlank()) "https://play.google.com/store/account/subscriptions" else "https://play.google.com/store/account/subscriptions?sku=$productId&package=$packageName"
}

/** Runs [block]; when [shouldRetry] says the answer is a passing failure, waits [delayMs] and runs it ONCE more. Bounded on purpose: a paid call never loops. */
suspend fun <T> retryOnce(delayMs: Long, shouldRetry: (T) -> Boolean, block: suspend () -> T): T {
    val first = block()
    if (!shouldRetry(first)) return first
    delay(delayMs)
    return block()
}
