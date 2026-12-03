package com.videomk.app.core

import com.videomk.app.R

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/*
 * Templates on Android (a port of the web's lib/templates.ts, docs/TEMPLATES_R387.md, docs/TEMPLATES_ADD_IN_5_MINUTES.md).
 * A template is DATA from `capabilities.templates` (items with slots, settings, changeable, scaffold, keywords, preview, experimental). Nothing about a template is hard-coded here: the app draws the gallery from
 * the list, applies a template's settings to the Create state (SOFT), tracks which settings the PERSON changed afterwards (`touched`, HARD) and sends `template: {id, version, touched}` plus ONLY the touched
 * settings as ordinary top-level fields (the server fills the rest and answers 400 `template_untouched_value` for an untouched one).
 * Pure Kotlin (no UI, no network, no clock), so every rule runs in JVM tests. With templates off (`enabled` false, no items, or the Create v2 sheet off) nothing here is used and every request is byte for byte what it was.
 */

// ---------------------------------------------------------------- capabilities.templates
/** One slot of a template: what must be attached or typed. [kind]: video_own | photos_clips | deck | text | number (anything else is kept but never blocks). */
data class TplSlot(val id: String, val kind: String, val required: Boolean, val label: String, val min: Int? = null, val max: Int? = null, val maxChars: Int? = null)

/** [image] and [loop] are https addresses only; [placeholder]: the server has no real preview yet (the app draws its own art). */
data class TplPreview(val image: String?, val loop: String?, val placeholder: Boolean)

data class TplItem(
    val id: String, val version: Int, val order: Int, val name: String, val promise: String, val gated: Boolean, val experimental: Boolean,
    val slots: List<TplSlot>, val settings: JsonObject, val changeable: List<String>, val scaffold: String, val keywords: List<String>, val preview: TplPreview,
) {
    fun text(name: String): String? = settings.str(name)
    fun flag(name: String): Boolean? = settings.bool(name)
    fun list(name: String): List<String>? = settings.arr(name)?.mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p.isString }?.content }
    val governs: List<String> get() = settings.keys.toList()
}

data class TemplatesCaps(val items: List<TplItem>) {
    fun find(id: String?): TplItem? = id?.let { i -> items.firstOrNull { it.id == i } }
}

object TemplateParse {
    private fun httpsUrl(v: String?): String? = v?.takeIf { Regex("^https://[^\\s\"'<>]+$").matches(it) }

    private fun item(r: JsonObject): TplItem? {
        val id = r.str("id")?.takeIf { it.isNotBlank() } ?: return null
        val version = r.int("version") ?: return null
        val name = r.str("name")?.takeIf { it.isNotBlank() } ?: return null
        val settings = r.obj("settings") ?: return null
        val slots = r.arr("slots")?.mapNotNull { e -> e.asObject()?.let { s ->
            val sid = s.str("id")?.takeIf { it.isNotBlank() }; val kind = s.str("kind")?.takeIf { it.isNotBlank() }
            if (sid == null || kind == null) null else TplSlot(sid, kind, s.bool("required") == true, s.str("label")?.takeIf { it.isNotBlank() } ?: sid, s.int("min"), s.int("max"), s.int("max_chars"))
        } } ?: emptyList()
        val pv = r.obj("preview")
        val image = httpsUrl(pv?.str("image")); val loop = httpsUrl(pv?.str("loop"))
        fun words(a: List<kotlinx.serialization.json.JsonElement>?) = a?.mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p.isString }?.content } ?: emptyList()
        // `keywords_all` {en, es} (R402) when present, else the request-locale list: the lexical match reads both languages
        val all = r.obj("keywords_all")?.let { k -> words(k.arr("en")) + words(k.arr("es")) }?.takeIf { it.isNotEmpty() }
        return TplItem(
            id, version, r.int("order") ?: 0, name, r.str("promise").orEmpty(), r.bool("gated") == true, r.bool("experimental") == true, slots, settings,
            words(r.arr("changeable")).filter { it in settings }.take(3), r.str("scaffold").orEmpty(), all ?: words(r.arr("keywords")),
            TplPreview(image, loop, pv?.bool("placeholder") == true || (image == null && loop == null)),
        )
    }

    /** `capabilities.templates`, read leniently. Anything but `enabled: true` with at least one usable item is "not offered" (null), so a server with the knob off changes nothing in the app. */
    fun fromJson(raw: JsonObject?): TemplatesCaps? {
        raw ?: return null
        if (raw.bool("enabled") != true) return null
        val arr = raw.arr("items") ?: return null
        val seen = HashSet<String>()
        val items = arr.mapNotNull { it.asObject()?.let { o -> item(o) } }.filter { seen.add(it.id) }.sortedBy { it.order }
        return if (items.isEmpty()) null else TemplatesCaps(items)
    }
}

// ---------------------------------------------------------------- what the request carries
/** The template of a Create in progress: [touched] holds the settings the PERSON changed (HARD); [governs] the setting names of the template (so a body can be shaped without the catalog). */
data class TemplateChoice(val id: String, val version: Int, val touched: List<String> = emptyList(), val governs: List<String> = emptyList()) {
    fun touch(names: Collection<String>): TemplateChoice {
        val add = names.filter { it in governs && it !in touched }
        return if (add.isEmpty()) this else copy(touched = (touched + add).distinct().sorted())
    }
    fun untouched(): TemplateChoice = copy(touched = emptyList())

    /** `template: {id, version, touched}`: only names the template governs, sorted, no repeats. */
    fun toJson(): JsonObject = buildJsonObject {
        put("id", id); put("version", version)
        put("touched", JsonArray(touched.filter { it in governs }.distinct().sorted().map { JsonPrimitive(it) }))
    }

    companion object {
        fun of(item: TplItem): TemplateChoice = TemplateChoice(item.id, item.version, emptyList(), item.governs)
    }
}

object TemplateRules {
    /** setting name -> the top-level request field(s) it fills (the server's ACTIVE table, common/templates.py). */
    val FIELDS_OF: Map<String, List<String>> = mapOf(
        "look" to listOf("look"), "ingredients" to listOf("ingredients"), "sketch_style" to listOf("sketch_style"), "layout" to listOf("layout"), "cutout" to listOf("cutout"),
        "voice_polish" to listOf("voice_polish"), "aspect" to listOf("aspect"), "length" to listOf("target_minutes"), "music" to listOf("music"), "captions" to listOf("captions"), "own_media_only" to listOf("own_media_only"),
    )

    /**
     * The body as the server wants it for a template: every field of an UNTOUCHED governed setting is removed (the server fills it; sending it is a 400), the touched ones stay as [body] (or [extra], the
     * options' own fields, which a body such as the quote does not carry) holds them, and, when [withTemplate], `template` is added. With no template it returns [body] itself.
     * A touched setting with no value is "the plain default": nothing is sent for it and the server drops the template's value.
     */
    fun shape(body: JsonObject, choice: TemplateChoice?, extra: JsonObject = JsonObject(emptyMap()), withTemplate: Boolean = true): JsonObject {
        choice ?: return body
        val hard = choice.touched.filter { it in choice.governs }.toSet()
        val all = governedFields(choice.governs)
        val keep = hard.flatMap { FIELDS_OF[it].orEmpty() }.toSet()
        val out = LinkedHashMap<String, kotlinx.serialization.json.JsonElement>()
        for ((k, v) in body) if (k !in all || k in keep) out[k] = v
        for ((k, v) in extra) if (k in keep && k !in out) out[k] = v
        if (withTemplate) out["template"] = choice.toJson()
        return JsonObject(out)
    }

    private fun governedFields(governs: List<String>): Set<String> = governs.flatMap { FIELDS_OF[it].orEmpty() }.toSet()

    /** The governed fields as the options hold them (what Create would send for them, defaults omitted): the quote carries the touched ones so its expansion, and the price token bound to it, equal Create's. */
    fun fieldsOf(o: CreateOptions): JsonObject = buildJsonObject {
        o.lookChoice.requestLook?.let { put("look", it) }
        o.v2.ingredients?.let { put("ingredients", JsonArray(it.map { id -> JsonPrimitive(id) })) }
        o.v2.sketchStyle?.let { put("sketch_style", it) }
        if (o.v2.split) put("layout", "split")
        if (o.v2.cutout == "key" || o.v2.cutout == "person") put("cutout", o.v2.cutout)
        if (o.v2.polish) put("voice_polish", "on")
        if (o.aspect != "16:9") put("aspect", o.aspect)
        if (o.v2.musicOff) put("music", "off")
        if (!o.captions) put("captions", false)
        o.ownMediaOnly?.let { put("own_media_only", it) }
    }

    // ---- which settings the person changed (compared with the options before the change; the template's own application never counts)

    /** The governed settings that differ between [before] and [after] (length is judged by the callers that change it on purpose: a re-priced minute is not a choice). */
    fun changed(before: CreateOptions, after: CreateOptions, ownBefore: Boolean? = null, ownAfter: Boolean? = null): List<String> = buildList {
        if (before.lookChoice.look != after.lookChoice.look) add("look")
        if (before.v2.ingredients != after.v2.ingredients) add("ingredients")
        if (before.v2.sketchStyle != after.v2.sketchStyle) add("sketch_style")
        if (before.v2.split != after.v2.split) add("layout")
        if (before.v2.cutout != after.v2.cutout) add("cutout")
        if (before.v2.polish != after.v2.polish) add("voice_polish")
        if (before.aspect != after.aspect) add("aspect")
        if (before.v2.musicOff != after.v2.musicOff) add("music")
        if (before.captions != after.captions) add("captions")
        if (ownBefore != ownAfter) add("own_media_only")
    }

    // ---- applying a template: its values become the Create state (so the chip and the sheet show them)

    /** The look a template starts with (look, ingredients and sketch style), kept only if this server lists it; null: the template does not set a look (the person's own stays). */
    fun lookFor(item: TplItem, picker: LookCaps?, v2: V2Caps): Pair<LookChoice, List<String>?>? {
        val look = item.text("look"); val ing = item.list("ingredients"); val style = item.text("sketch_style")
        if (look == null && ing == null && style == null) return null
        val choice = LookChoice(look ?: LookChoice.AUTO)
        if (picker != null && choice.look != LookChoice.AUTO && picker.option(choice.look) == null) return null   // a look this server does not list: leave the person's own
        val ok = ing?.filter { id -> id in V2Rules.ALL && v2.ingredients?.option(id)?.available != false }?.takeIf { it.isNotEmpty() }
        return choice to ok
    }

    /** [o] with the template's values laid in. Length is NOT applied (the chip says the template's length until the person picks one; untouched, it is never sent). */
    fun apply(item: TplItem, o: CreateOptions, picker: LookCaps?, v2caps: V2Caps): CreateOptions {
        var out = o
        lookFor(item, picker, v2caps)?.let { (choice, ing) -> out = out.copy(lookChoice = choice, v2 = out.v2.copy(ingredients = ing, sketchStyle = item.text("sketch_style"))) }
        item.text("aspect")?.let { out = out.copy(platform = "other", aspect = it) }
        item.flag("captions")?.let { out = out.copy(captions = it) }
        var v = out.v2
        item.text("layout")?.let { v = v.copy(split = it == "split") }
        item.text("cutout")?.takeIf { it in V2Rules.CUTOUTS }?.let { v = v.copy(cutout = it) }
        item.text("voice_polish")?.let { v = v.copy(polish = it == "on", tighten = if (it == "on") v.tighten else false) }
        item.text("music")?.takeIf { it == "auto" || it == "off" }?.let { v = v.copy(musicOff = it == "off") }
        return out.copy(v2 = v)
    }

    // ---- the chip and the detail rows

    sealed interface Length {
        data object Recording : Length
        data object Media : Length
        data object Deck : Length
        data object Auto : Length
        /** "30 s", "1 min": the number and unit as the catalog wrote them. */
        data class About(val text: String) : Length
    }

    private val LEN_RE = Regex("^(\\d+(?:\\.\\d+)?) ?(s|min)$")
    fun length(value: String?): Length = when (value) {
        "recording" -> Length.Recording
        "auto_by_media" -> Length.Media
        "deck_suggested" -> Length.Deck
        else -> value?.let { LEN_RE.matchEntire(it) }?.let { Length.About("${it.groupValues[1]} ${it.groupValues[2]}") } ?: Length.Auto
    }

    /** One "It sets" row of the detail. [value] is a token the UI turns into words: look:sketchboard|real|cartoon|auto, style:neon|paper|night, own_media, split, person|key|off, polished, aspect:<id>, on|off. */
    data class SettingRow(val field: String, val value: String, val style: String? = null, val length: Length? = null)

    /** The "It sets" rows: a label and a value per setting a person would recognise. Settings with no plain words are left out. */
    fun rows(item: TplItem): List<SettingRow> {
        val s = item.settings
        val rows = ArrayList<SettingRow>()
        if (s.str("look") != null || s.str("sketch_style") != null) {
            val base = when (s.str("look")) { "whiteboard" -> "sketchboard"; "real" -> "real"; "cartoon" -> "cartoon"; else -> "auto" }
            rows += SettingRow("look", base, style = s.str("sketch_style")?.takeIf { it == "neon" || it == "paper" || it == "night" })
        }
        if (s.bool("own_media_only") == true) rows += SettingRow("own_media_only", "own_media")
        if (s.str("layout") != null) rows += SettingRow("layout", if (s.str("layout") == "split") "split" else "auto")
        if (s.str("cutout") != null) rows += SettingRow("cutout", when (s.str("cutout")) { "person" -> "person"; "key" -> "key"; else -> "off" })
        if (s.str("voice_polish") == "on") rows += SettingRow("voice_polish", "polished")
        s.str("aspect")?.let { rows += SettingRow("aspect", "aspect:$it") }
        if (s["length"] != null) rows += SettingRow("length", "length", length = length(s.str("length")))
        if (s.str("music") != null) rows += SettingRow("music", if (s.str("music") == "off") "off" else "auto")
        if (s.bool("captions") != null) rows += SettingRow("captions", if (s.bool("captions") == true) "on" else "off")
        return rows
    }

    /** R411: what the template will use for sound and background, as tokens: [musicOff], and [background] one of `neon`, `night`, `paper` (a sketch look names its board), `own` (real look) or `auto` (chosen for the video). */
    data class SoundLine(val musicOff: Boolean, val background: String)

    fun soundLine(item: TplItem): SoundLine {
        val s = item.settings
        val board = s.str("look") == "whiteboard" || (s.arr("ingredients")?.any { (it as? kotlinx.serialization.json.JsonPrimitive)?.content == "sketch" } == true) || s["sketch_style"] != null
        val bg = if (board) (when (s.str("sketch_style")) { "neon" -> "neon"; "night" -> "night"; else -> "paper" }) else if (s.str("look") == "real") "own" else "auto"
        return SoundLine(s.str("music") == "off", bg)
    }

    /** "Music: Off · Background: Black with neon drawings", in the app's words (web `soundLine`, strings tpl.sound_line). */
    fun soundText(item: TplItem): String {
        val l = soundLine(item)
        val music = Txt.s(if (l.musicOff) R.string.tpl_val_off else R.string.tpl_val_music_auto)
        val bg = Txt.s(when (l.background) { "neon" -> R.string.tpl_bg_neon; "night" -> R.string.tpl_bg_night; "paper" -> R.string.tpl_bg_paper; "own" -> R.string.tpl_bg_own; else -> R.string.tpl_bg_auto })
        return Txt.s(R.string.tpl_sound_line, music, bg)
    }

    /** The settings sheet section a "Change this" row opens. */
    fun sectionOf(field: String): String = when (field) {
        "cutout", "layout", "voice_polish" -> "recording"
        "aspect", "length" -> "size"
        "music" -> "sound"
        "captions" -> "extras"
        else -> "look"
    }

    // ---- the scaffold: editable [placeholders]
    private val PH_RE = Regex("\\[[^\\[\\]\\n]{1,60}]")
    fun placeholdersOf(scaffold: String): List<String> = PH_RE.findAll(scaffold).map { it.value }.distinct().toList()

    /** The first placeholder of the scaffold that is still in the text (a bracket the person typed themselves never counts). */
    fun unreplaced(text: String, scaffold: String): String? = placeholdersOf(scaffold).firstOrNull { text.contains(it) }

    /** Choosing a template: the scaffold fills an EMPTY prompt (never overwrites what was typed); a prompt that still holds the previous template's untouched scaffold is replaced. */
    data class Inserted(val text: String, val inserted: String?)
    fun scaffoldInsert(text: String, scaffold: String, previous: String?): Inserted {
        if (scaffold.isEmpty()) return Inserted(text, null)
        if (text.isBlank() || (previous != null && text == previous)) return Inserted(scaffold, scaffold)
        return Inserted(text, null)
    }

    /** Removing a template takes out the scaffold it inserted, but only while it is untouched. */
    fun scaffoldRemove(text: String, inserted: String?): String = if (inserted != null && text == inserted) "" else text

    // ---- what is still missing (blocks Create inline, never a modal)
    data class AttachCounts(val photos: Int, val videos: Int, val total: Int, val deck: Boolean, val text: String)
    sealed interface Block {
        data class Slot(val slot: TplSlot, val have: Int, val need: Int) : Block
        data class Placeholder(val token: String) : Block
    }

    /** The first unmet required slot (a video, photos and clips, a presentation, a required text), then the first unreplaced placeholder; null: nothing stands in the way. */
    fun block(item: TplItem, c: AttachCounts): Block? {
        for (slot in item.slots) {
            if (!slot.required) continue
            val need = maxOf(slot.min ?: 1, 1)
            val have = when (slot.kind) { "video_own" -> c.videos; "photos_clips" -> c.total; "deck" -> if (c.deck) 1 else 0; "text" -> if (c.text.isNotBlank()) 1 else 0; else -> null } ?: continue
            if (have < need) return Block.Slot(slot, have, need)
        }
        return unreplaced(c.text, item.scaffold)?.let { Block.Placeholder(it) }
    }

    /** The attach slots still empty (they become dashed "add" tiles in the tray). */
    fun emptySlots(item: TplItem, c: AttachCounts): List<TplSlot> = item.slots.filter { s ->
        s.required && ((s.kind == "video_own" && c.videos < 1) || (s.kind == "photos_clips" && c.total < maxOf(s.min ?: 1, 1)) || (s.kind == "deck" && !c.deck))
    }

    // ---- the server's answers: notes, suggestion, errors
    data class Note(val key: String, val text: String, val fields: List<String>)
    data class Answer(val id: String, val notes: List<Note>, val adaptation: String?) {
        /** One quiet line (the first note; the server sends few). */
        val line: String? get() = notes.firstOrNull()?.text
    }

    /** `template` in a quote, brief or Create answer: {id, version, touched, experimental, notes[], adaptation}. */
    fun answer(raw: JsonObject?): Answer? {
        raw ?: return null
        val id = raw.str("id")?.takeIf { it.isNotBlank() } ?: return null
        val notes = raw.arr("notes")?.mapNotNull { e -> e.asObject()?.let { n ->
            n.str("text")?.trim()?.takeIf { it.isNotEmpty() }?.let { t -> Note(n.str("key").orEmpty(), t.take(300), n.arr("fields")?.mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p.isString }?.content } ?: emptyList()) }
        } } ?: emptyList()
        return Answer(id, notes, raw.str("adaptation"))
    }

    data class Suggestion(val template: String, val rule: String, val line: String)
    /** `template_suggestion` of a quote: {template, rule, line} (the line is already in the app's language). */
    fun suggestion(raw: JsonObject?): Suggestion? {
        raw ?: return null
        val t = raw.str("template")?.takeIf { it.isNotBlank() } ?: return null
        val line = raw.str("line")?.trim()?.takeIf { it.isNotEmpty() } ?: return null
        return Suggestion(t, raw.str("rule").orEmpty(), line)
    }

    val ERRORS = listOf("template_invalid", "template_unknown", "template_version_old", "template_touched_invalid", "template_untouched_value", "template_slot_missing", "template_slot_too_many", "template_slot_kind")
    fun isError(code: String?): Boolean = code != null && code in ERRORS

    /** A slot error keeps the template (the person adds what is missing); every other template error means the choice cannot be used as it is: the template is dropped and the person starts again from the gallery. */
    fun clearsTemplate(code: String?): Boolean = isError(code) && code !in listOf("template_slot_missing", "template_slot_too_many", "template_slot_kind")

    // ---- suggestions (a port of common/template_suggest.py: same rules, same vectors)
    data class Video(val durationS: Double, val hasSpeech: Boolean?)
    data class Facts(val photos: Int = 0, val decks: Int = 0, val videos: List<Video> = emptyList())
    data class SuggestOpts(val available: Collection<String>? = null, val chosen: String? = null, val touched: Boolean = false, val dismissed: Collection<String> = emptyList(), val uploading: Boolean = false)
    data class Suggested(val template: String, val rule: String)

    const val MIN_WORDS_T1 = 4
    const val MIN_SCORE = 3.0
    const val MIN_MARGIN = 1.5
    const val VIDEO_MIN_S = 15.0
    const val VIDEO_MAX_S = 600.0
    const val FAMILY_MIN = 8
    const val FAMILY_MAX = 500
    const val FAMILY_MIN_PHOTOS = 5
    const val SPEECH_VIDEOS_MAX = 2
    private val RULE_TEMPLATE = mapOf("A1" to "slides", "A2" to "lightboard", "A3" to "family_trip")

    fun normalise(text: String?): String =
        java.text.Normalizer.normalize((text ?: "").lowercase(), java.text.Normalizer.Form.NFKD).replace(Regex("[\\u0300-\\u036f]"), "").replace(Regex("[^a-z0-9 ]+"), " ").split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ")

    /** 1 per single-word keyword hit, 2 per phrase hit. A keyword of 5+ letters matches a word that STARTS with it; a shorter one must be the whole word. */
    fun lexicalScores(prompt: String, items: List<TplItem>, ids: Set<String>? = null): Map<String, Double> {
        val text = normalise(prompt); val words = text.split(" ").filter { it.isNotEmpty() }
        val out = LinkedHashMap<String, Double>()
        for (it in items) {
            if (ids != null && it.id !in ids) continue
            val seen = HashSet<String>(); var score = 0.0
            for (kw in it.keywords) {
                val k = normalise(kw)
                if (k.isEmpty() || k in seen) continue
                val hit: Boolean; val pts: Double
                if (' ' in k) { hit = Regex("(^| )" + Regex.escape(k)).containsMatchIn(text); pts = 2.0 }
                else { hit = words.any { w -> w == k || (k.length >= 5 && w.startsWith(k)) }; pts = 1.0 }
                if (hit) { seen += k; score += pts }
            }
            out[it.id] = score
        }
        return out
    }

    /** Which template to suggest, pure and deterministic; never face detection (A2 uses speech, length and one video only; `hasSpeech` null means unknown: no A2). */
    fun suggest(facts: Facts?, prompt: String?, items: List<TplItem>, o: SuggestOpts = SuggestOpts()): Suggested? {
        if (o.chosen != null || o.touched || o.uploading) return null
        val ids = items.map { it.id }.toSet(); val ok = if (o.available != null) ids.filter { it in o.available }.toSet() else ids; val dismissed = o.dismissed.toSet()
        fun allowed(id: String) = id in ok && id !in dismissed
        val photos = maxOf(0, facts?.photos ?: 0); val decks = maxOf(0, facts?.decks ?: 0); val videos = facts?.videos ?: emptyList(); val total = photos + videos.size
        var match: String? = null
        if (decks == 1 && total == 0) match = "A1"
        else if (decks == 0 && videos.size == 1 && photos == 0) {
            val v = videos[0]
            if (v.durationS >= VIDEO_MIN_S && v.durationS <= VIDEO_MAX_S && v.hasSpeech == true) match = "A2"
        } else if (decks == 0 && total in FAMILY_MIN..FAMILY_MAX && photos >= FAMILY_MIN_PHOTOS && videos.count { it.hasSpeech == true } <= SPEECH_VIDEOS_MAX) match = "A3"
        if (match != null) { val t = RULE_TEMPLATE.getValue(match); return if (allowed(t)) Suggested(t, match) else null }   // an attachment rule decides (attachments beat words), even when its template is not offered
        val attached = decks + total > 0
        fun fits(t: TplItem): Boolean {
            if (!attached) return true
            for (sl in t.slots) {
                if (!sl.required) continue
                val need = sl.min ?: 1
                val have = when (sl.kind) { "deck" -> decks; "video_own" -> videos.size; "photos_clips" -> total; else -> null } ?: continue
                if (have < need) return false
            }
            return true
        }
        val cands = items.filter { allowed(it.id) && fits(it) }.map { it.id }.toSet()
        if (normalise(prompt).split(" ").count { it.isNotEmpty() } < MIN_WORDS_T1) return null
        val ranked = lexicalScores(prompt.orEmpty(), items, cands).entries.sortedWith(compareByDescending<Map.Entry<String, Double>> { it.value }.thenBy { it.key })
        if (ranked.isEmpty() || ranked[0].value < MIN_SCORE) return null
        val second = if (ranked.size > 1) ranked[1].value else 0.0
        return if (ranked[0].value - second < MIN_MARGIN) null else Suggested(ranked[0].key, "T1")
    }
}
