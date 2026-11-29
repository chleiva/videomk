package com.videomk.app.core

import com.videomk.app.R
import kotlinx.serialization.json.JsonObject

/**
 * The first-video experience (R196, docs/FIRST_VIDEO_EXPERIENCE_DESIGN.md): what the server says in `capabilities.first_video`, the Create defaults of a person's very first
 * video, the reveal when it is ready and the one-tap second video. Pure rules, no Android: every decision here is a JVM unit test.
 */

/** One starter idea (`first_video.starters[]`): the title is the chip, the prompt is what goes in the field. Both arrive in the app language. */
data class FirstVideoStarter(val id: String, val title: String, val prompt: String, val look: String = FirstRun.SKETCH, val tag: String? = null, val secondLook: String? = null, val secondTag: String? = null)

/** `capabilities.first_video`. Absent where the server has the policy off; then Create is exactly what it was. */
data class FirstVideoCaps(
    val eligible: Boolean, val allowedHere: Boolean, val lengthMinutes: Double, val look: String, val phoneAspect: String,
    val starters: List<FirstVideoStarter>, val secondVideo: Boolean, val budgetPaused: Boolean = false,
) {
    /** Starters are shown and the first-run defaults apply: this person has no video yet and may make one here. */
    val active: Boolean get() = eligible && allowedHere && starters.isNotEmpty()

    companion object {
        fun fromJson(o: JsonObject?): FirstVideoCaps? {
            o ?: return null
            if (o.bool("enabled") == false) return null
            val policy = o.obj("policy")
            val starters = o.arr("starters")?.mapNotNull { e ->
                val s = e.asObject() ?: return@mapNotNull null
                val id = s.str("id")?.takeIf { it.isNotBlank() } ?: return@mapNotNull null
                val prompt = s.str("prompt")?.takeIf { it.isNotBlank() } ?: return@mapNotNull null
                FirstVideoStarter(id, s.str("title")?.takeIf { it.isNotBlank() } ?: prompt, prompt, s.str("look") ?: FirstRun.SKETCH, s.str("tag")?.takeIf { it.isNotBlank() }, s.str("second_look")?.takeIf { it.isNotBlank() }, s.str("second_tag")?.takeIf { it.isNotBlank() })
            }?.distinctBy { it.id }.orEmpty()
            val second = o.obj("second_video")
            return FirstVideoCaps(
                eligible = o.bool("eligible") ?: false, allowedHere = o.bool("allowed_here") ?: false,
                lengthMinutes = policy?.num("length_minutes")?.takeIf { it > 0 } ?: FirstRun.MINUTES,
                look = policy?.str("look") ?: FirstRun.SKETCH, phoneAspect = policy?.obj("aspect")?.str("phone") ?: FirstRun.PHONE_ASPECT,
                starters = starters, secondVideo = second != null && second.str("param") == "from_video",
                budgetPaused = o.obj("budget")?.bool("paused") ?: false,
            )
        }
    }
}

object FirstRun {
    const val SKETCH = "whiteboard"
    const val REAL = "real"
    const val MINUTES = 0.5
    const val PHONE_ASPECT = "9:16"
    const val SHORTS = "shorts"

    /** A person who has no video making or finished and whom the server lets make a first one here (a missing or failed list read never hides a server that says yes). */
    fun active(caps: Capabilities, hasVideos: Boolean): Boolean = !hasVideos && caps.firstVideo?.active == true

    /**
     * The Create settings of a first video, on top of whatever Create would have started with: 30 seconds (the nearest length the plan makes), vertical on a phone (the Shorts
     * platform, else the 9:16 format where the server makes it), the sketch look where the server lists it, and the app's language so the starter's words and the voice agree.
     * Nothing here is sent that the server does not list. The person can still change every choice.
     */
    fun options(base: CreateOptions, caps: Capabilities): CreateOptions {
        val fv = caps.firstVideo ?: return base
        var o = base
        val presets = caps.presets.filter { caps.lengthAllowed(it) }.ifEmpty { caps.presets }
        presets.minByOrNull { Math.abs(it - fv.lengthMinutes) }?.let { o = o.copy(minutes = it) }
        val shorts = CreatePlatforms.chip(caps, SHORTS)?.takeIf { it.enabled && it.aspect == fv.phoneAspect }
        o = when {
            shorts != null -> CreatePlatforms.select(o, shorts, lengthChosen = true, presets = caps.presets)
            caps.isReady(fv.phoneAspect) -> o.copy(aspect = fv.phoneAspect)
            else -> o
        }
        val lang = Txt.localeTag
        if (caps.languages.any { it.id == lang }) o = o.copy(language = lang)
        val pick = caps.lookPicker?.option(fv.look)
        o = when {
            pick != null -> if (pick.available && pick.allowed) o.copy(lookChoice = LookChoice(fv.look), style = "auto") else o
            caps.looks?.styles?.any { it.id == fv.look && it.available } == true -> o.copy(style = fv.look)
            else -> o
        }
        return CreateDefaults.priced(o, caps)
    }

    /** How many starter chips fit above the keyboard: all five on a tall window, three on a short one, none where not even one row fits. */
    fun starterCount(windowHeightDp: Float, available: Int): Int = minOf(available, when { windowHeightDp < CreateDock.TIGHT_WINDOW_DP -> 0; windowHeightDp < CreateDock.SHORT_WINDOW_DP -> 3; else -> 5 })

    /** The starters show while the field is empty and nothing else is going on (the same moments as the older example chips). */
    fun showStarters(active: Boolean, textEmpty: Boolean, typing: Boolean, attached: Boolean, listening: Boolean, locked: Boolean): Boolean =
        active && textEmpty && !typing && !attached && !listening && !locked

    /** The waiting sentence of a first video: the existing two first phrases, then the two new ones (the sketch is being drawn, almost there). Other videos keep their own. */
    fun sentenceRes(stage: VideoStatus.Stage): Int? = when (stage) {
        VideoStatus.Stage.VoiceAndVisuals -> R.string.first_phase_sketching
        VideoStatus.Stage.Rendering -> R.string.first_phase_almost
        else -> null
    }

    // ---- the reveal and the second video

    /** Is this video the person's first (the server said so on its answer to Create, or the item says so)? */
    fun isFirst(video: VideoItem, firstIds: Set<String>): Boolean = video.firstVideo == true || video.id in firstIds

    /** The reveal happens once, when a first video that is finished is opened. */
    fun shouldReveal(video: VideoItem, firstIds: Set<String>, revealed: Set<String>): Boolean = video.status == VideoStatus.Complete && isFirst(video, firstIds) && video.id !in revealed

    /** Sound is on by default only when the phone's media volume can be heard; otherwise the reveal plays silently (the words are on the picture as captions). */
    fun revealVolume(mediaVolumeSteps: Int): Float = if (mediaVolumeSteps > 0) 1f else 0f

    enum class Second(val style: String) { Real(REAL), Sketch(SKETCH) }

    /**
     * The one suggested next video: the same idea in the other look. Offered on a first video the server can repeat (`second_video`), until it was tapped.
     * The look the first video had comes from the video's own record, else the first-video policy (a sketch).
     */
    fun secondChip(video: VideoItem, caps: Capabilities, firstIds: Set<String>, secondStarted: Set<String>): Second? {
        val fv = caps.firstVideo ?: return null
        if (!fv.secondVideo || video.status != VideoStatus.Complete || !isFirst(video, firstIds) || video.id in secondStarted) return null
        val used = video.look?.let { it.applied ?: it.chosen }?.takeIf { it != LookChoice.AUTO } ?: fv.look
        return if (used == REAL) Second.Sketch else Second.Real
    }

    /** The body of the one-tap second video: only the source video (the server keeps the idea, the length, the shape and the language and flips the look). */
    fun secondBody(videoId: String): JsonObject = kotlinx.serialization.json.buildJsonObject { put("from_video", kotlinx.serialization.json.JsonPrimitive(videoId)) }

    /** What a refusal of the first or second video says: plain words in the app's language. The budget refusal is the app's own sentence; a plan refusal or a 403 carries the server's already plain, localized one. */
    fun friendly(e: ApiError): String = when {
        e is ApiError.FirstVideoBudget -> Txt.s(R.string.first_err_budget)
        e is ApiError.Plan && e.code == "first_video_budget_spent" -> Txt.s(R.string.first_err_budget)
        e is ApiError.NotFound -> Txt.s(R.string.first_err_gone)
        e is ApiError.NotReady -> Txt.s(R.string.first_err_not_ready)
        else -> e.message
    }
}

/** What the phone remembers about the first video: which video it is, whether the reveal was shown, whether the second one was started. Plain ids, nothing else. */
interface FirstRunStore {
    fun firstIds(): Set<String>
    fun revealed(): Set<String>
    fun secondStarted(): Set<String>
    fun addFirst(id: String)
    fun markRevealed(id: String)
    fun markSecondStarted(id: String)
}

class MemoryFirstRunStore : FirstRunStore {
    private val first = LinkedHashSet<String>(); private val shown = LinkedHashSet<String>(); private val second = LinkedHashSet<String>()
    override fun firstIds(): Set<String> = first.toSet()
    override fun revealed(): Set<String> = shown.toSet()
    override fun secondStarted(): Set<String> = second.toSet()
    override fun addFirst(id: String) { first += id }
    override fun markRevealed(id: String) { shown += id }
    override fun markSecondStarted(id: String) { second += id }
}
