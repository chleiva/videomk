package com.videomk.app

import com.videomk.app.core.*
import org.junit.Assert.*
import org.junit.Test
import java.io.File

/** R228 (owner bug, 84 photos attached: "I cannot reach all the photos"): the strip draws every attachment; the cap shown is the server's. */
class PhotoGridTest {
    @Test fun `the cap next to the counter is the server's number, never one of the app's own`() {
        val unknown = Capabilities.FALLBACK
        assertNull("nothing known yet: no number of our own", PhotoGrid.cap(unknown))
        assertEquals("the plan's cap wins", 60, PhotoGrid.cap(unknown.copy(fromServer = true, maxPhotos = 100, planMaxPhotos = 60)))
        assertEquals("else the server's general one", 100, PhotoGrid.cap(unknown.copy(fromServer = true, maxPhotos = 100)))
        assertEquals("a raised cap shows as it comes (R230)", 150, PhotoGrid.cap(unknown.copy(fromServer = true, maxPhotos = 100, planMaxPhotos = 150)))
    }

    @Test fun `the source of the strip and of the grid has no cap on the items it draws (the owner bug was take(12))`() {
        val src = File("src/main/kotlin/com/videomk/app/ui/AttachUi.kt").readText()
        val strip = src.substring(src.indexOf("internal fun AttachedStrip("), src.indexOf("/** The status words of the counter row"))
        val grid = src.substring(src.indexOf("internal fun AttachGridSheet("), src.indexOf("/** All / Photos / Videos with their counts"))
        for ((name, code) in listOf("strip" to strip, "grid" to grid)) {
            assertFalse("the $name must not drop attachments", Regex("""\.take\(\s*\d+""").containsMatchIn(code.lines().filter { !it.trim().startsWith("//") }.joinToString("\n")))
            assertTrue("every item of the $name has a stable key", code.contains("key = { it.id }"))
        }
    }
}
