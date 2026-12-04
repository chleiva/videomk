package com.videomk.app

import com.videomk.app.core.*
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.*
import org.junit.Test
import java.io.File

/** R485 (docs/BACKGROUND_PICKER_R485.md): the Background picture: what the server offers, what is sent, the rules, the strings. */
class BackdropTest {
    private val jpeg = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQEASABIAAD/2Q=="
    private fun obj(text: String): JsonObject = Json.parseToJsonElement(text).jsonObject
    private val contract = """{"look": {"options": [{"id": "auto", "label": "Auto"}]},
      "backdrop": {"param": "backdrop", "default": "auto", "available": true, "title": "Background", "note": "Shown behind your characters.",
        "auto": {"label": "Automatic", "note": "We choose a place that fits the topic."},
        "options": [
          {"id": "office_bright", "label": "Office", "thumbnails": {"16:9": "$jpeg", "9:16": "$jpeg", "1:1": "$jpeg", "4:5": "$jpeg"}},
          {"id": "meeting_glass", "label": "Glass meeting room", "thumbnails": {"16:9": "$jpeg", "bad": "javascript:alert(1)"}},
          {"id": "home_office_cosy", "label": "Home office", "thumbnails": {}},
          {"id": "coworking_loft", "label": "Loft"},
          {"id": "studio_neutral", "label": "Studio"},
          {"id": "auto", "label": "never a second Automatic"}, {"id": "custom", "label": "never from the list"}, {"id": "office_bright", "label": "twice"}],
        "custom": {"available": true, "label": "My own picture", "note": "Shown whole.", "min_short_side": 360, "soft_short_side": 720},
        "extra_credits": 0}}"""
    private val caps: BackdropCaps get() = BackdropCaps.fromJson(obj(contract))!!
    private val none = LookRules.Attached(photos = false, deck = false)

    @Test fun theFiveBackdropsInTheServersOrderWithAPicturePerShape() {
        assertEquals(listOf("office_bright", "meeting_glass", "home_office_cosy", "coworking_loft", "studio_neutral"), caps.options.map { it.id })
        assertEquals(listOf("Office", "Glass meeting room", "Home office", "Loft", "Studio"), caps.options.map { it.label })
        assertEquals(4, caps.option("office_bright")!!.thumbnails.size)
        assertEquals(mapOf("16:9" to jpeg), caps.option("meeting_glass")!!.thumbnails)   // only image data URIs are pictures
        assertEquals("Background", caps.title); assertEquals("Automatic", caps.autoLabel); assertEquals(360, caps.custom!!.minShortSide); assertEquals(720, caps.custom!!.softShortSide)
    }

    @Test fun aServerThatSaysNothingDrawsNothing() {
        assertNull(BackdropCaps.fromJson(null))
        assertNull(BackdropCaps.fromJson(obj("""{"look": {"options": []}}""")))
        assertNull(BackdropCaps.fromJson(obj("""{"backdrop": {"available": false, "options": [{"id": "office_bright", "label": "Office"}]}}""")))
        assertNull(BackdropCaps.fromJson(obj("""{"backdrop": {"available": true, "options": []}}""")))
        assertNull(BackdropCaps.fromJson(obj("""{"backdrop": {"available": true, "options": [{"id": "office_bright", "label": "Office"}], "custom": {"available": false}}}"""))!!.custom)
    }

    @Test fun automaticSendsNothingABackdropItsIdAnOwnPictureItsIdAndSource() {
        assertNull(BackdropChoice().requestValue); assertTrue(BackdropChoice().isAuto)
        assertEquals(JsonPrimitive("coworking_loft"), BackdropChoice("coworking_loft").requestValue)
        assertEquals(obj("""{"id": "custom", "media": "0123456789abcdef", "from": "library"}"""), BackdropChoice(BackdropChoice.CUSTOM, "0123456789abcdef", "library").requestValue)
        assertNull(BackdropChoice(BackdropChoice.CUSTOM).requestValue)
        assertNull(BackdropChoice(BackdropChoice.CUSTOM, "XYZ", "upload").requestValue)
        assertNull(BackdropChoice(BackdropChoice.CUSTOM, "0123456789abcdef", "web").requestValue)
    }

    @Test fun theGenerateBodyCarriesTheFieldOnlyWhenChosenAndIndependentOfTheLook() {
        fun body(o: CreateOptions) = GenerateBody.build("p", "r1", o, emptyList(), null, emptyList(), null, null, emptyList(), emptyList(), emptyMap())
        assertFalse("backdrop" in body(CreateOptions()).keys)
        val b = body(CreateOptions(backdrop = BackdropChoice("studio_neutral")))
        assertEquals(JsonPrimitive("studio_neutral"), b["backdrop"]); assertFalse("look" in b.keys); assertFalse("cast" in b.keys)
        val both = body(CreateOptions(lookChoice = LookChoice("cartoon", listOf("fox")), backdrop = BackdropChoice("office_bright")))
        assertEquals(JsonPrimitive("cartoon"), both["look"]); assertEquals(JsonPrimitive("office_bright"), both["backdrop"])
        val built = buildJsonObject { BackdropChoice().putInto(this) }
        assertTrue(built.isEmpty())
    }

    @Test fun aChoiceStaysInsideWhatTheServerOffers() {
        assertEquals(BackdropChoice("meeting_glass"), BackdropRules.normalized(BackdropChoice("meeting_glass"), caps))
        assertTrue(BackdropRules.normalized(BackdropChoice("beach"), caps).isAuto)
        assertTrue(BackdropRules.normalized(BackdropChoice("meeting_glass"), null).isAuto)
        val own = BackdropChoice(BackdropChoice.CUSTOM, "0123456789abcdef", "upload")
        assertEquals(own, BackdropRules.normalized(own, caps))
        assertTrue(BackdropRules.normalized(BackdropChoice(BackdropChoice.CUSTOM), caps).isAuto)
    }

    @Test fun aRequestNeverCarriesABackdropTheServerDoesNotOffer() {
        val base = Capabilities(emptyList(), emptyList(), emptyList(), emptyList())
        val o = CreateOptions(backdrop = BackdropChoice("office_bright"))
        assertTrue(OptionsRules.forRequest(o, base, none, ownMediaOnly = false).backdrop.isAuto)                          // an older server, or the choice switched off
        assertEquals(BackdropChoice("office_bright"), OptionsRules.forRequest(o, base.copy(backdrop = caps), none, ownMediaOnly = false).backdrop)
    }

    @Test fun theSavedQueueKeepsTheChoiceAndAnOlderSavedRequestStillReads() {
        val job = QueuedCreate(id = "q1", owner = "me", brief = "p", title = null, options = CreateOptions(backdrop = BackdropChoice("coworking_loft")), createdAt = 1L)
        assertEquals(BackdropChoice("coworking_loft"), QueueCodec.decode(QueueCodec.encode(job))!!.options.backdrop)
        val old = QueueCodec.encode(QueuedCreate(id = "q2", owner = "me", brief = "p", title = null, options = CreateOptions(), createdAt = 1L))
        assertFalse("\"backdrop\"" in old)
        assertTrue(QueueCodec.decode(old)!!.options.backdrop.isAuto)
    }

    @Test fun thePictureOfATileHasTheVideosShape() {
        assertEquals(jpeg, BackdropRules.thumbnail(caps.option("office_bright")!!, "9:16"))
        assertEquals(jpeg, BackdropRules.thumbnail(caps.option("meeting_glass")!!, "4:5"))   // a missing shape falls back: a tile is never empty when a picture exists
        assertNull(BackdropRules.thumbnail(caps.option("home_office_cosy")!!, "16:9"))
        assertEquals(0.5625f, BackdropRules.ratio("9:16"), 1e-6f); assertEquals(1f, BackdropRules.ratio("1:1"), 1e-6f); assertEquals(0.8f, BackdropRules.ratio("4:5"), 1e-6f); assertEquals(16f / 9f, BackdropRules.ratio("x"), 1e-6f)
    }

    @Test fun sizeRuleAndWhatALookShows() {
        assertEquals(BackdropRules.Size.TooSmall, BackdropRules.size(359, 2000, caps))
        assertEquals(BackdropRules.Size.Soft, BackdropRules.size(480, 400, caps))
        assertEquals(BackdropRules.Size.Ok, BackdropRules.size(4000, 3000, caps))
        assertEquals(BackdropRules.Size.TooSmall, BackdropRules.size(4000, 3000, null))
        assertEquals(listOf(BackdropRules.Shown.Stage, BackdropRules.Shown.Text, BackdropRules.Shown.None, BackdropRules.Shown.Either), listOf("cartoon", "real", "whiteboard", "auto").map { BackdropRules.shown(it) })
    }

    @Test fun theStringsExistInBothLanguages() {
        val en = File("src/main/res/values/strings_backdrop.xml").readText(); val es = File("src/main/res/values-es/strings_backdrop.xml").readText()
        val names = Regex("""<string name="([a-z_]+)">""").findAll(en).map { it.groupValues[1] }.toList()
        assertEquals(listOf("backdrop_title", "backdrop_shown_stage", "backdrop_shown_text", "backdrop_shown_none", "backdrop_shown_either"), names)
        assertEquals(names, Regex("""<string name="([a-z_]+)">""").findAll(es).map { it.groupValues[1] }.toList())
    }
}
