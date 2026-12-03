package com.videomk.app.core

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.io.File
import java.util.concurrent.ConcurrentHashMap

/*
 * R435: the glue between the decision ([UploadOptimise]), the platform's encoder and the upload queue ([RawVideoQueue]) for the phone videos attached to ONE Create. Pure Kotlin over ports, so every rule
 * (decide, mark, make the copy in the background, check it, fix its header, hand it to the queue, give up to the original on ANY problem, cancel) runs in JVM tests.
 *
 * What it never does: touch a My media upload (the controller only calls it for the transient queue), block the person (the tile is there at once, the copy is made in the background, one at a time, while the
 * videos before it are already going up), keep a bad copy (a copy that is not clearly smaller, has the wrong length, lost its sound or changed its picture size is thrown away and the original is sent).
 */

/** What an encoder answers. */
sealed interface EncodeOutcome {
    data class Done(val millis: Long) : EncodeOutcome
    /** Anything else: not made. [reason] is for the log only (never a name or a path). */
    data class Failed(val reason: String) : EncodeOutcome
}

/** The platform's encoder (Media3 Transformer on Android). Cancelling the calling coroutine cancels the work. */
interface OptimiseEncoder {
    /** Makes [plan]'s copy of [src] into [dst]. [progress] gets 0..100. [giveUp] is asked now and then with (elapsed ms, percent): true stops the work (too slow to be worth it). */
    suspend fun encode(src: String, plan: OptimisePlan, dst: File, progress: (Int) -> Unit, giveUp: (Long, Int) -> Boolean): EncodeOutcome
}

/** What the phone knows about a file (a picked video or the finished copy): used to check the copy against the original. */
data class MediaCheck(val durationMs: Long, val hasAudio: Boolean, val displayW: Int, val displayH: Int)

/** The facts the decision needs and the checks the copy must pass, from the platform. All null-safe: unknown means "do not optimise". */
interface OptimiseMedia {
    suspend fun facts(src: String, sizeBytes: Long, durationMs: Long?): OptimiseFacts?
    suspend fun check(path: String): MediaCheck?
    /** The container's creation time of the original, unix seconds (null: it has none). */
    suspend fun createdUnix(src: String): Long?
}

/** The checks a copy must pass before it replaces the original. */
object OptimiseGuard {
    /** A copy must be clearly smaller (at most [MAX_RATIO] of the original), as long as the original (within a second or 2 %), keep its sound, and show the same picture size (a pixel or two). */
    const val MAX_RATIO = 0.9

    fun accept(orig: MediaCheck, origBytes: Long, copy: MediaCheck, copyBytes: Long, plan: OptimisePlan): Boolean {
        if (copyBytes <= 0 || copyBytes > origBytes * MAX_RATIO) return false
        val tol = maxOf(1000L, orig.durationMs / 50)
        if (kotlin.math.abs(copy.durationMs - orig.durationMs) > tol) return false
        if (orig.hasAudio && !copy.hasAudio) return false
        if (kotlin.math.abs(copy.displayW - plan.w) > 2 || kotlin.math.abs(copy.displayH - plan.h) > 2) return false
        return true
    }

    /**
     * Stop making the copy when it can no longer pay: after [MIN_EVAL_MS] of work, the projected total of the making plus sending the copy would be more than [SLACK] of just sending the original. Pure.
     * [percent] 0..100 of the copy done after [elapsedMs]; 0 percent after a long time projects "never".
     */
    fun tooSlow(elapsedMs: Long, percent: Int, plan: OptimisePlan): Boolean {
        if (elapsedMs < MIN_EVAL_MS) return false
        val projectedEncodeS = if (percent <= 0) Double.POSITIVE_INFINITY else elapsedMs / 1000.0 * 100.0 / percent
        val sendCopyS = (plan.estSeconds - plan.estEncodeSeconds).coerceAtLeast(0.0)
        return projectedEncodeS + sendCopyS > plan.origSeconds * SLACK
    }

    const val MIN_EVAL_MS = 15_000L
    const val SLACK = 0.95
}

class UploadPrep(
    private val queue: RawVideoQueue, private val scope: CoroutineScope, private val dir: File,
    private val encoder: OptimiseEncoder, private val media: OptimiseMedia,
    /** The settings, read at the moment of the decision (never remembered): the knob, the person's choice, the resolution to serve, the phone's encoders and network. */
    private val caps: () -> UploadOptimiseCaps, private val quality: () -> UploadQuality, private val resolution: () -> String, private val env: (OptimiseFacts, String) -> OptimiseEnv,
    /** Seconds of video per second of work, learned from this phone's finished copies (null until one finished). */
    private val learned: () -> Double? = { null }, private val learn: (Double) -> Unit = {},
    private val now: () -> Long = System::currentTimeMillis, private val log: (String) -> Unit = { android.util.Log.i("UploadOptimise", it) },
    /** Header fixes after the copy: the original's creation time, and no location atom. Ports so a test sees both. */
    private val patchCreation: (File, Long?) -> Unit = { f, t -> Mp4Header.patchCreation(f, t) },
    private val stripLocation: (File) -> Unit = { f -> Mp4Header.stripLocation(f) },
    /** Told when a video stopped being "preparing" (its copy is ready, or the original goes): the queue must be run again, nobody else will. */
    private val settled: () -> Unit = {},
) {
    private val jobs = ConcurrentHashMap<String, Job>()
    private val one = Mutex()   // one copy at a time: the hardware encoder is shared, and the phone stays cool

    /** What the person's choice and the server allow, right now. */
    fun active(): Boolean = caps().available && quality() == UploadQuality.Optimised

    /**
     * Decides for each of [items] (transient videos made from the person's own files) and marks the ones to be made smaller as "preparing" BEFORE they reach the queue, so nothing is hashed or sent first.
     * Any problem is "send it as it is". Call [launch] with the result after they are enqueued.
     */
    suspend fun mark(items: List<RawItem>): List<RawItem> {
        if (items.isEmpty() || !active()) return items
        val tuning = caps().tuning
        return items.map { it ->
            try {
                val facts = media.facts(it.uri, it.size, it.durationMs) ?: return@map it
                val e = env(facts, resolution()).let { x -> x.copy(encodeRealtime = x.encodeRealtime ?: learned()) }
                when (val d = UploadOptimise.decide(facts, resolution(), e, enabled = true, t = tuning)) {
                    is OptimiseDecision.Skip -> { log("skip ${d.reason.id}"); it }   // no name, no path
                    is OptimiseDecision.Optimise -> it.copy(prep = true, prepPercent = 0, origUri = it.uri, opt = OptimiseMeta(it.size, d.plan.profile, d.plan.w, d.plan.h, d.plan.prepShare)).also { _ -> plans[it.id] = d.plan }
                }
            } catch (c: CancellationException) { throw c } catch (x: Exception) { it }
        }
    }

    private val plans = ConcurrentHashMap<String, OptimisePlan>()

    /** Starts the copies of [items] that [mark] marked (in the order given, one at a time). */
    fun launch(items: List<RawItem>) {
        for (it in items) {
            val plan = plans[it.id] ?: continue
            if (!it.prep) continue
            jobs[it.id] = scope.launch { try { one.withLock { make(it.id, it.uri, it.size, plan) } } finally { jobs.remove(it.id); plans.remove(it.id) } }
        }
    }

    /** The video left the draft (removed, cancelled): its copy stops and is deleted. */
    fun cancel(id: String) {
        jobs.remove(id)?.cancel()
        plans.remove(id)
        runCatching { File(dir, "$id.mp4").delete() }
    }

    /** Deletes the copy of a video the request has taken (or that was removed) once nothing needs it. */
    fun forget(id: String) { runCatching { File(dir, "$id.mp4").delete() } }

    private suspend fun make(id: String, origUri: String, origBytes: Long, plan: OptimisePlan) {
        val dst = File(dir, "$id.mp4")
        try {
            val cur = queue.items.value.firstOrNull { it.id == id } ?: return   // gone
            if (!cur.prep || cur.phase != RawPhase.Waiting) { queue.skipPrep(id); settled(); return }   // already settled, or refused at once (too big): sent as it is / left as it is
            runCatching { dir.mkdirs(); dst.delete() }
            val started = now()
            var last = -1
            val out = encoder.encode(origUri, plan, dst, { p -> if (p != last) { last = p; queue.prepProgress(id, p) } }, { elapsed, pct -> OptimiseGuard.tooSlow(elapsed, pct, plan) || queue.items.value.none { it.id == id && it.prep } })
            if (out !is EncodeOutcome.Done) { giveUp(id, dst, "encode ${(out as? EncodeOutcome.Failed)?.reason}"); return }
            val took = now() - started
            val orig = media.check(origUri)
            val copy = media.check(dst.absolutePath)
            if (orig == null || copy == null || !OptimiseGuard.accept(orig, origBytes, copy, dst.length(), plan)) { giveUp(id, dst, "copy rejected"); return }
            // the copy is stamped "made now" and may carry the place: it gets the ORIGINAL's creation time (or none) and no location atom, before a single byte is sent
            patchCreation(dst, media.createdUnix(origUri)); stripLocation(dst)
            UploadOptimise.learnRealtime(learned(), orig.durationMs / 1000.0, took)?.let { learn(it) }
            if (queue.items.value.none { it.id == id && it.prep }) { runCatching { dst.delete() }; return }   // cancelled while the header was fixed
            queue.finishPrep(id, "file://" + dst.absolutePath, dst.length())
            settled()
        } catch (c: CancellationException) { runCatching { dst.delete() }; throw c
        } catch (x: Throwable) { giveUp(id, dst, "error ${x.javaClass.simpleName}") }
    }

    private fun giveUp(id: String, dst: File, why: String) {
        log("original sent: $why")   // no name, no path, no size
        runCatching { dst.delete() }
        queue.skipPrep(id)
        settled()
    }
}
