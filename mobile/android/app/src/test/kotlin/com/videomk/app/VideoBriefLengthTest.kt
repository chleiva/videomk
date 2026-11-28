package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import mockwebserver3.MockWebServer
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

/**
 * 28 Nov 2026: the clarifying-question call sends `video_assets` (the READY clips of the draft, same ids and cap as generate); and the length the person chose
 * is the length that goes on the wire, for every chip, in the check, in generate and in the idempotency key (a 30 s Create once went out as 1 minute).
 */
class VideoBriefLengthTest {
    private lateinit var server: MockWebServer
    private lateinit var api: ApiClient
    private val chips = listOf(0.25, 0.5, 0.75, 1.0, 2.0, 3.0, 5.0, 8.0, 12.0)   // capabilities.lengths.presets: 15 s, 30 s, 45 s, 1, 2, 3, 5, 8, 12 min

    @Before fun setUp() { server = MockWebServer().apply { start() }; api = ApiClient(configFor(server), FixedAuth(), appVersion = "9.9") }
    @After fun tearDown() { server.close() }

    private fun clip(id: String, phase: ClipPhase, serverId: String?) = ClipEntry(id = id, phase = phase, serverId = serverId)

    // ---- video_assets in the question step

    @Test fun `the check request carries the ready clip ids as video_assets, and none when there are no clips`() {
        val with = IntakeRequest("A day at the fair", CreateOptions(), 0, clipIds = listOf("c1", "c2")).toJson()
        assertEquals(listOf("c1", "c2"), with["video_assets"]!!.jsonArray.map { it.jsonPrimitive.content })
        assertEquals(0, with["media_count"]!!.jsonPrimitive.content.toInt())
        assertFalse("video_assets" in IntakeRequest("A day at the fair", CreateOptions(), 0).toJson())
        assertFalse("video_assets" in IntakeRequest("A day at the fair", CreateOptions(), 3, listOf(Answer.Skip("tone"))).toJson())
    }

    @Test fun `later turns of the question flow send the clips again next to all the answers`() {
        val body = IntakeRequest("A day at the fair", CreateOptions(), 0, listOf(Answer.Option("audience", "kids", "Kids")), clipIds = listOf("c1")).toJson()
        assertEquals(listOf("c1"), body["video_assets"]!!.jsonArray.map { it.jsonPrimitive.content }); assertEquals(1, body["answers"]!!.jsonArray.size)
    }

    @Test fun `the clips of the check are the ready ones only, deduplicated and capped like generate`() {
        val entries = listOf(
            clip("a", ClipPhase.Ready, "s1"), clip("b", ClipPhase.Analysing(), "s2"), clip("c", ClipPhase.Uploading(1, 2), null),
            clip("d", ClipPhase.Failed(ClipFailure(VideoProblem.Other)), "s4"), clip("e", ClipPhase.Ready, "s1"), clip("f", ClipPhase.Ready, "s6"), clip("g", ClipPhase.Ready, "s7"),
        )
        assertEquals(listOf("s1", "s6"), ClipRequests.videoAssets(entries, 2))
        assertEquals(listOf("s1", "s6", "s7"), ClipRequests.videoAssets(entries, 5))
        assertTrue(ClipRequests.videoAssets(listOf(clip("b", ClipPhase.Analysing(), "s2")), 2).isEmpty())
    }

    @Test fun `a clip still preparing makes Create wait, a ready or failed one does not`() {
        listOf<ClipPhase>(ClipPhase.Inspecting, ClipPhase.AskSound, ClipPhase.Queued, ClipPhase.Preparing, ClipPhase.Uploading(0, 1), ClipPhase.Analysing()).forEach { assertTrue("$it", it.busy) }
        assertFalse(ClipPhase.Ready.busy)
    }

    @Test fun `the check wire body has video_assets next to the options`() = runBlocking {
        server.enqueue(mockwebserver3.MockResponse.Builder().code(200).body("""{"status":"ok","brief":{}}""").build())
        api.brief(IntakeRequest("A day at the fair", CreateOptions(minutes = 0.5), 0, clipIds = listOf("c1", "c2")).toJson())
        val r = server.takeRequest()
        assertEquals("/prod/users/user-1/videos/brief", r.url.encodedPath)
        val b = Json.parseToJsonElement(r.body!!.utf8()).jsonObject
        assertEquals(listOf("c1", "c2"), b["video_assets"]!!.jsonArray.map { it.jsonPrimitive.content })
        assertEquals(0.5, b["options"]!!.jsonObject["target_minutes"]!!.jsonPrimitive.content.toDouble(), 0.0)
    }

    // ---- every length chip

    @Test fun `every length chip goes to the check and to generate unchanged`() = runBlocking {
        for (m in chips) {
            val chosen = DeckOptions.chooseLength(CreateOptions(minutes = 1.0, resolution = "2160p"), m)
            assertEquals("chip $m", m, chosen.minutes, 0.0)
            val check = IntakeRequest("A day at the fair", chosen, 0, clipIds = listOf("c1", "c2")).toJson()["options"]!!.jsonObject
            assertEquals("check $m", m, check["target_minutes"]!!.jsonPrimitive.content.toDouble(), 0.0)
            server.enqueue(mockwebserver3.MockResponse.Builder().code(202).body("""{"video_id":"v"}""").build())
            api.startVideo("A day at the fair", "req-$m", chosen, clipIds = listOf("c1", "c2"))
            val b = Json.parseToJsonElement(server.takeRequest().body!!.utf8()).jsonObject
            assertEquals("generate $m", m, b["target_minutes"]!!.jsonPrimitive.content.toDouble(), 0.0)
            assertEquals(listOf("c1", "c2"), b["video_assets"]!!.jsonArray.map { it.jsonPrimitive.content })
            assertEquals("2160p", b["resolution"]!!.jsonPrimitive.content)   // the resolution the person chose is sent as chosen
        }
    }

    @Test fun `the shortest lengths survive the server lists, the plan check and the remembered choice`() {
        val caps = Capabilities.FALLBACK.copy(presets = chips)
        for (m in chips) {
            assertEquals("plan $m", m, CreateDefaults.withinPlan(m, caps), 0.0)
            val stored = CreatePrefs.fromJson(CreatePrefs.of(CreateOptions(minutes = m)).toJson())!!
            assertEquals("stored $m", m, CreateDefaults.resolve(stored, caps).minutes, 0.0)
        }
    }

    // ---- the affordability fix must never lengthen the video

    @Test fun `30 s at 4K with one credit is not sent to one minute`() {
        val o = CreateOptions(minutes = 0.5, resolution = "2160p", creditsMultiplier = 2)
        val s = ComposerLogic.status("A short film about my golden retriever's first summer", o, 1, 0, false, false, lengths = chips)
        assertEquals(StatusKind.NotAffordable, s.kind); assertFalse(s.sendReady)
        assertNull("no length pays at 4K with 1 credit: no length is offered", s.fix!!.minutes); assertTrue(s.fix!!.addCredits)
    }

    @Test fun `the fix is a shorter length priced with the resolution, never a longer one`() {
        fun fix(m: Double, balance: Int, mult: Int) = ComposerLogic.status("A short film about my golden retriever's first summer", CreateOptions(minutes = m, creditsMultiplier = mult), balance, 0, false, false, lengths = chips).fix
        assertEquals(3.0, fix(8.0, 3, 1)!!.minutes!!, 0.0)
        assertEquals(1.0, fix(5.0, 2, 2)!!.minutes!!, 0.0)   // 4K: 1 minute costs 2
        for (m in chips) for (balance in 1..4) for (mult in 1..2) {
            val o = CreateOptions(minutes = m, creditsMultiplier = mult)
            val s = ComposerLogic.status("A short film about my golden retriever's first summer", o, balance, 0, false, false, lengths = chips)
            s.fix?.minutes?.let { f ->
                assertTrue("fix $f for chip $m, balance $balance, x$mult is not longer than asked", f <= m + 1e-9)
                assertTrue("fix $f pays", Lengths.credits(f) * mult <= balance)
            }
        }
    }

    @Test fun `no credits at all is still the plain no credits message`() {
        val s = ComposerLogic.status("A short film about my golden retriever's first summer", CreateOptions(minutes = 0.5), 0, 0, false, false, lengths = chips)
        assertEquals(StatusKind.NoCredits, s.kind); assertTrue(s.fix!!.addCredits)
    }
}
