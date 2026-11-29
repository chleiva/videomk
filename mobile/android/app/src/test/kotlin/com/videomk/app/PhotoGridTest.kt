package com.videomk.app

import com.videomk.app.core.*
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import java.io.File

/** R228 (owner bug, 84 photos attached: "I cannot reach all the photos"): the strip draws every attachment, and the grid's model logic. */
class PhotoGridTest {
    @Before fun english() { Txt.provider = JvmStringProvider("en") }
    private fun ids(n: Int, prefix: String = "p") = (1..n).map { "$prefix$it" }

    @Test fun `the strip draws as many tiles as there are attachments, never fewer`() {
        for ((phone, lib, clips) in listOf(Triple(0, 0, 0), Triple(1, 0, 0), Triple(12, 0, 0), Triple(13, 0, 0), Triple(84, 0, 0), Triple(60, 24, 2), Triple(100, 0, 3)))
            assertEquals("$phone + $lib + $clips", phone + lib + clips, PhotoGrid.stripCount(phone, lib, clips))
        val all = PhotoGrid.stripIds(ids(84), ids(10, "l"))
        assertEquals(94, all.size); assertEquals("p84", all[83]); assertEquals("l10", all.last())
        assertEquals("an id seen twice is one tile", 3, PhotoGrid.stripIds(listOf("a", "b"), listOf("b", "c")).size)
    }

    @Test fun `the source of the strip has no cap on the items it draws (the owner bug was take(12))`() {
        val src = listOf("src/main/kotlin/com/videomk/app/ui/CreateScreen.kt").map { File(it).readText() }.single()
        val strip = src.substring(src.indexOf("private fun PhotoStrip("), src.indexOf("private fun RemovableThumb("))
        assertFalse("PhotoStrip must not drop attachments", Regex("""\.take\(\s*\d+""").containsMatchIn(strip.lines().filter { !it.trim().startsWith("//") }.joinToString("\n")))
        assertTrue("every item has a stable key", strip.contains("key = { \"p-\"") && strip.contains("key = { \"l-\""))
    }

    @Test fun `remove at an index, remove selected and remove all`() {
        val a = ids(84)
        val one = PhotoGrid.removeAt(a, 12); assertEquals(83, one.size); assertFalse("p13" in one); assertEquals("p14", one[12])
        assertEquals("a bad index changes nothing", a, PhotoGrid.removeAt(a, 84)); assertEquals(a, PhotoGrid.removeAt(a, -1))
        val last = PhotoGrid.removeAt(a, 83); assertEquals("p83", last.last())
        val some = PhotoGrid.removeSelected(a, setOf("p1", "p40", "p84", "nope")); assertEquals(81, some.size); assertTrue(listOf("p1", "p40", "p84").none { it in some })
        assertEquals(a, PhotoGrid.removeSelected(a, emptySet()))
        assertTrue(PhotoGrid.removeAll(a).isEmpty())
    }

    @Test fun `the selection toggles, counts, forgets what is gone and clears`() {
        val s = PhotoGridSelection()
        assertFalse(s.active)
        s.toggle("p1"); s.toggle("p2"); s.toggle("p3"); assertEquals(3, s.count); assertTrue(s.active)
        s.toggle("p2"); assertEquals(setOf("p1", "p3"), s.selected)
        s.prune(listOf("p1", "p9")); assertEquals(setOf("p1"), s.selected)
        s.clear(); assertEquals(0, s.count); assertFalse(s.active)
    }

    @Test fun `the counter is 84 photos until the server says its cap, then 84 of the cap, read from the server`() {
        assertEquals("84 photos", PhotoGrid.counter(84, null)); assertEquals("1 photo", PhotoGrid.counter(1, null))
        assertEquals("84 of 60", PhotoGrid.counter(84, 60)); assertEquals("12 of 100", PhotoGrid.counter(12, 100))
        val unknown = Capabilities.FALLBACK
        assertNull("nothing known yet: no number of our own", PhotoGrid.cap(unknown))
        assertEquals("the plan's cap wins", 60, PhotoGrid.cap(unknown.copy(fromServer = true, maxPhotos = 100, planMaxPhotos = 60)))
        assertEquals("else the server's general one", 100, PhotoGrid.cap(unknown.copy(fromServer = true, maxPhotos = 100)))
        assertEquals("a raised cap shows as it comes (R230)", 150, PhotoGrid.cap(unknown.copy(fromServer = true, maxPhotos = 100, planMaxPhotos = 150)))
        Txt.provider = JvmStringProvider("es"); assertEquals("84 de 60", PhotoGrid.counter(84, 60)); assertEquals("84 fotos", PhotoGrid.counter(84, null))
    }

    @Test fun `TalkBack names each remove button with its place`() {
        assertEquals("Remove photo 12 of 84", PhotoGrid.removeLabel(11, 84)); assertEquals("Remove photo 1 of 1", PhotoGrid.removeLabel(0, 1))
        Txt.provider = JvmStringProvider("es"); assertEquals("Quitar foto 12 de 84", PhotoGrid.removeLabel(11, 84))
        Txt.provider = JvmStringProvider("en")
        assertEquals("Remove selected (3)", Txt.s(com.videomk.app.R.string.photos_grid_remove_selected, 3)); assertEquals("Remove all", Txt.s(com.videomk.app.R.string.photos_grid_remove_all))
    }
}
