package com.videomk.app

import com.videomk.app.core.*
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.double
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.*
import org.junit.Test

/**
 * R196 first-run clients (docs/FIRST_VIDEO_EXPERIENCE_DESIGN.md): the starter chips shown or hidden, what a starter sends (length, shape, look, language), the first video's own waiting
 * phrases, the reveal rule, the one-tap second video and the plain words of its refusals. All pure, no device.
 */
class FirstRunTest {
    private fun obj(text: String): JsonObject = Json.parseToJsonElement(text).jsonObject
    private fun <T> inSpanish(block: () -> T): T { Txt.provider = JvmStringProvider("es"); try { return block() } finally { Txt.provider = JvmStringProvider() } }

    private fun starters(lang: String) = if (lang == "es")
        """[{"id":"rainbow","title":"Cómo se forma un arcoíris","prompt":"Cómo se forma un arcoíris: la luz del sol entra en una gota.","look":"whiteboard","tag":"Boceto","second_look":"real","second_tag":"Imágenes reales"},
            {"id":"sky","title":"Por qué el cielo es azul","prompt":"Por qué el cielo es azul: el aire dispersa la luz azul.","look":"whiteboard","tag":"Boceto","second_look":"real","second_tag":"Imágenes reales"}]"""
    else """[{"id":"rainbow","title":"How a rainbow forms","prompt":"How a rainbow forms: sunlight enters a raindrop.","look":"whiteboard","tag":"Sketch","second_look":"real","second_tag":"Real footage"},
            {"id":"sky","title":"Why the sky is blue","prompt":"Why the sky is blue: the air scatters blue light.","look":"whiteboard","tag":"Sketch","second_look":"real","second_tag":"Real footage"},
            {"id":"vaccines","title":"How vaccines work","prompt":"How vaccines work: a harmless piece of a germ shows the body what to look for.","look":"whiteboard","tag":"Sketch"},
            {"id":"sleep","title":"Why we sleep","prompt":"Why we sleep: the brain sorts memories.","look":"whiteboard","tag":"Sketch"},
            {"id":"moon","title":"How the moon changes shape","prompt":"How the moon changes shape: we see a different part of the lit half each night.","look":"whiteboard","tag":"Sketch"}]"""

    private fun firstVideo(eligible: Boolean = true, allowed: Boolean = true, lang: String = "en", second: Boolean = true, paused: Boolean = false) =
        """"first_video":{"enabled":true,"eligible":$eligible,"allowed_here":$allowed,"policy":{"length_minutes":0.5,"look":"whiteboard","aspect":{"phone":"9:16","web":"16:9"},"questions":false,"free_max_seconds":45},
           "starters":${starters(lang)}${if (second) ""","second_video":{"param":"from_video","looks":["whiteboard","real"],"note":"Make it again."}""" else ""},"budget":{"paused":$paused}}"""

    private fun caps(first: String? = firstVideo(), picker: Boolean = true, shorts: Boolean = true, cap: Int? = 45): Capabilities = Capabilities.fromJson(obj("""{
        "aspects":[{"id":"16:9","ready":true},{"id":"9:16","ready":true}],"resolutions":[{"id":"1080p"}],
        "platforms":[{"id":"youtube","aspect":"16:9","resolution":"1080p"}${if (shorts) """,{"id":"shorts","aspect":"9:16","resolution":"1080p"}""" else ""}],
        "languages":[{"id":"en","label":"English"},{"id":"es","label":"Español"}],
        "lengths":{"presets":[0.25,0.5,0.75,1,3],"min_minutes":0.25,"max_minutes":12${cap?.let { ""","plan_max_seconds":$it""" } ?: ""}}
        ${if (picker) ""","looks":{"look":{"options":[{"id":"auto","label":"Auto"},{"id":"real","label":"Real"},{"id":"whiteboard","label":"Whiteboard"}]}}""" else ""}
        ${first?.let { ",$it" } ?: ""}}"""))

    private fun item(json: String) = VideoItem.fromJson(obj(json))

    // ---- what the server says

    @Test fun `capabilities carry the first video policy and five starters`() {
        val fv = caps().firstVideo!!
        assertTrue(fv.eligible); assertTrue(fv.allowedHere); assertTrue(fv.active); assertTrue(fv.secondVideo)
        assertEquals(0.5, fv.lengthMinutes, 0.0); assertEquals("whiteboard", fv.look); assertEquals("9:16", fv.phoneAspect)
        assertEquals(listOf("rainbow", "sky", "vaccines", "sleep", "moon"), fv.starters.map { it.id })
        assertEquals("How a rainbow forms", fv.starters[0].title); assertEquals("Sketch", fv.starters[0].tag); assertEquals("real", fv.starters[0].secondLook)
    }

    @Test fun `a server without the policy has no first video`() {
        assertNull(caps(first = null).firstVideo)
        assertNull(Capabilities.fromJson(obj("""{"aspects":[{"id":"16:9","ready":true}],"resolutions":[{"id":"1080p"}],"first_video":{"enabled":false}}""")).firstVideo)
        assertFalse(FirstRun.active(caps(first = null), hasVideos = false))
    }

    @Test fun `a malformed starter is left out and never fails the capabilities`() {
        val fv = FirstVideoCaps.fromJson(obj("""{"enabled":true,"eligible":true,"allowed_here":true,"starters":[{"id":"a","prompt":"Fine"},{"id":"","prompt":"No id"},{"id":"b"},"x",{"id":"a","prompt":"Dup"}]}"""))!!
        assertEquals(listOf("a"), fv.starters.map { it.id }); assertEquals("Fine", fv.starters[0].title)
    }

    // ---- the chips are shown or hidden

    @Test fun `starters show only for a person with no video whom the server lets make a first one here`() {
        assertTrue(FirstRun.active(caps(), hasVideos = false))
        assertFalse(FirstRun.active(caps(), hasVideos = true))                                   // something is making or finished
        assertFalse(FirstRun.active(caps(firstVideo(eligible = false)), hasVideos = false))     // the server says they already have a video
        assertFalse(FirstRun.active(caps(firstVideo(allowed = false)), hasVideos = false))      // not allowed on this platform
    }

    @Test fun `the field being empty and idle is when the chips are there`() {
        assertTrue(FirstRun.showStarters(active = true, textEmpty = true, typing = false, attached = false, listening = false, locked = false))
        assertFalse(FirstRun.showStarters(active = false, textEmpty = true, typing = false, attached = false, listening = false, locked = false))
        assertFalse(FirstRun.showStarters(true, textEmpty = false, typing = false, attached = false, listening = false, locked = false))
        assertFalse(FirstRun.showStarters(true, true, typing = true, attached = false, listening = false, locked = false))
        assertFalse(FirstRun.showStarters(true, true, false, attached = true, listening = false, locked = false))
        assertFalse(FirstRun.showStarters(true, true, false, false, listening = true, locked = false))
        assertFalse(FirstRun.showStarters(true, true, false, false, false, locked = true))
    }

    @Test fun `five chips on a tall window, three on a short one, none where not even a row fits`() {
        assertEquals(5, FirstRun.starterCount(800f, 5)); assertEquals(3, FirstRun.starterCount(500f, 5)); assertEquals(0, FirstRun.starterCount(300f, 5)); assertEquals(2, FirstRun.starterCount(800f, 2))
    }

    @Test fun `the chips follow the app language`() = inSpanish {
        val fv = caps(firstVideo(lang = "es")).firstVideo!!
        assertEquals("Cómo se forma un arcoíris", fv.starters[0].title); assertEquals("Boceto", fv.starters[0].tag)
        assertEquals("Cómo se forma un arcoíris, Boceto", Txt.s(com.videomk.app.R.string.first_starter_desc, fv.starters[0].title, fv.starters[0].tag!!))
    }

    // ---- what a starter sends

    private fun bodyFor(o: CreateOptions, c: Capabilities, prompt: String): JsonObject =
        GenerateBody.build(prompt, "r1", OptionsRules.forRequest(o, c, LookRules.Attached.NOTHING, true), emptyList(), null, emptyList(), null, null, emptyList(), emptyList(), emptyMap())

    @Test fun `a starter makes a 30 second vertical sketch in the app language`() {
        val c = caps(); val st = c.firstVideo!!.starters[0]
        val o = FirstRun.options(CreateDefaults.resolve(null, c), c)
        val b = bodyFor(o, c, st.prompt)
        assertEquals(0.5, b["target_minutes"]!!.jsonPrimitive.double, 0.0)
        assertEquals("9:16", b["aspect"]!!.jsonPrimitive.content); assertEquals("shorts", b["platform"]!!.jsonPrimitive.content)
        assertEquals("whiteboard", b["look"]!!.jsonPrimitive.content); assertEquals("en", b["language"]!!.jsonPrimitive.content)
        assertEquals(st.prompt, b["prompt"]!!.jsonPrimitive.content)
        for (k in listOf("media", "library_media", "video_assets", "deck", "own_media_only", "cast", "extras", "style", "watermark")) assertFalse("no $k on a first video", b.containsKey(k))
    }

    @Test fun `in Spanish the request says es`() = inSpanish {
        val c = caps(firstVideo(lang = "es")); val st = c.firstVideo!!.starters[0]
        val b = bodyFor(FirstRun.options(CreateDefaults.resolve(null, c), c), c, st.prompt)
        assertEquals("es", b["language"]!!.jsonPrimitive.content); assertEquals("9:16", b["aspect"]!!.jsonPrimitive.content); assertEquals(0.5, b["target_minutes"]!!.jsonPrimitive.double, 0.0)
    }

    @Test fun `the length is the nearest one the plan makes`() {
        val c = caps(cap = 30)
        assertEquals(0.5, FirstRun.options(CreateOptions(minutes = 3.0), c).minutes, 0.0)
        val tight = caps(cap = 15)   // a plan that makes 15 s only: the 30 s the policy wants is not possible, the longest it makes is used
        assertEquals(0.25, FirstRun.options(CreateOptions(minutes = 3.0), tight).minutes, 0.0)
    }

    @Test fun `vertical comes from the 9 16 format where the shorts platform is not listed`() {
        val c = caps(shorts = false)
        val o = FirstRun.options(CreateDefaults.resolve(null, c), c)
        assertEquals("9:16", o.aspect)
        val b = bodyFor(o, c, "x".repeat(12)); assertEquals("9:16", b["aspect"]!!.jsonPrimitive.content)
    }

    @Test fun `nothing is sent that the server does not list`() {
        val noVertical = Capabilities.fromJson(obj("""{"aspects":[{"id":"16:9","ready":true}],"resolutions":[{"id":"1080p"}],"platforms":[],"lengths":{"presets":[0.5,1]},${firstVideo()}}"""))
        val o = FirstRun.options(CreateDefaults.resolve(null, noVertical), noVertical)
        assertEquals("16:9", o.aspect); assertTrue(o.lookChoice.isAuto); assertEquals("auto", o.style); assertEquals(0.5, o.minutes, 0.0)
        assertEquals("auto", FirstRun.options(CreateOptions(), caps(picker = false)).style)   // no look list at all: the server's default sketch applies
    }

    @Test fun `the older style wish carries the sketch where there is no look picker`() {
        val c = Capabilities.fromJson(obj("""{"aspects":[{"id":"16:9","ready":true},{"id":"9:16","ready":true}],"resolutions":[{"id":"1080p"}],"platforms":[],"lengths":{"presets":[0.5]},
            "looks":{"style":{"default":"auto","options":[{"id":"auto","label":"Auto"},{"id":"whiteboard","label":"Whiteboard"}]}},${firstVideo()}}"""))
        val o = FirstRun.options(CreateOptions(), c)
        assertEquals("whiteboard", o.style)
        assertEquals("whiteboard", bodyFor(o, c, "Why the sky is blue").get("style")!!.jsonPrimitive.content)
    }

    @Test fun `a look the plan does not allow is not chosen for the person`() {
        val c = Capabilities.fromJson(obj("""{"aspects":[{"id":"16:9","ready":true},{"id":"9:16","ready":true}],"resolutions":[{"id":"1080p"}],"platforms":[],"lengths":{"presets":[0.5]},
            "looks":{"look":{"options":[{"id":"auto","label":"Auto"},{"id":"whiteboard","label":"Whiteboard","allowed":false}]}},${firstVideo()}}"""))
        assertTrue(FirstRun.options(CreateOptions(), c).lookChoice.isAuto)
    }

    @Test fun `the person can still change every default`() {
        val c = caps(); val o = FirstRun.options(CreateDefaults.resolve(null, c), c).copy(minutes = 0.75)
        assertEquals(0.75, bodyFor(o, c, "Why the sky is blue, in detail").get("target_minutes")!!.jsonPrimitive.double, 0.0)
    }

    // ---- the first video's waiting phrases

    @Test fun `a first video says two phrases of its own and keeps the rest`() {
        assertEquals("Sketching your video", Txt.s(FirstRun.sentenceRes(VideoStatus.Stage.VoiceAndVisuals)!!))
        assertEquals("Almost there", Txt.s(FirstRun.sentenceRes(VideoStatus.Stage.Rendering)!!))
        assertNull(FirstRun.sentenceRes(VideoStatus.Stage.Starting)); assertNull(FirstRun.sentenceRes(VideoStatus.Stage.Writing))   // "Getting started", "Finding the story" stay
    }

    @Test fun `the phrases are in Spanish too`() = inSpanish {
        assertEquals("Dibujando tu video", Txt.s(FirstRun.sentenceRes(VideoStatus.Stage.VoiceAndVisuals)!!)); assertEquals("Casi listo", Txt.s(FirstRun.sentenceRes(VideoStatus.Stage.Rendering)!!))
    }

    // ---- the reveal

    private val done = item("""{"video_id":"v1","status":"COMPLETE","duration_s":31}""")

    @Test fun `the reveal is for a finished first video, once`() {
        assertTrue(FirstRun.shouldReveal(done, setOf("v1"), emptySet()))
        assertFalse(FirstRun.shouldReveal(done, setOf("v1"), setOf("v1")))                                 // already shown
        assertFalse(FirstRun.shouldReveal(done, emptySet(), emptySet()))                                  // not the first video
        assertFalse(FirstRun.shouldReveal(item("""{"video_id":"v1","status":"RENDERING"}"""), setOf("v1"), emptySet()))
        assertTrue(FirstRun.shouldReveal(item("""{"video_id":"v9","status":"COMPLETE","first_video":true}"""), emptySet(), emptySet()))   // the item itself says so
    }

    @Test fun `sound is on only where the volume can be heard`() {
        assertEquals(1f, FirstRun.revealVolume(7), 0f); assertEquals(1f, FirstRun.revealVolume(1), 0f); assertEquals(0f, FirstRun.revealVolume(0), 0f)
    }

    // ---- the second video

    @Test fun `the one suggested next video is the other look`() {
        val c = caps()
        assertEquals(FirstRun.Second.Real, FirstRun.secondChip(done, c, setOf("v1"), emptySet()))                                                   // a sketch first (the policy), so real footage next
        assertEquals(FirstRun.Second.Sketch, FirstRun.secondChip(item("""{"video_id":"v1","status":"COMPLETE","look":{"applied":"real"}}"""), c, setOf("v1"), emptySet()))
        assertEquals(FirstRun.Second.Real, FirstRun.secondChip(item("""{"video_id":"v1","status":"COMPLETE","look":{"applied":"whiteboard"}}"""), c, setOf("v1"), emptySet()))
        assertEquals("See it as real footage", Txt.s(com.videomk.app.R.string.first_second_real)); assertEquals("See it as a sketch", Txt.s(com.videomk.app.R.string.first_second_sketch))
    }

    @Test fun `no second chip for another video, an unfinished one, a started one or a server that cannot`() {
        val c = caps()
        assertNull(FirstRun.secondChip(done, c, emptySet(), emptySet()))                                                         // not the first video
        assertNull(FirstRun.secondChip(item("""{"video_id":"v1","status":"RENDERING"}"""), c, setOf("v1"), emptySet()))
        assertNull(FirstRun.secondChip(done, c, setOf("v1"), setOf("v1")))                                                       // already tapped
        assertNull(FirstRun.secondChip(done, caps(firstVideo(second = false)), setOf("v1"), emptySet()))
        assertNull(FirstRun.secondChip(done, caps(first = null), setOf("v1"), emptySet()))
    }

    @Test fun `the second video is requested with the source video only`() {
        val b = FirstRun.secondBody("v1")
        assertEquals(setOf("from_video"), b.keys); assertEquals("v1", b["from_video"]!!.jsonPrimitive.content)
    }

    // ---- refusals in plain words

    @Test fun `the first video budget has the apps own sentence in both languages`() {
        val e = FollowUpRules.runCatching { result(429, """{"code":"first_video_budget_spent","message":"RAW SERVER TEXT","plan":"free"}""") }.exceptionOrNull() as ApiError
        assertTrue(e is ApiError.FirstVideoBudget)
        assertEquals("So many people are making their first video today that we are at the limit. Please try again tomorrow, your free video is waiting.", FirstRun.friendly(e))
        assertFalse(FirstRun.friendly(e).contains("RAW"))
        inSpanish { assertTrue(FirstRun.friendly(e).startsWith("Hoy hay tantas personas")) }
    }

    @Test fun `a 403 with its own plain sentence is shown as it is, a 403 with none says it plainly`() {
        val withCode = FollowUpRules.runCatching { result(403, """{"code":"free_unavailable","message":"Free videos are not available right now."}""") }.exceptionOrNull() as ApiError
        assertTrue(withCode is ApiError.Plan); assertEquals("Free videos are not available right now.", FirstRun.friendly(withCode))
        val bare = FollowUpRules.runCatching { result(403, """{"message":"Not allowed for this account."}""") }.exceptionOrNull() as ApiError
        assertTrue(bare is ApiError.Invalid); assertEquals("Not allowed for this account.", FirstRun.friendly(bare))
    }

    @Test fun `a video that is gone, not finished, or no credit each say so`() {
        assertEquals("That video was not found.", FirstRun.friendly(FollowUpRules.runCatching { result(404, """{"code":"not_found"}""") }.exceptionOrNull() as ApiError))
        assertEquals("That video is not finished yet.", FirstRun.friendly(FollowUpRules.runCatching { result(409, """{"code":"not_finished"}""") }.exceptionOrNull() as ApiError))
        assertTrue(FollowUpRules.runCatching { result(402, """{"balance":0,"needed":1}""") }.exceptionOrNull() is ApiError.InsufficientCredits)
        assertTrue(FollowUpRules.runCatching { result(500, "") }.exceptionOrNull() === ApiError.Server)
        assertTrue(FollowUpRules.runCatching { result(401, "") }.exceptionOrNull() === ApiError.Unauthorized)
        inSpanish { assertEquals("No encontramos ese video.", FirstRun.friendly(ApiError.NotFound)) }
    }

    @Test fun `an accepted second video is the new video`() {
        val s = FollowUpRules.result(202, """{"message":"workflow started","video_id":"v2"}""")
        assertEquals("v2", s.videoId); assertFalse(s.firstVideo)
        assertTrue(FollowUpRules.result(202, """{"video_id":"v3","first_video":true}""").firstVideo)
    }

    @Test fun `the budget refusal of Create is the same plain stop`() {
        val stop = CreateErrors.fromGenerate(ApiError.FirstVideoBudget("raw")) as CreateStop.Plan
        assertEquals("first_video_budget_spent", stop.code); assertFalse(stop.message.contains("raw")); assertTrue(stop.message.startsWith("So many people"))
    }

    // ---- the phone's memory

    @Test fun `the memory keeps ids only and never repeats`() {
        val s = MemoryFirstRunStore(); s.addFirst("v1"); s.addFirst("v1"); s.markRevealed("v1"); s.markSecondStarted("v1")
        assertEquals(setOf("v1"), s.firstIds()); assertEquals(setOf("v1"), s.revealed()); assertEquals(setOf("v1"), s.secondStarted())
    }
}
