package com.videomk.app.core

import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/**
 * The pure rules of the long-video summary screens (R228 slice A), shared word for word with iOS and web through the golden fixtures in docs/fixtures/lv_client/:
 * length and ETA formatting, the plan limit shown, the step of a stage, the percent rule, the brief counter, the trim arithmetic and the clock of a daily limit.
 * Nothing here reads Android or a string resource, so the same function can be ported and pinned by one cases file.
 */
object LvRules {
    /** The shortest video the server takes (`capabilities.long_video.min_source_seconds`, 1 s): every video from My media or the phone of 1 s and more can be used (owner, 30 Nov: even 4 and 17 second videos must be choosable). */
    const val MIN_SOURCE_SECONDS = 1
    const val BRIEF_MAX = 600
    /** From this many characters one quiet line says the first 300 matter most (the timeline pass reads only those). */
    const val BRIEF_QUIET_FROM = 300
    const val TRIM_MIN_SECONDS = 5.0
    /** A Trim button is offered only for a video this long or longer (owner, 30 Nov: a 6 s or 31 s clip needs no Trim; `capabilities.long_video.trim_min_source_seconds` can change it). */
    const val TRIM_MIN_SOURCE_SECONDS = 15.0
    const val TRIM_STEP_SECONDS = 10.0
    const val TRIM_HOLD_STEP_SECONDS = 60.0
    const val DEBOUNCE_MS = 400L
    /** The summary length the server picks when `target_seconds` is absent: 10 % of the video, at least 30 s, at most 5 min (never more than the video). */
    const val AUTO_MIN_SECONDS = 30.0
    const val AUTO_MAX_SECONDS = 300.0

    // ---- numbers

    private fun roundHalfUp(x: Double): Int = Math.floor(x + 0.5).toInt()

    /** The limit with the server's tolerance: the limit plus the larger of 90 seconds and 3 % (Free 6.5, Pro 31.5, Max 123.6 minutes). */
    fun allowedMinutes(limit: Double): Double = limit + maxOf(1.5, limit * 0.03)

    /**
     * A length for a chip or a note: under a minute "N s"; under an hour "N min"; from an hour "H h M min" ("2 h 0 min", "1 h 12 min"). Whole minutes, rounded half up.
     * The units are the same in English and Spanish, so this is not a resource.
     */
    fun length(seconds: Double): String {
        if (seconds < 59.5) return "${maxOf(0, roundHalfUp(seconds))} s"
        return minutesLabel(roundHalfUp(seconds / 60.0))
    }

    fun lengthMinutes(minutes: Double): String = length(minutes * 60.0)

    private fun minutesLabel(totalMinutes: Int): String = if (totalMinutes < 60) "$totalMinutes min" else "${totalMinutes / 60} h ${totalMinutes % 60} min"

    /** The plan limit as shown: the allowed minutes rounded DOWN to whole minutes (Pro 31.5 is "31 min", Max 123.6 is "2 h 3 min", Free 6.5 is "6 min"). */
    fun planLimit(allowedMinutes: Double): String = minutesLabel(Math.floor(allowedMinutes + 1e-9).toInt())

    /**
     * The time range of a summary in whole minutes: a = max(1, round(p50/60)), b = max(a, round(p90/60)), half up (6.5 is 7). 260 s and 390 s give 4 to 7; a == b is one number.
     * Null while the server gave no estimate.
     */
    fun etaMinutes(p50: Int?, p90: Int?): Pair<Int, Int>? {
        p50 ?: return null
        val a = maxOf(1, roundHalfUp(p50 / 60.0))
        val b = maxOf(a, roundHalfUp((p90 ?: p50) / 60.0))
        return a to b
    }

    /** What is left in a running job, never under "About 1 min left": minutes, or null for no number (`eta_seconds` null with `eta_overrun`: say "taking longer than usual"). */
    fun etaLeftMinutes(etaSeconds: Int?): Int? = etaSeconds?.let { maxOf(1, roundHalfUp(it / 60.0)) }

    /** The summary Auto makes of a [sourceSeconds] long video: 10 %, at least 30 s, at most 5 min, never more than the video. */
    fun autoSummarySeconds(sourceSeconds: Double): Double = minOf(sourceSeconds, (sourceSeconds * 0.10).coerceIn(AUTO_MIN_SECONDS, AUTO_MAX_SECONDS))

    /** A file name as the list shows it: one line, no control characters, at most 120 characters. */
    fun cleanName(raw: String): String = raw.filter { !it.isISOControl() || it == ' ' }.split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ").take(120)

    // ---- the brief

    class Clamp(val text: String, val truncated: Boolean)

    /** The brief is never edited, only stopped at 600 characters (no half of an emoji at the cut). [truncated] tells the counter to turn to the warning colour once. */
    fun clampBrief(text: String): Clamp {
        if (text.length <= BRIEF_MAX) return Clamp(text, false)
        var end = BRIEF_MAX
        if (Character.isHighSurrogate(text[end - 1])) end -= 1
        return Clamp(text.substring(0, end), true)
    }

    fun briefAtLimit(n: Int): Boolean = n >= BRIEF_MAX
    fun briefQuietLine(n: Int): Boolean = n >= BRIEF_QUIET_FROM

    // ---- stages and percent

    enum class Step { Upload, Check, Listen, Find, Cut, Finish }

    /** The API stage to the step the person reads. `queued` and `failed` have none ("Waiting to start" and the failure state). */
    fun stepOf(stage: String?): Step? = when (stage) {
        "probe" -> Step.Check
        "chunks", "merge" -> Step.Listen
        "timeline", "reduce", "select" -> Step.Find
        "render" -> Step.Cut
        "result", "done" -> Step.Finish
        else -> null
    }

    /** A step and its percent as the screen shows them: a step never goes backwards, the percent never goes down, and 0 is not shown (probe is 5). */
    data class Shown(val step: Step?, val pct: Int?)

    class Meter {
        private var step: Step? = null
        private var pct = 0
        fun push(stage: String?, apiPct: Int): Shown {
            stepOf(stage)?.let { if (step == null || it.ordinal > step!!.ordinal) step = it }
            if (apiPct > pct) pct = apiPct
            return Shown(step, pct.takeIf { it > 0 })
        }
    }

    /** The one percent of a job with several videos: the average of the videos still counted, rounded down. */
    fun overallPct(progress: List<LvProgress>): Int? = progress.takeIf { it.isNotEmpty() }?.let { p -> (p.sumOf { it.pct } / p.size).takeIf { it > 0 } }

    // ---- statuses

    enum class Chip { WaitingWifi, Queued, Uploading, Running, Ready, ReadyPartly, Failed, Cancelled, Expired, NeedsYou }

    fun chipOf(job: LvJob): Chip = when {
        job.status == "done" -> if (job.result?.expired == true) Chip.Expired else if (job.degraded) Chip.ReadyPartly else Chip.Ready
        job.status == "degraded" -> if (job.result?.expired == true) Chip.Expired else Chip.ReadyPartly
        job.status == "failed" -> Chip.Failed
        job.status == "cancelled" -> Chip.Cancelled
        job.status == "queued" -> Chip.Queued
        else -> Chip.Running
    }

    // ---- the clock of a daily limit

    /** "01:00": the local time [secondsFromNow] after [now] (`resets_in_seconds`), 24-hour. */
    fun clockAfter(now: Instant, secondsFromNow: Int, zone: ZoneId): String = DateTimeFormatter.ofPattern("HH:mm").format(now.plusSeconds(secondsFromNow.toLong()).atZone(zone))

    // ---- trim

    /** "20:00", "1:20:00", "0:05": the time as the fields show it. */
    fun clock(seconds: Double): String {
        val s = maxOf(0, roundHalfUp(seconds))
        val h = s / 3600; val m = (s % 3600) / 60; val sec = s % 60
        return if (h > 0) "%d:%02d:%02d".format(h, m, sec) else "%d:%02d".format(m, sec)
    }

    /** A position in the video as a player shows it: the whole seconds already passed ("24:12" at 1452.9 s), never rounded up to a moment that has not come. */
    fun clockAt(seconds: Double): String = clock(Math.floor(maxOf(0.0, seconds)))

    /** What a person types in a time field: "90" (seconds), "1:30", "1:20:00". Null when it is not a time. */
    fun parseClock(text: String): Double? {
        val parts = text.trim().split(':')
        if (parts.size !in 1..3 || parts.any { it.isEmpty() || !it.all { c -> c.isDigit() } }) return null
        val n = parts.map { it.toLongOrNull() ?: return null }
        if (n.size >= 2 && n.drop(1).any { it > 59 }) return null
        return n.fold(0L) { acc, v -> acc * 60 + v }.toDouble()
    }

    /** A trim that covers the whole video is no trim (nothing is sent for it). */
    fun effectiveTrim(trim: LvTrim?, durationS: Double): LvTrim? = trim?.takeIf { it.startS > 0.5 || it.endS < durationS - 0.5 }

    /** [from] moved by [delta] seconds, kept inside the video and at least 5 s before the end. */
    fun moveStart(t: LvTrim, durationS: Double, delta: Double): LvTrim = setStart(t, durationS, t.startS + delta)
    fun moveEnd(t: LvTrim, durationS: Double, delta: Double): LvTrim = setEnd(t, durationS, t.endS + delta)

    fun setStart(t: LvTrim, durationS: Double, value: Double): LvTrim {
        val hi = maxOf(0.0, minOf(durationS, t.endS) - TRIM_MIN_SECONDS)
        return t.copy(startS = value.coerceIn(0.0, hi))
    }

    fun setEnd(t: LvTrim, durationS: Double, value: Double): LvTrim {
        val lo = minOf(durationS, t.startS + TRIM_MIN_SECONDS)
        return t.copy(endS = value.coerceIn(lo, durationS))
    }

    /** True when a range can be sent: inside the video and at least 5 s. */
    fun validTrim(t: LvTrim, durationS: Double): Boolean = t.startS >= 0 && t.endS <= durationS + 0.5 && t.seconds >= TRIM_MIN_SECONDS - 1e-6
}

/** The sentences built from the pure rules and the string resources (en and es). */
object LvText {
    fun credits(n: Int): String = Txt.n(com.videomk.app.R.plurals.lv_credits, n)

    /** "4 to 7 min" / "5 min"; null without an estimate. */
    fun eta(p50: Int?, p90: Int?): String? = LvRules.etaMinutes(p50, p90)?.let { (a, b) -> if (a == b) Txt.s(com.videomk.app.R.string.lv_eta_single, a) else Txt.s(com.videomk.app.R.string.lv_eta_range, a, b) }

    /** "about 5 min summary" is `lv_live_main`'s own; this is the plain "30 minutes" / "2 hours" of a sentence (`lv_empty_body`). */
    fun plainLength(minutes: Double): String {
        val m = Math.floor(minutes + 1e-9).toInt()
        return if (m >= 120 && m % 60 == 0) Txt.n(com.videomk.app.R.plurals.lv_plain_hours, m / 60) else Txt.n(com.videomk.app.R.plurals.lv_plain_minutes, m)
    }
}
