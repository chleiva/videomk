package com.videomk.app

import com.videomk.app.core.*
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.*
import org.junit.Test

/**
 * R277 (docs/EXPERIMENTAL_REFUND_ONCE_2026-11-30.md): the one-time goodwill refund. The server decides; the app reads its status, draws ONE calm row and one confirmation, and says
 * the exact words in English and Spanish. Nothing is offered without the server's refund block (the switch is off), nothing after the account used it.
 */
class ExperimentalRefundTest {
    private fun obj(text: String): JsonObject = Json.parseToJsonElement(text).jsonObject
    private val base = """"aspects":[{"id":"16:9","label":"Landscape","ready":true}],"resolutions":[{"id":"1080p","label":"1080p"}]"""
    private fun caps(extra: String) = Capabilities.fromJson(obj("{$base$extra}"))
    private fun <T> inSpanish(f: () -> T): T { val old = Txt.provider; try { Txt.provider = JvmStringProvider("es"); return f() } finally { Txt.provider = old } }
    private val used = RefundUsed("2026-12-01T09:30:00Z", 3)
    private val OFFER_FULL = VideoRefund.Offer(3, "2026-12-14T10:00:00Z", listOf("cutout_person"), "Person cut-out", "B", "C")

    @Test fun `capabilities carry the refund block, absent means off`() {
        assertNull(caps("").experimentalLooks.refund)
        assertNull(caps(""","experimental":{"looks":["cartoon"]}""").experimentalLooks.refund)
        assertEquals(RefundCaps(14, null), caps(""","experimental":{"looks":["cartoon"],"refund":{"days":14,"used":null}}""").experimentalLooks.refund)
        assertEquals(RefundCaps(14, used), caps(""","experimental":{"looks":["cartoon"],"refund":{"days":14,"used":{"at":"2026-12-01T09:30:00Z","credits":3}}}""").experimentalLooks.refund)
        assertNull(caps(""","experimental":{"looks":["cartoon"],"refund":{"days":14,"used":{"at":"yesterday","credits":3}}}""").experimentalLooks.refund!!.used)
    }

    @Test fun `the video record carries the offer or the refunded state`() {
        fun v(extra: String) = VideoItem.fromJson(obj("""{"video_id":"v1","status":"COMPLETE","experimental":true$extra}"""))
        assertEquals(OFFER_FULL, v(""","experimental_refund":{"state":"offer","credits":3,"until":"2026-12-14T10:00:00Z","features":["cutout_person"],"names":"Person cut-out","body":"B","confirm_body":"C"}""").experimentalRefund)
        assertEquals(VideoRefund.Refunded(3, "2026-12-01T09:30:00Z"), v(""","experimental_refund":{"state":"refunded","credits":3,"at":"2026-12-01T09:30:00Z"}""").experimentalRefund)
        for (bad in listOf("", ""","experimental_refund":null""", ""","experimental_refund":"offer"""", ""","experimental_refund":{"state":"offer"}""", ""","experimental_refund":{"state":"offer","credits":0}""",
            // R412 rule 1: an offer without features, names, body or confirm_body (an older server, or a half answer) is no offer
            ""","experimental_refund":{"state":"offer","credits":3}""", ""","experimental_refund":{"state":"offer","credits":3,"features":[],"names":"N","body":"B","confirm_body":"C"}""",
            ""","experimental_refund":{"state":"offer","credits":3,"features":["dub"],"names":"","body":"B","confirm_body":"C"}""", ""","experimental_refund":{"state":"offer","credits":3,"features":["dub"],"names":"N","body":" ","confirm_body":"C"}""",
            ""","experimental_refund":{"state":"offer","credits":3,"features":["dub"],"names":"N","body":"B"}""", ""","experimental_refund":{"state":"refunded","credits":3}""", ""","experimental_refund":{"state":"x","credits":3}"""))
            assertNull(bad, v(bad).experimentalRefund)
    }

    @Test fun `one rule for the row`() {
        val caps = RefundCaps(14, null)
        val offer = VideoRefund.Offer(3, null, listOf("cutout_person"), "Person cut-out", "B", "C")
        assertEquals(RefundView.Offer(3, "Person cut-out", "B", "C"), ExperimentalRefundRules.view(true, caps, offer))   // the server's words travel to the row and the dialog
        assertNull("not an experimental video", ExperimentalRefundRules.view(false, caps, offer))
        assertNull("the switch is off", ExperimentalRefundRules.view(true, null, offer))
        assertNull("not on offer for this video", ExperimentalRefundRules.view(true, caps, null))
        assertEquals(RefundView.Used(used.at), ExperimentalRefundRules.view(true, RefundCaps(14, used), offer))
        assertEquals(RefundView.Used(used.at), ExperimentalRefundRules.view(true, RefundCaps(14, used), null))
        assertEquals("what this phone just did counts at once", RefundView.Used(used.at), ExperimentalRefundRules.view(true, caps, offer, used))
        assertEquals(RefundView.Used("2026-12-02T00:00:00Z"), ExperimentalRefundRules.view(true, caps, VideoRefund.Refunded(3, "2026-12-02T00:00:00Z")))
        assertNull(ExperimentalRefundRules.view(false, RefundCaps(14, used), null))
    }

    @Test fun `what the call answered`() {
        assertEquals(RefundResult.Done(3, "2026-12-01T09:30:00Z"), ExperimentalRefundRules.result(200, obj("""{"ok":true,"credits":3,"at":"2026-12-01T09:30:00Z","already":true}""")))
        assertEquals("the server's message is kept for the line after success", RefundResult.Done(3, "2026-12-01T09:30:00Z", "Done: 3 credits."), ExperimentalRefundRules.result(200, obj("""{"ok":true,"credits":3,"at":"2026-12-01T09:30:00Z","message":"Done: 3 credits."}""")))
        assertEquals("R412 rule 5: 409 not_experimental is like the other 409s", RefundResult.Refused("Not experimental.", false), ExperimentalRefundRules.result(409, obj("""{"code":"not_experimental","message":"Not experimental."}""")))
        assertEquals(RefundResult.Refused("m", true), ExperimentalRefundRules.result(409, obj("""{"code":"already_used","message":"m"}""")))
        assertEquals(RefundResult.Refused("m", false), ExperimentalRefundRules.result(409, obj("""{"code":"window_over","message":"m"}""")))
        assertEquals(RefundResult.Refused("m", false), ExperimentalRefundRules.result(404, obj("""{"code":"not_found","message":"m"}""")))
        assertEquals(RefundResult.Unsupported, ExperimentalRefundRules.result(403, null))
        assertEquals(RefundResult.Unsupported, ExperimentalRefundRules.result(404, null))
        assertEquals(RefundResult.Refused("That did not go through. Please try again.", false), ExperimentalRefundRules.result(500, null))
    }

    @Test fun `the line under the picker shows only for an experimental look after the refund was used and only a few times`() {
        val c = RefundCaps(14, used)
        assertTrue(ExperimentalRefundRules.showLine(true, c, null, 0))
        assertFalse(ExperimentalRefundRules.showLine(false, c, null, 0))
        assertFalse(ExperimentalRefundRules.showLine(true, RefundCaps(14, null), null, 0))
        assertFalse(ExperimentalRefundRules.showLine(true, null, used, 0))
        assertTrue(ExperimentalRefundRules.showLine(true, RefundCaps(14, null), used, 0))
        assertFalse(ExperimentalRefundRules.showLine(true, c, null, ExperimentalRefundRules.LINE_SHOWS))
    }

    @Test fun `English words, exactly`() {
        assertEquals("Not what you hoped for?", Txt.s(R.string.xref_title))
        assertEquals("Get my credits back", Txt.s(R.string.xref_action))
        assertEquals("Get 3 credits back?", Txt.n(R.plurals.xref_confirm_title, 3)); assertEquals("Get 1 credit back?", Txt.n(R.plurals.xref_confirm_title, 1))
        assertEquals("Get my credits back", Txt.s(R.string.xref_confirm)); assertEquals("Keep as is", Txt.s(R.string.xref_keep))
        assertEquals("Done. 3 credits are back in your balance.", Txt.n(R.plurals.xref_done, 3))
        assertEquals("Done. 1 credit is back in your balance.", Txt.n(R.plurals.xref_done, 1))
        assertEquals("One-time refund for an experimental feature used on 1 Dec 2026.", Txt.s(R.string.xref_used, "1 Dec 2026"))
        assertEquals("You have used your one-time Cartoon refund. From here, Cartoon videos use credits like any other video. We keep improving it.", Txt.s(R.string.xref_line))
    }

    @Test fun `Spanish words, exactly (the style is Animado)`() = inSpanish {
        assertEquals("¿No salió como esperabas?", Txt.s(R.string.xref_title))
        assertEquals("Recuperar mis créditos", Txt.s(R.string.xref_action))
        assertEquals("¿Recuperar 3 créditos?", Txt.n(R.plurals.xref_confirm_title, 3)); assertEquals("¿Recuperar 1 crédito?", Txt.n(R.plurals.xref_confirm_title, 1))
        assertEquals("Recuperar mis créditos", Txt.s(R.string.xref_confirm)); assertEquals("Dejarlo así", Txt.s(R.string.xref_keep))
        assertEquals("Listo. 3 créditos volvieron a tu saldo.", Txt.n(R.plurals.xref_done, 3))
        assertEquals("Listo. 1 crédito volvió a tu saldo.", Txt.n(R.plurals.xref_done, 1))
        assertEquals("Devolución única por una función experimental usada el 1 dic 2026.", Txt.s(R.string.xref_used, "1 dic 2026"))
        assertEquals("Ya usaste tu devolución única de Animado. Desde ahora, los videos Animado usan créditos como cualquier otro video. Seguimos mejorándolo.", Txt.s(R.string.xref_line))
    }

    @Test fun `never blames, never says no refunds, no dashes as punctuation`() {
        val ids = listOf(R.string.xref_title, R.string.xref_action, R.string.xref_confirm, R.string.xref_keep, R.string.xref_error, R.string.xref_line)
        for (loc in listOf("en", "es")) {
            val old = Txt.provider
            try {
                Txt.provider = JvmStringProvider(loc)
                val all = ids.map { Txt.s(it) } + Txt.s(R.string.xref_used, "x") + (1..3).flatMap { listOf(Txt.n(R.plurals.xref_confirm_title, it), Txt.n(R.plurals.xref_done, it)) }
                for (w in all) {
                    assertFalse(w, Regex("[—–]| - ").containsMatchIn(w))
                    assertFalse(w, Regex("cost is on you|won't refund|will not refund|already know the quality|no refunds|no hay reembolsos|corre por tu cuenta|ya conoces la calidad", RegexOption.IGNORE_CASE).containsMatchIn(w))
                }
            } finally { Txt.provider = old }
        }
    }

    @Test fun `R412 the Cartoon-only texts are gone and the screen draws the servers words`() {
        for (loc in listOf("values", "values-es")) {
            val x = java.io.File("src/main/res/$loc/strings_xref.xml").readText()
            for (gone in listOf("xref_body", "xref_confirm_body")) assertFalse("$gone must be removed from $loc", x.contains("name=\"$gone\""))
            // the xref_done line no longer names Cartoon; only the Create line (xref_line) still does, for the Cartoon look
            val done = x.substringAfter("<plurals name=\"xref_done\">").substringBefore("</plurals>")
            assertFalse(done, Regex("Cartoon|Animado").containsMatchIn(done))
        }
        val ui = java.io.File("src/main/kotlin/com/videomk/app/ui/VideoDetailScreen.kt").readText()
        assertTrue(ui.contains("refund.confirmBody")); assertTrue(ui.contains("refund.body")); assertFalse(ui.contains("R.string.xref_body")); assertFalse(ui.contains("R.string.xref_confirm_body"))
        assertTrue(java.io.File("src/main/kotlin/com/videomk/app/ui/AppViewModel.kt").readText().contains("r.message ?: Txt.n(R.plurals.xref_done"))
    }
}
