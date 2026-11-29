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
        val problems = mutableListOf<CapsProblem?>()
        var fresh = 0
        var onWait: (Long) -> Unit = {}
        fun loader(slow: List<Long>) = CapsLoader(wait = { waits += it; onWait(it) }, slowRetryDelaysMs = slow)
        /** [slow] empty: only the quick 2/5/12 s tries (what R209 had); the quiet tail is tested on its own. */
        suspend fun run(api: IntakeApi, slow: List<Long> = emptyList()) =
            loader(slow).load(api, hasAnswer = { caps.fromServer }, apply = { caps = it; fresh++ }, state = { phases += it }, problem = { problems += it }, freshAnswers = { fresh })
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

    // ---- R217: the true reason, a sign-in is not a connection problem, the quiet automatic retry, and no error line after a later success

    @Test fun `classify says what happened instead of always blaming the connection`() {
        assertEquals(CapsProblem.Connection, CapsLoader.classify(ApiError.Network))
        assertEquals(CapsProblem.Connection, CapsLoader.classify(java.net.SocketTimeoutException("timeout")))
        assertEquals(CapsProblem.Connection, CapsLoader.classify(AuthException(AuthException.Kind.Network)))
        assertEquals(CapsProblem.Server, CapsLoader.classify(ApiError.Server))   // HTTP 502 from a Lambda that could not start (QA, 2026-11-29): the person's Wi-Fi was fine
        assertEquals(CapsProblem.Server, CapsLoader.classify(ApiError.Quota("busy")))
        assertEquals(CapsProblem.Server, CapsLoader.classify(ApiError.NotFound))
        assertEquals(CapsProblem.Server, CapsLoader.classify(kotlinx.serialization.SerializationException("not the options")))   // a 200 whose body cannot be read
        assertEquals(CapsProblem.SignIn, CapsLoader.classify(ApiError.Unauthorized))   // ApiClient already refreshed the token once and tried again
        assertEquals(CapsProblem.SignIn, CapsLoader.classify(AuthException(AuthException.Kind.SignedOut)))
        assertEquals(CapsProblem.SignIn, CapsLoader.classify(AuthException(AuthException.Kind.Failed)))
    }

    @Test fun `a server that keeps answering with an error is a Server problem, not a connection one`() = runTest {
        val s = Screen(); s.run(Api(mutableListOf({ throw ApiError.Server })))
        assertEquals(CapsPhase.Failed, s.phases.last()); assertEquals(CapsProblem.Server, s.problems.last()); assertEquals(listOf(2000L, 5000L, 12000L), s.waits)
        assertEquals(CapsNotice(CapsPhase.Failed, kept = false, problem = CapsProblem.Server), CapsLoader.notice(CapsPhase.Failed, s.caps, CapsProblem.Server))
    }

    @Test fun `a refused session says sign in at once, without waiting through the retries, and keeps the good answer`() = runTest {
        val s = Screen(); s.caps = GOOD; val api = Api(mutableListOf({ throw ApiError.Unauthorized }))
        s.run(api, slow = listOf(30_000L))
        assertEquals(1, api.calls); assertTrue(s.waits.isEmpty())   // nothing to wait for: ApiClient refreshed the token and tried once more already
        assertEquals(CapsPhase.Failed, s.phases.last()); assertEquals(CapsProblem.SignIn, s.problems.last()); assertEquals(GOOD, s.caps)
    }

    @Test fun `after the quick tries it keeps asking by itself, shows Loading while a try is out, and ends the line when one works`() = runTest {
        val s = Screen(); val answers = mutableListOf<() -> Capabilities>({ throw ApiError.Server }, { throw ApiError.Server }, { throw ApiError.Server }, { throw ApiError.Server }, { throw ApiError.Network }, { GOOD })
        val api = Api(answers)
        s.run(api, slow = listOf(30_000L, 30_000L, 60_000L))
        assertEquals(listOf(2000L, 5000L, 12000L, 30_000L, 30_000L), s.waits)   // the 60 s gap was never needed
        assertEquals(6, api.calls); assertEquals(GOOD, s.caps); assertEquals(CapsPhase.Ready, s.phases.last()); assertNull(s.problems.last())
        assertEquals(listOf(CapsPhase.Loading, CapsPhase.Failed, CapsPhase.Loading, CapsPhase.Failed, CapsPhase.Loading, CapsPhase.Ready), s.phases)   // visible: the line, "Loading options…", the line, "Loading options…", gone
        assertEquals(CapsProblem.Connection, s.problems[s.problems.size - 2])   // the last failed try was a network one: the line followed what happened
    }

    @Test fun `with a good answer on screen the quiet tries do not flash Loading over it`() = runTest {
        val s = Screen(); s.caps = GOOD
        s.run(Api(mutableListOf({ throw ApiError.Server }, { throw ApiError.Server }, { throw ApiError.Server }, { throw ApiError.Server }, { GOOD })), slow = listOf(30_000L))
        assertTrue(CapsPhase.Loading !in s.phases); assertEquals(CapsPhase.Ready, s.phases.last())
    }

    @Test fun `the quiet tries are finite and the line stays when they all fail`() = runTest {
        val s = Screen(); val api = Api(mutableListOf({ throw ApiError.Server }))
        s.run(api, slow = listOf(30_000L, 60_000L))
        assertEquals(4 + 2, api.calls); assertEquals(CapsPhase.Failed, s.phases.last()); assertEquals(CapsProblem.Server, s.problems.last())
    }

    @Test fun `a fresh answer another screen got meanwhile ends the line and stops the quiet tries`() = runTest {
        val s = Screen(); val api = Api(mutableListOf({ throw ApiError.Server }))
        s.onWait = { if (it == 30_000L) s.fresh++ }   // Library or Media got the options while this load was failing
        s.run(api, slow = listOf(30_000L, 60_000L))
        assertEquals(4, api.calls); assertEquals(CapsPhase.Ready, s.phases.last()); assertNull(s.problems.last())
        // and a failure that ends while another screen's answer is already in is not shown at all
        val late = Screen(); val lateApi = Api(mutableListOf({ throw ApiError.Network }))
        late.onWait = { if (it == 12000L) late.fresh++ }
        late.run(lateApi)
        assertEquals(CapsPhase.Ready, late.phases.last())
    }

    @Test fun `every notice has its own sentence in both languages and a server or sign-in problem never says check your connection`() {
        val res = java.io.File("src/main/res")
        for (dir in listOf("values", "values-es")) {
            val xml = java.io.File(res, "$dir/strings_create.xml").readText()
            for (k in listOf("caps_loading", "caps_failed", "caps_failed_kept", "caps_failed_server", "caps_failed_server_kept", "caps_failed_signin", "caps_try_again")) assertTrue("$dir $k", xml.contains("name=\"$k\""))
        }
        val en = java.io.File(res, "values/strings_create.xml").readText()
        fun text(k: String) = Regex("name=\"$k\">(.*?)</string>").find(en)!!.groupValues[1]
        assertFalse(text("caps_failed_server").contains("connection, then")); assertFalse(text("caps_failed_signin").contains("onnection"))
        assertTrue(text("caps_failed").contains("Check your connection"))
    }
}
