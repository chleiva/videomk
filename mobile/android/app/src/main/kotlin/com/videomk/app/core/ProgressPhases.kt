package com.videomk.app.core

import com.videomk.app.R

/*
 * R253 (C4, docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md 3.13, mockup 09): the steps of a video being made, from what the server says: Uploaded, Watching your videos (only for a video that has one),
 * Writing your story, Making your video. Pure: the detail screen draws these rows, the tests read them. The words of a phase the server wrote (`phase_line`) are shown as they come.
 */
object ProgressPhases {
    enum class Step { Upload, Watch, Write, Make }
    enum class RowState { Done, Now, Next }
    data class Row(val step: Step, val state: RowState, /** The server's own line for the step (or null). */ val line: String? = null)

    /** The step a running video is in: the server's `phase` first, then its stage. A phase this app does not know changes nothing. */
    fun current(video: VideoItem, watching: Boolean): Step {
        val kind = video.serverPhase?.kind
        if (kind == ServerPhase.Kind.Understanding || kind == ServerPhase.Kind.Preparing) return Step.Watch
        if (kind == ServerPhase.Kind.Cutting) return Step.Make
        return when ((video.status as? VideoStatus.Running)?.stage) {
            VideoStatus.Stage.Writing -> Step.Write
            VideoStatus.Stage.VoiceAndVisuals, VideoStatus.Stage.Rendering -> Step.Make
            VideoStatus.Stage.Starting, null -> if (video.preparing || (watching && video.making == null)) Step.Watch else Step.Write
        }
    }

    /** The rows, in order. "Watching your videos" is listed only for a video made with videos (or one seen in that step); photo-only videos never show it. */
    fun rows(video: VideoItem, watching: Boolean): List<Row> {
        val seen = watching || video.serverPhase?.kind.let { it == ServerPhase.Kind.Understanding || it == ServerPhase.Kind.Preparing }
        val steps = listOfNotNull(Step.Upload, Step.Watch.takeIf { seen }, Step.Write, Step.Make)
        val now = current(video, seen)
        val at = steps.indexOf(now).let { if (it < 0) 1 else it }
        val phase = video.serverPhase
        return steps.mapIndexed { i, st ->
            val state = if (st == Step.Upload) RowState.Done else if (i < at) RowState.Done else if (i == at) RowState.Now else RowState.Next
            val line = when {
                st == Step.Watch && state == RowState.Now && phase?.kind == ServerPhase.Kind.Understanding -> phase.line
                st == Step.Make && state == RowState.Now && phase?.kind == ServerPhase.Kind.Cutting -> phase.line
                else -> null
            }
            Row(st, state, line)
        }
    }

    /**
     * The server's own words for the phase laid over the card's snapshot, as they are (never reworded: the server localizes them): "Watching your videos (1 of 3)" is the status line with its real share as the bar;
     * "Cutting the best moments (0 of 8)" is one quiet line under the making status. A phase this app does not know changes nothing.
     */
    fun overlay(base: MakingSnapshot, phase: ServerPhase?): MakingSnapshot = when {
        phase?.kind == ServerPhase.Kind.Understanding && phase.line != null -> base.copy(stageLine = phase.line, progress = phase.total?.let { (phase.done ?: 0).toFloat() / it }, live = true)
        phase?.kind == ServerPhase.Kind.Cutting && phase.line != null -> base.copy(subLine = phase.line)
        phase?.kind == ServerPhase.Kind.Retrying -> base.copy(subLine = phase.line ?: Txt.s(R.string.failed_retrying_line))   // R257: a quiet line under the status; the card stays a card that is being made, never a failure
        else -> base
    }

    fun title(step: Step): String = Txt.s(when (step) {
        Step.Upload -> R.string.cx_phase_uploaded; Step.Watch -> R.string.cx_phase_watch; Step.Write -> R.string.cx_phase_write; Step.Make -> R.string.cx_phase_make
    })

    /** What TalkBack says for a row: "Writing your story, now". */
    fun spoken(row: Row): String {
        val t = title(row.step)
        val s = Txt.s(when (row.state) { RowState.Done -> R.string.cx_phase_step_done; RowState.Now -> R.string.cx_phase_step_now; RowState.Next -> R.string.cx_phase_step_next }, t)
        return if (row.line != null) "$s. ${row.line}" else s
    }
}
