package com.videomk.app

import com.videomk.app.core.*
import com.videomk.app.ui.AppState
import com.videomk.app.ui.AppViewModel
import com.videomk.app.ui.Phase
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.setMain
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.withTimeout
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import mockwebserver3.MockWebServer
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import java.time.Instant

/** R196 and R199 through the app's view model: the first video is remembered, revealed once, followed by the one-tap second video; a refused retry leaves only Remove. */
@OptIn(ExperimentalCoroutinesApi::class)
class FirstRunViewModelTest {
    private lateinit var backend: FakeBackend
    private lateinit var server: MockWebServer
    private lateinit var store: InMemoryTokenStore
    private lateinit var memory: MemoryFirstRunStore
    private val signedOut = MutableSharedFlow<Unit>(extraBufferCapacity = 1)

    @Before fun setUp() { Dispatchers.setMain(UnconfinedTestDispatcher()); backend = FakeBackend(); server = MockWebServer().apply { start() }; store = InMemoryTokenStore(); memory = MemoryFirstRunStore() }
    @After fun tearDown() { Dispatchers.resetMain(); server.close() }

    private fun vm(): AppViewModel {
        store.save(Tokens(fakeJwt(email = "me@example.com"), "a", "r", Instant.now().plusSeconds(3000)))
        return AppViewModel(backend, AuthService(configFor(server), store, OkHttpClient()), configFor(server), signedOut, pollMillis = 40, firstRun = memory)
    }
    private fun AppViewModel.await(pred: (AppState) -> Boolean) = runBlocking { withTimeout(5000) { state.first(pred) } }
    private fun item(json: String) = VideoItem.fromJson(Json.parseToJsonElement(json).jsonObject)

    @Test fun `the video the server calls the first is remembered and survives a restart`() {
        backend.startedIsFirst = true; backend.newVideoId = "v-first"
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        runBlocking { a.submitStart("Why the sky is blue, in thirty seconds", CreateOptions(minutes = 0.5)) }
        a.await { "v-first" in it.firstVideoIds }
        assertEquals(setOf("v-first"), memory.firstIds())
        assertEquals(setOf("v-first"), vm().state.value.firstVideoIds)   // a new process reads it from the phone
    }

    @Test fun `an ordinary video is never marked as the first`() {
        backend.startedIsFirst = false; backend.newVideoId = "v-2"
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        runBlocking { a.submitStart("Why the sky is blue, in thirty seconds", CreateOptions(minutes = 0.5)) }
        a.await { it.pending.any { p -> p.state is PendingVideo.State.Accepted } }
        assertTrue(a.state.value.firstVideoIds.isEmpty()); assertTrue(memory.firstIds().isEmpty())
    }

    @Test fun `the reveal is marked once and never again`() {
        val a = vm(); a.markRevealed("v1")
        assertEquals(setOf("v1"), a.state.value.revealed); assertEquals(setOf("v1"), memory.revealed())
        assertFalse(FirstRun.shouldReveal(item("""{"video_id":"v1","status":"COMPLETE"}"""), setOf("v1"), a.state.value.revealed))
    }

    @Test fun `the second video is requested from the first and the chip is gone after`() {
        val first = item("""{"video_id":"v1","status":"COMPLETE","duration_s":31}"""); backend.videos = listOf(first)
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }; memory.addFirst("v1")
        var started = false
        a.startSecond(first) { started = true }
        a.await { "v1" in it.secondStarted }
        assertEquals(listOf("v1"), backend.followUpCalls); assertTrue(started); assertEquals(setOf("v1"), memory.secondStarted())
        a.startSecond(first)   // a second tap does nothing
        assertEquals(1, backend.followUpCalls.size)
    }

    @Test fun `a spent first video budget is said in plain words and the chip stays`() {
        val first = item("""{"video_id":"v1","status":"COMPLETE"}"""); backend.videos = listOf(first)
        backend.followUpError = ApiError.FirstVideoBudget("raw text")
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        a.startSecond(first)
        val s = a.await { it.retryNotice != null }
        assertTrue(s.retryNotice!!.startsWith("So many people")); assertFalse(s.retryNotice!!.contains("raw"))
        assertTrue("v1" !in s.secondStarted); assertTrue("v1" !in s.startingSecond)
    }

    @Test fun `a refusal with its own plain sentence is shown as it is`() {
        val first = item("""{"video_id":"v1","status":"COMPLETE"}"""); backend.videos = listOf(first)
        backend.followUpError = ApiError.Plan("free_unavailable", "Free videos are not available right now.")
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        a.startSecond(first)
        assertEquals("Free videos are not available right now.", a.await { it.retryNotice != null }.retryNotice)
    }

    @Test fun `a retry the server refuses with a friendly sentence hides the action`() {
        val v = item("""{"video_id":"v1","status":"FAILED","can_retry":true,"retry_kind":"try_again","title_or_preview":"Bees"}"""); backend.videos = listOf(v)
        backend.retryResult = RetryResult.Refused("not_retryable", "This one can't be sent again.", friendly = true)
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }; runBlocking { a.refresh() }
        assertEquals(FailedCardPresentation.Primary.StartAgain, a.failedCard(v).primary)
        a.tryAgain(v)
        val s = a.await { it.retryNotice != null }
        assertEquals("This one can't be sent again.", s.retryNotice)
        assertEquals(FailedCardPresentation.Primary.Edit, a.failedCard(v, s).primary)   // R257: a refused retry leaves Edit and send again, never a dead card
    }

    @Test fun `a refused continue hides the action too`() {
        val v = item("""{"video_id":"v1","status":"FAILED","can_retry":true,"retry_kind":"continue","resumable":true,"title_or_preview":"Bees"}"""); backend.videos = listOf(v)
        backend.resumeResult = ResumeResult.Refused("not_retryable", "This one stopped for good.", friendly = true)
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }; runBlocking { a.refresh() }
        assertEquals(FailedCardPresentation.Primary.Resume, a.failedCard(v).primary)
        a.resume(v)
        val s = a.await { it.retryNotice != null }
        assertEquals("This one stopped for good.", s.retryNotice); assertEquals(FailedCardPresentation.Primary.Edit, a.failedCard(v, s).primary)   // R257: a refused retry leaves Edit and send again, never a dead card
    }

    @Test fun `an older server's refusal without the sentence keeps the card as it was`() {
        val v = item("""{"video_id":"v1","status":"FAILED","can_retry":true,"title_or_preview":"Bees"}"""); backend.videos = listOf(v)
        backend.retryResult = RetryResult.Refused("not_failed", "It is running.")
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }; runBlocking { a.refresh() }
        a.tryAgain(v)
        val s = a.await { it.retryNotice != null }
        assertTrue(s.retryRefused.isEmpty()); assertEquals(FailedCardPresentation.Primary.StartAgain, a.failedCard(v, s).primary)
    }
}
