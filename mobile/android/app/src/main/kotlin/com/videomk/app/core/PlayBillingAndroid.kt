package com.videomk.app.core

import android.app.Activity
import android.app.Application
import android.content.ComponentCallbacks2
import android.content.Context
import android.content.res.Configuration
import android.os.Bundle
import android.util.Log
import com.android.billingclient.api.BillingClient
import com.android.billingclient.api.BillingClient.BillingResponseCode
import com.android.billingclient.api.BillingClientStateListener
import com.android.billingclient.api.BillingFlowParams
import com.android.billingclient.api.BillingResult
import com.android.billingclient.api.PendingPurchasesParams
import com.android.billingclient.api.ProductDetails
import com.android.billingclient.api.Purchase
import com.android.billingclient.api.QueryProductDetailsParams
import com.android.billingclient.api.QueryPurchasesParams
import com.android.billingclient.api.queryProductDetails
import com.android.billingclient.api.queryPurchasesAsync
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import java.lang.ref.WeakReference
import java.util.concurrent.ConcurrentHashMap
import kotlin.coroutines.resume

/*
 * The thin, untestable half of the real gateway: the only code that touches Play Billing Library 9.1.0 classes with behaviour. Everything it returns is copied into plain data (PlayBillingMapping.kt)
 * at once. Nothing here acknowledges or consumes a purchase, and nothing logs a token or an account id (a debug message is logged with token-like runs removed).
 */

/** The Activity in front, held WEAKLY (cleared when it pauses): `launchBillingFlow` is the only call that needs one, and the gateway must never keep an Activity alive. */
class ForegroundActivity(app: Application) : Application.ActivityLifecycleCallbacks {
    private var ref: WeakReference<Activity>? = null
    init { app.registerActivityLifecycleCallbacks(this) }
    fun current(): Activity? = ref?.get()?.takeIf { !it.isFinishing && !it.isDestroyed }
    override fun onActivityResumed(activity: Activity) { ref = WeakReference(activity) }
    override fun onActivityPaused(activity: Activity) { if (ref?.get() === activity) ref = null }
    override fun onActivityCreated(activity: Activity, savedInstanceState: Bundle?) {}
    override fun onActivityStarted(activity: Activity) {}
    override fun onActivityStopped(activity: Activity) {}
    override fun onActivitySaveInstanceState(activity: Activity, outState: Bundle) {}
    override fun onActivityDestroyed(activity: Activity) { if (ref?.get() === activity) ref = null }
}

class RealPlayClient(context: Context, private val foreground: () -> Activity?, onUpdate: (PlayUpdate) -> Unit) : PlayClientPort {
    /** The product details of the last query: `launchBillingFlow` needs the library's own objects, not our copies. */
    private val details = ConcurrentHashMap<String, ProductDetails>()

    private val client: BillingClient = BillingClient.newBuilder(context.applicationContext)
        .setListener { result, purchases -> onUpdate(PlayUpdate(result.responseCode, purchases?.map { it.toInfo() }, result.debugMessage)) }
        // 9.1.0: build() throws unless one-time products are enabled, even though we sell subscriptions only; prepaid plans stay off
        .enablePendingPurchases(PendingPurchasesParams.newBuilder().enableOneTimeProducts().build())
        .enableAutoServiceReconnection()
        .build()

    override suspend fun connect(): Int = suspendCancellableCoroutine { cont ->
        client.startConnection(object : BillingClientStateListener {
            // with automatic reconnection this fires again after a reconnect: only the first answer resumes
            override fun onBillingSetupFinished(result: BillingResult) { if (cont.isActive) cont.resume(result.responseCode) }
            override fun onBillingServiceDisconnected() { if (cont.isActive) cont.resume(BillingResponseCode.SERVICE_DISCONNECTED) }
        })
    }

    override fun isReady(): Boolean = client.isReady

    override suspend fun queryProducts(productIds: List<String>): PlayQuery<List<PlayProductInfo>> = guarded {
        val products = productIds.map { QueryProductDetailsParams.Product.newBuilder().setProductId(it).setProductType(BillingClient.ProductType.SUBS).build() }
        // 9.1.0: the ktx call answers ProductDetailsResult(billingResult, productDetailsList); products Play could not fetch are not reported there
        val r = client.queryProductDetails(QueryProductDetailsParams.newBuilder().setProductList(products).build())
        val list = r.productDetailsList.orEmpty()
        details.clear(); list.forEach { details[it.productId] = it }
        PlayQuery(r.billingResult.responseCode, list.map { it.toInfo() })
    }

    override suspend fun queryPurchases(): PlayQuery<List<PlayPurchaseInfo>> = guarded {
        val r = client.queryPurchasesAsync(QueryPurchasesParams.newBuilder().setProductType(BillingClient.ProductType.SUBS).build())
        PlayQuery(r.billingResult.responseCode, r.purchasesList.map { it.toInfo() })
    }

    override suspend fun launch(productId: String, offerToken: String, obfuscatedAccountId: String, replaceProductId: String?, replacementMode: Int?, oldPurchaseToken: String?): PlayLaunch = withContext(Dispatchers.Main.immediate) {
        val d = details[productId] ?: return@withContext PlayLaunch(BillingResponseCode.ITEM_UNAVAILABLE)
        val activity = foreground() ?: return@withContext PlayLaunch(BillingResponseCode.ERROR)   // nothing in front: the screen says "try again"
        val product = BillingFlowParams.ProductDetailsParams.newBuilder().setProductDetails(d).setOfferToken(offerToken).apply {
            if (replaceProductId != null && replacementMode != null) {
                // the current (not deprecated) way to replace a subscription: by the product being replaced; works for another product (Pro to Max) and for another base plan of the same product
                setSubscriptionProductReplacementParams(BillingFlowParams.ProductDetailsParams.SubscriptionProductReplacementParams.newBuilder().setOldProductId(replaceProductId).setReplacementMode(replacementMode).build())
            }
        }.build()
        val flow = BillingFlowParams.newBuilder().setProductDetailsParamsList(listOf(product)).setObfuscatedAccountId(obfuscatedAccountId).apply {
            // Google's doc (Upgrade, downgrade, or change subscriptions): the purchase-level params carry the old token even when the product-level replacement params are used (R546)
            if (replaceProductId != null && !oldPurchaseToken.isNullOrBlank()) setSubscriptionUpdateParams(BillingFlowParams.SubscriptionUpdateParams.newBuilder().setOldPurchaseToken(oldPurchaseToken).build())
        }.build()
        val r = client.launchBillingFlow(activity, flow)
        PlayLaunch(r.responseCode, r.debugMessage)
    }

    override fun end() { runCatching { client.endConnection() }; details.clear() }

    /** A throw from the library becomes a plain error answer (never the message: it could quote a token). */
    private suspend fun <T> guarded(block: suspend () -> PlayQuery<T>): PlayQuery<T> = try { block() } catch (c: CancellationException) { throw c } catch (_: Exception) { PlayQuery(BillingResponseCode.ERROR, null) }

    private fun ProductDetails.toInfo() = PlayProductInfo(productId, subscriptionOfferDetails.orEmpty().map { o ->
        PlayOffer(o.basePlanId, o.offerId, o.offerToken, o.pricingPhases.pricingPhaseList.map { PlayPhase(it.formattedPrice, it.priceAmountMicros, it.priceCurrencyCode, it.billingPeriod, it.recurrenceMode) })
    })

    private fun Purchase.toInfo() = PlayPurchaseInfo(purchaseToken, products, purchaseState, isSuspended)
}

/**
 * The gateway the app uses. Cheap to create (nothing connects until the plans sheet or the quiet check asks), so with `purchases.google` off it is never even built. Registers one memory callback
 * that ends the connection when the app is out of sight and no Play sheet is open.
 */
fun createPlayBillingGateway(context: Context, foreground: ForegroundActivity): PlayBillingGateway {
    val app = context.applicationContext as Application
    val gateway = PlayBillingGateway(
        factory = { onUpdate -> RealPlayClient(app, foreground::current, onUpdate) },
        packageName = app.packageName,
        log = { Log.w("PlayBilling", it) },
    )
    app.registerComponentCallbacks(object : ComponentCallbacks2 {
        override fun onTrimMemory(level: Int) { if (level >= ComponentCallbacks2.TRIM_MEMORY_UI_HIDDEN) gateway.releaseIfIdle() }
        override fun onConfigurationChanged(newConfig: Configuration) {}
        @Deprecated("Deprecated in Java") override fun onLowMemory() {}
    })
    return gateway
}
