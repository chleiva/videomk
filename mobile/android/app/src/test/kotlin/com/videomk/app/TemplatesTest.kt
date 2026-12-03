package com.videomk.app

import com.videomk.app.core.Capabilities
import com.videomk.app.core.CreateOptions
import com.videomk.app.core.GenerateBody
import com.videomk.app.core.IntakeRequest
import com.videomk.app.core.QueueCodec
import com.videomk.app.core.QueuedCreate
import com.videomk.app.core.QuoteInputs
import com.videomk.app.core.QuoteResult
import com.videomk.app.core.QuoteRules
import com.videomk.app.core.OptionsRules
import com.videomk.app.core.LookRules
import com.videomk.app.core.TemplateChoice
import com.videomk.app.core.TemplateParse
import com.videomk.app.core.TemplateRules
import com.videomk.app.core.TemplateRules.Facts
import com.videomk.app.core.TemplateRules.SuggestOpts
import com.videomk.app.core.TemplateRules.Video
import com.videomk.app.core.TplItem
import com.videomk.app.core.V2Caps
import com.videomk.app.core.V2Choice
import com.videomk.app.core.V2Rules
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * Templates on Android (core/Templates.kt, docs/TEMPLATES_R387.md): the catalog comes from the server (here the real catalog of the repository, in one language like `capabilities.templates`), a template's values
 * are SOFT, what the person changed is HARD, and the request carries `template {id, version, touched}` plus ONLY the touched settings. The quote, the request check and Create must agree (same price token).
 * Pure Kotlin: no screen, no network, no model.
 */
class TemplatesTest {
    private val catalog: JsonObject = Json.parseToJsonElement(File("../../../backend/lambdas/common/data/templates_catalog.json").readText()).jsonObject

    private fun caps(lang: String = "en", enabled: Boolean = true, items: List<JsonObject>? = null): JsonObject = buildJsonObject {
        put("enabled", enabled); put("available", true)
        put("items", JsonArray(items ?: catalog["templates"]!!.jsonArray.map { it.jsonObject }.map { t ->
            buildJsonObject {
                put("id", t["id"]!!); put("version", t["version"]!!); put("order", t["order"]!!); put("name", t["name"]!!.jsonObject[lang]!!); put("promise", t["promise"]!!.jsonObject[lang]!!)
                put("gated", t["gated"]!!); put("experimental", JsonPrimitive(t["experimental"]?.jsonPrimitive?.content == "true"))
                put("slots", JsonArray(t["slots"]!!.jsonArray.map { s -> buildJsonObject { for ((k, v) in s.jsonObject) if (k != "label") put(k, v); put("label", s.jsonObject["label"]!!.jsonObject[lang]!!) } }))
                put("settings", t["settings"]!!); put("changeable", t["changeable"]!!); put("scaffold", t["scaffold"]!!.jsonObject[lang]!!)
                put("keywords", t["keywords"]!!.jsonObject[lang]!!); put("keywords_all", t["keywords"]!!)
                put("preview", buildJsonObject { put("image", JsonPrimitive(null as String?)); put("loop", JsonPrimitive(null as String?)); put("placeholder", true) })
            }
        }))
    }

    private val items: List<TplItem> by lazy { TemplateParse.fromJson(caps())!!.items }
    private fun get(id: String) = items.first { it.id == id }
    private val v2caps = V2Caps.fromJson(Json.parseToJsonElement("""{"voice_polish":{"available":true,"tighten":{"available":true}},"soften":{"available":true},"music":{"options":[{"id":"auto"},{"id":"off"}]}}""").jsonObject)

    private fun optionsFor(id: String, base: CreateOptions = CreateOptions()): CreateOptions {
        val item = get(id)
        return TemplateRules.apply(item, base.copy(template = null), null, v2caps).copy(template = TemplateChoice.of(item))
    }
    private fun generate(o: CreateOptions, haveMedia: Boolean = false, deck: String? = null): JsonObject {
        val sent = OptionsRules.forRequest(o, Capabilities.FALLBACK.copy(v2 = v2caps), LookRules.Attached(photos = haveMedia), true, video = haveMedia)
        return GenerateBody.build("p", "r1", sent, if (haveMedia) listOf("m1") else emptyList(), null, emptyList(), null, deck, emptyList(), emptyList(), emptyMap())
    }
    private val governed = listOf("look", "ingredients", "sketch_style", "layout", "cutout", "voice_polish", "aspect", "target_minutes", "music", "captions", "own_media_only")
    /** The request fields of the settings this template governs (a setting it does not govern is an ordinary field and travels as always). */
    private fun governedBy(id: String): List<String> = get(id).governs.flatMap { TemplateRules.FIELDS_OF[it].orEmpty() }

    // ---- visibility: the gallery exists only where the server lists templates
    @Test fun `the catalog's templates come in order with slots, settings and the Experimental flag`() {
        assertEquals(listOf("lightboard", "family_trip", "slides", "explainer", "quick_tips", "promo"), items.take(6).map { it.id })
        assertTrue(get("lightboard").experimental); assertFalse(get("slides").experimental)
        assertEquals("video_own", get("lightboard").slots[0].kind); assertTrue(get("lightboard").slots[0].required)
        assertEquals(listOf("sketch_style", "cutout", "music"), get("lightboard").changeable)   // R411: music is the last row of every template
        assertTrue("both languages of the keywords are read", get("slides").keywords.size > get("slides").keywords.distinct().size / 2 && get("explainer").keywords.any { it.startsWith("pizarra") })
    }

    @Test fun `knob off, no items, no templates block or garbage means not offered`() {
        assertNull(TemplateParse.fromJson(null)); assertNull(TemplateParse.fromJson(caps(enabled = false)))
        assertNull(TemplateParse.fromJson(caps(items = emptyList())))
        assertNull(TemplateParse.fromJson(Json.parseToJsonElement("""{"enabled":true,"items":[{"id":"x"},3,null]}""").jsonObject))
        assertNull(Capabilities.fromJson(Json.parseToJsonElement("""{"aspects":[{"id":"16:9","ready":true}],"resolutions":[{"id":"1080p"}]}""").jsonObject).templates)
    }

    @Test fun `capabilities carry templates, polish and soften from the server and an older server has none`() {
        val full = buildJsonObject {
            put("aspects", Json.parseToJsonElement("""[{"id":"16:9","ready":true}]""")); put("resolutions", Json.parseToJsonElement("""[{"id":"1080p"}]"""))
            put("templates", caps()); put("voice_polish", Json.parseToJsonElement("""{"available":true,"title":"Polish my voice","tighten":{"available":false}}""")); put("soften", Json.parseToJsonElement("""{"available":true}"""))
        }
        val c = Capabilities.fromJson(full)
        assertNotNull(c.templates); assertTrue(c.v2.polish!!.available); assertFalse(c.v2.polish!!.tightenAvailable); assertTrue(c.v2.soften!!.available)
        val old = Capabilities.fromJson(buildJsonObject { put("aspects", Json.parseToJsonElement("""[{"id":"16:9","ready":true}]""")); put("resolutions", Json.parseToJsonElement("""[{"id":"1080p"}]""")) })
        assertNull(old.templates); assertNull(old.v2.polish); assertNull(old.v2.soften)
    }

    @Test fun `a preview that is not https is never kept`() {
        val bad = caps(items = listOf(buildJsonObject {
            val t = caps()["items"]!!.jsonArray[0].jsonObject
            for ((k, v) in t) if (k != "preview") put(k, v)
            put("preview", Json.parseToJsonElement("""{"image":"javascript:alert(1)","loop":"http://x/y.mp4","placeholder":false}"""))
        }))
        assertEquals(null, TemplateParse.fromJson(bad)!!.items[0].preview.image)
        assertTrue(TemplateParse.fromJson(bad)!!.items[0].preview.placeholder)
    }

    // ---- the request: template = soft defaults plus hard user taps
    @Test fun `no template gives the very same body and nothing is added`() {
        val o = CreateOptions()
        assertEquals(generate(o), generate(o.copy(template = null)))
        assertFalse(generate(o).containsKey("template"))
        val b = generate(o)
        assertTrue(TemplateRules.shape(b, null) === b)
        assertFalse(IntakeRequest("a prompt of words", o, 0).toJson().containsKey("template"))
    }

    @Test fun `a chosen template with nothing touched sends only the template object, never a setting`() {
        val o = optionsFor("lightboard")
        val b = generate(o, haveMedia = true)
        for (k in governedBy("lightboard")) assertFalse("$k must not be sent untouched", b.containsKey(k))
        assertEquals(buildJsonObject { put("id", "lightboard"); put("version", get("lightboard").version); put("touched", JsonArray(emptyList())) }, b["template"])
    }

    @Test fun `a touched setting is sent as the person chose it and named in touched`() {
        val o = optionsFor("lightboard")
        val after = o.copy(v2 = o.v2.copy(cutout = "key"))
        assertEquals(listOf("cutout"), TemplateRules.changed(o, after))
        val touchedOpts = after.copy(template = after.template!!.touch(TemplateRules.changed(o, after)))
        val b = generate(touchedOpts, haveMedia = true)
        assertEquals("key", b["cutout"]!!.jsonPrimitive.content)
        assertEquals(listOf("cutout"), b["template"]!!.jsonObject["touched"]!!.jsonArray.map { it.jsonPrimitive.content })
        for (k in governedBy("lightboard") - "cutout") assertFalse("$k must not be sent", b.containsKey(k))
    }

    @Test fun `touching a setting back to the plain default sends nothing for it (the server drops the template value)`() {
        val o = optionsFor("explainer")
        val captionsOff = o.copy(captions = false); val back = captionsOff.copy(captions = true)
        val t = back.template!!.touch(TemplateRules.changed(o, captionsOff) + TemplateRules.changed(captionsOff, back))
        val b = generate(back.copy(template = t))
        assertFalse(b.containsKey("captions"))
        assertEquals(listOf("captions"), b["template"]!!.jsonObject["touched"]!!.jsonArray.map { it.jsonPrimitive.content })
    }

    @Test fun `touched names the template does not govern are dropped and a sent setting the template does not govern is kept`() {
        val c = TemplateChoice.of(get("slides")).touch(listOf("cutout", "length", "music"))
        assertEquals(listOf("length", "music"), c.touched)
        // slides does not govern voice_polish: a polish the person chose is an ordinary field and stays
        val o = optionsFor("slides").let { it.copy(v2 = it.v2.copy(polish = true)) }
        val b = generate(o, haveMedia = true)
        assertEquals("on", b["voice_polish"]!!.jsonPrimitive.content)
    }

    @Test fun `the length is the template's until the person picks one`() {
        val o = optionsFor("family_trip")
        assertFalse(generate(o, haveMedia = true).containsKey("target_minutes"))
        val picked = o.copy(minutes = 2.0, template = o.template!!.touch(listOf("length")))
        assertEquals(2.0, generate(picked, haveMedia = true)["target_minutes"]!!.jsonPrimitive.content.toDouble(), 0.0)
        assertEquals(TemplateRules.Length.Media, TemplateRules.length("auto_by_media"))
        assertEquals(TemplateRules.Length.Recording, TemplateRules.length("recording"))
        assertEquals(TemplateRules.Length.Deck, TemplateRules.length("deck_suggested"))
        assertEquals(TemplateRules.Length.About("30 s"), TemplateRules.length("30 s")); assertEquals(TemplateRules.Length.About("1 min"), TemplateRules.length("1 min"))
        assertEquals(TemplateRules.Length.Auto, TemplateRules.length("soon"))
    }

    @Test fun `applying a template lays its values into the Create state`() {
        val o = optionsFor("lightboard")
        assertEquals("whiteboard", o.lookChoice.look); assertEquals(listOf("sketch"), o.v2.ingredients); assertEquals("neon", o.v2.sketchStyle)
        assertTrue(o.v2.split); assertEquals("person", o.v2.cutout); assertTrue(o.v2.polish); assertFalse(o.v2.tighten)
        assertEquals("16:9", o.aspect); assertTrue(o.captions); assertTrue("R411: the person's voice carries a lightboard video", o.v2.musicOff)
        val q = optionsFor("quick_tips")
        assertEquals("9:16", q.aspect); assertEquals("other", q.platform); assertEquals("auto", q.lookChoice.look)
        // a template that does not set a look leaves the person's own
        val keep = TemplateRules.apply(get("slides").let { it.copy(settings = JsonObject(it.settings - "look")) }, CreateOptions(lookChoice = com.videomk.app.core.LookChoice("cartoon")), null, v2caps)
        assertEquals("cartoon", keep.lookChoice.look)
    }

    @Test fun `changed finds only what the person changed and never counts the template's own application`() {
        val o = optionsFor("explainer")
        assertEquals(emptyList<String>(), TemplateRules.changed(o, o))
        assertEquals(listOf("aspect"), TemplateRules.changed(o, o.copy(aspect = "9:16")))
        assertEquals(listOf("music"), TemplateRules.changed(o, o.copy(v2 = o.v2.copy(musicOff = true))))
        assertEquals(listOf("sketch_style"), TemplateRules.changed(o, o.copy(v2 = o.v2.copy(sketchStyle = "night"))))
        assertEquals(listOf("own_media_only"), TemplateRules.changed(o, o, true, false))
    }

    @Test fun `the quote, the request check and Create agree on the template and on the touched fields`() {
        for (id in listOf("lightboard", "family_trip", "slides", "explainer", "quick_tips", "promo")) {
            val o = optionsFor(id)
            val touchedSets = listOf(emptyList(), listOf("music"), listOf("captions", "aspect"))
            for (touched in touchedSets) {
                val t = o.template!!.touch(touched)
                var oo = o.copy(template = t)
                if ("music" in touched) oo = oo.copy(v2 = oo.v2.copy(musicOff = true))
                if ("captions" in touched) oo = oo.copy(captions = false)
                if ("aspect" in touched) oo = oo.copy(aspect = "9:16")
                val create = generate(oo, haveMedia = true)
                val quote = QuoteRules.inputs(OptionsRules.forRequest(oo, Capabilities.FALLBACK.copy(v2 = v2caps), LookRules.Attached(photos = true), true, video = true), emptyList(), emptyMap(), emptyList(), phonePhotos = 1, pendingVideoSeconds = emptyList(), usedSeconds = 5).toJson()
                val check = IntakeRequest("a prompt of several words", OptionsRules.forRequest(oo, Capabilities.FALLBACK.copy(v2 = v2caps), LookRules.Attached(photos = true), true, video = true), 1).toJson()
                val hard = t.touched.flatMap { TemplateRules.FIELDS_OF[it].orEmpty() }.toSet()
                assertEquals("$id $touched: the template object", create["template"], quote["template"]); assertEquals(create["template"], check["template"])
                for (k in governedBy(id)) {
                    if (k == "target_minutes") continue   // the quote always names the length it prices only when the person chose it: checked below
                    assertEquals("$id $touched: $k on the quote", create[k], quote[k])
                    assertEquals("$id $touched: $k in the options of the check", create[k], check["options"]!!.jsonObject[k])
                    if (k !in hard) assertFalse("$id $touched: $k must not travel untouched", create.containsKey(k) || quote.containsKey(k) || check["options"]!!.jsonObject.containsKey(k))
                }
                assertFalse("untouched length is not sent", quote.containsKey("target_minutes") || create.containsKey("target_minutes") || check["options"]!!.jsonObject.containsKey("target_minutes"))
            }
        }
    }

    @Test fun `the review options and credits_for carry the same template and the request check has the template at the top`() {
        val o = optionsFor("explainer")
        val creditsFor = QuoteRules.inputs(o, emptyList(), emptyMap(), emptyList(), phonePhotos = 0, pendingVideoSeconds = emptyList(), usedSeconds = 5).toJson()
        val req = IntakeRequest("explain how the sea works", o, 0, creditsFor = creditsFor).toJson()
        assertEquals(req["template"], req["credits_for"]!!.jsonObject["template"])
        assertFalse("template is not inside options", req["options"]!!.jsonObject.containsKey("template"))
        assertEquals("explainer", req["template"]!!.jsonObject["id"]!!.jsonPrimitive.content)
    }

    // ---- the queue keeps the template, so a later send is the same request
    @Test fun `a queued request keeps its template and the polish, trim and soften choices`() {
        val o = optionsFor("lightboard").let { it.copy(v2 = it.v2.copy(tighten = true, soften = true), template = it.template!!.touch(listOf("cutout", "music"))) }
        val job = QueuedCreate(id = "1", owner = "u", brief = "b", title = null, options = o, createdAt = 5L)
        val back = QueueCodec.decode(QueueCodec.encode(job))!!.options
        assertEquals(o.template, back.template); assertEquals(o.v2, back.v2)
        assertEquals(generate(o, haveMedia = true), generate(back, haveMedia = true))
    }

    // ---- Polish my voice, Trim pauses and fillers, Soften skin
    private fun sent(v2: V2Choice, video: Boolean = true, sound: Boolean = true, caps: V2Caps = v2caps) = V2Rules.sendReady(v2, com.videomk.app.core.LookChoice(), caps, video, video, sound)

    @Test fun `polish, trim and soften are off by default and send nothing`() {
        val b = generate(CreateOptions(), haveMedia = true)
        for (k in listOf("voice_polish", "voice_polish_tighten", "soften")) assertFalse(b.containsKey(k))
        assertTrue(V2Choice().isDefault)
    }

    @Test fun `polish is sent as on, top level, only with a recording whose sound is kept and where the server lists it`() {
        val on = V2Choice(polish = true)
        assertTrue(sent(on).polish)
        assertFalse("no recording", sent(on, video = false).polish)
        assertFalse("sound dropped", sent(on, sound = false).polish)
        assertFalse("the server does not list it", sent(on, caps = V2Caps.NONE).polish)
        assertFalse("not available", sent(on, caps = V2Caps.fromJson(Json.parseToJsonElement("""{"voice_polish":{"available":false}}""").jsonObject)).polish)
        val o = CreateOptions(v2 = sent(on))
        val b = generate(o, haveMedia = true)
        assertEquals("on", b["voice_polish"]!!.jsonPrimitive.content); assertFalse(b.containsKey("edit"))
        assertFalse(b.containsKey("voice_polish_tighten"))
    }

    @Test fun `trim pauses and fillers is only ever sent with polish on and when the server lists it`() {
        assertTrue(sent(V2Choice(polish = true, tighten = true)).tighten)
        assertFalse("never without polish", sent(V2Choice(tighten = true)).tighten)
        val noTighten = V2Caps.fromJson(Json.parseToJsonElement("""{"voice_polish":{"available":true,"tighten":{"available":false}}}""").jsonObject)
        assertFalse(sent(V2Choice(polish = true, tighten = true), caps = noTighten).tighten)
        val b = generate(CreateOptions(v2 = sent(V2Choice(polish = true, tighten = true))), haveMedia = true)
        assertEquals("on", b["voice_polish_tighten"]!!.jsonPrimitive.content); assertEquals("on", b["voice_polish"]!!.jsonPrimitive.content)
        // the rows: the sub-switch shows only while polish is on
        assertTrue(V2Rules.tightenShown(v2caps, true, true, polishOn = true)); assertFalse(V2Rules.tightenShown(v2caps, true, true, polishOn = false)); assertFalse(V2Rules.tightenShown(v2caps, true, false, polishOn = true))
    }

    @Test fun `soften is sent as on only with a recording and where the server lists it`() {
        assertTrue(sent(V2Choice(soften = true)).soften)
        assertFalse(sent(V2Choice(soften = true), video = false).soften)
        assertFalse(sent(V2Choice(soften = true), caps = V2Caps.NONE).soften)
        assertEquals("on", generate(CreateOptions(v2 = sent(V2Choice(soften = true))), haveMedia = true)["soften"]!!.jsonPrimitive.content)
        assertTrue(V2Rules.softenShown(v2caps, true)); assertFalse(V2Rules.softenShown(v2caps, false))
    }

    @Test fun `the quote and the review options carry polish, trim and soften so the price token binds to the choice`() {
        val v2 = sent(V2Choice(polish = true, tighten = true, soften = true))
        val o = CreateOptions(v2 = v2)
        val q = QuoteRules.inputs(o, emptyList(), emptyMap(), emptyList(), phonePhotos = 1, pendingVideoSeconds = emptyList(), usedSeconds = 5).toJson()
        for (k in listOf("voice_polish", "voice_polish_tighten", "soften")) assertEquals("on", q[k]!!.jsonPrimitive.content)
        val r = IntakeRequest("a prompt of several words", o, 1).toJson()["options"]!!.jsonObject
        for (k in listOf("voice_polish", "voice_polish_tighten", "soften")) assertEquals("on", r[k]!!.jsonPrimitive.content)
        assertEquals(2, V2Rules.changedCount(o, v2).let { it - V2Rules.changedCount(CreateOptions(), V2Choice()) })
    }

    @Test fun `a polish chosen in a template is the template's voice and its off is the person's`() {
        val o = optionsFor("lightboard")
        assertEquals(listOf("voice_polish"), TemplateRules.changed(o, o.copy(v2 = o.v2.copy(polish = false))))
    }

    // ---- the scaffold, what is missing, slots
    @Test fun `the scaffold fills an empty prompt, never overwrites what was typed, and is removed only while untouched`() {
        val sc = get("explainer").scaffold
        assertFalse("R411: the catalog's scaffolds are plain sentences, no brackets", sc.contains("["))
        assertEquals(TemplateRules.Inserted(sc, sc), TemplateRules.scaffoldInsert("", sc, null))
        assertEquals(TemplateRules.Inserted("My own words", null), TemplateRules.scaffoldInsert("My own words", sc, null))
        assertEquals(TemplateRules.Inserted("other", "other"), TemplateRules.scaffoldInsert(sc, "other", sc))   // the previous template's untouched scaffold is replaced
        assertEquals("", TemplateRules.scaffoldRemove(sc, sc)); assertEquals("edited", TemplateRules.scaffoldRemove("edited", sc))
        assertEquals(TemplateRules.Inserted("x", null), TemplateRules.scaffoldInsert("x", "", null))
    }

    @Test fun `an unreplaced placeholder of the scaffold blocks Create, a bracket the person typed never does`() {
        // R411: the real catalog has no brackets, so it never blocks; a scaffold that still has one (an older catalog) does, as before
        assertNull(TemplateRules.block(get("explainer"), TemplateRules.AttachCounts(0, 0, 0, false, get("explainer").scaffold)))
        val item = get("explainer").copy(scaffold = "Explain [topic] to [audience] in one minute.")
        val ph = TemplateRules.placeholdersOf(item.scaffold)
        assertTrue(ph.isNotEmpty())
        val b = TemplateRules.block(item, TemplateRules.AttachCounts(0, 0, 0, false, item.scaffold))
        assertEquals(TemplateRules.Block.Placeholder(ph.first()), b)
        assertNull(TemplateRules.block(item, TemplateRules.AttachCounts(0, 0, 0, false, "Explain bees to children in one minute [sic]")))
        assertEquals(ph.first(), TemplateRules.unreplaced(item.scaffold, item.scaffold))
    }

    @Test fun `a missing required recording, photos, deck or text blocks and the dashed tile says which`() {
        val none = TemplateRules.AttachCounts(0, 0, 0, false, "an idea about something")
        assertTrue(TemplateRules.block(get("lightboard"), none) is TemplateRules.Block.Slot)
        assertEquals("video", TemplateRules.emptySlots(get("lightboard"), none).single().id)
        assertEquals(listOf("media"), TemplateRules.emptySlots(get("family_trip"), none).map { it.id })
        assertEquals(listOf("deck"), TemplateRules.emptySlots(get("slides"), none).map { it.id })
        assertTrue(TemplateRules.emptySlots(get("explainer"), none).isEmpty())
        // family trip needs 8 or more: 3 is "you have 3, this template needs 8"
        val three = TemplateRules.AttachCounts(3, 0, 3, false, "x")
        assertEquals(TemplateRules.Block.Slot(get("family_trip").slots[0], 3, 8), TemplateRules.block(get("family_trip"), three))
        assertNull(TemplateRules.block(get("lightboard"), TemplateRules.AttachCounts(0, 1, 1, false, "")))
        assertNull(TemplateRules.block(get("slides"), TemplateRules.AttachCounts(0, 0, 0, true, "")))
        assertTrue("required text with no words blocks", TemplateRules.block(get("explainer"), TemplateRules.AttachCounts(0, 0, 0, false, "  ")) is TemplateRules.Block.Slot)
    }

    @Test fun `the rows of the detail and the section a Change this row opens`() {
        val rows = TemplateRules.rows(get("lightboard"))
        assertEquals(listOf("look", "layout", "cutout", "voice_polish", "aspect", "length", "music", "captions"), rows.map { it.field })
        assertEquals("neon", rows.first().style); assertEquals("sketchboard", rows.first().value)
        assertEquals("recording", TemplateRules.sectionOf("cutout")); assertEquals("size", TemplateRules.sectionOf("length")); assertEquals("sound", TemplateRules.sectionOf("music")); assertEquals("look", TemplateRules.sectionOf("sketch_style"))
    }

    // ---- the server's answers
    @Test fun `notes, the suggestion and the refusals are read from the server's own words`() {
        val a = TemplateRules.answer(Json.parseToJsonElement("""{"id":"lightboard","notes":[{"key":"template_hard_kept","text":"  You set 30 s, so I kept 30 s.  ","fields":["length"]}],"adaptation":null}""").jsonObject)!!
        assertEquals("You set 30 s, so I kept 30 s.", a.line); assertEquals(listOf("length"), a.notes[0].fields)
        assertNull(TemplateRules.answer(Json.parseToJsonElement("""{"notes":[]}""").jsonObject))
        assertEquals(TemplateRules.Suggestion("slides", "A1", "Looks like a presentation."), TemplateRules.suggestion(Json.parseToJsonElement("""{"template":"slides","rule":"A1","line":"Looks like a presentation."}""").jsonObject))
        assertNull(TemplateRules.suggestion(Json.parseToJsonElement("""{"template":"slides","line":" "}""").jsonObject))
        val q = QuoteResult.fromJson(Json.parseToJsonElement("""{"credits":3,"template":{"id":"slides","notes":[{"key":"k","text":"Hello"}]},"template_suggestion":{"template":"family_trip","rule":"A3","line":"Memories?"}}""").jsonObject)!!
        assertEquals("Hello", q.template!!.line); assertEquals("family_trip", q.templateSuggestion!!.template)
        for (c in TemplateRules.ERRORS) assertTrue(TemplateRules.isError(c))
        assertFalse(TemplateRules.isError("price_changed"))
        assertTrue(TemplateRules.clearsTemplate("template_unknown")); assertTrue(TemplateRules.clearsTemplate("template_version_old")); assertTrue(TemplateRules.clearsTemplate("template_untouched_value"))
        assertFalse("a slot error keeps the template", TemplateRules.clearsTemplate("template_slot_missing"))
    }

    // ---- the suggestion rules: the vectors of backend/tests/test_template_suggest_r393.py (same as the web's)
    private fun v(d: Double, sp: Boolean?) = Video(d, sp)
    private data class Vec(val facts: Facts, val prompt: String, val opts: SuggestOpts, val tpl: String?, val rule: String?)
    private val vectors = listOf(
        Vec(Facts(decks = 1), "", SuggestOpts(), "slides", "A1"),
        Vec(Facts(decks = 1, photos = 2), "", SuggestOpts(), null, null),
        Vec(Facts(decks = 2), "", SuggestOpts(), null, null),
        Vec(Facts(videos = listOf(v(45.0, true))), "", SuggestOpts(), "lightboard", "A2"),
        Vec(Facts(videos = listOf(v(14.0, true))), "", SuggestOpts(), null, null),
        Vec(Facts(videos = listOf(v(601.0, true))), "", SuggestOpts(), null, null),
        Vec(Facts(videos = listOf(v(45.0, null))), "", SuggestOpts(), null, null),
        Vec(Facts(videos = listOf(v(45.0, false))), "", SuggestOpts(), null, null),
        Vec(Facts(photos = 9), "", SuggestOpts(), "family_trip", "A3"),
        Vec(Facts(photos = 5, videos = listOf(v(10.0, false), v(8.0, false), v(7.0, false))), "", SuggestOpts(), "family_trip", "A3"),
        Vec(Facts(photos = 6, videos = listOf(v(20.0, true), v(20.0, true), v(20.0, true))), "", SuggestOpts(), null, null),
        Vec(Facts(photos = 4, videos = List(4) { v(10.0, false) }), "", SuggestOpts(), null, null),
        Vec(Facts(photos = 501), "", SuggestOpts(), null, null),
        Vec(Facts(photos = 3), "", SuggestOpts(), null, null),
        Vec(Facts(), "", SuggestOpts(), null, null),
        Vec(Facts(), "make tips", SuggestOpts(), null, null),
        Vec(Facts(), "top 5 tips and tricks to sleep better every night", SuggestOpts(), "quick_tips", "T1"),
        Vec(Facts(), "consejos y trucos: cosas para ahorrar dinero cada mes", SuggestOpts(), "quick_tips", "T1"),
        Vec(Facts(), "Our family trip to Italy, memories of the holiday", SuggestOpts(), "family_trip", "T1"),
        Vec(Facts(), "viaje en familia: recuerdos de las vacaciones", SuggestOpts(), "family_trip", "T1"),
        Vec(Facts(), "I want a talking head on black with neon drawings", SuggestOpts(), "lightboard", "T1"),
        Vec(Facts(), "explícame cómo funciona la fotosíntesis en una pizarra", SuggestOpts(), "explainer", "T1"),
        Vec(Facts(), "turn my powerpoint presentation slides into a video", SuggestOpts(), "slides", "T1"),
        Vec(Facts(), "a new day, a good start, we add more", SuggestOpts(), null, null),
        Vec(Facts(), "hello there this is something completely unrelated", SuggestOpts(), null, null),
        Vec(Facts(), "family trip holiday with tips tricks habits", SuggestOpts(), null, null),
        Vec(Facts(photos = 3), "top 5 tips and tricks to sleep better every night", SuggestOpts(), "quick_tips", "T1"),
        Vec(Facts(photos = 3), "turn my powerpoint presentation slides into a video", SuggestOpts(), null, null),
        Vec(Facts(decks = 1), "top 5 tips and tricks to sleep better", SuggestOpts(), "slides", "A1"),
        Vec(Facts(), "top 5 tips and tricks to sleep better every night", SuggestOpts(chosen = "slides"), null, null),
        Vec(Facts(), "top 5 tips and tricks to sleep better every night", SuggestOpts(touched = true), null, null),
        Vec(Facts(), "top 5 tips and tricks to sleep better every night", SuggestOpts(uploading = true), null, null),
        Vec(Facts(), "top 5 tips and tricks to sleep better every night", SuggestOpts(dismissed = listOf("quick_tips")), null, null),
        Vec(Facts(), "top 5 tips and tricks to sleep better every night", SuggestOpts(available = listOf("slides")), null, null),
        Vec(Facts(decks = 1), "", SuggestOpts(available = listOf("family_trip")), null, null),
    )

    @Test fun `the suggestion vectors of the server's pure function give the same answers`() {
        assertTrue(vectors.size >= 35)
        for (x in vectors) {
            val got = TemplateRules.suggest(x.facts, x.prompt, items, x.opts)
            assertEquals("${x.facts} / ${x.prompt} / ${x.opts}", x.tpl to x.rule, got?.template to got?.rule)
        }
    }

    @Test fun `suggestions are deterministic and normalise strips accents and punctuation`() {
        assertEquals(TemplateRules.suggest(Facts(photos = 9), "x", items), TemplateRules.suggest(Facts(photos = 9), "x", items))
        assertEquals("como funciona la fotosintesis", TemplateRules.normalise("¡Cómo funciona, la FOTOsíntesis!"))
        assertEquals(0.0, TemplateRules.lexicalScores("a new day, we add more", items)["quick_tips"]!!, 0.0)
    }

    @Test fun `with the knob off there are no templates and the fields are the same`() {
        val c = Capabilities.fromJson(buildJsonObject { put("aspects", Json.parseToJsonElement("""[{"id":"16:9","ready":true}]""")); put("resolutions", Json.parseToJsonElement("""[{"id":"1080p"}]""")); put("templates", caps(enabled = false)) })
        assertNull(c.templates)
        assertEquals(generate(CreateOptions()).keys, generate(CreateOptions(template = null)).keys)
    }

    // ---- R411: music chip and the sound line under "Started from"
    @Test fun `every template of the catalog carries the Music chip last, three at most, and the line names its music and background`() {
        for (it in items) {
            assertTrue("${it.id}: music is a Change this chip", "music" in it.changeable)
            assertEquals("${it.id}: music is the last row", "music", it.changeable.last()); assertTrue(it.changeable.size <= 3)
            assertEquals("sound", TemplateRules.sectionOf("music"))   // the chip opens the Sound section of the settings sheet
        }
        // the table of docs/TEMPLATES_R387.md R411
        val line = { id: String -> TemplateRules.soundLine(get(id)) }
        assertEquals(TemplateRules.SoundLine(true, "neon"), line("lightboard"))
        assertEquals(TemplateRules.SoundLine(false, "own"), line("family_trip"))
        assertEquals(TemplateRules.SoundLine(false, "auto"), line("slides"))
        assertEquals(TemplateRules.SoundLine(false, "paper"), line("explainer"))
        assertEquals("Music: Off · Background: Black with neon drawings", TemplateRules.soundText(get("lightboard")))
        assertEquals("Music: Chosen for your video · Background: White paper", TemplateRules.soundText(get("explainer")))
        val real = get("slides").copy(settings = JsonObject(get("slides").settings + ("look" to JsonPrimitive("real"))))
        assertEquals("Music: Chosen for your video · Background: Your own pictures", TemplateRules.soundText(real))
        val night = get("explainer").copy(settings = JsonObject(get("explainer").settings + ("sketch_style" to JsonPrimitive("night"))))
        assertEquals("Music: Chosen for your video · Background: Dark board", TemplateRules.soundText(night))
        val old = JvmStringProvider("es"); val before = com.videomk.app.core.Txt.provider
        try { com.videomk.app.core.Txt.provider = old; assertEquals("Música: No · Fondo: Negro con dibujos de neón", TemplateRules.soundText(get("lightboard"))) } finally { com.videomk.app.core.Txt.provider = before }
    }

    @Test fun `the phone fixtures use the new plain scaffolds, no brackets, and the same catalog version`() {
        for (lang in listOf("en", "es")) {
            val fx = Json.parseToJsonElement(File("src/debug/assets/templates_$lang.json").readText()).jsonObject
            assertEquals(catalog["catalog_version"], fx["catalog_version"])
            for (it in fx["items"]!!.jsonArray.map { e -> e.jsonObject }) {
                val sc = it["scaffold"]!!.jsonPrimitive.content
                assertFalse("$lang ${it["id"]}: $sc", sc.contains("[") || sc.contains("]")); assertTrue(sc.length < 160)
                assertEquals("music", it["changeable"]!!.jsonArray.last().jsonPrimitive.content)
                assertEquals(catalog["templates"]!!.jsonArray.first { t -> t.jsonObject["id"] == it["id"] }.jsonObject["version"], it["version"])
            }
        }
    }
}
