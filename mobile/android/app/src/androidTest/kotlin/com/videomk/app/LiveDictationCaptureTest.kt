package com.videomk.app

import android.media.MediaExtractor
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import androidx.test.platform.app.InstrumentationRegistry
import com.videomk.app.data.AudioRecordClip
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * R291, on a device (no server, no model, USD 0). Needs the microphone permission (`adb shell pm grant com.videomk.app android.permission.RECORD_AUDIO`).
 * 1. ONE capture makes a real AAC clip and gives the same audio to a pipe (what the recognizer is given through `EXTRA_AUDIO_SOURCE`).
 * 2. What this phone's recognizers say when handed that audio (written to `shots/r291_recognizer.txt`): the emulator has no speech engine, a real phone does.
 */
class LiveDictationCaptureTest {
    private val ctx get() = InstrumentationRegistry.getInstrumentation().targetContext
    private fun out(name: String) = File(File(ctx.getExternalFilesDir(null), "shots").apply { mkdirs() }, name)

    @Test fun oneCaptureMakesTheClipAndFeedsThePipe() {
        assumeTrue("microphone permission", ctx.checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) == android.content.pm.PackageManager.PERMISSION_GRANTED)
        val clip = AudioRecordClip()
        val file = File(ctx.cacheDir, "r291-clip.m4a").also { it.delete() }
        assertTrue("the capture starts", clip.start(file))
        assertTrue(clip.live)
        val pfd = clip.open() ?: error("no pipe")
        var bytes = 0L
        val reader = Thread { runCatching { android.os.ParcelFileDescriptor.AutoCloseInputStream(pfd).use { ins -> val b = ByteArray(8192); while (true) { val n = ins.read(b); if (n < 0) break; bytes += n } } } }.also { it.start() }
        Thread.sleep(3_000)
        val level = clip.level()
        assertTrue("the clip is usable", clip.stop())
        reader.join(3_000)
        // the pipe got about 3 s of 16 kHz 16 bit mono (96,000 bytes), minus what the first buffer took to start
        assertTrue("the pipe got the audio: $bytes bytes", bytes in 60_000L..110_000L)
        val ex = MediaExtractor(); ex.setDataSource(file.absolutePath)
        assertEquals(1, ex.trackCount)
        val fmt = ex.getTrackFormat(0)
        assertEquals("audio/mp4a-latm", fmt.getString(android.media.MediaFormat.KEY_MIME)); assertEquals(16_000, fmt.getInteger(android.media.MediaFormat.KEY_SAMPLE_RATE)); assertEquals(1, fmt.getInteger(android.media.MediaFormat.KEY_CHANNEL_COUNT))
        val seconds = fmt.getLong(android.media.MediaFormat.KEY_DURATION) / 1_000_000.0
        ex.release()
        assertTrue("about 3 s of audio: $seconds", seconds in 2.5..3.6)
        assertTrue("32 kbps AAC: ${file.length()} bytes for 3 s", file.length() in 6_000L..30_000L)
        out("r291_capture.txt").writeText("clip ok: ${file.length()} bytes, ${"%.2f".format(seconds)} s, aac mono 16 kHz; pipe bytes $bytes; level $level; capture live after stop: ${clip.live}\n")
        file.delete()
        assertTrue(!clip.live)
    }

    @Test fun whatThisPhonesRecognizersSayWhenHandedTheSharedAudio() {
        assumeTrue("microphone permission", ctx.checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) == android.content.pm.PackageManager.PERMISSION_GRANTED)
        val lines = mutableListOf<String>()
        for (piped in listOf(true, false)) probe(lines, piped)
        out("r291_recognizer.txt").writeText(lines.joinToString("\n") + "\n")
    }

    private fun probe(lines: MutableList<String>, piped: Boolean) {
        lines += "sdk ${android.os.Build.VERSION.SDK_INT}; isRecognitionAvailable ${SpeechRecognizer.isRecognitionAvailable(ctx)}; isOnDeviceRecognitionAvailable ${if (android.os.Build.VERSION.SDK_INT >= 31) SpeechRecognizer.isOnDeviceRecognitionAvailable(ctx) else "n/a"}"
        val clip = AudioRecordClip()
        val file = File(ctx.cacheDir, "r291-rec.m4a")
        if (!clip.start(file)) { lines += "capture did not start"; return }
        val done = CountDownLatch(1); val seen = mutableListOf<String>()
        val main = Handler(Looper.getMainLooper())
        main.post {
            try {
                val r = SpeechRecognizer.createSpeechRecognizer(ctx)
                r.setRecognitionListener(object : RecognitionListener {
                    override fun onReadyForSpeech(p: Bundle?) { seen += "ready" }
                    override fun onBeginningOfSpeech() { seen += "begin" }
                    override fun onRmsChanged(v: Float) {}
                    override fun onBufferReceived(b: ByteArray?) {}
                    override fun onEndOfSpeech() { seen += "end" }
                    override fun onError(e: Int) { seen += "error $e"; runCatching { r.destroy() }; done.countDown() }
                    override fun onResults(b: Bundle?) { seen += "results ${b?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.size ?: 0} (text not logged)"; runCatching { r.destroy() }; done.countDown() }
                    override fun onPartialResults(b: Bundle?) { seen += "partial" }
                    override fun onEvent(t: Int, p: Bundle?) {}
                })
                val pfd = if (piped) clip.open() else null
                val i = android.content.Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                    putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM); putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
                    if (pfd != null) { putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE, pfd); putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_ENCODING, android.media.AudioFormat.ENCODING_PCM_16BIT); putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_SAMPLING_RATE, 16_000); putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_CHANNEL_COUNT, 1) }
                }
                r.startListening(i); runCatching { pfd?.close() }
                seen += "started with pipe=${pfd != null}"
            } catch (e: Throwable) { seen += "could not start: ${e.javaClass.simpleName}"; done.countDown() }
        }
        done.await(12, TimeUnit.SECONDS)
        clip.stop(); file.delete()
        lines += "default recognizer, " + (if (piped) "shared audio piped in" else "recognizer opens the microphone itself (today)") + ": " + seen.joinToString(", ")
    }

    @Test fun theWholeEngineRecordsOnOneCaptureWithTheRecognizerAttachedAndHandsTheClipOver() {
        assumeTrue("microphone permission", ctx.checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) == android.content.pm.PackageManager.PERMISSION_GRANTED)
        val seen = java.util.concurrent.ConcurrentLinkedQueue<String>()
        val got = CountDownLatch(1); var clipBytes = 0; var clipSeconds = 0.0
        val service = object : com.videomk.app.core.DictationService {
            override suspend fun dictate(clip: com.videomk.app.core.DictationClip): com.videomk.app.core.DictateResult { clipBytes = clip.audio.size; clipSeconds = clip.seconds; got.countDown(); return com.videomk.app.core.DictateResult.Failure(com.videomk.app.core.BetterFailure.Failed) }
        }
        val dir = File(ctx.cacheDir, "r291-dict").apply { mkdirs() }
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            val native = com.videomk.app.data.DictationController(ctx)
            val rec = AudioRecordClip(); native.audioFeed = rec
            val engine = com.videomk.app.core.BetterDictationEngine(native, rec, kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.Dispatchers.Main), { dir }, { service }, { com.videomk.app.core.DictationCaps(premium = true, available = true) }, { true }, { "en" })
            engine.onText = { seen += "text(${it.length})" }; engine.textProvider = { "" }
            engine.start("", com.videomk.app.core.DictationPlan.Permission.Granted)
            seen += "listening=${engine.isListening}"
            Handler(Looper.getMainLooper()).postDelayed({ seen += "state=${engine.state.value::class.simpleName}"; engine.stop() }, 5_000)
        }
        assertTrue("the clip reached the upload", got.await(15, TimeUnit.SECONDS))
        assertTrue("a real clip: $clipBytes bytes", clipBytes in 8_000..40_000); assertTrue("about 5 s: $clipSeconds", clipSeconds in 4.0..6.5)
        out("r291_engine.txt").writeText("engine on one capture: ${seen.joinToString(", ")}; clip $clipBytes bytes, ${"%.1f".format(clipSeconds)} s; no crash\n")
    }
}
