package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.jsonArray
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

/** R406 on Android: the same cases as frontend/src/lib/fixWord.test.ts, plus the three request bodies and the journey of the sheet. Pure Kotlin, no network, no model. */
class FixWordTest {
    @Before fun en() { Txt.provider = JvmStringProvider("en") }
    @After fun back() { Txt.provider = JvmStringProvider("en") }

    private val previewJson = """{"rev":3,"fix_word":{"wrong":"Matías","right":"Mattia","kind":"recording","total":12,"places":{"captions":9,"board":2,"titles":1},"free":true,"free_left":2,"free_per_video":3,"warnings":["dub_not_changed"]},"edit_quote":{"credits":0,"token":null}}"""

    @Test fun `accepts names in any language and refuses markup, escapes and length`() {
        for (ok in listOf("Mattia", "Matías", "Jean-Luc", "O'Brien", "St. John", "Zoë 2", "Ana María")) assertNull(ok, FixWord.validate(ok))
        assertEquals(FixWord.TermError.Empty, FixWord.validate("")); assertEquals(FixWord.TermError.Empty, FixWord.validate("   "))
        for (bad in listOf("<b>x</b>", "Mat%{x}", "a:b", "a\\b", "a/b", "a;b", "\"x\"", "123", "a_b", "http", "a..b", "a&b")) assertEquals(bad, FixWord.TermError.Chars, FixWord.validate(bad))
        assertEquals(FixWord.TermError.Long, FixWord.validate("a".repeat(41)))
        assertNull(FixWord.validate("a".repeat(40)))
    }

    @Test fun `needs two different words, accents and capitals do not matter when finding`() {
        assertTrue(FixWord.canPreview("Matías", "Mattia"))
        assertFalse(FixWord.canPreview("Matías", "Matías")); assertFalse(FixWord.canPreview("", "Mattia"))
        assertTrue(FixWord.sameWord("Matías", "MATIAS")); assertFalse(FixWord.sameWord("Matías", "Mattia"))
    }

    @Test fun `the preview reads the servers counts, price and notes`() {
        val p = FixWord.parsePreview(parseObject(previewJson))!!
        assertEquals(3, p.rev); assertEquals(12, p.total); assertTrue(p.free); assertEquals(2, p.freeLeft); assertEquals(0, p.credits); assertNull(p.token); assertTrue(p.audioKept); assertTrue(p.dubNote)
        assertNull(FixWord.parsePreview(parseObject("{}")))
        val paid = FixWord.parsePreview(parseObject("""{"fix_word":{"total":4,"free":false},"edit_quote":{"credits":1,"token":"q1.x"}}"""))!!
        assertFalse(paid.free); assertEquals(1, paid.credits); assertEquals("q1.x", paid.token); assertFalse(paid.audioKept)
    }

    @Test fun `says how many places change before the person confirms, in both languages`() {
        val p = FixWord.parsePreview(parseObject(previewJson))!!
        assertEquals("12 places will change: 9 in captions, 2 in board text, 1 in titles", FixWord.placesLine(p.total, p.places))
        assertEquals("1 place will change: 1 in captions", FixWord.placesLine(1, FixWord.Places(captions = 1)))
        Txt.provider = JvmStringProvider("es")
        assertEquals("12 sitios van a cambiar: 9 en subtítulos, 2 en el texto de la pizarra, 1 en títulos", FixWord.placesLine(p.total, p.places))
    }

    @Test fun `the three bodies are exactly the contract of the server`() {
        // preview: no base_rev (the current revision), quote true, nothing written or charged
        val pv = FixWord.previewBody("Matías", "Mattia")
        assertFalse("base_rev" in pv); assertEquals("true", pv["quote"]!!.jsonPrimitive.content); assertEquals("final", pv["mode"]!!.jsonPrimitive.content)
        val op = pv["ops"]!!.jsonArray.single().jsonObject
        assertEquals("fix_word", op["op"]!!.jsonPrimitive.content); assertEquals("Matías", op["wrong"]!!.jsonPrimitive.content); assertEquals("Mattia", op["right"]!!.jsonPrimitive.content)
        // confirm of a free fix: the preview's rev, no token, no remember unless the switch is on
        val free = FixWord.parsePreview(parseObject(previewJson))!!
        val c = FixWord.confirmBody(free, remember = false)
        assertEquals("3", c["base_rev"]!!.jsonPrimitive.content); assertFalse("price_token" in c); assertFalse("quote" in c)
        assertFalse("remember" in c["ops"]!!.jsonArray.single().jsonObject)
        assertEquals("true", FixWord.confirmBody(free, remember = true)["ops"]!!.jsonArray.single().jsonObject["remember"]!!.jsonPrimitive.content)
        // a paid fix carries the quote token of the preview
        val paid = FixWord.parsePreview(parseObject("""{"rev":4,"fix_word":{"wrong":"a","right":"b","total":4,"free":false},"edit_quote":{"credits":1,"token":"q1.x"}}"""))!!
        assertEquals("q1.x", FixWord.confirmBody(paid, false)["price_token"]!!.jsonPrimitive.content)
        // undo: the current rev
        val u = FixWord.undoBody(7)
        assertEquals("7", u["base_rev"]!!.jsonPrimitive.content); assertEquals("fix_word_undo", u["ops"]!!.jsonArray.single().jsonObject["op"]!!.jsonPrimitive.content)
    }

    @Test fun `every refusal has a plain sentence and an unknown one is the generic line`() {
        assertEquals(R.string.fix_err_not_found, FixWord.errorRes(FixWordError(404, "fix_word_not_found", "")))
        assertEquals(R.string.fix_err_too_long, FixWord.errorRes(FixWordError(422, "fix_word_too_long", "", listOf(FixWordError.Overflow("caption", 30, "x")))))
        assertEquals(R.string.fix_err_blocked, FixWord.errorRes(FixWordError(400, "fix_word_blocked", "")))
        assertEquals(R.string.fix_err_same, FixWord.errorRes(FixWordError(400, "fix_word_same", "")))
        assertEquals(R.string.fix_err_chars, FixWord.errorRes(FixWordError(400, "fix_word_bad_text", "")))
        assertEquals(R.string.fix_err_long, FixWord.errorRes(FixWordError(400, "fix_word_too_long_text", "")))
        assertEquals(R.string.fix_err_stale, FixWord.errorRes(FixWordError(409, "price_changed", "")))
        assertEquals(R.string.fix_err_stale, FixWord.errorRes(FixWordError(409, "edit_quote_required", "")))
        assertEquals(R.string.fix_err_busy, FixWord.errorRes(FixWordError(409, "busy", "")))
        assertEquals(R.string.fix_err_credits, FixWord.errorRes(FixWordError(402, "insufficient_credits", "")))
        assertEquals(R.string.fix_err_generic, FixWord.errorRes(FixWordError(500, "error", ""))); assertEquals(R.string.fix_err_generic, FixWord.errorRes(java.io.IOException()))
    }

    @Test fun `the menu entry only where the server says the video can have a word fixed`() {
        val base = """{"video_id":"v1","status":"COMPLETE","title":"t"%s}"""
        assertEquals(true, VideoItem.fromJson(parseObject(base.format(""","can_fix_word":true"""))).canFixWord)
        assertNull(VideoItem.fromJson(parseObject(base.format(""))).canFixWord)
        assertTrue(FixWord.offered(true, finished = true)); assertFalse(FixWord.offered(null, true)); assertFalse(FixWord.offered(false, true)); assertFalse(FixWord.offered(true, false))
    }

    @Test fun `reads the spellings the person asked us to remember`() {
        assertEquals(listOf(SavedSpelling("Matías", "Mattia")), SavedSpelling.list(parseObject("""{"spellings":[{"wrong":"Matías","right":"Mattia"},{"wrong":1},null]}""")))
        assertTrue(SavedSpelling.list(parseObject("{}")).isEmpty())
    }

    // ---------------------------------------------------------------- the journey of the sheet
    private class FakeApi : FixWordApi {
        val calls = mutableListOf<String>(); var previewError: Exception? = null; var confirmError: Exception? = null; var remembered = false
        var preview = FixWord.parsePreview(parseObject("""{"rev":3,"fix_word":{"wrong":"Matías","right":"Mattia","kind":"recording","total":12,"places":{"captions":9,"board":2,"titles":1},"free":true,"free_left":2,"free_per_video":3},"edit_quote":{"credits":0}}"""))!!
        override suspend fun fixPreview(videoId: String, wrong: String, right: String): FixWord.Preview { calls += "preview:$wrong>$right"; previewError?.let { throw it }; return preview }
        override suspend fun fixConfirm(videoId: String, p: FixWord.Preview, remember: Boolean): FixDone { calls += "confirm:${p.rev}:$remember"; confirmError?.let { throw it }; return FixDone(4, remembered) }
        override suspend fun fixUndo(videoId: String, rev: Int): Int { calls += "undo:$rev"; return 5 }
        override suspend fun fixSpellings() = emptyList<SavedSpelling>()
        override suspend fun fixRemoveSpelling(wrong: String) = true
        override suspend fun fixClearSpellings() = true
    }

    @Test fun `preview, confirm, undo`() = runTest {
        val api = FakeApi(); val f = FixWordFlow(api, "v1")
        f.look("  Matías ", "Mattia")
        assertEquals("the words are sent trimmed", listOf("preview:Matías>Mattia"), api.calls)
        assertTrue(f.step is FixStep.Preview)
        f.confirm(remember = false)
        assertEquals(FixStep.Done(4, false), f.step)
        f.undo()
        assertEquals(FixStep.Undone, f.step)
        assertEquals(listOf("preview:Matías>Mattia", "confirm:3:false", "undo:4"), api.calls)   // undo goes with the revision the confirm answered
    }

    @Test fun `remember is sent only when the switch was on, and the saved note shows`() = runTest {
        val api = FakeApi().also { it.remembered = true }; val f = FixWordFlow(api, "v1")
        f.look("a b", "c d"); f.confirm(remember = true)
        assertEquals("confirm:3:true", api.calls.last()); assertEquals(FixStep.Done(4, true), f.step)
    }

    @Test fun `a refusal never moves the step but for its sentence, and nothing is sent for words that do not pass`() = runTest {
        val api = FakeApi(); val f = FixWordFlow(api, "v1")
        f.look("Matías", "Matías"); f.look("", "x"); f.look("<b>", "x")
        assertTrue(api.calls.isEmpty()); assertEquals(FixStep.Edit, f.step)
        api.previewError = FixWordError(404, "fix_word_not_found", "")
        f.look("Matías", "Mattia")
        assertEquals(FixStep.Edit, f.step); assertEquals(R.string.fix_err_not_found, f.error)
        api.previewError = null; f.look("Matías", "Mattia"); assertNull(f.error)
        api.confirmError = FixWordError(409, "busy", "")
        f.confirm(false)
        assertTrue("the preview stays so the person can try again", f.step is FixStep.Preview); assertEquals(R.string.fix_err_busy, f.error)
        f.back(); assertEquals(FixStep.Edit, f.step); assertNull(f.error)
        val noApi = FixWordFlow(null, "v1"); noApi.look("Matías", "Mattia"); assertEquals(R.string.fix_err_generic, noApi.error)
    }

    @Test fun `every fix sentence exists in both languages and the plurals have both forms`() {
        val en = File("src/main/res/values/strings_fix.xml").readText(); val es = File("src/main/res/values-es/strings_fix.xml").readText()
        val names = Regex("""<(?:string|plurals) name="(fix_[a-z_]+)"""").findAll(en).map { it.groupValues[1] }.toList()
        assertTrue(names.size >= 45)
        for (n in names) assertTrue("missing in es: $n", """name="$n"""" in es)
        for (n in listOf("fix_places", "fix_voice_lines", "fix_free_left", "fix_price", "fix_confirm_paid")) for (x in listOf(en, es)) {
            val block = x.substringAfter("""<plurals name="$n">""").substringBefore("</plurals>")
            assertTrue(n, """quantity="one"""" in block && """quantity="other"""" in block)
        }
    }

    @Test fun `the call goes to the edits route and refusals keep the servers code`() {
        val api = File("src/main/kotlin/com/videomk/app/core/Api.kt").readText()
        assertTrue(api.contains("""authed("POST", listOf("videos", videoId, "edits"), body"""))
        assertTrue(api.contains("""library("GET", listOf("summary"))""")); assertTrue(api.contains("""put("remove", wrong)""")); assertTrue(api.contains("""put("clear", true)"""))
    }
}
