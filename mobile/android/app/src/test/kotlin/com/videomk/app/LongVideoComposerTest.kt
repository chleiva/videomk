package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.currentTime
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import java.time.ZoneId

/** R228 slice B: what Create means when a video is attached, driven by a fake phone reader and a fake API (no network, no spend). */
@OptIn(ExperimentalCoroutinesApi::class)
class LongVideoComposerTest {
    private val cases = LvFixtures.obj("cases.json")["composer"]!!.jsonObject
    @Before fun english() { Txt.provider = JvmStringProvider("en") }

    private val proCaps = LvCaps.fromJson(LvFixtures.obj("caps_pro_available.json")["long_video"]!!.jsonObject)!!
    private val maxCaps = LvCaps.fromJson(LvFixtures.obj("caps_max_trim.json")["long_video"]!!.jsonObject)!!
    private val zone = ZoneId.of("UTC")
    private fun name(p: String?) = p?.replaceFirstChar { it.uppercase() }

    // ---- the rules

    @Test fun `video wins over photos, the 5th video is refused and the pills are hidden`() {
        for (r in cases["take"]!!.jsonArray.map { it.jsonArray }) {
            val (taken, left) = LvComposerRules.take(r[0].jsonPrimitive.content.toInt(), r[1].jsonPrimitive.content.toInt(), r[2].jsonPrimitive.content.toInt())
            assertEquals("take $r", r[3].jsonArray[0].jsonPrimitive.content.toInt(), taken); assertEquals(r[3].jsonArray[1].jsonPrimitive.content.toInt(), left)
        }
        for (r in cases["mode"]!!.jsonArray.map { it.jsonArray }) assertEquals(r[2].jsonPrimitive.content, LvComposerRules.mode(r[0].jsonPrimitive.content.toInt(), r[1].jsonPrimitive.content.toInt()).name)
        for (r in cases["photos_sent"]!!.jsonArray.map { it.jsonArray }) assertEquals(r[1].jsonPrimitive.content.toBoolean(), LvComposerRules.photosSent(r[0].jsonPrimitive.content.toInt()))
        for (r in cases["hide_pills"]!!.jsonArray.map { it.jsonArray }) assertEquals(r[1].jsonPrimitive.content.toBoolean(), LvComposerRules.hidePills(r[0].jsonPrimitive.content.toInt()))
        for (r in cases["brief_ok"]!!.jsonArray.map { it.jsonArray }) assertEquals("brief ${r[0]}", r[2].jsonPrimitive.content.toBoolean(), LvComposerRules.briefOk(r[0].jsonPrimitive.content, r[1].jsonPrimitive.content.toInt()))
        assertTrue(LvComposerRules.photosAside(1, 2)); assertFalse(LvComposerRules.photosAside(0, 2)); assertFalse(LvComposerRules.photosAside(1, 0))
        assertEquals(4, cases["max_videos"]!!.jsonPrimitive.content.toInt()); assertEquals(4, proCaps.maxVideos)
    }

    private fun ready(id: String, seconds: Double, trim: LvTrim? = null, audio: Boolean = true) = LvFootage(id, id, "$id.mp4", 695_000_000L, "video/mp4", LvFootagePhase.Ready, LvFacts(seconds, 1920, 1080, "h264", null, audio), null, trim)
    private fun state(vararg f: LvFootage, live: LvLive = LvLive.Idle, target: Int? = null, until: Long? = null) = LvDraftState(f.toList(), target, null, false, live, until, null, null)
    private fun priced(q: String) = LvLive.Priced(LvQuote.fromJson(LvFixtures.obj(q)))

    @Test fun `the Create button follows the draft - checking, price, trim, over the limit, daily limit, credits`() {
        fun cta(d: LvDraftState, caps: LvCaps = proCaps, trimOn: Boolean = false, now: Long = 0) = LvComposerRules.cta(d, caps, now, zone, trimOn, ::name)
        assertEquals(LvCta.NoFootage, cta(state()))
        assertEquals("a chip still being read: Create without a price", LvCta.Checking, cta(state(LvFootage("a", "a", "a.mp4", 1, null, LvFootagePhase.Checking))))
        assertEquals(LvCta.Checking, cta(state(ready("a", 7200.0), live = LvLive.Checking), caps = maxCaps))
        assertEquals("24 credits on the button, from the quote", LvCta.Create(24), cta(state(ready("a", 7200.0), live = priced("quote_max_2h.json")), caps = maxCaps))
        assertEquals("offline: allowed, no price", LvCta.Create(null), cta(state(ready("a", 1800.0), live = LvLive.Offline)))
        assertEquals(LvCta.OverLimit, cta(state(ready("a", 7200.0), live = priced("quote_pro_over_limit.json"))))
        assertEquals("over the limit and the server can trim: Trim the video, no dead end", LvCta.TrimTheVideo, cta(state(ready("a", 7200.0), live = priced("quote_pro_over_limit.json")), trimOn = true))
        assertEquals("the phone knows the length before the quote answers", LvCta.OverLimit, cta(state(ready("a", 7200.0), live = LvLive.Checking)))
        assertEquals("a trim inside the limit makes it fine again", LvCta.Create(7), cta(state(ready("a", 7200.0, LvTrim(0.0, 1816.0)), live = priced("quote_30_16.json")), trimOn = true))
        assertEquals(LvCta.NeedCredits(24, 10), cta(state(ready("a", 7200.0), live = priced("quote_balance_short.json")), caps = maxCaps))
        assertEquals("daily limit first: disabled with the time", LvCta.Daily("01:00"), cta(state(ready("a", 600.0), live = priced("quote_30_16.json"), until = 3_600_000L), now = 0))
        assertEquals("after the time it is available again", LvCta.Create(7), cta(state(ready("a", 600.0), live = priced("quote_30_16.json"), until = 3_600_000L), now = 3_600_001L))
        assertEquals(LvCta.Disabled, cta(state(ready("a", 600.0), live = LvLive.Refused(LvError.PlanNoLongVideo("pro", "x")))))
        assertEquals(LvCta.NoFootage, cta(state(LvFootage("a", "a", "a.mp4", 1, null, LvFootagePhase.Unreadable))))
    }

    @Test fun `the over limit note says the video, the plan, the limit rounded down and the top plan`() {
        val d = state(ready("a", 7200.0), live = priced("quote_pro_over_limit.json"))
        val n = LvComposerRules.over(d, proCaps, ::name, trimAvailable = true)!!
        assertEquals("2 h 0 min", n.len); assertEquals("Pro", n.plan); assertEquals("31 min", n.max); assertEquals("2 h 3 min", n.top); assertEquals("Max", n.topPlan); assertTrue(n.canTrim)
        assertFalse(LvComposerRules.over(d, proCaps, ::name, trimAvailable = false)!!.canTrim)
        val onMax = LvComposerRules.over(state(ready("a", 7600.0), live = LvLive.Checking), maxCaps, ::name, true)!!
        assertEquals("2 h 3 min", onMax.max); assertNull("on the top plan there is no plan to see", onMax.top); assertEquals("2 h 7 min", onMax.len)
        assertNull(LvComposerRules.over(state(ready("a", 1800.0), live = priced("quote_30_16.json")), proCaps, ::name, false))
    }

    @Test fun `the notes - offline, the daily limit with its time, the server's own sentences, credits, locked`() {
        fun notes(d: LvDraftState, now: Long = 0) = LvComposerRules.notes(d, proCaps, now, zone, false, ::name)
        assertEquals(listOf<LvNote>(LvNote.Offline), notes(state(ready("a", 600.0), live = LvLive.Offline)))
        assertEquals(listOf<LvNote>(LvNote.Daily("01:00", null)), notes(state(ready("a", 600.0), live = priced("quote_30_16.json"), until = 3_600_000L)))
        assertEquals(listOf<LvNote>(LvNote.Locked("Pro", "x")), notes(state(ready("a", 600.0), live = LvLive.Refused(LvError.PlanNoLongVideo("pro", "x")))))
        assertEquals(listOf<LvNote>(LvNote.Server("Video creation is paused on your account for now. Please try again later.")), notes(state(ready("a", 600.0), live = LvLive.Refused(LvError.AccountPaused("Video creation is paused on your account for now. Please try again later.")))))
        assertEquals(listOf<LvNote>(LvNote.Problem(CapsProblem.Server)), notes(state(ready("a", 600.0), live = LvLive.Refused(LvError.Server()))))
        assertEquals(listOf<LvNote>(LvNote.NeedCredits(24, 10)), LvComposerRules.notes(state(ready("a", 7200.0), live = priced("quote_balance_short.json")), maxCaps, 0, zone, false, ::name))
        assertTrue("R237: a short video has no note at all", LvComposerRules.chipNotes(ready("a", 20.0)).isEmpty())
        assertEquals(LvNote.NoSound, LvComposerRules.chipNotes(ready("a", 600.0, audio = false)).single())
        assertTrue(LvComposerRules.chipNotes(ready("a", 600.0)).isEmpty())
    }

    @Test fun `the length chip says what Auto makes, from the longest video`() {
        assertEquals(300.0, LvComposerRules.autoChipSeconds(listOf(ready("a", 7200.0), ready("b", 600.0)))!!, 0.0)
        assertEquals("a trimmed video is priced and made by its trimmed length", 120.0, LvComposerRules.autoChipSeconds(listOf(ready("a", 7200.0, LvTrim(0.0, 1200.0))))!!, 0.0)
        assertNull(LvComposerRules.autoChipSeconds(emptyList()))
    }

    // ---- the draft with a fake phone and a fake API

    private class FakeReader(val reads: MutableMap<String, LvRead?>) : LvMediaReader {
        val asked = mutableListOf<String>()
        override suspend fun read(handle: Any): LvRead? { asked += handle.toString(); return reads[handle.toString()] }
    }

    private class FakeApi(val answer: (List<LvFacts>, Int?) -> LvQuote) : LongVideoApi by NoApiForDraft {
        val quotes = mutableListOf<Pair<List<LvFacts>, Int?>>()
        var failWith: Throwable? = null
        override suspend fun quote(videos: List<LvFacts>, targetSeconds: Int?): LvQuote { quotes += videos to targetSeconds; failWith?.let { throw it }; return answer(videos, targetSeconds) }
    }

    private object NoApiForDraft : LongVideoApi {
        override suspend fun quote(videos: List<LvFacts>, targetSeconds: Int?) = error("no")
        override suspend fun quoteUploaded(videos: List<LvQuoteUpload>, targetSeconds: Int?) = error("no")
        override suspend fun uploadSlot(sizeBytes: Long, contentType: String, multipart: Boolean) = error("no")
        override suspend fun partUrls(uploadId: String, partNumbers: List<Int>) = error("no")
        override suspend fun completeUpload(uploadId: String, parts: List<LvDonePart>) = error("no")
        override suspend fun start(request: LvStartRequest) = error("no")
        override suspend fun job(id: String) = error("no")
        override suspend fun list(limit: Int, cursor: String?) = error("no")
        override suspend fun cancel(id: String, deleteOriginals: Boolean) = error("no")
        override suspend fun resume(id: String) = error("no")
    }

    /** The server's price rule on the fake side: 1 credit per started 5 minutes of each video, at least 1. */
    private fun price(f: List<LvFacts>, p50: Int = 260, p90: Int = 390): LvQuote {
        val rows = f.map { v -> val m = v.billedSeconds / 60.0; LvQuoteVideo(m, maxOf(1, Math.ceil(m / 5.0 - 1e-9).toInt()), null) }
        val over = f.any { it.billedSeconds / 60.0 > 31.5 }
        return LvQuote(rows.sumOf { it.credits }, rows, !over, if (over) listOf("too long") else emptyList(), "pro", 30.0, 31.5, 60, false, true, p50, p90, null, false)
    }

    private fun pick(id: String) = LvPick(id, id, "$id.mp4", 695_000_000L, "video/mp4")
    private fun TestScope.draft(reader: FakeReader, api: FakeApi?, caps: LvCaps? = proCaps, states: MutableList<LvDraftState> = mutableListOf(), retry: List<Long> = listOf(2_000L, 5_000L, 12_000L)) =
        LongVideoDraft(this, reader, { api }, { caps }, { states += it }, now = { currentTime }, retryDelaysMs = retry)

    @Test fun `a picked video becomes a chip at once, is read on the phone, then priced after the debounce`() = runTest {
        val reader = FakeReader(mutableMapOf("a" to LvRead(LvFacts(7200.0, 1920, 1080, "h264", null, true), null)))
        val api = FakeApi { f, _ -> price(f) }
        val d = draft(reader, api, maxCaps)
        val res = d.add(listOf(pick("a")))
        assertEquals(LvAddResult(1, 0), res)
        assertEquals(LvFootagePhase.Checking, d.state.footage.single().phase); assertEquals(LvLive.Checking, d.state.live); assertEquals("a.mp4", d.state.footage.single().name)
        runCurrent()
        assertEquals(LvFootagePhase.Ready, d.state.footage.single().phase); assertEquals(7200.0, d.state.footage.single().seconds!!, 0.0)
        assertTrue("the quote waits for a pause", api.quotes.isEmpty())
        advanceTimeBy(LvRules.DEBOUNCE_MS - 1); runCurrent(); assertTrue(api.quotes.isEmpty())
        advanceTimeBy(1); runCurrent()
        assertEquals(1, api.quotes.size); assertEquals(24, (d.state.live as LvLive.Priced).quote.credits)
        assertEquals("the whole video is the footage (no 5 s)", 7200.0, api.quotes.single().first.single().seconds, 0.0)
    }

    @Test fun `a trim moves the price after a pause and a full-length trim is no trim`() = runTest {
        val reader = FakeReader(mutableMapOf("a" to LvRead(LvFacts(7200.0), null)))
        val api = FakeApi { f, _ -> price(f) }
        val d = draft(reader, api, maxCaps); d.add(listOf(pick("a"))); advanceUntilIdle()
        val id = d.state.footage.single().id
        assertEquals(24, (d.state.live as LvLive.Priced).quote.credits)
        d.setTrim(id, LvTrim(1200.0, 4800.0)); advanceUntilIdle()
        assertEquals("12 credits: 60 minutes", 12, (d.state.live as LvLive.Priced).quote.credits); assertEquals(60.0, api.quotes.last().first.single().billedSeconds / 60.0, 1e-9); assertNotNull(api.quotes.last().first.single().trim)
        d.setTrim(id, LvTrim(1200.0, 4800.0)); d.setTrim(id, LvTrim(1210.0, 4800.0)); d.setTrim(id, LvTrim(1220.0, 4800.0)); advanceUntilIdle()
        val n = api.quotes.size
        d.setTrim(id, LvTrim(0.0, 7200.0)); advanceUntilIdle()
        assertNull("the whole range is no trim", d.state.footage.single().trim); assertEquals(24, (d.state.live as LvLive.Priced).quote.credits); assertEquals(n + 1, api.quotes.size)
    }

    @Test fun `quick changes ask the quote once, with the last value`() = runTest {
        val reader = FakeReader(mutableMapOf("a" to LvRead(LvFacts(7200.0), null)))
        val api = FakeApi { f, _ -> price(f) }
        val d = draft(reader, api, maxCaps); d.add(listOf(pick("a"))); advanceUntilIdle()
        val before = api.quotes.size; val id = d.state.footage.single().id
        for (s in listOf(100.0, 200.0, 300.0, 400.0)) { d.setTrim(id, LvTrim(s, 4800.0)); advanceTimeBy(100); runCurrent() }
        advanceUntilIdle()
        assertEquals(1, api.quotes.size - before); assertEquals(400.0, api.quotes.last().first.single().trim!!.startS, 0.0)
    }

    @Test fun `the length chip is Auto until chosen, then target_seconds goes with the quote and the request`() = runTest {
        val reader = FakeReader(mutableMapOf("a" to LvRead(LvFacts(1800.0), null)))
        val api = FakeApi { f, _ -> price(f) }
        val d = draft(reader, api); d.add(listOf(pick("a"))); advanceUntilIdle()
        assertNull(api.quotes.last().second); assertNull(d.toRequest("", null)!!.targetSeconds)
        d.setTarget(180); advanceUntilIdle()
        assertEquals(180, api.quotes.last().second); assertEquals(180, d.toRequest("", null)!!.targetSeconds)
        d.setTarget(null); advanceUntilIdle(); assertNull(api.quotes.last().second)
    }

    @Test fun `up to 4 videos, the 5th is refused with a notice, and a removal frees a place`() = runTest {
        val reads = (1..6).associate { "v$it" to LvRead(LvFacts(600.0), null) }.toMutableMap<String, LvRead?>()
        val api = FakeApi { f, _ -> price(f) }
        val d = draft(FakeReader(reads), api)
        assertEquals(LvAddResult(4, 1), d.add((1..5).map { pick("v$it") }))
        assertEquals(4, d.state.footage.size); assertEquals(LvDraftNotice.MaxVideos, d.state.notice)
        advanceUntilIdle()
        assertEquals("total = the sum of the quote's videos", 8, (d.state.live as LvLive.Priced).quote.credits)
        assertEquals(LvAddResult(0, 1), d.add(listOf(pick("v6"))))
        d.remove(d.state.footage.first().id); assertNull(d.state.notice); advanceUntilIdle()
        assertEquals(LvAddResult(1, 0), d.add(listOf(pick("v6")))); assertEquals(4, d.state.footage.size)
    }

    @Test fun `a file over 20 GB is refused at once and one the phone cannot read says so`() = runTest {
        val reader = FakeReader(mutableMapOf("ok" to LvRead(LvFacts(600.0), null), "bad" to null, "tiny" to LvRead(LvFacts(0.6), null)))
        val d = draft(reader, FakeApi { f, _ -> price(f) })
        d.add(listOf(LvPick("big", "big", "big.mp4", 21_000_000_000L, "video/mp4"), pick("bad"), pick("tiny"), pick("ok"))); advanceUntilIdle()
        assertEquals(listOf(LvFootagePhase.TooBig, LvFootagePhase.Unreadable, LvFootagePhase.TooShort, LvFootagePhase.Ready), d.state.footage.map { it.phase })
        assertFalse("a refused file is never read", "big" in reader.asked)
        assertEquals("only the readable video is priced", 1, (d.state.live as LvLive.Priced).quote.videos.size)
        assertEquals(1, d.toRequest("x", "me")!!.videos.size)
    }

    @Test fun `no answer means offline (Create allowed), a server problem is retried 2, 5 and 12 s and then shown with Try again`() = runTest {
        val reader = FakeReader(mutableMapOf("a" to LvRead(LvFacts(600.0), null)))
        val api = FakeApi { f, _ -> price(f) }; api.failWith = LvException(LvError.Network)
        val d = draft(reader, api); d.add(listOf(pick("a"))); advanceUntilIdle()
        assertEquals(LvLive.Offline, d.state.live); assertEquals(LvCta.Create(null), LvComposerRules.cta(d.state, proCaps, 0, zone, false, ::name))
        api.failWith = LvException(LvError.Server()); val before = api.quotes.size
        d.retryQuote(); advanceUntilIdle()
        assertEquals("one try and three retries", before + 4, api.quotes.size); assertTrue((d.state.live as LvLive.Refused).error is LvError.Server)
        api.failWith = null; d.retryQuote(); advanceUntilIdle(); assertTrue(d.state.live is LvLive.Priced)
        val noApi = draft(reader, null); noApi.add(listOf(pick("a"))); advanceUntilIdle(); assertEquals(LvLive.Offline, noApi.state.live)
    }

    @Test fun `a rule refusal of the quote is shown as it is, never retried`() = runTest {
        val reader = FakeReader(mutableMapOf("a" to LvRead(LvFacts(600.0), null)))
        val api = FakeApi { f, _ -> price(f) }; api.failWith = LvException(LvError.PlanNoLongVideo("pro", "Pro includes them."))
        val d = draft(reader, api); d.add(listOf(pick("a"))); advanceUntilIdle()
        assertEquals(1, api.quotes.size); assertTrue((d.state.live as LvLive.Refused).error is LvError.PlanNoLongVideo)
    }

    @Test fun `the daily limit of a refused Start disables Create until the time and says it`() = runTest {
        val reader = FakeReader(mutableMapOf("a" to LvRead(LvFacts(600.0), null)))
        val d = draft(reader, FakeApi { f, _ -> price(f) }); d.add(listOf(pick("a"))); advanceUntilIdle()
        d.noteDaily(LvError.DailyLimit(30, "max", "2026-11-30T00:00:00Z", 3600, "x"))
        val c = LvComposerRules.cta(d.state, proCaps, currentTime, zone, false, ::name)
        assertEquals(LvCta.Daily("01:00"), c)   // virtual time starts at 0 = 00:00 UTC; 3600 s later is 01:00
        assertEquals(LvNote.Daily("01:00", 30), LvComposerRules.notes(d.state, proCaps, currentTime, zone, false, ::name).first())
        d.noteDaily(LvError.DailyLimit(30, "max", null, null, null)); assertEquals("no time, no change", c, LvComposerRules.cta(d.state, proCaps, currentTime, zone, false, ::name))
    }

    @Test fun `the Create tap saves one request with the whole brief, the trim, the id and nothing from photos`() = runTest {
        val reader = FakeReader(mutableMapOf("a" to LvRead(LvFacts(7200.0, 1920, 1080, "h264", null, true), null)))
        val d = draft(reader, FakeApi { f, _ -> price(f) }, maxCaps); d.add(listOf(pick("a"))); advanceUntilIdle()
        d.setTrim(d.state.footage.single().id, LvTrim(1200.0, 4800.0)); d.setLanguage("es"); d.setMixed(true); advanceUntilIdle()
        val r = d.toRequest("  The key decisions ", "me@example.com")!!
        assertEquals("The key decisions", r.prompt); assertEquals(12, r.shownCredits); assertEquals("es", r.language); assertTrue(r.mixedLanguages); assertEquals(LvTrim(1200.0, 4800.0), r.videos.single().trim); assertEquals("me@example.com", r.owner)
        assertTrue(LvStartRequest.validId(r.id)); assertEquals(LvQueueState.Uploading, r.state); assertEquals("a.mp4", r.videos.single().name)
        assertFalse("the saved request has no photo field at all", r.toJson().keys.any { it.contains("photo") })
        assertNotEquals(r.id, d.toRequest("x", null)!!.id)
        d.clear(); assertTrue(d.state.footage.isEmpty()); assertNull(d.toRequest("x", null)); assertEquals(LvLive.Idle, d.state.live)
    }

    @Test fun `the one-off Trim price asks for one video with its range`() = runTest {
        val api = FakeApi { f, _ -> price(f) }
        val d = draft(FakeReader(mutableMapOf()), api, maxCaps)
        assertEquals(12, d.quoteOne(LvFacts(7200.0, trim = LvTrim(1200.0, 4800.0)))!!.credits)
        api.failWith = LvException(LvError.Network); assertNull(d.quoteOne(LvFacts(7200.0)))
        assertNull(draft(FakeReader(mutableMapOf()), null).quoteOne(LvFacts(7200.0)))
    }
}
