package com.videomk.app.core

import com.videomk.app.R
import kotlinx.serialization.json.JsonObject
import java.time.Instant
import java.time.ZoneId

/**
 * Long-video summaries, slice C of R228: what the Videos tab, the progress screen, the result and the list show, as PURE data built from the saved requests, the polled jobs and the list
 * answer (docs/LONG_VIDEO_APP_SCREENS_2026-11-29.md section 3.6 to 3.9). No Android views here: the screens only draw these models and the sentences of [LvCopy].
 */

// ---- the moments of a summary (docs/lv_2h_run_2026-11-29/result_v1.json)

/** One moment: [n] is 1-based; [srcStartS] is the time in the video the person gave (source time, also when it was trimmed); [outStartS] is where it starts in the summary. */
data class LvMoment(val n: Int, val reason: String, val srcStartS: Double, val durS: Double, val outStartS: Double)

/** The facts of a result JSON (`vmk.longvideo.result.v1`) the screen uses. [srcSeconds] is the length of what was summarized (the trimmed part when there was a trim). */
data class LvResultDoc(val moments: List<LvMoment>, val totalS: Double?, val srcSeconds: Double?)

object LvMoments {
    /**
     * `selection.segments` (start_s, end_s, importance, reason) joined with `cut_list` (`src_start`, `src_end`, `out_start`, `out_end`, `dur`; at the top of the document or inside `selection`).
     * A cut is the one that starts where the segment starts; without a matching cut the summary times are summed in order. A document that is not what the contract says gives no moments.
     */
    fun parse(doc: JsonObject): LvResultDoc {
        val sel = doc.obj("selection")
        val segs = sel?.arr("segments")?.mapNotNull { e -> e.asObject() } ?: emptyList()
        val cuts = (doc.arr("cut_list") ?: sel?.arr("cut_list"))?.mapNotNull { e -> e.asObject() } ?: emptyList()
        var cursor = 0.0
        val moments = segs.mapIndexedNotNull { i, s ->
            val a = s.num("start_s") ?: return@mapIndexedNotNull null
            val b = s.num("end_s") ?: return@mapIndexedNotNull null
            val cut = cuts.getOrNull(i)?.takeIf { c -> c.num("src_start")?.let { kotlin.math.abs(it - a) < 0.5 } != false } ?: cuts.firstOrNull { c -> c.num("src_start")?.let { kotlin.math.abs(it - a) < 0.5 } == true }
            val dur = cut?.num("dur") ?: (b - a)
            val out = cut?.num("out_start") ?: cursor
            cursor = out + dur
            LvMoment(i + 1, s.str("reason")?.trim().orEmpty(), a, dur, out)
        }
        val total = sel?.num("total_s") ?: cuts.mapNotNull { it.num("dur") }.takeIf { it.isNotEmpty() }?.sum() ?: moments.takeIf { it.isNotEmpty() }?.sumOf { it.durS }
        val src = doc.obj("source")
        val srcS = src?.obj("trim")?.num("duration_s") ?: src?.num("duration_s")
        return LvResultDoc(moments, total, srcS)
    }
}

// ---- the card: one summary as the screens see it

enum class LvPhase { WaitingWifi, Uploading, Preparing, PriceChanged, WaitingCredits, Queued, Running, Done, Degraded, Expired, Failed, Cancelled, RequestFailed }

/** The honest time (design 3.6): what is left, "taking longer than usual" with no number, the bytes of an upload with a time only when a speed was measured, or nothing. */
sealed interface LvEta {
    data object None : LvEta
    data class Left(val seconds: Int) : LvEta
    data object Overrun : LvEta
    data class Upload(val sentBytes: Long, val totalBytes: Long, val secondsLeft: Int?) : LvEta
}

enum class LvStepState { Done, Now, Later }

/** One video of a job with several: its own step, percent and status (board 3d). */
data class LvVideoRow(val videoId: String, val index: Int, val name: String?, val poster: String?, val shown: LvRules.Shown, val status: String, val eta: LvEta)

data class LvCard(
    /** The request id while this phone holds the request, else the job id. */
    val key: String, val requestId: String?, val jobId: String?, val phase: LvPhase,
    val prompt: String?, val name: String?, val srcSeconds: Double?, val videos: Int,
    val poster: String?, val job: LvJob?, val request: LvRequest?,
    val shown: LvRules.Shown, val eta: LvEta, val credits: Int?, val createdMs: Long,
    val rows: List<LvVideoRow>, val chip: LvRules.Chip,
) {
    val active: Boolean get() = phase != LvPhase.Done && phase != LvPhase.Degraded && phase != LvPhase.Expired && phase != LvPhase.Failed && phase != LvPhase.Cancelled && phase != LvPhase.RequestFailed
    /** Done, degraded or expired: there is a result screen. */
    val finished: Boolean get() = phase == LvPhase.Done || phase == LvPhase.Degraded
    val pct: Int? get() = shown.pct
    /** The job can be stopped on the server (Stop this summary), as opposed to a phone-side upload. */
    val stoppable: Boolean get() = job?.canCancel == true && jobId != null
    val localOnly: Boolean get() = jobId == null && requestId != null
    fun matches(k: String): Boolean = key == k || requestId == k || jobId == k

    /** The steps of the stepper: done, now, later. */
    fun steps(): List<LvStepState> {
        val all = LvRules.Step.entries
        val now: Int? = when (phase) {
            LvPhase.WaitingWifi, LvPhase.Uploading -> 0
            LvPhase.Preparing, LvPhase.PriceChanged, LvPhase.WaitingCredits -> 1
            LvPhase.Done, LvPhase.Degraded, LvPhase.Expired -> all.size
            else -> shown.step?.ordinal
        }
        // a queued job: the upload is done and nothing else has started
        if (now == null) return all.map { if (it == LvRules.Step.Upload) LvStepState.Done else LvStepState.Later }
        return all.mapIndexed { i, _ -> when { i < now -> LvStepState.Done; i == now -> LvStepState.Now; else -> LvStepState.Later } }
    }
}

/** Builds the cards. Keeps one [LvRules.Meter] per job and video so a step never goes backwards and a percent never goes down. */
class LvFeed(private val speed: () -> Double? = { null }) {
    private val meters = HashMap<String, LvRules.Meter>()

    private fun meter(k: String) = meters.getOrPut(k) { LvRules.Meter() }

    fun cards(requests: List<LvRequest>, uploads: Map<String, LvUploadProgress>, polled: Map<String, LvJob>, items: List<LvJob>, poster: (String) -> String?): List<LvCard> {
        val byJob = HashMap<String, LvJob>()
        for (it in items) byJob[it.id] = it
        for ((id, j) in polled) byJob[id] = merge(byJob[id], j)
        val out = ArrayList<LvCard>()
        val used = HashSet<String>()
        for (r in requests) {
            val job = r.jobId?.let { byJob[it] }
            r.jobId?.let { used += it }
            out += if (job != null) fromJob(job, r, poster(job.id) ?: r.videos.firstOrNull()?.poster) else fromRequest(r, uploads[r.id])
        }
        for ((id, j) in byJob) if (id !in used) out += fromJob(j, null, poster(id))
        return out.sortedByDescending { it.createdMs }
    }

    /** A polled job has no `source` or `prompt`: they come from the list item of the same job. */
    private fun merge(item: LvJob?, polled: LvJob): LvJob = if (item == null) polled else polled.copy(
        sourceVideos = polled.sourceVideos ?: item.sourceVideos, sourceMinutes = polled.sourceMinutes ?: item.sourceMinutes, sourceName = polled.sourceName ?: item.sourceName,
        prompt = polled.prompt ?: item.prompt, result = polled.result ?: item.result,
    )

    private fun epoch(iso: String?): Long = runCatching { Instant.parse(iso).toEpochMilli() }.getOrDefault(0L)

    private fun fromRequest(r: LvRequest, up: LvUploadProgress?): LvCard {
        val phase = when (r.state) {
            LvQueueState.WaitingWifi -> LvPhase.WaitingWifi
            LvQueueState.Uploading -> LvPhase.Uploading
            LvQueueState.Quoting, LvQueueState.Starting -> LvPhase.Preparing
            LvQueueState.PriceChanged -> LvPhase.PriceChanged
            LvQueueState.WaitingCredits -> LvPhase.WaitingCredits
            LvQueueState.Started -> LvPhase.Queued
            LvQueueState.Failed -> LvPhase.RequestFailed
        }
        val total = up?.totalBytes ?: r.videos.sumOf { it.sizeBytes ?: 0L }
        val sent = up?.sentBytes ?: r.videos.sumOf { if (it.uploaded) it.sizeBytes ?: 0L else it.sent }
        val pct = if (phase == LvPhase.Uploading && total > 0) (sent * 100 / total).toInt().coerceIn(0, 100) else null
        val sp = speed()
        val eta = if (phase == LvPhase.Uploading || phase == LvPhase.WaitingWifi) LvEta.Upload(sent, total, sp?.takeIf { it > 0 }?.let { ((total - sent).coerceAtLeast(0) / it).toInt() }) else LvEta.None
        val src = r.videos.sumOf { it.facts?.billedSeconds ?: 0.0 }.takeIf { it > 0 }
        val chip = when (phase) { LvPhase.WaitingWifi -> LvRules.Chip.WaitingWifi; LvPhase.Uploading -> LvRules.Chip.Uploading; LvPhase.PriceChanged, LvPhase.WaitingCredits -> LvRules.Chip.NeedsYou; LvPhase.RequestFailed -> LvRules.Chip.Failed; LvPhase.Queued -> LvRules.Chip.Queued; else -> LvRules.Chip.Running }
        val rows = if (r.videos.size > 1) r.videos.mapIndexed { i, v -> LvVideoRow("v${i + 1}", i, v.name, v.poster, LvRules.Shown(if (v.uploaded) LvRules.Step.Check else LvRules.Step.Upload, if (v.uploaded) null else v.sizeBytes?.takeIf { it > 0 }?.let { (v.sent * 100 / it).toInt().coerceIn(0, 100) }?.takeIf { it > 0 }), if (v.uploaded) "running" else "uploading", LvEta.None) } else emptyList()
        return LvCard(
            key = r.id, requestId = r.id, jobId = r.jobId, phase = phase, prompt = r.prompt.takeIf { it.isNotBlank() }, name = r.videos.firstOrNull()?.name, srcSeconds = src, videos = r.videos.size,
            poster = r.videos.firstOrNull()?.poster, job = null, request = r, eta = eta, credits = r.newCredits ?: r.shownCredits, createdMs = r.createdAt, rows = rows, chip = chip,
            shown = LvRules.Shown(when (phase) { LvPhase.Uploading, LvPhase.WaitingWifi -> LvRules.Step.Upload; LvPhase.Preparing, LvPhase.PriceChanged, LvPhase.WaitingCredits -> LvRules.Step.Check; else -> null }, pct),
        )
    }

    private fun fromJob(j: LvJob, r: LvRequest?, poster: String?): LvCard {
        val m = meter(j.id)
        val overall = LvRules.overallPct(j.progress) ?: 0
        val shown = if (j.running) m.push(j.stage, overall) else LvRules.Shown(LvRules.stepOf(j.stage), overall.takeIf { it > 0 })
        val chip = LvRules.chipOf(j)
        val phase = when (chip) {
            LvRules.Chip.Ready -> LvPhase.Done; LvRules.Chip.ReadyPartly -> LvPhase.Degraded; LvRules.Chip.Expired -> LvPhase.Expired
            LvRules.Chip.Failed -> LvPhase.Failed; LvRules.Chip.Cancelled -> LvPhase.Cancelled; LvRules.Chip.Queued -> LvPhase.Queued; else -> LvPhase.Running
        }
        val eta = when {
            !j.running -> LvEta.None
            j.etaSeconds != null -> LvEta.Left(j.etaSeconds)
            j.etaOverrun -> LvEta.Overrun
            else -> LvEta.None
        }
        val rows = if (j.videos > 1 || j.progress.size > 1) j.progress.mapIndexed { i, p ->
            val vm = meter(j.id + "/" + p.videoId).push(p.stage, p.pct)
            LvVideoRow(p.videoId, i, r?.videos?.getOrNull(i)?.name, r?.videos?.getOrNull(i)?.poster, vm, p.status, LvEta.None)
        } else emptyList()
        val srcSeconds = j.sourceMinutes?.times(60.0) ?: r?.videos?.sumOf { it.facts?.billedSeconds ?: 0.0 }?.takeIf { it > 0 }
        return LvCard(
            key = r?.id ?: j.id, requestId = r?.id, jobId = j.id, phase = phase, prompt = (j.prompt ?: r?.prompt)?.takeIf { it.isNotBlank() }, name = j.sourceName ?: r?.videos?.firstOrNull()?.name,
            srcSeconds = srcSeconds, videos = maxOf(j.videos, j.sourceVideos ?: 1), poster = poster ?: r?.videos?.firstOrNull()?.poster, job = j, request = r, shown = shown, eta = eta,
            credits = j.credits?.reserved ?: r?.shownCredits, createdMs = epoch(j.createdAt).takeIf { it > 0 } ?: r?.createdAt ?: 0L, rows = rows, chip = chip,
        )
    }
}

// ---- failures

enum class LvChip { Returned, NoCharge }

/** What a failure screen or card says and offers. [body] is the server's sentence as it came (or the client's own for a case the server never sees); [chipN] is the credits returned. */
data class LvFailureView(
    val titleRes: Int, val body: String?, val extraRes: Int?, val chip: LvChip?, val chipN: Int, val primary: LvAction, val secondary: LvAction?,
    /** The credits Continue or Try again will take again (shown on the button). */
    val price: Int?, /** "01:00" for [LvAction.DailyWait]. */ val waitTime: String?,
)

object LvFailureRules {
    /** Credits returned wins; "nothing was charged" only when `credits.charged` is 0 (never from the kind of error). */
    fun chip(credits: LvCredits?): Pair<LvChip?, Int> {
        val back = credits?.refunded ?: 0
        return when {
            back > 0 -> LvChip.Returned to back
            (credits?.charged ?: 0) == 0 -> LvChip.NoCharge to 0
            else -> null to 0
        }
    }

    /** A job that failed or was stopped (design 3.8). [canTrim]: the server accepts a trim; [localSource]: the file is still on this phone (Upload again). */
    fun ofJob(job: LvJob, canTrim: Boolean, localSource: Boolean): LvFailureView? {
        val f = LvFailure.of(job, canTrim) ?: return null
        val (chip, n) = chip(job.credits)
        val price = job.credits?.let { c -> if (c.refunded > 0) c.refunded else c.reserved }?.takeIf { it > 0 }
        fun v(title: Int, primary: LvAction, secondary: LvAction? = null, extra: Int? = null, p: Int? = null) = LvFailureView(title, f.message, extra, chip, n, primary, secondary, p, null)
        return when (f.kind) {
            LvFailureKind.Blocked -> v(R.string.lv_fail_not_made, LvAction.ChooseAnother, LvAction.BackToList)
            LvFailureKind.AccountPaused -> v(R.string.lv_fail_paused, LvAction.Ok)
            LvFailureKind.Continue -> v(R.string.lv_fail_unfinished, LvAction.Continue, LvAction.NotNow, extra = if (price != null) R.plurals.lv_continue_price else null, p = price)
            LvFailureKind.TryAgain -> v(R.string.lv_fail_unfinished, LvAction.TryAgain, LvAction.NotNow, p = price)
            LvFailureKind.PlanLimit -> v(R.string.lv_fail_unfinished, f.action, LvAction.BackToList)
            LvFailureKind.Unreadable -> v(R.string.lv_fail_unfinished, LvAction.ChooseAnother, LvAction.BackToList)
            LvFailureKind.SourceMissing -> v(R.string.lv_fail_unfinished, if (localSource) LvAction.UploadAgain else LvAction.ChooseAnother, LvAction.BackToList)
            LvFailureKind.CostCap, LvFailureKind.Terminal -> v(R.string.lv_fail_unfinished, f.action, null)
            LvFailureKind.Cancelled -> v(R.string.lv_cancelled_title, LvAction.ChooseAnother, LvAction.BackToList)
        }
    }

    /** A request that stopped before a job existed (nothing was charged: no job, no credits). The sentence is the server's when it spoke, else the client's own. */
    fun ofRequest(r: LvRequest, canTrim: Boolean, nowMs: Long, zone: ZoneId): LvFailureView {
        val msg = r.failureMessage
        fun v(title: Int, primary: LvAction, secondary: LvAction? = null, body: String? = msg, wait: String? = null) = LvFailureView(title, body, null, LvChip.NoCharge, 0, primary, secondary, null, wait)
        return when (r.failureCode) {
            "plan_limit" -> v(R.string.lv_fail_unfinished, if (canTrim) LvAction.TrimVideo else LvAction.ChooseAnother, LvAction.SeePlans)
            "bad_trim" -> v(R.string.lv_fail_unfinished, LvAction.TrimVideo, LvAction.BackToList)
            "daily_limit" -> {
                val until = r.failureUntilMs
                if (until != null && until > nowMs) v(R.string.lv_fail_unfinished, LvAction.DailyWait, LvAction.BackToList, wait = LvRules.clockAfter(Instant.ofEpochMilli(nowMs), ((until - nowMs) / 1000).toInt(), zone))
                else v(R.string.lv_fail_unfinished, LvAction.TryAgain, LvAction.BackToList)
            }
            "plan_no_long_video" -> v(R.string.lv_fail_unfinished, LvAction.SeePlans, LvAction.BackToList)
            "account_paused" -> v(R.string.lv_fail_paused, LvAction.Ok)
            "source_missing" -> v(R.string.lv_fail_unfinished, LvAction.UploadAgain, LvAction.BackToList)
            "library_gone" -> v(R.string.lv_fail_unfinished, LvAction.ChooseAnother, LvAction.BackToList)   // R237: the My media video was deleted: the server's sentence says so, the one action is to choose another
            "too_big", "file_gone" -> v(R.string.lv_fail_unfinished, LvAction.ChooseAnother, LvAction.BackToList, body = msg ?: if (r.failureCode == "file_gone") Txt.s(R.string.lv_fail_file_gone) else null)
            "server" -> v(R.string.lv_fail_unfinished, LvAction.TryAgain, LvAction.BackToList, body = msg ?: Txt.s(R.string.lv_err_server))
            else -> v(R.string.lv_fail_unfinished, LvAction.Ok, null)
        }
    }
}

// ---- the list (GET /long-videos, paginated)

/** What the list screen draws. [problem] is set after a failed load; [items] stay the last good page(s), with one line saying so. */
data class LvListState(
    val items: List<LvJob> = emptyList(), val nextCursor: String? = null, val loadedOnce: Boolean = false, val refreshing: Boolean = false,
    val loadingMore: Boolean = false, val problem: LvError? = null,
) {
    val hasMore: Boolean get() = nextCursor != null
    val anyActive: Boolean get() = items.any { it.running }
}

/**
 * The list loader: the first page on open and on pull (the cursor of the last answer is kept for the next page), `bad_cursor` reloads from the top silently, a failure keeps the last good list
 * and says so. One call per page; never one per item.
 */
class LvListLoader(private val api: () -> LongVideoApi?, private val pageSize: Int = 20) {
    var state: LvListState = LvListState(); private set

    suspend fun refresh(): LvListState {
        val a = api() ?: return state.also { state = it.copy(problem = LvError.Network, loadedOnce = true) }
        state = state.copy(refreshing = true)
        return try {
            val p = a.list(pageSize, null)
            state = LvListState(p.items, p.nextCursor, loadedOnce = true)
            state
        } catch (e: kotlinx.coroutines.CancellationException) { throw e } catch (e: Exception) {
            state = state.copy(refreshing = false, loadedOnce = true, problem = LvError.of(e)); state
        }
    }

    suspend fun more(): LvListState {
        val cur = state.nextCursor ?: return state
        val a = api() ?: return state
        if (state.loadingMore) return state
        state = state.copy(loadingMore = true)
        return try {
            val p = a.list(pageSize, cur)
            state = state.copy(items = state.items + p.items.filter { n -> state.items.none { it.id == n.id } }, nextCursor = p.nextCursor, loadingMore = false, problem = null)
            state
        } catch (e: kotlinx.coroutines.CancellationException) { throw e } catch (e: Exception) {
            val err = LvError.of(e)
            if (err is LvError.BadCursor) { state = state.copy(loadingMore = false); refresh() }   // another cursor: reload from the top, silently
            else { state = state.copy(loadingMore = false, problem = err); state }
        }
    }
}

// ---- the sentences (English and Spanish from the resources; the same function feeds the screens and the tests)

object LvCopy {
    fun stepName(s: LvRules.Step): String = Txt.s(when (s) {
        LvRules.Step.Upload -> R.string.lv_step_upload; LvRules.Step.Check -> R.string.lv_step_check; LvRules.Step.Listen -> R.string.lv_step_listen
        LvRules.Step.Find -> R.string.lv_step_find; LvRules.Step.Cut -> R.string.lv_step_cut; LvRules.Step.Finish -> R.string.lv_step_finish
    })

    fun stepSub(s: LvRules.Step): String = Txt.s(when (s) {
        LvRules.Step.Upload -> R.string.lv_step_upload_sub; LvRules.Step.Check -> R.string.lv_step_check_sub; LvRules.Step.Listen -> R.string.lv_step_listen_sub
        LvRules.Step.Find -> R.string.lv_step_find_sub; LvRules.Step.Cut -> R.string.lv_step_cut_sub; LvRules.Step.Finish -> R.string.lv_step_finish_sub
    })

    /** Title: the brief (140), else the file name, else "Summary of a {src} video". */
    fun title(c: LvCard): String = c.prompt?.take(140)?.takeIf { it.isNotBlank() } ?: c.name?.takeIf { it.isNotBlank() } ?: Txt.s(R.string.lv_default_title, LvRules.length(c.srcSeconds ?: 0.0))

    fun credits(n: Int) = LvText.credits(n)

    /** The line under the title in the list (design 3.9). */
    fun meta(c: LvCard, outSeconds: Double? = null): String {
        val src = LvRules.length(c.srcSeconds ?: 0.0)
        val n = c.credits
        if (c.videos > 1 && !c.finished) return Txt.s(R.string.lv_meta_multi, c.videos, src)
        return when (c.phase) {
            LvPhase.Done, LvPhase.Degraded -> if (outSeconds != null && n != null) Txt.s(R.string.lv_meta_ready, LvRules.clock(outSeconds), src, credits(n)) else if (n != null) Txt.s(R.string.lv_meta_working, src, credits(n)) else src
            LvPhase.Failed, LvPhase.Cancelled, LvPhase.RequestFailed -> {
                val back = c.job?.credits?.refunded ?: 0
                if (back > 0) Txt.s(R.string.lv_meta_working, src, Txt.n(R.plurals.lv_chip_returned, back)) else src
            }
            LvPhase.Expired -> if (n != null) Txt.s(R.string.lv_meta_working, src, credits(n)) else src
            else -> if (n != null) Txt.s(R.string.lv_meta_working, src, credits(n)) else src
        }
    }

    /** The status chip of the list and the banner: text always. */
    fun chip(c: LvCard): String = when (c.chip) {
        LvRules.Chip.WaitingWifi -> Txt.s(R.string.mvid_status_wifi)
        LvRules.Chip.Queued -> Txt.s(R.string.lv_waiting_start)
        LvRules.Chip.Uploading -> Txt.s(R.string.lv_chip_uploading, c.pct ?: 0)
        LvRules.Chip.Running -> progressLine(c)
        LvRules.Chip.Ready -> Txt.s(R.string.lv_chip_ready)
        LvRules.Chip.ReadyPartly -> Txt.s(R.string.lv_chip_ready_partly)
        LvRules.Chip.Failed -> Txt.s(R.string.lv_chip_failed)
        LvRules.Chip.Cancelled -> Txt.s(R.string.lv_chip_cancelled)
        LvRules.Chip.Expired -> Txt.s(R.string.lv_chip_expired)
        LvRules.Chip.NeedsYou -> Txt.s(R.string.lv_chip_needs)
    }

    /** "Listening · 34%", or "Waiting to start", or "Checking" while the percent is not known yet. */
    fun progressLine(c: LvCard): String {
        if (c.phase == LvPhase.WaitingWifi) return Txt.s(R.string.mvid_status_wifi)
        if (c.phase == LvPhase.PriceChanged || c.phase == LvPhase.WaitingCredits) return Txt.s(R.string.lv_chip_needs)
        val step = c.shown.step ?: return Txt.s(R.string.lv_waiting_start)
        val pct = c.shown.pct
        return if (pct != null) Txt.s(R.string.lv_progress_line, stepName(step), pct) else stepName(step)
    }

    /** The time under the bar: "About 3 min left", the upload size with a time when one was measured, "taking longer than usual", or null. [elapsedS]: seconds since the last answer (counted down locally, never below one minute). */
    fun eta(c: LvCard, elapsedS: Int = 0): String? = when (val e = c.eta) {
        LvEta.None -> null
        is LvEta.Left -> LvRules.etaLeftMinutes(e.seconds - elapsedS)?.let { Txt.s(R.string.lv_eta_left, it) }
        LvEta.Overrun -> Txt.s(R.string.lv_eta_overrun)
        is LvEta.Upload -> {
            val size = RawUploadAdvice.sizeText(e.totalBytes)
            val left = e.secondsLeft?.let { s -> val m = maxOf(1, Math.ceil(s / 60.0).toInt()); LvRules.length(m * 60.0) }
            if (left != null) Txt.s(R.string.lv_eta_upload, size, left) else size
        }
    }

    /** The screen reader's one line for the progress group: "Listening, 34 percent, about 3 minutes left". */
    fun progressA11y(c: LvCard, elapsedS: Int = 0): String {
        val step = c.shown.step?.let { stepName(it) } ?: Txt.s(R.string.lv_waiting_start)
        val base = if (c.pct != null) Txt.s(R.string.lv_progress_a11y, step, c.pct!!) else step
        return listOfNotNull(base, eta(c, elapsedS)).joinToString(", ")
    }

    fun creditsUsed(credits: LvCredits?): String? {
        val c = credits ?: return null
        if (c.charged <= 0 && c.refunded <= 0) return null
        return if (c.refunded > 0) Txt.s(R.string.lv_credits_used_returned, credits(c.charged), c.refunded) else Txt.s(R.string.lv_credits_used, credits(c.charged))
    }

    fun resultMeta(durS: Double?, srcS: Double?, n: Int): String = Txt.s(R.string.lv_result_meta, LvRules.clock(durS ?: 0.0), LvRules.length(srcS ?: 0.0), n)

    fun momentMeta(m: LvMoment): String = Txt.s(R.string.lv_moment_row, LvRules.clockAt(m.srcStartS), LvRules.clock(m.durS))

    fun momentA11y(m: LvMoment, of: Int): String = Txt.s(R.string.lv_moment_a11y, m.n, of, m.reason, LvRules.clockAt(m.srcStartS), LvRules.clock(m.durS))

    fun videoLabel(i: Int, name: String?): String = if (name.isNullOrBlank()) Txt.s(R.string.lv_video_n, i + 1) else "${i + 1} · $name"
}

// ---- notifications and files

object LvNotifyText {
    fun readyTitle(): String = Txt.s(R.string.lv_notify_ready_title)
    /** "{title} · {len} · {n} moments"; when the document could not be read, just the title. */
    fun readyText(title: String, doc: LvResultDoc?): String =
        if (doc == null || doc.moments.isEmpty()) title else Txt.s(R.string.lv_notify_ready_text, title, LvRules.clock(doc.totalS ?: 0.0), doc.moments.size)
    fun failedTitle(): String = Txt.s(R.string.lv_notify_failed_title)
    fun failedText(): String = Txt.s(R.string.lv_notify_failed_text)
}

object LvNames {
    /** A file name for a shared or saved summary: letters, digits, spaces, dots, dashes; at most 80; never empty. */
    fun fileBase(title: String): String = title.replace(Regex("[^\\p{L}\\p{N} _.-]"), "-").trim().trim('-').trim().ifEmpty { "summary" }.take(80)
}
