package com.videomk.app

import com.videomk.app.core.Capabilities
import com.videomk.app.core.CreateOptions
import com.videomk.app.core.CreateSettingsFlag
import com.videomk.app.core.GenerateBody
import com.videomk.app.core.IntakeRequest
import com.videomk.app.core.LookChoice
import com.videomk.app.core.LookRules
import com.videomk.app.core.OptionsRules
import com.videomk.app.core.QuoteRules
import com.videomk.app.core.QuoteResult
import com.videomk.app.core.V2Caps
import com.videomk.app.core.V2Choice
import com.videomk.app.core.V2Layout
import com.videomk.app.core.V2Rules
import com.videomk.app.core.V2Rules.Tile
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** R362 / R363: the state logic, the request fields and the summary text of the one-chip, one-sheet Create (core/CreateSettingsV2.kt). Pure Kotlin, no screen, no network, no model. */
class CreateSettingsV2Test {
    // what the server answers (shapes from docs/MIX_LOOK_R359.md, docs/MUSIC_FLAG_R363.md, docs/LIGHTBOARD_R360.md)
    private val capsJson = Json.parseToJsonElement("""
    {"looks": {"ingredients": {"param": "ingredients", "default": "auto", "title": "What goes in your video", "note": "Pick one or more.",
        "defaults": {"real": ["stock_video","stock_photo","own_media"], "whiteboard": ["sketch"]}, "min": 1,
        "options": [{"id":"stock_video","label":"Stock videos","available":true},{"id":"stock_photo","label":"Stock photos","available":true},
                    {"id":"own_media","label":"Your photos and videos","available":true,"locked_with_media":true,"needs_media":true},
                    {"id":"sketch","label":"Sketchboard","available":true,"style_param":"sketch_style"}],
        "mix": {"available": true, "experimental": true, "min_seconds": 60, "note": "Mix is experimental."}},
      "sketch_style": {"param":"sketch_style","default":"paper","title":"Sketch style","options":[{"id":"paper","label":"Paper"},{"id":"night","label":"Night"},{"id":"neon","label":"Neon"}]}},
     "music": {"param":"music","default":"auto","title":"Music","options":[{"id":"auto","label":"Auto","note":"a"},{"id":"off","label":"Off","note":"b"}]},
     "voice": {"chosen_for_you": true, "options": [], "title": "Voice", "note": "Chosen for you to fit the video"},
     "experimental": {"looks": ["cartoon"], "cutouts": ["person"], "cutout_note": "Cutting you out is experimental."}}
    """).jsonObject
    private val v2caps = V2Caps.fromJson(capsJson)
    private val caps = Capabilities.FALLBACK.copy(v2 = v2caps)
    private val none = LookRules.Attached.NOTHING
    private val media = LookRules.Attached(photos = true)

    private fun body(o: CreateOptions, attached: LookRules.Attached = none, video: Boolean = false, haveMedia: Boolean = false): JsonObject {
        val sent = OptionsRules.forRequest(o, caps, attached, true, video)
        return GenerateBody.build("p", "r1", sent, if (haveMedia) listOf("m1") else emptyList(), null, emptyList(), null, null, emptyList(), emptyList(), emptyMap())
    }
    private fun keys(b: JsonObject) = b.keys

    // ---- the flag
    @Test fun `flag is off in release, on in debug, and the hidden switch wins`() {
        assertFalse(CreateSettingsFlag.enabled(debugBuild = false, override = null))
        assertTrue(CreateSettingsFlag.enabled(debugBuild = true, override = null))
        assertTrue(CreateSettingsFlag.enabled(debugBuild = false, override = true))
        assertFalse(CreateSettingsFlag.enabled(debugBuild = true, override = false))
        // the build default (-PvmkCreateV2=true) turns it on in a release build; the person's switch still wins; absent property = today's behaviour
        assertTrue(CreateSettingsFlag.enabled(debugBuild = false, override = null, buildDefault = true))
        assertFalse(CreateSettingsFlag.enabled(debugBuild = false, override = false, buildDefault = true))
        assertFalse(CreateSettingsFlag.enabled(debugBuild = false, override = null, buildDefault = false))
    }

    @Test fun `seven taps flip the flag and start counting again`() {
        var count = 0; var flips = 0; var cur = false
        repeat(14) { val t = CreateSettingsFlag.tap(count, cur); count = t.count; t.flipTo?.let { cur = it; flips++ } }
        assertEquals(2, flips); assertFalse(cur); assertEquals(0, count)
        assertNull(CreateSettingsFlag.tap(0, false).flipTo)
        assertEquals(true, CreateSettingsFlag.tap(6, false).flipTo)
    }

    // ---- capabilities
    @Test fun `capabilities are read from the contract shapes`() {
        val i = v2caps.ingredients!!
        assertEquals(listOf("sketch"), i.defaults["whiteboard"]); assertEquals(4, i.options.size)
        assertTrue(i.option("own_media")!!.lockedWithMedia); assertTrue(i.mixAvailable); assertEquals(60.0, i.mixMinSeconds, 0.0)
        assertEquals(listOf("paper", "night", "neon"), v2caps.sketchStyle!!.options.map { it.id })
        assertEquals(listOf("auto", "off"), v2caps.music!!.options.map { it.id })
        assertTrue(v2caps.voice!!.chosenForYou); assertEquals(setOf("person"), v2caps.experimentalCutouts)
        assertEquals("Cutting you out is experimental.", v2caps.cutoutNote)
    }

    @Test fun `an older server gives an empty V2 and nothing breaks`() {
        val c = V2Caps.fromJson(JsonObject(emptyMap()))
        assertNull(c.ingredients); assertNull(c.music); assertNull(c.voice)
        assertEquals(listOf("sketch"), V2Rules.defaults("whiteboard", c))
        assertEquals(listOf("stock_video", "stock_photo", "own_media"), V2Rules.defaults("real", c))
    }

    @Test fun `music without an off option or a voice that is not chosen for you is not shown`() {
        val c = V2Caps.fromJson(Json.parseToJsonElement("""{"music":{"options":[{"id":"auto","label":"Auto"}]},"voice":{"chosen_for_you":false,"options":[]}}""").jsonObject)
        assertNull(c.music); assertNull(c.voice)
    }

    // ---- nothing is sent until a default changes
    @Test fun `a request that chooses nothing carries none of the new fields`() {
        val b = body(CreateOptions())
        for (k in listOf("ingredients", "sketch_style", "music", "edit", "look")) assertFalse("$k must be absent", k in keys(b))
    }

    // ---- tiles
    @Test fun `tiles map to looks, and a mix is the real look with the sketchboard among the ingredients`() {
        assertEquals("auto", V2Rules.lookIdOf(Tile.Auto)); assertEquals("whiteboard", V2Rules.lookIdOf(Tile.Sketch))
        assertEquals("real", V2Rules.lookIdOf(Tile.Mix)); assertEquals("real", V2Rules.lookIdOf(Tile.Real)); assertEquals("cartoon", V2Rules.lookIdOf(Tile.Cartoon))
        val v = V2Rules.afterTile(Tile.Mix, V2Choice(), v2caps)
        assertEquals(listOf("stock_video", "stock_photo", "own_media", "sketch"), v.ingredients)
        assertEquals(Tile.Mix, V2Rules.tileOf(LookChoice("real"), v, v2caps, ownAttached = true))
        assertEquals(Tile.Mix, V2Rules.tileOf(LookChoice("real"), v, v2caps, ownAttached = false))
        assertEquals(Tile.Real, V2Rules.tileOf(LookChoice("real"), V2Choice(), v2caps, true))
        assertEquals(Tile.Sketch, V2Rules.tileOf(LookChoice("whiteboard"), V2Choice(), v2caps, false))
        assertEquals(Tile.Cartoon, V2Rules.tileOf(LookChoice("cartoon"), V2Choice(), v2caps, false))
        assertEquals(Tile.Auto, V2Rules.tileOf(LookChoice(), V2Choice(), v2caps, false))
    }

    @Test fun `Sketch sends the whiteboard look and no ingredients until something is changed`() {
        val o = CreateOptions(lookChoice = LookChoice("whiteboard"))
        val b = body(o)
        assertEquals("whiteboard", b["look"]!!.jsonPrimitive.content); assertFalse("ingredients" in keys(b)); assertFalse("sketch_style" in keys(b))
    }

    @Test fun `Mix sends look real, the ingredients with sketch, and drops my media when nothing is attached`() {
        val o = CreateOptions(lookChoice = LookChoice("real"), v2 = V2Rules.afterTile(Tile.Mix, V2Choice(), v2caps))
        val b = body(o)
        assertEquals("real", b["look"]!!.jsonPrimitive.content)
        assertEquals(listOf("stock_video", "stock_photo", "sketch"), b["ingredients"]!!.jsonArray.map { it.jsonPrimitive.content })
        val withMedia = body(o, media, haveMedia = true)
        assertEquals(listOf("stock_video", "stock_photo", "own_media", "sketch"), withMedia["ingredients"]!!.jsonArray.map { it.jsonPrimitive.content })
    }

    @Test fun `a picked set equal to the look's default is not sent`() {
        val o = CreateOptions(lookChoice = LookChoice("real"), v2 = V2Choice(ingredients = listOf("stock_video", "stock_photo", "own_media")))
        assertFalse("ingredients" in keys(body(o)))
        val o2 = o.copy(v2 = V2Choice(ingredients = listOf("stock_video")))
        assertEquals(listOf("stock_video"), body(o2)["ingredients"]!!.jsonArray.map { it.jsonPrimitive.content })
    }

    @Test fun `Cartoon and Auto never send ingredients or a style`() {
        val v = V2Choice(ingredients = listOf("sketch", "stock_video"), sketchStyle = "neon")
        assertFalse("ingredients" in keys(body(CreateOptions(lookChoice = LookChoice("cartoon"), v2 = v))))
        assertFalse("sketch_style" in keys(body(CreateOptions(lookChoice = LookChoice("cartoon"), v2 = v))))
        assertFalse("ingredients" in keys(body(CreateOptions(lookChoice = LookChoice(), v2 = v))))
        assertFalse("sketch_style" in keys(body(CreateOptions(lookChoice = LookChoice(), v2 = v))))
    }

    @Test fun `choosing Auto hands ingredients, style, cut-out and split back to the agent but keeps the music choice`() {
        val v = V2Choice(ingredients = listOf("sketch"), sketchStyle = "neon", cutout = "person", split = true, musicOff = true)
        val a = V2Rules.afterTile(Tile.Auto, v, v2caps)
        assertEquals(V2Choice(musicOff = true), a)
    }

    // ---- ingredient chips
    @Test fun `the last ingredient cannot be turned off`() {
        val r = V2Rules.toggle("sketch", LookChoice("whiteboard"), V2Choice(), v2caps, false)
        assertEquals(V2Rules.Toggle.Blocked.Last, r)
    }

    @Test fun `my media is dimmed with nothing attached and locked on while media is attached`() {
        assertEquals(V2Rules.Toggle.Blocked.NeedMedia, V2Rules.toggle("own_media", LookChoice("real"), V2Choice(), v2caps, false))
        assertEquals(V2Rules.Toggle.Blocked.Locked, V2Rules.toggle("own_media", LookChoice("real"), V2Choice(), v2caps, true))
        assertTrue(V2Rules.effective(LookChoice("real"), V2Choice(ingredients = listOf("stock_video")), v2caps, true).contains("own_media"))
        assertFalse(V2Rules.effective(LookChoice("real"), V2Choice(), v2caps, false).contains("own_media"))
    }

    @Test fun `ticking sketch under Real makes a mix, and sketch alone is the whiteboard look again`() {
        val c = LookChoice("real")
        val mix = V2Rules.toggle("sketch", c, V2Choice(), v2caps, false) as V2Rules.Toggle.Changed
        assertEquals("real", mix.choice.look); assertEquals(Tile.Mix, V2Rules.tileOf(mix.choice, mix.v2, v2caps, false))
        // untick the stock ones one by one: the last unticking leaves sketch alone = whiteboard
        val s1 = V2Rules.toggle("stock_video", mix.choice, mix.v2, v2caps, false) as V2Rules.Toggle.Changed
        val s2 = V2Rules.toggle("stock_photo", s1.choice, s1.v2, v2caps, false) as V2Rules.Toggle.Changed
        assertEquals("whiteboard", s2.choice.look); assertEquals(Tile.Sketch, V2Rules.tileOf(s2.choice, s2.v2, v2caps, false))
        // and a stock ingredient ticked under the whiteboard look turns it into a mix on the real look
        val back = V2Rules.toggle("stock_video", s2.choice, s2.v2, v2caps, false) as V2Rules.Toggle.Changed
        assertEquals("real", back.choice.look); assertEquals(Tile.Mix, V2Rules.tileOf(back.choice, back.v2, v2caps, false))
    }

    @Test fun `ingredients are not for Auto or Cartoon and an unavailable sketchboard cannot be ticked`() {
        assertEquals(V2Rules.Toggle.Blocked.NotHere, V2Rules.toggle("sketch", LookChoice("cartoon"), V2Choice(), v2caps, false))
        val off = V2Caps.fromJson(Json.parseToJsonElement("""{"looks":{"ingredients":{"options":[{"id":"stock_video","label":"a"},{"id":"sketch","label":"s","available":false}]}}}""").jsonObject)
        assertEquals(V2Rules.Toggle.Blocked.Unavailable, V2Rules.toggle("sketch", LookChoice("real"), V2Choice(), off, false))
    }

    // ---- sketch style
    @Test fun `the style row follows the sketchboard and is sent only when picked`() {
        assertTrue(V2Rules.showsStyle(LookChoice("whiteboard"), V2Choice(), v2caps, false))
        assertTrue(V2Rules.showsStyle(LookChoice("real"), V2Choice(ingredients = listOf("stock_video", "sketch")), v2caps, false))
        assertFalse(V2Rules.showsStyle(LookChoice("real"), V2Choice(), v2caps, false))
        assertEquals("neon", body(CreateOptions(lookChoice = LookChoice("whiteboard"), v2 = V2Choice(sketchStyle = "neon")))["sketch_style"]!!.jsonPrimitive.content)
        // a style kept in memory under Real (no sketchboard) is never sent
        assertFalse("sketch_style" in keys(body(CreateOptions(lookChoice = LookChoice("real"), v2 = V2Choice(sketchStyle = "night")))))
    }

    // ---- Your recording
    @Test fun `cut-out and split are top-level fields, never inside edit, and only with a recording and the sketchboard`() {
        val v = V2Choice(cutout = "person", split = true, dub = "es")
        val sketch = CreateOptions(lookChoice = LookChoice("whiteboard"), v2 = v)
        val b = body(sketch, media, video = true)
        assertEquals("person", b["cutout"]!!.jsonPrimitive.content); assertEquals("split", b["layout"]!!.jsonPrimitive.content)
        val edit = b["edit"]!!.jsonObject
        assertFalse("cutout" in edit.keys); assertFalse("layout" in edit.keys)
        assertEquals("es", edit["dub"]!!.jsonObject["language"]!!.jsonPrimitive.content)   // dubbing has no typed field: stays in edit.dub
        val none0 = body(sketch, none, video = false)
        assertFalse("edit" in keys(none0)); assertFalse("cutout" in keys(none0)); assertFalse("layout" in keys(none0))
        val real = body(CreateOptions(lookChoice = LookChoice("real"), v2 = v), media, video = true)
        assertFalse("cutout" in real.keys); assertFalse("layout" in real.keys); assertEquals("es", real["edit"]!!.jsonObject["dub"]!!.jsonObject["language"]!!.jsonPrimitive.content)
    }

    @Test fun `cut-out off sends nothing and key is a plain cut-out`() {
        val k = body(CreateOptions(lookChoice = LookChoice("whiteboard"), v2 = V2Choice(cutout = "key")), media, video = true)
        assertEquals("key", k["cutout"]!!.jsonPrimitive.content); assertFalse("layout" in k.keys); assertFalse("edit" in k.keys)
        val off = body(CreateOptions(lookChoice = LookChoice("whiteboard"), v2 = V2Choice(cutout = "off")), media, video = true)
        assertFalse("edit" in keys(off)); assertFalse("cutout" in keys(off)); assertFalse("layout" in keys(off))
    }

    @Test fun `the review options and the quote body carry the same top-level fields, and the token inputs differ per choice`() {
        val o = OptionsRules.forRequest(CreateOptions(lookChoice = LookChoice("whiteboard"), v2 = V2Choice(cutout = "person", split = true)), caps, media, true, true)
        val review = IntakeRequest("make it", o, 1).toJson()["options"]!!.jsonObject
        assertEquals("person", review["cutout"]!!.jsonPrimitive.content); assertEquals("split", review["layout"]!!.jsonPrimitive.content); assertFalse("edit" in review.keys)
        val q = QuoteRules.inputs(o, emptyList(), emptyMap(), emptyList(), 1, pendingVideoSeconds = listOf(30.0), usedSeconds = 60)
        val qb = q.toJson()
        assertEquals("person", qb["cutout"]!!.jsonPrimitive.content); assertEquals("split", qb["layout"]!!.jsonPrimitive.content)
        assertEquals("key", q.copy(cutout = "key").toJson()["cutout"]!!.jsonPrimitive.content)   // a different choice is a different question (re-review)
        assertTrue(q != q.copy(cutout = "key"))
        val plain = q.copy(cutout = "off", split = false).toJson()
        assertFalse("cutout" in plain.keys); assertFalse("layout" in plain.keys)
        val credits = IntakeRequest("make it", o, 1, creditsFor = qb).toJson()["credits_for"]!!.jsonObject
        assertEquals("person", credits["cutout"]!!.jsonPrimitive.content)
    }

    @Test fun `capabilities cutout and layout give the labels, the order and the experimental flags`() {
        val c = V2Caps.fromJson(Json.parseToJsonElement("""{"cutout":{"param":"cutout","options":[{"id":"key","label":"Chroma","experimental":false},{"id":"person","label":"Person cut","experimental":true},{"id":"off","label":"Off","experimental":false}]},
            "layout":{"options":[{"id":"auto","label":"Auto"},{"id":"split","label":"Video beside the sketchboard"}]},"experimental":{"cutouts":["key"]}}""").jsonObject)
        assertEquals(listOf("key", "person", "off"), c.cutoutModes()); assertEquals("Chroma", c.cutoutLabel("key"))
        assertFalse(c.cutoutExperimental("key")); assertTrue(c.cutoutExperimental("person"))   // the per-option flag beats the older list
        assertEquals("Off", c.cutoutLabel("off")); assertEquals("Video beside the sketchboard", c.splitLabel())
        val old = V2Caps.fromJson(Json.parseToJsonElement("""{}""").jsonObject)
        assertEquals(V2Rules.CUTOUTS, old.cutoutModes()); assertTrue(old.cutoutExperimental("person")); assertFalse(old.cutoutExperimental("key")); assertNull(old.splitLabel())
    }

    @Test fun `the quote answer's plain note and ignored key are read`() {
        val r = QuoteResult.fromJson(Json.parseToJsonElement("""{"credits":10,"edit_note":"The cut-out and the side-by-side layout need your own video, so they were not used.","edit_fields_ignored":"fields_no_recording"}""").jsonObject)!!
        assertEquals("fields_no_recording", r.editFieldsIgnored); assertTrue(r.editNote!!.startsWith("The cut-out"))
        val plain = QuoteResult.fromJson(Json.parseToJsonElement("""{"credits":10}""").jsonObject)!!
        assertNull(plain.editNote); assertNull(plain.editFieldsIgnored)
    }

    // ---- Sound
    @Test fun `music is sent only when Off, and only where the server lists it`() {
        assertEquals("off", body(CreateOptions(v2 = V2Choice(musicOff = true)))["music"]!!.jsonPrimitive.content)
        assertFalse("music" in keys(body(CreateOptions(v2 = V2Choice(musicOff = false)))))
        val old = Capabilities.FALLBACK
        val sent = OptionsRules.forRequest(CreateOptions(v2 = V2Choice(musicOff = true)), old, none, true)
        assertFalse(sent.v2.musicOff)
    }

    @Test fun `the brief gets the same fields as generate`() {
        val o = OptionsRules.forRequest(CreateOptions(lookChoice = LookChoice("whiteboard"), v2 = V2Choice(sketchStyle = "night", musicOff = true)), caps, none, true)
        val opts = IntakeRequest("a prompt of words", o, 0).toJson()["options"]!!.jsonObject
        assertEquals("night", opts["sketch_style"]!!.jsonPrimitive.content); assertEquals("off", opts["music"]!!.jsonPrimitive.content); assertEquals("whiteboard", opts["look"]!!.jsonPrimitive.content)
    }

    // ---- the chip
    @Test fun `the summary says format, length and only what is not Auto`() {
        assertEquals("Shorts · about 30 s", V2Rules.summary("Shorts", "about 30 s", V2Rules.lookPart(Tile.Auto, "Auto", null), null))
        assertEquals("YouTube · 2 min · Sketch neon", V2Rules.summary("YouTube", "2 min", V2Rules.lookPart(Tile.Sketch, "Sketch", "Neon"), null))
        assertEquals("Shorts · about 30 s · Mix paper · 2 changed", V2Rules.summary("Shorts", "about 30 s", V2Rules.lookPart(Tile.Mix, "Mix", "Paper"), "2 changed"))
        assertEquals("Shorts · 1 min · Real", V2Rules.summary("Shorts", "1 min", V2Rules.lookPart(Tile.Real, "Real", null), null))
        assertEquals("Shorts · 45 s · Cartoon", V2Rules.summary("Shorts", "45 s", V2Rules.lookPart(Tile.Cartoon, "Cartoon", "Neon"), null))   // a style never shows for cartoon
        assertEquals("Mix", V2Rules.lookPart(Tile.Mix, "Mix", null))
    }

    @Test fun `TalkBack hears commas instead of the dot`() {
        assertEquals("Shorts, about 30 s, Mix paper, 2 changed", V2Rules.spoken("Shorts · about 30 s · Mix paper · 2 changed"))
    }

    @Test fun `changed counts the choices away from their defaults and never the look or the length`() {
        assertEquals(0, V2Rules.changedCount(CreateOptions(), V2Choice()))
        assertEquals(2, V2Rules.changedCount(CreateOptions(captions = false, resolution = "4k"), V2Choice()))
        assertEquals(4, V2Rules.changedCount(CreateOptions(coldOpen = true, language = "es"), V2Choice(musicOff = true, dub = "fr")))
        assertEquals(3, V2Rules.changedCount(CreateOptions(watermarkMode = "none"), V2Choice(cutout = "person", split = true)))
    }

    @Test fun `no credit number is written anywhere in the sheet's strings`() {
        val dir = java.io.File("src/main/res")
        for (f in listOf("values/strings_create_v2.xml", "values-es/strings_create_v2.xml")) {
            val text = java.io.File(dir, f).readText()
            assertFalse("$f writes a multiplier", Regex("\\b\\d+x\\b").containsMatchIn(text))
            assertFalse("$f writes a bolt", text.contains("⚡"))
            assertFalse("$f says a price word with a number", Regex("(?i)\\d+\\s*(credits|créditos)").containsMatchIn(text))
        }
    }

    // ---- layout
    @Test fun `with the keyboard open the tray is one row of 36 dp thumbnails and the duplicates pill is dropped`() {
        assertEquals(V2Layout.Tray(56, showDuplicates = true, showCounterRow = true), V2Layout.tray(false))
        assertEquals(V2Layout.Tray(36, showDuplicates = false, showCounterRow = true), V2Layout.tray(true))
    }

    @Test fun `suggestions show only on an empty prompt and the dock order keeps them below the tray`() {
        assertTrue(V2Layout.showSuggestions(promptEmpty = true, typing = false, listening = false, locked = false))
        assertFalse(V2Layout.showSuggestions(false, false, false, false)); assertFalse(V2Layout.showSuggestions(true, true, false, false))
        assertTrue(V2Layout.DOCK_ORDER.indexOf("tray") < V2Layout.DOCK_ORDER.indexOf("suggestions"))
        assertTrue(V2Layout.DOCK_ORDER.indexOf("suggestions") < V2Layout.DOCK_ORDER.indexOf("summaryChip"))
        assertTrue(V2Layout.DOCK_ORDER.indexOf("summaryChip") < V2Layout.DOCK_ORDER.indexOf("tools"))
        assertEquals(2, V2Layout.CHIP_MAX_LINES)
    }
}
