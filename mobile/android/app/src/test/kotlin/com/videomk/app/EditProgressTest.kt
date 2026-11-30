package com.videomk.app

import com.videomk.app.core.EditProgress
import com.videomk.app.core.EditProgressText
import com.videomk.app.core.EditState
import com.videomk.app.core.EditorBeat
import com.videomk.app.core.EditorLimits
import com.videomk.app.core.EditorSnapshot
import com.videomk.app.core.RenderMode
import com.videomk.app.core.SceneKind
import com.videomk.app.core.Txt
import com.videomk.app.core.parseObject
import com.videomk.app.ui.EditorPhase
import com.videomk.app.ui.EditorState
import com.videomk.app.ui.EditorViewModel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import kotlinx.coroutines.withTimeout
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/** R276: the running edit shows where it is (phase, parts, time left) and says plainly the screen can be closed; the "only the parts you changed" promise is the server's to make. */
@OptIn(ExperimentalCoroutinesApi::class)
class EditProgressTest {
    private lateinit var backend: FakeBackend

    private fun json(progress: String?) = """{"video_id":"v","rev":2,"edit_state":"RENDERING","edit_mode":"final","beats":[]${progress?.let { ""","progress":$it""" } ?: ""}}"""

    private fun snapshot(state: EditState, progress: EditProgress? = null, mode: String = "final") = EditorSnapshot(
        "v1", 2, state, mode, "Title", true, listOf(EditorBeat("a", "one two three four five six seven", SceneKind.Title)), EditorLimits(),
        finalUrl = "https://x/final.mp4", finalRev = if (state == EditState.Ready) 2 else 1, progress = progress,
    )

    @Before fun setUp() { Dispatchers.setMain(Dispatchers.Unconfined); backend = FakeBackend() }
    @After fun tearDown() { Dispatchers.resetMain(); Txt.provider = JvmStringProvider() }

    private fun EditorViewModel.await(pred: (EditorState) -> Boolean) = runBlocking { withTimeout(5000) { state.first(pred) } }

    @Test fun `the server's progress decodes, and an older server without it gives none`() {
        val p = EditorSnapshot.fromJson(parseObject(json("""{"phase":"rendering","scope":"changed_only","changed_only":true,"scenes":8,"done":10,"total":25,"eta_s":535,"late":false}"""))).progress!!
        assertEquals(EditProgress.Phase.Rendering, p.phase); assertEquals(8, p.scenes); assertEquals(10, p.done); assertEquals(25, p.total)
        assertEquals(true, p.changedOnly); assertEquals(535, p.etaSeconds); assertFalse(p.late); assertEquals(0.4f, p.fraction!!, 0.001f)
        assertNull(EditorSnapshot.fromJson(parseObject(json(null))).progress)
        val early = EditorSnapshot.fromJson(parseObject(json("""{"phase":"preparing","scope":null,"changed_only":null,"scenes":null,"done":null,"total":null,"eta_s":null,"late":false}"""))).progress!!
        assertEquals(EditProgress.Phase.Preparing, early.phase); assertNull(early.changedOnly); assertNull(early.fraction); assertNull(early.etaSeconds)
        assertEquals(EditProgress.Phase.Finishing, EditorSnapshot.fromJson(parseObject(json("""{"phase":"finishing","done":25,"total":25}"""))).progress!!.phase)
        assertEquals(1f, EditProgress(EditProgress.Phase.Rendering, done = 40, total = 25).fraction!!, 0f)   // a stray count never overshoots the bar
    }

    @Test fun `the body promises only the parts you changed when the server says so`() {
        val p = EditProgress(EditProgress.Phase.Rendering)
        val changed = EditProgressText.body(RenderMode.Final, p.copy(changedOnly = true))
        val whole = EditProgressText.body(RenderMode.Final, p.copy(changedOnly = false))
        val unknown = EditProgressText.body(RenderMode.Final, p)
        val none = EditProgressText.body(RenderMode.Final, null)
        assertTrue(changed.startsWith("Only the parts you changed are re-made."))
        assertTrue(whole.startsWith("Most of the video is re-made at full quality"))
        assertFalse(unknown.contains("changed") || unknown.contains("quick")); assertEquals(unknown, none)
        assertTrue(EditProgressText.body(RenderMode.Preview, p.copy(changedOnly = true)).contains("quick, lower-quality draft"))   // a preview is a draft: never the publish promise
        for (t in listOf(changed, whole, unknown, EditProgressText.body(RenderMode.Preview, null))) assertTrue(t, t.contains("close this screen"))
    }

    @Test fun `phases, the count and the time left in words`() {
        assertEquals("Getting ready", EditProgressText.phase(null))
        assertEquals("Making the new voice and pictures", EditProgressText.phase(EditProgress(EditProgress.Phase.Narration)))
        assertEquals("Making the video", EditProgressText.phase(EditProgress(EditProgress.Phase.Rendering)))
        assertEquals("Putting it all together", EditProgressText.phase(EditProgress(EditProgress.Phase.Finishing)))
        val r = EditProgress(EditProgress.Phase.Rendering, done = 10, total = 25, etaSeconds = 535)
        assertEquals("10 of 25 parts", EditProgressText.count(r)); assertEquals("About 9 min left.", EditProgressText.timeLeft(r))
        assertNull(EditProgressText.count(r.copy(total = null))); assertNull(EditProgressText.count(r.copy(total = 0))); assertNull(EditProgressText.count(r.copy(phase = EditProgress.Phase.Finishing)))
        assertEquals("Less than a minute left.", EditProgressText.timeLeft(r.copy(etaSeconds = 30)))
        assertEquals("About 1 min left.", EditProgressText.timeLeft(r.copy(etaSeconds = 60)))
        assertEquals("Taking longer than usual", EditProgressText.timeLeft(r.copy(late = true, etaSeconds = null)))
        assertNull(EditProgressText.timeLeft(r.copy(etaSeconds = null))); assertNull(EditProgressText.timeLeft(null))
    }

    @Test fun `Spanish says the same, plainly, and the screen can be closed`() {
        Txt.provider = JvmStringProvider("es")
        val p = EditProgress(EditProgress.Phase.Rendering, done = 3, total = 25, etaSeconds = 130, changedOnly = true)
        assertEquals("3 de 25 partes", EditProgressText.count(p)); assertEquals("Faltan unos 3 min.", EditProgressText.timeLeft(p))
        val all = listOf(EditProgressText.body(RenderMode.Final, p), EditProgressText.body(RenderMode.Final, p.copy(changedOnly = false)), EditProgressText.body(RenderMode.Final, null), EditProgressText.body(RenderMode.Preview, null),
            EditProgressText.phase(null), EditProgressText.phase(p), EditProgressText.phase(p.copy(phase = EditProgress.Phase.Narration)), EditProgressText.phase(p.copy(phase = EditProgress.Phase.Finishing)))
        for (t in all) assertTrue(t, t.isNotBlank() && !t.contains("—") && !t.contains("?"))
        assertTrue(EditProgressText.body(RenderMode.Final, p).startsWith("Solo se vuelven a crear las partes que cambiaste")); assertTrue(all.take(4).all { it.contains("cerrar esta pantalla") })
    }

    @Test fun `no new text has a dash or a question`() {
        val en = listOf(EditProgress(EditProgress.Phase.Preparing), EditProgress(EditProgress.Phase.Narration), EditProgress(EditProgress.Phase.Rendering, done = 1, total = 2, etaSeconds = 100), EditProgress(EditProgress.Phase.Finishing)).flatMap {
            listOfNotNull(EditProgressText.phase(it), EditProgressText.count(it), EditProgressText.timeLeft(it), EditProgressText.body(RenderMode.Final, it), EditProgressText.body(RenderMode.Final, it.copy(changedOnly = true)), EditProgressText.body(RenderMode.Final, it.copy(changedOnly = false)))
        }
        for (t in en) assertTrue(t, !t.contains("—") && !t.contains("–") && !t.contains("?"))
    }

    @Test fun `the editor keeps the latest progress while it renders and drops it when the edit is done`() {
        val narration = EditProgress(EditProgress.Phase.Narration, scenes = 8)
        val parts = EditProgress(EditProgress.Phase.Rendering, done = 3, total = 25, changedOnly = true, etaSeconds = 300)
        backend.snapshots += snapshot(EditState.Rendering, narration)
        val m = EditorViewModel("v1", backend, {}, pollMillis = 20)
        assertEquals(narration, m.await { it.progress != null }.progress)
        assertTrue(m.state.value.phase is EditorPhase.Rendering)
        backend.snapshots.clear(); backend.snapshots += snapshot(EditState.Rendering, parts)
        assertEquals(parts, m.await { it.progress?.phase == EditProgress.Phase.Rendering }.progress)
        backend.snapshots.clear(); backend.snapshots += snapshot(EditState.Rendering, null)   // a poll without progress keeps what was shown
        Thread.sleep(80)
        assertEquals(parts, m.state.value.progress)
        backend.snapshots.clear(); backend.snapshots += snapshot(EditState.Ready)
        val done = m.await { it.phase is EditorPhase.Done }
        assertEquals(RenderMode.Final, (done.phase as EditorPhase.Done).mode)
        assertNull(done.progress)
    }
}
