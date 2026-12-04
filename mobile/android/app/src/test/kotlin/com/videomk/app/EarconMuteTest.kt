package com.videomk.app

import com.videomk.app.core.EarconMute
import org.junit.Assert.*
import org.junit.Test

/** Owner defect (build 484784): the recognizer's sound on every restart is muted for the dictation session; the phone is never left muted (core/EarconMute.kt). */
class EarconMuteTest {
    private class FakeStreams(val muted: MutableSet<Int> = mutableSetOf(), val forbidden: Set<Int> = emptySet(), val unreadable: Set<Int> = emptySet(), val unmuteFails: Set<Int> = emptySet()) : EarconMute.StreamControl {
        val calls = mutableListOf<String>()
        override fun isMuted(stream: Int): Boolean { if (stream in unreadable) throw IllegalStateException(); return stream in muted }
        override fun mute(stream: Int) { calls += "mute $stream"; if (stream in forbidden) throw SecurityException("needs DND access"); muted += stream }
        override fun unmute(stream: Int) { calls += "unmute $stream"; if (stream in unmuteFails) throw IllegalStateException(); muted -= stream }
    }
    private class MemStore : EarconMute.Store { var set: Set<Int> = emptySet(); override fun read() = set; override fun write(streams: Set<Int>) { set = streams } }
    private val MUSIC = 3; private val NOTIFICATION = 5; private val SYSTEM = 1

    @Test fun `a session mutes what was audible and gives exactly that back`() {
        val s = FakeStreams(); val st = MemStore(); val g = EarconMute(s, st, listOf(MUSIC, NOTIFICATION, SYSTEM))
        g.begin(); assertEquals(setOf(MUSIC, NOTIFICATION, SYSTEM), s.muted); assertTrue(g.active)
        g.begin()   // a restart: nothing twice
        assertEquals(3, s.calls.count { it.startsWith("mute") })
        g.end(); assertTrue(s.muted.isEmpty()); assertFalse(g.active)
        g.end(); assertEquals(3, s.calls.count { it.startsWith("unmute") })   // idempotent
    }

    @Test fun `the person's own mute is never undone`() {
        val s = FakeStreams(muted = mutableSetOf(MUSIC)); val g = EarconMute(s, MemStore(), listOf(MUSIC, SYSTEM))
        g.begin(); g.end()
        assertTrue(MUSIC in s.muted); assertFalse("unmute $MUSIC" in s.calls)
    }

    @Test fun `a stream that needs special access is skipped and never left recorded`() {
        val s = FakeStreams(forbidden = setOf(NOTIFICATION, SYSTEM)); val st = MemStore(); val g = EarconMute(s, st, listOf(MUSIC, NOTIFICATION, SYSTEM))
        g.begin(); assertEquals(setOf(MUSIC), st.set); assertEquals(setOf(MUSIC), s.muted)
        g.end(); assertTrue(s.muted.isEmpty())
    }

    @Test fun `an unreadable stream is left alone`() {
        val s = FakeStreams(unreadable = setOf(SYSTEM)); val g = EarconMute(s, MemStore(), listOf(MUSIC, SYSTEM))
        g.begin(); assertEquals(setOf(MUSIC), s.muted)
    }

    @Test fun `one failing unmute does not keep the others muted and the record is cleared`() {
        val s = FakeStreams(unmuteFails = setOf(MUSIC)); val st = MemStore(); val g = EarconMute(s, st, listOf(MUSIC, SYSTEM))
        g.begin(); g.end()
        assertFalse(SYSTEM in s.muted); assertTrue(st.set.isEmpty())
    }

    @Test fun `a killed app gives the streams back at the next start`() {
        val s = FakeStreams(); val st = MemStore()
        EarconMute(s, st, listOf(MUSIC)).begin()   // the process dies here
        assertEquals(setOf(MUSIC), s.muted)
        EarconMute(s, st, listOf(MUSIC)).recover()
        assertTrue(s.muted.isEmpty()); assertTrue(st.set.isEmpty())
    }

    @Test fun `the controller mutes only through setState and gives back on release`() {
        val c = java.io.File("src/main/kotlin/com/videomk/app/data/DictationController.kt").readText()
        assertEquals("every state change goes through setState", 2, Regex("_state\\.value = ").findAll(c).count())   // setState itself and release()
        assertTrue(c.contains("runCatching { earcons.end() }   // the screen is going away"))
        assertTrue(c.contains("it.recover()"))
    }
}
