package com.videomk.app.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonObjectBuilder
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/*
 * R362 / R363 "Alt A: one chip, one sheet" (docs/CREATE_UX_R362.md, contracts: docs/MIX_LOOK_R359.md, docs/LIGHTBOARD_R360.md, docs/MUSIC_FLAG_R363.md).
 * Everything here is plain Kotlin so the state rules, the summary text and the request fields run in JVM tests. The screen is `ui/VideoSettingsSheet.kt`.
 *
 * Rules that matter:
 *  - nothing is sent until the person changes a default (a request that chooses nothing is byte for byte today's request);
 *  - a hidden choice is kept but never sent ([V2Rules.sendReady]);
 *  - `ingredients` and `sketch_style` and `music` are the typed fields of the server contract; cut-out and split layout are the typed TOP-LEVEL fields `cutout` (key|person) and `layout: "split"` (R364, docs/EDIT_FIELDS_R364.md;
 *    never inside `edit`, which the server drops), sent only when chosen with a recording attached; dubbing has no typed field yet and stays in `edit.dub`.
 */

/** The flag behind the whole redesign: OFF in release builds, ON in debug builds, and switchable from a hidden developer setting (seven taps on the version row of Settings). */
object CreateSettingsFlag {
    const val PREFS = "videomk_dev"
    const val KEY = "create_settings_v2"
    const val TAPS = 7

    /** [override] is the person's explicit switch (null: never touched). */
    /** [buildDefault] is the build's own default (Gradle `-PvmkCreateV2=true`, BuildConfig.CREATE_V2_DEFAULT; false when the property is absent). */
    fun enabled(debugBuild: Boolean, override: Boolean?, buildDefault: Boolean = false): Boolean = override ?: (debugBuild || buildDefault)

    /** What the hidden setting does on a tap: counts to [TAPS], then flips the effective value. Returns the new count (0 after a flip) and the new override, if it changed. */
    data class Tap(val count: Int, val flipTo: Boolean?)
    fun tap(count: Int, current: Boolean): Tap = if (count + 1 >= TAPS) Tap(0, !current) else Tap(count + 1, null)
}

/** The ingredient chips the server lists (`capabilities.looks.ingredients`). */
data class IngredientOption(val id: String, val label: String, val note: String? = null, val available: Boolean = true, val needsMedia: Boolean = false, val lockedWithMedia: Boolean = false)

data class IngredientCaps(
    val title: String? = null, val note: String? = null, val defaults: Map<String, List<String>> = emptyMap(), val options: List<IngredientOption> = emptyList(),
    val mixAvailable: Boolean = true, val mixExperimental: Boolean = true, val mixMinSeconds: Double = 60.0, val mixNote: String? = null,
) {
    fun option(id: String): IngredientOption? = options.firstOrNull { it.id == id }
}

data class SketchStyleOption(val id: String, val label: String, val note: String? = null)
data class SketchStyleCaps(val title: String? = null, val default: String = "paper", val options: List<SketchStyleOption> = emptyList())

data class ChoiceOption(val id: String, val label: String, val note: String? = null)
/** `capabilities.music`: shown as a two-way choice; `music` is sent only when the person picks `off`. */
data class MusicCaps(val title: String? = null, val default: String = "auto", val options: List<ChoiceOption> = emptyList())
/** `capabilities.voice`: [chosenForYou] with no options is a read-only line. */
/** One choice of `capabilities.cutout.options` / `capabilities.layout.options`; [experimental] is the server's flag (null: not said). */
data class EditOption(val id: String, val label: String, val note: String? = null, val experimental: Boolean? = null)
/** `capabilities.cutout` and `capabilities.layout` (R364). */
data class EditCaps(val title: String? = null, val note: String? = null, val options: List<EditOption> = emptyList()) {
    fun option(id: String): EditOption? = options.firstOrNull { it.id == id }
}
data class VoiceCaps(val chosenForYou: Boolean = true, val title: String? = null, val note: String? = null)
/**
 * R378 / R388: `capabilities.voice_polish` ("Polish my voice", Experimental, free) and its sub-toggle `tighten` ("Trim pauses and fillers"). [available] follows the server's knob; the switch is shown only with the person's own
 * recording and its sound kept. The titles and notes are the server's, in the app language.
 */
data class PolishCaps(val available: Boolean = false, val title: String? = null, val note: String? = null, val tightenAvailable: Boolean = false, val tightenTitle: String? = null, val tightenNote: String? = null)
/** R392: `capabilities.soften` ("Soften skin", Experimental, free). Shown only with the person's own recording. */
data class SoftenCaps(val available: Boolean = false, val title: String? = null, val note: String? = null)

/**
 * R341: `capabilities.motion_style` ({param, available, default, options: [{id, label, note}], reduced_motion_param}): the row `Motion: Calm / Dynamic` is drawn only when [available] is true.
 * The labels and notes are the server's when it sends them (the app's own words otherwise). `dynamic` is the only value ever sent.
 */
data class MotionCaps(val available: Boolean = false, val options: List<ChoiceOption> = emptyList()) {
    fun option(id: String): ChoiceOption? = options.firstOrNull { it.id == id }
}

/** What the Video settings sheet reads from the server; every part is optional and a missing part simply hides its row (an older server shows the sheet it can). */
data class V2Caps(
    val ingredients: IngredientCaps? = null, val sketchStyle: SketchStyleCaps? = null, val music: MusicCaps? = null, val voice: VoiceCaps? = null,
    /** `experimental.cutouts` (key, person): the cut-out modes that carry the Experimental tag, and the server's line. */
    val experimentalCutouts: Set<String> = setOf("person"), val cutoutNote: String? = null,
    /** R364: `capabilities.cutout` and `capabilities.layout`; null from an older server (the bundled labels and the Person-only tag are used). */
    val cutout: EditCaps? = null, val layout: EditCaps? = null,
    /** R378 / R388 / R392: "Polish my voice" (with "Trim pauses and fillers") and "Soften skin"; null from an older server (the rows are not drawn). */
    val polish: PolishCaps? = null, val soften: SoftenCaps? = null,
    /** R341: the Dynamic motion style; null when the server does not offer it (the row is not drawn and nothing is sent). */
    val motion: MotionCaps? = null,
) {
    /** The Experimental tag on a cut-out mode: the server's per-option flag, else the `experimental.cutouts` list, else Person only. */
    fun cutoutExperimental(id: String): Boolean = cutout?.option(id)?.experimental ?: (id in experimentalCutouts)
    /** The server's label for a cut-out mode, or null (the app's own words are used). */
    fun cutoutLabel(id: String): String? = cutout?.option(id)?.label?.takeIf { it != id }
    /** The modes to show, in the server's order when it lists them (Off kept), else Off, Key, Person. */
    fun cutoutModes(): List<String> = cutout?.options?.map { it.id }?.filter { it in V2Rules.CUTOUTS }?.takeIf { it.isNotEmpty() } ?: V2Rules.CUTOUTS
    fun splitLabel(): String? = layout?.option("split")?.label?.takeIf { it != "split" }

    companion object {
        val NONE = V2Caps()

        private fun words(list: List<kotlinx.serialization.json.JsonElement>?): List<String> = list?.mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p.isString }?.content?.trim()?.takeIf { s -> s.isNotEmpty() && s.length <= 64 } } ?: emptyList()
        private fun line(o: JsonObject, k: String) = o.str(k)?.trim()?.takeIf { it.isNotEmpty() }

        /** From the whole capabilities object (`looks.ingredients`, `looks.sketch_style`, top-level `music` and `voice`, `experimental.cutouts`). Lenient: anything unreadable is absent. */
        fun fromJson(root: JsonObject): V2Caps {
            val looks = root.obj("looks")
            val ing = looks?.obj("ingredients")?.let { i ->
                val opts = i.arr("options")?.mapNotNull { e -> e.asObject()?.let { x -> x.str("id")?.let { id -> IngredientOption(id, line(x, "label") ?: id, line(x, "note"), x.bool("available") ?: true, x.bool("needs_media") ?: false, x.bool("locked_with_media") ?: false) } } } ?: emptyList()
                if (opts.isEmpty()) null else {
                    val d = i.obj("defaults")?.let { dd -> dd.keys.associateWith { k -> words(dd.arr(k)) } } ?: emptyMap()
                    val mix = i.obj("mix")
                    IngredientCaps(line(i, "title"), line(i, "note"), d, opts, mix?.bool("available") ?: true, mix?.bool("experimental") ?: true, mix?.num("min_seconds") ?: 60.0, mix?.let { line(it, "note") })
                }
            }
            val style = looks?.obj("sketch_style")?.let { s ->
                val opts = s.arr("options")?.mapNotNull { e -> e.asObject()?.let { x -> x.str("id")?.let { id -> SketchStyleOption(id, line(x, "label") ?: id, line(x, "note")) } } } ?: emptyList()
                if (opts.isEmpty()) null else SketchStyleCaps(line(s, "title"), s.str("default") ?: "paper", opts)
            }
            val music = root.obj("music")?.let { m ->
                val opts = m.arr("options")?.mapNotNull { e -> e.asObject()?.let { x -> x.str("id")?.let { id -> ChoiceOption(id, line(x, "label") ?: id, line(x, "note")) } } } ?: emptyList()
                if (opts.none { it.id == "off" }) null else MusicCaps(line(m, "title"), m.str("default") ?: "auto", opts)
            }
            val voice = root.obj("voice")?.let { v -> VoiceCaps(v.bool("chosen_for_you") ?: false, line(v, "title"), line(v, "note")) }?.takeIf { it.chosenForYou }
            val cut = root.obj("experimental")?.let { e -> if (e["cutouts"] is JsonArray) words(e.arr("cutouts")).toSet() else null }
            fun edit(k: String) = root.obj(k)?.let { c ->
                val opts = c.arr("options")?.mapNotNull { e -> e.asObject()?.let { x -> x.str("id")?.let { id -> EditOption(id, line(x, "label") ?: id, line(x, "note"), x.bool("experimental")) } } } ?: emptyList()
                if (opts.isEmpty()) null else EditCaps(line(c, "title"), line(c, "note"), opts)
            }
            val polish = root.obj("voice_polish")?.let { p ->
                val t = p.obj("tighten")
                PolishCaps(p.bool("available") ?: false, line(p, "title"), line(p, "note"), t?.bool("available") ?: false, t?.let { line(it, "title") }, t?.let { line(it, "note") })
            }
            val soften = root.obj("soften")?.let { p -> SoftenCaps(p.bool("available") ?: false, line(p, "title"), line(p, "note")) }
            val motion = root.obj("motion_style")?.takeIf { it.bool("available") == true }?.let { m ->
                MotionCaps(true, m.arr("options")?.mapNotNull { e -> e.asObject()?.let { x -> x.str("id")?.let { id -> ChoiceOption(id, line(x, "label") ?: id, line(x, "note")) } } } ?: emptyList())
            }
            return V2Caps(ing, style, music, voice, cut ?: setOf("person"), root.obj("experimental")?.let { line(it, "cutout_note") }, edit("cutout"), edit("layout"), polish, soften, motion)
        }
    }
}

/**
 * What the person chose in the sheet beyond the look tile (which lives in [LookChoice]). Null / off / false = untouched = nothing is sent.
 * [ingredients]: the picked set (null: the look's defaults). [cutout]: off | key | person. [split]: the video beside the board. [dub]: a two-letter language to dub the recording into.
 * [polish] "Polish my voice", [tighten] "Trim pauses and fillers" (only meaningful with polish), [soften] "Soften skin": all default OFF; `"on"` is sent only when chosen (R378, R388, R392).
 */
data class V2Choice(
    val ingredients: List<String>? = null, val sketchStyle: String? = null, val cutout: String = "off", val split: Boolean = false, val musicOff: Boolean = false, val dub: String? = null,
    val polish: Boolean = false, val tighten: Boolean = false, val soften: Boolean = false,
    /** R341: Motion Dynamic (default Calm: nothing is sent). [motionReduced] is set only in a send-ready choice: the person chose Dynamic but the phone asks for reduced motion, so `reduced_motion: true` is sent instead (the server makes a calm video). */
    val motionDynamic: Boolean = false, val motionReduced: Boolean = false,
) {
    val isDefault: Boolean get() = this == V2Choice()
}

/** The phone's own "reduce motion" setting, set by the screen and the composer (Settings animator scale 0). A send-ready Dynamic never goes out while it is on. */
object DeviceMotion {
    @Volatile var reduced: Boolean = false
}

object V2Rules {
    const val STOCK_VIDEO = "stock_video"
    const val STOCK_PHOTO = "stock_photo"
    const val OWN_MEDIA = "own_media"
    const val SKETCH = "sketch"
    val ALL = listOf(STOCK_VIDEO, STOCK_PHOTO, OWN_MEDIA, SKETCH)
    private val FALLBACK_DEFAULTS = mapOf("real" to listOf(STOCK_VIDEO, STOCK_PHOTO, OWN_MEDIA), "whiteboard" to listOf(SKETCH))

    /** The five tiles of the sheet. Sketch is the whiteboard look (renamed in the UI); Mix is the real look with sketch among its ingredients. */
    enum class Tile(val id: String) { Auto("auto"), Real("real"), Sketch("sketch"), Mix("mix"), Cartoon("cartoon") }

    fun defaults(look: String, caps: V2Caps): List<String> = caps.ingredients?.defaults?.get(look)?.takeIf { it.isNotEmpty() } ?: FALLBACK_DEFAULTS[look].orEmpty()

    /** The ingredients that are ON for this look: the picked set, else the look's defaults. own_media is only ever on with media attached, and cannot be off then under the real look. Empty for Auto and Cartoon. */
    fun effective(choice: LookChoice, v2: V2Choice, caps: V2Caps, ownAttached: Boolean): List<String> {
        if (choice.look != "real" && choice.look != "whiteboard") return emptyList()
        val base = (v2.ingredients ?: defaults(choice.look, caps)).toMutableSet()
        if (ownAttached && choice.look == "real") base += OWN_MEDIA
        if (!ownAttached) base -= OWN_MEDIA
        return ALL.filter { it in base }
    }

    /** The tile that describes the current choice (a mix shows as Mix whichever way it was reached). */
    fun tileOf(choice: LookChoice, v2: V2Choice, caps: V2Caps, ownAttached: Boolean): Tile = when (choice.look) {
        LookChoice.AUTO -> Tile.Auto
        "cartoon" -> Tile.Cartoon
        "whiteboard", "real" -> {
            val e = effective(choice, v2, caps, ownAttached)
            if (SKETCH in e && e.size > 1) Tile.Mix else if (e == listOf(SKETCH) || choice.look == "whiteboard" && e.isEmpty()) Tile.Sketch else Tile.Real
        }
        else -> Tile.Auto
    }

    /** Applies a tile to the V2 side. The look itself is chosen through the composer (`pickLook`, which keeps the length and plan rules); Mix is the real look plus the ingredient set with sketch. */
    fun afterTile(tile: Tile, v2: V2Choice, caps: V2Caps): V2Choice = when (tile) {
        Tile.Auto -> v2.copy(ingredients = null, sketchStyle = null, cutout = "off", split = false)   // "the agent chooses": ingredients, style, cut-out and split go back to the agent's choice
        Tile.Real -> v2.copy(ingredients = null, sketchStyle = null)
        Tile.Sketch -> v2.copy(ingredients = null)
        Tile.Mix -> v2.copy(ingredients = ALL.filter { it in defaults("real", caps) || it == SKETCH })
        Tile.Cartoon -> v2.copy(ingredients = null, sketchStyle = null)
    }

    /** The look id the composer should pick for a tile. */
    fun lookIdOf(tile: Tile): String = when (tile) { Tile.Auto -> "auto"; Tile.Real, Tile.Mix -> "real"; Tile.Sketch -> "whiteboard"; Tile.Cartoon -> "cartoon" }

    sealed interface Toggle {
        data class Changed(val choice: LookChoice, val v2: V2Choice) : Toggle
        /** Why nothing changed: [Last] at least one stays on; [NeedMedia] My media without anything attached; [Locked] My media is on while media is attached; [Unavailable] the server lacks it. */
        enum class Blocked : Toggle { Last, NeedMedia, Locked, Unavailable, NotHere }
    }

    /** A tap on an ingredient chip. Sketch alone is the whiteboard look; anything else (a mix included) is the real look. */
    fun toggle(id: String, choice: LookChoice, v2: V2Choice, caps: V2Caps, ownAttached: Boolean): Toggle {
        if (choice.look != "real" && choice.look != "whiteboard") return Toggle.Blocked.NotHere
        val opt = caps.ingredients?.option(id)
        if (opt != null && !opt.available) return Toggle.Blocked.Unavailable
        val now = effective(choice, v2, caps, ownAttached)
        if (id == OWN_MEDIA && !ownAttached) return Toggle.Blocked.NeedMedia
        if (id == OWN_MEDIA && id in now && choice.look == "real") return Toggle.Blocked.Locked
        val next = if (id in now) now - id else now + id
        if (next.isEmpty()) return Toggle.Blocked.Last
        val set = ALL.filter { it in next }
        val look = if (set == listOf(SKETCH)) "whiteboard" else "real"
        val c = if (look == choice.look) choice else LookChoice(look)
        return Toggle.Changed(c, v2.copy(ingredients = set))
    }

    /** The sketch style row shows while the sketchboard is among the ingredients (or the look is Sketch). */
    fun showsStyle(choice: LookChoice, v2: V2Choice, caps: V2Caps, ownAttached: Boolean): Boolean = SKETCH in effective(choice, v2, caps, ownAttached) || choice.look == "whiteboard"

    /** The mix is on and carries the small Experimental tag and its line. */
    fun isMix(choice: LookChoice, v2: V2Choice, caps: V2Caps, ownAttached: Boolean): Boolean = tileOf(choice, v2, caps, ownAttached) == Tile.Mix

    /** The person cut-out and the split layout are for a recording shown beside the sketchboard: a video is attached and the sketchboard is on. */
    fun showsCutout(choice: LookChoice, v2: V2Choice, caps: V2Caps, ownAttached: Boolean, video: Boolean): Boolean = video && showsStyle(choice, v2, caps, ownAttached)

    /** R378: "Polish my voice" is offered only with the person's own recording WITH its sound kept, and only where the server lists it (`capabilities.voice_polish.available`). */
    fun polishShown(caps: V2Caps, video: Boolean, soundKept: Boolean): Boolean = video && soundKept && caps.polish?.available == true

    /** R388: the sub-toggle "Trim pauses and fillers" shows only while Polish is on and offered, and only where `capabilities.voice_polish.tighten.available`. */
    fun tightenShown(caps: V2Caps, video: Boolean, soundKept: Boolean, polishOn: Boolean): Boolean = polishOn && polishShown(caps, video, soundKept) && caps.polish?.tightenAvailable == true

    /** R392: "Soften skin" is offered only with the person's own recording, and only where the server lists it (`capabilities.soften.available`). */
    fun softenShown(caps: V2Caps, video: Boolean): Boolean = video && caps.soften?.available == true

    /** R341: the Motion row is drawn only where the server says `capabilities.motion_style.available`. */
    fun motionShown(caps: V2Caps): Boolean = caps.motion?.available == true

    /** R341: only "dynamic" is ever sent (`motion_style`), and never while the phone asks for reduced motion: then `reduced_motion: true` is sent instead. Calm sends nothing. */
    fun putMotion(b: JsonObjectBuilder, dynamic: Boolean, reduced: Boolean) {
        if (dynamic) b.put("motion_style", "dynamic") else if (reduced) b.put("reduced_motion", true)
    }

    /** Cut-out modes the person may pick (the Experimental tag goes on the ones the server lists). */
    val CUTOUTS = listOf("off", "key", "person")

    /**
     * What may go on the wire: a hidden choice is dropped, a value equal to the default is dropped. Returns a copy of [v2] holding only what is sent
     * (ingredients when picked and different from the look's defaults, style when the sketchboard is on, cut-out and split only with a recording and the sketchboard, dub only with a recording).
     */
    fun sendReady(v2: V2Choice, choice: LookChoice, caps: V2Caps, ownAttached: Boolean, video: Boolean, soundKept: Boolean = true, reducedMotion: Boolean = DeviceMotion.reduced): V2Choice {
        val look = choice.look
        val picked = v2.ingredients?.takeIf { look == "real" || look == "whiteboard" }
        val eff = effective(choice, v2, caps, ownAttached)
        // compare without own_media (the server adds it when media is attached and drops it when none is)
        val sameAsDefault = picked != null && picked.filter { it != OWN_MEDIA }.toSet() == defaults(look, caps).filter { it != OWN_MEDIA }.toSet()
        val ingredients = if (picked == null || sameAsDefault) null else eff
        val style = v2.sketchStyle?.takeIf { SKETCH in eff || look == "whiteboard" }
        val cut = showsCutout(choice, v2, caps, ownAttached, video)
        val polish = v2.polish && polishShown(caps, video, soundKept)
        return V2Choice(
            ingredients = ingredients, sketchStyle = style, cutout = if (cut) v2.cutout else "off", split = cut && v2.split,
            musicOff = v2.musicOff && caps.music != null, dub = v2.dub?.takeIf { video },
            polish = polish, tighten = polish && v2.tighten && caps.polish?.tightenAvailable == true, soften = v2.soften && softenShown(caps, video),
            motionDynamic = v2.motionDynamic && motionShown(caps) && !reducedMotion, motionReduced = v2.motionDynamic && motionShown(caps) && reducedMotion,
        )
    }

    /** The `edit` object now carries dubbing only (the server has no typed dub field; cut-out and layout are top-level, see [putInto]). Null when no dub is chosen. */
    fun editObject(v2: V2Choice): JsonObject? {
        val dub = v2.dub ?: return null
        return buildJsonObject { put("dub", buildJsonObject { put("language", dub) }) }
    }

    /** R364: the typed top-level `cutout` (key|person only) and `layout: "split"` (only when on). Shared by Create, the review options and the quote body. */
    fun putEditFields(b: JsonObjectBuilder, cutout: String, split: Boolean) {
        if (cutout == "key" || cutout == "person") b.put("cutout", cutout)
        if (split) b.put("layout", "split")
    }

    /** R378 / R388 / R392: the typed top-level `voice_polish`, `voice_polish_tighten` (only with polish) and `soften`: `"on"` only when chosen, never anything else, never inside `edit`. */
    fun putFlags(b: JsonObjectBuilder, polish: Boolean, tighten: Boolean, soften: Boolean) {
        if (polish) b.put("voice_polish", "on")
        if (polish && tighten) b.put("voice_polish_tighten", "on")
        if (soften) b.put("soften", "on")
    }

    /** The request fields of a send-ready [v2] (see [sendReady]): `ingredients`, `sketch_style`, `music: off`, top-level `cutout` / `layout` / `voice_polish` / `voice_polish_tighten` / `soften`, and `edit.dub`. Nothing at all for a default. */
    fun putInto(b: JsonObjectBuilder, v2: V2Choice) {
        v2.ingredients?.let { b.put("ingredients", JsonArray(it.map { id -> JsonPrimitive(id) })) }
        v2.sketchStyle?.let { b.put("sketch_style", it) }
        if (v2.musicOff) b.put("music", "off")
        putEditFields(b, v2.cutout, v2.split)
        putFlags(b, v2.polish, v2.tighten, v2.soften)
        putMotion(b, v2.motionDynamic, v2.motionReduced)
        editObject(v2)?.let { b.put("edit", it) }
    }

    /** How many choices of the sheet are away from their defaults ("2 changed" on the chip): Extras, Sound and the recording rows. The look and the length are said on the chip itself. */
    fun changedCount(o: CreateOptions, sendReady: V2Choice, defaultResolution: String = "1080p"): Int =
        listOf(!o.captions, o.coldOpen, o.resolution != defaultResolution, o.language != "auto", o.watermarkMode != null, sendReady.musicOff, sendReady.cutout != "off", sendReady.split, sendReady.dub != null, sendReady.polish, sendReady.soften, sendReady.motionDynamic).count { it }

    // ---- the one summary line of the dock chip

    /** `{format} · {length}[ · {look and style}][ · N changed]`; Auto look is omitted so defaults stay quiet. */
    fun summary(format: String, length: String, look: String?, changed: String?): String = listOfNotNull(format, length, look, changed).joinToString(SEP)

    /** The same words for TalkBack: commas instead of the dot. */
    fun spoken(summary: String): String = summary.replace(SEP, ", ")

    const val SEP = " · "

    /** "Sketch neon", "Mix paper", "Real", "Cartoon"; null for Auto. [style] is the picked style's label (null: not picked, nothing said about it). */
    fun lookPart(tile: Tile, tileLabel: String, style: String?): String? = when (tile) {
        Tile.Auto -> null
        Tile.Sketch, Tile.Mix -> if (style != null) "$tileLabel ${style.lowercase()}" else tileLabel
        else -> tileLabel
    }
}

/** The layout rules of the Create screen with the flag on (docs/CREATE_UX_R362.md 5.1), testable without a screen. */
object V2Layout {
    /** The tray in the layout flow: 56 dp thumbnails; with the keyboard open ONE row of 36 dp thumbnails and the duplicates pill is dropped (the count stays). */
    data class Tray(val thumbDp: Int, val showDuplicates: Boolean, val showCounterRow: Boolean)

    fun tray(imeOpen: Boolean): Tray = if (imeOpen) Tray(36, showDuplicates = false, showCounterRow = true) else Tray(56, showDuplicates = true, showCounterRow = true)

    /** The suggestion chips are one row, shown only while the prompt is empty, never overlaid by the tray: order is tray, chips, dock. */
    fun showSuggestions(promptEmpty: Boolean, typing: Boolean, listening: Boolean, locked: Boolean): Boolean = promptEmpty && !typing && !listening && !locked

    /** Order of the column above the keyboard, top to bottom: used by a test to keep "nothing hides behind the thumbnails" true. */
    val DOCK_ORDER = listOf("status", "tray", "suggestions", "summaryChip", "tools")

    /** The summary chip wraps to two lines at most; the platform name is never cut. */
    const val CHIP_MAX_LINES = 2
}
