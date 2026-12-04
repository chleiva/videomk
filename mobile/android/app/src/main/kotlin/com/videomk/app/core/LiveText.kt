package com.videomk.app.core

/**
 * R291 (owner: "Why we don't have this feature [live transcription while dictating] in Android? It's just a wave animation."): ONE microphone capture feeds both the clip for the server and the phone's recognizer,
 * so the live text no longer depends on the phone letting a recognizer and a recorder hold the microphone together. Pure rules, tested on the JVM; the Android pieces are `data/AudioRecordClip.kt`
 * (the capture) and `data/DictationController.kt` (the recognizer).
 *
 * What the Android documentation says (developer.android.com, RecognizerIntent, checked 30 Nov 2026): `EXTRA_AUDIO_SOURCE` (API 33) is an optional `ParcelFileDescriptor` pointing to an already opened audio source
 * for the recognizer; the caller closes it; "if this extra is not set or the recognizer does not support this feature, the recognizer will open the mic for audio"; the companions `EXTRA_AUDIO_SOURCE_CHANNEL_COUNT`
 * (default 1), `EXTRA_AUDIO_SOURCE_ENCODING` (an `AudioFormat` value, default `ENCODING_PCM_16BIT`) and `EXTRA_AUDIO_SOURCE_SAMPLING_RATE` (default 16000) describe it. `SpeechRecognizer.isOnDeviceRecognitionAvailable`
 * and `createOnDeviceSpeechRecognizer` are API 31.
 */
object RecognizerAudio {
    /** `EXTRA_AUDIO_SOURCE` exists from Android 13. */
    const val MIN_SDK = 33
    /** createOnDeviceSpeechRecognizer exists from Android 12. */
    const val ON_DEVICE_SDK = 31
    const val SAMPLE_RATE = 16_000
    const val CHANNELS = 1

    /** What the next recognizer session is given: the capture piped in ([pipe]) and the on-device recognizer ([onDevice]). */
    data class Plan(val pipe: Boolean, val onDevice: Boolean)

    /**
     * Below Android 13, with no capture running, or once the recognizer has refused the piped audio ([pipeRefused]), the recognizer opens the microphone itself (today's behaviour). The on-device recognizer is
     * preferred where there is one (nothing then leaves the phone for the preview).
     */
    fun plan(sdk: Int, captureLive: Boolean, onDeviceAvailable: Boolean, pipeRefused: Boolean = false): Plan {
        val pipe = sdk >= MIN_SDK && captureLive && !pipeRefused
        // owner defect (build 484784): the phone's default recognizer plays a sound on every restart; the on-device one (Android 12+) usually does not, so it is preferred with or without the pipe
        return Plan(pipe, onDevice = sdk >= ON_DEVICE_SDK && onDeviceAvailable)
    }

    /** What to do when a recognizer session ended with [error] (a `SpeechRecognizer.ERROR_*`, null for a normal end). */
    enum class Next {
        /** Start the next session on the same capture: silence, no match, a busy service, a normal end. */
        Restart,
        /** The on-device recognizer does not have the language: try the phone's default recognizer, once. */
        SwitchToDefault,
        /** The recognizer refused the piped audio (it answered with an audio or client error before any text): start it again WITHOUT the pipe, as before this change (it opens the microphone itself; if the phone silences it, the wave alone). The clip is recorded either way. */
        RetryWithoutPipe,
    }

    private const val ERROR_AUDIO = 3
    private const val ERROR_CLIENT = 5
    private const val ERROR_LANGUAGE_NOT_SUPPORTED = 12
    private const val ERROR_LANGUAGE_UNAVAILABLE = 13
    private const val ERROR_SERVER_DISCONNECTED = 11

    /** [plan]: what the ended session had; [gotText]: any session of this dictation produced text (then the recognizer does read the pipe, a later hiccup is only a restart). */
    fun afterError(error: Int?, plan: Plan, gotText: Boolean): Next = when {
        error == null -> Next.Restart
        (error == ERROR_LANGUAGE_NOT_SUPPORTED || error == ERROR_LANGUAGE_UNAVAILABLE) && plan.onDevice -> Next.SwitchToDefault
        // a recognizer that cannot read the pipe answers with an audio or client error before any text (the emulator's does): back to today's way
        plan.pipe && !gotText && (error == ERROR_AUDIO || error == ERROR_CLIENT || error == ERROR_SERVER_DISCONNECTED) -> Next.RetryWithoutPipe
        else -> Next.Restart   // the existing rules (DictationRestartPolicy, language and network messages) decide the rest
    }
}

/**
 * The description field follows the live text: while dictating, the end of the text is kept in view (above the keyboard and the dictation panel). If the person scrolls up by hand it stops following; it follows
 * again when they come back to the end. A new dictation always starts by following.
 */
class DictationFollow {
    var following: Boolean = true
        private set

    fun startDictation() { following = true }

    /** The person scrolled: follow only while the end of the text is still in view. */
    fun onUserScrolled(endVisible: Boolean) { following = endVisible }

    /** The text grew (or changed): should the screen scroll to its end now? */
    fun shouldScroll(textChanged: Boolean): Boolean = textChanged && following

    companion object {
        /** The end of the text is "in view" when its bottom is not below the bottom of the visible area (a few pixels of slack for rounding). */
        fun endVisible(textBottom: Float, viewportBottom: Float, slack: Float = 8f): Boolean = textBottom <= viewportBottom + slack
    }
}
