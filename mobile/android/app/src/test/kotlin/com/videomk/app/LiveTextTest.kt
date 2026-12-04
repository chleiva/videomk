package com.videomk.app

import com.videomk.app.core.DictationFollow
import com.videomk.app.core.DictationText
import com.videomk.app.core.RecognizerAudio
import com.videomk.app.core.RecognizerAudio.Next
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** R291: live text while dictating on Android. The pure parts: when the recognizer is given the shared capture, what happens when a session ends, joining restarted sessions, and the follow rule of the description field. USD 0. */
class LiveTextTest {
    // ---- the plan (fallback decisions)

    @Test fun `the shared audio is piped only from Android 13 and only while the capture runs, and the on-device recognizer is preferred then`() {
        assertEquals(RecognizerAudio.Plan(pipe = true, onDevice = true), RecognizerAudio.plan(34, captureLive = true, onDeviceAvailable = true))
        assertEquals(RecognizerAudio.Plan(pipe = true, onDevice = false), RecognizerAudio.plan(33, captureLive = true, onDeviceAvailable = false))
        assertEquals("below Android 13 the recognizer opens the microphone itself; the on-device one is preferred (no restart sound)", RecognizerAudio.Plan(pipe = false, onDevice = true), RecognizerAudio.plan(32, captureLive = true, onDeviceAvailable = true))
        assertEquals("Android 11 has no on-device recognizer", RecognizerAudio.Plan(pipe = false, onDevice = false), RecognizerAudio.plan(30, captureLive = true, onDeviceAvailable = true))
        assertEquals("no capture, no pipe (the recorder could not start); still on-device", RecognizerAudio.Plan(pipe = false, onDevice = true), RecognizerAudio.plan(35, captureLive = false, onDeviceAvailable = true))
        assertEquals("once the recognizer refused the pipe it is not offered again", RecognizerAudio.Plan(pipe = false, onDevice = true), RecognizerAudio.plan(35, captureLive = true, onDeviceAvailable = true, pipeRefused = true))
        assertEquals(33, RecognizerAudio.MIN_SDK); assertEquals(16_000, RecognizerAudio.SAMPLE_RATE); assertEquals(1, RecognizerAudio.CHANNELS)
    }

    @Test fun `a session that ends by silence, no match, a busy service or a normal end restarts on the same capture`() {
        val plan = RecognizerAudio.Plan(pipe = true, onDevice = true)
        for (e in listOf<Int?>(null, 6, 7, 8, 1, 2, 4, 9, 10)) assertEquals("error $e", Next.Restart, RecognizerAudio.afterError(e, plan, gotText = false))
    }

    @Test fun `the on-device recognizer without the language hands over to the phone's default recognizer, once`() {
        assertEquals(Next.SwitchToDefault, RecognizerAudio.afterError(12, RecognizerAudio.Plan(true, true), gotText = false))
        assertEquals(Next.SwitchToDefault, RecognizerAudio.afterError(13, RecognizerAudio.Plan(true, true), gotText = false))
        // the default recognizer (not on-device) has no one to hand over to: the existing language message applies
        assertEquals(Next.Restart, RecognizerAudio.afterError(12, RecognizerAudio.Plan(true, false), gotText = false))
    }

    @Test fun `a recognizer that cannot read the pipe is started again without it (today's way), but a hiccup after text is only a restart`() {
        val plan = RecognizerAudio.Plan(pipe = true, onDevice = false)
        for (e in listOf(3, 5, 11)) assertEquals("error $e before any text", Next.RetryWithoutPipe, RecognizerAudio.afterError(e, plan, gotText = false))
        for (e in listOf(3, 5, 11)) assertEquals("error $e after text: the pipe works", Next.Restart, RecognizerAudio.afterError(e, plan, gotText = true))
        // no pipe (today's way): the existing policy decides, never the new stop
        assertEquals(Next.Restart, RecognizerAudio.afterError(3, RecognizerAudio.Plan(false, false), gotText = false))
    }

    // ---- restarted sessions keep the text joined

    @Test fun `text from restarted sessions is joined after the base, never doubled, and a new session starts from what was folded`() {
        var text = DictationText("Please make it fun.")
        var field = "Please make it fun."
        fun write(step: DictationText.Step) { if (step is DictationText.Step.Write) field = step.text }
        write(text.hear("a video", field)); assertEquals("Please make it fun. a video", field)
        write(text.fold("a video about bees", field)); assertEquals("Please make it fun. a video about bees", field)
        // the recognizer ended by silence and a new session starts on the same stream: its text is appended, not replacing
        write(text.hear("in a forest", field)); assertEquals("Please make it fun. a video about bees in a forest", field)
        write(text.fold("in a forest at dawn", field)); assertEquals("Please make it fun. a video about bees in a forest at dawn", field)
        write(text.fold("told calmly", field)); assertEquals("Please make it fun. a video about bees in a forest at dawn told calmly", field)
    }

    @Test fun `text typed by hand between sessions is kept and the next session continues after it`() {
        val text = DictationText("")
        var field = ""
        (text.fold("first part", field) as DictationText.Step.Write).let { field = it.text }
        field += " (typed)"
        val step = text.hear("second part", field)
        assertEquals("a hand edit rebases and restarts the recognizer instead of being overwritten", DictationText.Step.Rebased, step)
        val next = DictationText(field)
        (next.fold("second part", field) as DictationText.Step.Write).let { field = it.text }
        assertEquals("first part (typed) second part", field)
    }

    // ---- the description field follows the live text

    @Test fun `it follows the text while dictating, stops when the person scrolls up by hand, and follows again when they are back at the end`() {
        val f = DictationFollow()
        assertTrue(f.following); assertTrue(f.shouldScroll(textChanged = true)); assertFalse("nothing changed: nothing to scroll", f.shouldScroll(textChanged = false))
        f.onUserScrolled(endVisible = false)
        assertFalse(f.following); assertFalse("the person is reading earlier text: leave it alone", f.shouldScroll(textChanged = true))
        f.onUserScrolled(endVisible = false); assertFalse(f.shouldScroll(true))
        f.onUserScrolled(endVisible = true)
        assertTrue(f.following); assertTrue(f.shouldScroll(true))
        f.onUserScrolled(endVisible = false); f.startDictation()
        assertTrue("a new dictation always starts by following", f.following)
    }

    @Test fun `the end of the text is in view when its bottom is not below the bottom of the visible area`() {
        assertTrue(DictationFollow.endVisible(textBottom = 900f, viewportBottom = 1000f))
        assertTrue(DictationFollow.endVisible(1000f, 1000f)); assertTrue("a few pixels of rounding", DictationFollow.endVisible(1006f, 1000f))
        assertFalse(DictationFollow.endVisible(1200f, 1000f))
    }
}
