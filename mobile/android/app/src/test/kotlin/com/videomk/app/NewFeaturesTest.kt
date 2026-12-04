package com.videomk.app

import com.videomk.app.core.*
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.*
import org.junit.Test
import java.io.File

/**
 * The 4 Dec 2026 features (docs/ANDROID_NEW_FEATURES.md), pure rules, against the REAL QA answers (`fixtures/capabilities_qa_2026_12_04_{en,es}.json` and `understood_fixture.json`, the same files
 * the iPhone tests read). No screen, no network, no model.
 */
class NewFeaturesTest {
    private fun obj(text: String): JsonObject = Json.parseToJsonElement(text).jsonObject
    private fun fixture(name: String): JsonObject = obj(File("src/test/resources/fixtures/$name").readText())
    private fun caps(lang: String = "en"): Capabilities = Capabilities.fromJson(fixture("capabilities_qa_2026_12_04_$lang.json"))
    private val understoodFx get() = fixture("understood_fixture.json")
    private fun understood(name: String, lang: String = "en"): List<UnderstoodLine> {
        val e = understoodFx.obj("understood")!!.obj(name)!!
        return UnderstoodLines.parse((e.obj(lang) ?: e)["understood"])
    }
    private fun delivery(name: String, lang: String = "en"): DeliveryView? { val e = understoodFx.obj("delivery")!!.obj(name)!!; return DeliveryView.parse(e.obj(lang) ?: e) }

    // ---- 2. understood lines and the delivery record

    @Test fun theRealAnswersParseIntoAtMostFourKnownLines() {
        assertTrue(understood("none").isEmpty())
        assertEquals(listOf("music.off"), understood("one").map { it.code })
        val four = understood("four"); assertEquals(4, four.size); assertTrue(four.all { it.line.isNotEmpty() })
        val setting = understood("setting").first(); assertEquals(UnderstoodLine.Kind.Setting, setting.kind); assertTrue(setting.fromForm)
        val o = understood("offer").first { it.kind == UnderstoodLine.Kind.Offer }
        assertEquals("Use", o.action); assertEquals(UnderstoodLine.Change("tiktok", "9:16"), o.apply)
        assertTrue(understood("four", "es").isNotEmpty())
    }

    @Test fun anythingMalformedIsNoLine() {
        assertTrue(UnderstoodLines.parse(null).isEmpty())
        assertTrue(UnderstoodLines.parse(JsonPrimitive("x")).isEmpty())
        val raw = Json.parseToJsonElement("""[
            {"code":"a","kind":"unknown","line":"?"}, {"code":"b","kind":"applied","line":""},
            {"code":"c","kind":"applied","line":"One"}, {"code":"c","kind":"applied","line":"Again"},
            {"code":"o1","kind":"offer","line":"TikTok?","action":"Use"},
            {"code":"o2","kind":"offer","line":"TikTok?","action":"Use","apply":{"platform":"tiktok"}},
            {"code":"o3","kind":"offer","line":"Shorts?","action":"Use","apply":{"aspect":"9:16"}},
            {"code":"q","kind":"ask","line":"As written?","answers":[{"id":"as_written","label":"As written"}]},
            {"code":"d","kind":"noted","line":"Two"}, {"code":"e","kind":"applied","line":"Three"}, {"code":"f","kind":"applied","line":"Five"}]""")
        assertEquals(listOf("c", "o2", "d", "e"), UnderstoodLines.parse(raw).map { it.code })
    }

    @Test fun theOfferChangesOnlyThePlatformAndShapeAndIsDroppedWhenItChangesNothing() {
        val c = caps()
        val o = CreateOptions(minutes = 2.0, resolution = "1080p")
        val next = UnderstoodLines.applyOffer(o, c, UnderstoodLine.Change("tiktok", "9:16"))!!
        assertEquals("tiktok", next.platform); assertEquals("9:16", next.aspect); assertEquals(2.0, next.minutes, 0.0); assertEquals("1080p", next.resolution)
        assertNull(UnderstoodLines.applyOffer(next, c, UnderstoodLine.Change("tiktok", "9:16")))
        assertTrue(UnderstoodLines.usable(understood("offer"), next, c).none { it.kind == UnderstoodLine.Kind.Offer })
        assertNull(UnderstoodLines.applyOffer(o, c, UnderstoodLine.Change("myspace")))
        assertNull(UnderstoodLines.applyOffer(o, c, UnderstoodLine.Change("other")))
        assertEquals("1:1", UnderstoodLines.applyOffer(o, c, UnderstoodLine.Change(aspect = "1:1"))?.aspect)
    }

    @Test fun theCountdownGetsOneSecondPerLine() {
        assertEquals(5, UnderstoodLines.confirmSeconds(0)); assertEquals(7, UnderstoodLines.confirmSeconds(2)); assertEquals(9, UnderstoodLines.confirmSeconds(9))
        assertEquals(10, ConfirmState.seconds(true, UnderstoodLines.confirmSeconds(3)))   // the screen reader minimum stays
    }

    @Test fun theDeliveryRecordPutsChangesFirstAndOpensOnlyWhenAdapted() {
        assertNull(delivery("none"))
        val asked = delivery("as_asked")!!; assertFalse(asked.adapted); assertTrue(asked.rows.all { it.status == DeliveryRow.Status.Applied && it.line == null })
        val adapted = delivery("adapted")!!; assertTrue(adapted.adapted); assertTrue(adapted.rows.first().changed)
        assertTrue(adapted.rows.size <= DeliveryView.MAX_ROWS)
        val idx = adapted.rows.indexOfFirst { !it.changed }; assertTrue(adapted.rows.drop(idx).none { it.changed })
        assertNotNull(delivery("adapted", "es"))
    }

    // ---- 6. script mode

    @Test fun theScriptQuestionNeedsItsTwoAnswersAndMakesTheCardWait() {
        val ask = understood("script_ask")
        val q = ask.first { it.kind == UnderstoodLine.Kind.Ask }
        assertEquals(listOf(ScriptAnswer.AsWritten, ScriptAnswer.About), q.answers.map { it.id })
        assertTrue(UnderstoodLines.waitsForAnswer(ask))
        assertEquals(ScriptAnswer.AsWritten, UnderstoodLines.cardAnswers(ask).first().id)   // the filled one first
        if (ask.size == 1) assertFalse(UnderstoodLines.showsCaption(ask))
        val done = understood("script_as_written")
        assertFalse(UnderstoodLines.waitsForAnswer(done)); assertTrue(done.any { it.code == "script.as_written" && it.kind == UnderstoodLine.Kind.Applied })
        val long = understood("script_too_long")
        assertEquals(listOf(ScriptAnswer.About), long.first { it.code == "script.too_long" }.answers.map { it.id }); assertTrue(UnderstoodLines.waitsForAnswer(long))
        assertTrue(understood("script_ask", "es").first { it.kind == UnderstoodLine.Kind.Ask }.line.isNotEmpty())
    }

    @Test fun scriptModeTravelsInTheReviewTheQuoteAndCreate() {
        val o = CreateOptions(scriptMode = "as_written")
        val ready = OptionsRules.forRequest(o, caps(), LookRules.Attached(false, false), false, appLanguage = "en")
        assertEquals("as_written", GenerateBody.build("words", "r", ready, emptyList(), null, emptyList(), null, null, emptyList(), emptyList(), emptyMap()).str("script_mode"))
        assertEquals("as_written", IntakeRequest("words", ready, 0).toJson().obj("options")!!.str("script_mode"))
        assertEquals("as_written", QuoteRules.inputs(ready, emptyList(), emptyMap(), emptyList(), 0, pendingVideoSeconds = emptyList(), usedSeconds = 30).toJson().str("script_mode"))
        // auto (or anything unknown) sends nothing
        val auto = OptionsRules.forRequest(CreateOptions(scriptMode = "maybe"), caps(), LookRules.Attached(false, false), false, appLanguage = "en")
        assertNull(GenerateBody.build("words", "r", auto, emptyList(), null, emptyList(), null, null, emptyList(), emptyList(), emptyMap())["script_mode"])
    }

    // ---- 5. voice, no narration, pace, mood, track

    @Test fun theSoundCapsOfQaParseAndEverySampleIsBundled() {
        val s = caps().sound!!
        assertTrue(s.voices["en"]!!.size >= 2); assertTrue(s.voices["es"]!!.size >= 2); assertNull(s.voices["fi"])
        assertTrue(s.moods.isNotEmpty()); assertTrue(s.moods.none { it.id == "auto" })
        assertTrue(s.tracks.all { t -> s.moods.any { it.id == t.mood } })
        val previews = File("../../../frontend/public/previews")
        val all = s.voices.values.flatten().mapNotNull { it.preview } + s.tracks.mapNotNull { it.preview } + (caps("es").sound?.voices?.values?.flatten()?.mapNotNull { it.preview } ?: emptyList())
        assertTrue(all.isNotEmpty())
        for (p in all) assertTrue("missing sample $p", File(previews, p).isFile)
        assertEquals("Ruth", s.voices["en"]!!.first().id)
    }

    @Test fun previewsAreOnlyPlainBundledPaths() {
        assertEquals("voice/en/Ruth.mp3", SoundCaps.previewPath("voice/en/Ruth.mp3"))
        for (bad in listOf("https://x/y.mp3", "voice/../../etc.mp3", "music/a.wav", "other/a.mp3", "voice/a b.mp3")) assertNull(bad, SoundCaps.previewPath(bad))
    }

    @Test fun onlyAChosenSoundIsSentAndItFollowsTheLanguage() {
        val c = caps(); val s = c.sound!!
        assertEquals(emptyMap<String, String>(), SoundRules.request(SoundChoice(), s, "en", false))
        assertEquals(mapOf("voice" to "Ruth"), SoundRules.request(SoundChoice(voice = "Ruth"), s, "en", false))
        assertEquals(emptyMap<String, String>(), SoundRules.request(SoundChoice(voice = "Ruth"), s, "es", false))   // a voice of another language goes back to the default
        val mood = s.moods.first().id; val track = s.tracks.first { it.mood == mood }.id
        assertEquals(mapOf("music_mood" to mood, "music_track" to track), SoundRules.request(SoundChoice(mood = mood, track = track), s, "en", false))
        assertEquals(emptyMap<String, String>(), SoundRules.request(SoundChoice(mood = mood, track = track), s, "en", true))   // Music Off: nothing of it
        val other = s.moods.first { it.id != mood }.id
        assertNull(SoundRules.chooseMood(SoundChoice(mood = mood, track = track), other, s).track)
        assertEquals("en", SoundRules.voiceLanguage("auto", "en-GB")); assertEquals("es", SoundRules.voiceLanguage("es", "en"))
        assertEquals(1, SoundRules.changed(SoundChoice(voice = "Matthew"), s, "en", false))
        // no narration: no pace; pace alone is sent
        if (s.noNarration != null && s.pace != null) {
            assertEquals(mapOf("voice" to "none"), SoundRules.request(SoundChoice(voice = "none", pace = "faster"), s, "en", false))
            assertEquals(mapOf("pace" to "faster"), SoundRules.request(SoundChoice(pace = "faster"), s, "en", false))
        }
        // the request body: through OptionsRules.forRequest, so a hidden choice never reaches generate
        val ready = OptionsRules.forRequest(CreateOptions(language = "en", sound = SoundChoice(voice = "Matthew", mood = mood)), c, LookRules.Attached(false, false), false, appLanguage = "en")
        val body = GenerateBody.build("words", "r", ready, emptyList(), null, emptyList(), null, null, emptyList(), emptyList(), emptyMap())
        assertEquals("Matthew", body.str("voice")); assertEquals(mood, body.str("music_mood")); assertNull(body["music_track"]); assertNull(body["brand"])
        // an older server: nothing at all
        val old = OptionsRules.forRequest(CreateOptions(sound = SoundChoice(voice = "Matthew")), c.copy(sound = null), LookRules.Attached(false, false), false, appLanguage = "en")
        assertNull(GenerateBody.build("words", "r", old, emptyList(), null, emptyList(), null, null, emptyList(), emptyList(), emptyMap())["voice"])
    }

    @Test fun theMoodRowSaysTheMoodAndTrack() {
        val s = caps().sound!!; val m = s.moods.first(); val t = s.tracks.first { it.mood == m.id }
        assertEquals("${m.label} · ${t.title}", SoundRules.moodValue(SoundRules.live(SoundChoice(mood = m.id, track = t.id), s, "en"), s, "Any"))
        assertEquals(s.moodAuto ?: "Any", SoundRules.moodValue(SoundRules.live(SoundChoice(), s, "en"), s, "Any"))
    }

    // ---- 3. brand kit

    @Test fun brandFalseIsSentOnlyWhenTheSwitchIsOffAndABrandExists() {
        val c = caps().copy(brand = BrandCaps(exists = true))
        fun body(o: CreateOptions, cc: Capabilities) = GenerateBody.build("words", "r", OptionsRules.forRequest(o, cc, LookRules.Attached(false, false), false, appLanguage = "en"), emptyList(), null, emptyList(), null, null, emptyList(), emptyList(), emptyMap())
        assertEquals(JsonPrimitive(false), body(CreateOptions(brandOn = false), c)["brand"])
        assertNull(body(CreateOptions(brandOn = true), c)["brand"])
        assertNull(body(CreateOptions(brandOn = false), caps())["brand"])   // QA test account: no brand saved -> the row is hidden and nothing is sent
        assertFalse(caps().brand!!.exists)
    }

    @Test fun brandRulesReadTheAnswerAndCheckTheForm() {
        assertEquals("#1a73e8", BrandRules.normaliseColour(" 1A73E8 ")); assertEquals("#aabbcc", BrandRules.normaliseColour("#abc")); assertNull(BrandRules.normaliseColour("blue"))
        assertEquals("Visit us", BrandRules.cleanLine("  Visit\u0000\n us", 60)); assertEquals(3, BrandRules.cleanLine("abcdef", 3).length)
        val answer = obj("""{"brand":{"exists":true,"colour":"#1A73E8","font":"mono","closing_card":false,"line":"Hi","corner_logo":true,"has_logo":true,"logo_url":"https://x/logo.png",
            "preview":{"paper":{"background":"#ffffff","accent":"#1a73e8","title":"#174ea6","adjusted":true},"midnight":{"background":"#0b0d17","accent":"#1a73e8","title":"#8ab4f8","adjusted":false}}},
            "capabilities":${caps().let { "{\"fonts\":[{\"id\":\"inter\",\"label\":\"Inter\"},{\"id\":\"mono\",\"label\":\"Mono\",\"kind\":\"mono\"}],\"line_max\":40,\"corner_logo\":{\"available\":true}}" }}}""")
        val v = BrandRules.parse(answer)!!
        assertTrue(v.exists); assertEquals("#1a73e8", v.settings.colour); assertEquals("mono", v.settings.font); assertFalse(v.settings.closingCard); assertTrue(v.settings.cornerLogo)
        assertEquals(listOf("midnight", "paper"), v.preview.map { it.first }); assertTrue(v.adjusted); assertEquals(40, v.lineMax); assertTrue(v.cornerAvailable)
        assertNull(BrandRules.parse(obj("""{"brand":{"exists":false},"capabilities":{"fonts":[]}}""")))
        assertEquals(BrandRules.Problem.Colour, BrandRules.problem(BrandSettings(colour = "x"), v.fonts, 40))
        assertEquals(BrandRules.Problem.Font, BrandRules.problem(BrandSettings(font = "comic"), v.fonts, 40))
        assertNull(BrandRules.problem(BrandSettings(), v.fonts, 40))
        assertEquals(setOf("colour", "font", "closing_card", "line", "corner_logo"), BrandSettings().toJson().keys)
        assertTrue(BrandRules.logoAllowed(byteArrayOf(0x89.toByte(), 0x50, 0x4E, 0x47, 1))); assertTrue(BrandRules.logoAllowed("<?xml?><svg/>".toByteArray())); assertFalse(BrandRules.logoAllowed("GIF89a".toByteArray()))
    }

    // ---- 4. web address

    @Test fun onlyASoleWebAddressIsALink() {
        assertEquals("https://en.wikipedia.org/wiki/Bread", WebLink.soleUrl(" https://en.wikipedia.org/wiki/Bread "))
        for (bad in listOf("make a video about https://x.com", "ftp://x.com", "https://localhost/a", "https://10.0.0.1/", "https://user:pw@x.com/", "https://x.com:8080/", "https://printer.local/", "https://intranet/", "https://0x7f.1/"))
            assertNull(bad, WebLink.soleUrl(bad))
        assertEquals("" to "https://example.org/a", WebLink.pastedLink("", "https://example.org/a"))
        assertEquals("A video " to "https://bbc.co.uk/news", WebLink.pastedLink("A video ", "A video https://bbc.co.uk/news"))
        assertNull(WebLink.pastedLink("https://bbc.co.uk/new", "https://bbc.co.uk/news"))   // typing one character
        assertEquals("bbc.co.uk", WebLink.host("https://www.bbc.co.uk/news"))
    }

    @Test fun theReadAnswerAndTheRefusalsAreRead() {
        val ok = obj("""{"deck":{"id":"0123456789abcdef","status":"ready","format":"web","doc":{"pages":12,"words":13742,"credits":1},"source":{"url":"https://en.wikipedia.org/wiki/Bread","title":"Bread <b>","site":"","published":"2024-01-02"}}}""")
        val r = WebLink.parseAnswer(ok)!!
        assertEquals(13742, r.words); assertEquals(1, r.credits); assertEquals("en.wikipedia.org", r.source.site); assertEquals("Bread  b".replace("  ", " "), r.source.title)
        assertNull(WebLink.parseAnswer(obj("""{"deck":{"id":"short","status":"ready","doc":{},"source":{"url":"https://x.com"}}}""")))
        assertEquals("web_robots", WebLink.code(422, obj("""{"code":"web_robots"}""")))
        assertEquals("auth", WebLink.code(401, null)); assertEquals("web_too_many", WebLink.code(429, null)); assertEquals("network", WebLink.code(500, null))
        assertTrue(WebLink.canRetry("web_timeout")); assertFalse(WebLink.canRetry("web_robots")); assertTrue(WebLink.canRetry("something_new"))
        assertEquals(R.string.link_err_expired, WebLink.problemRes("deck_missing"))
        // the page rides as the one reference document with its address
        val o = CreateOptions(documents = listOf(WebLink.docRef(r)), webAddress = r.source.url)
        val body = GenerateBody.build("", "r", o, emptyList(), null, emptyList(), null, null, emptyList(), emptyList(), emptyMap())
        assertEquals(r.source.url, body.str("web_address")); assertEquals("0123456789abcdef", (body["documents"] as JsonArray)[0].jsonObject.str("id"))
        assertEquals(r.source.url, QuoteRules.inputs(o, emptyList(), emptyMap(), emptyList(), 0, pendingVideoSeconds = emptyList(), usedSeconds = 30).toJson().str("web_address"))
        assertTrue(caps().webAddress); assertFalse(caps().copy(webAddress = false).webAddress)
    }

    // ---- 7 / 8. make another and make shorts

    @Test fun theDraftFillsCreateAndDropsTheVoiceWhenTheLanguageChanges() {
        val d = DraftChoices.fromJson(obj("""{"prompt":"x","options":{"look":"cartoon","cast":["fox"],"ingredients":["sketch"],"sketch_style":"neon","music":"off","motion_style":"dynamic","voice":"Ruth","music_mood":"calm","pace":"faster","language":"en"}}"""))
        val same = d.applyTo(CreateOptions(), null, "en")
        assertEquals("cartoon", same.lookChoice.look); assertEquals(listOf("fox"), same.lookChoice.cast); assertTrue(same.v2.musicOff); assertTrue(same.v2.motionDynamic)
        assertEquals(SoundChoice("Ruth", "calm", null, "faster"), same.sound)
        assertNull(d.applyTo(CreateOptions(), "es", "en").sound.voice)
        assertEquals(DraftChoices(), DraftChoices.fromJson(null))
    }

    @Test fun theReuseOfferAndTheStartAnswersAreRead() {
        val offer = ReuseOffer.parse(obj("""{"reuse":{"video_id":"v1","seconds":61,"balance":9,"shape":{"available":true,"credits":1,"from":"16:9","options":[{"id":"9:16","label":"Vertical"},{"id":"1:1"}],"minutes":1},"language":{"available":false}}}"""))!!
        assertEquals(1, offer.shape!!.credits); assertNull(offer.language); assertEquals("1:1", offer.shape!!.options[1].label); assertEquals("9:16", offer.shape!!.initial("9:16"))
        assertNull(ReuseOffer.parse(obj("""{"reuse":{"video_id":"v1","shape":{"available":false}}}""")))
        assertEquals("16:9" to true, ReuseOffer.shapeTarget("9:16")); assertEquals("9:16" to false, ReuseOffer.shapeTarget("16:9"))
        assertEquals("en", ReuseOffer.languageTarget("es", null))
        assertEquals(StartAnswer.Started(listOf("v2"), 1, null), StartAnswer.reuse(202, obj("""{"video_id":"v2","credits":1}""")))
        assertEquals(StartAnswer.PriceChanged(2), StartAnswer.reuse(409, obj("""{"code":"price_changed","credits":1.2}""")))
        assertEquals(StartAnswer.NeedsCredits(3, 1), StartAnswer.reuse(402, obj("""{"needed":3,"balance":1}""")))
        assertEquals(StartAnswer.Gone, StartAnswer.reuse(404, null)); assertEquals(StartAnswer.Error, StartAnswer.reuse(500, null))
        val b = ReuseRules.body("v1", ReuseKind.Language, "es", 1, "rid")
        assertEquals("es", b.obj("reuse")!!.str("language")); assertEquals(1, b.int("credits"))
    }

    @Test fun shortsAreOfferedTickedAndPricedLikeTheServer() {
        assertEquals(ShortsOffer.Available, ShortsOffer.parse(obj("""{"shorts":{"video_id":"v","status":"available"}}""")))
        assertNull(ShortsOffer.parse(obj("""{"shorts":{"status":"available"}}""")))
        val r = ShortsOffer.parse(obj("""{"shorts":{"video_id":"v","status":"ready","select_credits":1,"balance":4,"clips":[
            {"id":"c1","start_s":8,"end_s":35,"credits":1,"title":"The oven","why":"Strong start","hook":82,"preview_t":9},
            {"id":"c2","start_s":40,"end_s":70,"credits":1,"title":"Maria","hook":75},
            {"id":"c3","start_s":80,"end_s":99,"credits":1,"title":"Night nurses","hook":71},
            {"id":"x9","start_s":1,"end_s":2,"credits":1,"title":"bad id"}, {"id":"c5","start_s":5,"end_s":4,"credits":1,"title":"backwards"}]}}""")) as ShortsOffer.Ready
        assertEquals(listOf("c1", "c2", "c3"), r.clips.map { it.id })
        assertEquals(listOf("c1", "c2"), ShortsRules.defaultTicked(r.clips))
        assertEquals(3, ShortsRules.total(r.clips, r.selectCredits, setOf("c1", "c3"))); assertEquals(0, ShortsRules.total(r.clips, r.selectCredits, emptySet()))
        assertEquals("0:27", ShortsRules.clock(27.0)); assertEquals("12:03", ShortsRules.clock(723.0))
        assertEquals(ShortsOffer.None("not_found"), ShortsOffer.parse(obj("""{"shorts":{"video_id":"v","status":"ready","clips":[]}}""")))
        assertEquals(StartAnswer.Started(listOf("a", "b"), 3, "limit"), StartAnswer.shorts(202, obj("""{"videos":[{"video_id":"a"},{"video_id":"b"}],"credits":3,"stopped":"limit"}""")))
        val body = ShortsRules.body("v", listOf("c1"), true, false, 2, "rid")
        assertEquals(listOf("c1"), (body.obj("shorts")!!["clips"] as JsonArray).map { (it as JsonPrimitive).content })
    }

    // ---- 1. consent wording v2

    @Test fun photoTimeAndPlaceSendsWordingVersionTwo() {
        assertEquals(2, ConsentsRules.wording(ConsentKind.PhotoMeta))
        assertEquals(2, ConsentsRules.giveBody(ConsentKind.PhotoMeta, "1").int("version"))
    }

    // ---- the saved request keeps the new choices (a request queued offline is sent with them)

    @Test fun theQueueKeepsTheNewChoices() {
        val o = CreateOptions(sound = SoundChoice("Ruth", "calm", "jazz-cafe", "slower"), brandOn = false, scriptMode = "about", webAddress = "https://x.org/a")
        val back = QueueCodec.decode(QueueCodec.encode(QueuedCreate(id = "r1", owner = "me", brief = "words", title = null, options = o, createdAt = 1L)))!!.options
        assertEquals(o.sound, back.sound); assertFalse(back.brandOn); assertEquals("about", back.scriptMode); assertEquals("https://x.org/a", back.webAddress)
    }
}
