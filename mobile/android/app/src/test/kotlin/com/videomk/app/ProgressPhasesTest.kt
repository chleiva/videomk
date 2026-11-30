package com.videomk.app

import com.videomk.app.core.*
import com.videomk.app.core.ProgressPhases.RowState
import com.videomk.app.core.ProgressPhases.Step
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/**
 * R253 (C4): the phases the server reports (docs/ENGINE_DIGEST_MOMENTS_2026-11-30.md section 7) as the Videos card and the progress detail show them: Uploading, Watching your videos (n of m, the server's own
 * localized line), Writing, Making; the honest time left from the quote's estimate; an unknown phase tolerated.
 */
class ProgressPhasesTest {
    @Before fun setUp() { Txt.provider = JvmStringProvider() }

    private fun item(extra: String = "", status: String = "STARTED_PROCESSING") =
        VideoItem.fromJson(Json.parseToJsonElement("""{"video_id":"v1","status":"$status"$extra}""").jsonObject)

    // ---- reading the server

    @Test fun `understanding and cutting come with their counts and the server's own line, and are clamped`() {
        val u = item(""","phase":"understanding","phase_done":1,"phase_total":3,"phase_line":"Watching your videos (1 of 3)"""").serverPhase!!
        assertEquals(ServerPhase.Kind.Understanding, u.kind); assertEquals(1, u.done); assertEquals(3, u.total); assertEquals("Watching your videos (1 of 3)", u.line)
        val c = item(""","phase":"cutting","phase_done":0,"phase_total":8,"phase_line":"Cutting the best moments (0 of 8)"""", "ASSETS_CREATION").serverPhase!!
        assertEquals(ServerPhase.Kind.Cutting, c.kind); assertEquals(8, c.total)
        assertEquals("a count over the total is held at the total", 3, item(""","phase":"understanding","phase_done":9,"phase_total":3""").serverPhase!!.done)
        assertNull("no phase, no row", item("").serverPhase)
    }

    @Test fun `a phase this app does not know is tolerated - its line is kept, nothing else changes`() {
        val x = item(""","phase":"polishing","phase_done":2,"phase_total":4,"phase_line":"Polishing (2 of 4)"""")
        assertEquals(ServerPhase.Kind.Other, x.serverPhase!!.kind); assertFalse(x.preparing)
        val base = MakingSnapshot.pending("T", "Writing", 0.0)
        assertEquals("the card is left as it is", base, ProgressPhases.overlay(base, x.serverPhase))
        assertEquals(Step.Write, ProgressPhases.current(x, watching = false))
    }

    @Test fun `the old preparing phase still reads as before`() {
        assertTrue(item(""","phase":"preparing"""").preparing)
        assertEquals(ServerPhase.Kind.Preparing, item(""","phase":"preparing"""").serverPhase!!.kind)
    }

    @Test fun `what a finished video used is read, counts only`() {
        val v = item(""","used":{"photos":9,"clips":2,"total":12,"sources":2,"moments":5},"left_out":{"count":1},"left_out_line":"Your video uses 11 of your 12 photos and videos, the ones that fit its length best."""", "COMPLETE")
        assertEquals(UsedCounts(9, 2, 12, 2, 5), v.used); assertEquals(1, v.leftOutCount); assertTrue(v.leftOutLine!!.startsWith("Your video uses 11 of your 12"))
        assertNull(item(""","used":{"photos":1}""", "COMPLETE").used)
    }

    // ---- the line on the card

    @Test fun `Watching your videos is the server's line as it is, with the real share as the bar`() {
        val base = MakingSnapshot.pending("Lake day", "Getting your videos ready", 0.0)
        val s = ProgressPhases.overlay(base, ServerPhase(ServerPhase.Kind.Understanding, 1, 3, "Watching your videos (1 of 3)"))
        assertEquals("Watching your videos (1 of 3)", s.stageLine); assertEquals(1f / 3, s.progress!!, 0.001f); assertTrue(s.live)
        val none = ProgressPhases.overlay(base, ServerPhase(ServerPhase.Kind.Understanding, null, null, "Watching your videos"))
        assertNull("no total, no invented bar", none.progress)
    }

    @Test fun `Cutting the best moments sits next to the making status, it does not replace it`() {
        val base = MakingSnapshot.pending("Lake day", "Making the pictures", 0.5)
        val s = ProgressPhases.overlay(base, ServerPhase(ServerPhase.Kind.Cutting, 0, 8, "Cutting the best moments (0 of 8)"))
        assertEquals("Making the pictures", s.stageLine); assertEquals("Cutting the best moments (0 of 8)", s.subLine)
    }

    // ---- the steps of the detail

    private fun running(stage: VideoStatus.Stage, extra: String = "") = item(extra).copy(status = VideoStatus.Running(stage))
    private fun rows(v: VideoItem, watching: Boolean) = ProgressPhases.rows(v, watching).map { it.step to it.state }

    @Test fun `a photo-only video has no Watching step`() {
        assertEquals(listOf(Step.Upload to RowState.Done, Step.Write to RowState.Now, Step.Make to RowState.Next), rows(running(VideoStatus.Stage.Writing), false))
        assertEquals(listOf(Step.Upload to RowState.Done, Step.Write to RowState.Done, Step.Make to RowState.Now), rows(running(VideoStatus.Stage.VoiceAndVisuals), false))
    }

    @Test fun `a video made with videos lists Watching, and it is the current step while the server watches`() {
        val v = running(VideoStatus.Stage.Starting, ""","phase":"understanding","phase_done":6,"phase_total":22,"phase_line":"Watching your videos (6 of 22)"""")
        val r = ProgressPhases.rows(v, watching = false)   // seen in that step: listed even if nobody knew
        assertEquals(listOf(Step.Upload, Step.Watch, Step.Write, Step.Make), r.map { it.step })
        assertEquals(RowState.Now, r[1].state); assertEquals("Watching your videos (6 of 22)", r[1].line); assertEquals(RowState.Next, r[2].state)
        // later the phase is gone: the step is done and Writing is now (the app remembers it watched)
        val later = rows(running(VideoStatus.Stage.Writing), true)
        assertEquals(listOf(Step.Upload to RowState.Done, Step.Watch to RowState.Done, Step.Write to RowState.Now, Step.Make to RowState.Next), later)
    }

    @Test fun `cutting is part of Making, with the server's line under it`() {
        val v = running(VideoStatus.Stage.VoiceAndVisuals, ""","phase":"cutting","phase_done":0,"phase_total":8,"phase_line":"Cutting the best moments (0 of 8)"""")
        val make = ProgressPhases.rows(v, true).last()
        assertEquals(Step.Make, make.step); assertEquals(RowState.Now, make.state); assertEquals("Cutting the best moments (0 of 8)", make.line)
    }

    @Test fun `the spoken row says the step and its state, and the server's line`() {
        val r = ProgressPhases.rows(running(VideoStatus.Stage.Starting, ""","phase":"understanding","phase_done":1,"phase_total":3,"phase_line":"Watching your videos (1 of 3)""""), true)
        assertEquals("Uploaded, done", ProgressPhases.spoken(r[0])); assertEquals("Watching your videos, now. Watching your videos (1 of 3)", ProgressPhases.spoken(r[1])); assertEquals("Writing your story, next", ProgressPhases.spoken(r[2]))
    }

    // ---- the time left: only from the server's estimate

    @Test fun `the time left comes from the quote's estimate, rounded like the Create line, and is never invented`() {
        val eta = 600.0 to 1_000_000L
        fun at(sec: Long) = EtaLine.left(eta, 1_000_000L + sec * 1000)?.let { EtaLine.text(it) }
        assertEquals("About 10 min left", at(0)); assertEquals("About 5 min left", at(300)); assertEquals("About 3 min left", at(420))
        assertEquals("under 3 minutes: whole minutes", "About 2 min left", at(480)); assertEquals("About 1 min left", at(540))
        assertEquals("Taking longer than usual. We're still working on it.", at(601))
        assertNull("no estimate, no line", EtaLine.left(null, 5))
        assertEquals("About 25 min left", EtaLine.left(1450.0 to 0L, 0)?.let { EtaLine.text(it) }); assertEquals("About 1 h 15 min left", EtaLine.left(4200.0 to 0L, 0)?.let { EtaLine.text(it) })
    }

    @Test fun `the words are Spanish too`() {
        Txt.provider = JvmStringProvider("es")
        try {
            assertEquals("Faltan unos 10 min", EtaLine.text(EtaLine.left(600.0 to 0L, 0)!!)); assertEquals("Está tardando más de lo normal. Seguimos trabajando.", EtaLine.text(EtaLine.Left.Overrun))
            assertEquals("Viendo tus videos", ProgressPhases.title(Step.Watch)); assertEquals("Subido", ProgressPhases.title(Step.Upload))
        } finally { Txt.provider = JvmStringProvider() }
    }

    @Test fun `the estimate store keeps the last thirty videos`() {
        val s = MemoryEtaStore(); (1..35).forEach { s.put("v$it", it * 10.0, it.toLong()) }
        assertEquals(30, s.all().size); assertFalse("v1" in s.all()); assertEquals(350.0, s.all()["v35"]!!.first, 0.0)
    }
}
