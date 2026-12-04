package com.videomk.app.core

import com.videomk.app.R
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/*
 * R249: the server quote (docs/CREATE_QUOTE_AND_CREDITS_V2_2026-11-30.md). `POST /users/{me}/videos/quote` answers ONE price (`credits`), the time after the upload (`eta_seconds`), whether everything
 * fits the chosen length (`capacity`), the plan's limits (`issues`) and a signed `price_token` Create sends back. Everything here is plain Kotlin so every rule runs in JVM tests.
 * With `capabilities.quote` false (an older server) nothing in this file is used: the price is worked out on the phone as before.
 */

/** `capabilities.pricing`: how credits are counted. [creditScale] 1 is today's unit, 10 the x10 ledger. [quoteRequired]: the phone's own "one credit per started minute" would be wrong, so the number must come from the quote. */
data class PricingCaps(val model: String = "v1", val creditScale: Int = 1, val quoteRequired: Boolean = false, val quotePath: String = "videos/quote", val tokenTtlSeconds: Int = 600, val show: String = "credits") {
    companion object {
        fun fromJson(o: JsonObject?): PricingCaps? {
            o ?: return null
            return PricingCaps(
                model = o.str("model") ?: "v1", creditScale = (o.int("credit_scale") ?: 1).coerceAtLeast(1), quoteRequired = o.bool("quote_required") ?: false,
                quotePath = o.str("quote_path")?.trim('/')?.takeIf { it.isNotBlank() } ?: "videos/quote", tokenTtlSeconds = o.int("token_ttl_s") ?: 600, show = o.str("show") ?: "credits",
            )
        }
    }
}

/** `capacity` of the quote: what fits a video of the chosen length. [suggestedMinutes] is the smallest standard length longer than this one where everything fits (null: already fits, or none does). */
data class QuoteCapacity(val fitsAll: Boolean, val photosFit: Int, val clipsFit: Int, val wouldLeaveOut: Int, val suggestedMinutes: Double?)

/** One plan limit the quote reports instead of refusing (`issues[]`: the body Create would 403 with). */
data class QuoteIssue(val code: String, val message: String, val plan: String?, val requiresPlan: String?, val maxItems: Int?, val canUpgrade: Boolean) {
    val isPhotoLimit: Boolean get() = code.contains("photo")
}

data class QuoteLimits(val maxTotal: Int?, val plan: String?, val maxMinutes: Double?)

data class QuoteResult(
    val credits: Int, val balance: Int?, val enough: Boolean?, val unlimited: Boolean,
    val etaLowSeconds: Double?, val etaHighSeconds: Double?, val capacity: QuoteCapacity?, val limits: QuoteLimits?,
    val allowed: Boolean, val issues: List<QuoteIssue>, val notReady: Int, val priceToken: String?, val creditScale: Int, val model: String?, val minutes: Double?,
    /** R263: `eta_seconds.expected` (the server's p50 of the run after the upload); null from an older server. */
    val etaExpectedSeconds: Double? = null,
    /** R283: the length the server picked for `target_minutes: "auto"` (and why); null for a quote of a number of minutes. */
    val auto: AutoQuote? = null,
    /** R364: the server's plain line when a cut-out or split choice could not apply (`edit_note`, with `edit_fields_ignored` naming why); null otherwise. */
    val editNote: String? = null, val editFieldsIgnored: String? = null,
    /** Templates: the server's notes about the template (`template.notes`, e.g. `template_hard_kept`) and its one suggestion (`template_suggestion`: {template, rule, line}); null when there is none. */
    val template: TemplateRules.Answer? = null, val templateSuggestion: TemplateRules.Suggestion? = null,
    /** R408: what the server decided for the attached text (its mode, pages, words and the credits of its pages); empty when none was sent. */
    val documents: List<QuoteDocument> = emptyList(),
) {
    companion object {
        /** Null when the answer has no usable `credits` (the caller then falls back to the phone's own price). */
        fun fromJson(o: JsonObject): QuoteResult? {
            val credits = o.int("credits")?.takeIf { it >= 0 } ?: return null
            val cap = o.obj("capacity")?.let { c ->
                QuoteCapacity(c.bool("fits_all") ?: true, c.int("photos_fit") ?: 0, c.int("clips_fit") ?: 0, c.int("would_leave_out") ?: 0, c.num("suggested_minutes")?.takeIf { it > 0 })
            }
            val lim = o.obj("limits")?.let { QuoteLimits(it.int("max_total"), it.str("plan"), it.num("max_minutes")) }
            val issues = o.arr("issues")?.mapNotNull { e ->
                e.asObject()?.let { i -> i.str("code")?.let { code -> QuoteIssue(code, i.str("message").orEmpty(), i.str("plan"), i.str("requires_plan"), i.obj("limit")?.int("max_items") ?: i.obj("limit")?.int("photos_per_video") ?: i.obj("limit")?.int("max"), i.bool("can_upgrade") ?: false) } }
            } ?: emptyList()
            val eta = o.obj("eta_seconds")
            return QuoteResult(
                credits = credits, balance = o.int("balance"), enough = o.bool("enough"), unlimited = o.bool("unlimited") ?: false,
                etaLowSeconds = eta?.num("low"), etaHighSeconds = eta?.num("high"), etaExpectedSeconds = eta?.num("expected")?.takeIf { it > 0 }, capacity = cap, limits = lim,
                allowed = o.bool("allowed") ?: issues.isEmpty(), issues = issues, notReady = o.obj("attachments")?.arr("not_ready")?.size ?: 0,
                priceToken = o.str("price_token")?.takeIf { it.isNotBlank() }, creditScale = (o.int("credit_scale") ?: 1).coerceAtLeast(1), model = o.str("model"), minutes = o.num("minutes"), auto = AutoQuote.fromJson(o.obj("auto")),
                editNote = (o.str("edit_note") ?: o.str("note"))?.trim()?.takeIf { it.isNotEmpty() }, editFieldsIgnored = o.str("edit_fields_ignored")?.takeIf { it.isNotBlank() },
                template = TemplateRules.answer(o.obj("template")), templateSuggestion = TemplateRules.suggestion(o.obj("template_suggestion")),
                documents = QuoteDocument.fromJson(o),
            )
        }
    }
}

/**
 * What the quote is asked: the length, the resolution, the look (for the time only) and the attachments. Items the phone has not finished uploading are DECLARED (a count of photos and the length of each video);
 * the person's My media items and the phone's READY clips go by id. Equal inputs are the same question (a change of nothing asks nothing).
 */
data class QuoteInputs(
    val minutes: Double, val resolution: String, val style: String? = null,
    val libraryIds: List<String> = emptyList(), val libraryChoices: Map<String, LibraryChoice> = emptyMap(), val clipIds: List<String> = emptyList(),
    val declaredPhotos: Int = 0, val declaredVideos: List<Double> = emptyList(),
    /** R283: ask for the Auto length (`target_minutes: "auto"`); [prompt] is the request text, which can name a length ("a 2 minute video"). [minutes] is then only the fallback shown until the answer is in. */
    val auto: Boolean = false, val prompt: String? = null,
    /** R333: `cold_open: true` only when the toggle is on. */
    val coldOpen: Boolean = false,
    /** R364: the person's cut-out (key|person; off sends nothing) and the split layout, top-level, so the price and the token bind to the choice. */
    val cutout: String = "off", val split: Boolean = false,
    /** R378 / R388 / R392: "Polish my voice", "Trim pauses and fillers" and "Soften skin": `"on"` only when chosen (free: no price line, but the price token binds to the choice). */
    val polish: Boolean = false, val tighten: Boolean = false, val soften: Boolean = false,
    /** R341: `motion_style: "dynamic"` (or `reduced_motion: true` instead, on a phone that reduces motion): top-level, so the price token binds to the choice (the price does not change). */
    val motionDynamic: Boolean = false, val motionReduced: Boolean = false,
    /** Templates: the template and the governed fields as the options hold them; the body keeps the touched ones and adds `template`, so the quote expands exactly as Create will (same price token). */
    val template: TemplateChoice? = null, val templateFields: JsonObject = JsonObject(emptyMap()),
    /** R408: the attached text as the typed `documents` field (the server prices its pages and resolves its mode; the words steer the mode, so the prompt goes with it). */
    val documents: List<DocRef> = emptyList(),
    /** Slice 7 / R475: `script_mode` (the price follows the text) and `web_address` (with its `documents` entry). Null: not sent. */
    val scriptMode: String? = null, val webAddress: String? = null,
) {
    fun toJson(): JsonObject = TemplateRules.shape(plainJson(), template, templateFields)

    private fun plainJson(): JsonObject = buildJsonObject {
        if (auto) put("target_minutes", "auto") else put("target_minutes", minutes)
        put("resolution", resolution)
        if (auto || documents.isNotEmpty()) prompt?.trim()?.takeIf { it.isNotEmpty() }?.let { put("prompt", it.take(Brief.maxLength)) }
        if (documents.isNotEmpty()) put("documents", DocRef.list(documents))
        scriptMode?.let { put("script_mode", it) }
        if (documents.isNotEmpty()) webAddress?.let { put("web_address", it) }
        style?.let { put("style", it) }
        if (coldOpen) put("cold_open", true)
        V2Rules.putEditFields(this, cutout, split)
        V2Rules.putFlags(this, polish, tighten, soften)
        V2Rules.putMotion(this, motionDynamic, motionReduced)
        if (libraryIds.isNotEmpty()) put("library_media", LibraryMediaRequests.json(libraryIds, libraryChoices))
        if (clipIds.isNotEmpty()) put("video_assets", ClipRequests.assetsJson(clipIds))
        if (declaredPhotos > 0 || declaredVideos.isNotEmpty()) put("declared", buildJsonObject {
            put("photos", declaredPhotos)
            put("videos", JsonArray(declaredVideos.map { JsonPrimitive(Math.round(it * 10) / 10.0) }))
        })
    }
}

/** The one question the quote can fail with that the app words itself. */
class QuoteUnavailable : Exception()

object QuoteRules {
    /** The request: the quote is for the options as Create would send them ([OptionsRules.forRequest] has already removed what does not apply). */
    fun inputs(
        options: CreateOptions, libraryIds: List<String>, libraryChoices: Map<String, LibraryChoice>, readyClipIds: List<String>,
        phonePhotos: Int, libraryPhotosAreInIds: Boolean = true, pendingVideoSeconds: List<Double?>, usedSeconds: Int,
        /** R253: whole phone videos still going up: declared with their REAL length (the server understands them, so the quote counts their source minutes), never cut to the used seconds. */
        pendingWholeSeconds: List<Double?> = emptyList(),
    ): QuoteInputs = QuoteInputs(
        minutes = options.minutes, resolution = options.resolution, coldOpen = options.coldOpen, cutout = options.v2.cutout, split = options.v2.split,
        polish = options.v2.polish, tighten = options.v2.tighten, soften = options.v2.soften, motionDynamic = options.v2.motionDynamic, motionReduced = options.v2.motionReduced, documents = options.documents, scriptMode = options.scriptMode, webAddress = options.webAddress, template = options.template, templateFields = if (options.template != null) TemplateRules.fieldsOf(options) else JsonObject(emptyMap()),
        style = options.style.takeIf { it != "auto" && options.lookChoice.isAuto },
        libraryIds = libraryIds, libraryChoices = libraryChoices.filterKeys { it in libraryIds }, clipIds = readyClipIds,
        declaredPhotos = phonePhotos, declaredVideos = pendingVideoSeconds.map { s -> minOf(s ?: usedSeconds.toDouble(), usedSeconds.toDouble()).coerceAtLeast(0.0) } + pendingWholeSeconds.map { s -> (s ?: usedSeconds.toDouble()).coerceAtLeast(0.0) },
    )

    /** The server's quote is the price here: `capabilities.quote` says it exists. */
    fun on(caps: Capabilities): Boolean = caps.quote

    /** What the price on Create is and how it was got. */
    data class Price(val credits: Int?, val fromServer: Boolean, val pending: Boolean, val needsRetry: Boolean, val result: QuoteResult?) {
        /** Create can be tapped: not while a required price cannot be had. */
        val blocksCreate: Boolean get() = needsRetry
    }

    /**
     * ONE price. Quote off: the phone's own number. Quote on: the server's number; while the first answer is on its way a server that needs the quote ([PricingCaps.quoteRequired]) shows "..." and one that
     * does not shows the local number (v1: the same number, so nothing flickers); a failed quote falls back to the local number silently, and only a required one shows the honest retry line.
     */
    fun price(caps: Capabilities, view: QuoteView, local: Int): Price {
        if (!on(caps)) return Price(local, fromServer = false, pending = false, needsRetry = false, result = null)
        val required = caps.pricing?.quoteRequired == true
        val r = view.result
        return when {
            r != null && !view.failed -> Price(r.credits, true, pending = view.loading, needsRetry = false, result = r)
            view.failed -> if (required) Price(null, false, false, needsRetry = true, result = null) else Price(local, false, false, false, null)
            required -> Price(null, false, pending = true, needsRetry = false, result = null)
            else -> Price(local, false, pending = view.loading, needsRetry = false, result = null)
        }
    }

    /** Whether the balance covers the price: the server's own `enough` while its answer is current, else the phone's wallet. Null when unknown (nothing is said). */
    fun enough(price: Price, localBalance: Int?, localCredits: Int?): Boolean? {
        val r = price.result
        if (price.fromServer && r != null) return r.enough ?: r.balance?.let { it >= r.credits } ?: localBalance?.let { localCredits != null && it >= localCredits }
        return if (localBalance == null || localCredits == null) null else localBalance >= localCredits
    }

    // ---- the time line (spec 3.9)

    /** Seconds the line is made from: the server's `expected` (R263, its own rounding of the whole run), else `eta.high` as before; never the optimistic end. */
    fun etaSeconds(price: Price): Double? = price.result?.let { it.etaExpectedSeconds ?: it.etaHighSeconds }

    // ---- more than fits (spec 3.10)

    sealed interface Fit {
        data object None : Fit
        /** "That's a lot for 2 min. Some won't make it in." with [useMinutes] as the one tap (null when no standard length holds everything). */
        data class TooMuch(val forMinutes: Double, val useMinutes: Double?) : Fit
    }

    /**
     * The one calm fit line: only when the server says some would be left out, never when a length does not exist for the plan, once per length choice ([dismissedFor] is the length it was dismissed at).
     * The suggestion is the server's `suggested_minutes`, kept only when this plan makes that length ([lengthAllowed]).
     */
    fun fit(price: Price, minutes: Double, dismissedFor: Double?, lengthAllowed: (Double) -> Boolean): Fit {
        val cap = price.result?.capacity ?: return Fit.None
        if (cap.wouldLeaveOut <= 0 || cap.fitsAll) return Fit.None
        if (dismissedFor != null && Math.abs(dismissedFor - minutes) < 1e-9) return Fit.None
        return Fit.TooMuch(minutes, cap.suggestedMinutes?.takeIf { lengthAllowed(it) })
    }

    // ---- limits (spec 3.11)

    sealed interface Limit {
        data object None : Limit
        /** The plan allows [max] photos and videos in one video: "Your Free plan allows 30 in one video." */
        data class PlanItems(val plan: String, val max: Int, val canUpgrade: Boolean, val requiresPlan: String? = null) : Limit
        /** Any other plan limit, in the server's own words (length, resolution). */
        data class Message(val text: String, val canUpgrade: Boolean, val code: String? = null, val requiresPlan: String? = null) : Limit
        /** "You need 12 credits and have 5." */
        data class Credits(val needed: Int, val have: Int) : Limit
    }

    /** At most one limit line, in priority order: the plan's item count, another plan limit, the balance. A limit never blocks Create here (the server decides at Create). */
    fun limit(price: Price, balanceLocal: Int?): Limit {
        val r = price.result
        if (price.fromServer && r != null) {
            r.issues.firstOrNull { it.isPhotoLimit }?.let { i -> val max = i.maxItems ?: r.limits?.maxTotal; if (max != null) return Limit.PlanItems(i.plan ?: r.limits?.plan.orEmpty(), max, i.canUpgrade, i.requiresPlan) }
            r.issues.firstOrNull { it.message.isNotBlank() }?.let { return Limit.Message(it.message, it.canUpgrade, it.code, it.requiresPlan) }
            if (r.enough == false || (r.enough == null && r.balance != null && r.balance < r.credits)) return Limit.Credits(r.credits, r.balance ?: balanceLocal ?: 0)
        }
        return Limit.None
    }

    /** R543: the plan limit as an upgrade reason (null for no limit or a balance that is short: that one is about credits, not the plan). The lowest plan is the server's `requires_plan`, else its `locked` list. */
    fun upgradeReason(l: Limit, plan: PlanInfo?): UpgradeReason? = when (l) {
        is Limit.PlanItems -> UpgradeNudge.reasonFor(LimitKind.Photos, plan, number = l.max, requiresPlan = l.requiresPlan)
        is Limit.Message -> LimitKind.of(l.code).let { k -> UpgradeNudge.reasonFor(k, plan, requiresPlan = l.requiresPlan) }
        else -> null
    }

    fun limitText(l: Limit): String? = when (l) {
        Limit.None -> null
        is Limit.PlanItems -> Txt.s(R.string.cx_cap_plan, l.plan.replaceFirstChar { it.uppercase() }, l.max)
        is Limit.Message -> l.text
        is Limit.Credits -> Txt.s(R.string.cx_need_credits, l.needed, l.have)
    }

    /** "That's a lot for 2 min. Some won't make it in." */
    fun fitText(f: Fit.TooMuch): String = Txt.s(R.string.cx_fit, Lengths.short(f.forMinutes))
    fun fitUseLabel(minutes: Double): String = Txt.s(R.string.cx_fit_use, Lengths.short(minutes))

    // ---- credits text that follows the ledger (spec: no hard-coded "1 credit per minute")

    /** What "How credits work" says on Create: the known sentence for today's ledger, the same with the credit scale for a scaled v1 ledger, one sentence for a v2 server (the price depends on what is attached). */
    sealed interface Explainer {
        data object Standard : Explainer
        data class Scaled(val scale: Int) : Explainer
        data object PerAttachment : Explainer
    }

    fun explainer(p: PricingCaps?): Explainer = when {
        p == null -> Explainer.Standard
        p.model != "v1" -> Explainer.PerAttachment
        p.creditScale > 1 -> Explainer.Scaled(p.creditScale)
        else -> Explainer.Standard
    }

    /** The per-length price of the length menu: the phone's own number times the credit scale; hidden (null) for a v2 server with something attached (the real price is on Create). */
    fun lengthRowCredits(caps: Capabilities, localCredits: Int, attached: Boolean): Int? {
        val p = caps.pricing ?: return localCredits
        if (p.model != "v1" && attached) return null
        return localCredits * p.creditScale
    }
}

/** What the screen sees of the quote: the last good answer (kept while the next one is on its way), whether one is on its way, and whether the last try failed. */
data class QuoteView(val result: QuoteResult? = null, val loading: Boolean = false, val failed: Boolean = false)
