package com.videomk.app

import com.videomk.app.core.ApiError
import com.videomk.app.core.RawSource
import com.videomk.app.core.RawSourceGone
import com.videomk.app.data.OkRawUploader
import kotlinx.coroutines.runBlocking
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import java.io.InputStream
import java.util.concurrent.CopyOnWriteArrayList

/**
 * R286: the owner's "VideoMK opens for 2 seconds and closes, every time". A video waiting in the upload queue whose file is gone (deleted, moved, or the picker's grant lost: Android keeps
 * at most 512 of them) made the part upload throw [RawSourceGone] from inside the OkHttp request body. OkHttp runs that on its own dispatcher thread and, for any exception that is not an
 * IOException, cancels the call and RE-THROWS it there: an uncaught exception on a thread nobody owns, which ends the process. The queue restarts at every launch, so every launch died again.
 * These tests drive the real uploader against a local server, with a source that cannot be read, and fail when an exception escapes on any thread.
 */
class RawSourceGoneCrashTest {
    private lateinit var server: MockWebServer
    private val escaped = CopyOnWriteArrayList<Throwable>()
    private var previous: Thread.UncaughtExceptionHandler? = null

    @Before fun setUp() {
        server = MockWebServer().apply { start() }
        previous = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { _, e -> escaped += e }
    }

    @After fun tearDown() {
        Thread.setDefaultUncaughtExceptionHandler(previous)
        server.close()
    }

    private class Unreadable(private val failure: () -> Throwable) : RawSource {
        override val length = 1_000L
        override fun open(offset: Long): InputStream = throw failure()
    }

    private fun noEscapes() {
        Thread.sleep(300)   // an escaped exception is thrown on the dispatcher thread a moment after the call fails
        assertTrue("an exception escaped on a thread nobody owns (it ends the app): $escaped", escaped.isEmpty())
    }

    @Test fun `a part whose file is gone fails that one upload with RawSourceGone and does not end the process`() {
        server.enqueue(MockResponse.Builder().code(200).build())
        val uploader = OkRawUploader(OkHttpClient())
        try { runBlocking { uploader.putPart(server.url("/part").toString(), Unreadable { RawSourceGone() }, 0, 1_000) { } }; fail("expected RawSourceGone") }
        catch (e: RawSourceGone) { /* the queue marks this one video "file gone" */ }
        noEscapes()
    }

    @Test fun `the presigned post whose file is gone fails with RawSourceGone and does not end the process`() {
        server.enqueue(MockResponse.Builder().code(204).build())
        val uploader = OkRawUploader(OkHttpClient())
        try { runBlocking { uploader.post(server.url("/up").toString(), mapOf("key" to "k"), "video/mp4", Unreadable { RawSourceGone() }) { } }; fail("expected RawSourceGone") }
        catch (e: RawSourceGone) { }
        noEscapes()
    }

    @Test fun `any other failure while the file is read becomes a failed upload, never an escaped exception`() {
        server.enqueue(MockResponse.Builder().code(200).build())
        val uploader = OkRawUploader(OkHttpClient())
        try { runBlocking { uploader.putPart(server.url("/part").toString(), Unreadable { SecurityException("grant revoked") }, 0, 1_000) { } }; fail("expected a failure") }
        catch (e: ApiError) { assertEquals(ApiError.Network, e) }
        noEscapes()
    }

    @Test fun `RawSourceGone is an IOException so OkHttp hands it to the caller`() {
        assertTrue(java.io.IOException::class.java.isAssignableFrom(RawSourceGone::class.java))
    }
}
