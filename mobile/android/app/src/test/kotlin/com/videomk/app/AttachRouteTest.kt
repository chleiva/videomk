package com.videomk.app

import com.videomk.app.core.AttachMenu
import com.videomk.app.core.AttachRoute
import com.videomk.app.core.AttachRoute.Plan
import com.videomk.app.core.DeckCaps
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** R371: ONE attach control. Mirrors frontend/src/lib/attachRoute.test.ts: routing by type, mixed selections, replace and blocked cases. Pure functions, no device. */
class AttachRouteTest {
    private data class F(val name: String?, val mime: String? = null)
    private val caps = DeckCaps(maxMb = 50, maxSlides = 60, formats = listOf("pptx", "pdf"))
    private val pdfOnly = DeckCaps(maxMb = 50, maxSlides = 60, formats = listOf("pdf"))
    private val photo = F("a.jpg", "image/jpeg")
    private val photo2 = F("b.png", "image/png")
    private val clip = F("c.mp4", "video/mp4")
    private val deckA = F("Q3 plan.pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation")
    private val deckB = F("report.PDF", "application/pdf")

    private fun plan(list: List<F>, caps: DeckCaps? = this.caps, attached: Int = 0, deckActive: Boolean = false) =
        AttachRoute.plan(list, caps, attached, deckActive, { it.name }, { it.mime })

    @Test fun `isDeck is by extension first, any case, and only where the server offers presentations`() {
        assertTrue(AttachRoute.isDeck("a.pptx", null, caps)); assertTrue(AttachRoute.isDeck("A.PDF", "image/jpeg", caps))
        assertFalse(AttachRoute.isDeck("a.jpg", "application/pdf", caps))        // a name that says picture wins over a stray MIME
        assertFalse(AttachRoute.isDeck("a.pptx", null, null))                      // no capabilities.deck: everything is media
        assertFalse(AttachRoute.isDeck("a.pptx", null, pdfOnly))                   // pptx is not on offer; a.pptx is a deck only when listed
        assertTrue(AttachRoute.isDeck("old.key", null, caps)); assertTrue(AttachRoute.isDeck("old.ppt", null, caps))   // recognised: the deck flow says "export it first"
        assertFalse(AttachRoute.isDeck("notes.docx", null, caps))
    }

    @Test fun `without an extension the PowerPoint or PDF MIME type decides`() {
        assertTrue(AttachRoute.isDeck(null, "application/pdf", caps))
        assertTrue(AttachRoute.isDeck("download", deckA.mime, caps))
        assertFalse(AttachRoute.isDeck("download", "application/pdf", pdfOnly.copy(formats = listOf("pptx"))))
        assertFalse(AttachRoute.isDeck("download", "video/mp4", caps))
    }

    @Test fun `the picker offers pictures, videos and exactly the presentation types the server lists`() {
        assertArrayEquals(arrayOf("image/*", "video/*", deckA.mime!!, "application/pdf"), AttachRoute.pickerTypes(caps))
        assertArrayEquals(arrayOf("image/*", "video/*", "application/pdf"), AttachRoute.pickerTypes(pdfOnly))
        assertArrayEquals(arrayOf("image/*", "video/*"), AttachRoute.pickerTypes(null))
    }

    @Test fun `route splits media and presentation, the last presentation wins`() {
        val r = AttachRoute.route(listOf(photo, deckA, clip, deckB), caps, { it.name }, { it.mime })
        assertEquals(listOf(photo, clip), r.media); assertEquals(deckB, r.deck); assertEquals(1, r.extraDecks)
        val none = AttachRoute.route(listOf(photo, clip), caps, { it.name }, { it.mime })
        assertNull(none.deck); assertEquals(0, none.extraDecks)
    }

    @Test fun `photos and videos alone go the media way, as before`() {
        assertEquals(Plan.Media(listOf(photo, clip)), plan(listOf(photo, clip)))
        assertEquals(Plan.Media(listOf(photo, deckA)), plan(listOf(photo, deckA), caps = null))   // server without presentations: everything is media
    }

    @Test fun `a presentation alone becomes the deck, and replaces the one in place`() {
        assertEquals(Plan.Deck(deckA, false), plan(listOf(deckA)))
        assertEquals(Plan.Deck(deckB, true), plan(listOf(deckB), deckActive = true))
        assertEquals(Plan.Deck(deckB, false), plan(listOf(deckA, deckB)))   // two in one pick: the last one
    }

    @Test fun `a presentation picked together with photos or videos asks which to use`() {
        assertEquals(Plan.Ask(deckA, listOf(photo, clip)), plan(listOf(photo, deckA, clip)))
    }

    @Test fun `mixed selection while something is attached says media is not added`() {
        assertEquals(Plan.DeckBlocksMedia(2), plan(listOf(photo, deckA, photo2), attached = 3))
        assertEquals(Plan.DeckBlocksMedia(1), plan(listOf(photo, deckA), deckActive = true))
    }

    @Test fun `a presentation while media is attached is blocked with the plain line`() {
        assertEquals(Plan.BlockedByMedia(deckA), plan(listOf(deckA), attached = 1))
    }

    @Test fun `photos while a presentation is in place are not added`() {
        assertEquals(Plan.DeckBlocksMedia(2), plan(listOf(photo, clip), deckActive = true))
        assertEquals(Plan.Media(emptyList<F>()), plan(emptyList(), deckActive = true))   // an empty pick changes nothing
    }

    @Test fun `the attach menu gains a Files row only where presentations are offered`() {
        assertEquals(listOf(AttachMenu.Item.FromPhone, AttachMenu.Item.FromVideoMK), AttachMenu.items(false))
        assertEquals(listOf(AttachMenu.Item.FromPhone, AttachMenu.Item.Files, AttachMenu.Item.FromVideoMK), AttachMenu.items(true))
        assertEquals(3, AttachMenu.items(true).map { it.tag }.distinct().size)
    }

    @Test fun `there is no separate Presentation to video row in Options or the video settings sheet`() {
        val dir = java.io.File("src/main/kotlin/com/videomk/app/ui").takeIf { it.isDirectory } ?: java.io.File("app/src/main/kotlin/com/videomk/app/ui")
        for (f in listOf("OptionsSheet.kt", "VideoSettingsSheet.kt")) {
            val src = java.io.File(dir, f).readText()
            assertFalse("$f still has the presentation row", src.contains("photo_menu_presentation") || src.contains("onPresentation") || src.contains("testTag(\"addDeck\")"))
        }
    }
}
