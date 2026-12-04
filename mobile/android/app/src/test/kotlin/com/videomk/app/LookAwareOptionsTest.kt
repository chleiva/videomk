package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.*
import org.junit.Test

/**
 * R197 look-aware Options and R194 "Only use my media" (docs/LOOK_AWARE_OPTIONS_DESIGN.md, docs/OWN_MEDIA_ONLY.md): which sections each look has, the Colors to Background fit,
 * what a request carries per look (a hidden choice is never sent), the toggle's visibility and body, and "Edit and send again" bringing the attachments back. All pure, no device.
 */
class LookAwareOptionsTest {
    private fun obj(text: String): JsonObject = Json.parseToJsonElement(text).jsonObject

    private val wishes = listOf(
        BackgroundWish("gas-brand-dark", "Purple 3D gas", "with a purple 3D background", "midnight"),
        BackgroundWish("gas-ember-dark", "Warm 3D embers", "with a warm 3D background", "sunrise"),
        BackgroundWish("gas-aurora-dark", "Green 3D aurora", "with a green 3D background", "midnight"),
        BackgroundWish("gas-brand-light", "Light 3D gas", "with a light 3D background", "paper"),
        BackgroundWish("animated", "Any moving background", "with an animated background"), BackgroundWish("none", "Still background", "with a still background"),
    )

    private fun look(id: String, honours: String?) = """{"id": "$id", "label": "$id", "available": true, "allowed": true, "with_photos": ${id in setOf("auto", "real")}, "with_deck": ${id in setOf("auto", "real")}${honours?.let { ", \"honours\": $it" } ?: ""}}"""
    private fun picker(withHonours: Boolean = true): LookCaps = LookCaps.fromJson(obj("""{"look": {"options": [
        ${look("auto", if (withHonours) """["colors","background"]""" else null)}, ${look("real", if (withHonours) """["colors","background"]""" else null)},
        ${look("whiteboard", if (withHonours) "[]" else null)}, ${look("cartoon", if (withHonours) """["colors"]""" else null)}]}}"""))!!
    private fun caps(withHonours: Boolean = true, withWishes: Boolean = true, withPicker: Boolean = true) = Capabilities.FALLBACK.copy(
        looks = if (withWishes) LooksCaps(emptyList(), "auto", wishes) else null, lookPicker = if (withPicker) picker(withHonours) else null)

    private val nothing = LookRules.Attached.NOTHING
    private val photos = LookRules.Attached(photos = true)
    private val deck = LookRules.Attached(deck = true)
    private fun sections(look: String, attached: LookRules.Attached = nothing, c: Capabilities = caps()) = OptionsRules.sections(LookChoice(look), c, attached)

    // decoding

    @Test fun `honours and the theme of a background phrase are read, and absent means the older behaviour`() {
        val p = picker()
        assertEquals(setOf("colors", "background"), p.option("auto")!!.honours); assertEquals(emptySet<String>(), p.option("whiteboard")!!.honours); assertEquals(setOf("colors"), p.option("cartoon")!!.honours)
        assertNull(picker(withHonours = false).option("real")!!.honours)
        val l = LooksCaps.fromJson(obj("""{"backgrounds": {"ask": [{"id": "gas-ember-dark", "label": "Warm", "say": "with a warm 3D background", "theme": "sunrise"}, {"id": "none", "label": "Still", "say": "with a still background", "theme": null}]}}"""))!!
        assertEquals(listOf("sunrise", null), l.wishes.map { it.theme })
    }

    @Test fun `the backend's own capabilities answer decodes with honours per look`() {
        val fx = LookCaps.fromJson(obj(java.io.File("src/debug/assets/looks_en.json").readText()).jsonObject["looks"]!!.jsonObject)!!
        assertEquals(mapOf("auto" to setOf("colors", "background"), "real" to setOf("colors", "background"), "whiteboard" to emptySet(), "cartoon" to setOf("colors")), fx.options.associate { it.id to it.honours })
    }

    // which sections each look has (Colors, Background, the footnote)

    @Test fun `Auto and Real show Colors and Background, Whiteboard neither with its footnote, Cartoon Colors with its footnote`() {
        for (id in listOf("auto", "real")) assertEquals(id, OptionsRules.Sections(colors = true, background = true), sections(id))
        assertEquals(OptionsRules.Sections(colors = false, background = false, footnote = OptionsRules.Footnote.Whiteboard), sections("whiteboard"))
        assertEquals(OptionsRules.Sections(colors = true, background = false, footnote = OptionsRules.Footnote.Cartoon), sections("cartoon"))
    }

    @Test fun `the person's own pictures or slides take the Background away, never the Colors`() {
        for (a in listOf(photos, deck)) for (id in listOf("auto", "real")) assertEquals(OptionsRules.Sections(colors = true, background = false), sections(id, a))
    }

    @Test fun `a server that lists no backgrounds has no Background and no cartoon footnote, but the whiteboard footnote stays`() {
        val c = caps(withWishes = false)
        assertEquals(OptionsRules.Sections(true, false), sections("real", c = c)); assertNull(sections("cartoon", c = c).footnote)
        assertEquals(OptionsRules.Footnote.Whiteboard, sections("whiteboard", c = c).footnote)
    }

    @Test fun `an older server without honours shows both as before, and without the picker there are no Colors and no footnote`() {
        for (id in listOf("auto", "real", "whiteboard", "cartoon")) assertEquals(id, OptionsRules.Sections(true, true), sections(id, c = caps(withHonours = false)))
        val old = caps(withPicker = false)
        assertEquals(OptionsRules.Sections(colors = false, background = true), OptionsRules.sections(LookChoice(), old, nothing))
    }

    // Colors to Background

    @Test fun `Background chips follow the chosen Colors`() {
        assertEquals(wishes, OptionsRules.fit(wishes, null))
        assertEquals(listOf("gas-brand-dark", "gas-aurora-dark", "animated", "none"), OptionsRules.fit(wishes, VideoLook.Midnight).map { it.id })
        assertEquals(listOf("gas-brand-light", "animated", "none"), OptionsRules.fit(wishes, VideoLook.Paper).map { it.id })
        assertEquals(listOf("gas-ember-dark", "animated", "none"), OptionsRules.fit(wishes, VideoLook.Sunrise).map { it.id })
    }

    @Test fun `Colors that do not fit the chosen Background reset it to Auto and say so, ones that fit keep it`() {
        val purple = CreateOptions(backgroundWish = "with a purple 3D background")
        val sunrise = OptionsRules.pickColors(purple, VideoLook.Sunrise, wishes)
        assertEquals(VideoLook.Sunrise, sunrise.options.look); assertNull(sunrise.options.backgroundWish); assertTrue(sunrise.reset)
        val midnight = OptionsRules.pickColors(purple, VideoLook.Midnight, wishes)
        assertEquals("with a purple 3D background", midnight.options.backgroundWish); assertFalse(midnight.reset)
        assertFalse(OptionsRules.pickColors(purple, null, wishes).reset)                                                         // Colors Auto with a 3D Background is fine (the server sets the theme)
        assertFalse(OptionsRules.pickColors(CreateOptions(backgroundWish = "with a still background"), VideoLook.Paper, wishes).reset)
    }

    // the request per look (the design's table)

    private fun body(o: CreateOptions, c: Capabilities, attached: LookRules.Attached = nothing, own: Boolean = true, media: List<String> = emptyList(), library: List<String> = emptyList(), clips: List<String> = emptyList()): JsonObject =
        GenerateBody.build("How rain is made", "r1", OptionsRules.forRequest(o, c, attached, own), media, null, library, null, null, emptyList(), clips, emptyMap())

    private val stale = CreateOptions(minutes = 0.5, look = VideoLook.Sunrise, backgroundWish = "with a purple 3D background", language = "es", resolution = "2160p")

    @Test fun `Whiteboard with a stale Sunrise and Purple sends neither theme nor the phrase`() {
        val b = body(stale.copy(lookChoice = LookChoice("whiteboard")), caps())
        assertEquals("whiteboard", b["look"]!!.jsonPrimitive.content); assertNull(b["theme"]); assertEquals("How rain is made", b["prompt"]!!.jsonPrimitive.content)
        assertEquals("es", b["language"]!!.jsonPrimitive.content); assertEquals("2160p", b["resolution"]!!.jsonPrimitive.content)
        assertNull(b["own_media_only"])
    }

    @Test fun `Cartoon sends the theme and never the background phrase`() {
        val b = body(stale.copy(lookChoice = LookChoice("cartoon")), caps())
        assertEquals("cartoon", b["look"]!!.jsonPrimitive.content); assertEquals("sunrise", b["theme"]!!.jsonPrimitive.content); assertEquals("How rain is made", b["prompt"]!!.jsonPrimitive.content)
    }

    @Test fun `Real sends the theme and the phrase`() {
        val b = body(stale.copy(lookChoice = LookChoice("real"), backgroundWish = "with a warm 3D background"), caps())
        assertEquals("real", b["look"]!!.jsonPrimitive.content); assertEquals("sunrise", b["theme"]!!.jsonPrimitive.content); assertEquals("How rain is made with a warm 3D background", b["prompt"]!!.jsonPrimitive.content)
    }

    @Test fun `Auto sends the phrase and no look, and no theme when Colors is Auto`() {
        val b = body(CreateOptions(backgroundWish = "with a purple 3D background"), caps())
        assertNull(b["look"]); assertNull(b["theme"]); assertEquals("How rain is made with a purple 3D background", b["prompt"]!!.jsonPrimitive.content)
        assertEquals("sunrise", body(CreateOptions(look = VideoLook.Sunrise), caps())["theme"]!!.jsonPrimitive.content)
    }

    @Test fun `own pictures keep a still background - the phrase is not sent with photos, library items or clips`() {
        val o = CreateOptions(backgroundWish = "with a purple 3D background")
        for (kind in listOf(0, 1, 2)) {
            val b = body(o, caps(), photos, media = if (kind == 0) listOf("m1") else emptyList(), library = if (kind == 1) listOf("L1") else emptyList(), clips = if (kind == 2) listOf("c1") else emptyList())
            assertEquals("How rain is made", b["prompt"]!!.jsonPrimitive.content)
        }
    }

    @Test fun `an older server's request is untouched`() {
        val b = body(stale, caps(withPicker = false, withHonours = false))
        assertEquals("sunrise", b["theme"]!!.jsonPrimitive.content); assertEquals("How rain is made with a purple 3D background", b["prompt"]!!.jsonPrimitive.content)
    }

    // Only use my media

    @Test fun `the toggle is shown only when something of the person's own is attached, not for a presentation`() {
        assertFalse(OptionsRules.ownMediaShown(nothing)); assertFalse(OptionsRules.ownMediaShown(deck)); assertTrue(OptionsRules.ownMediaShown(photos))
    }

    @Test fun `own_media_only is sent explicitly true or false when the toggle was shown, and omitted when nothing is attached`() {
        assertTrue(body(CreateOptions(), caps(), photos, own = true, library = listOf("L1"))["own_media_only"]!!.jsonPrimitive.content.toBoolean())
        assertFalse(body(CreateOptions(), caps(), photos, own = false, library = listOf("L1"))["own_media_only"]!!.jsonPrimitive.content.toBoolean())
        assertEquals("false", body(CreateOptions(), caps(), photos, own = false, clips = listOf("c1"))["own_media_only"]!!.jsonPrimitive.content)
        assertNull(body(CreateOptions(), caps(), nothing, own = true)["own_media_only"])                    // nothing attached: no field, whatever the remembered default
        assertNull(body(CreateOptions(), caps(), deck, own = true)["own_media_only"])
        assertNull(body(CreateOptions(ownMediaOnly = true), caps(), photos, own = true, media = emptyList())["own_media_only"])   // the toggle was shown (a clip still uploading) but nothing is in the request
    }

    @Test fun `the toggle is sent on every look, the server decides where it applies`() {
        for (id in listOf("auto", "real", "whiteboard", "cartoon")) assertEquals(id, "true", body(CreateOptions(lookChoice = LookChoice(id)), caps(), photos, media = listOf("m1"))["own_media_only"]!!.jsonPrimitive.content)
    }

    // Edit and send again: the attachments come back

    private fun item(id: String, video: Boolean = false) = MediaPhoto(id, null, "2026-11-29", null, 1, 1, 1, null, kind = if (video) MediaKind.Video else MediaKind.Photo)
    private fun clip(sid: String) = ClipEntry("e-$sid", phase = ClipPhase.Ready, serverId = sid)
    private fun info(id: String, status: String = "ready") = ClipInfo(id, status, false, 3.0, 3.0, false, false, false, null, 1, 1, null, null)

    @Test fun `library items that are gone are left out, found ones are refreshed, unknown ones stay`() = runBlocking {
        val r = AttachRestore.library(listOf(item("a"), item("b", true), item("c"), item("a"))) { id -> when (id) { "a" -> Check.Found(item("a").copy(w = 99)); "b" -> Check.Gone; else -> Check.Unknown } }
        assertEquals(listOf("a", "c"), r.items.map { it.id }); assertEquals(99, r.items[0].w); assertEquals(1, r.gone)
    }

    @Test fun `clips still ready come back, gone or expired ones are left out, the video's room is kept`() = runBlocking {
        val r = AttachRestore.clips(listOf(clip("s1"), clip("s2"), clip("s3"), clip("s4")), room = 3) { id -> when (id) { "s1" -> Check.Found(info("s1")); "s2" -> Check.Gone; else -> Check.Found(info(id, "failed")) } }
        assertEquals(listOf("s1"), r.entries.map { it.serverId }); assertEquals(3, r.gone)
        val unknown = AttachRestore.clips(listOf(clip("s1"), clip("s2")), room = 1) { Check.Unknown }
        assertEquals(listOf("s1"), unknown.entries.map { it.serverId }); assertEquals(1, unknown.gone); assertTrue(unknown.entries.all { it.ready })
    }

    @Test fun `a server answer of not found is gone, any other failure is unknown`() = runBlocking {
        assertEquals(Check.Gone, AttachRestore.ask<Int> { throw ApiError.NotFound })
        assertEquals(Check.Gone, AttachRestore.ask<Int> { throw ClipRefusal(404, "not_found", null, false) })
        assertEquals(Check.Unknown, AttachRestore.ask<Int> { throw ApiError.Network })
        assertEquals(Check.Unknown, AttachRestore.ask<Int> { throw ClipRefusal(503, null, null, false) })
        assertEquals(Check.Found(5), AttachRestore.ask { 5 })
        assertEquals(Check.Gone, AttachRestore.ask<Int> { null })
    }

    @Test fun `a snapshot with nothing in it is empty`() {
        assertTrue(RestoreSnapshot().isEmpty); assertFalse(RestoreSnapshot(library = listOf(item("a"))).isEmpty); assertFalse(RestoreSnapshot(photos = listOf(RestoredPhoto(byteArrayOf(1), null))).isEmpty)
    }

    // one name for the library per language

    @Test fun `the library has one name per language in the strings`() {
        fun strings(dir: String) = java.io.File("src/main/res/$dir").listFiles { f -> f.name.endsWith(".xml") }!!.map { it.readText().replace(Regex("<!--.*?-->", RegexOption.DOT_MATCHES_ALL), "") }
        val en = strings("values").joinToString("\n"); val es = strings("values-es").joinToString("\n")
        for (bad in listOf("My media", "My Media", "Open Media<", "to Media<", "in Media.", "and Media,")) assertFalse("EN says '$bad'", en.contains(bad))
        for (bad in listOf("Mis medios", "Abrir Biblioteca", "y Biblioteca", "de Biblioteca")) assertFalse("ES says '$bad'", es.contains(bad))
        assertTrue(en.contains(">My VideoMK media<")); assertTrue(es.contains(">Mi biblioteca de VideoMK<"))   // R511 (d13c79cb): the picker's title is "My VideoMK media" / "Mi biblioteca de VideoMK"
        // the tab keeps the short word of its design (docs/MEDIA_LIBRARY.md: a "Media" tab; Spanish "Biblioteca", pinned on iOS by AuditRulingTests)
        assertTrue(en.contains("name=\"nav_tab_media\">Media<")); assertTrue(es.contains("name=\"nav_tab_media\">Biblioteca<"))
    }
}
