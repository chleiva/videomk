package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import mockwebserver3.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.File
import java.nio.file.Files
import kotlin.coroutines.EmptyCoroutineContext

private fun capsJson(extra: String = "") = Json.parseToJsonElement("""{"aspects":[{"id":"16:9","ready":true}],"resolutions":[{"id":"1080p"}],"video_upload":{"enabled":true,"available":true,"paused":false,"clips_per_day":3,"clips_left_today":3,"clips_per_video":2,"max_bytes":26214400,"used_seconds":5,"formats":["video/mp4","video/quicktime","video/webm"],"api_url":"https://nct71w0g7b.execute-api.eu-west-1.amazonaws.com"$extra}}""").jsonObject
private val CAPS = VideoUploadCaps(true, true, false, 3, 3, 2, 150L * 1024 * 1024, 5, listOf("video/mp4", "video/quicktime", "video/webm"), "https://x.example", null)
/** A cap of 1000 bytes, so the 2 KB test file is "over the limit" without a 150 MB array. */
private val SMALL = CAPS.copy(maxBytes = 1000)
private val BYTES = ByteArray(2048) { it.toByte() }
private var pickSeq = 0
/** R357: every pick is its own recording (a unique head): the tray skips a repeat of the same content. */
private fun unique(): ByteArray = BYTES.copyOf().also { pickSeq++; it[0] = pickSeq.toByte(); it[1] = (pickSeq shr 8).toByte() }
private fun pick(size: Long? = BYTES.size.toLong(), mime: String? = "video/mp4", bytes: ByteArray = unique()) = VideoPick("holiday.mp4", mime, size, null) { ByteArrayInputStream(bytes) }
private fun ready(id: String = "c1", useAudio: Boolean = false, audioState: String? = "off") = ClipInfo(id, "ready", useAudio, 5.0, 18.0, true, true, useAudio && audioState == "speech", audioState, 1080, 1920, null, null)

private class FakeClipMedia(var probe: ClipProbe? = ClipProbe(18_000, true, 1080, 1920, byteArrayOf(1)), var trimResult: Boolean = true, var trimmedBytes: Int = 1000) : ClipMedia {
    var trims = 0; var trimsFrom = 0; var keptAudio: Boolean? = null
    override fun probe(pick: VideoPick) = probe
    override fun trim(src: File, dst: File, seconds: Double, keepAudio: Boolean): Boolean { trims++; keptAudio = keepAudio; if (trimResult) dst.writeBytes(ByteArray(trimmedBytes)); return trimResult }
    override fun trimFrom(pick: VideoPick, dst: File, seconds: Double, keepAudio: Boolean): Boolean { trimsFrom++; keptAudio = keepAudio; if (trimResult) dst.writeBytes(ByteArray(trimmedBytes)); return trimResult }
    override fun thumbnail(file: File): ByteArray? = byteArrayOf(9)
}

private class ScriptedClipApi(var statuses: List<ClipInfo> = listOf(ClipInfo("c1", "analysing", false, null, null, false, false, false, null, null, null, null, null), ready())) : ClipApi {
    var slotError: Exception? = null; var statusError: Exception? = null; var duplicate: ClipInfo? = null
    /** R294: the connection drops for the first N slot calls (then it works). */
    var slotFailFirst = 0
    val created = mutableListOf<Triple<Long, String, Boolean>>(); val hashes = mutableListOf<String?>(); val deleted = mutableListOf<String>(); var analysed = 0; var looks = 0; var left = 2
    override suspend fun createSlot(sizeBytes: Long, contentType: String, useAudio: Boolean, sha256: String?): ClipSlotAnswer {
        slotError?.let { throw it }
        if (slotFailFirst > 0) { slotFailFirst--; throw ApiError.Network }
        created += Triple(sizeBytes, contentType, useAudio); hashes += sha256
        duplicate?.let { return ClipSlotAnswer.Duplicate(it) }
        return ClipSlotAnswer.Slot("c1", "https://s3.example/in", mapOf("key" to "in/u/c1", "Content-Type" to contentType), left--)
    }
    override suspend fun analyse(id: String): ClipInfo { analysed++; return ClipInfo(id, "analysing", false, null, null, false, false, false, null, null, null, null, null) }
    override suspend fun status(id: String): ClipInfo { statusError?.let { throw it }; return statuses[minOf(looks++, statuses.size - 1)] }
    override suspend fun delete(id: String) { deleted += id }
}

private class RecordingClipUploader(var error: Exception? = null) : ClipUploader {
    val seen = mutableListOf<Triple<Boolean, Long, String>>(); var fields: Map<String, String> = emptyMap()
    override suspend fun upload(url: String, fields: Map<String, String>, contentType: String, file: File, progress: (Long, Long) -> Unit) {
        seen += Triple(file.exists(), file.length(), contentType); this.fields = fields
        progress(file.length() / 2, file.length()); error?.let { throw it }; progress(file.length(), file.length())
    }
}

@OptIn(ExperimentalCoroutinesApi::class)
class VideoClipTest {
    private lateinit var root: File
    private var clock = 0L
    private val lists = mutableListOf<List<ClipEntry>>()

    @Before fun setUp() { root = Files.createTempDirectory("clips").toFile().resolve("clips"); clock = 0; lists.clear() }
    @After fun tearDown() { root.parentFile.deleteRecursively() }

    private fun ctl(scope: kotlinx.coroutines.CoroutineScope, api: ClipApi? = ScriptedClipApi(), up: ClipUploader? = RecordingClipUploader(), media: ClipMedia = FakeClipMedia(), caps: VideoUploadCaps = CAPS) =
        ClipController(scope, root, media, onState = { lists += it }, wait = { clock += it }, nowMillis = { clock }, io = EmptyCoroutineContext).also { it.attach(api, up); it.setCaps(caps) }

    /** R245: nothing is asked: the clip goes up by itself with the sound the one switch says (here [keep]). */
    private fun TestScope.addAndAnswer(c: ClipController, keep: Boolean, p: VideoPick = pick()): String {
        c.defaultSound = { keep }
        assertTrue(c.add(p)); advanceUntilIdle()
        return c.entries.last().id
    }

    // ---- capabilities: where the feature shows

    @Test fun `capabilities carry video_upload only when the server sends it`() {
        assertNull(Capabilities.fromJson(Json.parseToJsonElement("""{"aspects":[{"id":"16:9","ready":true}],"resolutions":[{"id":"1080p"}]}""").jsonObject).videoUpload)
        val v = Capabilities.fromJson(capsJson()).videoUpload!!
        assertEquals(25L * 1024 * 1024, v.maxBytes); assertEquals(2, v.clipsPerVideo); assertEquals(3, v.clipsLeftToday); assertEquals("https://nct71w0g7b.execute-api.eu-west-1.amazonaws.com", v.apiUrl); assertEquals(25, v.maxMb)
        assertEquals(listOf("video/mp4", "video/quicktime", "video/webm"), v.formats)
    }

    @Test fun `the add a video row follows the switches, the plan, the day and the video`() {
        assertEquals(VideoEntry.Hidden, VideoRules.entry(null, null, 0))
        assertEquals(VideoEntry.Hidden, VideoRules.entry(CAPS.copy(enabled = false), null, 0))
        assertEquals(VideoEntry.Enabled, VideoRules.entry(CAPS, null, 0))
        assertEquals(VideoEntry.Disabled(VideoEntry.Reason.Paused), VideoRules.entry(CAPS.copy(available = false, paused = true), null, 0))   // the kill switch: 503 video_upload_paused
        assertEquals(VideoEntry.Disabled(VideoEntry.Reason.DailyLimit), VideoRules.entry(CAPS.copy(clipsLeftToday = 0), null, 0))
        assertEquals(VideoEntry.Disabled(VideoEntry.Reason.DailyLimit), VideoRules.entry(CAPS, 0, 0))   // counted down on this phone as slots are taken
        assertEquals(VideoEntry.Disabled(VideoEntry.Reason.RequiresPlan, "pro"), VideoRules.entry(CAPS.copy(available = false, clipsLeftToday = 0, requiresPlan = "pro"), null, 0))
        assertEquals(VideoEntry.Disabled(VideoEntry.Reason.VideoFull), VideoRules.entry(CAPS, null, 2))
    }

    // ---- the checks on the phone before any upload

    @Test fun `type and sanity are checked on the original, and anything longer than the used seconds is always cut`() {
        assertEquals(ClipDecision.AsIs, VideoRules.decide(5_000_000, "video/mp4", 4_000, CAPS))
        assertEquals(ClipDecision.AsIs, VideoRules.decide(CAPS.maxBytes, "video/quicktime", 5_500, CAPS))
        assertEquals(ClipDecision.TrimFirst, VideoRules.decide(5_000_000, "video/mp4", 5_501, CAPS))   // small and long: still cut (saves data and cost)
        assertEquals(ClipDecision.TrimFirst, VideoRules.decide(900L * 1024 * 1024, "video/mp4", 90_000, CAPS))   // a 900 MB original is fine: the size check is on the cut
        assertEquals(ClipDecision.TrimFirst, VideoRules.decide(null, "VIDEO/MP4; codecs=avc1", null, CAPS))   // unknown length: try the cut
        assertEquals(ClipDecision.TrimFirst, VideoRules.decide(12L * 1024 * 1024 * 1024, "video/mp4", 30_000, CAPS))   // R209: a 12 GB original is never refused for its size ...
        assertEquals(ClipDecision.TrimFirst, VideoRules.decide(5_000_000, "video/mp4", 30L * 60 * 1000, CAPS))   // ... and a 30-minute video is never refused for its length: its first 5 s are the clip
        assertEquals(ClipDecision.Reject(VideoProblem.BadFile), VideoRules.decide(5_000_000, "image/jpeg", 1000, CAPS))
        assertEquals(ClipDecision.Reject(VideoProblem.BadFile), VideoRules.decide(5_000_000, null, 1000, CAPS))
        assertEquals(ClipDecision.Reject(VideoProblem.BadFile), VideoRules.decide(0, "video/mp4", 1000, CAPS))
        assertNull(VideoRules.afterTrim(1_000_000, CAPS))
        assertEquals(VideoProblem.TooLarge, VideoRules.afterTrim(CAPS.maxBytes + 1, CAPS))
        assertEquals(VideoProblem.CutFailed, VideoRules.afterTrim(null, CAPS))   // the phone could not cut it: NOT a size problem
        assertEquals(150, CAPS.maxMb)
        // the server raises its number (used_seconds 20): a clip of up to 20.5 s goes up as it is, a longer one is cut to the first 20 s (never a hard-coded 5)
        val twenty = CAPS.copy(usedSeconds = 20)
        assertEquals(ClipDecision.AsIs, VideoRules.decide(5_000_000, "video/mp4", 20_500, twenty)); assertEquals(ClipDecision.TrimFirst, VideoRules.decide(5_000_000, "video/mp4", 20_501, twenty))
        assertEquals(ClipDecision.TrimFirst, VideoRules.decide(5_000_000, "video/mp4", 6_000, CAPS)); assertEquals(25_000L, VideoRules.cutAfterMillis(25) - 500)
        assertTrue(ClipEntry("x", durationMs = 21_000).longerThan(20)); assertFalse(ClipEntry("x", durationMs = 20_100).longerThan(20))
    }

    @Test fun `the phone cuts as many seconds as the server uses`() = runTest {
        val media = FakeClipMedia(ClipProbe(60_000, false, 1920, 1080, null), trimmedBytes = 500)
        val seconds = mutableListOf<Double>()
        val spy = object : ClipMedia by media { override fun trim(src: File, dst: File, seconds0: Double, keepAudio: Boolean): Boolean { seconds += seconds0; return media.trim(src, dst, seconds0, keepAudio) } }
        val c = ctl(this, media = spy, caps = CAPS.copy(usedSeconds = 20)); assertTrue(c.add(pick(size = 2048))); advanceUntilIdle()
        assertEquals(listOf(20.0), seconds)
    }

    @Test fun `a file without sound is never asked about sound and goes up silent`() = runTest {
        val api = ScriptedClipApi()
        val c = ctl(this, api, media = FakeClipMedia(ClipProbe(4_000, false, 1920, 1080, null)))
        assertTrue(c.add(pick())); advanceUntilIdle()
        assertEquals(ClipPhase.Ready, c.entries.single().phase)
        assertEquals(false, api.created.single().third)
    }

    @Test fun `no sound is sent as no sound`() = runTest {
        val api = ScriptedClipApi(); ctl(this, api).let { addAndAnswer(it, keep = false) }
        assertEquals(false, api.created.single().third)
    }

    @Test fun `a clip with sound is never asked about it, it goes up by itself with the sound the switch says, on by default`() = runTest {
        val api = ScriptedClipApi(); val c = ctl(this, api)
        assertTrue(c.add(pick())); advanceUntilIdle()
        assertEquals(ClipPhase.Ready, c.entries.single().phase); assertEquals(true, api.created.single().third)    // the switch is on by default
        val api2 = ScriptedClipApi(); val c2 = ctl(this, api2).also { it.defaultSound = { false } }
        assertTrue(c2.add(pick())); advanceUntilIdle()
        assertEquals(false, api2.created.single().third)
    }

    @Test fun `an already ready file is ready at once without a slot or an upload (duplicate)`() = runTest {
        val api = ScriptedClipApi().apply { duplicate = ready("c7") }; val up = RecordingClipUploader()
        val c = ctl(this, api, up); addAndAnswer(c, keep = false)
        assertEquals(ClipPhase.Ready, c.entries.single().phase); assertEquals("c7", c.entries.single().serverId)
        assertTrue(up.seen.isEmpty()); assertEquals(0, api.analysed); assertEquals(3, c.leftToday)   // a duplicate takes no slot
    }

    @Test fun `a file over the limit is cut to the first seconds on the phone before upload`() = runTest {
        val media = FakeClipMedia(trimmedBytes = 600); val api = ScriptedClipApi(); val up = RecordingClipUploader()
        val c = ctl(this, api, up, media, caps = SMALL)
        addAndAnswer(c, keep = false)
        assertEquals(1, media.trims); assertEquals(false, media.keptAudio)   // no sound chosen: the cut drops it too
        assertEquals(600L, api.created.single().first); assertEquals("video/mp4", api.created.single().second)
        assertEquals(listOf(Triple(true, 600L, "video/mp4")), up.seen)   // the trimmed copy goes up, not the original
        assertEquals(ClipPhase.Ready, c.entries.single().phase); assertTrue(c.entries.single().trimmedOnPhone)
        assertEquals(1, c.filesOnDisk())   // only the cut copy is on disk; the original was deleted
    }

    @Test fun `a failed cut says we could not prepare the clip, never too large, and offers upload anyway only when the original fits`() = runTest {
        val media = FakeClipMedia(trimResult = false); val api = ScriptedClipApi(); val up = RecordingClipUploader()
        val c = ctl(this, api, up, media = media, caps = CAPS)   // the 2 KB original is far under the cap
        addAndAnswer(c, keep = true)
        val f = (c.entries.single().phase as ClipPhase.Failed).failure
        assertEquals(VideoProblem.CutFailed, f.problem); assertTrue(f.problem.retry); assertTrue(f.uploadAnyway); assertEquals(0, api.created.size)
        assertEquals(true, media.keptAudio)   // sound was chosen: the cut keeps it
        c.uploadAnyway(c.entries.single().id); advanceUntilIdle()
        assertEquals(ClipPhase.Ready, c.entries.single().phase); assertEquals(2048L, api.created.single().first); assertEquals("video/mp4", api.created.single().second)   // the original goes up as it is
        assertEquals(1, media.trims)   // not cut a second time
    }

    @Test fun `a failed cut of an original over the cap offers only try again`() = runTest {
        val media = FakeClipMedia(trimResult = false); val api = ScriptedClipApi()
        val c = ctl(this, api, media = media, caps = SMALL)   // cap 1000 bytes, original 2048
        addAndAnswer(c, keep = false)
        val f = (c.entries.single().phase as ClipPhase.Failed).failure
        assertEquals(VideoProblem.CutFailed, f.problem); assertFalse(f.uploadAnyway); assertEquals(0, api.created.size); assertEquals(0, c.filesOnDisk())
        c.uploadAnyway(c.entries.single().id); advanceUntilIdle()   // ignored
        assertTrue(c.entries.single().phase is ClipPhase.Failed)
        media.trimResult = true; media.trimmedBytes = 600
        c.retry(c.entries.single().id); advanceUntilIdle()
        assertEquals(ClipPhase.Ready, c.entries.single().phase); assertEquals(600L, api.created.single().first)
    }

    @Test fun `a clip longer than 5 seconds is cut even when the file is small`() = runTest {
        val media = FakeClipMedia(ClipProbe(8_000, false, 1080, 1920, null), trimmedBytes = 700); val api = ScriptedClipApi()
        val c = ctl(this, api, media = media, caps = CAPS)
        assertTrue(c.add(pick())); advanceUntilIdle()
        assertEquals(1, media.trims); assertEquals(700L, api.created.single().first)
    }

    @Test fun `a short clip is not cut and a 4K sized original passes on the cut size alone`() = runTest {
        val media = FakeClipMedia(ClipProbe(4_000, false, 3840, 2160, null)); val api = ScriptedClipApi()
        val c = ctl(this, api, media = media, caps = CAPS)
        assertTrue(c.add(pick())); advanceUntilIdle()
        assertEquals(0, media.trims); assertEquals(2048L, api.created.single().first)
    }

    @Test fun `a cut that is still too big is blocked too`() = runTest {
        val api = ScriptedClipApi(); val c = ctl(this, api, media = FakeClipMedia(trimmedBytes = (SMALL.maxBytes + 1).toInt()), caps = SMALL)
        addAndAnswer(c, keep = false)
        val f = (c.entries.single().phase as ClipPhase.Failed).failure
        assertEquals(VideoProblem.TooLarge, f.problem); assertFalse(f.uploadAnyway)
        assertEquals("This clip is still too large after trimming (limit 150 MB). Try a shorter or lower-resolution clip.", f.body(CAPS))
    }

    @Test fun `a huge original is cut straight from the picker's file and never copied into the cache folder`() = runTest {
        val media = FakeClipMedia(ClipProbe(30L * 60 * 1000, true, 3840, 2160, byteArrayOf(1)), trimmedBytes = 700); val api = ScriptedClipApi(); val up = RecordingClipUploader()
        var opened = 0
        val huge = VideoPick("long.mp4", "video/mp4", 6L * 1024 * 1024 * 1024, null) { opened++; ByteArrayInputStream(BYTES) }   // 30 minutes of 4K: gigabytes
        val c = ctl(this, api, up, media); addAndAnswer(c, keep = true, p = huge)
        assertTrue("only the two small chunks of the content identity are read (R357), never a copy", opened <= 2); assertEquals(0, media.trims); assertEquals(1, media.trimsFrom)   // the original is never copied by us
        assertEquals(listOf(Triple(true, 700L, "video/mp4")), up.seen)
        assertEquals(ClipPhase.Ready, c.entries.single().phase); assertTrue(c.entries.single().trimmedOnPhone); assertEquals(true, media.keptAudio)
        assertEquals(1, c.filesOnDisk()); assertTrue(root.listFiles().orEmpty().none { it.name.endsWith(".src") })   // only the small cut is on disk
    }

    @Test fun `an original whose size nobody says is cut from the file too, and a small one is still copied first`() = runTest {
        var opened = 0
        val media = FakeClipMedia(ClipProbe(600_000, false, 1920, 1080, null), trimmedBytes = 500)
        val unknown = VideoPick("x.mp4", "video/mp4", null, null) { opened++; ByteArrayInputStream(BYTES) }
        val c = ctl(this, media = media); assertTrue(c.add(unknown)); advanceUntilIdle()
        assertEquals(0, opened); assertEquals(1, media.trimsFrom); assertEquals(ClipPhase.Ready, c.entries.single().phase)
        val small = FakeClipMedia(ClipProbe(60_000, false, 1920, 1080, null), trimmedBytes = 500)
        val c2 = ctl(this, media = small); assertTrue(c2.add(pick())); advanceUntilIdle()
        assertEquals(0, small.trimsFrom); assertEquals(1, small.trims)   // 2 KB: copied, then cut (cheap)
    }

    @Test fun `when the first seconds cannot be cut from a huge original the tile fails with one plain sentence and nothing is left on disk`() = runTest {
        val media = FakeClipMedia(ClipProbe(30L * 60 * 1000, true, 3840, 2160, null), trimResult = false)
        val huge = VideoPick("long.mp4", "video/mp4", 6L * 1024 * 1024 * 1024, null) { error("must not be opened") }
        val c = ctl(this, media = media); assertTrue(c.add(huge)); advanceUntilIdle(); advanceUntilIdle()
        val f = (c.entries.single().phase as ClipPhase.Failed).failure
        assertEquals(VideoProblem.CutFailed, f.problem); assertFalse(f.uploadAnyway); assertEquals(0, c.filesOnDisk())
        assertEquals("We couldn't prepare this clip", f.title()); assertTrue(f.body(CAPS).contains("Free up some space")); assertTrue(f.body(CAPS).contains("pick another video"))
        Txt.provider = JvmStringProvider("es")
        assertEquals("No pudimos preparar este clip", f.title()); assertTrue(f.body(CAPS).contains("Libera espacio"))
        Txt.provider = JvmStringProvider("en")
    }

    @Test fun `an unknown type is still refused and the cap of the cut still applies`() = runTest {
        val c3 = ctl(this); assertTrue(c3.add(pick(mime = "image/png"))); advanceUntilIdle()
        assertEquals(VideoProblem.BadFile, (c3.entries.single().phase as ClipPhase.Failed).failure.problem)
    }

    @Test fun `a refused clip says only the generic words and offers no retry`() = runTest {
        val api = ScriptedClipApi(listOf(ClipInfo("c1", "rejected", false, null, null, false, false, false, null, null, null, "rejected", "internal detail")))
        val c = ctl(this, api); addAndAnswer(c, keep = false)
        val f = (c.entries.single().phase as ClipPhase.Failed).failure
        assertEquals(VideoProblem.Rejected, f.problem); assertFalse(f.problem.retry)
        assertEquals("We couldn't use this clip", f.title()); assertEquals("Try a different one.", f.body(CAPS))
        assertFalse((f.title() + f.body(CAPS)).contains("internal detail"))
        assertTrue(c.readyIds.isEmpty())
    }

    @Test fun `create never goes on silently without a clip that is not ready`() = runTest {
        // the owner's case: the server refused the clip, Create used to send the photos alone and the clip vanished from the video
        val api = ScriptedClipApi(listOf(ClipInfo("c1", "rejected", false, null, null, false, false, false, null, null, null, "rejected", null)))
        val c = ctl(this, api); addAndAnswer(c, keep = false)
        assertTrue(c.readyIds.isEmpty())
        assertEquals(ClipCreate.Remove, c.createGate)
        c.remove(c.entries.single().id)
        assertEquals(ClipCreate.Go, c.createGate)   // removed on purpose: Create goes on with the photos
        // a ready clip is no obstacle, a failed one next to it is
        val c2 = ctl(this, ScriptedClipApi(listOf(ready()))); addAndAnswer(c2, keep = false)
        assertEquals(ClipCreate.Go, c2.createGate); assertEquals(listOf("c1"), c2.readyIds)
        // a clip that stopped waiting (the server did not answer) is not a gate any more (R192): Create goes on, and the clip is not part of the video because it never was ready
        val c3 = ctl(this, ScriptedClipApi().apply { statusError = ApiError.Network }); addAndAnswer(c3, keep = false)
        assertEquals(VideoProblem.Stalled, (c3.entries.single().phase as ClipPhase.Failed).failure.problem)
        assertEquals(ClipCreate.Go, c3.createGate); assertTrue(c3.readyIds.isEmpty())
    }

    @Test fun `a check that could not run can be tried again with a fresh upload`() = runTest {
        val api = ScriptedClipApi(listOf(ClipInfo("c1", "failed", false, null, null, false, false, false, null, null, null, "check_failed", "x")))
        val up = RecordingClipUploader()
        val c = ctl(this, api, up); val id = addAndAnswer(c, keep = false)
        assertEquals(VideoProblem.PrepFailed, (c.entries.single().phase as ClipPhase.Failed).failure.problem)   // R294: after an hour of tries by the app itself
        val before = up.seen.size; assertTrue(before > 2)
        api.statuses = listOf(ready("c2")); api.looks = 0
        c.retry(id); advanceUntilIdle()
        assertEquals(ClipPhase.Ready, c.entries.single().phase); assertEquals(before + 1, up.seen.size); assertEquals("c1", api.deleted.first())
    }

    @Test fun `R294 a lost connection is retried by the app on the ladder from the same private copy, never shows as failed, and ends ready`() = runTest {
        val api = ScriptedClipApi().apply { slotFailFirst = 2; statuses = listOf(ready("c1")) }
        val up = RecordingClipUploader()
        val c = ctl(this, api, up); addAndAnswer(c, keep = false)
        assertEquals(ClipPhase.Ready, c.entries.single().phase); assertEquals(0, c.entries.single().tries)   // the success reset the ladder
        assertTrue("it never showed as failed", lists.none { l -> l.any { it.phase is ClipPhase.Failed } })
        assertTrue("it waited about 5 s and then 15 s ($clock ms)", clock in 16_000L..40_000L)
        assertEquals("only the try that got a place sent the file", 1, up.seen.size)
    }

    @Test fun `R294 a clip that cannot be fixed by trying again fails at once`() = runTest {
        val api = ScriptedClipApi().apply { slotError = ClipRefusal(413, "too_big", "Too big.", false) }
        val c = ctl(this, api); addAndAnswer(c, keep = false)
        assertEquals(VideoProblem.TooLarge, (c.entries.single().phase as ClipPhase.Failed).failure.problem); assertEquals("no waiting", 0L, clock)
    }

    @Test fun `R294 Try now on a clip waiting for its next automatic try skips the wait`() = runTest {
        val api = ScriptedClipApi().apply { slotFailFirst = 1 }
        val c = ClipController(this, root, FakeClipMedia(), onState = { lists += it }, wait = { kotlinx.coroutines.delay(it) }, nowMillis = { testScheduler.currentTime }, io = EmptyCoroutineContext).also { it.attach(api, RecordingClipUploader()); it.setCaps(CAPS) }
        c.defaultSound = { false }; assertTrue(c.add(pick())); testScheduler.runCurrent()
        val e = c.entries.single(); assertTrue(e.retryAt > 0); assertEquals(WaitState.Backoff(e.retryAt), WaitMapping.ofClip(e))
        c.tryNow(e.id); advanceUntilIdle()
        assertEquals(ClipPhase.Ready, c.entries.single().phase); assertTrue("no 5 s wait: ${testScheduler.currentTime} ms", testScheduler.currentTime < 4_000)
    }

    @Test fun `a lost connection during the upload is a retry with the same private copy`() = runTest {
        val up = RecordingClipUploader(error = ApiError.Network); val api = ScriptedClipApi()
        val c = ctl(this, api, up); val id = addAndAnswer(c, keep = false)
        assertEquals(VideoProblem.Offline, (c.entries.single().phase as ClipPhase.Failed).failure.problem)
        assertEquals("Make sure you are online and try again.", (c.entries.single().phase as ClipPhase.Failed).failure.body(CAPS))
        assertEquals(1, c.filesOnDisk())   // still here for the retry
        up.error = null; api.statuses = listOf(ready("c1")); api.looks = 0
        c.retry(id); advanceUntilIdle()
        assertEquals(ClipPhase.Ready, c.entries.single().phase)
    }

    @Test fun `quota, pause and plan refusals at the door fail the clip with their own message`() = runTest {
        for ((e, want) in listOf(ClipRefusal(429, "video_upload_quota", "m", true) to VideoProblem.DailyLimit, ClipRefusal(503, "video_upload_paused", "m", false) to VideoProblem.Paused, ClipRefusal(403, "video_upload_plan", "Pro needed", false) to VideoProblem.Plan)) {
            val api = ScriptedClipApi().apply { slotError = e }
            val c = ctl(this, api); addAndAnswer(c, keep = false)
            assertEquals(want, (c.entries.single().phase as ClipPhase.Failed).failure.problem); assertFalse(want.retry)
        }
    }

    @Test fun `polling is every 1 s for 10 s, then 2 s, then 4 s, says still preparing after 45 s, and stops at 5 minutes`() = runTest {
        assertEquals(1000, VideoRules.pollIntervalMillis(0)); assertEquals(1000, VideoRules.pollIntervalMillis(9_999)); assertEquals(2000, VideoRules.pollIntervalMillis(10_000))
        assertEquals(2000, VideoRules.pollIntervalMillis(29_999)); assertEquals(4000, VideoRules.pollIntervalMillis(30_000)); assertEquals(45_000L, VideoRules.SLOW_AFTER_MILLIS)
        val still = ClipInfo("c1", "analysing", false, null, null, false, false, false, null, null, null, null, null)
        val api = ScriptedClipApi(listOf(still)); val c = ctl(this, api); val id = addAndAnswer(c, keep = false)
        val f = (c.entries.single().phase as ClipPhase.Failed).failure
        assertEquals(VideoProblem.Stalled, f.problem)
        assertTrue(lists.any { l -> (l.single().phase as? ClipPhase.Analysing)?.slow == true })   // "taking longer than usual" came first
        assertTrue(clock >= VideoRules.GIVE_UP_MILLIS)
        api.statuses = listOf(ready("c1")); api.looks = 0
        c.keepWaiting(id); advanceUntilIdle()
        assertEquals(ClipPhase.Ready, c.entries.single().phase)
    }

    @Test fun `a phone that slept past the five minutes asks once more before it gives up, and finds the clip ready (R192)`() = runTest {
        val inner = ScriptedClipApi()
        val sleeper = object : ClipApi by inner {
            override suspend fun status(id: String): ClipInfo { clock += 10 * 60_000L; return ready("c1") }   // the wait was a nap: ten minutes passed before the call
        }
        val c = ctl(this, sleeper); addAndAnswer(c, keep = false)
        assertEquals(ClipPhase.Ready, c.entries.single().phase)
    }

    @Test fun `a stalled clip never holds Create back, a refused one still asks to be removed (R192)`() = runTest {
        val still = ClipInfo("c1", "analysing", false, null, null, false, false, false, null, null, null, null, null)
        val c = ctl(this, ScriptedClipApi(listOf(still))); addAndAnswer(c, keep = false)
        assertEquals(VideoProblem.Stalled, (c.entries.single().phase as ClipPhase.Failed).failure.problem)
        assertEquals(ClipCreate.Go, c.createGate)
        assertTrue(c.readyIds.isEmpty())   // the video is made without it: it was never ready
        val bad = ctl(this, ScriptedClipApi(listOf(ClipInfo("c1", "rejected", false, null, null, false, false, false, null, null, null, "rejected", null)))); addAndAnswer(bad, keep = false)
        assertEquals(ClipCreate.Remove, bad.createGate)
    }

    @Test fun `five failed looks in a row stop the wait`() = runTest {
        val api = ScriptedClipApi().apply { statusError = ApiError.Network }
        val c = ctl(this, api); addAndAnswer(c, keep = false)
        assertEquals(VideoProblem.Stalled, (c.entries.single().phase as ClipPhase.Failed).failure.problem)
    }

    @Test fun `removing a clip stops it, deletes the private copy and asks the server to delete the record`() = runTest {
        val api = ScriptedClipApi(); val c = ctl(this, api); val id = addAndAnswer(c, keep = false)
        assertEquals(1, c.filesOnDisk())
        c.remove(id); advanceUntilIdle()
        assertTrue(c.entries.isEmpty()); assertEquals(0, c.filesOnDisk()); assertEquals(listOf("c1"), api.deleted); assertTrue(c.readyIds.isEmpty())
    }

    @Test fun `changing the switch makes every ready clip with sound again with the other choice, and a silent clip is left alone`() = runTest {
        val api = ScriptedClipApi(); val c = ctl(this, api); val id = addAndAnswer(c, keep = false)
        api.statuses = listOf(ready("c2", useAudio = true, audioState = "speech")); api.looks = 0
        c.setSound(true); advanceUntilIdle()
        assertEquals(listOf(false, true), api.created.map { it.third }); assertEquals(listOf("c1"), api.deleted)
        assertEquals(ClipPhase.Ready, c.entries.single().phase); assertTrue(c.entries.single().soundOn)
        c.setSound(true); advanceUntilIdle(); assertEquals(2, api.created.size)   // the same answer changes nothing
        assertEquals(id, c.entries.single().id)
        val silent = ScriptedClipApi(); val c2 = ctl(this, silent, media = FakeClipMedia(ClipProbe(4_000, false, 1920, 1080, null)))
        assertTrue(c2.add(pick())); advanceUntilIdle(); c2.setSound(true); advanceUntilIdle()
        assertEquals(1, silent.created.size)
    }

    @Test fun `a clip whose sound could not be used says so and stays usable`() {
        val info = ready("c1", useAudio = true, audioState = "unscreened")
        assertTrue(info.soundDropped); assertFalse(info.audioUsed)
        assertFalse(ready("c1", useAudio = true, audioState = "speech").soundDropped)
        assertFalse(ready("c1", useAudio = false).soundDropped)
    }

    @Test fun `the video holds at most the plan's clips, and a failed one does not count`() = runTest {
        val c = ctl(this, caps = CAPS.copy(clipsPerVideo = 1), media = FakeClipMedia(ClipProbe(3_000, false, 100, 100, null)))
        assertTrue(c.add(pick())); advanceUntilIdle()
        assertFalse(c.add(pick())); assertEquals(1, c.entries.size)
        assertEquals(0, c.vacancies)
        val bad = ctl(this, caps = CAPS.copy(clipsPerVideo = 1)); assertTrue(bad.add(pick(mime = "image/png"))); advanceUntilIdle()
        assertTrue(bad.add(pick(mime = "image/png")))   // the failed one does not hold the place
    }

    @Test fun `after a video is started the local copies go and the list is empty`() = runTest {
        val c = ctl(this); addAndAnswer(c, keep = false)
        c.clearAfterSend(); assertTrue(c.entries.isEmpty()); assertEquals(0, c.filesOnDisk())
    }

    @Test fun `no api means a calm failure, never a crash`() = runTest {
        val c = ctl(this, api = null); addAndAnswer(c, keep = false)
        assertEquals(VideoProblem.Other, (c.entries.single().phase as ClipPhase.Failed).failure.problem)
    }

    // ---- the words, in both languages

    @Test fun `every problem has its title and body in English and Spanish`() {
        val old = Txt.provider
        try {
            for (tag in listOf("en", "es")) {
                Txt.provider = JvmStringProvider(tag)
                val titles = HashSet<String>()
                for (p in VideoProblem.entries) { val f = ClipFailure(p); assertTrue("$tag ${p.name}", f.title().isNotBlank() && f.body(CAPS).isNotBlank() && titles.add(f.title())) }
            }
            Txt.provider = JvmStringProvider("es")
            assertEquals("Ese clip sigue siendo demasiado grande", ClipFailure(VideoProblem.TooLarge).title())
        } finally { Txt.provider = old }
    }

    @Test fun `limit words`() {
        assertEquals("We couldn't use this clip", ClipFailure(VideoProblem.Rejected).title()); assertEquals("Try a different one.", ClipFailure(VideoProblem.Rejected).body(CAPS))
        assertEquals("Couldn't prepare this clip", ClipFailure(VideoProblem.PrepFailed).title())
    }

    // ---- wording gate: the clip's processing is never described as a check, in any language file

    @Test fun `no video upload string in any language says check, scan, verify, safe or review`() {
        val forbidden = Regex("(?i)\\b(check|checks|checking|checked|scan|scanning|scanned|verify|verifying|verified|verif|safe|safely|safety|review|reviewing|reviewed|compru|revis|escane|segur|analiz|chequ)")
        val res = File("src/main/res")
        val files = res.listFiles { f -> f.isDirectory && f.name.startsWith("values") }!!.flatMap { d -> d.listFiles { f -> f.name == "strings_vclip.xml" || f.name == "strings_mvid.xml" }!!.toList() }
        assertTrue("both languages are checked", files.size >= 2)
        for (f in files) {
            val body = Regex("<(string|item)[^>]*>(.*?)</(string|item)>", RegexOption.DOT_MATCHES_ALL).findAll(f.readText()).map { it.groupValues[2] }
            for (t in body) assertFalse("${f.parentFile.name}: \"$t\"", forbidden.containsMatchIn(t))
        }
    }

    // ---- several clips at once: the allowance, one sound question for the batch, two uploads at a time

    @Test fun `the picker allowance is the room in the video and today's clips left, never below zero`() {
        val caps = CAPS.copy(clipsPerVideo = 6, clipsPerDay = 10, clipsLeftToday = 4)
        assertEquals(4, VideoRules.allowance(caps, null, emptyList()))
        assertEquals(2, VideoRules.allowance(caps.copy(clipsLeftToday = 10), 10, List(4) { ClipEntry("e$it", serverId = "s$it") }))
        assertEquals(1, VideoRules.allowance(caps.copy(clipsLeftToday = 10), 10, List(4) { ClipEntry("e$it", serverId = "s$it") } + ClipEntry("f", phase = ClipPhase.Failed(ClipFailure(VideoProblem.Rejected))) + ClipEntry("g")))
        assertEquals(0, VideoRules.allowance(caps, 0, emptyList()))
        assertEquals(6, VideoRules.allowance(caps.copy(clipsPerDay = 0), 0, emptyList()))   // no daily limit
        assertEquals(0, VideoRules.allowance(null, 5, emptyList()))
    }

    @Test fun `a batch goes up by itself, every clip with the one sound answer, silent clips silent`() = runTest {
        val media = object : ClipMedia {
            override fun probe(pick: VideoPick) = ClipProbe(3_000, pick.name != "silent.mp4", 100, 100, byteArrayOf(1))
            override fun trim(src: File, dst: File, seconds: Double, keepAudio: Boolean) = false
            override fun thumbnail(file: File): ByteArray? = null
        }
        val api = ScriptedClipApi(listOf(ready("c1")))
        val c = ctl(this, api, media = media, caps = CAPS.copy(clipsPerVideo = 6, clipsLeftToday = 6))
        val batch = listOf("a.mp4", "silent.mp4", "b.mp4", "d.mp4").map { val b = unique(); VideoPick(it, "video/mp4", 2048, null) { ByteArrayInputStream(b) } }
        assertEquals(4, c.addAll(batch)); advanceUntilIdle()
        assertTrue(c.entries.all { it.phase == ClipPhase.Ready })
        assertEquals(listOf(true, false, true, true), api.created.map { it.third })   // in the order chosen: sound where there is some (the switch is on), none for the silent one
    }

    // ---- R296: a clip cut in Create carries the time of its ORIGINAL

    private class FilmedApi : ClipApi {
        val filmed = mutableListOf<VideoWhen?>()
        override suspend fun createSlot(sizeBytes: Long, contentType: String, useAudio: Boolean, sha256: String?): ClipSlotAnswer = error("the new call is used")
        override suspend fun createSlot(sizeBytes: Long, contentType: String, useAudio: Boolean, sha256: String?, filmed: VideoWhen?): ClipSlotAnswer { this.filmed += filmed; return ClipSlotAnswer.Slot("c1", "https://s3.example/in", emptyMap(), 2) }
        override suspend fun analyse(id: String) = ClipInfo(id, "analysing", false, null, null, false, false, false, null, null, null, null, null)
        override suspend fun status(id: String) = ready()
        override suspend fun delete(id: String) {}
    }

    @Test fun `a clip is sent with the time its original was filmed - the gallery date first, then the container date the probe read, then the name, never the cut`() = runTest {
        val zone = java.time.ZoneId.systemDefault(); val real = System.currentTimeMillis()
        val gallery = java.time.Instant.parse("2026-07-15T07:30:00Z").toEpochMilli()
        val api = FilmedApi()
        val media = object : ClipMedia {
            // g.mp4's container date is only the moment of a cut: the gallery date of the original must win; c.mp4 has no gallery date
            override fun probe(pick: VideoPick) = ClipProbe(18_000, true, 1080, 1920, byteArrayOf(1), createdUtc = when (pick.name) { "g.mp4" -> "20261111T201500.000Z"; "c.mp4" -> "20260115T073000.000Z"; else -> null })
            override fun trim(src: File, dst: File, seconds: Double, keepAudio: Boolean): Boolean { dst.writeBytes(ByteArray(1000)); return true }   // the cut writes ITS OWN creation time: nothing here may read it
            override fun thumbnail(file: File): ByteArray? = byteArrayOf(9)
        }
        fun vp(name: String) = unique().let { b -> VideoPick(name, "video/mp4", 2048, null) { ByteArrayInputStream(b) } }
        val c = ctl(this, api, media = media, caps = CAPS.copy(clipsPerVideo = 6, clipsLeftToday = 6))
        assertEquals(4, c.addAll(listOf(vp("g.mp4").also { it.dateTakenMs = gallery }, vp("c.mp4"), vp("PXL_20260102_030405123.mp4"), vp("holiday.mp4")))); advanceUntilIdle()
        assertTrue(c.entries.all { it.phase == ClipPhase.Ready })
        val (lt, off) = CaptureTime.localOf(gallery, zone, real)!!
        val (ct, coff) = CaptureTime.localOfContainer("20260115T073000.000Z", zone, real)!!
        assertEquals(listOf<VideoWhen?>(VideoWhen(lt, "gallery", off), VideoWhen(ct, null, coff), VideoWhen("2026-01-02T03:04:05", "name", null), null), api.filmed)
        assertEquals(api.filmed, c.entries.map { it.captured })
    }

    @Test fun `with the Settings switch for dates off no time is read or sent for a clip`() = runTest {
        val api = FilmedApi()
        val media = FakeClipMedia(ClipProbe(18_000, true, 1080, 1920, byteArrayOf(1), createdUtc = "20260115T073000.000Z"))
        val c = ctl(this, api, media = media, caps = CAPS.copy(clipsPerVideo = 6, clipsLeftToday = 6)); c.useDates = { false }
        assertEquals(1, c.addAll(listOf(VideoPick("PXL_20260102_030405123.mp4", "video/mp4", 2048, null) { ByteArrayInputStream(BYTES) }.also { it.dateTakenMs = java.time.Instant.parse("2026-07-15T07:30:00Z").toEpochMilli() }))); advanceUntilIdle()
        assertEquals(listOf<VideoWhen?>(null), api.filmed); assertNull(c.entries.single().captured)
    }

    @Test fun `removing clips hides them at once, Undo brings them back, and only the end of the window really removes them`() = runTest {
        val api = ScriptedClipApi(); val c = ctl(this, api, caps = CAPS.copy(clipsPerVideo = 4, clipsLeftToday = 4), media = FakeClipMedia(ClipProbe(3_000, false, 100, 100, null)))
        val a = addAndAnswer(c, keep = false); val b = addAndAnswer(c, keep = false)
        assertEquals(2, c.visible.count { it.ready })
        c.hide(listOf(a)); advanceUntilIdle()
        assertEquals(listOf(b), lists.last().map { it.id }); assertEquals(1, c.visible.count { it.ready }); assertTrue(api.deleted.isEmpty())   // nothing is deleted yet
        c.unhide(listOf(a)); assertEquals(listOf(a, b), lists.last().map { it.id }); assertEquals(2, c.visible.count { it.ready })
        c.hide(listOf(a)); c.commitRemove(listOf(a)); advanceUntilIdle()
        assertEquals(listOf(b), c.entries.map { it.id }); assertEquals(1, api.deleted.size)
        c.commitRemove(listOf(b)); assertEquals(1, c.entries.size)   // a clip that was not hidden is never removed by a late commit
    }

    @Test fun `a batch is cut to the allowance and says how many were taken`() = runTest {
        val c = ctl(this, ScriptedClipApi().apply { left = 0 }, caps = CAPS.copy(clipsPerVideo = 3, clipsLeftToday = 2, clipsPerDay = 3), media = FakeClipMedia(ClipProbe(3_000, false, 100, 100, null)))
        assertEquals(2, c.addAll(List(5) { pick() })); advanceUntilIdle()
        assertEquals(2, c.entries.size)
        assertEquals(0, c.addAll(List(2) { pick() }))
    }

    @Test fun `at most two clips are sent at a time and the rest wait their turn`() = runTest {
        val gate = CompletableDeferred<Unit>(); var inFlight = 0; var most = 0
        val up = ClipUploader { _, _, _, _, _ -> inFlight++; most = maxOf(most, inFlight); gate.await(); inFlight-- }
        val c = ctl(this, up = up, media = FakeClipMedia(ClipProbe(3_000, false, 100, 100, null)), caps = CAPS.copy(clipsPerVideo = 5, clipsLeftToday = 5))
        c.addAll(List(4) { pick() }); advanceUntilIdle()
        assertEquals(2, most); assertEquals(2, c.entries.count { it.phase is ClipPhase.Uploading }); assertEquals(2, c.entries.count { it.phase is ClipPhase.Queued })
        assertTrue(c.busy)
        gate.complete(Unit); advanceUntilIdle()
        assertEquals(2, most); assertTrue(c.entries.all { it.phase == ClipPhase.Ready })
    }
}
