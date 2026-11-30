package com.videomk.app

import org.junit.Assert.*
import org.junit.Test
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory

/**
 * R245 (owner, 30 Nov: "never the word summary/summarize"; spec acceptance 3, 15, 36): no user-visible string, in any strings file of either language, says summary, summarize or summarization
 * (Spanish: resumen, resumir), no lv_* long-video key exists, no per-upload question exists, nothing says a video is limited to "5 s" in a hard-coded way, and the strings that told people that
 * photos are set aside are gone.
 */
class StringsGuardTest {
    private class S(val file: String, val name: String, val text: String)

    private fun all(dir: String): List<S> = File("src/main/res/$dir").listFiles { f -> f.name.startsWith("strings") && f.name.endsWith(".xml") }!!.sortedBy { it.name }.flatMap { f ->
        val nodes = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(f).documentElement.childNodes
        (0 until nodes.length).mapNotNull { nodes.item(it) as? org.w3c.dom.Element }.flatMap { e ->
            when (e.tagName) {
                "string" -> listOf(S(f.name, e.getAttribute("name"), e.textContent))
                "plurals" -> e.getElementsByTagName("item").let { items -> (0 until items.length).map { S(f.name, e.getAttribute("name"), items.item(it).textContent) } }
                else -> emptyList()
            }
        }
    }

    private val en by lazy { all("values") }
    private val es by lazy { all("values-es") }

    @Test fun `no user-visible string says summary, summarize or summarization, or resumen or resumir`() {
        val bad = Regex("(?i)\\b(summar\\w*|resum(en|enes|ir|ido|imos|iendo))\\b")
        assertEquals("English strings", emptyList<String>(), en.filter { bad.containsMatchIn(it.text) }.map { "${it.file}:${it.name}" })
        assertEquals("Spanish strings", emptyList<String>(), es.filter { bad.containsMatchIn(it.text) }.map { "${it.file}:${it.name}" })
        assertTrue("the scan reads every strings file", en.size > 500 && es.size > 500)
    }

    @Test fun `the long-video mode has no strings left, in either language`() {
        assertEquals(emptyList<String>(), (en + es).filter { it.name.startsWith("lv_") }.map { it.name })
        assertFalse(File("src/main/res/values/strings_longvideo.xml").exists()); assertFalse(File("src/main/res/values-es/strings_longvideo.xml").exists())
    }

    @Test fun `nothing asks whether to upload a video from Create, nor says the first 5 seconds in a hard-coded way`() {
        val names = (en + es).map { it.name }
        assertTrue("no 'Upload this video?' question", names.none { it.startsWith("lv_offer") || it == "lv_nothing_charged_yet" })
        val five = Regex("(?i)(\\b5 s\\b|\\b5 seconds\\b|\\b5 segundos\\b|first 5|primeros 5|five seconds)")
        // R249: My media's own add sheet is gone too (no mvid_offer_*): uploads never ask, in Create or in My media
        assertTrue("no mvid_offer strings", names.none { it.startsWith("mvid_offer") })
        val hits = (en + es).filter { five.containsMatchIn(it.text) }.map { "${it.file}:${it.name}" }
        assertEquals("hard-coded 5-second wording", emptyList<String>(), hits)
    }

    @Test fun `the strings that told people their photos or looks were limited by media are gone from Create`() {
        val names = (en + es).map { it.name }.toSet()
        for (gone in listOf("lv_photos_aside", "lv_hint_title", "vclip_sheet_title", "vclip_sheet_keep", "mvid_pick_title", "photos_grid_remove_all", "create_add_photos_optional")) assertFalse("$gone must be gone", gone in names)
        assertFalse((en + es).any { Regex("(?i)(photos are not used|not used when you|set aside|fotos no se usan)").containsMatchIn(it.text) })
    }

    @Test fun `every cx string has a Spanish twin with the same placeholders and the spec's words`() {
        val e = en.filter { it.name.startsWith("cx_") }.groupBy { it.name }; val s = es.filter { it.name.startsWith("cx_") }.groupBy { it.name }
        assertEquals(e.keys, s.keys); assertTrue("${e.size} cx strings", e.size >= 50)
        fun ph(t: String) = Regex("%(\\d+\\$)?[sd]").findAll(t).map { it.value.replace(Regex("\\d+\\$"), "") }.sorted().toList()
        for ((k, v) in e) assertEquals("placeholders of $k", v.map { ph(it.text) }.maxByOrNull { it.size }, s[k]!!.map { ph(it.text) }.maxByOrNull { it.size })
        fun t(l: List<S>, k: String) = l.first { it.name == k }.text
        assertEquals("Tell the story of our trip", t(en, "cx_ex_1")); assertEquals("Cuenta la historia de nuestro viaje", t(es, "cx_ex_1"))
        assertEquals("Use the sound of my videos", t(en, "cx_opt_sound")); assertEquals("Usar el sonido de mis videos", t(es, "cx_opt_sound"))
        assertEquals("From VideoMK library", t(en, "cx_menu_library")); assertEquals("Desde la biblioteca de VideoMK", t(es, "cx_menu_library"))
        assertEquals("Needs a connection", t(en, "cx_menu_offline")); assertEquals("Necesita conexión", t(es, "cx_menu_offline"))
    }
}
