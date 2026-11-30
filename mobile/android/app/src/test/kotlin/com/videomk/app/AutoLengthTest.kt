package com.videomk.app

import com.videomk.app.core.AutoLength
import com.videomk.app.core.AutoQuote
import com.videomk.app.core.Capabilities
import com.videomk.app.core.CreateOptions
import com.videomk.app.core.CreateQueueStore
import com.videomk.app.core.FileCreateQueueStore
import com.videomk.app.core.GenerateBody
import com.videomk.app.core.QuoteInputs
import com.videomk.app.core.QuoteResult
import com.videomk.app.core.QueuedCreate
import com.videomk.app.core.Txt
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.File
import java.nio.file.Files

/**
 * R283 Auto length on Android (docs/AUTO_LENGTH_2026-11-30.md): when Auto is offered and chosen, the quote request and its answer, the label, the fallback for a server without the flag, a preset
 * chosen by hand, what Create sends, the queue keeping it, and the words in English and Spanish. Deterministic, no network, USD 0.
 */
class AutoLengthTest {
    @Before fun english() { Txt.provider = JvmStringProvider("en") }
    @After fun reset() { Txt.provider = JvmStringProvider("en") }

    private fun caps(auto: Boolean?, quote: Boolean = true): Capabilities {
        val lengths = if (auto == null) """{"min_minutes":0.25,"max_minutes":12,"presets":[0.5,1,2]}""" else """{"min_minutes":0.25,"max_minutes":12,"presets":[0.5,1,2],"auto":$auto}"""
        return Capabilities.fromJson(Json.parseToJsonElement("""{"aspects":[{"id":"16:9","ready":true}],"resolutions":[{"id":"1080p"}],"quote":$quote,"lengths":$lengths}""").jsonObject)
    }

    private fun quote(auto: String?, credits: Int = 3): QuoteResult =
        QuoteResult.fromJson(Json.parseToJsonElement("""{"credits":$credits,"minutes":2.0${if (auto != null) ""","auto":$auto""" else ""}}""").jsonObject)!!

    private val media = """{"minutes":2.0,"seconds":120,"reason":"media","capped_by":null,"asked_seconds":null}"""

    // ---- when it is offered

    @Test fun `Auto is offered only where the server says so and there is a quote`() {
        assertTrue(AutoLength.offered(caps(true)))
        assertFalse(AutoLength.offered(caps(false)))                    // the knob is off
        assertFalse(AutoLength.offered(caps(null)))                     // an older server has no field: hidden
        assertFalse(AutoLength.offered(caps(true, quote = false)))      // no quote, no number
        assertFalse(AutoLength.offered(Capabilities.FALLBACK))
    }

    @Test fun `Auto is the default with something attached, the preset stays with nothing attached`() {
        assertTrue(AutoLength.selected(true, null, 3))
        assertFalse(AutoLength.selected(true, null, 0))
    }

    @Test fun `a choice made by hand always wins and a preset still works`() {
        assertFalse(AutoLength.selected(true, false, 5))     // a preset picked: stays a preset whatever is attached
        assertTrue(AutoLength.selected(true, true, 0))       // Auto picked with nothing attached
        assertFalse(AutoLength.selected(false, true, 5))     // not offered: never
        assertFalse(AutoLength.selected(false, null, 5))
    }

    // ---- the request and the answer

    @Test fun `the quote asks for auto with the request text and a preset still sends its number`() {
        val base = QuoteInputs(minutes = 3.0, resolution = "1080p")
        val auto = base.copy(auto = true, prompt = "  a 2 minute video of Paris ").toJson()
        assertEquals("auto", auto["target_minutes"]!!.jsonPrimitive.content)
        assertTrue(auto["target_minutes"]!!.jsonPrimitive.isString)
        assertEquals("a 2 minute video of Paris", auto["prompt"]!!.jsonPrimitive.content)
        assertFalse(base.copy(auto = true, prompt = "   ").toJson().containsKey("prompt"))
        val preset = base.copy(auto = false, prompt = "ignored").toJson()
        assertEquals(3.0, preset["target_minutes"]!!.jsonPrimitive.content.toDouble(), 0.0); assertFalse(preset["target_minutes"]!!.jsonPrimitive.isString); assertFalse(preset.containsKey("prompt"))
        assertFalse(base.toJson().containsKey("prompt"))
    }

    @Test fun `another request text is another question`() {
        val base = QuoteInputs(minutes = 3.0, resolution = "1080p", auto = true)
        assertTrue(base.copy(prompt = "a") != base.copy(prompt = "b"))
    }

    @Test fun `the answer carries the number and why, and a quote of a preset has none`() {
        assertEquals(AutoQuote(2.0, 120, "media", null, null), quote(media).auto)
        assertEquals("asked", quote("""{"minutes":1.5,"seconds":90,"reason":"asked","capped_by":null,"asked_seconds":90}""").auto!!.reason)
        assertEquals("balance", quote("""{"minutes":1.0,"seconds":60,"reason":"media","capped_by":"balance"}""").auto!!.cappedBy)
        assertNull(quote(null).auto)
        assertNull(quote("""{"minutes":0}""").auto)
    }

    @Test fun `the label follows the quote and the last good number stays while a new one is on its way`() {
        assertEquals("Auto", AutoLength.pill(null))
        assertEquals("Auto", AutoLength.pill(quote(null)))
        assertEquals("Auto · about 2 min", AutoLength.pill(quote(media)))
        assertEquals("Auto · about 3 min", AutoLength.pill(quote("""{"minutes":3.0,"seconds":180,"reason":"media"}""")))
        assertEquals("about 2 min", AutoLength.menuDetail(quote(media)))
        assertNull(AutoLength.menuDetail(null))
        assertEquals("Length, Auto · about 2 min", AutoLength.description(quote(media)))
    }

    @Test fun `a length is named in seconds, whole minutes, or minutes and seconds`() {
        assertEquals(listOf("30 s", "45 s", "1 min", "1:15 min", "1:30 min", "2:15 min", "12 min"), listOf(0.5, 0.75, 1.0, 1.25, 1.5, 2.25, 12.0).map { AutoLength.length(it) })
        assertEquals("Auto · about 1:15 min", AutoLength.pill(quote("""{"minutes":1.25,"seconds":75,"reason":"media"}""")))
    }

    @Test fun `the screen works with Auto's number, or the chosen length when Auto is not chosen or not answered yet`() {
        assertEquals(2.0, AutoLength.minutes(true, quote(media), 5.0), 0.0)
        assertEquals(5.0, AutoLength.minutes(false, quote(media), 5.0), 0.0)
        assertEquals(5.0, AutoLength.minutes(true, null, 5.0), 0.0)
        assertEquals(5.0, AutoLength.minutes(true, quote(null), 5.0), 0.0)
    }

    @Test fun `the line under the pills says what Auto does or the one thing that held it back`() {
        assertEquals("VideoMK picks the length that fits your photos and videos.", AutoLength.note(null, null))
        assertEquals("VideoMK picks the length that fits your photos and videos.", AutoLength.note(quote(media), null))
        assertEquals("Your request says 1:30 min, so that is the length.", AutoLength.note(quote("""{"minutes":1.5,"seconds":90,"reason":"asked","asked_seconds":90}"""), null))
        assertEquals("Shortened to what your credits cover.", AutoLength.note(quote("""{"minutes":1.0,"seconds":60,"reason":"media","capped_by":"balance"}"""), null))
        assertEquals("Your plan's longest video is 5 min.", AutoLength.note(quote("""{"minutes":5.0,"seconds":300,"reason":"media","capped_by":"plan"}"""), 5.0))
    }

    // ---- Create

    @Test fun `Create says auto, a preset sends its number, a presentation never says auto`() {
        val o = CreateOptions(minutes = 3.0)
        fun body(o: CreateOptions, deck: String? = null) = GenerateBody.build("p", "r1", o, emptyList(), null, emptyList(), null, deck, emptyList(), emptyList(), emptyMap())
        val auto = body(AutoLength.forRequest(o, true, 2.0))
        assertEquals("auto", auto["target_minutes"]!!.jsonPrimitive.content); assertTrue(auto["target_minutes"]!!.jsonPrimitive.isString)
        val preset = body(AutoLength.forRequest(o, false, 2.0))
        assertEquals(3.0, preset["target_minutes"]!!.jsonPrimitive.content.toDouble(), 0.0); assertFalse(preset["target_minutes"]!!.jsonPrimitive.isString)
        assertEquals(3.0, body(o).get("target_minutes")!!.jsonPrimitive.content.toDouble(), 0.0)
        assertFalse(body(AutoLength.forRequest(o.copy(suggestedCredits = 4), true, 2.0), deck = "d1").containsKey("target_minutes"))   // a deck's suggested length: nothing sent, as before
        assertEquals(2.0, AutoLength.forRequest(o, true, 2.0).minutes, 0.0)                          // the number shown stays in `minutes` (the request check and the queue read it)
        assertEquals(o, AutoLength.forRequest(o, false, 2.0))
    }

    @Test fun `a queued request keeps Auto across a restart`() {
        val dir = Files.createTempDirectory("vmk-auto").toFile()
        val store: CreateQueueStore = FileCreateQueueStore(dir)
        val j = QueuedCreate(id = "req-0001", owner = "me", brief = "Tell the story of our trip", title = null, options = CreateOptions(minutes = 2.0, autoLength = true), library = emptyList(), createdAt = 1L)
        store.save(j)
        val back = FileCreateQueueStore(dir).load("req-0001")!!
        assertTrue(back.options.autoLength); assertEquals(2.0, back.options.minutes, 0.0)
        store.save(j.copy(options = CreateOptions(minutes = 2.0)))
        assertFalse(FileCreateQueueStore(dir).load("req-0001")!!.options.autoLength)
        dir.deleteRecursively()
    }

    // ---- the words

    @Test fun `the words exist in English and Spanish, plain, with no dashes as punctuation`() {
        for (tag in listOf("en", "es")) {
            Txt.provider = JvmStringProvider(tag)
            val all = listOf(AutoLength.pill(null), AutoLength.pill(quote(media)), AutoLength.menuDetail(quote(media))!!, AutoLength.note(null, null),
                AutoLength.note(quote("""{"minutes":1.5,"seconds":90,"reason":"asked","asked_seconds":90}"""), null), AutoLength.note(quote("""{"minutes":1.0,"seconds":60,"capped_by":"balance"}"""), null),
                AutoLength.note(quote("""{"minutes":5.0,"seconds":300,"capped_by":"plan"}"""), 5.0), AutoLength.description(quote(media)))
            for (s in all) { assertTrue(s, s.isNotBlank()); assertFalse(s, Regex("""[–—]| - """).containsMatchIn(s)) }
        }
        Txt.provider = JvmStringProvider("es")
        assertEquals("Auto · unos 2 min", AutoLength.pill(quote(media)))
        assertEquals("VideoMK elige la duración que se ajusta a tus fotos y videos.", AutoLength.note(null, null))
    }

    @Test fun `the screen reads Auto from the composer and the length menu offers it first`() {
        val vm = File("src/main/kotlin/com/videomk/app/ui/ComposerViewModel.kt").readText()
        assertTrue(vm.contains("AutoLength.selected(com.videomk.app.core.AutoLength.offered(caps), lengthPick, attachedTotal)"))
        assertTrue(vm.contains("lengthPick = false"))   // a preset picked by hand ends the default
        val screen = File("src/main/kotlin/com/videomk/app/ui/CreateScreen.kt").readText()
        assertTrue(screen.contains("\"length-auto\"") && screen.contains("composer.setAutoLength()"))
        assertTrue(screen.contains("OptionsRules.forRequest(composer.effectiveOptions"))
    }
}
