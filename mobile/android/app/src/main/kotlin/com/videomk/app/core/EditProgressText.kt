package com.videomk.app.core

import com.videomk.app.R

/**
 * R276: the words of the screen that shows a running edit (pure: every rule runs in JVM tests). One phrase per phase, a count when the server has one, a time left when it has one, and a body that says
 * plainly that the screen can be closed. The body promises "only the parts you changed" ONLY when the server says so (`changed_only`); for a preview it talks about the draft; with nothing known it says nothing about scope.
 */
object EditProgressText {
    fun phase(p: EditProgress?): String = Txt.s(when (p?.phase) {
        EditProgress.Phase.Narration -> R.string.editor_phase_narration
        EditProgress.Phase.Rendering -> R.string.editor_phase_rendering
        EditProgress.Phase.Finishing -> R.string.editor_phase_finishing
        else -> R.string.editor_phase_preparing
    })

    /** "12 of 25 parts" while the pictures render and the server knows how many; null otherwise (nothing to count, or finishing). */
    fun count(p: EditProgress?): String? =
        if (p != null && p.phase == EditProgress.Phase.Rendering && p.total != null && p.total > 0 && p.done != null) Txt.s(R.string.editor_progress_parts, p.done.coerceIn(0, p.total), p.total) else null

    /** "About 3 min left." (rounded up), "Less than a minute left.", the calm "Taking longer than usual" when the run is past its own estimate; null when the server has no estimate. */
    fun timeLeft(p: EditProgress?): String? {
        p ?: return null
        if (p.late) return Txt.s(R.string.eta_stalled)
        val s = p.etaSeconds ?: return null
        return if (s < 60) Txt.s(R.string.lib_left_less_than_minute) else Txt.s(R.string.lib_left_about_minutes, Math.ceil(s / 60.0).toInt())
    }

    fun body(mode: RenderMode, p: EditProgress?): String = Txt.s(when {
        mode == RenderMode.Preview -> R.string.editor_rendering_body_preview
        p?.changedOnly == true -> R.string.editor_rendering_body_changed
        p?.changedOnly == false -> R.string.editor_rendering_body_whole
        else -> R.string.editor_rendering_body_unknown
    })
}
