package com.videomk.app.core

import kotlinx.coroutines.CancellationException
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.HttpUrl

/**
 * The pay server's Google Play routes (`POST /users/{me}/purchases/google/{prepare|verify}` on the pay address from `purchases.api_base`, R280). Same sign-in as every call. Never throws but for a
 * cancelled coroutine: every failure is a typed outcome. Nothing is logged: a purchase token is a bearer secret.
 */
class ApiPayApi(api: ApiClient, base: HttpUrl) : PayApi {
    private val c = api.forBase(base)

    override suspend fun prepare(): PrepareOutcome = try {
        val o = c.clips("POST", listOf("purchases", "google", "prepare"))
        val id = o.str("obfuscated_account_id")
        if (id.isNullOrBlank()) PrepareOutcome.Retry else {
            val cur = o.obj("current")
            PrepareOutcome.Ready(id, PayPlan.of(cur?.str("plan"))?.let { p -> PayInterval.ofServer(cur?.str("interval"))?.let { p to it } })
        }
    } catch (e: CancellationException) { throw e }
    catch (e: ClipRefusal) { when { e.http == 501 || e.code == "purchases_unavailable" -> PrepareOutcome.Off; e.code == "plan_managed_elsewhere" -> PrepareOutcome.Elsewhere; else -> PrepareOutcome.Retry } }
    catch (e: Exception) { PrepareOutcome.Retry }

    override suspend fun verify(token: String): VerifyOutcome = try {
        val o = c.clips("POST", listOf("purchases", "google", "verify"), buildJsonObject { put("purchase_token", token) })
        VerifyOutcome.Ok(o.str("result") ?: "verified", o.str("plan"))
    } catch (e: CancellationException) { throw e }
    catch (e: ClipRefusal) {
        when {
            e.http == 501 || e.code == "purchases_unavailable" -> VerifyOutcome.Off
            e.http == 429 || e.http >= 500 || e.code == "store_unavailable" || e.code == "rate_limited" -> VerifyOutcome.Retry
            else -> VerifyOutcome.Refused(e.code ?: "verification_failed")
        }
    } catch (e: Exception) { VerifyOutcome.Retry }
}
