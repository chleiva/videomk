package com.videomk.app.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import com.videomk.app.R

/** `GET /users/{id}/capabilities` (docs/CREATE_API.md): what the app may offer. Absent endpoint means [FALLBACK]. */
data class AspectInfo(val id: String, val label: String, val ready: Boolean, val beta: Boolean)
/** [multiplier]: what it costs relative to 1080p (3 for 4K). [available] false with [requiresPlan]: listed but locked for this account's plan (the tile shows the plan's name). */
data class ResolutionInfo(val id: String, val label: String, val multiplier: Int = 1, val available: Boolean = true, val requiresPlan: String? = null)

/** A scene style the server offers (`looks.style.options`): Auto, Illustrated, Real, Whiteboard... Labels and notes arrive in the app language. */
data class StyleOption(val id: String, val label: String, val note: String? = null, val available: Boolean = true)
/** A background the person can ask for in words (`looks.backgrounds.ask`): [say] is appended to the description. */
/** [theme]: the Colors this 3D background needs (`midnight`, `paper`, `sunrise`); null fits any (R197). */
data class BackgroundWish(val id: String, val label: String, val say: String, val theme: String? = null)
/** Present only when the server lists `looks`: an older server offers no style choice at all. */
data class LooksCaps(val styles: List<StyleOption>, val defaultStyle: String = "auto", val wishes: List<BackgroundWish> = emptyList()) {
    /** There is a real choice to show: at least two styles the account can pick. */
    val hasStyleChoice: Boolean get() = styles.count { it.available } > 1
    fun style(id: String) = styles.firstOrNull { it.id == id }

    companion object {
        fun fromJson(o: JsonObject?): LooksCaps? {
            o ?: return null
            val st = o.obj("style")
            val styles = st?.arr("options")?.mapNotNull { e -> e.asObject()?.let { x -> x.str("id")?.let { StyleOption(it, x.str("label")?.takeIf { l -> l.isNotBlank() } ?: it, x.str("note")?.takeIf { n -> n.isNotBlank() }, x.bool("available") ?: true) } } } ?: emptyList()
            val wishes = o.obj("backgrounds")?.arr("ask")?.mapNotNull { e -> e.asObject()?.let { x -> val id = x.str("id"); val say = x.str("say"); if (id == null || say.isNullOrBlank()) null else BackgroundWish(id, x.str("label")?.takeIf { l -> l.isNotBlank() } ?: say, say, x.str("theme")?.takeIf { t -> t.isNotBlank() }) } } ?: emptyList()
            if (styles.isEmpty() && wishes.isEmpty()) return null
            return LooksCaps(styles, st?.str("default") ?: "auto", wishes)
        }
    }
}

/** One watermark choice (`watermark.modes[]`, `watermark.presences[]`). */
data class WatermarkChoice(val id: String, val label: String, val available: Boolean = true, val note: String? = null, val requiresPlan: String? = null)
/**
 * The watermark as this account may set it (docs/WATERMARK.md section 8). [forced]: every video carries the mark and nothing can be chosen (a Free account): the row is a
 * fixed value with [forcedNote] under it and nothing is sent. Otherwise the modes and, for the product's own mark, the presence ("Always visible", "Now and then").
 */
data class WatermarkCaps(val forced: Boolean, val forcedNote: String? = null, val modes: List<WatermarkChoice> = emptyList(), val presences: List<WatermarkChoice> = emptyList(), val defaultPresence: String? = null) {
    companion object {
        private fun choices(list: List<kotlinx.serialization.json.JsonElement>?) = list?.mapNotNull { e -> e.asObject()?.let { x -> x.str("id")?.let { WatermarkChoice(it, x.str("label")?.takeIf { l -> l.isNotBlank() } ?: it, x.bool("available") ?: true, x.str("note")?.takeIf { n -> n.isNotBlank() }, x.str("requires_plan")) } } } ?: emptyList()
        fun fromJson(o: JsonObject?): WatermarkCaps? {
            o ?: return null
            return WatermarkCaps(o.bool("forced") ?: false, o.str("forced_note")?.takeIf { it.isNotBlank() }, choices(o.arr("modes")), choices(o.arr("presences")), o.str("default_presence"))
        }
    }
}
/** [recommendedMinutes], [maxMinutes] (a soft limit, or null), [otherAspects] and [note] come from the server ("Portrait 4:5 · 1080p · about 1 min"). */
data class PlatformInfo(
    val id: String, val label: String, val aspect: String, val resolution: String,
    val recommendedMinutes: Double? = null, val maxMinutes: Double? = null, val otherAspects: List<String> = emptyList(), val note: String? = null,
)
data class LanguageInfo(val id: String, val label: String)

data class Capabilities(
    val aspects: List<AspectInfo>, val resolutions: List<ResolutionInfo>, val platforms: List<PlatformInfo>, val languages: List<LanguageInfo>,
    val minMinutes: Double = 1.0, val maxMinutes: Double = 12.0, val presets: List<Double> = Lengths.OLD_PRESETS, val maxPhotos: Int = 100, val intake: Boolean = false,
    /** Present only when the server has presentations switched on: the whole feature stays hidden otherwise. */
    val deck: DeckCaps? = null,
    /** R408: texts that can be attached as script or notes; null (older server, or presentations off): no document attach at all. */
    val documents: DocCaps? = null,
    /** R407: the one request text limit and the paste length that becomes an attached text (server knobs; the built-in values are the fallback of an older server). */
    val promptMaxChars: Int = Docs.DEFAULT_PROMPT_MAX, val pasteToFileChars: Int = Docs.DEFAULT_PASTE_TO_FILE,
    /** Scene styles and background wishes, only when the server lists them. */
    val looks: LooksCaps? = null,
    /** The chosen, enforced look (`looks.look` and `looks.cast`). Null from a server that does not have it: Create then keeps its older Look menu and sends nothing new. */
    val lookPicker: LookCaps? = null,
    /** R485: the Background choice beside the characters (`looks.backdrop`). Null from a server that does not offer it: nothing is drawn and nothing is sent. */
    val backdrop: BackdropCaps? = null,
    /** The watermark choices, only where the server has the feature. */
    val watermark: WatermarkCaps? = null,
    /** The plan, the free plan's state, and what the plan caps: the longest video in seconds (`lengths.plan_max_seconds`) and the photos one video uses. Absent on a server without plans. */
    val plans: PlanState = PlanState.NONE, val planMaxSeconds: Int? = null, val planMaxPhotos: Int? = null,
    /** The plan that makes longer videos (`lengths.locked[].requires_plan`), for the badge on the lengths over the cap. */
    val longerPlan: String? = null,
    /** `dictation`: the paid "Better dictation". Null where the server does not say (older servers): the mic is the phone's own, as before. */
    val dictation: DictationCaps? = null,
    /** The person's own video clips: absent where the server does not have the feature (then nothing about it is drawn). */
    val videoUpload: VideoUploadCaps? = null,
    /** `video_recovery`: absent (older server, or the switch is off) means the old "Try again" only. */
    val videoRecovery: VideoRecoveryCaps? = null,
    /** R196: the first-video policy and its starter ideas; absent where the server has it off. */
    val firstVideo: FirstVideoCaps? = null,
    /**
     * R245 (docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md section 6, "the look gate"): `looks_with_media: true` is the server saying every look is made with the person's own photos and videos
     * attached (server slice M0). Absent or false (today): the look picker keeps following each look's own `with_photos`, exactly as before. The client never promises more than the server says.
     */
    val looksWithMedia: Boolean = false,
    /** R249: `quote: true` is the server saying `POST .../videos/quote` exists; `pricing` says how credits are counted. Absent or false (an older server): the price is worked out on the phone as before. */
    val quote: Boolean = false, val pricing: PricingCaps? = null,
    /** R283: `lengths.auto` true is the server offering the length choice "Auto" (the quote answers it). Absent or false (an older server, or the knob off): Auto is hidden. */
    val autoLength: Boolean = false,
    /** R269: the AI data consent (`ai_consent`): the version to agree to, whether this account did, the providers and the privacy page. Null from a server without it. */
    val aiConsent: AiConsentStatus? = null,
    /** R351: photo time and place, the Terms line and marketing e-mail (`consents`). Null from an older server: everything off. */
    val consents: ConsentsStatus? = null,
    /** R275: the looks that carry the small "Experimental" tag (`experimental`). Null from a server that does not send it: [experimentalLooks] is then the bundled list (cartoon). */
    val experimental: ExperimentalCaps? = null,
    /** R362/R363: ingredients, sketch style, music, voice and the cut-out labels for the Video settings sheet (core/CreateSettingsV2.kt). Everything optional: a missing part hides its row. */
    val v2: V2Caps = V2Caps.NONE,
    /** R435: `capabilities.upload_optimise` (docs/UPLOAD_OPTIMISE_R435.md): whether the phone may make a smaller copy of a video attached to one Create before sending it, and the server's tuning. Off where the knob is off. */
    val uploadOptimise: UploadOptimiseCaps = UploadOptimiseCaps.NONE,
    /** `capabilities.templates`: the gallery, from the server. Null where the server does not list templates (knob off, no items, an older server): everything about templates stays hidden. */
    val templates: TemplatesCaps? = null,
    /**
     * R209: true only for an answer the SERVER gave (or the copy of one kept on the phone). [FALLBACK] is "nothing known yet": it is never allowed to say "coming soon", to say
     * that clips are off, or to say that plans are not for sale. A server that truly has no capabilities endpoint is [NO_ENDPOINT] (also from the server's side of the story).
     */
    val fromServer: Boolean = true,
    /** R476 / R477 / slice 8: the Voice, Mood, Track, No narration and Pace pickers (`voice.by_language`, `music.moods`, ...). Null from an older server: the Sound section is as it was. */
    val sound: SoundCaps? = null,
    /** R474: `capabilities.brand` ("Use my brand" only when `exists`). Null from an older server. */
    val brand: BrandCaps? = null,
    /** R475: `capabilities.web_address` is present: a pasted link becomes the "Use this page" card. */
    val webAddress: Boolean = false,
) {
    /** The experimental looks to draw a tag for: the server's list, or the bundled one while the server says nothing. */
    val experimentalLooks: ExperimentalCaps get() = experimental ?: ExperimentalCaps.BUNDLED

    /** Is "Continue from where it stopped" offered at all. */
    val recoveryAvailable: Boolean get() = videoRecovery?.available == true

    /** A length this plan can make (every length where the server names no cap). */
    fun lengthAllowed(minutes: Double): Boolean = planMaxSeconds == null || minutes * 60 <= planMaxSeconds + 0.5
    fun resolution(id: String) = resolutions.firstOrNull { it.id == id }
    /** The plan's name as people read it ("Pro", "Max"). */
    fun planName(id: String?): String? = id?.takeIf { it.isNotBlank() }?.replaceFirstChar { it.uppercase() }

    /** What 4K costs relative to 1080p, from the server (`credits_multiplier`); null when no available resolution costs more than 1x (4K not offered). */
    val fourKMultiplier: Int? get() = resolutions.filter { it.available && it.multiplier > 1 }.maxOfOrNull { it.multiplier }

    val readyAspects: List<AspectInfo> get() = aspects.filter { it.ready }
    fun aspect(id: String) = aspects.firstOrNull { it.id == id }
    fun isReady(aspect: String) = aspect(aspect)?.ready == true

    companion object {
        /** The server has no capabilities endpoint yet: only landscape 16:9 at 1080p, the built-in platform table, no extra languages, no request check. */
        val FALLBACK = Capabilities(
            aspects = listOf(AspectInfo("16:9", "", true, false)), resolutions = listOf(ResolutionInfo("1080p", "1080p")),
            platforms = emptyList(), languages = emptyList(), fromServer = false,
        )

        /** The server answered that it has no capabilities (every try, no copy on the phone): the plain table above IS the truth then. */
        val NO_ENDPOINT = FALLBACK.copy(fromServer = true)

        fun fromJson(o: JsonObject): Capabilities = Capabilities(
            aspects = o.arr("aspects")?.mapNotNull { e -> e.asObject()?.let { a -> a.str("id")?.let { AspectInfo(it, a.str("label") ?: it, a.bool("ready") ?: false, a.bool("beta") ?: false) } } } ?: emptyList(),
            resolutions = o.arr("resolutions")?.mapNotNull { e -> e.asObject()?.let { r -> r.str("id")?.let { ResolutionInfo(it, r.str("label") ?: it, r.int("credits_multiplier") ?: 1, r.bool("available") ?: true, r.str("requires_plan")) } } } ?: emptyList(),
            platforms = o.arr("platforms")?.mapNotNull { e -> e.asObject()?.let { p -> p.str("id")?.let { PlatformInfo(it, p.str("label") ?: it, p.str("aspect") ?: "16:9", p.str("resolution") ?: "1080p", p.num("recommended_minutes"), p.num("max_minutes"), p.arr("other_aspects")?.mapNotNull { (it as? kotlinx.serialization.json.JsonPrimitive)?.content } ?: emptyList(), p.str("note")) } } } ?: emptyList(),
            languages = o.arr("languages")?.mapNotNull { e -> e.asObject()?.let { l -> l.str("id")?.let { LanguageInfo(it, l.str("label") ?: it) } } } ?: emptyList(),
            minMinutes = o.obj("lengths")?.num("min_minutes") ?: 1.0, maxMinutes = o.obj("lengths")?.num("max_minutes") ?: 12.0,
            presets = o.obj("lengths")?.arr("presets")?.mapNotNull { (it as? kotlinx.serialization.json.JsonPrimitive)?.content?.toDoubleOrNull() }?.filter { it > 0 }?.distinct()?.sorted()?.takeIf { it.isNotEmpty() } ?: Lengths.OLD_PRESETS,
            maxPhotos = o.int("max_photos") ?: 100, intake = o.bool("intake") ?: false,
            deck = o.obj("deck")?.let { DeckCaps.fromJson(it) },
            documents = DocCaps.fromJson(o.obj("documents")),
            promptMaxChars = Docs.knob(o.int("prompt_max_chars"), Docs.DEFAULT_PROMPT_MAX), pasteToFileChars = Docs.knob(o.int("paste_to_file_chars"), Docs.DEFAULT_PASTE_TO_FILE),
            looks = LooksCaps.fromJson(o.obj("looks")), lookPicker = LookCaps.fromJson(o.obj("looks")), backdrop = BackdropCaps.fromJson(o.obj("looks")), watermark = WatermarkCaps.fromJson(o.obj("watermark")),
            plans = PlanState.fromJson(o), planMaxSeconds = o.obj("lengths")?.int("plan_max_seconds"), planMaxPhotos = o.int("plan_max_photos"),
            longerPlan = o.obj("lengths")?.arr("locked")?.firstNotNullOfOrNull { it.asObject()?.str("requires_plan") },
            dictation = DictationCaps.fromJson(o.obj("dictation")),
            videoUpload = VideoUploadCaps.fromJson(o.obj("video_upload")),
            videoRecovery = VideoRecoveryCaps.fromJson(o.obj("video_recovery")),
            firstVideo = FirstVideoCaps.fromJson(o.obj("first_video")),
            looksWithMedia = o.bool("looks_with_media") ?: o.obj("looks")?.bool("looks_with_media") ?: false,   // top level, or inside `looks` where the server first put it (R246)
            quote = o.bool("quote") ?: false, pricing = PricingCaps.fromJson(o.obj("pricing")), autoLength = o.obj("lengths")?.bool("auto") ?: false,
            aiConsent = AiConsentStatus.fromJson(o.obj("ai_consent")),
            consents = ConsentsStatus.fromJson(o.obj("consents")),
            experimental = ExperimentalCaps.fromJson(o.obj("experimental")),
            v2 = V2Caps.fromJson(o),
            uploadOptimise = UploadOptimiseCaps.fromJson(o.obj("upload_optimise")),
            templates = TemplateParse.fromJson(o.obj("templates")),
            sound = SoundCaps.parse(o.obj("voice"), o.obj("music")), brand = BrandCaps.parse(o.obj("brand")), webAddress = o.obj("web_address") != null,
        ).let { c -> if (c.readyAspects.isEmpty() || c.resolutions.isEmpty()) NO_ENDPOINT else c }
    }
}

/** One clarifying question from the server (never invented by the app). */
data class QuestionOption(val id: String, val label: String)
data class Question(val id: String, val text: String, val options: List<QuestionOption>, val allowOther: Boolean = true, val helper: String? = null)

/** An answer: a chosen option, free text from "Other...", or a skip ("Skip" and "You decide" both mean the planner chooses). */
sealed interface Answer {
    val id: String
    data class Option(override val id: String, val option: String, val label: String) : Answer
    data class Text(override val id: String, val text: String) : Answer
    data class Skip(override val id: String, val youDecide: Boolean = false) : Answer

    fun toJson(): JsonObject = buildJsonObject {
        put("id", id)
        when (this@Answer) { is Option -> put("option", option); is Text -> put("text", text); is Skip -> put("skip", true) }
    }
}

/**
 * [clipIds]: the READY clips attached to the draft (same ids and cap as `generate`); `video_assets` is sent only when there are some.
 * [videosPending] (R315): the attached phone videos that have no id to send yet (still uploading, being prepared or being read), so the check is never told "nothing attached" about a recording
 * the person did attach. Sent as `videos_pending` only when there are some (0 to 100: the server reads a larger number as none).
 */
data class IntakeRequest(val prompt: String, val options: CreateOptions, val mediaCount: Int, val answers: List<Answer> = emptyList(), val clipIds: List<String> = emptyList(), val libraryVideoIds: List<String> = emptyList(), val libraryChoices: Map<String, LibraryChoice> = emptyMap(), val videosPending: Int = 0,
    /** R340: the flat body the quote takes; the review then prices the request in the same call and answers with `credits` (docs/CREDIT_CONFIRM_R340.md 7.1). Null: absent from the body, an older answer shape. */
    val creditsFor: JsonObject? = null) {
    fun toJson(): JsonObject = buildJsonObject {
        put("prompt", Brief.normalized(prompt))
        val opts = buildJsonObject {
            put("platform", options.platform); put("aspect", options.aspect); put("resolution", options.resolution)
            put("captions", options.captions); put("language", options.language); put("target_minutes", options.minutes)
            if (options.style != "auto" && options.lookChoice.isAuto) put("style", options.style)
            options.lookChoice.putInto(this)   // look, cast, extras: nothing at all for Auto
            options.backdrop.putInto(this)   // R485: the Background picture; nothing for Automatic
            V2Rules.putInto(this, options.v2)   // R363: ingredients, sketch_style, music off, typed edit: only what the person chose (the caller made the choice send-ready)
            if (options.coldOpen) put("cold_open", true)   // R340: the review prices with the same route Create will take; never sent as false
            CreateExtras.putInto(this, options)   // voice, pace, music_mood/track, brand false, script_mode, web_address: so "your setting" lines are right (send-ready already)
        }
        put("options", TemplateRules.shape(opts, options.template, withTemplate = false))   // templates: only what the person changed; the template itself rides at the top level of the body
        put("media_count", mediaCount)
        if (clipIds.isNotEmpty()) put("video_assets", ClipRequests.assetsJson(clipIds))
        // videos picked from My media: the server reads their stored lines (photos are only counted by media_count)
        if (libraryVideoIds.isNotEmpty()) put("library_media", LibraryMediaRequests.json(libraryVideoIds, libraryChoices))
        if (videosPending > 0) put("videos_pending", videosPending.coerceAtMost(CreateHold.MAX_PENDING))
        put("answers", JsonArray(answers.map { it.toJson() }))
        creditsFor?.let { put("credits_for", it) }
        options.template?.let { put("template", it.toJson()) }
    }
}

/** What the request check said. Anything unexpected is [Ok] with no brief: a failed check never blocks a video. */
sealed interface IntakeResult {
    /** [credits] (R340): the review's credits and the token Create takes; null from a server that predates it or when the price could not be worked out (the app then goes on without a number). */
    /** [understood] (slices 5 and 7): the review's "We understood" lines, already parsed (empty from an older server or a plain request). */
    data class Ok(val brief: JsonObject?, val credits: ReviewCredits? = null, val template: TemplateRules.Answer? = null, val understood: List<UnderstoodLine> = emptyList()) : IntakeResult
    /** Templates: the request check refused the template (400 `template_*`, before any model call and before any charge). */
    data class TemplateError(val code: String, val message: String) : IntakeResult
    /** R340: not enough credits, decided by the review before any work: nothing was started. */
    data class NeedsCredits(val needed: Int, val balance: Int, val credits: ReviewCredits? = null) : IntakeResult
    data class Questions(val questions: List<Question>) : IntakeResult
    /** [reason] (R314, optional): why, when the server names it. Only `needs_media` today (the request is about the person's own recording or photos and nothing is attached); null from an older server. */
    data class NotSupported(val message: String?, val suggestion: String?, val reason: String? = null) : IntakeResult
    data class Blocked(val message: String?) : IntakeResult
    data class Paused(val message: String, val retryAfterSeconds: Int?) : IntakeResult

    companion object {
        fun fromJson(o: JsonObject): IntakeResult = when (o.str("status")) {
            "ok" -> Ok(o.obj("brief"), ReviewCredits.parse(o.obj("credits")), TemplateRules.answer(o.obj("template")), UnderstoodLines.parse(o["understood"]))
            "needs_credits" -> { val c = ReviewCredits.parse(o.obj("credits")); val needed = o.int("needed") ?: c?.credits; if (needed != null) NeedsCredits(needed, o.int("balance") ?: c?.balance ?: 0, c) else Ok(o.obj("brief")) }
            "questions" -> o.arr("questions")?.mapNotNull { e ->
                e.asObject()?.let { q ->
                    val id = q.str("id") ?: return@let null
                    val opts = q.arr("options")?.mapNotNull { x -> x.asObject()?.let { oo -> oo.str("id")?.let { QuestionOption(it, oo.str("label") ?: it) } } } ?: emptyList()
                    if (opts.isEmpty()) null else Question(id, q.str("text") ?: q.str("title") ?: "", opts.take(5), q.bool("allow_other") ?: true, q.str("helper"))
                }
            }?.take(3)?.takeIf { it.isNotEmpty() }?.let { Questions(it) } ?: Ok(null)
            "not_supported", "unsupported", "unsafe" -> NotSupported(o.str("message"), o.str("suggestion"), o.str("reason")?.trim()?.takeIf { it.isNotEmpty() })
            "blocked" -> Blocked(o.str("message"))
            else -> Ok(null)
        }
    }
}

/** The two new endpoints, behind an interface so tests and the debug build can fake them. */
interface IntakeApi {
    /** The server's answer. Throws when it cannot be had (a failed request is NEVER turned into [Capabilities.FALLBACK]: the caller keeps what it had and says so, see [CapsLoader]). */
    suspend fun capabilities(): Capabilities
    /** The last good answer kept on the phone for this account and language (R209), or null. */
    fun cachedCapabilities(): Capabilities? = null
    suspend fun brief(request: IntakeRequest): IntakeResult
    /** R249: the price and its context for what is on the Create screen. Throws for any failure (the caller falls back to the phone's own price); a server without the route is [ApiError.NotFound]. [path] is `pricing.quote_path`. */
    suspend fun quote(inputs: QuoteInputs, path: String = "videos/quote"): QuoteResult = throw ApiError.NotFound
}

class ApiIntake(private val api: ApiClient, private val store: CapsStore? = null, private val account: () -> String? = { null }) : IntakeApi {
    override suspend fun capabilities(): Capabilities {
        val raw = api.capabilities()
        val c = Capabilities.fromJson(raw)
        if (c.fromServer && c !== Capabilities.NO_ENDPOINT) runCatching { store?.write(CapsCache.key(account(), Txt.localeTag), raw.toString()) }   // the last GOOD answer only
        return c
    }
    override fun cachedCapabilities(): Capabilities? = runCatching {
        store?.read(CapsCache.key(account(), Txt.localeTag))?.let { Capabilities.fromJson(parseObject(it)) }?.takeIf { it !== Capabilities.NO_ENDPOINT }
    }.getOrNull()
    override suspend fun quote(inputs: QuoteInputs, path: String): QuoteResult = QuoteResult.fromJson(api.quote(inputs.toJson(), path)) ?: throw ApiError.Server
    override suspend fun brief(request: IntakeRequest): IntakeResult = try {
        IntakeResult.fromJson(api.brief(request.toJson()))
    } catch (e: ApiError.Paused) { IntakeResult.Paused(e.text, e.retryAfterSeconds) }
}

/** The look's name in the app language (Midnight, Paper, Sunrise); the wire value never changes. */
fun VideoLook.displayName(): String = Txt.s(when (this) { VideoLook.Midnight -> R.string.create_look_midnight; VideoLook.Paper -> R.string.create_look_paper; VideoLook.Sunrise -> R.string.create_look_sunrise })
