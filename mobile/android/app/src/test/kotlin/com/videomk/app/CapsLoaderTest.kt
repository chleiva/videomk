package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.test.runTest
import org.junit.Assert.*
import org.junit.Test

/** R209 (the Android half of R207): the capabilities load never turns a failure into the plain fallback, shows the last good answer at once, retries 2/5/12 s and says so. */
class CapsLoaderTest {
    private val GOOD = Capabilities(
        aspects = listOf(AspectInfo("16:9", "Landscape", true, false), AspectInfo("9:16", "Vertical", true, true)), resolutions = listOf(ResolutionInfo("1080p", "1080p")),
        platforms = listOf(PlatformInfo("shorts", "Shorts", "9:16", "1080p")), languages = emptyList(),
        videoUpload = VideoUploadCaps(true, true, false, 25, 25, 2, 150L * 1024 * 1024, 5, listOf("video/mp4"), null, null),
    )

    private class Api(val answers: MutableList<() -> Capabilities>, val cached: Capabilities? = null) : IntakeApi {
        var calls = 0
        override suspend fun capabilities(): Capabilities { val f = answers[minOf(calls++, answers.size - 1)]; return f() }
        override suspend fun brief(request: IntakeRequest): IntakeResult = IntakeResult.Ok(null)
        override fun cachedCapabilities(): Capabilities? = cached
    }

    private class Screen {
        var caps: Capabilities = Capabilities.FALLBACK
        val phases = mutableListOf<CapsPhase>()
        val waits = mutableListOf<Long>()
        fun loader() = CapsLoader(wait = { waits += it })
        suspend fun run(api: IntakeApi) = loader().load(api, hasAnswer = { caps.fromServer }, apply = { caps = it }, state = { phases += it })
    }

    @Test fun `the plain fallback knows nothing, so it is never an answer`() {
        assertFalse(Capabilities.FALLBACK.fromServer); assertTrue(GOOD.fromServer); assertTrue(Capabilities.NO_ENDPOINT.fromServer)
        val chips = CreatePlatforms.chips(Capabilities.FALLBACK)
        assertFalse(chips.first { it.id == "shorts" }.enabled)   // the table says "Soon" ONLY for what the server does not offer: the screen draws no pill while fromServer is false
        assertEquals(CapsNotice(CapsPhase.Loading, kept = false), CapsLoader.notice(CapsPhase.Loading, Capabilities.FALLBACK))
        assertNull(CapsLoader.notice(CapsPhase.Ready, GOOD)); assertNull(CapsLoader.notice(CapsPhase.Loading, GOOD))
    }

    @Test fun `a good answer is shown and nothing else is said`() = runTest {
        val s = Screen(); s.run(Api(mutableListOf({ GOOD })))
        assertEquals(GOOD, s.caps); assertEquals(CapsPhase.Ready, s.phases.last()); assertTrue(s.waits.isEmpty())
    }

    @Test fun `the last good answer shows at once, before the server answers, and a refresh replaces it`() = runTest {
        val s = Screen(); var seenWhileAsking: Capabilities? = null
        val fresh = GOOD.copy(maxPhotos = 40)
        s.run(Api(mutableListOf({ seenWhileAsking = s.caps; fresh }), cached = GOOD))
        assertEquals(GOOD, seenWhileAsking)   // the copy on the phone was on screen when the request went out
        assertEquals(fresh, s.caps); assertEquals(listOf(CapsPhase.Ready, CapsPhase.Ready), s.phases)
    }

    @Test fun `a failed refresh keeps the good answer, retries after 2, 5 and 12 seconds, then says so once with Try again`() = runTest {
        val s = Screen(); s.caps = GOOD
        val api = Api(mutableListOf({ throw ApiError.Network }))
        s.run(api)
        assertEquals(GOOD, s.caps)   // never overwritten with the fallback (the old getOrDefault(FALLBACK))
        assertEquals(listOf(2000L, 5000L, 12000L), s.waits); assertEquals(4, api.calls)
        assertEquals(CapsPhase.Failed, s.phases.last())
        assertEquals(CapsNotice(CapsPhase.Failed, kept = true), CapsLoader.notice(CapsPhase.Failed, s.caps))
    }

    @Test fun `a retry that works ends the line`() = runTest {
        val s = Screen(); val api = Api(mutableListOf({ throw ApiError.Server }, { throw ApiError.Network }, { GOOD }))
        s.run(api)
        assertEquals(GOOD, s.caps); assertEquals(listOf(2000L, 5000L), s.waits); assertEquals(CapsPhase.Ready, s.phases.last())
        assertTrue(CapsPhase.Failed !in s.phases)
    }

    @Test fun `with nothing known and every try failing the state is Failed, the pills stay away and nothing says coming soon`() = runTest {
        val s = Screen(); s.run(Api(mutableListOf({ throw ApiError.Network })))
        assertFalse(s.caps.fromServer); assertEquals(CapsPhase.Failed, s.phases.last()); assertEquals(CapsPhase.Loading, s.phases.first())
        assertEquals(CapsNotice(CapsPhase.Failed, kept = false), CapsLoader.notice(CapsPhase.Failed, s.caps))
        assertEquals(VideoEntry.Unknown, VideoRules.entry(s.caps.videoUpload, null, 0, known = s.caps.fromServer))   // clips: "loading", not "not available"
    }

    @Test fun `only when every try says not found and nothing is known does the plain table become the server's answer`() = runTest {
        val s = Screen(); s.run(Api(mutableListOf({ throw ApiError.NotFound })))
        assertEquals(Capabilities.NO_ENDPOINT, s.caps); assertTrue(s.caps.fromServer); assertEquals(CapsPhase.Ready, s.phases.last())
        val kept = Screen(); kept.caps = GOOD; kept.run(Api(mutableListOf({ throw ApiError.NotFound })))
        assertEquals(GOOD, kept.caps); assertEquals(CapsPhase.Failed, kept.phases.last())   // a good answer already on screen is never replaced by "no endpoint"
        val mixed = Screen(); mixed.run(Api(mutableListOf({ throw ApiError.NotFound }, { throw ApiError.Network }, { throw ApiError.NotFound }, { throw ApiError.NotFound })))
        assertFalse(mixed.caps.fromServer); assertEquals(CapsPhase.Failed, mixed.phases.last())
    }

    @Test fun `the copy on the phone is one per account and language`() {
        assertEquals("caps|me@x.org|en", CapsCache.key("Me@X.org", "en-US")); assertEquals("caps|me@x.org|es", CapsCache.key("me@x.org", "es"))
        assertEquals("caps|me|en", CapsCache.key(null, "en")); assertNotEquals(CapsCache.key("a@x.org", "en"), CapsCache.key("b@x.org", "en"))
    }
}
