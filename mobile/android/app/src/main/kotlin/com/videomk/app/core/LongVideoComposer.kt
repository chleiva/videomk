package com.videomk.app.core

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.ZoneId

/** One video the person picked, before the app has read it. [handle] is the platform's reference (a content Uri on Android). */
class LvPick(val id: String, val handle: Any, val name: String?, val sizeBytes: Long?, val mime: String?)

/** What the phone read from a picked video (length, picture, sound) and a small poster. */
class LvRead(val facts: LvFacts, val poster: ByteArray?)

/** Reads a picked video on the phone (MediaMetadataRetriever in the app; a fake in tests). Null: the file cannot be read. */
interface LvMediaReader {
    suspend fun read(handle: Any): LvRead?
}

enum class LvFootagePhase { Checking, Ready, Unreadable, TooBig, TooShort }

/** One chip of Create's footage. [trim] is the optional range (null: the whole video). */
class LvFootage(
    val id: String, val handle: Any, val name: String, val sizeBytes: Long?, val mime: String?, val phase: LvFootagePhase,
    val facts: LvFacts? = null, val poster: ByteArray? = null, val trim: LvTrim? = null,
    /** R237: a video that is already in My media (its item id, its poster link and the item itself, so the picker can show it as chosen). Null for a video from the phone. */
    val libraryId: String? = null, val posterUrl: String? = null, val media: MediaPhoto? = null,
) {
    val fromLibrary: Boolean get() = libraryId != null
    val ready: Boolean get() = phase == LvFootagePhase.Ready && facts != null
    /** The length of the whole video, or null before it is read. */
    val seconds: Double? get() = facts?.seconds
    /** The length the price follows: the trimmed part, else the whole video. */
    val billedSeconds: Double? get() = trim?.seconds ?: seconds
    /** The facts the quote takes: the file's own facts with the trim and the size of the file. */
    fun quoteFacts(): LvFacts? = facts?.copy(trim = trim, sizeBytes = facts.sizeBytes ?: sizeBytes, libraryItemId = libraryId)
    fun copy(phase: LvFootagePhase = this.phase, facts: LvFacts? = this.facts, poster: ByteArray? = this.poster, trim: LvTrim? = this.trim) = LvFootage(id, handle, name, sizeBytes, mime, phase, facts, poster, trim, libraryId, posterUrl, media)
}

/** The live price line inside Create. */
sealed interface LvLive {
    data object Idle : LvLive
    /** Reading the video, or asking the free quote. */
    data object Checking : LvLive
    data class Priced(val quote: LvQuote) : LvLive
    /** No answer: the facts read on the phone stay, the price shows when online, Create is allowed. */
    data object Offline : LvLive
    /** The server said something specific (plan off, paused, account paused, sign-in, server problem). */
    data class Refused(val error: LvError) : LvLive
}

/** The one line about the last pick. */
enum class LvDraftNotice { MaxVideos }

/** Everything Create shows about the video(s). The text and the photos are the composer's own. */
class LvDraftState(
    val footage: List<LvFootage> = emptyList(),
    /** null: Auto (10 % of the video, 30 s to 5 min); `target_seconds` is sent only when the person picked a length. */
    val targetSeconds: Int? = null,
    /** null: the app's language. */
    val language: String? = null, val mixedLanguages: Boolean = false,
    val live: LvLive = LvLive.Idle,
    /** Set by a 429 `daily_limit`: when the next summary can start (epoch ms). Cleared when the time passes. */
    val dailyUntilMs: Long? = null, val dailyLimit: Int? = null,
    /** One line about the last pick (the 5th video, a refused file), cleared by the next pick. */
    val notice: LvDraftNotice? = null,
) {
    val any: Boolean get() = footage.isNotEmpty()
    val readyFootage: List<LvFootage> get() = footage.filter { it.ready }
    val checking: Boolean get() = footage.any { it.phase == LvFootagePhase.Checking }
    fun copy(
        footage: List<LvFootage> = this.footage, targetSeconds: Int? = this.targetSeconds, language: String? = this.language, mixedLanguages: Boolean = this.mixedLanguages,
        live: LvLive = this.live, dailyUntilMs: Long? = this.dailyUntilMs, dailyLimit: Int? = this.dailyLimit, notice: LvDraftNotice? = this.notice,
    ) = LvDraftState(footage, targetSeconds, language, mixedLanguages, live, dailyUntilMs, dailyLimit, notice)
}

/** What the Create button is, from the draft (design sections 3.2 and 3.4). */
sealed interface LvCta {
    /** Reading or quoting: Create without a price, disabled. */
    data object Checking : LvCta
    /** Active. [credits] null while offline (the price is checked at Start). */
    data class Create(val credits: Int?) : LvCta
    /** Over the plan limit and the server can trim: the button is "Trim the video" (no dead end). */
    data object TrimTheVideo : LvCta
    /** Over the plan limit and nothing can trim yet: disabled, the note offers See plans and removing the video. */
    data object OverLimit : LvCta
    /** "Available after 01:00": disabled, and says why. */
    data class Daily(val time: String) : LvCta
    /** The balance is short: "Get credits". */
    data class NeedCredits(val needed: Int?, val balance: Int?) : LvCta
    /** Plan off, paused, signed out, a server problem: disabled; the note says why in the server's words. */
    data object Disabled : LvCta
    /** No footage ready (every video is unreadable, too big or too short): disabled. */
    data object NoFootage : LvCta
}

/** One line under the chips (or on a chip). [text] is set for the server's own sentences; the others are the client's keys, filled by the UI from [kind]. */
sealed interface LvNote {
    data class Over(val len: String, val plan: String?, val max: String, val top: String?, val topPlan: String?, val canTrim: Boolean) : LvNote
    data class Daily(val time: String, val limit: Int?) : LvNote
    data class Server(val text: String) : LvNote
    data object Offline : LvNote
    data object NoSound : LvNote
    data class NeedCredits(val needed: Int?, val balance: Int?) : LvNote
    data class Locked(val plan: String?, val serverText: String?) : LvNote
    data class Problem(val problem: CapsProblem) : LvNote
}

/** The rules of Create when a video is attached (the same on the three clients, pinned by the shared fixtures). */
object LvComposerRules {
    /** Photos and videos: a video present means a summary; the photos stay on the screen, dimmed, and are not sent. */
    enum class Mode { Empty, Photos, Video, VideoAndPhotos }

    fun mode(videos: Int, photos: Int): Mode = when {
        videos > 0 && photos > 0 -> Mode.VideoAndPhotos
        videos > 0 -> Mode.Video
        photos > 0 -> Mode.Photos
        else -> Mode.Empty
    }

    /** The photos are sent only when there is no video. */
    fun photosSent(videos: Int): Boolean = videos == 0
    fun photosAside(videos: Int, photos: Int): Boolean = videos > 0 && photos > 0
    /** The format and look pills are hidden while a video is attached (a summary keeps the source's picture and sound). */
    fun hidePills(videos: Int): Boolean = videos > 0
    fun room(videos: Int, max: Int): Int = maxOf(0, max - videos)

    /** [picks] taken now and how many were left out (the 5th video is refused, never added silently). */
    fun take(videos: Int, picks: Int, max: Int): Pair<Int, Int> = minOf(picks, room(videos, max)).let { it to (picks - it) }

    /** The text field's rule: with a video the empty text is a valid brief (a summary of the whole video); without one the usual rule stands. */
    fun briefOk(text: String, videos: Int): Boolean = videos > 0 || Brief.isValid(text)

    /** The credits on the Create button: the sum of the quote's videos (the quote's own `credits`). */
    fun total(quote: LvQuote): Int = quote.credits

    /** The length the "Auto · 5 min" chip shows: Auto's summary of the longest video's billed length. */
    fun autoChipSeconds(footage: List<LvFootage>): Double? = footage.filter { it.ready }.mapNotNull { it.billedSeconds }.maxOrNull()?.let { LvRules.autoSummarySeconds(it) }

    /** True when any ready video is longer than the plan allows (the phone knows the length before the quote answers). */
    private fun clientOver(d: LvDraftState, caps: LvCaps?): LvFootage? =
        caps?.takeIf { it.maxMinutesAllowed > 0 }?.let { c -> d.readyFootage.filter { (it.billedSeconds ?: 0.0) / 60.0 > c.maxMinutesAllowed + 1e-9 }.maxByOrNull { it.billedSeconds ?: 0.0 } }

    fun over(d: LvDraftState, caps: LvCaps?, planName: (String?) -> String?, trimAvailable: Boolean): LvNote.Over? {
        val q = (d.live as? LvLive.Priced)?.quote
        val offender = when {
            q != null -> if (q.ok) null else d.readyFootage.maxByOrNull { it.billedSeconds ?: 0.0 } ?: return null
            else -> clientOver(d, caps)
        } ?: return null
        val allowed = q?.maxVideoMinutesAllowed ?: caps?.maxMinutesAllowed ?: return null
        val plan = q?.plan
        val top = caps?.topMaxMinutes()
        val onTop = top == null || LvRules.planLimit(allowed) == LvRules.planLimit(top)
        return LvNote.Over(
            len = LvRules.length(offender.billedSeconds ?: 0.0), plan = planName(plan), max = LvRules.planLimit(allowed),
            top = if (onTop) null else LvRules.planLimit(top!!), topPlan = if (onTop) null else caps?.plans?.entries?.filter { it.value.maxMinutes != null }?.maxByOrNull { it.value.maxMinutes!! }?.key?.let { planName(it) },
            canTrim = trimAvailable,
        )
    }

    fun dailyTime(d: LvDraftState, nowMs: Long, zone: ZoneId): String? =
        d.dailyUntilMs?.takeIf { it > nowMs }?.let { LvRules.clockAfter(Instant.ofEpochMilli(nowMs), ((it - nowMs) / 1000).toInt(), zone) }

    /** The button. Order matters: a refusal first, then what is still being read, then the price. */
    fun cta(d: LvDraftState, caps: LvCaps?, nowMs: Long, zone: ZoneId, trimAvailable: Boolean, planName: (String?) -> String? = { it }): LvCta {
        dailyTime(d, nowMs, zone)?.let { return LvCta.Daily(it) }
        if (!d.any) return LvCta.NoFootage
        (d.live as? LvLive.Refused)?.error?.let { e -> return if (e is LvError.InsufficientCredits) LvCta.NeedCredits(e.needed, e.balance) else LvCta.Disabled }
        if (d.checking) return LvCta.Checking
        if (d.readyFootage.isEmpty()) return LvCta.NoFootage
        if (over(d, caps, planName, trimAvailable) != null) return if (trimAvailable) LvCta.TrimTheVideo else LvCta.OverLimit
        return when (val l = d.live) {
            is LvLive.Priced -> if (l.quote.enoughCredits == false && !l.quote.unlimited) LvCta.NeedCredits(l.quote.credits, l.quote.balance) else LvCta.Create(l.quote.credits)
            LvLive.Offline -> LvCta.Create(null)
            LvLive.Checking, LvLive.Idle -> LvCta.Checking
            is LvLive.Refused -> LvCta.Disabled
        }
    }

    /** The notes to draw, most important first. */
    fun notes(d: LvDraftState, caps: LvCaps?, nowMs: Long, zone: ZoneId, trimAvailable: Boolean, planName: (String?) -> String?): List<LvNote> = buildList {
        dailyTime(d, nowMs, zone)?.let { add(LvNote.Daily(it, d.dailyLimit)) }
        over(d, caps, planName, trimAvailable)?.let { add(it) }
        when (val l = d.live) {
            is LvLive.Refused -> when (val e = l.error) {
                is LvError.PlanNoLongVideo -> add(LvNote.Locked(planName(e.requiresPlan), e.message))
                is LvError.Paused, is LvError.AccountPaused -> e.message?.let { add(LvNote.Server(it)) }
                is LvError.InsufficientCredits -> add(LvNote.NeedCredits(e.needed, e.balance))
                else -> e.problem?.let { add(LvNote.Problem(it)) } ?: e.message?.let { add(LvNote.Server(it)) }
            }
            LvLive.Offline -> add(LvNote.Offline)
            is LvLive.Priced -> if (l.quote.enoughCredits == false && !l.quote.unlimited && over(d, caps, planName, trimAvailable) == null) add(LvNote.NeedCredits(l.quote.credits, l.quote.balance))
            else -> Unit
        }
    }

    /** One note about a video the person should know about, per chip: no sound. (R237: a SHORT video gets no note and no refusal: it is used as it is, the tile just shows its length and size.) */
    fun chipNotes(f: LvFootage): List<LvNote> = buildList {
        if (f.ready && f.facts?.hasAudio == false) add(LvNote.NoSound)
    }

    /** Trim is drawn only when the server can trim AND the video is long enough for a trim to make sense (15 s or more). */
    fun trimOffered(f: LvFootage, trimOn: Boolean, minSourceSeconds: Double = LvRules.TRIM_MIN_SOURCE_SECONDS): Boolean = trimOn && f.ready && (f.seconds ?: 0.0) >= minSourceSeconds - 1e-9
}

/** What [LongVideoDraft.add] did. */
data class LvAddResult(val taken: Int, val leftOut: Int)

/**
 * The state of Create's video(s): what was picked, what the phone read, the live price from the free quote (debounced, so it moves only after a pause), the trim, the length and the
 * language. Pure Kotlin on coroutines (a fake reader and a fake API in tests). Every change calls [onState] with a new immutable [LvDraftState].
 */
class LongVideoDraft(
    private val scope: CoroutineScope,
    private val reader: LvMediaReader,
    private val api: () -> LongVideoApi?,
    private val caps: () -> LvCaps?,
    private val onState: (LvDraftState) -> Unit,
    private val debounceMs: Long = LvRules.DEBOUNCE_MS,
    private val now: () -> Long = { System.currentTimeMillis() },
    private val retryDelaysMs: List<Long> = listOf(2_000L, 5_000L, 12_000L),
) {
    var state: LvDraftState = LvDraftState()
        private set
    private var quoteJob: Job? = null
    private val readJobs = HashMap<String, Job>()
    private var counter = 0

    private fun set(s: LvDraftState) { state = s; onState(s) }

    val maxVideos: Int get() = caps()?.maxVideos ?: LvCaps.DEFAULT_MAX_VIDEOS
    val maxBytes: Long get() = (caps()?.maxFileGb ?: LvCaps.DEFAULT_MAX_FILE_GB) * 1_000_000_000L

    /** Picks become chips at once (Checking); each is read on the phone, then the quote is asked. The 5th video is refused and said so, never added silently. */
    fun add(picks: List<LvPick>): LvAddResult {
        val (taken, left) = LvComposerRules.take(state.footage.size, picks.size, maxVideos)
        val added = picks.take(taken).map { p ->
            val name = LvRules.cleanName(p.name ?: "").ifEmpty { "video" }
            val size = p.sizeBytes
            LvFootage("lv${++counter}-${p.id}", p.handle, name, size, p.mime, if (size != null && size > maxBytes) LvFootagePhase.TooBig else LvFootagePhase.Checking)
        }
        set(state.copy(footage = state.footage + added, notice = if (left > 0) LvDraftNotice.MaxVideos else null))
        for (f in added) if (f.phase == LvFootagePhase.Checking) {
            readJobs[f.id] = scope.launch {
                val r = try { reader.read(f.handle) } catch (e: CancellationException) { throw e } catch (e: Exception) { null }
                update(f.id) { cur ->
                    when {
                        r == null || r.facts.seconds <= 0.0 -> cur.copy(phase = LvFootagePhase.Unreadable)
                        r.facts.seconds < LvRules.MIN_SOURCE_SECONDS -> cur.copy(phase = LvFootagePhase.TooShort, facts = r.facts, poster = r.poster)
                        else -> cur.copy(phase = LvFootagePhase.Ready, facts = r.facts, poster = r.poster)
                    }
                }
                requote()
            }
        }
        requote()
        return LvAddResult(added.size, left)
    }

    /**
     * R237: videos chosen from My media become footage at once, READY (the library already knows the length, the picture and the sound): no read on the phone, no upload; the quote names the item and the
     * server reads the real numbers. [videos] is the picker's WHOLE selection of videos: ones already here keep their trim, ones no longer chosen go, new ones are added (the room is the plan's
     * total: what does not fit is left out and said). Returns how many were taken and how many left out.
     */
    fun setLibraryVideos(videos: List<MediaPhoto>): LvAddResult {
        val wanted = videos.filter { it.isVideo }.distinctBy { it.id }
        val keep = state.footage.filter { !it.fromLibrary || wanted.any { w -> w.id == it.libraryId } }
        val phone = keep.count { !it.fromLibrary }
        val room = LvComposerRules.room(phone + keep.count { it.fromLibrary }, maxVideos)
        val fresh = wanted.filter { w -> keep.none { it.libraryId == w.id } }
        val taken = fresh.take(room)
        val added = taken.map { v -> footageOf(v) }
        val before = state.footage
        if (added.isEmpty() && keep.size == before.size) return LvAddResult(0, fresh.size - taken.size)   // nothing changed
        set(state.copy(footage = keep + added, notice = if (fresh.size > taken.size) LvDraftNotice.MaxVideos else null))
        requote()
        return LvAddResult(added.size, fresh.size - taken.size)
    }

    private fun footageOf(v: MediaPhoto): LvFootage {
        val secs = v.duration ?: 0.0
        val phase = if (secs < LvRules.MIN_SOURCE_SECONDS) LvFootagePhase.TooShort else if (v.bytes > maxBytes) LvFootagePhase.TooBig else LvFootagePhase.Ready
        val facts = LvFacts(secs, v.w.takeIf { it > 0 }, v.h.takeIf { it > 0 }, null, null, v.hasAudio, v.bytes.takeIf { it > 0 }, null, v.id)
        return LvFootage("lib-${v.id}", "library:${v.id}", v.description?.takeIf { it.isNotBlank() } ?: "video", v.bytes.takeIf { it > 0 }, null, phase, facts, null, null, v.id, v.posterUrl ?: v.thumbUrl, v)
    }

    private fun update(id: String, f: (LvFootage) -> LvFootage) {
        if (state.footage.none { it.id == id }) return
        set(state.copy(footage = state.footage.map { if (it.id == id) f(it) else it }))
    }

    fun remove(id: String) {
        readJobs.remove(id)?.cancel()
        set(state.copy(footage = state.footage.filter { it.id != id }, notice = null))
        requote()
    }

    /** The optional trim of one video; a range that covers the whole video is no trim. Price and plan limit follow the trimmed length (the quote is asked again). */
    fun setTrim(id: String, trim: LvTrim?) {
        val f = state.footage.firstOrNull { it.id == id } ?: return
        val sec = f.seconds
        val eff = if (sec != null) LvRules.effectiveTrim(trim, sec) else trim   // a range over the whole video is no trim (null stays null)
        update(id) { it.copy(trim = eff) }
        requote()
    }

    /** null: Auto. */
    fun setTarget(seconds: Int?) { set(state.copy(targetSeconds = seconds)); requote() }
    fun setLanguage(language: String?) { set(state.copy(language = language?.takeIf { it.isNotBlank() })) }
    fun setMixed(on: Boolean) { set(state.copy(mixedLanguages = on)) }
    fun clearNotice() { if (state.notice != null) set(state.copy(notice = null)) }

    /** A 429 `daily_limit` at Start: the button says when the next one can start. */
    fun noteDaily(e: LvError.DailyLimit) {
        val secs = e.resetsInSeconds ?: return
        set(state.copy(dailyUntilMs = now() + secs * 1000L, dailyLimit = e.limit))
    }

    fun clear() { quoteJob?.cancel(); readJobs.values.forEach { it.cancel() }; readJobs.clear(); set(LvDraftState(language = state.language, mixedLanguages = state.mixedLanguages)) }

    /** The free quote of one video with a range (the Trim screen's price row, "12 credits (24 for the whole video)"). Null when it cannot be had. */
    suspend fun quoteOne(facts: LvFacts): LvQuote? {
        val a = api() ?: return null
        return try { a.quote(listOf(facts), state.targetSeconds) } catch (e: CancellationException) { throw e } catch (e: Exception) { null }
    }

    /** Try again after a failed price (the line under the chips). */
    fun retryQuote() = requote()

    /** The free quote, debounced 400 ms: asked when every chip is read; a trim or a length change moves it after a pause. */
    private fun requote() {
        quoteJob?.cancel()
        val s = state
        val facts = s.readyFootage.mapNotNull { it.quoteFacts() }
        if (!s.any || (facts.isEmpty() && !s.checking)) { if (s.live != LvLive.Idle) set(s.copy(live = LvLive.Idle)); return }
        if (s.checking) { if (s.live != LvLive.Checking) set(s.copy(live = LvLive.Checking)); return }
        val a = api()
        if (a == null) { set(s.copy(live = LvLive.Offline)); return }
        quoteJob = scope.launch {
            set(state.copy(live = LvLive.Checking))
            delay(debounceMs)
            var tries = 0
            while (true) {
                try {
                    val q = a.quote(facts, s.targetSeconds)
                    set(state.copy(live = LvLive.Priced(q)))
                    return@launch
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    val err = LvError.of(e)
                    if (!err.transient || tries >= retryDelaysMs.size) { set(state.copy(live = if (err is LvError.Network) LvLive.Offline else LvLive.Refused(err))); return@launch }
                    delay(retryDelaysMs[tries++])
                }
            }
        }
    }

    /**
     * The request the Create tap saves (everything the runner needs, nothing sent yet): the ready videos with their trim, the brief, the length only when chosen, the language, one new
     * `client_request_id`. The language is sent only when the person chose one (absent: the app's language, from `X-Locale`). Null when there is nothing to send.
     */
    fun toRequest(brief: String, owner: String?): LvRequest? {
        val ready = state.readyFootage
        if (ready.isEmpty()) return null
        val shown = (state.live as? LvLive.Priced)?.quote?.credits
        return LvRequest(
            id = LvStartRequest.newClientRequestId(), createdAt = now(), owner = owner,
            // a My media video has no file on the phone and nothing to upload: its size is not counted in the upload line, and when every video is one the request goes straight to the exact price
            videos = ready.map { LvQueuedVideo(it.id, it.handle.toString(), it.name, if (it.fromLibrary) null else it.sizeBytes, it.facts, it.trim, mime = it.mime, libraryId = it.libraryId) },
            state = if (ready.all { it.fromLibrary }) LvQueueState.Quoting else LvQueueState.Uploading,
            prompt = LvRules.clampBrief(brief).text.trim(), targetSeconds = state.targetSeconds, language = state.language,
            mixedLanguages = state.mixedLanguages, shownCredits = shown,
        )
    }

}
