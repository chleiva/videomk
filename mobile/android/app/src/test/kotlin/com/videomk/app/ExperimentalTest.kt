package com.videomk.app

import com.videomk.app.core.*
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.*
import org.junit.Test
import java.io.File

/**
 * R275 (docs/EXPERIMENTAL_FEATURES_2026-11-30.md): the "Experimental" tag is server driven. The server's list wins, an empty list removes every tag, and a server that does not send
 * the field (or sends nonsense) gets the bundled list: cartoon. The line under the picker and the video record's flag. Label only: nothing here touches the request, the price or the flow.
 */
class ExperimentalTest {
    private fun obj(text: String): JsonObject = Json.parseToJsonElement(text).jsonObject
    private val base = """"aspects":[{"id":"16:9","label":"Landscape","ready":true}],"resolutions":[{"id":"1080p","label":"1080p"}]"""
    private fun caps(extra: String) = Capabilities.fromJson(obj("{$base$extra}"))
    private fun <T> inSpanish(f: () -> T): T { val old = Txt.provider; try { Txt.provider = JvmStringProvider("es"); return f() } finally { Txt.provider = old } }

    @Test fun `the server's list, label and lines are read`() {
        val c = caps(""","experimental":{"looks":["cartoon","whiteboard"],"label":"Experimental","notes":{"cartoon":"Cartoon is experimental. Results can vary."},"note":"x"}""")
        assertEquals(setOf("cartoon", "whiteboard"), c.experimentalLooks.looks)
        assertTrue(ExperimentalRules.isExperimental(c.experimentalLooks, "whiteboard")); assertFalse(ExperimentalRules.isExperimental(c.experimentalLooks, "real"))
        assertEquals("Cartoon is experimental. Results can vary.", ExperimentalRules.line(c.experimentalLooks, "cartoon", "Cartoon"))
    }

    @Test fun `without the field the bundled list is cartoon`() {
        val c = caps("")
        assertNull(c.experimental)
        assertEquals(setOf("cartoon"), c.experimentalLooks.looks)
        assertTrue(ExperimentalRules.isExperimental(c.experimentalLooks, "cartoon")); assertFalse(ExperimentalRules.isExperimental(c.experimentalLooks, "auto"))
    }

    @Test fun `a field that is not readable is the same as a missing one`() {
        for (extra in listOf(""","experimental":null""", ""","experimental":"cartoon"""", ""","experimental":[]""", ""","experimental":{"label":"x"}""", ""","experimental":{"looks":"cartoon"}""")) {
            val c = caps(extra)
            assertEquals(extra, setOf("cartoon"), c.experimentalLooks.looks)
        }
    }

    @Test fun `an empty list from the server removes every tag and every line`() {
        val c = caps(""","experimental":{"looks":[],"label":"Experimental","notes":{},"note":null}""")
        assertEquals(emptySet<String>(), c.experimentalLooks.looks)
        assertNull(ExperimentalRules.line(c.experimentalLooks, "cartoon", "Cartoon"))
        assertFalse(ExperimentalRules.isExperimental(c.experimentalLooks, "cartoon"))
    }

    @Test fun `junk inside the list is dropped, never a crash`() {
        val c = caps(""","experimental":{"looks":["cartoon",3,null,"","two words",{"a":1}],"notes":{"cartoon":7,"real":"  "}}""")
        assertEquals(setOf("cartoon"), c.experimentalLooks.looks); assertTrue(c.experimentalLooks.notes.isEmpty())
    }

    @Test fun `the bundled line and tag read in English and in Spanish and are short and plain`() {
        val b = ExperimentalCaps.BUNDLED
        assertEquals("Experimental", ExperimentalRules.label(b))
        assertEquals("Cartoon is experimental. Results can vary.", ExperimentalRules.line(b, "cartoon", "Cartoon"))
        inSpanish {
            assertEquals("Experimental", ExperimentalRules.label(b))
            assertEquals("Animado es experimental. Los resultados pueden variar.", ExperimentalRules.line(b, "cartoon", "Animado"))
        }
        assertNull(ExperimentalRules.line(b, "real", "Real"))
        val banned = Regex("(?i)\\b(beta|preview|test|coming soon|pr[oó]ximamente|prueba)\\b|[—–]")
        for (tag in listOf("en", "es")) {
            val strings = (if (tag == "en") "values" else "values-es").let { File("src/main/res/$it/strings_looks.xml").readText() }
            val mine = Regex("""<string name="(looks_experimental\w*)">(.*?)</string>""").findAll(strings).map { it.groupValues[1] to it.groupValues[2] }.toMap()
            assertEquals(setOf("looks_experimental", "looks_experimental_note"), mine.keys)
            for ((k, v) in mine) { assertFalse("$tag $k: $v", banned.containsMatchIn(v)); assertTrue("$tag $k", v.length < 60) }
        }
    }

    @Test fun `TalkBack hears the tag after the tile's words`() {
        assertEquals("Cartoon, Characters explain it, Experimental", ExperimentalRules.spoken("Cartoon, Characters explain it", true, ExperimentalCaps.BUNDLED))
        assertEquals("Real, Photos and footage", ExperimentalRules.spoken("Real, Photos and footage", false, ExperimentalCaps.BUNDLED))
        assertEquals("Cartoon, Experimental", ExperimentalRules.spoken("Cartoon", true, ExperimentalCaps(setOf("cartoon"), "Experimental")))
    }

    @Test fun `a video whose record says experimental carries the tag, any other does not`() {
        fun item(extra: String) = VideoItem.fromJson(obj("""{"video_id":"v1","status":"COMPLETED","title":"Rain"$extra}"""))
        assertTrue(item(""","experimental":true,"look":{"chosen":"auto","applied":"cartoon"}""").experimental)
        assertFalse(item(""","look":{"chosen":"real","applied":"real"}""").experimental)
        assertFalse(item(""","experimental":"yes"""").experimental)
        assertFalse(item("").experimental)
    }

    @Test fun `the tag changes nothing in what is sent`() {
        val c = caps(""","experimental":{"looks":["cartoon"]}""")
        val choice = LookChoice("cartoon", listOf("fox"))
        val b = kotlinx.serialization.json.buildJsonObject { choice.putInto(this) }
        assertEquals("""{"look":"cartoon","cast":["fox"]}""", b.toString())
        assertNotNull(c.experimental)
    }
}
