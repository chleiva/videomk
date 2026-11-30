package com.videomk.app

import com.videomk.app.core.EditState
import com.videomk.app.core.EditorBeat
import com.videomk.app.core.EditorLimits
import com.videomk.app.core.EditorSnapshot
import com.videomk.app.core.ApiError
import com.videomk.app.core.SceneKind
import com.videomk.app.core.ScenePoster
import com.videomk.app.core.ScenePreviews
import com.videomk.app.core.parseObject
import com.videomk.app.ui.EditorPhase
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
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

private fun poster(n: Int, t0: Double? = n * 4.0, t1: Double? = n * 4.0 + 3.0) = ScenePoster("https://s/videos/u/v/scenes/b$n" + "_aaa_s.jpg?X-Amz-Signature=s$n", "https://s/videos/u/v/scenes/b$n" + "_aaa_l.jpg?X-Amz-Signature=l$n", t0, t1, 1080, 607)
private fun beat(id: String, kind: SceneKind? = SceneKind.Title, dur: Double? = 9.0, poster: ScenePoster? = null, narration: String = "one two three four five six seven") =
    EditorBeat(id, narration, kind, kind?.wire ?: "", duration = dur, poster = poster)

/** R260: the scene pictures of the editor (core/ScenePreview.kt, the poster fields of core/Editor.kt, the view model's second look). */
class ScenePosterModelTest {
    private fun beatJson(extra: String) = EditorBeat.fromJson(parseObject("""{"id":"b1","narration":"a b c d e f g","scene":{"type":"gallery","props":{}},"duration":9.0$extra}"""))

    @Test fun `a poster is read with both links, the range and the size`() {
        val b = beatJson(""","poster":{"small":"https://x/s.jpg?X=1","large":"https://x/l.jpg?X=1","t0":12.5,"t1":21.5,"w":1080,"h":607}""")
        val p = b.poster!!
        assertEquals("https://x/s.jpg?X=1", p.small); assertEquals("https://x/l.jpg?X=1", p.large)
        assertEquals(12.5, p.startS!!, 0.0); assertEquals(21.5, p.endS!!, 0.0); assertEquals(1080, p.width); assertEquals(607, p.height)
        assertEquals(1080f / 607f, p.aspect, 0.001f)
    }

    @Test fun `no poster, a null poster, a half poster or a link that is not https all mean the kind icon`() {
        assertNull(beatJson("").poster)
        assertNull(beatJson(""","poster":null""").poster)
        assertNull(beatJson(""","poster":{"small":"https://x/s.jpg"}""").poster)
        assertNull(beatJson(""","poster":{"small":"http://x/s.jpg","large":"https://x/l.jpg"}""").poster)
        assertNull(beatJson(""","poster":{"small":"file:///data/x.jpg","large":"https://x/l.jpg"}""").poster)
        assertNull(beatJson(""","poster":{"small":5,"large":true}""").poster)
        assertNull(beatJson(""","poster":"https://x/s.jpg"""").poster)
        assertEquals(SceneKind.Gallery, beatJson(""","poster":{}""").kind)   // the scene itself is untouched by a bad poster
    }

    @Test fun `a poster without a range or a size still works, at the 16 by 9 default`() {
        val p = beatJson(""","poster":{"small":"https://x/s.jpg","large":"https://x/l.jpg","w":0,"h":-4}""").poster!!
        assertNull(p.startS); assertNull(p.endS); assertNull(p.width); assertNull(p.height); assertEquals(16f / 9f, p.aspect, 0.0001f)
    }

    @Test fun `the answer says which revision the pictures are from and how many are still being made`() {
        fun snap(extra: String) = EditorSnapshot.fromJson(parseObject("""{"video_id":"v","rev":3,"edit_state":"READY","title":"T","beats":[]$extra}"""))
        val s = snap(""","posters":{"rev":2,"pending":5}""")
        assertEquals(2, s.postersRev); assertEquals(5, s.postersPending)
        assertEquals(0, snap("").postersPending); assertNull(snap("").postersRev)                                     // a server from before R260
        assertEquals(0, snap(""","posters":{"rev":null,"pending":-3}""").postersPending); assertNull(snap(""","posters":{"rev":null,"pending":0}""").postersRev)
    }

    @Test fun `position and the arrows follow the list and stop at its ends`() {
        val beats = (1..4).map { beat("b$it") }
        assertEquals(1 to 4, ScenePreviews.position(beats, "b1")); assertEquals(4 to 4, ScenePreviews.position(beats, "b4")); assertNull(ScenePreviews.position(beats, "nope"))
        assertNull(ScenePreviews.neighbour(beats, "b1", -1)); assertEquals("b2", ScenePreviews.neighbour(beats, "b1", 1))
        assertEquals("b2", ScenePreviews.neighbour(beats, "b3", -1)); assertEquals("b4", ScenePreviews.neighbour(beats, "b3", 1)); assertNull(ScenePreviews.neighbour(beats, "b4", 1))
        assertNull(ScenePreviews.neighbour(beats, "nope", 1)); assertNull(ScenePreviews.neighbour(emptyList(), "b1", 1))
    }

    @Test fun `walking forward through all the scenes visits each once, and back again`() {
        val beats = (1..22).map { beat("b$it") }
        val seen = mutableListOf("b1")
        while (true) seen += ScenePreviews.neighbour(beats, seen.last(), 1) ?: break
        assertEquals(beats.map { it.id }, seen)
        val back = mutableListOf("b22")
        while (true) back += ScenePreviews.neighbour(beats, back.last(), -1) ?: break
        assertEquals(beats.map { it.id }.reversed(), back)
    }

    @Test fun `after a reorder or a delete the arrows follow the new order`() {
        val beats = listOf(beat("c"), beat("a"), beat("d"))   // b was deleted, c moved first
        assertEquals("a", ScenePreviews.neighbour(beats, "c", 1)); assertEquals("c", ScenePreviews.neighbour(beats, "a", -1)); assertNull(ScenePreviews.position(beats, "b"))
        assertEquals(2 to 3, ScenePreviews.position(beats, "a"))
    }

    @Test fun `the cache key is the file, not the signed link`() {
        val k1 = ScenePreviews.cacheKey("scene-s", "https://bucket.s3.eu-west-1.amazonaws.com/videos/u/v/scenes/b1_aaa_s.jpg?X-Amz-Signature=1&X-Amz-Date=20261130")
        val k2 = ScenePreviews.cacheKey("scene-s", "https://bucket.s3.eu-west-1.amazonaws.com/videos/u/v/scenes/b1_aaa_s.jpg?X-Amz-Signature=2&X-Amz-Date=20261201")
        assertEquals(k1, k2)   // a new answer, a new link, the same picture: a cache hit
        assertNotEquals(k1, ScenePreviews.cacheKey("scene-s", "https://bucket.s3.eu-west-1.amazonaws.com/videos/u/v/scenes/b1_bbb_s.jpg?X-Amz-Signature=2"))   // an edited scene has a new file name
        assertNotEquals(k1, ScenePreviews.cacheKey("scene-l", "https://bucket.s3.eu-west-1.amazonaws.com/videos/u/v/scenes/b1_aaa_s.jpg"))
        assertFalse(k1.contains("Signature") && k1.contains("X-Amz"))
    }

    @Test fun `a scene plays only when its pictures come from the video the editor holds a link to`() {
        val b = beat("b1", poster = poster(2))
        val pb = ScenePreviews.playback(b, "https://x/final.mp4?sig", finalRev = 3, postersRev = 3)!!
        assertEquals("https://x/final.mp4?sig", pb.url); assertEquals(8000L, pb.startMs); assertEquals(11000L, pb.endMs)
        assertNull(ScenePreviews.playback(b, "https://x/final.mp4", 3, 2))              // the pictures are from an older publish: another picture at those seconds
        assertNull(ScenePreviews.playback(b, "https://x/final.mp4", null, null))
        assertNull(ScenePreviews.playback(b, null, 3, 3)); assertNull(ScenePreviews.playback(b, "http://x/final.mp4", 3, 3)); assertNull(ScenePreviews.playback(b, "file:///x.mp4", 3, 3))
        assertNotNull(ScenePreviews.playback(b, "file:///x.mp4", 3, 3, allowFile = true))   // the debug build's fake server only
        assertNull(ScenePreviews.playback(beat("b1"), "https://x/final.mp4", 3, 3))        // no picture, no range
        assertNull(ScenePreviews.playback(beat("b1", poster = poster(2, t0 = null)), "https://x/final.mp4", 3, 3))
        assertNull(ScenePreviews.playback(beat("b1", poster = poster(2, t0 = 5.0, t1 = 5.3)), "https://x/final.mp4", 3, 3))   // shorter than half a second
        assertNull(ScenePreviews.playback(beat("b1", poster = poster(2, t0 = -1.0, t1 = 5.0)), "https://x/final.mp4", 3, 3))
    }

    @Test fun `merging puts new pictures on the same scenes and leaves a persons edits alone`() {
        val current = listOf(beat("a", narration = "my own unsent words here now ok"), beat("b", poster = poster(1)), beat("c"))
        val fresh = listOf(beat("a", poster = poster(7), narration = "the old words"), beat("b"), beat("zzz", poster = poster(9)))
        val m = ScenePreviews.mergePosters(current, fresh)
        assertEquals(listOf("a", "b", "c"), m.map { it.id })
        assertEquals("my own unsent words here now ok", m[0].narration); assertEquals(poster(7), m[0].poster)
        assertEquals(poster(1), m[1].poster)   // no poster in the new answer: the one it has stays
        assertNull(m[2].poster)
    }
}

@OptIn(ExperimentalCoroutinesApi::class)
class ScenePosterViewModelTest {
    private lateinit var backend: FakeBackend
    private val words = "one two three four five six seven"

    private fun snapshot(withPosters: Int, pending: Int, rev: Int = 1, finalUrl: String = "https://x/final.mp4?a") = EditorSnapshot(
        "v1", rev, EditState.Ready, null, "Title", true, (1..4).map { beat("b$it", poster = if (it <= withPosters) poster(it) else null, narration = "$words $it") },
        EditorLimits(), finalUrl = finalUrl, finalRev = 1, postersRev = 1, postersPending = pending,
    )

    @Before fun setUp() { Dispatchers.setMain(Dispatchers.Unconfined); backend = FakeBackend() }
    @After fun tearDown() { Dispatchers.resetMain() }

    private fun vm() = EditorViewModel("v1", backend, {}, pollMillis = 1, posterMillis = 1)
    private fun EditorViewModel.await(pred: (com.videomk.app.ui.EditorState) -> Boolean) = runBlocking { withTimeout(5000) { state.first(pred) } }

    @Test fun `pictures still being made are asked for again and put on their scenes`() {
        backend.snapshots += snapshot(withPosters = 2, pending = 2); backend.snapshots += snapshot(withPosters = 4, pending = 0, finalUrl = "https://x/final.mp4?b")
        val m = vm()
        val s = m.await { it.phase == EditorPhase.Editing && it.beats.all { b -> b.poster != null } }
        assertEquals(0, s.postersPending); assertEquals("https://x/final.mp4?b", s.snapshot!!.finalUrl)
        assertFalse(s.isDirty)   // a picture is not an edit
        assertTrue(s.snapshot!!.beats.all { it.poster != null })
    }

    @Test fun `unsent edits survive the second look`() {
        backend.snapshots += snapshot(withPosters = 1, pending = 3); backend.snapshots += snapshot(withPosters = 4, pending = 0)
        val m = vm(); m.await { it.phase == EditorPhase.Editing }
        m.setNarration("b2", "my own words typed while the pictures arrive ok")
        val s = m.await { it.beats.all { b -> b.poster != null } }
        assertEquals("my own words typed while the pictures arrive ok", s.beats[1].narration)
        assertTrue(s.isEdited("b2")); assertEquals(1, s.ops.size)
    }

    @Test fun `it gives up after a few looks and never loops`() {
        var calls = 0
        backend.snapshots += snapshot(withPosters = 0, pending = 4)   // FakeBackend repeats the last snapshot: always pending
        val counting = object : com.videomk.app.core.Backend by backend {
            override suspend fun editorSnapshot(videoId: String): EditorSnapshot { calls++; return backend.editorSnapshot(videoId) }
        }
        val m = EditorViewModel("v1", counting, {}, pollMillis = 1, posterMillis = 1)
        m.await { it.phase == EditorPhase.Editing }
        runBlocking { withTimeout(5000) { while (calls < 1 + ScenePreviews.MAX_REFETCH) kotlinx.coroutines.delay(5) }; kotlinx.coroutines.delay(150) }
        assertEquals(1 + ScenePreviews.MAX_REFETCH, calls)
    }

    @Test fun `a failed second look stops quietly and the icons stay`() {
        backend.snapshots += snapshot(withPosters = 1, pending = 3)
        val failing = object : com.videomk.app.core.Backend by backend {
            var n = 0
            override suspend fun editorSnapshot(videoId: String): EditorSnapshot { if (n++ == 0) return backend.editorSnapshot(videoId); throw ApiError.Network }
        }
        val m = EditorViewModel("v1", failing, {}, pollMillis = 1, posterMillis = 1)
        runBlocking { m.await { it.phase == EditorPhase.Editing }; kotlinx.coroutines.delay(200) }
        assertEquals(EditorPhase.Editing, m.state.value.phase); assertNull(m.state.value.banner); assertEquals(1, m.state.value.beats.count { it.poster != null })
    }

    @Test fun `no second look when nothing is pending`() {
        var calls = 0
        backend.snapshots += snapshot(withPosters = 4, pending = 0)
        val counting = object : com.videomk.app.core.Backend by backend {
            override suspend fun editorSnapshot(videoId: String): EditorSnapshot { calls++; return backend.editorSnapshot(videoId) }
        }
        val m = EditorViewModel("v1", counting, {}, pollMillis = 1, posterMillis = 1)
        runBlocking { m.await { it.phase == EditorPhase.Editing }; kotlinx.coroutines.delay(150) }
        assertEquals(1, calls)
    }

    @Test fun `playback comes from the published video of the same revision`() {
        backend.snapshots += snapshot(withPosters = 4, pending = 0)
        val m = vm(); val s = m.await { it.phase == EditorPhase.Editing }
        assertNotNull(s.playback(s.beats[0])); assertEquals(4000L, s.playback(s.beats[0])!!.startMs); assertEquals(7000L, s.playback(s.beats[0])!!.endMs)
        assertNull(s.copy(snapshot = s.snapshot!!.copy(postersRev = 0)).playback(s.beats[0]))
    }
}
