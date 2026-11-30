package com.videomk.app

import com.videomk.app.core.*
import com.videomk.app.core.FailedCardPresentation.Primary
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.*
import org.junit.Test
import java.io.File

/**
 * R257 (docs/NO_HARD_STOPS_2026-11-30.md), the client side. Owner: "instead of a hard stop we can add a retry by incremental backoff, or at least let the user access the draft and resubmit", and
 * "it is duplicating stuff" (two videos from ONE tap of "Edit and send again").
 *
 *  A. a failed card ALWAYS has a way forward: every verdict of the server maps to a button, none to an empty card
 *  B. the server's draft of a request (words, options, My media items, clips, what is gone) is read and laid over Create
 *  C. Create never sends while "Edit and send again" is still bringing the request back; an answer that comes late lands nowhere
 *  D. ONE Create per intent: the same request keeps its id across a lost answer or a moved price
 *  E. an automatic retry on the server is a quiet line on a card that is still being made
 */
class NoHardStopsTest {
    private fun item(json: String) = VideoItem.fromJson(Json.parseToJsonElement(json).jsonObject)
    private fun card(json: String, recovery: Boolean = true, refused: Boolean = false) = FailedCardPresentation.make(item(json), recovery, false, null, null, 1_790_000_000_000L, retryRefused = refused)
    private fun failed(extra: String) = """{"video_id":"v1","status":"FAILED","title_or_preview":"Our week in Wengen","charged":false,"failed_stage":"planning"$extra}"""

    // ---------------------------------------------------------------------------------------------------- A. every verdict has a button
    @Test fun `every verdict of the server maps to a button and none to an empty card`() {
        val table = listOf(
            // the server's answer (R257 verdict table, docs/NO_HARD_STOPS_2026-11-30.md)                                     -> the button
            ""","retry_kind":"continue","can_retry":true,"resumable":true""" to Primary.Resume,                                   // a temporary failure; or a continue after the cool-down
            ""","retry_kind":"try_again","can_retry":true""" to Primary.StartAgain,                                                // a temporary failure with nothing to continue from
            ""","retry_kind":"edit","can_retry":false,"user_message":"This one keeps stopping at the same step."""" to Primary.Edit,   // same error after a resume, repeated failure, resumes or retries used up, the cost cap
            ""","retry_kind":"none","can_retry":false""" to Primary.Edit,                                                          // nothing to run again: the request itself can still be opened
            ""","can_retry":false""" to Primary.Edit,                                                                              // an older server that only says it cannot
            ""","retry_kind":"surprise"""" to Primary.Edit,                                                                        // a word this app does not know
        )
        for ((json, want) in table) {
            val p = card(failed(json))
            assertEquals(json, want, p.primary)
            assertNotNull(json, p.primaryLabel)
            assertNotEquals(json, Primary.None, p.primary)
        }
    }

    @Test fun `a refused retry or continue leaves Edit and send again, the way the owner's Wengen video had none`() {
        for (kind in listOf("try_again", "continue", "edit", "none")) assertEquals(kind, Primary.Edit, card(failed(""","retry_kind":"$kind","can_retry":true"""), refused = true).primary)
    }

    @Test fun `the Edit button says what it does in English and in Spanish`() {
        val p = card(failed(""","retry_kind":"edit","can_retry":false"""))
        assertEquals("Edit and send again", Txt.s(p.primaryLabel!!)); assertEquals("Opens Create with your words", Txt.s(p.primarySub!!))
        Txt.provider = JvmStringProvider("es")
        try { assertEquals("Editar y enviar de nuevo", Txt.s(p.primaryLabel!!)); assertEquals("Abre Crear con tus palabras", Txt.s(p.primarySub!!)) } finally { Txt.provider = JvmStringProvider() }
    }

    @Test fun `the server's own sentence stands in for the generic line and says the request is still there`() {
        val p = card(failed(""","retry_kind":"edit","can_retry":false,"user_message":"This one keeps stopping at the same step, and that is on our side. You can open it in Create and send it again: your words, photos and videos are still here.""""))
        assertTrue(p.whatStopped.contains("still here")); assertEquals(Primary.Edit, p.primary)
        assertEquals("You weren't charged.", p.chargedLine)   // the not-charged line comes from the card's own `charged` field, said only when true
    }

    @Test fun `the card reads the cool-down field without needing it`() {
        val v = item(failed(""","retry_kind":"edit","can_retry":false,"continue_in_s":840"""))
        assertEquals(RetryKind.Edit, v.retryKind)   // an unknown additive field is ignored by an app that does not use it
    }

    // ---------------------------------------------------------------------------------------------------- B. the draft
    private val draftJson = """{"video_id":"v1","status":"FAILED","prompt":"Our week in Wengen","options":{"target_minutes":5.0,"aspect":"9:16","resolution":"2160p","style":"cartoon","own_media_only":true,"captions":false},
        "library_items":[{"id":"aaaaaaaaaaaaaaa1","kind":"photo","w":4000,"h":3000,"bytes":100,"thumb_url":"https://t/1","added":"2026-11-01T00:00:00Z"},
                         {"id":"bbbbbbbbbbbbbbb2","kind":"video","w":1280,"h":720,"bytes":9,"duration":5.0,"has_audio":true,"thumb_url":"https://t/2","transient":true,"added":"2026-11-02T00:00:00Z"},
                         {"nonsense":true}],
        "library_picks":{"bbbbbbbbbbbbbbb2":{"start":1.5,"sound":true},"zzzz":{"start":9}},
        "clips":["c1","c2"],"phone_photos":2,"gone":3,"total":9,"complete":false}"""

    @Test fun `the draft is read whole`() {
        val d = VideoDraft.fromJson(Json.parseToJsonElement(draftJson).jsonObject)!!
        assertEquals("Our week in Wengen", d.prompt)
        assertEquals(listOf("aaaaaaaaaaaaaaa1", "bbbbbbbbbbbbbbb2"), d.library.map { it.id })   // an entry that is not an item is skipped, never a crash
        assertTrue(d.library[1].isVideo && d.library[1].transient)
        assertEquals(mapOf("bbbbbbbbbbbbbbb2" to LibraryChoice(1.5, true)), d.picks)           // a pick for an item that is not in the list is dropped
        assertEquals(listOf("c1", "c2"), d.clipIds); assertEquals(2, d.phonePhotos); assertEquals(3, d.gone)
        val o = d.applyTo(CreateOptions(minutes = 1.0, aspect = "16:9", resolution = "1080p"))
        assertEquals(5.0, o.minutes, 0.0); assertEquals("9:16", o.aspect); assertEquals("2160p", o.resolution); assertEquals("cartoon", o.style); assertEquals(true, o.ownMediaOnly); assertFalse(o.captions)
        val snap = d.toSnapshot()
        assertEquals(2, snap.library.size); assertEquals(listOf("c1", "c2"), snap.clips.map { it.serverId }); assertEquals(LibraryChoice(1.5, true), snap.libraryChoices["bbbbbbbbbbbbbbb2"])
    }

    @Test fun `what the draft does not say stays as the person had it`() {
        val d = VideoDraft.fromJson(Json.parseToJsonElement("""{"prompt":"","options":{},"library_items":[],"clips":[]}""").jsonObject)!!
        val base = CreateOptions(minutes = 2.0, aspect = "9:16", style = "real")
        assertEquals(base, d.applyTo(base)); assertTrue(d.isEmpty); assertNull(d.notice())
    }

    @Test fun `an older server's answer is not a draft`() {
        assertNull(VideoDraft.fromJson(null)); assertNull(VideoDraft.fromJson(Json.parseToJsonElement("""{"message":"Missing Authentication Token"}""").jsonObject))
    }

    @Test fun `what could not come back is said in one calm line, with numbers, in both languages`() {
        val d = VideoDraft.fromJson(Json.parseToJsonElement(draftJson).jsonObject)!!
        assertEquals("3 of your files are no longer available and were left out. 2 photos from your phone were not kept. Add them again if you want them.", d.notice())
        assertEquals("1 of your files is no longer available and was left out.", DraftNotice.text(1, 0))
        assertEquals("1 photo from your phone was not kept. Add it again if you want it.", DraftNotice.text(0, 1))
        assertNull(DraftNotice.text(0, 0))
        Txt.provider = JvmStringProvider("es")
        try {
            assertEquals("3 de tus archivos ya no están disponibles y se dejaron fuera. 2 fotos de tu teléfono no se guardaron. Vuelve a agregarlas si las quieres.", d.notice())
            assertEquals("1 de tus archivos ya no está disponible y se dejó fuera.", DraftNotice.text(1, 0))
        } finally { Txt.provider = JvmStringProvider() }
    }

    @Test fun `the list of My media items is checked a few at a time and keeps its order, 84 photos`() = kotlinx.coroutines.runBlocking {
        val items = (1..84).map { MediaPhoto("p$it", null, "2026-11-01", null, 1, 1, 1, null) }
        var active = 0; var peak = 0
        val r = AttachRestore.library(items) { id ->
            active++; peak = maxOf(peak, active); kotlinx.coroutines.delay(5); active--
            if (id == "p7") Check.Gone else if (id == "p9") Check.Unknown else Check.Found(items.first { it.id == id })
        }
        assertEquals(83, r.items.size); assertEquals(1, r.gone); assertEquals(items.map { it.id } - "p7", r.items.map { it.id })
        assertTrue("asked together, never one at a time", peak > 1); assertTrue(peak <= AttachRestore.PARALLEL)
    }

    @Test fun `the card hands the video's id to Create so it asks the server for the whole request`() {
        val s = RestoreSnapshot(videoId = "v1")
        assertTrue(s.isEmpty && s.videoId == "v1")   // nothing remembered in memory, yet there IS something to bring back
    }

    // ---------------------------------------------------------------------------------------------------- C. Create never sends early
    @Test fun `while the request is being brought back Create waits and says so`() {
        val g = RestoreGate()
        assertFalse(g.busy)
        val t = g.begin(); assertTrue(g.busy)
        val s = ComposerLogic.status("Our week in Wengen", CreateOptions(), 50, 0, false, false, createScreen = true, restoring = g.busy)
        assertFalse("a words-only request must not go out", s.sendReady); assertEquals("Bringing back your photos and videos…", s.text)
        g.end(t); assertFalse(g.busy)
        assertTrue(g.current(t))
        assertTrue(ComposerLogic.status("Our week in Wengen", CreateOptions(), 50, 0, false, false, createScreen = true, restoring = g.busy).sendReady)
    }

    @Test fun `the wait is said in Spanish`() {
        Txt.provider = JvmStringProvider("es")
        try { assertEquals("Recuperando tus fotos y videos…", ComposerLogic.status("Nuestra semana en Wengen", CreateOptions(), 50, 0, false, false, createScreen = true, restoring = true).text) } finally { Txt.provider = JvmStringProvider() }
    }

    @Test fun `two restores in flight keep Create waiting until both end`() {
        val g = RestoreGate()
        val a = g.begin(); val b = g.begin(); g.end(a); assertTrue(g.busy); g.end(b); assertFalse(g.busy); g.end(b); assertFalse(g.busy)   // an extra end never goes below zero
    }

    @Test fun `an answer that comes after the draft was sent lands nowhere and never releases the new draft's wait`() {
        val g = RestoreGate()
        val old = g.begin()
        g.reset()   // the draft was sent or emptied
        assertFalse(g.current(old)); assertFalse(g.busy)
        val fresh = g.begin(); assertTrue(g.current(fresh)); assertTrue(g.busy)
        g.end(old)   // the old restore's own `finally`, after the reset: the new draft is still being brought back
        assertTrue(g.busy)
        g.end(fresh); assertFalse(g.busy)
    }

    @Test fun `Create's code refuses to send while restoring, and the screen shows the wait`() {
        val vm = File("src/main/kotlin/com/videomk/app/ui/ComposerViewModel.kt").readText()
        val create = vm.substringAfter("fun create(intake: IntakeApi?")
        assertTrue("create() returns while restoring", create.substringBefore("dictation.stop()").contains("if (restoring) return"))
        assertTrue(vm.contains("val canSend: Boolean get() = !restoring"))
        assertTrue("the draft is cleared on send", vm.substringAfter("fun clearAfterSend()").substringBefore("epoch++").isBlank() || vm.substringAfter("fun clearAfterSend()").take(200).contains("restoreGate.reset()") || vm.substringAfter("fun clearAfterSend()").take(400).contains("restoreGate.reset()"))
        val screen = File("src/main/kotlin/com/videomk/app/ui/CreateScreen.kt").readText()
        assertTrue(screen.contains("restoring = composer.restoring"))
        for (call in listOf("ui/LibraryScreen.kt", "ui/Root.kt")) assertTrue(call, File("src/main/kotlin/com/videomk/app/$call").readText().contains("restoreAttachments(") && File("src/main/kotlin/com/videomk/app/$call").readText().contains("app::draftFor"))
    }

    // ---------------------------------------------------------------------------------------------------- D. one Create per intent
    @Test fun `the same request keeps its id after a lost answer, a moved price or a lost connection, a different one gets its own`() {
        val i = CreateIntent()
        assertNull(i.reuse("fp1"))
        i.keep("fp1", "req-1")
        assertEquals("req-1", i.reuse("fp1")); assertEquals("req-1", i.idFor("fp1") { "new" })
        assertNull(i.reuse("fp2")); assertEquals("new", i.idFor("fp2") { "new" })   // other words, options or attachments: another request
        i.clear(); assertNull(i.reuse("fp1"))                                       // accepted: the intent is over
    }

    @Test fun `words only and the full request are two requests, and the full one cannot be mistaken for the first`() {
        val i = CreateIntent()
        i.keep("words-only", "req-1")
        assertNull("a request that gained its photos is not the words-only one", i.reuse("words+media"))
    }

    // ---------------------------------------------------------------------------------------------------- E. a retry the server does by itself
    @Test fun `an automatic retry is a quiet line on a card that is still being made`() {
        val v = item("""{"video_id":"v1","status":"ASSETS_CREATION","phase":"retrying","phase_line":"Taking a little longer. We are trying again.","retry_in_s":30}""")
        val ph = v.serverPhase!!
        assertEquals(ServerPhase.Kind.Retrying, ph.kind); assertEquals("Taking a little longer. We are trying again.", ph.line)
        val base = MakingSnapshot.pending("Our week in Wengen", "Working on it", 0.4)
        val out = ProgressPhases.overlay(base, ph)
        assertEquals("Taking a little longer. We are trying again.", out.subLine); assertEquals(base.stageLine, out.stageLine)   // under the status, never instead of it
        assertTrue(v.status.isRunning)   // it never turns into a failed card
        // an app that does not know the phase still shows the server's line (the older build): Other keeps its line
        assertEquals(ServerPhase.Kind.Other, ServerPhase.fromJson(Json.parseToJsonElement("""{"phase":"something_new","phase_line":"x"}""").jsonObject)!!.kind)
    }

    @Test fun `without the server's line the quiet line is the app's own, in both languages`() {
        val ph = ServerPhase(ServerPhase.Kind.Retrying, null, null, null)
        assertEquals("Taking a little longer. We are trying again.", ProgressPhases.overlay(MakingSnapshot.pending("t", "l", 0.1), ph).subLine)
        Txt.provider = JvmStringProvider("es")
        try { assertEquals("Está tardando un poco más. Lo estamos intentando de nuevo.", ProgressPhases.overlay(MakingSnapshot.pending("t", "l", 0.1), ph).subLine) } finally { Txt.provider = JvmStringProvider() }
    }
}
