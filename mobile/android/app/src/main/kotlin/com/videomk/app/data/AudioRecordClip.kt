package com.videomk.app.data

import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.media.MediaMuxer
import android.media.MediaRecorder
import android.os.ParcelFileDescriptor
import com.videomk.app.core.ClipRecorder
import com.videomk.app.core.DictationFeedback
import com.videomk.app.core.RecognizerAudio
import java.io.File
import java.io.IOException
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.TimeUnit

/** Where the recognizer gets its audio from when the capture is shared (R291): a pipe fed by [AudioRecordClip]. */
interface RecognizerAudioFeed {
    /** True while the capture runs: a recognizer session may be given the pipe. */
    val live: Boolean
    /** A new pipe for the next recognizer session (the previous one is closed): the READ end for `EXTRA_AUDIO_SOURCE`, which the caller closes after `startListening`. Null when none can be made. */
    fun open(): ParcelFileDescriptor?
    /** The recognizer session is over: the write end of the current pipe is closed. */
    fun closeSession()
}

/**
 * R291: ONE microphone capture ([AudioRecord], 16 kHz, mono, 16 bit) feeds both things that need the microphone while dictating:
 *  1. the clip for the server: encoded here as AAC in an MP4 (`MediaCodec` + `MediaMuxer`, mono, 16 kHz, 32 kbps, the same form as before, so the same upload and the same 3 MB limit), and
 *  2. the phone's speech recognizer, given the same audio through a pipe (`RecognizerIntent.EXTRA_AUDIO_SOURCE`, Android 13 and later), so the live text does not depend on the phone letting a recognizer and a
 *     recorder hold the microphone together.
 * The capture thread never waits for the recognizer: its pipe has its own writer thread and a bounded queue (the oldest audio is dropped when the recognizer is slow; the clip always gets everything).
 * Every platform call is guarded: [start] answers false when the phone does not allow the capture (the caller then carries on as before) and nothing here can crash the app. The audio is never logged. Not testable
 * without a microphone: the on-device check records a few seconds and reads the file back (`LiveDictationCaptureTest`).
 */
class AudioRecordClip : ClipRecorder, RecognizerAudioFeed {
    override val sharesMicrophone: Boolean get() = true

    private val lock = Any()
    @Volatile private var running = false
    @Volatile private var thread: Thread? = null
    @Volatile private var peak = 0
    @Volatile private var finished = false
    @Volatile private var produced = false
    private var pipe: Pipe? = null

    override val live: Boolean get() = running

    override fun start(file: File): Boolean {
        stopQuietly()
        val minBuffer = try { AudioRecord.getMinBufferSize(RecognizerAudio.SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT) } catch (e: Throwable) { return false }
        if (minBuffer <= 0) return false
        val bufferSize = maxOf(minBuffer * 2, CHUNK_BYTES * 4)
        var record: AudioRecord? = null; var codec: MediaCodec? = null; var muxer: MediaMuxer? = null
        try {
            record = AudioRecord(MediaRecorder.AudioSource.MIC, RecognizerAudio.SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, bufferSize)
            if (record.state != AudioRecord.STATE_INITIALIZED) { record.release(); return false }
            val format = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC, RecognizerAudio.SAMPLE_RATE, RecognizerAudio.CHANNELS).apply {
                setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC)
                setInteger(MediaFormat.KEY_BIT_RATE, 32_000)
                setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, CHUNK_BYTES * 2)
            }
            codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_AAC).also { it.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE); it.start() }
            file.parentFile?.mkdirs()
            muxer = MediaMuxer(file.absolutePath, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
            record.startRecording()
            if (record.recordingState != AudioRecord.RECORDSTATE_RECORDING) throw IllegalStateException("the microphone is not ours")
        } catch (e: Throwable) {
            runCatching { record?.release() }; runCatching { codec?.stop() }; runCatching { codec?.release() }; runCatching { muxer?.release() }
            return false
        }
        peak = 0; finished = false; produced = false; running = true
        val rec = record; val cod = codec!!; val mux = muxer!!
        thread = Thread({ capture(rec, cod, mux) }, "vmk-dictation-capture").also { it.isDaemon = true; it.start() }
        return true
    }

    /** The capture loop: read, level, pipe, encode; at the end flush the encoder and close the file. */
    private fun capture(record: AudioRecord, codec: MediaCodec, muxer: MediaMuxer) {
        val buf = ByteArray(CHUNK_BYTES)
        val info = MediaCodec.BufferInfo()
        val state = Encoder(codec, muxer, info)
        var samples = 0L
        try {
            while (running) {
                val n = record.read(buf, 0, buf.size)
                if (n < 0) break
                if (n == 0) continue
                peak = maxOf(peak, peakOf(buf, n))
                synchronized(lock) { pipe?.offer(buf.copyOf(n)) }
                state.feed(buf, n, samples * 1_000_000L / RecognizerAudio.SAMPLE_RATE, eos = false)
                samples += n / 2
            }
        } catch (e: Throwable) { /* the clip ends here: whatever was encoded is kept */ }
        finally {
            runCatching { record.stop() }; runCatching { record.release() }
            produced = runCatching { state.finish(samples * 1_000_000L / RecognizerAudio.SAMPLE_RATE) }.getOrDefault(false)
            runCatching { codec.stop() }; runCatching { codec.release() }
            runCatching { if (state.muxerStarted) muxer.stop() }; runCatching { muxer.release() }
            synchronized(lock) { pipe?.close(); pipe = null }
            finished = true
        }
    }

    private class Encoder(val codec: MediaCodec, val muxer: MediaMuxer, val info: MediaCodec.BufferInfo) {
        var track = -1; var muxerStarted = false; var wrote = false

        fun feed(data: ByteArray, n: Int, ptsUs: Long, eos: Boolean) {
            var offered = false
            while (!offered) {
                val i = codec.dequeueInputBuffer(10_000)
                if (i >= 0) {
                    val ib = codec.getInputBuffer(i)!!; ib.clear(); if (n > 0) ib.put(data, 0, n)
                    codec.queueInputBuffer(i, 0, n, ptsUs, if (eos) MediaCodec.BUFFER_FLAG_END_OF_STREAM else 0); offered = true
                }
                drain(false)
            }
        }

        /** Signals the end, drains what is left; true when the file has audio. */
        fun finish(ptsUs: Long): Boolean {
            feed(ByteArray(0), 0, ptsUs, eos = true)
            var guard = 0
            while (!drain(true) && guard++ < 200) Unit
            return wrote
        }

        /** Moves encoded audio into the file; true once the end of the stream came out. */
        private fun drain(waitForEnd: Boolean): Boolean {
            while (true) {
                val o = codec.dequeueOutputBuffer(info, if (waitForEnd) 10_000 else 0)
                when {
                    o == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED -> if (!muxerStarted) { track = muxer.addTrack(codec.outputFormat); muxer.start(); muxerStarted = true }
                    o >= 0 -> {
                        val out = codec.getOutputBuffer(o)
                        if (info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0) info.size = 0
                        if (info.size > 0 && muxerStarted && out != null) { out.position(info.offset); out.limit(info.offset + info.size); muxer.writeSampleData(track, out, info); wrote = true }
                        codec.releaseOutputBuffer(o, false)
                        if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) return true
                    }
                    else -> return false   // nothing ready now
                }
            }
        }
    }

    override fun stop(): Boolean {
        val t = thread ?: return false
        running = false
        runCatching { t.join(4_000) }
        thread = null
        return finished && produced
    }

    override fun abort() { stopQuietly() }

    /** The loudest sample since the last call, 0..1 (the same capture that makes the clip: no second microphone consumer). */
    override fun level(): Double { val p = peak; peak = 0; return DictationFeedback.level(p) }

    // ---- the recognizer's audio

    override fun open(): ParcelFileDescriptor? {
        if (!running) return null
        return try {
            val p = ParcelFileDescriptor.createPipe()
            synchronized(lock) { pipe?.close(); pipe = Pipe(p[1]) }
            p[0]
        } catch (e: Throwable) { null }
    }

    override fun closeSession() { synchronized(lock) { pipe?.close(); pipe = null } }

    private fun stopQuietly() {
        val t = thread ?: return
        running = false; thread = null
        runCatching { t.join(4_000) }
    }

    private fun peakOf(buf: ByteArray, n: Int): Int {
        var m = 0; var i = 0
        while (i + 1 < n) { val s = ((buf[i + 1].toInt() shl 8) or (buf[i].toInt() and 0xff)).toShort().toInt(); val a = if (s < 0) -s else s; if (a > m) m = a; i += 2 }
        return m
    }

    /** The write end of one recognizer session's pipe, with its own thread: a slow or gone reader never slows the capture. */
    private class Pipe(write: ParcelFileDescriptor) {
        private val queue = ArrayBlockingQueue<ByteArray>(QUEUE_CHUNKS)
        private val out = ParcelFileDescriptor.AutoCloseOutputStream(write)
        @Volatile private var closed = false
        private val worker = Thread({
            try { while (!closed) { val b = queue.poll(200, TimeUnit.MILLISECONDS) ?: continue; out.write(b); out.flush() } }
            catch (e: IOException) { /* the recognizer has gone */ } catch (e: Throwable) { }
            finally { runCatching { out.close() } }
        }, "vmk-dictation-pipe").also { it.isDaemon = true; it.start() }

        fun offer(chunk: ByteArray) { if (!closed && !queue.offer(chunk)) { queue.poll(); queue.offer(chunk) } }   // slow reader: the oldest audio goes
        fun close() { closed = true; runCatching { worker.join(300) }; runCatching { out.close() } }
    }

    private companion object {
        /** 100 ms of audio per chunk. */
        const val CHUNK_BYTES = RecognizerAudio.SAMPLE_RATE / 10 * 2
        /** 20 seconds of audio at most waiting for a slow reader. */
        const val QUEUE_CHUNKS = 200
    }
}
