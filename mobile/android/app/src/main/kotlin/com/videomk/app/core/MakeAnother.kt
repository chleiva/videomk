package com.videomk.app.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlin.math.ceil

/*
 * "Make another" (docs/MAKE_ANOTHER.md section 7, W2.3 / W3.2) and "Make shorts" (docs/CLIP_SHORTS.md section 8, W3.3) on Android. The twins of the web's `lib/makeAnother.ts` and `lib/clipShorts.ts`
 * and of the iPhone's `MakeAnother.swift`: pure rules (tested in MakeAnotherTest), then the calls (FeatureApi). Everything is offered only when the server says so; an older server answers nothing and
 * the chips stay the shortcut (Create filled in, nothing charged until Create).
 */

// ---- the shortcut: GET videos/{id}/draft -> Create (the draft's whole request; [VideoDraft] reads the base, [DraftChoices] the rest)

/** The choices of a finished video's request beyond what [VideoDraft] reads (W2.3): look and cast, ingredients, sketch style, music off, motion, voice, mood, track, pace. */
data class DraftChoices(
    val theme: String? = null, val look: String? = null, val cast: List<String> = emptyList(), val extras: List<String> = emptyList(),
    val ingredients: List<String>? = null, val sketchStyle: String? = null, val musicOff: Boolean = false, val motionDynamic: Boolean = false,
    val voice: String? = null, val mood: String? = null, val track: String? = null, val pace: String? = null,
) {
    /**
     * The choices laid on the options, with the chip's change on top (the web's `draftPatch`). A voice is dropped when the language changes (a voice of the first language does not speak the new one).
     * [draftLanguage] is the first video's language.
     */
    fun applyTo(o: CreateOptions, changeLanguage: String? = null, draftLanguage: String? = null): CreateOptions {
        var n = o
        theme?.let { t -> VideoLook.entries.firstOrNull { it.wire == t }?.let { n = n.copy(look = it) } }
        look?.let { n = n.copy(lookChoice = LookChoice(it, cast, extras)) }
        n = n.copy(v2 = n.v2.copy(ingredients = ingredients ?: n.v2.ingredients, sketchStyle = sketchStyle ?: n.v2.sketchStyle, musicOff = musicOff || n.v2.musicOff, motionDynamic = motionDynamic || n.v2.motionDynamic))
        val keepVoice = changeLanguage == null || changeLanguage == draftLanguage
        return n.copy(sound = SoundChoice(voice?.takeIf { keepVoice }, mood, track, pace))
    }

    companion object {
        private fun words(o: JsonObject, k: String) = o.arr(k)?.mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p.isString }?.content } ?: emptyList()
        fun fromJson(o: JsonObject?): DraftChoices {
            val opts = o?.obj("options") ?: return DraftChoices()
            fun s(k: String) = opts.str(k)?.takeIf { it.isNotBlank() && it != "auto" }
            return DraftChoices(
                theme = s("theme"), look = s("look"), cast = words(opts, "cast"), extras = words(opts, "extras"),
                ingredients = if (opts["ingredients"] is JsonArray) words(opts, "ingredients") else null, sketchStyle = s("sketch_style"),
                musicOff = opts.str("music") == "off", motionDynamic = opts.str("motion_style") == "dynamic",
                voice = s("voice"), mood = s("music_mood"), track = s("music_track"), pace = opts.str("pace")?.takeIf { it == "slower" || it == "faster" },
            )
        }
    }
}

// ---- the reuse: POST videos/quote {reuse_of} -> the offer; POST videos/generate {reuse}

data class ReuseOption(val id: String, val label: String)
data class ReusePart(val credits: Int, val from: String, val options: List<ReuseOption>, val minutes: Double) {
    fun initial(wanted: String): String? = if (options.any { it.id == wanted }) wanted else options.firstOrNull()?.id
}

enum class ReuseKind(val wire: String) { Shape("shape"), Language("language") }

data class ReuseOffer(val videoId: String, val seconds: Double, val shape: ReusePart?, val language: ReusePart?, val balance: Int, val unlimited: Boolean) {
    fun part(k: ReuseKind): ReusePart? = if (k == ReuseKind.Shape) shape else language

    companion object {
        private fun part(o: JsonObject?): ReusePart? {
            if (o == null || o.bool("available") != true) return null
            val c = o.num("credits")?.takeIf { it >= 1 } ?: return null
            val opts = o.arr("options").orEmpty().mapNotNull { e -> (e as? JsonObject)?.let { x -> x.str("id")?.takeIf { it.isNotEmpty() }?.let { id -> ReuseOption(id, x.str("label")?.takeIf { it.isNotEmpty() } ?: id) } } }
            if (opts.isEmpty()) return null
            return ReusePart(ceil(c).toInt(), o.str("from") ?: "", opts, o.num("minutes") ?: 1.0)
        }

        /** The server's offer, or null (an older server, the knob off, anything unreadable): the chips then stay the shortcut, nothing more is said. */
        fun parse(o: JsonObject?): ReuseOffer? {
            val r = o?.obj("reuse") ?: return null
            val id = r.str("video_id") ?: return null
            val offer = ReuseOffer(id, r.num("seconds") ?: 0.0, part(r.obj("shape")), part(r.obj("language")), r.num("balance")?.toInt() ?: 0, r.bool("unlimited") == true)
            return offer.takeIf { it.shape != null || it.language != null }
        }

        /** What the shape chip offers: a vertical version of a wide or square video, a landscape version of a tall one. */
        fun shapeTarget(fromAspect: String?): Pair<String, Boolean> = if (fromAspect == "9:16" || fromAspect == "4:5") "16:9" to true else "9:16" to false

        /** The language chip: the other of English and Spanish from the app's language; with an offer, the first language it offers when that one is not. */
        fun languageTarget(appLanguage: String, offer: ReuseOffer?): String {
            val pref = if (appLanguage == "es") "en" else "es"
            val l = offer?.language ?: return pref
            return if (l.options.any { it.id == pref }) pref else l.options[0].id
        }
    }
}

sealed interface StartAnswer {
    data class Started(val videoIds: List<String>, val credits: Int, val stopped: String?) : StartAnswer
    data class PriceChanged(val credits: Int) : StartAnswer
    data class NeedsCredits(val needed: Int, val balance: Int) : StartAnswer
    data object Gone : StartAnswer
    data object Error : StartAnswer

    companion object {
        fun reuse(status: Int, o: JsonObject?): StartAnswer {
            if (status in 200..299) o?.str("video_id")?.let { return Started(listOf(it), o.num("credits")?.toInt() ?: 0, null) }
            return common(status, o)
        }
        fun shorts(status: Int, o: JsonObject?): StartAnswer {
            if (status in 200..299) {
                val ids = o?.arr("videos").orEmpty().mapNotNull { (it as? JsonObject)?.str("video_id") }
                if (ids.isNotEmpty()) return Started(ids, o?.num("credits")?.toInt() ?: 0, o?.str("stopped")?.takeIf { it.isNotEmpty() })
            }
            return common(status, o)
        }
        private fun common(status: Int, o: JsonObject?): StartAnswer {
            if (status == 409 && o?.str("code") == "price_changed") o.num("credits")?.takeIf { it > 0 }?.let { return PriceChanged(ceil(it).toInt()) }
            if (status == 402) return NeedsCredits(o?.num("needed")?.toInt() ?: 0, o?.num("balance")?.toInt() ?: 0)
            if (status == 409 || status == 404) return Gone
            return Error
        }
    }
}

// ---- Make shorts: POST videos/quote {shorts_of[, peek]}; POST videos/generate {shorts}

data class ShortClip(val id: String, val start: Double, val end: Double, val seconds: Double, val title: String, val why: String, val hook: Double, val credits: Int, val previewT: Double?)

sealed interface ShortsOffer {
    data object Available : ShortsOffer
    data class Ready(val clips: List<ShortClip>, val selectCredits: Int, val balance: Int, val unlimited: Boolean) : ShortsOffer
    data class None(val reason: String) : ShortsOffer
    val offered: Boolean get() = this !is None

    companion object {
        /** Null: the knob is off, an older server, a video that cannot give shorts, anything unreadable: nothing is shown at all. */
        fun parse(o: JsonObject?): ShortsOffer? {
            val s = o?.obj("shorts") ?: return null
            if (s.str("video_id").isNullOrEmpty()) return null
            return when (s.str("status")) {
                "available" -> Available
                "none" -> None(s.str("reason") ?: "not_found")
                "ready" -> {
                    val clips = s.arr("clips").orEmpty().mapNotNull { e ->
                        val v = e as? JsonObject ?: return@mapNotNull null
                        val id = v.str("id")?.takeIf { it.length > 1 && it.startsWith("c") && it.drop(1).all { c -> c.isDigit() } } ?: return@mapNotNull null
                        val st = v.num("start_s") ?: return@mapNotNull null
                        val en = v.num("end_s")?.takeIf { it > st } ?: return@mapNotNull null
                        val cr = v.num("credits")?.takeIf { it >= 1 } ?: return@mapNotNull null
                        val title = v.str("title")?.trim()?.takeIf { it.isNotEmpty() } ?: return@mapNotNull null
                        ShortClip(id, st, en, v.num("seconds") ?: (Math.round((en - st) * 100) / 100.0), title, v.str("why")?.trim().orEmpty(), (v.num("hook") ?: 0.0).coerceIn(0.0, 100.0), ceil(cr).toInt(), v.num("preview_t")?.takeIf { it >= 0 })
                    }
                    if (clips.isEmpty()) None("not_found")
                    else Ready(clips, maxOf(0, ceil(s.num("select_credits") ?: 0.0).toInt()), s.num("balance")?.toInt() ?: 0, s.bool("unlimited") == true)
                }
                else -> null
            }
        }
    }
}

object ShortsRules {
    const val MAX_DEFAULT_TICKED = 2
    /** The first ticks: the strong moments (hook 70 or more) in the server's order, at most two; at least the first. Never all five (each is paid). */
    fun defaultTicked(clips: List<ShortClip>): List<String> {
        val strong = clips.filter { it.hook >= 70 }.take(MAX_DEFAULT_TICKED).map { it.id }
        return strong.ifEmpty { clips.take(1).map { it.id } }
    }
    /** The ticked clips' credits plus the selection's once (0 when nothing is ticked): exactly the server's price. */
    fun total(clips: List<ShortClip>, selectCredits: Int, ticked: Set<String>): Int {
        val chosen = clips.filter { it.id in ticked }
        return if (chosen.isEmpty()) 0 else chosen.sumOf { it.credits } + selectCredits
    }
    fun ordered(clips: List<ShortClip>, ticked: Set<String>): List<String> = clips.filter { it.id in ticked }.map { it.id }
    /** 0:42, 12:03 */
    fun clock(seconds: Double): String { val s = maxOf(0, Math.round(seconds).toInt()); return "%d:%02d".format(s / 60, s % 60) }
    fun body(from: String, clips: List<String>, captions: Boolean, titleCard: Boolean, credits: Int, requestId: String): JsonObject = buildJsonObject {
        put("shorts", buildJsonObject { put("from", from); put("clips", JsonArray(clips.map { JsonPrimitive(it) })); put("captions", captions); put("title_card", titleCard) })
        put("credits", credits); put("client_request_id", requestId)
    }
}

object ReuseRules {
    fun body(from: String, kind: ReuseKind, to: String, credits: Int, requestId: String): JsonObject = buildJsonObject {
        put("reuse", buildJsonObject { put("from", from); put("kind", kind.wire); put(if (kind == ReuseKind.Shape) "aspect" else "language", to) })
        put("credits", credits); put("client_request_id", requestId)
    }
}
