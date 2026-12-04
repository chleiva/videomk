package com.videomk.app.core

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/*
 * R474 brand kit (docs/BRAND_KIT.md section 11): what Settings > Brand shows and saves. The Android twin of the web's `lib/brandKit.ts` and the iPhone's `BrandKit.swift`: pure rules
 * (tested in BrandKitTest), then the calls (FeatureApi). The server validates every field again; what is here only keeps a person from sending something that will be refused.
 * Served on the watermark's routes with `?kit=brand`.
 */

data class BrandFont(val id: String, val label: String, val kind: String = "sans")
data class BrandPreview(val background: String, val accent: String, val title: String, val adjusted: Boolean)
data class BrandSettings(val colour: String = BrandRules.DEFAULT_COLOUR, val font: String = "inter", val closingCard: Boolean = true, val line: String = "", val cornerLogo: Boolean = false) {
    /** The PUT body: exactly the five known fields (the server refuses any other). */
    fun toJson(): JsonObject = buildJsonObject { put("colour", colour); put("font", font); put("closing_card", closingCard); put("line", line); put("corner_logo", cornerLogo) }
}

data class BrandView(
    val exists: Boolean, val settings: BrandSettings, val hasLogo: Boolean, val logoUrl: String?,
    /** midnight / paper / sunrise, in that order when present */
    val preview: List<Pair<String, BrandPreview>>, val fonts: List<BrandFont>, val lineMax: Int, val cornerAvailable: Boolean, val logoMaxBytes: Int,
) {
    val adjusted: Boolean get() = preview.any { it.second.adjusted }
}

object BrandRules {
    /** The app's own primary: only what the picker starts on, never saved unless the person saves. */
    const val DEFAULT_COLOUR = "#4b45e0"
    /** A small palette under the hex field (Android has no system colour picker): calm, well-known brand-like colours. */
    val PALETTE = listOf("#4b45e0", "#1a73e8", "#0f9d58", "#e8710a", "#d93025", "#8e24aa", "#00897b", "#202124")

    /** "#1A73E8", "1a73e8", " #abc " -> "#1a73e8" / "#aabbcc"; null for anything that is not a hex colour. */
    fun normaliseColour(raw: String?): String? {
        var s = (raw ?: "").trim()
        if (s.isNotEmpty() && !s.startsWith("#")) s = "#$s"
        val hex = s.drop(1)
        if (!s.startsWith("#") || (hex.length != 3 && hex.length != 6) || !hex.all { it.isDigit() || it.lowercaseChar() in 'a'..'f' }) return null
        val low = hex.lowercase()
        return "#" + if (low.length == 3) low.map { "$it$it" }.joinToString("") else low
    }

    /** The closing line as it will be saved: one line, no control or direction characters, at most [max] characters. */
    fun cleanLine(raw: String, max: Int): String {
        fun bad(c: Int) = c < 0x20 || c in 0x7f..0x9f || c in 0x200b..0x200f || c in 0x202a..0x202e || c in 0x2066..0x2069
        val spaced = buildString { raw.codePoints().forEach { appendCodePoint(if (bad(it)) ' '.code else it) } }
        return spaced.replace(Regex("\\s+"), " ").trimStart().take(max)
    }

    enum class Problem { Colour, Font, Line }
    /** Why the form cannot be saved yet, or null. */
    fun problem(s: BrandSettings, fonts: List<BrandFont>, lineMax: Int): Problem? = when {
        normaliseColour(s.colour) == null -> Problem.Colour
        fonts.none { it.id == s.font } -> Problem.Font
        s.line.length > lineMax -> Problem.Line
        else -> null
    }

    /** GET / PUT / DELETE `watermark?kit=brand` -> what Settings shows; null when the server does not have the feature (the row is then hidden). */
    fun parse(o: JsonObject?): BrandView? {
        val b = o?.obj("brand") ?: return null
        val c = o.obj("capabilities") ?: return null
        val fonts = c.arr("fonts")?.mapNotNull { f -> (f as? JsonObject)?.let { x -> val id = x.str("id"); val label = x.str("label"); if (id != null && label != null) BrandFont(id, label, x.str("kind") ?: "sans") else null } }.orEmpty()
        if (fonts.isEmpty()) return null
        val lineMax = c.num("line_max")?.toInt()?.takeIf { it > 0 } ?: 60
        val saved = b.str("font"); val def = c.str("default_font")
        val font = if (fonts.any { it.id == saved }) saved!! else if (fonts.any { it.id == def }) def!! else fonts[0].id
        val preview = ArrayList<Pair<String, BrandPreview>>()
        b.obj("preview")?.let { p ->
            val order = listOf("midnight", "paper", "sunrise")
            for (k in order + p.keys.sorted().filter { it !in order }) {
                val v = p.obj(k) ?: continue
                val bg = normaliseColour(v.str("background")); val ac = normaliseColour(v.str("accent")); val ti = normaliseColour(v.str("title"))
                if (bg != null && ac != null && ti != null) preview += k to BrandPreview(bg, ac, ti, v.bool("adjusted") == true)
            }
        }
        return BrandView(
            exists = b.bool("exists") == true,
            settings = BrandSettings(normaliseColour(b.str("colour")) ?: DEFAULT_COLOUR, font, b.bool("closing_card") != false, b.str("line")?.let { cleanLine(it, lineMax) } ?: "", b.bool("corner_logo") == true),
            hasLogo = b.bool("has_logo") == true, logoUrl = b.str("logo_url")?.takeIf { it.startsWith("https://") }, preview = preview, fonts = fonts, lineMax = lineMax,
            cornerAvailable = c.obj("corner_logo")?.bool("available") == true, logoMaxBytes = c.obj("logo")?.num("max_bytes")?.toInt()?.takeIf { it > 0 } ?: (2 * 1024 * 1024),
        )
    }

    /** The image types a logo may be (decided again from the content on the server). */
    fun logoAllowed(data: ByteArray): Boolean {
        fun at(i: Int) = if (i < data.size) data[i].toInt() and 0xff else -1
        if (at(0) == 0x89 && at(1) == 0x50 && at(2) == 0x4E && at(3) == 0x47) return true
        if (at(0) == 0xFF && at(1) == 0xD8 && at(2) == 0xFF) return true
        return String(data.copyOfRange(0, minOf(512, data.size)), Charsets.UTF_8).lowercase().contains("<svg")
    }

    /** "#1a73e8" as an ARGB int for drawing; null when it is not a colour. */
    fun argb(hex: String?): Int? = normaliseColour(hex)?.let { (0xFF000000 or it.drop(1).toLong(16)).toInt() }
}

/** The answer of a brand call: the new view, or the server's own sentence (English or Spanish). */
sealed interface BrandResult {
    data class Ok(val view: BrandView?) : BrandResult
    data class Failed(val message: String?) : BrandResult
}
