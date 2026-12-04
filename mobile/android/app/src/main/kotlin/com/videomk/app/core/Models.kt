package com.videomk.app.core

import androidx.annotation.StringRes
import com.videomk.app.R
import kotlinx.serialization.json.JsonObject
import java.time.Instant

/** What the user needs to know about a video's state. The server has finer statuses; we only distinguish what changes the UI. */
sealed interface VideoStatus {
    /** [deck] is set while a presentation is read and its narration written (the server's `stage` on a PLOT_CREATION video made from a deck). */
    data class Running(val stage: Stage, val deck: DeckStage? = null) : VideoStatus
    data object Complete : VideoStatus
    data object Failed : VideoStatus
    data object Rejected : VideoStatus
    /** The person stopped it while it was being made; the credits came back. Can be tried again or removed, like a failed one. */
    data object Cancelled : VideoStatus

    enum class Stage(@StringRes private val shortRes: Int, @StringRes private val titleRes: Int) {
        Starting(R.string.stage_starting_short, R.string.stage_starting),
        Writing(R.string.stage_writing_short, R.string.stage_writing),
        VoiceAndVisuals(R.string.stage_voice_short, R.string.stage_voice),
        Rendering(R.string.stage_rendering_short, R.string.stage_rendering);

        val shortTitle: String get() = Txt.s(shortRes)
        val title: String get() = Txt.s(titleRes)
    }

    val isRunning: Boolean get() = this is Running

    enum class DeckStage { Reading, Writing }

    companion object {
        /** [stage] is the item's `stage` field (`deck_reading`, `deck_writing`); it only matters while the status is PLOT_CREATION and is ignored afterwards. */
        fun fromServer(raw: String, stage: String? = null): VideoStatus = when (raw.uppercase()) {
            "COMPLETE", "COMPLETED", "PREVIEW_READY" -> Complete
            "FAILED", "EDIT_FAILED" -> Failed
            "CANCELLED" -> Cancelled
            "REJECTED" -> Rejected
            "PLOT_CREATION" -> when (stage) { "deck_reading" -> Running(Stage.Writing, DeckStage.Reading); "deck_writing" -> Running(Stage.Writing, DeckStage.Writing); else -> Running(Stage.Writing) }
            "ASSETS_CREATION", "STORYBOARD_CREATION" -> Running(Stage.VoiceAndVisuals)
            "RENDERING" -> Running(Stage.Rendering)
            else -> Running(Stage.Starting)
        }
    }
}

data class VideoItem(
    val id: String,
    val status: VideoStatus,
    val title: String? = null,
    val durationSeconds: Double? = null,
    val createdAt: Instant? = null,
    val videoUrl: String? = null,
    val previewGifUrl: String? = null,
    val rejectReason: String? = null,
    val editable: Boolean = false,
    val aspect: String? = null,
    val resolution: String? = null,
    /** The server's answer to "is Try again worth offering" (retries left, not a presentation); null from a server that does not say (older ones). */
    val canRetry: Boolean? = null,
    /** R406: the server says "A word or name is wrong" can be offered on this finished video (it has a saved plan). Null/false: no menu entry. */
    val canFixWord: Boolean? = null,
    /** While it is being made, once the plan exists: scenes, the live line, the narration line (docs/CREATE_API.md "Making status"). Null from an older server. */
    val making: MakingInfo? = null,
    /** The look the video was made in and why (docs/CREATE_API.md "Video look", the video record). Null from an older server or before the plan exists. */
    val look: AppliedLook? = null,
    /** R275: the server says the look this video got is experimental (`experimental: true`). Null/false: no tag. */
    val experimental: Boolean = false,
    /** R277: the one-time goodwill refund of this video (an offer, or refunded); null with the switch off or an older server. */
    val experimentalRefund: VideoRefund? = null,
    /** What the card says this video is: its title, else the first words of the person's own request. Null from an older server (docs/VIDEO_RECOVERY_2026-11-29.md). */
    val titleOrPreview: String? = null,
    /** False once a failed or cancelled video was refunded; null from a server that does not say. */
    val charged: Boolean? = null,
    /** What was asked for, on a video that is not finished (it has no `duration_s` yet): minutes and frame shape. Null from an older server. */
    val requestedMinutes: Double? = null,
    val requestedAspect: String? = null,
    /** A failed video only: can it continue from where it stopped, which part stopped, and how many continues are left. Null from a server without video recovery. */
    val resumable: Boolean? = null,
    val failedStage: FailedStage? = null,
    val resumesLeft: Int? = null,
    /** R192: the server is still making the request's My media videos ready (before any plan exists): the card says "Getting your videos ready". False from a server that does not say. */
    val preparing: Boolean = false,
    /** R192: how many of the request's My media videos the video was made without (one that could not be prepared is left out, the rest of the video is made). 0 when none or unknown. */
    val skippedMedia: Int = 0,
    /** R196: the server says this is the person's first video (`first_video: true`); absent on a list item today, so the app also remembers the id the start answer named. */
    val firstVideo: Boolean? = null,
    /** R199 (failed videos): what the card may offer (`retry_kind`), and the friendly sentence to show (`user_message`). Null from a server that does not say: the card behaves as it always did. */
    val retryKind: RetryKind? = null,
    val userMessage: String? = null,
    /** R196: the first-video gate refused it twice and the credit is back (`gate_failed`). */
    val gateFailed: Boolean = false,
    /** R249 (docs/ONE_FLOW_S0): a COMPLETE video made from more than fits says what it used in the server's own words ("Your video uses 26 of your 102 photos and videos, ..."); null when everything was used or the server does not say. */
    val leftOutLine: String? = null,
    /** How many of the photos and videos the video did not show (0 when none or unknown). */
    val leftOutCount: Int = 0,
    /** R253 (C4, docs/ENGINE_DIGEST_MOMENTS_2026-11-30.md section 7): `phase` of a video that is being made: `understanding` (long videos are watched), `cutting` (the chosen moments are cut), `preparing`; null otherwise. */
    val serverPhase: ServerPhase? = null,
    /** R253: what a finished video used (`used {photos, clips, total, sources, moments}`); null when the server does not say. */
    val used: UsedCounts? = null,
    /** R263 (docs/ETA_CALCULATOR_2026-11-30.md section 7): the server's time left for a video being made; null from an older server or for a row without it (the phone's own estimate is the fallback). */
    val eta: ServerEta? = null,
) {
    /** Width over height of the frame, from the server's `aspect` ("16:9", "9:16", "1:1", "4:5"); landscape 16:9 when it is absent (older videos). */
    val frameRatio: Float get() = VideoItem.ratioOf(aspect)
    val isTall: Boolean get() = frameRatio < 0.99f
    val displayTitle: String get() = title?.takeIf { it.isNotEmpty() } ?: Txt.s(R.string.video_untitled)

    companion object {
        fun fromJson(o: JsonObject): VideoItem = VideoItem(
            id = o.requireString("video_id"),
            status = VideoStatus.fromServer(o.str("status") ?: "", o.str("stage")),
            title = o.str("title"),
            durationSeconds = o.num("duration_s"),
            createdAt = parseInstant(o.str("created_at")),
            videoUrl = o.str("video_url"),
            previewGifUrl = o.str("preview_gif_url"),
            rejectReason = o.str("reject_reason"),
            editable = o.bool("editable") ?: false,
            aspect = o.str("aspect"), resolution = o.str("resolution"), canRetry = o.bool("can_retry"), canFixWord = o.bool("can_fix_word"),
            making = MakingInfo.fromJson(o.obj("making")),
            look = AppliedLook.fromJson(o.obj("look")),
            experimental = o.bool("experimental") == true,
            experimentalRefund = VideoRefund.fromJson(o.obj("experimental_refund")),
            // video recovery: each one read on its own, a wrong type in one never fails the video
            titleOrPreview = o.str("title_or_preview")?.takeIf { it.isNotBlank() },
            charged = o.bool("charged"),
            requestedMinutes = o.num("requested_minutes")?.takeIf { it > 0 },
            requestedAspect = o.str("requested_aspect")?.takeIf { it.isNotEmpty() },
            resumable = o.bool("resumable"),
            failedStage = FailedStage.fromServer(o.str("failed_stage")),
            resumesLeft = o.int("resumes_left"),
            preparing = o.str("phase")?.trim()?.lowercase() == "preparing",
            skippedMedia = (o["skipped_media"] as? kotlinx.serialization.json.JsonArray)?.size ?: 0,
            firstVideo = o.bool("first_video"),
            retryKind = RetryKind.fromServer(o.str("retry_kind")),
            userMessage = o.str("user_message")?.trim()?.takeIf { it.isNotEmpty() },
            gateFailed = o.bool("gate_failed") == true,
            serverPhase = ServerPhase.fromJson(o), used = UsedCounts.fromJson(o.obj("used")), eta = ServerEta.fromJson(o.obj("eta")),
            leftOutCount = o.obj("left_out")?.int("count") ?: 0,
            leftOutLine = o.str("left_out_line")?.trim()?.takeIf { it.isNotEmpty() && (o.obj("left_out")?.int("count") ?: 1) > 0 },
        )

        fun ratioOf(aspect: String?): Float {
            val parts = aspect?.split(":") ?: return 16f / 9f
            val w = parts.getOrNull(0)?.toFloatOrNull(); val h = parts.getOrNull(1)?.toFloatOrNull()
            return if (w != null && h != null && w > 0f && h > 0f && parts.size == 2) w / h else 16f / 9f
        }
    }
}

/** `phase`, `phase_done`, `phase_total` and the server's localized `phase_line` of a video being made. A phase this app does not know is [Kind.Other]: tolerated, its line still shown. */
data class ServerPhase(val kind: Kind, val done: Int?, val total: Int?, val line: String?) {
    enum class Kind { Preparing, Understanding, Cutting, Retrying, Other }   // R257: Retrying = the server is trying a temporary failure again by itself (the video is still being made)

    companion object {
        fun fromJson(o: JsonObject): ServerPhase? {
            val raw = o.str("phase")?.trim()?.lowercase()?.takeIf { it.isNotEmpty() } ?: return null
            val total = o.int("phase_total")?.takeIf { it > 0 }
            return ServerPhase(
                when (raw) { "preparing" -> Kind.Preparing; "understanding" -> Kind.Understanding; "cutting" -> Kind.Cutting; "retrying" -> Kind.Retrying; else -> Kind.Other },
                o.int("phase_done")?.let { d -> if (total != null) d.coerceIn(0, total) else d.coerceAtLeast(0) }, total, o.str("phase_line")?.trim()?.takeIf { it.isNotEmpty() },
            )
        }
    }
}

/**
 * R263: `eta` of a video being made: the server's own time left (`left_s`), already worded in the app's language (`line`). The phone shows [line] as it is and never counts down between polls;
 * [stalled] and [late] only change which calm words are used when the server sent none. Null when there is nothing to show (no line and not stalled).
 */
data class ServerEta(val line: String?, val stalled: Boolean, val late: Boolean, val expectedSeconds: Double?, val updatedAt: String?) {
    companion object {
        fun fromJson(o: JsonObject?): ServerEta? {
            o ?: return null
            val line = o.str("line")?.trim()?.takeIf { it.isNotEmpty() }
            val stalled = o.bool("stalled") == true
            if (line == null && !stalled) return null
            return ServerEta(line, stalled, o.bool("late") == true, o.obj("left_s")?.num("expected"), o.str("updated_at"))
        }
    }
}

/** `used` of a finished video: the photos and videos it showed (a long video counts once in [sources]; [moments] are the segments shown). */
data class UsedCounts(val photos: Int, val clips: Int, val total: Int, val sources: Int?, val moments: Int?) {
    companion object {
        fun fromJson(o: JsonObject?): UsedCounts? {
            o ?: return null
            val total = o.int("total") ?: return null
            return UsedCounts(o.int("photos") ?: 0, o.int("clips") ?: 0, total, o.int("sources"), o.int("moments"))
        }
    }
}

/** R199: what a failed card may offer. `None` is also what a word the app does not know means: nothing but Remove. */
enum class RetryKind {
    TryAgain, Continue, Edit, None;

    companion object {
        fun fromServer(raw: String?): RetryKind? = when (raw?.trim()?.lowercase()) {
            null, "" -> null
            "try_again" -> TryAgain
            "continue" -> Continue
            "edit" -> Edit
            else -> None
        }
    }
}

/** [delivery] (slice 5): "What we did with your request", from the video's `delivery` record; null without one. [aspect]: the video's shape as the server says it, when it does. */
data class PlaybackInfo(val url: String, val description: String?, val delivery: DeliveryView? = null)

/** The three looks the video engine offers. */
enum class VideoLook(val wire: String, @StringRes private val titleRes: Int) {
    Midnight("midnight", R.string.look_midnight), Paper("paper", R.string.look_paper), Sunrise("sunrise", R.string.look_sunrise);

    val title: String get() = Txt.s(titleRes)
}

/** [captions]: subtitles on the video; the creator decides (on is the server default). */
data class CreateOptions(
    val minutes: Double = DEFAULT_MINUTES, val look: VideoLook? = null, val captions: Boolean = true,
    /** What the video is for (wire id) and its picture: absent on the wire means today's behaviour (other, 16:9, 1080p, same language as the description). */
    val platform: String = "other", val aspect: String = "16:9", val resolution: String = "1080p", val language: String = "auto",
    /** A ready presentation made at the length the server suggested: its price (the server's own number) and no `target_minutes` on the wire. Null for everything else. */
    val suggestedCredits: Int? = null,
    /** Scene style (docs/CREATE_API.md "Looks"): `auto`, `cartoon`, `real` or another id the server lists; only a choice away from `auto` is sent. */
    val style: String = "auto",
    /** A background wish: the server's own phrase (`looks.backgrounds.ask[].say`), added to the end of the description when the video is sent. Null: the director decides. */
    val backgroundWish: String? = null,
    /** The watermark, only when the person changed it for this video (docs/WATERMARK.md): `none` or `videomk`, and for `videomk` its presence (`always`, `moments`). Null: not sent. */
    val watermarkMode: String? = null, val watermarkPresence: String? = null,
    /** What the chosen resolution costs relative to 1080p (the server's `credits_multiplier`; 3 for 4K). */
    val creditsMultiplier: Int = 1,
    /** The chosen, enforced look of the video (Auto, Real, Whiteboard, Cartoon with its cast). Only used when the server lists `looks.look`; Auto sends nothing. */
    val lookChoice: LookChoice = LookChoice(),
    /** R194 "Only use my media": null = the toggle was not shown (nothing of the person's own is attached): nothing is sent. Otherwise sent as true or false. */
    val ownMediaOnly: Boolean? = null,
    /** R283: the length is "Auto": the request says `target_minutes: "auto"` and the server resolves it (the quote showed the number). [minutes] is then the number shown, kept for the request check and the queue. */
    val autoLength: Boolean = false,
    /** R333 "Start with the best moment": the best sentence plays first. Off by default; `cold_open: true` is sent only when on (never false). */
    val coldOpen: Boolean = false,
    /** R362/R363 Video settings sheet: ingredients, sketch style, cut-out, split layout, dubbing, music Off. Default = nothing sent. */
    val v2: V2Choice = V2Choice(),
    /** Templates: the template this Create started from, with the settings the PERSON changed since (HARD). Null: no template, and every request is exactly what it always was (core/Templates.kt). */
    val template: TemplateChoice? = null,
    /** R408: the attached text (a pasted text, a .txt/.md/.rtf/.docx, a PDF that reads as text) as the typed `documents` field of quote, review and Create (the price token binds to it). Empty: nothing is sent. */
    val documents: List<DocRef> = emptyList(),
    /** R485: the Background picture (`backdrop`): Automatic sends nothing (core/Backdrop.kt). */
    val backdrop: BackdropChoice = BackdropChoice(),
    /** R476 / R477 / slice 8: the Voice, Mood, Track and Pace pickers (core/SoundChoice.kt). The default sends nothing. */
    val sound: SoundChoice = SoundChoice(),
    /** R474 "Use my brand": off sends `brand: false` (only where the account saved a brand); on sends nothing. */
    val brandOn: Boolean = true,
    /** Slice 7: the answer to "Use your text as written?" (`as_written` or `about`); null sends nothing. */
    val scriptMode: String? = null,
    /** R475: the read web page's address (`web_address`), sent with its `documents` entry. Null: no page. */
    val webAddress: String? = null,
) {
    /** 1 credit per started minute, at least 1, at most 12 (matches the server; the server's number is the one that is charged). A presentation at its suggested length shows the server's price. */
    val credits: Int get() = suggestedCredits ?: (Lengths.credits(minutes) * maxOf(1, creditsMultiplier))
    val useSuggestedLength: Boolean get() = suggestedCredits != null
    /** True when a server-offered 4K resolution is chosen (the app offers 720p and 1080p today); only then the cost line states what 4K costs (the server's multiplier). */
    val isFourK: Boolean get() = resolution.lowercase().let { it == "4k" || it == "2160p" }

    companion object {
        val LENGTHS = Lengths.OLD_PRESETS
        /** What a video is assumed to be when its length is not known (older videos in the list, the estimate). Create's own first-run default is CreateDefaults.FIRST_TIME. */
        const val DEFAULT_MINUTES = 3.0
    }
}

data class WalletBucket(val kindName: String, val remaining: Int, val expiresAt: Instant? = null) {
    enum class Kind { Daily, Signup, Paid, Refund, Plan, Other }

    val kind: Kind get() = when (kindName) {
        "daily" -> Kind.Daily
        "signup" -> Kind.Signup
        "paid" -> Kind.Paid
        "refund" -> Kind.Refund
        "plan" -> Kind.Plan
        else -> Kind.Other
    }

    companion object {
        fun fromJson(o: JsonObject) = WalletBucket(o.requireString("kind"), o.requireInt("remaining"), epochSeconds(o.num("expires_at")))
    }
}

data class WalletInfo(
    val balance: Int,
    val buckets: List<WalletBucket> = emptyList(),
    /** When the next free credit arrives (`next_free_credit_at`, else the older `next_daily_at`); null when the daily credit is off: the line is hidden. */
    val nextFreeAt: Instant? = null,
    /** How many arrive then (today 1). */
    val nextFreeCredits: Int = 1,
    /** The plan, the free plan's state and whether anything can be bought (never today). */
    val plans: PlanState = PlanState.NONE,
    val dailyCredits: Int = 1,
    val signupCredits: Int = 5,
    /** Test and staff accounts the server never charges. */
    val unlimited: Boolean = false,
) {
    fun canAfford(credits: Int): Boolean = unlimited || balance >= credits

    companion object {
        fun fromJson(o: JsonObject): WalletInfo {
            val rules = o.obj("rules")
            return WalletInfo(
                balance = o.requireInt("balance"),
                buckets = o.arr("buckets")?.mapNotNull { e -> e.asObject()?.let { runCatching { WalletBucket.fromJson(it) }.getOrNull() } } ?: emptyList(),
                nextFreeAt = parseInstant(o.str("next_free_credit_at")) ?: epochSeconds(o.num("next_daily_at")),
                nextFreeCredits = o.int("next_free_credits") ?: 1,
                plans = PlanState.fromJson(o),
                dailyCredits = rules?.int("daily") ?: 1,
                signupCredits = rules?.int("signup") ?: 5,
                unlimited = o.bool("unlimited") ?: false,
            )
        }
    }
}

object Brief {
    const val MIN_LENGTH = 10
    /**
     * R407: the request text limit is ONE server knob (`capabilities.prompt_max_chars`); the built-in 10,000 is only the fallback of an older server. The composer sets it when the
     * capabilities arrive (see [ComposerViewModel]); everything that counts or cuts a request reads it from here.
     */
    @Volatile var maxLength: Int = Docs.DEFAULT_PROMPT_MAX
    val MAX_LENGTH: Int get() = maxLength

    /** Mirrors the server's whitespace collapse so the counter matches what is sent. */
    fun normalized(text: String): String = text.split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ")
    fun isValid(text: String): Boolean = normalized(text).length in MIN_LENGTH..MAX_LENGTH

    /**
     * Whether a description is enough to send. With photos or videos attached ([hasMedia]) the words are optional (R245/R246: the server then tells the story of the media itself, also for a
     * description shorter than [MIN_LENGTH]); only a description that is too long is refused. Without media nothing changes: [MIN_LENGTH] to [MAX_LENGTH].
     */
    fun sendable(text: String, hasMedia: Boolean): Boolean = isValid(text) || (hasMedia && normalized(text).length <= MAX_LENGTH)
}
