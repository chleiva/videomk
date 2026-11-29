package com.videomk.app

import com.videomk.app.core.*
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** R228 slice A: the durable request and its state machine. Kill and restart at each state; a duplicate Start; a changed price; a short balance after the upload; several videos in a row. */
class LongVideoQueueTest {
    @get:Rule val tmp = TemporaryFolder()

    private fun video(id: String, upload: String? = null, trim: LvTrim? = null) = LvQueuedVideo(id, "content://media/$id", "$id.mp4", 695_000_000L, LvFacts(7200.0, 1920, 1080, "h264", null, true, 695_000_000L), trim, upload)
    private fun request(videos: List<LvQueuedVideo> = listOf(video("a")), shown: Int? = 24, state: LvQueueState = LvQueueState.Uploading, wifiOnly: Boolean = false) =
        LvRequest("lv-11111111-2222-3333-4444-555555555555", 1_000L, "me@example.com", videos, "The key decisions", null, null, false, shown, state, wifiOnly = wifiOnly)

    private fun run(r: LvRequest, vararg events: LvQueueEvent): LvRequest = events.fold(r) { acc, e -> LvQueueMachine.next(acc, e) }

    @Test fun `a request survives a restart exactly (the file keeps every field)`() {
        val store = FileLvRequestStore(tmp.newFolder("q"))
        val r = request(listOf(video("a", "u1.mp4", LvTrim(1200.0, 4800.0)), video("b")), shown = 34).copy(targetSeconds = 300, language = "es", mixedLanguages = true, jobId = null, wifiOnly = true)
        store.save(r)
        assertEquals(listOf(r), FileLvRequestStore(java.io.File(tmp.root, "q")).all())
        assertEquals("LongVideoRequest", LvRequest.TYPE)
        store.save(r.copy(state = LvQueueState.Starting)); assertEquals(1, store.all().size); assertEquals(LvQueueState.Starting, store.all().single().state)
        store.delete(r.id); assertTrue(store.all().isEmpty())
    }

    @Test fun `a damaged file or another entry type is skipped, never a crash`() {
        val dir = tmp.newFolder("q2"); java.io.File(dir, "bad.json").writeText("{ not json"); java.io.File(dir, "other.json").writeText("""{"type":"CreateRequest","id":"x"}""")
        val store = FileLvRequestStore(dir); store.save(request())
        assertEquals(1, store.all().size)
    }

    @Test fun `uploads then the quote then Start - the happy path, in order`() {
        var r = request()
        r = run(r, LvQueueEvent.VideoUploaded("a", "u1.mp4"))
        assertEquals(LvQueueState.Quoting, r.state); assertEquals("u1.mp4", r.videos.single().uploadId); assertTrue(r.allUploaded)
        r = run(r, LvQueueEvent.Quoted(24, true)); assertEquals(LvQueueState.Starting, r.state)
        r = run(r, LvQueueEvent.StartAccepted("job-1")); assertEquals(LvQueueState.Started, r.state); assertEquals("job-1", r.jobId)
        assertFalse(LvQueueMachine.active(r))
    }

    @Test fun `several videos upload one after another and the quote waits for the last`() {
        var r = request(listOf(video("a"), video("b"), video("c")), shown = 58)
        r = run(r, LvQueueEvent.VideoUploaded("a", "u1")); assertEquals(LvQueueState.Uploading, r.state)
        r = run(r, LvQueueEvent.VideoUploaded("b", "u2")); assertEquals(LvQueueState.Uploading, r.state); assertFalse(r.allUploaded)
        r = run(r, LvQueueEvent.VideoUploaded("c", "u3")); assertEquals(LvQueueState.Quoting, r.state)
        assertEquals(listOf("u1", "u2", "u3"), r.startRequest().videos.map { it.uploadId })
    }

    @Test fun `a different exact price asks the person again, the same price goes on`() {
        val quoting = request(listOf(video("a", "u1")), state = LvQueueState.Quoting)
        assertEquals(LvQueueState.Starting, run(quoting, LvQueueEvent.Quoted(24, true)).state)
        val changed = run(quoting, LvQueueEvent.Quoted(25, true))
        assertEquals(LvQueueState.PriceChanged, changed.state); assertEquals(25, changed.newCredits); assertEquals("the shown price is kept until the person agrees", 24, changed.shownCredits)
        val agreed = run(changed, LvQueueEvent.PriceAccepted)
        assertEquals(LvQueueState.Starting, agreed.state); assertEquals(25, agreed.shownCredits); assertNull(agreed.newCredits)
        val stopped = run(changed, LvQueueEvent.PriceDeclined)
        assertEquals(LvQueueState.Failed, stopped.state); assertEquals("stopped", stopped.failureCode)
    }

    @Test fun `over the plan limit with the real length ends it for the person to trim, the upload stays with the file`() {
        val r = run(request(listOf(video("a", "u1")), state = LvQueueState.Quoting), LvQueueEvent.Quoted(24, false))
        assertEquals(LvQueueState.Failed, r.state); assertEquals("plan_limit", r.failureCode); assertEquals("u1", r.videos.single().uploadId)
    }

    @Test fun `a short balance after the upload keeps the upload and waits, adding credits starts it`() {
        val starting = request(listOf(video("a", "u1")), state = LvQueueState.Starting)
        val short = run(starting, LvQueueEvent.StartRefused(LvError.InsufficientCredits(10, 24, "This needs 24 credits and you have 10.")))
        assertEquals(LvQueueState.WaitingCredits, short.state); assertEquals("insufficient_credits", short.failureCode); assertEquals("This needs 24 credits and you have 10.", short.failureMessage); assertEquals("u1", short.videos.single().uploadId)
        assertEquals(LvQueueState.WaitingCredits, run(short, LvQueueEvent.WifiBack).state)
        val again = run(short, LvQueueEvent.CreditsAdded); assertEquals(LvQueueState.Starting, again.state); assertNull(again.failureCode)
        assertEquals(LvQueueState.WaitingCredits, run(starting, LvQueueEvent.StartRefused(LvError.FreeNotAvailable(5, 24, "x"))).state)
    }

    @Test fun `a connection problem or a server hiccup at Start keeps Starting (same id again), a rule refusal ends it`() {
        val starting = request(listOf(video("a", "u1")), state = LvQueueState.Starting)
        assertEquals(LvQueueState.Starting, run(starting, LvQueueEvent.StartRefused(LvError.Network)).state)
        assertEquals(LvQueueState.Starting, run(starting, LvQueueEvent.StartRefused(LvError.Server())).state)
        assertEquals(LvQueueState.Starting, run(starting, LvQueueEvent.StartRefused(LvError.StillSettling(null))).state)
        val daily = run(starting, LvQueueEvent.StartRefused(LvError.DailyLimit(2, "free", null, 100, "x")))
        assertEquals(LvQueueState.Failed, daily.state); assertEquals("daily_limit", daily.failureCode)
        assertEquals("account_paused", run(starting, LvQueueEvent.StartRefused(LvError.AccountPaused("paused"))).failureCode)
        assertEquals("plan_no_long_video", run(starting, LvQueueEvent.StartRefused(LvError.PlanNoLongVideo("pro", null))).failureCode)
        assertEquals("the same request id is used by every retry", starting.id, run(starting, LvQueueEvent.StartRefused(LvError.Network)).startRequest().clientRequestId)
    }

    @Test fun `a duplicate answer or a restart after Start never starts a second job`() {
        val started = run(request(listOf(video("a", "u1")), state = LvQueueState.Starting), LvQueueEvent.StartAccepted("job-1"))
        val twice = run(started, LvQueueEvent.StartAccepted("job-2"))
        assertEquals("job-1", twice.jobId); assertEquals(LvQueueState.Started, twice.state)
        assertEquals(started, run(started, LvQueueEvent.Restarted)); assertEquals(started, run(started, LvQueueEvent.Stopped)); assertEquals(started, run(started, LvQueueEvent.PriceDeclined))
        assertEquals("a refusal after Start changes nothing", started, run(started, LvQueueEvent.StartRefused(LvError.AccountPaused(null))))
        assertEquals("no state asks for the runner after Start", false, LvQueueMachine.active(started))
    }

    @Test fun `a kill at each state continues from the saved state with the same id`() {
        val store = FileLvRequestStore(tmp.newFolder("q3"))
        var r = request(listOf(video("a")), wifiOnly = true)
        for (e in listOf<LvQueueEvent>(LvQueueEvent.WifiLost, LvQueueEvent.WifiBack, LvQueueEvent.VideoUploaded("a", "u1"), LvQueueEvent.Quoted(24, true), LvQueueEvent.StartAccepted("job-9"))) {
            r = LvQueueMachine.next(r, e); store.save(r)
            val reread = FileLvRequestStore(java.io.File(tmp.root, "q3")).all().single()   // the app was killed and restarted here
            assertEquals(r, reread); assertEquals(r.id, reread.id)
            assertEquals("a restart changes nothing by itself", reread, LvQueueMachine.next(reread, LvQueueEvent.Restarted))
        }
        assertEquals(LvQueueState.Started, r.state)
    }

    @Test fun `the Wi-Fi hold only applies to a request that asked for Wi-Fi`() {
        val up = request(wifiOnly = true)
        val held = run(up, LvQueueEvent.WifiLost); assertEquals(LvQueueState.WaitingWifi, held.state)
        assertEquals(LvQueueState.Uploading, run(held, LvQueueEvent.WifiBack).state)
        assertEquals("a request that did not ask for Wi-Fi keeps uploading", LvQueueState.Uploading, run(request(wifiOnly = false), LvQueueEvent.WifiLost).state)
        assertEquals("an upload that ends while held still moves on", LvQueueState.Quoting, run(held, LvQueueEvent.VideoUploaded("a", "u1")).state)
    }

    @Test fun `the Start body of a saved request carries the brief, the trim, the length and the language`() {
        val r = request(listOf(video("a", "u1", LvTrim(1200.0, 4800.0)))).copy(targetSeconds = 180, language = "es", mixedLanguages = true)
        val s = r.startRequest()
        assertEquals("u1", s.videos.single().uploadId); assertEquals(LvTrim(1200.0, 4800.0), s.videos.single().trim); assertEquals("a.mp4", s.videos.single().name)
        assertEquals("The key decisions", s.prompt); assertEquals(180, s.targetSeconds); assertEquals("es", s.language); assertTrue(s.mixedLanguages); assertEquals(r.id, s.clientRequestId)
    }
}
