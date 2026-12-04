package com.videomk.app.core

import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonObjectBuilder
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/*
 * R485 (docs/BACKGROUND_PICKER_R485.md): the Background picture beside the characters: Automatic (nothing is sent: today's video), one of the server's backdrops
 * (a small picture per frame shape) or the person's own picture. Everything drawn comes from `capabilities.looks.backdrop`; a server that says nothing leaves
 * Create as it was. Same rules as the iPhone app (`Backdrop.swift`); no Android classes, so all of it runs in plain JVM tests.
 */

/** One backdrop: the server's label and a small picture per frame shape ("16:9", "9:16", "1:1", "4:5"), each an image data URI. */
data class BackdropOption(val id: String, val label: String, val thumbnails: Map<String, String> = emptyMap())

/** "My own picture": offered only when the server says so. */
data class BackdropCustom(val label: String? = null, val note: String? = null, val minShortSide: Int = 360, val softShortSide: Int = 720)

/** `capabilities.looks.backdrop`. Null from a server that does not offer the choice. */
data class BackdropCaps(val title: String? = null, val note: String? = null, val autoLabel: String? = null, val autoNote: String? = null, val options: List<BackdropOption>, val custom: BackdropCustom? = null) {
    fun option(id: String): BackdropOption? = options.firstOrNull { it.id == id }

    companion object {
        /** From the `looks` object of capabilities. Null when `looks.backdrop` is absent, not available or lists nothing: no control is drawn and nothing is sent. */
        fun fromJson(looks: JsonObject?): BackdropCaps? {
            val b = looks?.obj("backdrop")?.takeIf { it.bool("available") == true } ?: return null
            val raw = b.arr("options") ?: return null
            val seen = HashSet<String>()
            val options = raw.mapNotNull { e ->
                val o = e.asObject() ?: return@mapNotNull null
                val id = o.word("id")?.takeIf { it != BackdropChoice.AUTO && it != BackdropChoice.CUSTOM } ?: return@mapNotNull null
                val label = o.line("label") ?: return@mapNotNull null
                if (!seen.add(id)) return@mapNotNull null
                val thumbs = o.obj("thumbnails")?.mapNotNull { (k, v) -> v.picture()?.let { k to it } }?.toMap() ?: emptyMap()
                BackdropOption(id, label, thumbs)
            }
            val custom = b.obj("custom")?.takeIf { it.bool("available") == true }?.let { c ->
                BackdropCustom(c.line("label"), c.line("note"), maxOf(1, c.int("min_short_side") ?: 360), maxOf(1, c.int("soft_short_side") ?: 720))
            }
            if (options.isEmpty() && custom == null) return null
            val auto = b.obj("auto")
            return BackdropCaps(b.line("title"), b.line("note"), auto?.line("label"), auto?.line("note"), options, custom)
        }
    }
}

// lenient readers: anything of the wrong type or shape is simply absent
private fun JsonObject.word(key: String): String? = str(key)?.trim()?.takeIf { it.isNotEmpty() && it.length <= 64 && !it.contains(' ') }
private fun JsonObject.line(key: String): String? = str(key)?.trim()?.takeIf { it.isNotEmpty() }
/** A picture sent inline; anything that is not an image data URI is no picture. */
private fun JsonElement.picture(): String? = (this as? JsonPrimitive)?.takeIf { it.isString }?.content?.takeIf { it.startsWith("data:image/") && it.contains(";base64,") }

/** What the person picked. Automatic sends nothing at all, so a server from before the contract is unaffected. */
data class BackdropChoice(val id: String = AUTO, /** An own picture: its id on the server. */ val media: String? = null, /** "upload" (the Create upload road) or "library" (My media). */ val from: String? = null) {
    val isAuto: Boolean get() = id == AUTO

    /** The value of the request field `backdrop` (the body of `generate`, `options` of `brief`): null for Automatic or an own picture without an id. */
    val requestValue: JsonElement? get() = when {
        id == AUTO -> null
        id == CUSTOM -> if (media != null && BackdropRules.isMediaId(media) && (from == "upload" || from == "library")) buildJsonObject { put("id", CUSTOM); put("media", media); put("from", from) } else null
        else -> JsonPrimitive(id)
    }

    fun putInto(b: JsonObjectBuilder) { requestValue?.let { b.put("backdrop", it) } }

    companion object { const val AUTO = "auto"; const val CUSTOM = "custom" }
}

/** The rules of the Background choice. Pure, so every one of them is unit-tested. */
object BackdropRules {
    enum class Size { Ok, Soft, TooSmall }
    /** What the look does with a background: behind the characters, softly behind the text scenes, nothing (the whiteboard draws on its own paper), or either (Auto). */
    enum class Shown { Stage, Text, None, Either }

    private val MEDIA = Regex("^[0-9a-f]{16}$")
    fun isMediaId(s: String): Boolean = MEDIA.matches(s)

    /** Keeps a choice inside what the server offers now; anything else is Automatic. */
    fun normalized(choice: BackdropChoice, caps: BackdropCaps?): BackdropChoice = when {
        caps == null || choice.isAuto -> BackdropChoice()
        choice.id == BackdropChoice.CUSTOM -> if (caps.custom != null && choice.requestValue != null) choice else BackdropChoice()
        caps.option(choice.id) != null -> BackdropChoice(choice.id)
        else -> BackdropChoice()
    }

    /** The small picture of a backdrop for the video's frame shape (its own shape first; then any, so a tile is never empty). */
    fun thumbnail(option: BackdropOption, aspect: String): String? = option.thumbnails[aspect] ?: option.thumbnails["16:9"] ?: option.thumbnails.toSortedMap().values.firstOrNull()

    /** Width divided by height of a frame shape ("9:16" is 0.5625); 16:9 for anything else. */
    fun ratio(aspect: String): Float {
        val p = aspect.split(":").mapNotNull { it.toFloatOrNull() }
        return if (p.size == 2 && p[0] > 0f && p[1] > 0f) p[0] / p[1] else 16f / 9f
    }

    /** The server's own numbers: under `minShortSide` the picture is refused with a message, under `softShortSide` it is used and may look soft. */
    fun size(width: Int, height: Int, caps: BackdropCaps?): Size {
        val c = caps?.custom ?: return Size.TooSmall
        val short = minOf(width, height)
        return if (short < c.minShortSide) Size.TooSmall else if (short < c.softShortSide) Size.Soft else Size.Ok
    }

    fun shown(look: String): Shown = when (look) { "cartoon" -> Shown.Stage; "whiteboard" -> Shown.None; "real" -> Shown.Text; else -> Shown.Either }
}
