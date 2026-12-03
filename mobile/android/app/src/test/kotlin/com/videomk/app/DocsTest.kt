package com.videomk.app

import com.videomk.app.core.*
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** R407 / R408 on Android: the same cases as frontend/src/lib/docs.test.ts, plus the typed request fields (quote, Create, saved request). */
class DocsTest {
    private val deckCaps = DeckCaps(maxMb = 50, maxSlides = 60, formats = listOf("pptx", "pdf"))
    private val docCaps = DocCaps.fromJson(parseObject("""{"formats":["docx","txt","md","rtf","pdf"],"max_mb":20,"max_pages":200,"max_chars":300000}"""))!!
    private val none = { s: String -> s }

    @After fun reset() { Brief.maxLength = Docs.DEFAULT_PROMPT_MAX }

    private fun plan(names: List<String>, attached: Int = 0, deckActive: Boolean = false, docActive: Boolean = false, docs: DocCaps? = docCaps) =
        AttachRoute.plan(names, deckCaps, attached, deckActive, none, { n -> if (n.endsWith(".pdf")) "application/pdf" else if (n.endsWith(".jpg")) "image/jpeg" else null }, docs, docActive)

    // ---------------------------------------------------------------- routing
    @Test fun `a text PDF with photos is never the deck question`() {
        // the old rule (a server without documents): any PDF is a presentation
        assertTrue(AttachRoute.isDeck("trip.pdf", null, deckCaps))
        assertTrue(plan(listOf("trip.pdf", "a.jpg"), docs = null) is AttachRoute.Plan.Ask)
        // with documents offered the PDF is read first: no dialog, the photos go in, the PDF becomes the text
        assertFalse(AttachRoute.isDeck("trip.pdf", "application/pdf", deckCaps, docCaps))
        val p = plan(listOf("trip.pdf", "a.jpg", "b.jpg"))
        assertTrue(p is AttachRoute.Plan.Doc)
        p as AttachRoute.Plan.Doc
        assertEquals("trip.pdf", p.file); assertEquals(listOf("a.jpg", "b.jpg"), p.media)
    }

    @Test fun `a PowerPoint is still always a presentation`() {
        assertTrue(AttachRoute.isDeck("deck.pptx", null, deckCaps, docCaps))
        assertTrue(plan(listOf("deck.pptx", "a.jpg")) is AttachRoute.Plan.Ask)
        assertTrue(plan(listOf("deck.pptx")) is AttachRoute.Plan.Deck)
    }

    @Test fun `Word, text, Markdown and RTF are documents`() {
        for (n in listOf("story.docx", "story.TXT", "story.md", "story.rtf")) assertTrue(n, plan(listOf(n)) is AttachRoute.Plan.Doc)
        assertTrue(plan(listOf("story.txt"), attached = 3) is AttachRoute.Plan.Doc)
        assertTrue(plan(listOf("story.txt"), deckActive = true) is AttachRoute.Plan.DocBlockedByDeck)
        assertTrue((plan(listOf("story.txt"), docActive = true) as AttachRoute.Plan.Doc).replaced)
    }

    @Test fun `the old formats get the calm line through the document slot`() {
        assertTrue(Docs.isDoc("old.doc", null, docCaps))
        assertEquals(DeckCheck.Rejected(DeckProblem.Unsupported), Docs.check("old.doc", null, 10, Docs.journeyCaps(docCaps, deckCaps)))
    }

    @Test fun `media alone and no documents on offer is exactly as before`() {
        assertTrue(plan(listOf("a.jpg")) is AttachRoute.Plan.Media)
        assertTrue(plan(listOf("story.txt"), docs = null) is AttachRoute.Plan.Media)   // an older server: handled as it always was
    }

    @Test fun `the one picker lists the document types the server lists`() {
        val t = AttachRoute.pickerTypes(deckCaps, docCaps).toList()
        for (x in listOf("image/*", "video/*", "application/pdf", "text/plain", "text/markdown", "application/rtf", DeckFormat.Docx.mime, DeckFormat.Pptx.mime)) assertTrue(x, x in t)
        assertFalse(DeckFormat.Docx.mime in AttachRoute.pickerTypes(deckCaps).toList())
    }

    // ---------------------------------------------------------------- local checks
    @Test fun `size, empty and type`() {
        val c = Docs.journeyCaps(docCaps, deckCaps)   // 50 MB: a presentation may be big, a text is limited to the document 20 MB by the server
        assertEquals(DeckCheck.Ok(DeckFormat.Txt), Docs.check("a.txt", null, 100, c))
        assertEquals(DeckCheck.Rejected(DeckProblem.Empty), Docs.check("a.txt", null, 0, c))
        assertEquals(DeckCheck.Ok(DeckFormat.Pdf), Docs.check("a.pdf", null, 30L * 1024 * 1024, c))
        assertEquals(DeckCheck.Ok(DeckFormat.Txt), Docs.check("noext", "text/plain", 5, c))
        val strict = DeckCaps(20, 200, docCaps.formats)
        assertEquals(DeckCheck.Rejected(DeckProblem.TooLarge), Docs.check("a.txt", null, 21L * 1024 * 1024, strict))
        assertEquals(DeckCheck.Ok(DeckFormat.Pdf), Docs.check("a.pdf", null, 30L * 1024 * 1024, strict))
    }

    @Test fun `every converter code maps to a problem and every sentence exists in both languages`() {
        val codes = mapOf("doc_too_large" to DeckProblem.TooLarge, "doc_no_text" to DeckProblem.NoText, "doc_empty" to DeckProblem.Empty, "doc_encrypted" to DeckProblem.Encrypted,
            "doc_macro" to DeckProblem.Macro, "doc_unsafe" to DeckProblem.Unsafe, "doc_corrupt" to DeckProblem.Corrupt, "doc_unsupported" to DeckProblem.Unsupported)
        for ((c, p) in codes) assertEquals(c, p, DeckProblem.fromCode(c))
        val en = java.io.File("src/main/res/values/strings_docs.xml").readText(); val es = java.io.File("src/main/res/values-es/strings_docs.xml").readText()
        val names = Regex("""name="(deck_doc_[a-z_0-9]+)"""").findAll(en).map { it.groupValues[1] }.toList()
        assertTrue(names.size >= 30)
        for (n in names) assertTrue("missing in es: $n", """name="$n"""" in es)
        for (n in listOf("deck_doc_err_too_large", "deck_doc_err_no_text", "deck_doc_err_empty", "deck_doc_err_encrypted", "deck_doc_err_macro", "deck_doc_err_unsafe", "deck_doc_err_corrupt", "deck_doc_err_unsupported")) assertTrue(n, n in names)
    }

    // ---------------------------------------------------------------- the prompt limit is the server's
    @Test fun `the prompt limit is the servers knob with the built-in fallback`() {
        assertEquals(10_000, Capabilities.fromJson(parseObject(MIN_CAPS)).promptMaxChars)
        assertEquals(5_000, Capabilities.fromJson(parseObject(MIN_CAPS)).pasteToFileChars)
        val c = Capabilities.fromJson(parseObject(MIN_CAPS.replace("{\"aspects\"", "{\"prompt_max_chars\":20000,\"paste_to_file_chars\":4000,\"aspects\"")))
        assertEquals(20_000, c.promptMaxChars); assertEquals(4_000, c.pasteToFileChars)
        assertEquals(10_000, Docs.knob(500, 10_000)); assertEquals(10_000, Docs.knob(null, 10_000)); assertEquals(50_000, Docs.knob(50_000, 10_000))
    }

    @Test fun `4848 characters is a valid prompt, and the limit follows the capabilities`() {
        val comic = "word ".repeat(969).trim()   // about the owner's wife's script
        assertTrue(comic.length in 4800..4900)
        assertTrue(Brief.isValid(comic)); assertTrue(Brief.sendable(comic, false))
        assertFalse(Brief.isValid("x".repeat(10_001)))
        Brief.maxLength = 2_500
        assertFalse(Brief.isValid(comic))
        assertEquals(2_500, Brief.MAX_LENGTH)
    }

    // ---------------------------------------------------------------- paste
    @Test fun `converts only a long plain paste, only when documents are on offer`() {
        val long = "word ".repeat(1200)
        assertTrue(Docs.shouldConvertPaste(long, 5000, true))
        assertFalse(Docs.shouldConvertPaste(long, 5000, false))
        assertFalse(Docs.shouldConvertPaste("a short note ".repeat(20), 5000, true))
        assertTrue(Docs.shouldConvertPaste("x".repeat(4848), 4000, true))
        assertFalse(Docs.shouldConvertPaste(" ".repeat(9000) + "hi", 5000, true))
    }

    @Test fun `a paste in the field is found by what was inserted and the box keeps the persons words`() {
        val long = "palabra ".repeat(800)   // 6,400 characters
        val p = Docs.pasteOf("Make it funny.  Thanks", "Make it funny. $long Thanks", 5000, true)
        assertNotNull(p); p!!
        assertEquals("Make it funny.  Thanks", p.rest)
        assertTrue(p.pasted.length > 5000)
        // typing a letter, a short paste, no documents, or a short field never convert
        assertNull(Docs.pasteOf("abc", "abcd", 5000, true))
        assertNull(Docs.pasteOf("", "hello ".repeat(100), 5000, true))
        assertNull(Docs.pasteOf("", long, 5000, false))
        // the whole field is the paste
        assertEquals("", Docs.pasteOf("", long, 5000, true)!!.rest)
        // a paste over a selection
        assertEquals("Tell: ", Docs.pasteOf("Tell: OLD", "Tell: $long", 5000, true)!!.rest)
    }

    @Test fun `the preview is a short word cut start`() {
        assertEquals("one two three", Docs.previewOf("  one   two\nthree "))
        val p = Docs.previewOf("lorem ipsum ".repeat(100), 50)
        assertTrue(p.length <= 51); assertTrue(p.endsWith("…"))
        assertTrue(Docs.hasLocalPreview("a.TXT")); assertTrue(Docs.hasLocalPreview("a.md")); assertFalse(Docs.hasLocalPreview("a.docx"))
    }

    // ---------------------------------------------------------------- the typed field
    @Test fun `the typed field carries the id the reference role and the mode`() {
        assertTrue(Docs.refs(null, DocMode.Auto).isEmpty())
        val r = Docs.refs("d".repeat(16), DocMode.Verbatim)
        assertEquals("""{"id":"dddddddddddddddd","role":"reference","mode":"verbatim"}""", r[0].toJson().toString())
    }

    @Test fun `Create sends documents, no prompt when there are no words, and the price token`() {
        val o = CreateOptions(documents = Docs.refs("d".repeat(16), DocMode.Auto))
        val withWords = GenerateBody.build("tell it as a comic", "req1", o, emptyList(), null, emptyList(), null, null, emptyList(), emptyList(), emptyMap(), "tok")
        val d = withWords["documents"]!!.jsonArray[0].jsonObject
        assertEquals("d".repeat(16), d["id"]!!.jsonPrimitive.content); assertEquals("reference", d["role"]!!.jsonPrimitive.content); assertEquals("auto", d["mode"]!!.jsonPrimitive.content)
        assertEquals("tok", withWords["price_token"]!!.jsonPrimitive.content)
        val noWords = GenerateBody.build("", "req2", o, emptyList(), null, emptyList(), null, null, emptyList(), emptyList(), emptyMap(), null)
        assertFalse("prompt" in noWords); assertTrue("documents" in noWords)
        // no document: the very same body as always (nothing new on the wire)
        val plain = GenerateBody.build("tell it", "req3", CreateOptions(), emptyList(), null, emptyList(), null, null, emptyList(), emptyList(), emptyMap(), null)
        assertFalse("documents" in plain)
        // a long script is sent whole up to the server's limit
        val comic = "word ".repeat(969).trim()
        assertEquals(comic, GenerateBody.build(comic, "req4", CreateOptions(), emptyList(), null, emptyList(), null, null, emptyList(), emptyList(), emptyMap(), null)["prompt"]!!.jsonPrimitive.content)
    }

    @Test fun `the quote carries the document and the words so the token binds`() {
        val refs = Docs.refs("d".repeat(16), DocMode.Brief)
        val inputs = QuoteRules.inputs(CreateOptions(documents = refs), emptyList(), emptyMap(), emptyList(), 0, pendingVideoSeconds = emptyList(), usedSeconds = 45)
        assertEquals(refs, inputs.documents)
        val body = inputs.copy(prompt = "tell it").toJson()
        assertEquals("tell it", body["prompt"]!!.jsonPrimitive.content)
        assertEquals("brief", body["documents"]!!.jsonArray[0].jsonObject["mode"]!!.jsonPrimitive.content)
        // no document and no Auto: no prompt, no documents (exactly as before)
        val plain = QuoteRules.inputs(CreateOptions(), emptyList(), emptyMap(), emptyList(), 0, pendingVideoSeconds = emptyList(), usedSeconds = 45).copy(prompt = "tell it").toJson()
        assertFalse("prompt" in plain); assertFalse("documents" in plain)
        // a long script is not cut at 1,500
        val long = "x".repeat(6000)
        assertEquals(6000, inputs.copy(prompt = long).toJson()["prompt"]!!.jsonPrimitive.content.length)
    }

    @Test fun `the quote answer says what the server decided`() {
        val q = QuoteResult.fromJson(parseObject("""{"credits":40,"documents":[{"id":"dddddddddddddddd","role":"reference","mode":"verbatim","pages":100,"words":40000,"credits":9,"role_source":"signals"}]}"""))!!
        assertEquals(listOf(QuoteDocument("dddddddddddddddd", "reference", DocMode.Verbatim, 100, 40000, 9)), q.documents)
        assertTrue(QuoteResult.fromJson(parseObject("""{"credits":40}"""))!!.documents.isEmpty())
    }

    @Test fun `a saved request keeps its document`() {
        val job = QueuedCreate(id = "q1", owner = null, brief = "x", title = null, createdAt = 0L, options = CreateOptions(documents = Docs.refs("d".repeat(16), DocMode.Verbatim)))
        val back = QueueCodec.decode(QueueCodec.encode(job))!!
        assertEquals(job.options.documents, back.options.documents)
        assertTrue(QueueCodec.decode(QueueCodec.encode(QueuedCreate(id = "q2", owner = null, brief = "x", title = null, options = CreateOptions(), createdAt = 0L)))!!.options.documents.isEmpty())
    }

    // ---------------------------------------------------------------- status
    @Test fun `a ready document has no slides but its facts, an old deck is as before`() {
        val d = DeckStatus.fromJson("d1", parseObject("""{"status":"ready","slides":0,"kind":"document","doc":{"role_suggested":"reference","pages":6,"words":2100,"chars":12000,"has_text":true,"can_deck":false,"credits":0}}""")) as DeckStatus.Ready
        assertEquals("document", d.info.kind); assertEquals(6, d.info.doc!!.pages); assertEquals(2100, d.info.doc!!.words); assertEquals(0, d.info.doc!!.credits)
        val deck = DeckStatus.fromJson("d2", parseObject("""{"status":"ready","slides":10,"suggested_minutes":3,"suggested_credits":30}""")) as DeckStatus.Ready
        assertEquals(10, deck.info.slides); assertNull(deck.info.doc)
        assertTrue(DeckStatus.fromJson("d3", parseObject("""{"status":"ready","slides":0}""")) is DeckStatus.Processing)   // nothing usable: keep waiting
        val failed = DeckStatus.fromJson("d4", parseObject("""{"status":"failed","code":"doc_macro"}""")) as DeckStatus.Failed
        assertEquals(DeckProblem.Macro, DeckProblem.fromCode(failed.code))
    }

    @Test fun `the document caps are read only when complete`() {
        assertNull(DocCaps.fromJson(null))
        assertNull(DocCaps.fromJson(parseObject("""{"formats":["exe"],"max_mb":20,"max_pages":200}""")))
        assertNull(DocCaps.fromJson(parseObject("""{"formats":["txt"],"max_mb":20}""")))
        assertEquals(300000, docCaps.maxChars); assertEquals(20, docCaps.maxMb)
    }

    // ---------------------------------------------------------------- the journey of the document slot
    @Test fun `a pasted text goes through the journey as a txt and ends as a ready document`() = kotlinx.coroutines.test.runTest {
        val root = java.nio.file.Files.createTempDirectory("doc").toFile().resolve("doc")
        try {
            val formats = mutableListOf<DeckFormat>(); var uploaded = ""
            val api = object : DeckApi {
                override suspend fun createSlot(format: DeckFormat, size: Long): DeckSlot { formats += format; return DeckSlot("doc1", format, "https://upload.example/x", emptyMap(), null) }
                override suspend fun process(id: String) {}
                override suspend fun status(id: String): DeckStatus = DeckStatus.fromJson(id, parseObject("""{"status":"ready","slides":0,"kind":"document","doc":{"role_suggested":"reference","pages":3,"words":900,"chars":5200,"has_text":true,"can_deck":false,"credits":0}}"""))
            }
            val up = DeckUploader { _, file, _ -> uploaded = file.readText() }
            val states = mutableListOf<DeckState>()
            val j = DeckJourney(this, root, onState = { states += it }, wait = {}, nowMillis = { 0L }, io = kotlin.coroutines.EmptyCoroutineContext, check = Docs::check)
            j.attach(api, up)
            val text = "Él dijo: «hola». ".repeat(300)
            val bytes = text.toByteArray()
            j.start(DeckPick(Docs.PASTED_NAME, "text/plain", bytes.size.toLong()) { java.io.ByteArrayInputStream(bytes) }, Docs.journeyCaps(docCaps, deckCaps))
            testScheduler.advanceUntilIdle()
            assertEquals(listOf(DeckFormat.Txt), formats)
            assertEquals(text, uploaded)
            val ready = states.last() as DeckState.Ready
            assertEquals("document", ready.info.kind); assertEquals(5200, ready.info.doc!!.chars); assertEquals(0, ready.info.doc!!.credits)
            assertEquals(0, j.filesOnDisk())   // the temporary copy is gone once it is up
        } finally { root.parentFile.deleteRecursively() }
    }

    @Test fun `a presentation PDF is checked by the deck rules and a text PDF never reaches the deck question`() {
        // the deck slot keeps its own rules: docx and the old formats are "export it first" there
        assertEquals(DeckCheck.Rejected(DeckProblem.Unsupported), DeckRules.check("a.docx", null, 10, deckCaps))
        // a document PDF is checked locally as a PDF (the server reads it and decides deck, reference or ask)
        assertEquals(DeckCheck.Ok(DeckFormat.Pdf), Docs.check("a.pdf", "application/pdf", 1000, Docs.journeyCaps(docCaps, deckCaps)))
    }

    private companion object {
        const val MIN_CAPS = """{"aspects":[{"id":"16:9","label":"Landscape","ready":true}],"resolutions":[{"id":"1080p","label":"1080p"}],"lengths":{"presets":[1,2,3]}}"""
    }
}
