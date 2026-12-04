package com.videomk.app.core

/**
 * Owner defect (build 484784): while dictating, the phone's speech recognizer (the Google app) plays its start / stop sound ("like a radio on a phone") every time the app restarts it after a pause,
 * so a beep every few seconds. The recognizer's earcon cannot be switched off through the API, so the streams it plays on are muted for the dictation session and given back exactly as they were.
 *
 * Rules (pure, tested in EarconMuteTest):
 *  - only a stream that was NOT already muted is muted, and only a stream this guard muted is unmuted (the person's own mute is never undone);
 *  - a stream that cannot be muted without special access (notification and system streams throw SecurityException without Do Not Disturb access) is skipped, never asked for;
 *  - what was muted is written down BEFORE it is muted ([Store]), so a killed app gives it back at the next start ([recover]); the phone is never left muted;
 *  - [end] is idempotent and gives back every stream even when one of them fails.
 */
class EarconMute(private val streams: StreamControl, private val store: Store, private val wanted: List<Int>) {
    /** The audio streams (AudioManager.STREAM_*): read and change their mute state. Any call may throw (SecurityException, a dead service). */
    interface StreamControl {
        fun isMuted(stream: Int): Boolean
        fun mute(stream: Int)
        fun unmute(stream: Int)
    }
    /** Where the muted streams are written down until they are given back (a preference). */
    interface Store {
        fun read(): Set<Int>
        fun write(streams: Set<Int>)
    }

    /** The streams this guard muted and has not given back yet. */
    val muted: Set<Int> get() = store.read()
    val active: Boolean get() = muted.isNotEmpty()

    /** The session starts (or goes on): mute every wanted stream that is not muted yet. */
    fun begin() {
        val mine = store.read().toMutableSet()
        for (s in wanted) {
            if (s in mine) continue
            val already = runCatching { streams.isMuted(s) }.getOrDefault(true)   // cannot be read: leave it alone
            if (already) continue
            mine += s
            store.write(mine)   // written down first: a crash between these lines still gives it back
            val ok = runCatching { streams.mute(s); true }.getOrDefault(false)
            if (!ok) { mine -= s; store.write(mine) }
        }
    }

    /** The session ended (stop, cancel, error, the screen went away, the app was left): give back what this guard muted. */
    fun end() {
        val mine = store.read()
        if (mine.isEmpty()) return
        for (s in mine) runCatching { streams.unmute(s) }
        store.write(emptySet())
    }

    /** At app start: a session that a killed process left muted is given back. */
    fun recover() = end()
}
