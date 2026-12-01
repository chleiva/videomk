package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.File
import java.nio.file.Files
import kotlin.coroutines.EmptyCoroutineContext

// R357: the Create tray never holds the same file twice (content identity = size + hash of the first and last 64 KiB). Neutral invented bytes; USD 0.

private fun data(n: Int, seed: Int = 0) = ByteArray(n) { ((it * 31 + seed) % 251).toByte() }
private fun idOf(b: ByteArray) = ContentIdentity.of(b.size.toLong()) { ByteArrayInputStream(b) }

class ContentIdentityTest {
    @Test fun `a copy under another URI or name has the same identity`() {
        val d = data(300_000)
        assertNotNull(idOf(d)); assertEquals(idOf(d), idOf(d.copyOf()))
    }

    @Test fun `another size, another head or another tail is another file`() {
        val d = data(300_000)
        assertNotEquals(idOf(d), idOf(data(300_001)))
        assertNotEquals(idOf(d), idOf(d.copyOf().also { it[10] = (it[10] + 1).toByte() }))
        assertNotEquals(idOf(d), idOf(d.copyOf().also { it[it.size - 5] = (it[it.size - 5] + 1).toByte() }))
    }

    @Test fun `tiny files and files around one chunk are read`() {
        for (n in listOf(1, 10, ContentIdentity.CHUNK - 1, ContentIdentity.CHUNK, ContentIdentity.CHUNK + 1, 2 * ContentIdentity.CHUNK + 7)) assertNotNull("size $n", idOf(data(n)))
    }

    @Test fun `an empty, unknown or unreadable file has no identity and is never a repeat`() {
        assertNull(ContentIdentity.of(0L) { ByteArrayInputStream(ByteArray(0)) })
        assertNull(ContentIdentity.of(null) { ByteArrayInputStream(data(10)) })
        assertNull(ContentIdentity.of(100L) { null })
        assertNull(ContentIdentity.of(100L) { error("boom") })
        assertNull("a stream that ends before the size it promised", ContentIdentity.of(6L * 1024 * 1024 * 1024) { ByteArrayInputStream(data(2048)) })
        val t = TrayIdentities(); t.remember("a", null)
        assertFalse(t.isRepeat(null)); assertFalse(t.isRepeat(null, except = "b"))
    }

    @Test fun `the tray remembers, forgets, counts and only counts what is live`() {
        val t = TrayIdentities()
        t.remember("a", "k1"); t.remember("b", "k2")
        assertTrue(t.isRepeat("k1")); assertFalse(t.isRepeat("k1", except = "a")); assertFalse(t.isRepeat("k3")); assertTrue(t.isRepeat("k3", also = setOf("k3")))
        assertFalse("a removed item no longer counts", t.isRepeat("k1", live = setOf("b")))
        assertEquals(setOf("k2"), t.values(live = setOf("b")))
        t.forget("a"); assertFalse(t.isRepeat("k1"))
        t.skipOne(); t.skipOne(); assertEquals(2, t.skipped)
        t.reset(); assertEquals(0, t.skipped); assertFalse(t.has("b"))
    }
}

@OptIn(ExperimentalCoroutinesApi::class)
class ClipTrayDuplicateTest {
    private lateinit var root: File
    private val seen = mutableListOf<Int>()
    @Before fun setUp() { root = Files.createTempDirectory("dupclips").toFile().resolve("clips") }
    @After fun tearDown() { root.parentFile.deleteRecursively() }

    private class Media : ClipMedia {
        override fun probe(pick: VideoPick) = ClipProbe(18_000, true, 1080, 1920, byteArrayOf(1))
        override fun trim(src: File, dst: File, seconds: Double, keepAudio: Boolean): Boolean { dst.writeBytes(ByteArray(1000)); return true }
        override fun trimFrom(pick: VideoPick, dst: File, seconds: Double, keepAudio: Boolean): Boolean { dst.writeBytes(ByteArray(1000)); return true }
        override fun thumbnail(file: File): ByteArray? = byteArrayOf(9)
    }
    private fun pick(name: String, b: ByteArray) = VideoPick(name, "video/mp4", b.size.toLong(), null) { ByteArrayInputStream(b) }
    private fun ctl(scope: kotlinx.coroutines.CoroutineScope) = ClipController(scope, root, Media(), wait = {}, io = EmptyCoroutineContext).also { it.setCaps(VideoUploadCaps(true, true, false, 9, 9, 9, 150L * 1024 * 1024, 5, listOf("video/mp4"), "https://x.example", null)); it.onDuplicate = { n -> seen += n } }

    @Test fun `the same recording picked twice is one tile and the repeat is counted quietly`() = runTest {
        val c = ctl(this); val d = data(50_000)
        c.addAll(listOf(pick("IMG_1.mp4", d), pick("content-4711.mp4", d.copyOf()))); advanceUntilIdle()
        assertEquals(1, c.entries.size); assertEquals(1, c.duplicatesSkipped); assertEquals(listOf(1), seen)
    }

    @Test fun `two different recordings of the same size are both kept`() = runTest {
        val c = ctl(this)
        c.addAll(listOf(pick("a.mp4", data(50_000, 1)), pick("b.mp4", data(50_000, 2)))); advanceUntilIdle()
        assertEquals(2, c.entries.size); assertEquals(0, c.duplicatesSkipped)
    }

    @Test fun `a batch of three with one repeat keeps two and a second pick of the same file is skipped too`() = runTest {
        val c = ctl(this); val d = data(40_000, 3)
        c.addAll(listOf(pick("1.mp4", d), pick("2.mp4", data(40_000, 4)), pick("3.mp4", d.copyOf()))); advanceUntilIdle()
        assertEquals(2, c.entries.size); assertEquals(1, c.duplicatesSkipped)
        c.addAll(listOf(pick("later.mp4", d.copyOf()))); advanceUntilIdle()
        assertEquals(2, c.entries.size); assertEquals(2, c.duplicatesSkipped); assertEquals(listOf(1, 2), seen)
    }

    @Test fun `a recording held by the other road is also a repeat`() = runTest {
        val c = ctl(this); val d = data(40_000, 5)
        c.otherIdentities = { setOf(idOf(d)!!) }
        c.addAll(listOf(pick("again.mp4", d.copyOf()))); advanceUntilIdle()
        assertTrue(c.entries.isEmpty()); assertEquals(1, c.duplicatesSkipped)
    }

    @Test fun `removing a tile makes that file acceptable again and a send starts the next draft clean`() = runTest {
        val c = ctl(this); val d = data(40_000, 6)
        c.addAll(listOf(pick("1.mp4", d))); advanceUntilIdle()
        c.remove(c.entries[0].id)
        c.addAll(listOf(pick("2.mp4", d.copyOf()))); advanceUntilIdle()
        assertEquals(1, c.entries.size); assertEquals(0, c.duplicatesSkipped)
        c.clearAfterSend(); assertEquals(0, c.duplicatesSkipped); assertTrue(c.knownIdentities().isEmpty())
    }

    @Test fun `a video the phone cannot read is never taken for a repeat`() = runTest {
        val c = ctl(this)
        val broken = VideoPick("x.mp4", "video/mp4", 50_000L, null) { null }
        c.addAll(listOf(broken, VideoPick("y.mp4", "video/mp4", 50_000L, null) { null })); advanceUntilIdle()
        assertEquals(2, c.entries.size); assertEquals(0, c.duplicatesSkipped)
    }
}
