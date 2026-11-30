package com.videomk.app

import com.videomk.app.core.*
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import java.io.File

/**
 * R245 (docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md): the counter row, the one status and trailing action, the estimate rounding table, the example prompts, the grid sheet's filter,
 * selection and Undo, the words for a pick of more than the system returns, and the look gate that follows the server's `looks_with_media`.
 */
class CreateAttachTest {
    @Before fun english() { Txt.provider = JvmStringProvider("en"); PhotoLimits.reset() }

    private fun photo(id: String, st: ItemState = ItemState.Ready) = AttachedItem(id, ItemKind.Photo, ItemOrigin.PhonePhoto, st)
    private fun video(id: String, st: ItemState = ItemState.Ready, seconds: Double? = 14.0, origin: ItemOrigin = ItemOrigin.PhoneVideo) = AttachedItem(id, ItemKind.Video, origin, st, seconds)
    private fun mix(photos: Int, videos: Int) = (1..photos).map { photo("p$it") } + (1..videos).map { video("v$it") }

    // ---- the counter row

    @Test fun `ONE counter says photos and videos together, in English and Spanish`() {
        assertEquals("75 photos · 22 videos", CreateAttach.counterText(CreateAttach.counts(mix(75, 22))))
        assertEquals("1 photo", CreateAttach.counterText(CreateAttach.counts(mix(1, 0)))); assertEquals("22 videos", CreateAttach.counterText(CreateAttach.counts(mix(0, 22)))); assertEquals("1 video", CreateAttach.counterText(CreateAttach.counts(mix(0, 1))))
        assertNull(CreateAttach.counterText(CreateAttach.counts(emptyList())))
        assertEquals(97, CreateAttach.counts(mix(75, 22)).total)
        Txt.provider = JvmStringProvider("es")
        assertEquals("75 fotos · 22 videos", CreateAttach.counterText(CreateAttach.counts(mix(75, 22)))); assertEquals("1 foto", CreateAttach.counterText(CreateAttach.counts(mix(1, 0))))
    }

    @Test fun `the counter switches to N of M from 90 percent of the cap and says Full at the cap, never before and never without the server's number`() {
        assertNull(CreateAttach.capText(97, 500)); assertNull(CreateAttach.capText(449, 500)); assertNull(CreateAttach.capText(460, null))
        assertEquals("450 of 500", CreateAttach.capText(450, 500)); assertEquals("499 of 500", CreateAttach.capText(499, 500)); assertEquals("500 of 500 · Full", CreateAttach.capText(500, 500))
        assertEquals("30 of 30 · Full", CreateAttach.capText(30, 30)); assertEquals("27 of 30", CreateAttach.capText(27, 30))   // the plan's own lower number
        Txt.provider = JvmStringProvider("es"); assertEquals("500 de 500 · Lleno", CreateAttach.capText(500, 500))
    }

    // ---- the one status and the one trailing action

    @Test fun `at most ONE status at a time - what did not upload first, then what is on its way, then photos being prepared`() {
        assertEquals(CreateAttach.Status.None, CreateAttach.status(mix(75, 22)))
        val going = mix(2, 0) + video("a", ItemState.Sending(40)) + video("b", ItemState.Sending(80)) + video("c", ItemState.Waiting)
        assertEquals(CreateAttach.Status.Uploading(64), CreateAttach.status(going))                    // the share of the phone's 5 items that are up: (2 x 100 + 40 + 80 + 0) / 5
        assertEquals(CreateAttach.Status.Failed(1), CreateAttach.status(going + video("d", ItemState.Failed(true))))
        assertEquals(CreateAttach.Status.Preparing(3, 40), CreateAttach.status(mix(5, 0), 3, 40))
        assertEquals(CreateAttach.Status.None, CreateAttach.status(mix(5, 0), 40, 40))
        assertEquals(CreateAttach.Status.Uploading(0), CreateAttach.status(listOf(video("a", ItemState.Waiting))))
    }

    @Test fun `the status words, the same percent the clip pipeline reports`() {
        assertEquals("Uploading 61%", Txt.s(com.videomk.app.R.string.cx_up_progress, 61)); assertEquals("1 didn't upload", Txt.n(com.videomk.app.R.plurals.cx_up_failed, 1)); assertEquals("2 didn't upload", Txt.n(com.videomk.app.R.plurals.cx_up_failed, 2))
        Txt.provider = JvmStringProvider("es")
        assertEquals("Subiendo 61%", Txt.s(com.videomk.app.R.string.cx_up_progress, 61)); assertEquals("1 no se subió", Txt.n(com.videomk.app.R.plurals.cx_up_failed, 1)); assertEquals("2 no se subieron", Txt.n(com.videomk.app.R.plurals.cx_up_failed, 2))
        assertEquals(0, CreateAttach.clipPercent(ClipPhase.Preparing)); assertEquals(10, CreateAttach.clipPercent(ClipPhase.Uploading(0, 100))); assertEquals(90, CreateAttach.clipPercent(ClipPhase.Uploading(100, 100)))
        assertEquals(92, CreateAttach.clipPercent(ClipPhase.Analysing())); assertEquals(100, CreateAttach.clipPercent(ClipPhase.Ready))
    }

    @Test fun `the trailing action is Try again first, then Trim only with exactly one video that can be trimmed, never both`() {
        val trimmable = { i: AttachedItem -> i.origin == ItemOrigin.LibraryVideo }
        assertEquals(CreateAttach.Trailing.None, CreateAttach.trailing(mix(10, 0), trimmable))
        assertEquals(CreateAttach.Trailing.Trim, CreateAttach.trailing(mix(10, 0) + video("l", origin = ItemOrigin.LibraryVideo), trimmable))
        assertEquals(CreateAttach.Trailing.None, CreateAttach.trailing(listOf(video("a", origin = ItemOrigin.LibraryVideo), video("b", origin = ItemOrigin.LibraryVideo)), trimmable))   // two videos: no shortcut
        assertEquals(CreateAttach.Trailing.None, CreateAttach.trailing(listOf(video("a")), trimmable))                                    // a phone video has no trim today
        assertEquals(CreateAttach.Trailing.TryAgain, CreateAttach.trailing(listOf(video("a", origin = ItemOrigin.LibraryVideo), video("f", ItemState.Failed(true))), trimmable))
        assertEquals(CreateAttach.Trailing.None, CreateAttach.trailing(listOf(video("f", ItemState.Failed(false))), trimmable))           // nothing to try again: Remove is in the sheet
    }

    @Test fun `TalkBack reads every tile with its kind, length and state`() {
        assertEquals("Photo 3 of 97", CreateAttach.describe(photo("p3"), 2, 97))
        assertEquals("Video, 0:14, uploading 72 percent", CreateAttach.describe(video("v", ItemState.Sending(72)), 0, 97))
        assertEquals("Video, 0:20, did not upload. Double tap to try again", CreateAttach.describe(video("v", ItemState.Failed(true), 20.0), 0, 97))
        assertEquals("Video, 0:20, did not upload", CreateAttach.describe(video("v", ItemState.Failed(false), 20.0), 0, 97))
        assertEquals("Photo 3 of 97, selected", CreateAttach.describe(photo("p3"), 2, 97, selected = true)); assertEquals("Photo 3 of 97, not selected", CreateAttach.describe(photo("p3"), 2, 97, selected = false))
        assertEquals("Video, waiting".replace("Video, ", "Video, 0:05, "), CreateAttach.describe(video("v", ItemState.Waiting, 5.0), 0, 1))
        Txt.provider = JvmStringProvider("es"); assertEquals("Foto 3 de 97", CreateAttach.describe(photo("p3"), 2, 97))
    }

    // ---- the estimate line (spec 3.9)

    @Test fun `the estimate follows the rounding table, one value, hidden under 3 minutes and without data`() {
        fun line(minutes: Double?) = CreateAttach.estimateLine(minutes?.let { it * 60 })
        assertNull(line(null)); assertNull(line(0.0)); assertNull(line(2.9)); assertNull(CreateAttach.estimateLine(Double.NaN))
        assertEquals("Takes about 3 min. You can leave the app.", line(3.0)); assertEquals("Takes about 7 min. You can leave the app.", line(6.2)); assertEquals("Takes about 10 min. You can leave the app.", line(10.0))
        assertEquals("Takes about 15 min. You can leave the app.", line(10.5)); assertEquals("Takes about 25 min. You can leave the app.", line(21.0)); assertEquals("Takes about 55 min. You can leave the app.", line(55.0))
        assertEquals("Takes about 1 h. You can leave the app.", line(60.0)); assertEquals("Takes about 1 h 15 min. You can leave the app.", line(61.0)); assertEquals("Takes about 1 h 45 min. You can leave the app.", line(105.0)); assertEquals("Takes about 2 h. You can leave the app.", line(106.0)); assertEquals("Takes about 2 h 15 min. You can leave the app.", line(121.0))
        assertEquals(CreateAttach.Estimate.Minutes(15), CreateAttach.estimate(11.2 * 60)); assertEquals(CreateAttach.Estimate.Hours(1, 15), CreateAttach.estimate(61.0 * 60)); assertEquals(CreateAttach.Estimate.Hours(2, 0), CreateAttach.estimate(2.0 * 3600))
        Txt.provider = JvmStringProvider("es"); assertEquals("Tarda unos 15 min. Puedes salir de la app.", line(11.2))
        assertEquals("Tarda unos 1 h 15 min. Puedes salir de la app.", CreateAttach.estimateLine(61 * 60.0))
    }

    // ---- example prompts

    @Test fun `three example prompts type themselves in only while media is attached and the field is empty`() {
        assertEquals(3, CreateAttach.EXAMPLES.size)
        assertEquals(listOf("Tell the story of our trip", "Cartoon friends react to my videos", "The best moments, with music"), CreateAttach.EXAMPLES.map { Txt.s(it) })
        assertTrue(CreateAttach.showMediaExamples(true, true, false, false, false))
        assertFalse(CreateAttach.showMediaExamples(false, true, false, false, false)); assertFalse(CreateAttach.showMediaExamples(true, false, false, false, false))
        assertFalse(CreateAttach.showMediaExamples(true, true, true, false, false)); assertFalse(CreateAttach.showMediaExamples(true, true, false, true, false)); assertFalse(CreateAttach.showMediaExamples(true, true, false, false, true))
        Txt.provider = JvmStringProvider("es"); assertEquals("Cuenta la historia de nuestro viaje", Txt.s(CreateAttach.EXAMPLES[0]))
    }

    // ---- more than the system picker returns

    @Test fun `a pick that does not fit says the real cap once, and the system's own 100 is never shown as a cap`() {
        PhotoLimits.follow(500, 500)
        assertEquals("Added 120. 500 is the most in one video.", CreateAttach.pickNote(150, 120, 100, 500))               // spec acceptance 9
        assertEquals("Your Free plan allows 30 in one video.", CreateAttach.pickNote(40, 25, 100, 30, "Free"))
        assertEquals("Added 100. Add more any time.", CreateAttach.pickNote(100, 400, 100, 500))                           // the system's per-pick maximum was reached: open it again
        assertNull(CreateAttach.pickNote(37, 400, 100, 500)); assertNull(CreateAttach.pickNote(100, 100, 100, 500))          // fits exactly: nothing to say
        assertFalse(CreateAttach.pickNote(100, 400, 100, 500)!!.contains("most")); assertEquals("Se agregaron 120. 500 es el máximo en un video.", run { Txt.provider = JvmStringProvider("es"); CreateAttach.pickNote(150, 120, 100, 500) })
        assertEquals(100, PhotoIntake.pickerMax(100, 400)); assertEquals(37, PhotoIntake.pickerMax(100, 37)); assertEquals(2, PhotoIntake.pickerMax(100, 1))   // the picker never asks for more than fits, nor for more than the system gives
    }

    // ---- the grid sheet

    @Test fun `the filter shows All, Photos or Videos with their counts`() {
        val items = mix(75, 22)
        assertEquals(97, CreateAttach.filterCount(items, CreateAttach.GridFilter.All)); assertEquals(75, CreateAttach.filterCount(items, CreateAttach.GridFilter.Photos)); assertEquals(22, CreateAttach.filterCount(items, CreateAttach.GridFilter.Videos))
        assertTrue(CreateAttach.filter(items, CreateAttach.GridFilter.Videos).all { it.isVideo }); assertEquals(items, CreateAttach.filter(items, CreateAttach.GridFilter.All))
        assertEquals(4, CreateAttach.gridColumns(1.0f)); assertEquals(4, CreateAttach.gridColumns(1.3f)); assertEquals(3, CreateAttach.gridColumns(1.5f)); assertEquals(3, CreateAttach.gridColumns(2.0f))
        assertEquals("All 97", Txt.s(com.videomk.app.R.string.cx_grid_f_all, 97)); assertEquals("Select all 97", Txt.s(com.videomk.app.R.string.cx_grid_select_all, 97)); assertEquals("Remove 4", Txt.s(com.videomk.app.R.string.cx_grid_remove, 4)); assertEquals("Removed 4", Txt.s(com.videomk.app.R.string.cx_grid_removed, 4)); assertEquals("4 selected", Txt.s(com.videomk.app.R.string.cx_grid_selected, 4))
        assertEquals("97 of 500", Txt.s(com.videomk.app.R.string.cx_grid_sub, 97, 500))
    }

    @Test fun `selection starts with Select or a hold, a tap toggles, Select all takes the current filter, Done ends it`() {
        val s = GridSelection()
        assertFalse(s.active); s.begin(); assertTrue(s.active); assertEquals(0, s.count)
        s.toggle("a"); s.toggle("b"); s.toggle("a"); assertEquals(setOf("b"), s.selected)
        val videos = (1..22).map { "v$it" }
        s.selectAll(videos); assertEquals(22, s.count); assertTrue(s.allSelected(videos)); assertFalse(s.allSelected(videos + "p1")); assertFalse(s.allSelected(emptyList()))
        s.prune(listOf("v1", "v2", "zzz")); assertEquals(setOf("v1", "v2"), s.selected)
        s.done(); assertEquals(0, s.count); assertFalse(s.active)
        s.toggle("x"); assertTrue("a hold on a tile starts the selection", s.active)
    }

    @Test fun `Undo puts the removed items back exactly where they were, even after the list changed`() {
        val list = listOf("a", "b", "c", "d", "e", "f")
        val removed = listOf(1 to "b", 4 to "e")
        val rest = list.filterIndexed { i, _ -> i != 1 && i != 4 }
        assertEquals(list, reinsert(rest, removed))
        assertEquals(listOf("a", "c", "d", "f", "b", "e"), reinsert(rest, listOf(7 to "b", 9 to "e")))      // places past the end: appended in order
        assertEquals(listOf("b", "x"), reinsert(listOf("x"), listOf(0 to "b")))
        assertEquals(rest, reinsert(rest, emptyList()))
    }

    // ---- the look gate follows the server (looks_with_media)

    @Test fun `media attached restricts the looks only until the server says looks_with_media, a presentation always does`() {
        val photos = LookRules.Attached(photos = true); val both = LookRules.Attached(photos = true, deck = true)
        assertEquals(photos, LookRules.forLooks(photos, false))                                         // today: exactly as before, no false promise
        assertEquals(LookRules.Attached.NOTHING, LookRules.forLooks(photos, true))                       // every style stays selectable with media
        assertEquals(LookRules.Attached(deck = true), LookRules.forLooks(both, true))                    // a presentation's pages are its pictures: unchanged
        assertEquals(LookRules.Attached.NOTHING, LookRules.forLooks(LookRules.Attached.NOTHING, true))
        val on = Capabilities.fromJson(parseObject("""{"aspects":[{"id":"16:9","ready":true}],"resolutions":[{"id":"1080p"}],"looks_with_media":true}"""))
        val off = Capabilities.fromJson(parseObject("""{"aspects":[{"id":"16:9","ready":true}],"resolutions":[{"id":"1080p"}]}"""))
        assertTrue(on.looksWithMedia); assertFalse(off.looksWithMedia); assertFalse(Capabilities.FALLBACK.looksWithMedia)
        assertFalse(Capabilities.fromJson(parseObject("""{"aspects":[{"id":"16:9","ready":true}],"resolutions":[{"id":"1080p"}],"looks_with_media":"yes"}""")).looksWithMedia)   // only a real true counts
    }

    @Test fun `with the flag on, a chosen look survives attaching and removing media, every tile is selectable and nothing is reset`() {
        val looks = LookCaps.fromJson(parseObject(File("src/debug/assets/looks_en.json").readText()).obj("looks"))!!
        val withMedia = LookRules.forLooks(LookRules.Attached(photos = true), true)
        assertTrue(LookRules.tiles(looks, withMedia).none { it.blocked == LookRules.Block.Photos })
        val cartoon = LookChoice("cartoon")
        assertNull(LookRules.normalized(cartoon, looks, withMedia).reset); assertEquals(cartoon.look, LookRules.normalized(cartoon, looks, withMedia).choice.look)
        assertEquals(LookChoice("whiteboard"), LookRules.select("whiteboard", LookChoice(), looks, withMedia))
        // without the flag the server's own with_photos still decides (cartoon and whiteboard are dimmed with photos in this fixture)
        assertTrue(LookRules.tiles(looks, LookRules.Attached(photos = true)).any { it.blocked == LookRules.Block.Photos })
    }

    // ---- the long-video mode is gone for good

    @Test fun `no source of the app still has the long-video mode, the attach button has no number, and the release build needs no LV address`() {
        val gone = Regex("""\bLv[A-Z]\w*|LongVideo\w*|\blvOn\b|\blvMode\b|\blv_\w+|LV_API_BASE|long_video""")
        val hits = File("src/main").walkTopDown().filter { it.isFile && (it.extension == "kt" || it.extension == "xml") }.flatMap { f ->
            f.readLines().mapIndexedNotNull { i, line -> if (!line.trimStart().startsWith("//") && gone.containsMatchIn(line)) "${f.name}:${i + 1}" else null }
        }.toList()
        assertEquals("long-video leftovers", emptyList<String>(), hits.filter { !it.startsWith("LocalDataWiper") && !it.startsWith("AppContainer") })   // the wiper and the one-time cleanup of build 479403's data name the old file and tag on purpose
        assertFalse("the build file has no LV address", File("build.gradle.kts").readText().contains("LV_API_BASE") || File("build.gradle.kts").readText().contains("LvApi"))
        val create = File("src/main/kotlin/com/videomk/app/ui/CreateScreen.kt").readText()
        assertFalse("no number on the attach button (the 100 badge)", Regex("""photoButton[^\n]*badge""").containsMatchIn(create) || create.contains("badge ="))
        assertFalse("no hint card in the composer", create.contains("LvHint") || create.contains("AttachMenu.hint"))
    }
}
