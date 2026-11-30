package com.videomk.app

import com.videomk.app.core.ApiError
import com.videomk.app.core.AuthService
import com.videomk.app.core.CreateOptions
import com.videomk.app.core.CreateQueueRunner
import com.videomk.app.core.InMemoryTokenStore
import com.videomk.app.core.MemoryCreateQueueStore
import com.videomk.app.core.PendingVideo
import com.videomk.app.core.QueueStatus
import com.videomk.app.core.Tokens
import com.videomk.app.core.VideoItem
import com.videomk.app.core.VideoStatus
import com.videomk.app.ui.AppViewModel
import com.videomk.app.ui.Phase
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import kotlinx.coroutines.withTimeout
import mockwebserver3.MockWebServer
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.time.Instant

/** R205 on the app side: the Videos card follows the durable queue, survives a "killed" app, and Try again resumes the same saved request. */
@OptIn(ExperimentalCoroutinesApi::class)
class CreateQueueViewModelTest {
    private val mainDispatcher = UnconfinedTestDispatcher()
    private lateinit var backend: FakeBackend
    private lateinit var server: MockWebServer
    private val store = MemoryCreateQueueStore()
    private val signedOut = MutableSharedFlow<Unit>(extraBufferCapacity = 1)
    private val networkBack = MutableSharedFlow<Unit>(extraBufferCapacity = 4)
    private var now = 5_000_000L

    @Before fun setUp() { Dispatchers.setMain(mainDispatcher); backend = FakeBackend(); server = MockWebServer().apply { start() } }
    @After fun tearDown() { Dispatchers.resetMain(); server.close() }

    private fun vm(): AppViewModel {
        val tokens = InMemoryTokenStore().also { it.save(Tokens(fakeJwt(email = "me@example.com"), "a", "r", Instant.now().plusSeconds(3000))) }
        val auth = AuthService(configFor(server), tokens, OkHttpClient())
        val runner = CreateQueueRunner(store, { backend }, { auth.userId }, { now }, io = Dispatchers.Unconfined, replayDelayMillis = 0)
        return AppViewModel(backend, auth, configFor(server), signedOut, clock = { now }, pollMillis = 40, queue = runner, networkBack = networkBack)
    }
    private fun signedIn(): AppViewModel = vm().also { it.start(); runBlocking { withTimeout(5000) { it.state.first { s -> s.phase is Phase.SignedIn } } } }

    @Test fun `with no connection the card says Paused, nothing is lost, and when the connection is back it goes on by itself`() = runBlocking<Unit> {
        val a = signedIn()
        backend.uploadError = ApiError.Network
        a.submitStart("Explain absolutely all the history of the kotisark on these images", CreateOptions(), listOf(byteArrayOf(1), byteArrayOf(2), byteArrayOf(3)), holdMillis = 0)
        val card = a.state.value.pending.single()
        assertEquals(PendingVideo.State.Paused, card.state); assertEquals(3, card.photoCount)
        assertTrue(backend.startCalls.isEmpty()); assertNotNull(store.load(card.id))
        backend.uploadError = null
        networkBack.emit(Unit)   // the phone has a connection again
        assertEquals(1, backend.startCalls.size); assertEquals(3, backend.startCalls.single().third.size)
        assertEquals(card.id, backend.startCalls.single().second)
        assertEquals(PendingVideo.State.Accepted("new-video"), a.state.value.pending.single().state)
    }

    @Test fun `the app is killed with a request half sent so the next start shows the same card and finishes it without sending the photos again`() = runBlocking<Unit> {
        val first = signedIn()
        backend.uploadFailAfter = 2
        first.submitStart("The kotisark, all of it", CreateOptions(), listOf(byteArrayOf(1), byteArrayOf(2), byteArrayOf(3), byteArrayOf(4)), holdMillis = 0)
        assertEquals(2, backend.uploadedPhotos)
        // the process dies here: only `store` (the phone's folder) survives
        backend.uploadFailAfter = null
        val second = signedIn()
        runBlocking { withTimeout(5000) { second.state.first { it.pending.any { p -> p.state is PendingVideo.State.Accepted } } } }   // the saved request comes back by itself and is finished
        val card = second.state.value.pending.single()
        assertEquals("The kotisark, all of it", card.brief); assertEquals(4, card.photoCount)
        // it restarted by itself and finished
        assertEquals(4, backend.uploadedPhotos); assertEquals(1, backend.startCalls.size); assertEquals(card.id, backend.startCalls.single().second)
        assertTrue(second.state.value.pending.single().state is PendingVideo.State.Accepted)
    }

    @Test fun `R293 a server problem shows the countdown on the card and Try now sends the same request at once`() = runBlocking<Unit> {
        val a = signedIn()
        backend.startError = ApiError.Server
        a.submitStart("Explain absolutely all the history of the kotisark", CreateOptions(), holdMillis = 0)
        val card = a.state.value.pending.single()
        assertEquals(PendingVideo.State.Retrying(now + 15_000), card.state)
        assertEquals(1, backend.startCalls.size)
        backend.startError = null
        a.tryNow(card.id)   // no waiting for the 15 seconds
        assertEquals(2, backend.startCalls.size); assertEquals(card.id, backend.startCalls.last().second)
        assertEquals(PendingVideo.State.Accepted("new-video"), a.state.value.pending.single().state)
        a.tryNow(card.id)   // nothing to try on a request the server has: ignored
        assertEquals(2, backend.startCalls.size)
    }

    @Test fun `R293 a request is only retried at once from a card that is counting down`() = runBlocking<Unit> {
        val a = signedIn()
        backend.uploadError = ApiError.Network
        a.submitStart("Explain absolutely all the history of the kotisark", CreateOptions(), listOf(byteArrayOf(1)), holdMillis = 0)
        val card = a.state.value.pending.single()
        assertEquals(PendingVideo.State.Paused, card.state)
        backend.uploadError = null
        a.tryNow(card.id)   // paused for no connection: that has its own rule, Try now is not offered and does nothing
        assertTrue(backend.startCalls.isEmpty())
    }

    @Test fun `once the server lists the video the saved request is forgotten`() = runBlocking<Unit> {
        val a = signedIn()
        backend.videos = listOf(VideoItem("new-video", VideoStatus.Running(VideoStatus.Stage.Starting)))
        a.submitStart("Explain rainbows please", CreateOptions(), holdMillis = 0)
        assertTrue(a.state.value.pending.isEmpty()); assertTrue(store.all().isEmpty())
    }

    @Test fun `a server that keeps failing ends as Couldn't send, and Try again sends the same saved request without sending the photos again`() = runBlocking<Unit> {
        val a = signedIn()
        backend.startError = ApiError.Server
        a.submitStart("A perfectly fine request", CreateOptions(), listOf(byteArrayOf(1), byteArrayOf(2)), holdMillis = 0)
        repeat(com.videomk.app.core.QueueBackoff.MAX_TRIES - 1) { a.retry(a.state.value.pending.single().id) }
        val failed = a.state.value.pending.single().state as PendingVideo.State.Failed
        assertEquals("Couldn't send after 5 tries. Your words and photos are saved.", failed.message)
        val id = a.state.value.pending.single().id
        backend.startError = null
        a.retry(id)
        assertEquals(2, backend.uploadedPhotos); assertEquals(setOf(id), backend.startCalls.map { it.second }.toSet())
        assertTrue(a.state.value.pending.single().state is PendingVideo.State.Accepted)
    }

    @Test fun `removing a waiting request deletes what was saved for it, and undo brings the card back before the time is over`() = runBlocking<Unit> {
        val a = signedIn()
        backend.startError = ApiError.Network
        a.submitStart("Anything at all please", CreateOptions(), listOf(byteArrayOf(1)), holdMillis = 0)
        val id = a.state.value.pending.single().id
        a.removePending(id)
        assertTrue(a.state.value.pending.isEmpty()); assertNotNull("still saved while the undo time runs", store.load(id))
        a.undo.undo()
        assertEquals(id, a.state.value.pending.single().id)
        a.dismissPending(id)
        assertTrue(a.state.value.pending.isEmpty()); assertNull(store.load(id)); assertEquals(0, store.fileCount)
    }

    @Test fun `a request saved by another account stays saved and is not shown or sent`() = runBlocking<Unit> {
        val a = signedIn()
        backend.startError = ApiError.Network
        a.submitStart("Mine only", CreateOptions(), holdMillis = 0)
        val saved = store.all().single()
        store.save(saved.copy(owner = "somebody-else"))
        backend.startError = null; backend.startCalls.clear()
        val b = signedIn()
        Thread.sleep(300)   // (the restore reads the folder on a background thread)
        assertTrue(b.state.value.pending.isEmpty()); assertTrue(backend.startCalls.isEmpty()); assertEquals(QueueStatus.Paused, store.load(saved.id)!!.status)
    }

}
